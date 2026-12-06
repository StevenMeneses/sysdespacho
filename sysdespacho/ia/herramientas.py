"""Herramientas (function calling) de DespachoBot: las 5 originales de la TA2 más
las nuevas que consultan despachos, sensor y tipo de cambio."""

import json
import math
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sysdespacho.despachos.clasificador import clasificar_por_minutos
from sysdespacho.ia.conocimiento import TEMAS_DISPONIBLES, informacion
from sysdespacho.notificaciones.canales import registrar_en_sheets
from sysdespacho.tiempo import ahora_utc, formatear


def _funcion(nombre, descripcion, propiedades=None, requeridos=None):
    return {
        "type": "function",
        "function": {
            "name": nombre,
            "description": descripcion,
            "parameters": {
                "type": "object",
                "properties": propiedades or {},
                "required": requeridos or [],
                "additionalProperties": False,
            },
        },
    }


CONTENEDOR = {"type": "string", "description": "Código, ej. CONT-001."}
DATOS_DESPACHO = {"contenedor": CONTENEDOR, "cliente": {"type": "string"}, "destino": {"type": "string"},
                  "minutos_restantes": {"type": "integer", "description": "Negativo si ya pasó."},
                  "hora_salida": {"type": "string", "description": "HH:MM, ej. 16:50"},
                  "valor_usd": {"type": "number"}}
REQUERIDOS = ["contenedor", "cliente", "destino"]
SOLO_SI_LO_PIDEN = " Solo si el usuario lo pide expresamente."

# Descripciones cortas a propósito: cada token cuenta en el plan gratuito de Groq (8000 tokens/min).
HERRAMIENTAS = [
    _funcion("clasificar_despacho", "Estado según minutos restantes (no guarda nada).",
             {"minutos_restantes": DATOS_DESPACHO["minutos_restantes"],
              "hora_salida": DATOS_DESPACHO["hora_salida"]}),
    _funcion("registrar_despacho", "Registra un despacho (base de datos y Google Sheets)." + SOLO_SI_LO_PIDEN,
             DATOS_DESPACHO, REQUERIDOS),
    _funcion("consultar_despacho", "Detalle de un despacho: estado, sensor, US$, S/ y prioridad.",
             {"contenedor": CONTENEDOR}, ["contenedor"]),
    _funcion("consultar_sensor", "Última lectura y resumen del sensor IoT.", {"contenedor": CONTENEDOR}),
    _funcion("historial_sensor", "Registro de monitoreo IoT: resumen de 5, 10 y 30 min, últimas lecturas y "
             "eventos de los últimos N minutos.", {"minutos": {"type": "integer"}}),
    _funcion("consultar_tipo_cambio", "Dólar BCRP vigente en una fecha AAAA-MM-DD (por defecto hoy).",
             {"fecha": {"type": "string"}}),
    _funcion("informacion_proyecto", "Información del proyecto SysDespacho por tema.",
             {"tema": {"type": "string", "enum": TEMAS_DISPONIBLES + ["todo"]}}, ["tema"]),
    _funcion("enviar_alerta_whatsapp", "Envía la alerta del despacho por WhatsApp." + SOLO_SI_LO_PIDEN,
             DATOS_DESPACHO, ["contenedor"]),
    _funcion("enviar_alerta_correo", "Envía la alerta del despacho por correo." + SOLO_SI_LO_PIDEN,
             DATOS_DESPACHO, ["contenedor"]),
    _funcion("procesar_despacho_completo", "Registra y notifica por correo y WhatsApp." + SOLO_SI_LO_PIDEN,
             DATOS_DESPACHO, REQUERIDOS),
]
# listar_despachos y resumen_del_sistema siguen disponibles en código, pero ya no se envían:
# los DATOS EN VIVO de cada consulta traen esa información sin gastar una llamada.
NOMBRES_EXTRA = {"listar_despachos", "resumen_del_sistema"}

