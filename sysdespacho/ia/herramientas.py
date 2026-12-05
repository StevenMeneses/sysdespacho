"""Herramientas (function calling) de DespachoBot: las 5 originales de la TA2 más
las nuevas que consultan despachos, sensor y tipo de cambio."""

import json
from datetime import date, timedelta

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


CONTENEDOR = {"type": "string", "description": "Código del contenedor, por ejemplo CONT-001."}
CLIENTE = {"type": "string", "description": "Nombre del cliente."}
DESTINO = {"type": "string", "description": "Destino del despacho."}
MINUTOS = {"type": "integer", "description": "Minutos antes de la hora programada. Negativo si ya pasó."}
VALOR = {"type": "number", "description": "Valor del despacho en dólares (opcional)."}
DATOS_DESPACHO = {"contenedor": CONTENEDOR, "cliente": CLIENTE, "destino": DESTINO,
                  "minutos_restantes": MINUTOS, "valor_usd": VALOR}
REQUERIDOS = ["contenedor", "cliente", "destino", "minutos_restantes"]

HERRAMIENTAS = [
    _funcion("clasificar_despacho", "Clasifica un despacho según los minutos restantes. No registra nada.",
             {"minutos_restantes": MINUTOS}, ["minutos_restantes"]),
    _funcion("registrar_despacho",
             "Registra un despacho en la base de datos (y en Google Sheets si está configurado). "
             "Usar solo cuando el usuario pida guardar o registrar.", DATOS_DESPACHO, REQUERIDOS),
    _funcion("consultar_despacho",
             "Devuelve el estado completo de un despacho registrado: estado por hora, estado del "
             "sensor, valor en dólares y en soles, y prioridad.", {"contenedor": CONTENEDOR}, ["contenedor"]),
    _funcion("listar_despachos", "Lista los despachos registrados con su estado y prioridad."),
    _funcion("consultar_sensor",
             "Devuelve la última lectura del sensor IoT (NORMAL, MOVIMIENTO o IMPACTO) del contenedor "
             "monitoreado y un resumen reciente.", {"contenedor": CONTENEDOR}),
    _funcion("consultar_tipo_cambio",
             "Devuelve el tipo de cambio interbancario del BCRP (compra y venta) vigente en una fecha.",
             {"fecha": {"type": "string", "description": "Fecha AAAA-MM-DD. Si se omite, hoy."}}),
    _funcion("enviar_alerta_whatsapp",
             "Envía una alerta del despacho por WhatsApp. Usar solo si el usuario lo pide expresamente.",
             DATOS_DESPACHO, ["contenedor"]),
    _funcion("enviar_alerta_correo",
             "Envía una alerta del despacho por correo. Usar solo si el usuario lo pide expresamente.",
             DATOS_DESPACHO, ["contenedor"]),
    _funcion("informacion_proyecto",
             "Explica el proyecto SysDespacho: qué es, el equipo, cada tarea (TA1 a TA4), cómo se "
             "integran, la base de datos en la nube, tecnologías, cómo ejecutarlo y seguridad. Usar "
             "para cualquier pregunta sobre el proyecto, el curso o cómo funciona algo.",
             {"tema": {"type": "string", "enum": TEMAS_DISPONIBLES + ["todo"],
                       "description": "Tema a consultar; 'todo' para un panorama completo."}}, ["tema"]),
    _funcion("resumen_del_sistema",
             "Cifras en vivo del sistema: despachos por estado y prioridad, valor total en soles, "
             "sensor, último tipo de cambio y alertas recientes."),
    _funcion("procesar_despacho_completo",
             "Registra el despacho y notifica por correo y WhatsApp. Usar solo si el usuario pide "
             "expresamente el proceso completo.", DATOS_DESPACHO, REQUERIDOS),
]

INSTRUCCIONES = """
Eres DespachoBot, el asistente de SysDespacho (Agroindustrias Huaral): controla despachos de
contenedores de exportación y fue hecho como proyecto del curso Herramientas de Desarrollo Profesional
TIC de la UTP. Responde siempre en español, claro, amable y breve (máximo unos 8 renglones salvo que
pidan detalle). Usa viñetas cuando ayuden.

Estados por tiempo: A_TIEMPO (> 30 min), PROXIMO (0 a 30 min), RETRASADO (ya pasó).
Sensor IoT: NORMAL, MOVIMIENTO, IMPACTO. Prioridad: ALTA si hay IMPACTO; MEDIA si está RETRASADO o
con MOVIMIENTO; BAJA en otro caso. Valor en soles = US$ × tipo de cambio COMPRA del BCRP.

Cómo decidir:
- Preguntas sobre el proyecto, el equipo, las TAs, tecnologías, la nube o cómo se ejecuta →
  informacion_proyecto (elige el tema; 'todo' si piden un panorama). Responde con ese contenido.
- “¿Cómo va todo?”, totales o cifras del día → resumen_del_sistema.
- Un contenedor concreto → consultar_despacho. Sensor → consultar_sensor. Dólar → consultar_tipo_cambio.
- Registrar, enviar correo o WhatsApp: solo si el usuario lo pide expresamente. Si para registrar
  falta contenedor, cliente, destino o minutos restantes, pídelos.
- No uses las herramientas individuales junto con procesar_despacho_completo (duplicaría avisos).
- No inventes datos. Si algo no está en las herramientas, dilo con honestidad.
""".strip()


class Herramientas:
    def __init__(self, sistema):
        self.s = sistema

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
        if "minutos_restantes" not in args:
            raise ValueError(f"El contenedor {contenedor} no está registrado; indica los minutos restantes.")
        return {"contenedor": contenedor, "cliente": args.get("cliente", "—"),
                "destino": args.get("destino", "—"), "minutos_restantes": args["minutos_restantes"],
                "estado": clasificar_por_minutos(args["minutos_restantes"]).value}

    @staticmethod
    def _texto_alerta(d):
        return ("Alerta de SysDespacho\n"
                f"Contenedor: {d['contenedor']}\nCliente: {d['cliente']}\nDestino: {d['destino']}\n"
                f"Minutos restantes: {d['minutos_restantes']}\nEstado: {d['estado']}")

    def _registrar(self, args, origen):
        hora = ahora_utc() + timedelta(minutes=int(args["minutos_restantes"]))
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
        m = args["minutos_restantes"]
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
        if nombre not in {h["function"]["name"] for h in HERRAMIENTAS}:
            raise ValueError(f"Herramienta desconocida: {nombre}")
        argumentos = json.loads(argumentos_json or "{}")
        try:
            resultado = getattr(self, nombre)(argumentos)
        except Exception as error:
            resultado = {"error": str(error)}
        return json.dumps(resultado, ensure_ascii=False, default=str)
