# SysDespacho · Sistema unificado

Control de despachos de contenedores de **Agroindustrias Huaral**. **Proyecto final** del curso Herramientas de Desarrollo Profesional TIC (UTP): une en una sola aplicación Python las tareas TA1 a TA4, con los datos en la nube (**Cloud Firestore**).

| TA | Módulo | Qué aporta al sistema |
|---|---|---|
| TA1 | `sysdespacho/despachos` | Clasifica cada despacho por hora: A_TIEMPO, PROXIMO, RETRASADO |
| TA2 | `sysdespacho/ia` + `notificaciones` | DespachoBot (Groq) por texto o voz; correo, WhatsApp y Google Sheets |
| TA3 | `sysdespacho/iot` | Sensor de movimiento e impactos (acelerómetro + MQTT) |
| TA4 | `sysdespacho/tipo_cambio` | Bot RPA del tipo de cambio del BCRP (antes en n8n, ahora en Python) |

## Qué hacen juntas

- **Estado completo de cada contenedor:** hora (TA1) + sensor (TA3) + valor en soles con el dólar del BCRP (TA4).
- **Semáforo de prioridad:** 🔴 ALTA si el sensor detecta IMPACTO · 🟡 MEDIA si está RETRASADO o con MOVIMIENTO · 🟢 BAJA en otro caso.
- **Alertas automáticas (TA2):** correo y WhatsApp cuando el sensor marca IMPACTO (máximo una cada 5 min por contenedor) o cuando un despacho pasa a RETRASADO (una vez). Quedan registradas en Firestore con el resultado de cada canal.
- **DespachoBot sabe de todo:** “¿cómo va el CONT-001 y cuánto vale en soles?”, “¿cómo está el sensor?”, “¿a cuánto está el dólar?”, y también sobre el proyecto: qué es cada TA, el equipo, las tecnologías, la nube o cómo se ejecuta (herramientas `informacion_proyecto` y `resumen_del_sistema`).
- **Excel de despachos valorizados en soles**, la mejora que proponía el informe de la TA4.

## Arquitectura

```text
Sensor Spot ──MQTT──► Receptor IoT ─┐
Portal BCRP ──HTTP──► Bot BCRP ─────┤
Panel / DespachoBot ─► Despachos ───┼──► Cloud Firestore (sysdespacho-tic)
                      Alertas ──────┘         │
                        │                     ▼
                        └─► correo / WhatsApp / Google Sheets
```

Colecciones en Firestore:

| Colección | Documento | Contenido |
|---|---|---|
| `despachos` | código del contenedor | cliente, destino, hora programada (UTC), valor en US$ |
| `sensores/{contenedor}/lecturas` | contenedor_timestamp | ejes, magnitud, variación, estado |
| `tipo_cambio` | AAAA-MM-DD | compra, venta, series, URL de la fuente |
| `alertas` | clave única | tipo, mensaje, resultado de cada canal |

## Estructura

```text
SysDespacho/
├── app.py                    ← Inicio (resumen, semáforo, alertas)
├── pages/                    ← Despachos · Asistente IA · Tipo de cambio · Monitoreo IoT
├── sysdespacho/
│   ├── config.py             ← todas las variables (.env o secrets)
│   ├── sistema.py            ← arma el sistema con una sola base de datos
│   ├── datos/                ← Firestore y modo demo en memoria
│   ├── despachos/            ← TA1
│   ├── ia/                   ← TA2 (herramientas y conversación)
│   ├── notificaciones/       ← TA2 (correo, WhatsApp, Sheets)
│   ├── iot/                  ← TA3 (receptor MQTT, gráficos)
│   ├── tipo_cambio/          ← TA4 (bot BCRP y Excel)
│   └── alertas.py            ← alertas automáticas
├── tests/                    ← 50 pruebas (con páginas reales del BCRP como fixtures)
├── iniciar.bat · probar.bat   ← arranque y pruebas con doble clic
├── firestore.rules           ← reglas: nadie entra salvo el servidor
├── Dockerfile · docker-compose.yml · .github/workflows/ci.yml
```

## Ejecutar en tu PC

**Forma rápida (Windows):** doble clic en `iniciar.bat`. La primera vez crea el entorno virtual e instala todo (unos minutos); después abre el panel en `http://localhost:8501`. Para detenerlo, cierra la ventana negra.