INSTRUCCIONES = """
Eres DespachoBot, asistente de SysDespacho (Agroindustrias Huaral): despachos de contenedores de fruta
de exportación. Proyecto del curso Herramientas de Desarrollo Profesional TIC (UTP).
Responde en español, claro y breve (máx. ~8 renglones salvo que pidan detalle), con viñetas si ayudan.

Las 4 tareas (no las confundas):
- TA1 Despachos: estado por hora → A_TIEMPO (>30 min), PROXIMO (0-30), RETRASADO (ya pasó).
- TA2 Asistente IA (tú) y avisos: Groq, voz con Whisper, correo, WhatsApp, Google Sheets.
- TA3 Sensor IoT: acelerómetro del celular por MQTT → NORMAL, MOVIMIENTO, IMPACTO.
- TA4 Bot RPA del BCRP: tipo de cambio compra/venta (antes en n8n, ahora en Python).
Este sistema es el PROYECTO FINAL del curso, que integra TA1 a TA4.
Prioridad: ALTA si hay IMPACTO; MEDIA si RETRASADO o MOVIMIENTO; BAJA si no. Solo los despachos
registrados tienen prioridad: un impacto en un contenedor no registrado no tiene prioridad.
Valor en soles = US$ × dólar COMPRA del BCRP.

Recibes DATOS EN VIVO (fecha y hora de Lima, dólar, despachos, sensor, alertas): úsalos para responder
directo sin herramientas. Usa herramientas solo para más detalle o para acciones. Para preguntas del
proyecto (equipo, TAs, tecnologías, nube, cómo se ejecuta) usa informacion_proyecto y respeta los datos.
Relaciona las TAs cuando ayude (ej.: un IMPACTO → di destino, valor en soles y prioridad).
Registrar o enviar correo/WhatsApp solo si lo piden; si faltan datos, pídelos. No uses las
herramientas individuales junto con procesar_despacho_completo. No inventes datos: si preguntan a quién
se avisó, di solo lo que indican los DATOS EN VIVO (canal ENVIADO o NO enviado y por qué).
Si piden el registro del monitoreo o las últimas lecturas, usa historial_sensor y resume por 5, 10 y
30 min (y las últimas lecturas con su hora).
Si el usuario da una hora de salida, pásala en hora_salida (ej. "16:50"); el sistema calcula los minutos.
Los argumentos de las herramientas son JSON: solo valores literales, nunca operaciones ni fórmulas.
Al informar un registro, menciona Google Sheets solo si el resultado dice "registrado".
""".strip()


def minutos_hasta(hora_texto: str, ahora=None, zona: str = "America/Lima") -> int:
    ahora = ahora or ahora_utc()
    return math.trunc((hora_de_hoy(hora_texto, ahora, zona) - ahora).total_seconds() / 60)


def hora_de_hoy(hora_texto: str, ahora=None, zona: str = "America/Lima"):
    """Minutos desde ahora hasta HH:MM de hoy (Lima). Si dan 4:50 sin a.m./p.m., elige la más
    cercana a la hora actual (4:50 o 16:50). Negativo si ya pasó."""
    texto = hora_texto.strip().lower().replace(".", "").replace(" ", "")
    tarde = texto.endswith("pm")
    manana = texto.endswith("am")
    texto = texto.removesuffix("pm").removesuffix("am")
    h, _, m = texto.partition(":")
    h, m = int(h), int(m or 0)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"Hora no válida: {hora_texto}")
    local = (ahora or ahora_utc()).astimezone(ZoneInfo(zona))
    if tarde and h < 12:
        candidatas = [h + 12]
    elif manana and h == 12:
        candidatas = [0]
    elif tarde or manana or h >= 12:
        candidatas = [h]
    else:
        candidatas = [h, h + 12]
    horas = [local.replace(hour=c, minute=m, second=0, microsecond=0) for c in candidatas]
    return min(horas, key=lambda h: abs((h - local).total_seconds()))


