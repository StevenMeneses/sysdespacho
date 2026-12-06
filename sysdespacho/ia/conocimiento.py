"""Base de conocimiento del proyecto para DespachoBot.

Va en una herramienta (y no en el prompt) para no gastar tokens en cada mensaje:
el modelo solo pide el tema que necesita. Esto ayuda con el límite gratuito de Groq.
"""

TEMAS = {
    "general": """
SysDespacho es un proyecto académico de estudiantes de la Universidad Tecnológica del Perú (UTP):
un sistema para controlar el despacho de contenedores de fruta de exportación. El caso de estudio es
Agroindustrias Huaral (Agrihusac), desde su planta en Huaral hacia los puertos del Callao, Paita y
Chancay. Proyecto del curso Herramientas de Desarrollo Profesional TIC (46639) de la Universidad
Tecnológica del Perú (UTP), docente Fredy Arturo Calle Bustinza. Es el PROYECTO FINAL del curso (semana 18, 50% de la nota): une en una sola aplicación web en Python,
con los datos en la nube (Firebase Firestore), las tareas TA1 (DevOps y CI/CD, semana 4), TA2 (IA y
prompt engineering, semana 7), TA3 (IoT, semana 10) y TA4 (RPA, semana 13). La TA5 del curso es de
realidad aumentada/virtual y metaverso (semana 16).
""",
    "equipo": """
Integrantes (4 personas, según el informe de la TA4):
1) Francheskoly Antonely Arone Nizama (código U23308903);
2) Jezer Farid Mejia Cruzado (U23239424);
3) Steven Michel Meneses Claudio (U22219612);
4) Angela Valeria Ruiz Leon (U23214480).
Docente: Fredy Arturo Calle Bustinza. Curso: Herramientas de Desarrollo Profesional TIC (46639), UTP.
""",
    "ta1": """
TA1 · Clasificación de despachos (DevOps y CI/CD). Empezó en Java 21 con Maven y JUnit, y luego se
pasó a Python. Clasifica un despacho según los minutos que faltan para su hora programada:
más de 30 → A_TIEMPO; de 0 a 30 → PROXIMO; hora ya pasada → RETRASADO. Los minutos se truncan
hacia cero (como Duration.toMinutes de Java). Incluye pruebas automáticas, Dockerfile y un pipeline
de GitHub Actions que prueba, empaqueta y publica el artefacto en cada push a main.
""",
    "ta2": """
TA2 · Asistente con IA (SysDespacho-IA). DespachoBot usa Groq con el modelo openai/gpt-oss-20b y
function calling (las funciones reciben argumentos JSON). Acepta consultas por texto o por voz:
el audio se transcribe con Whisper (whisper-large-v3-turbo). Automatizaciones: registrar despachos en
Google Sheets (gspread con cuenta de servicio), enviar alertas por Gmail (SMTP con contraseña de
aplicación) y por WhatsApp (WAHA), y un proceso completo que hace todo junto. Interfaz en Streamlit.
Nunca envía mensajes ni registra datos sin un pedido explícito del usuario.
""",
    "ta4": """
TA4 · Bot RPA del tipo de cambio del BCRP. Originalmente un flujo low-code en n8n (versión 2.35.6);
ahora también en Python. Consulta el portal estadisticas.bcrp.gob.pe (sin login ni CAPTCHA), series
diarias PD04637PD (compra) y PD04638PD (venta) del tipo de cambio interbancario en soles por dólar.
Pasos: arma la URL con el rango de fechas, lee la tabla HTML (table.series, td.periodo, td.dato),
convierte fechas como 09Oct26 y la abreviatura «Set» de setiembre, aparta los días «n.d.» (feriados),
exige al menos 10 fechas, guarda un Excel con la fuente (URL) de cada dato y verifica cada fecha contra
la API oficial del BCRP redondeando a 3 decimales. Pruebas del informe: ejecución normal (20 fechas,
20/20 coinciden), rango corto (se detiene y pide ampliar), portal no disponible (se detiene y explica)
y mes completo de setiembre (22/22 coinciden). Ahorro estimado: un mes a mano tomaría 10 a 13 minutos
(estimación); el bot tarda unos 2 segundos. Sirve para pasar a soles el valor de los despachos,
que se facturan en dólares.
""",
    "ta3": """
TA3 · Monitoreo IoT. Un celular Android con la app Sensor Spot actúa como sensor: envía su
acelerómetro (ejes X, Y, Z) en JSON por MQTT al broker público broker.hivemq.com (puerto 1883 desde
el celular; el panel usa WebSocket seguro en el 8884), topic sysdespacho/grupo4tic/tafinal/acelerometro.
Un receptor en Python (paho-mqtt) calcula magnitud = raíz(x²+y²+z²) y variación = |magnitud − 9,81|.
Variación ≥ 2,50 → IMPACTO; ≥ 0,75 → MOVIMIENTO; si no → NORMAL (límites demostrativos, no calibración
industrial). El panel muestra un medidor de riesgo, un radar de los ejes, la distribución de estados,
la variación en el tiempo, el historial y la bitácora MQTT. Antes guardaba en SQLite (Docker) y en
una versión web con Supabase.
""",
    "integracion": """
Las 4 TAs: TA1 = despachos por hora; TA2 = asistente IA y avisos (correo, WhatsApp, Sheets);
TA4 = bot RPA del tipo de cambio del BCRP; TA3 = sensor IoT del contenedor.
Integración de las 4 TAs: todo gira alrededor del código del contenedor (por ejemplo CONT-001).
Cada despacho tiene su estado por hora (TA1), el estado de su sensor (TA3) y su valor en soles
calculado con el tipo de cambio COMPRA del BCRP vigente en la fecha del despacho (TA4).
Prioridad: ALTA si el sensor marca IMPACTO; MEDIA si está RETRASADO o con MOVIMIENTO; BAJA en otro caso.
Alertas automáticas (TA2): correo y WhatsApp cuando el sensor detecta un IMPACTO (máximo una cada 5
minutos por contenedor) y cuando un despacho pasa a RETRASADO (una sola vez); quedan registradas.
DespachoBot puede consultar despachos, sensor y tipo de cambio. El panel tiene 5 páginas: Inicio,
Despachos, Asistente IA, Tipo de cambio y Monitoreo IoT. Se puede descargar un Excel de despachos
valorizados en soles (la mejora propuesta en el informe de la TA4).
""",
    "nube": """
Base de datos en la nube: Firebase, proyecto sysdespacho-tic, Cloud Firestore en modo producción en
la región southamerica-west1 (Santiago, la más cercana a Lima), plan gratuito Spark.
Colecciones: despachos (un documento por contenedor), sensores/{contenedor}/lecturas, tipo_cambio
(un documento por fecha) y alertas. Las reglas de seguridad cierran la base a navegadores y apps;
solo entra el servidor con la cuenta de servicio (Firebase Admin SDK). Para cuidar la cuota gratuita
(50 000 lecturas y 20 000 escrituras al día): las lecturas NORMAL repetidas del sensor se guardan cada
10 segundos, el panel del sensor lee de memoria, las listas se guardan en caché y los retrasos se
revisan cada 2 minutos. Sin la clave de Firebase el sistema guarda los datos en la memoria del servidor.
""",
    "tecnologias": """
Python 3, Streamlit (interfaz web), Groq (IA, modelo openai/gpt-oss-20b y Whisper), Firebase Admin /
Cloud Firestore, paho-mqtt y HiveMQ (IoT), Sensor Spot (Android), requests y BeautifulSoup (bot BCRP),
openpyxl (Excel), ECharts (gráficos), gspread (Google Sheets), SMTP de Gmail, WAHA (WhatsApp), pytest
(pruebas), Docker y Docker Compose, Git, GitHub y GitHub Actions (CI). Antes: Java 21 y Maven (TA1),
n8n (TA4), SQLite y Supabase (TA3).
""",
    "ejecucion": """
Cómo ejecutarlo: en la carpeta SysDespacho, doble clic en iniciar.bat (crea el entorno, instala lo
necesario y abre el panel), o manualmente: python -m venv .venv, activar, pip install -r requirements.txt
y streamlit run app.py; se abre en http://localhost:8501. Pruebas: python -m pytest. Bot BCRP por
consola: python -m sysdespacho.tipo_cambio.servicio. Datos de demostración: python -m sysdespacho.demo.
Docker: docker compose up -d. Las claves (Groq, Gmail, WAHA, Google Sheets, Firebase) van en .env y
nunca se suben a GitHub.
""",
    "seguridad": """
Seguridad: las claves están en .env y la cuenta de servicio de Firebase en un .json excluido de Git y
Docker. Firestore en modo producción con reglas que niegan todo acceso de clientes. DespachoBot solo
envía correos o WhatsApp si el usuario lo pide expresamente, y no inventa datos. Los límites del
sensor son demostrativos.
""",
}

TEMAS_DISPONIBLES = sorted(TEMAS)


def informacion(tema: str) -> dict:
    tema = (tema or "general").strip().lower()
    if tema == "todo":
        return {t: " ".join(v.split()) for t, v in TEMAS.items()}
    if tema not in TEMAS:
        return {"error": f"Tema desconocido. Temas: {', '.join(TEMAS_DISPONIBLES)}, todo"}
    return {"tema": tema, "contenido": " ".join(TEMAS[tema].split())}