Forma manual:

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
pip install -r requirements.txt
copy .env.example .env            # y completa lo que uses
streamlit run app.py
```

**Firestore:** coloca el `.json` de la cuenta de servicio de Firebase en esta carpeta o en la superior (`Proyecto1_TIC`). Se detecta solo. Sin él, la app arranca en **modo demo** (memoria) y lo indica en la barra lateral.

**Asistente IA:** pon tu clave de Groq en `.env` (`GROQ_API_KEY=gsk_...`).

Cada parte funciona aunque falten las otras credenciales: sin `GROQ_API_KEY` solo se desactiva el asistente; sin SMTP o WAHA las alertas se registran como “no configurado”.

**Datos para presentar:** en *Despachos → Datos de demostración* (o `python -m sysdespacho.demo`) se crean 5 despachos de ejemplo y se trae el tipo de cambio. `python -m sysdespacho.demo --borrar` los elimina.

## Bot del BCRP por consola o tarea programada

```bash
python -m sysdespacho.tipo_cambio.servicio
```

Guarda los últimos 30 días en Firestore y deja en `salida/` los dos Excel del informe (tipo de cambio y verificación). Para que corra solo cada día hábil, crea una tarea en el **Programador de tareas de Windows** con ese comando.

Equivalencia con el flujo de n8n: *HTTP Request* → `requests` con reintentos · *HTML Extract* → BeautifulSoup (`td.periodo`, `td.dato`) · *Code* (fechas `09Oct26`, `Set`, `n.d.`) → `fecha_bcrp` · *If / Stop and Error* → mínimo de fechas con mensaje claro · *Convert to File* → `openpyxl` · verificación con la API → `comparar`. Probado contra el portal real: 21/21 fechas de oct-nov y 22/22 de setiembre coinciden con la API.

## Cuidar la cuota gratuita de Firestore

El plan Spark permite 50 000 lecturas y 20 000 escrituras al día:

- Las lecturas **NORMAL** repetidas del sensor se guardan cada `IOT_SEGUNDOS_ENTRE_NORMALES` (10 s); MOVIMIENTO e IMPACTO, siempre.
- El panel del sensor lee de memoria, no de Firestore, en cada refresco.
- Cada refresco del panel hace **una sola consulta** de despachos (antes eran 2 por despacho); el tipo de cambio se lee una vez cada 5 min.
- Las listas del panel se guardan en caché 30 s y los retrasos se revisan cada 120 s.
- Streamlit no vigila archivos (`fileWatcherType = "none"`).

## DespachoBot (Groq)

- **Sabe lo que pasa en vivo:** antes de cada pregunta recibe un resumen con la fecha y hora de Lima, el último dólar del BCRP, los despachos con su estado, valor en soles y prioridad, los últimos movimientos e impactos del sensor y si cada alerta se envió o no. Responde eso al instante, sin herramientas, y no lee Firestore para armarlo.
- **Sabe del proyecto:** equipo, curso, cada TA, cómo se integran, tecnologías, nube y cómo ejecutarlo (`informacion_proyecto`).
- **Modelos:** `openai/gpt-oss-120b` y, si llega a su límite por minuto, pasa al instante a `openai/gpt-oss-20b`, que tiene su propia cuota. Si ambos están limitados, espera hasta ~19 s y pide reintentar sin perder la conversación.
- **Cuida la cuota gratuita (8 000 tokens/min por modelo):** herramientas con descripciones cortas, historial de 10 mensajes y respuestas de hasta 700 tokens.
- En la página del asistente, **“Lo que la IA ve ahora”** muestra exactamente esos datos en vivo.

## Pruebas

```bash
python -m pytest -v
```

## Despliegue

- **Docker:** pon tu `.json` como `firebase-adminsdk.json` junto al `docker-compose.yml` y ejecuta `docker compose up -d`.
- **Streamlit Community Cloud:** pega el contenido del `.json` en *Secrets* como `FIREBASE_CREDENTIALS_JSON` (ver `.streamlit/secrets.toml.example`).

## Seguridad

- El `.json` de Firebase da acceso total al proyecto: está en `.gitignore` y `.dockerignore`. Nunca lo subas a GitHub.
- `firestore.rules` cierra la base para navegadores y apps; solo entra el servidor con la cuenta de servicio.