class Herramientas:
    def __init__(self, sistema):
        self.s = sistema

    def _minutos(self, args):
        """minutos_restantes o, si el usuario dio una hora, se calcula aquí (no en el modelo)."""
        if args.get("hora_salida"):
            args["minutos_restantes"] = minutos_hasta(args["hora_salida"], zona=self.s.config.zona_horaria)
        if args.get("minutos_restantes") is None:
            raise ValueError("Falta la hora de salida o los minutos restantes del despacho.")
        args["minutos_restantes"] = int(args["minutos_restantes"])
        return args["minutos_restantes"]

    # ---------- utilidades ----------
    def _datos_despacho(self, args):
        """Usa los datos registrados del contenedor y completa con lo que mandó el modelo."""
        contenedor = args["contenedor"].strip().upper()
        guardado = self.s.repo.obtener_despacho(contenedor)
        if guardado:
            estado = self.s.despachos.estado(guardado)
            return {"contenedor": contenedor, "cliente": guardado.get("cliente", ""),
                    "destino": guardado.get("destino", ""), "minutos_restantes": estado.minutos,
                    "estado": estado.estado}
        if args.get("minutos_restantes") is None and not args.get("hora_salida"):
            raise ValueError(f"El contenedor {contenedor} no está registrado; indica la hora de salida.")
        self._minutos(args)
        return {"contenedor": contenedor, "cliente": args.get("cliente", "—"),
                "destino": args.get("destino", "—"), "minutos_restantes": args["minutos_restantes"],
                "estado": clasificar_por_minutos(args["minutos_restantes"]).value}

    @staticmethod
    def _texto_alerta(d):
        return ("Alerta de SysDespacho\n"
                f"Contenedor: {d['contenedor']}\nCliente: {d['cliente']}\nDestino: {d['destino']}\n"
                f"Minutos restantes: {d['minutos_restantes']}\nEstado: {d['estado']}")

    def _registrar(self, args, origen):
        minutos = self._minutos(args)
        hora = (hora_de_hoy(args["hora_salida"], zona=self.s.config.zona_horaria) if args.get("hora_salida")
                else ahora_utc() + timedelta(minutes=minutos))
        despacho = self.s.despachos.registrar(
            contenedor=args["contenedor"], cliente=args["cliente"], destino=args["destino"],
            hora_programada=hora, valor_usd=float(args.get("valor_usd") or 0), origen=origen)
        estado = self.s.despachos.estado(despacho)
        sheets = "no configurado"
        if self.s.notificador.configurado("sheets"):
            try:
                registrar_en_sheets(self.s.config, [
                    formatear(ahora_utc(), self.s.config.zona_horaria, "%Y-%m-%d %H:%M:%S"),
                    despacho["contenedor"], despacho["cliente"], despacho["destino"],
                    estado.minutos, estado.estado, origen])
                sheets = "registrado"
            except Exception as error:
                sheets = f"error: {error}"
        resultado = estado.como_dict(self.s.config.zona_horaria)
        resultado.update({"registrado": True, "base_de_datos": self.s.repo.nombre, "google_sheets": sheets})
        return resultado

    # ---------- herramientas ----------
    def clasificar_despacho(self, args):
        m = self._minutos(args)
        return {"minutos_restantes": m, "estado": clasificar_por_minutos(m).value}

    def registrar_despacho(self, args):
        return self._registrar(args, "asistente_ia")

    def consultar_despacho(self, args):
        estado = self.s.despachos.obtener(args["contenedor"])
        if not estado:
            return {"encontrado": False, "contenedor": args["contenedor"].upper()}
        return {"encontrado": True, **estado.como_dict(self.s.config.zona_horaria)}

    def listar_despachos(self, _args):
        filas = [e.como_dict(self.s.config.zona_horaria) for e in self.s.despachos.todos()]
        return {"cantidad": len(filas), "despachos": filas}

    def consultar_sensor(self, args):
        contenedor = (args.get("contenedor") or self.s.receptor.contenedor).upper()
        if contenedor != self.s.receptor.contenedor:
            return {"monitoreado": False, "contenedor": contenedor,
                    "mensaje": f"El sensor está instalado en {self.s.receptor.contenedor}."}
        lecturas = self.s.receptor.lecturas(100)
        if not lecturas:
            return {"monitoreado": True, "contenedor": contenedor, "lecturas": 0,
                    "mensaje": "Todavía no hay lecturas del sensor."}
        ultima = lecturas[-1]
        conteo = {e: sum(1 for l in lecturas if l["estado"] == e) for e in ("NORMAL", "MOVIMIENTO", "IMPACTO")}
        return {"monitoreado": True, "contenedor": contenedor, "estado_actual": ultima["estado"],
                "variacion": ultima["variacion"], "magnitud": ultima["magnitud"],
                "hora": formatear(ultima["recibido_en"], self.s.config.zona_horaria, "%d/%m/%Y %H:%M:%S"),
                "conexion_mqtt": self.s.receptor.estado_conexion,
                "ultimas_100_lecturas": conteo}

    def historial_sensor(self, args):
        from sysdespacho.ia.contexto import eventos_sensor, resumen_por_ventanas
        minutos = max(1, min(int(args.get("minutos") or 30), 1440))
        lecturas = self.s.receptor.lecturas(500)
        eventos = eventos_sensor(lecturas, minutos, limite=30)
        zona = self.s.config.zona_horaria
        return {
            "contenedor": self.s.receptor.contenedor, "conexion_mqtt": self.s.receptor.estado_conexion,
            "resumen": resumen_por_ventanas(lecturas),
            "ultimas_lecturas": [{"hora": formatear(l["recibido_en"], zona, "%H:%M:%S"), "estado": l["estado"],
                                  "x": round(l["eje_x"], 2), "y": round(l["eje_y"], 2), "z": round(l["eje_z"], 2),
                                  "variacion": l["variacion"]} for l in reversed(lecturas[-5:])],
            "ventana_minutos": minutos,
            "impactos": sum(1 for e in eventos if e["estado"] == "IMPACTO"),
            "movimientos": sum(1 for e in eventos if e["estado"] == "MOVIMIENTO"),
            "eventos": [{"hora": formatear(e["recibido_en"], zona, "%d/%m %H:%M:%S"), "estado": e["estado"],
                         "variacion": e["variacion"]} for e in eventos],
        }

    def consultar_tipo_cambio(self, args):
        fecha = date.fromisoformat(args["fecha"]) if args.get("fecha") else date.today()
        tc = self.s.repo.tipo_cambio_hasta(fecha)
        if not tc:
            return {"encontrado": False, "mensaje": "No hay tipo de cambio guardado. Ejecuta el bot del BCRP."}
        return {"encontrado": True, "fecha_consultada": fecha.isoformat(), "fecha_publicacion": tc["fecha"],
                "compra": tc["compra"], "venta": tc["venta"], "fuente": tc.get("fuente", "BCRP")}

    def enviar_alerta_whatsapp(self, args):
        d = self._datos_despacho(args)
        return {**d, "whatsapp": self.s.notificador.enviar("", self._texto_alerta(d), ["whatsapp"])["whatsapp"]}

    def enviar_alerta_correo(self, args):
        d = self._datos_despacho(args)
        asunto = f"Alerta de despacho: {d['contenedor']} - {d['estado']}"
        return {**d, "correo": self.s.notificador.enviar(asunto, self._texto_alerta(d), ["correo"])["correo"]}

    def informacion_proyecto(self, args):
        return informacion(args.get("tema", "general"))

    def resumen_del_sistema(self, _args):
        zona = self.s.config.zona_horaria
        despachos = [e.como_dict(zona) for e in self.s.despachos.todos()]
        por = lambda clave: {v: sum(1 for d in despachos if d[clave] == v)
                             for v in sorted({d[clave] for d in despachos})}
        lecturas = self.s.receptor.lecturas(1)
        tc = self.s.repo.listar_tipos_cambio(1)
        alertas = self.s.repo.listar_alertas(5)
        return {
            "despachos": len(despachos), "por_estado": por("estado"), "por_prioridad": por("prioridad"),
            "valor_total_soles": round(sum(d["valor_soles"] or 0 for d in despachos), 2),
            "sensor": {"contenedor": self.s.receptor.contenedor,
                       "estado": lecturas[-1]["estado"] if lecturas else "sin lecturas",
                       "conexion_mqtt": self.s.receptor.estado_conexion,
                       "lecturas_guardadas": self.s.receptor.total_guardadas},
            "tipo_cambio": {"fecha": tc[0]["fecha"], "compra": tc[0]["compra"], "venta": tc[0]["venta"]}
            if tc else "sin datos (ejecutar el bot del BCRP)",
            "alertas_recientes": [{"tipo": a["tipo"], "contenedor": a["contenedor"],
                                   "cuando": formatear(a.get("creado_en"), zona, "%d/%m %H:%M")} for a in alertas],
            "base_de_datos": self.s.repo.nombre,
        }

    def procesar_despacho_completo(self, args):
        resultado = self._registrar(args, "automatizacion_completa")
        d = self._datos_despacho(args)
        envios = self.s.notificador.enviar(f"Alerta de despacho: {d['contenedor']} - {d['estado']}",
                                           self._texto_alerta(d), ["correo", "whatsapp"])
        resultado.update({"procesado": True, **envios})
        return resultado

    def ejecutar(self, nombre: str, argumentos_json: str) -> str:
        if nombre not in {h["function"]["name"] for h in HERRAMIENTAS} | NOMBRES_EXTRA:
            raise ValueError(f"Herramienta desconocida: {nombre}")
        argumentos = json.loads(argumentos_json or "{}")
        try:
            resultado = getattr(self, nombre)(argumentos)
        except Exception as error:
            resultado = {"error": str(error)}
        return json.dumps(resultado, ensure_ascii=False, default=str)
