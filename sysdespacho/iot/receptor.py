"""Receptor MQTT del sensor (TA3), ahora guardando en la base común y disparando alertas.

Para cuidar la cuota gratuita de Firestore (20 000 escrituras/día):
- Las lecturas MOVIMIENTO/IMPACTO se guardan siempre.
- Las NORMAL se guardan si cambió el estado o pasaron N segundos desde la última guardada.
- El panel lee de un búfer en memoria, no de Firestore en cada refresco.
"""

import threading
import uuid
from collections import deque
from datetime import datetime
from typing import Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sysdespacho.iot.mensajes import MensajeInvalido, crear_mensaje_prueba, mensaje_a_lectura
from sysdespacho.tiempo import a_utc

PUERTOS = {"wss": 443, "ws": 80, "mqtts": 8883, "mqtt": 1883, "tcp": 1883}


def interpretar_url_mqtt(url: str) -> dict:
    partes = urlparse(url)
    esquema = (partes.scheme or "mqtt").lower()
    if esquema not in PUERTOS or not partes.hostname:
        raise ValueError(f"URL MQTT no válida: {url}")
    return {
        "host": partes.hostname,
        "puerto": partes.port or PUERTOS[esquema],
        "transporte": "websockets" if esquema in ("ws", "wss") else "tcp",
        "tls": esquema in ("wss", "mqtts"),
        "ruta": partes.path or "/mqtt",
    }


class ReceptorIoT:
    def __init__(self, config, repo, motor_alertas=None, max_buffer=500):
        self.config = config
        self.repo = repo
        self.motor = motor_alertas
        self.contenedor = config["IOT_CONTENEDOR"]
        self.topic = config["MQTT_TOPIC"]
        self.segundos_normales = config.entero("IOT_SEGUNDOS_ENTRE_NORMALES")
        self.zona = ZoneInfo(config.zona_horaria)
        self._lock = threading.Lock()
        self.buffer: deque = deque(maxlen=max_buffer)
        self.bitacora: deque = deque(maxlen=300)
        self._vistos: deque = deque(maxlen=5000)
        self._ultima_guardada: Optional[dict] = None
        self._ultimas: dict = {}  # última lectura de cada contenedor por el que pasó el sensor
        self.total_guardadas = 0
        self.recibidas = 0
        self.version = 0
        self.estado_conexion = "sin iniciar"
        self.cliente = None

    # ---------- Bitácora ----------
    def log(self, texto: str, nivel: str = "") -> None:
        with self._lock:
            self.bitacora.append((f"[{datetime.now(self.zona):%H:%M:%S}] {texto}", nivel))

    def lineas_bitacora(self):
        with self._lock:
            return list(self.bitacora)

    def lecturas(self, limite: int = 100):
        with self._lock:
            return list(self.buffer)[-limite:]

    def ultima_lectura_de(self, contenedor: str):
        """(True, lectura|None) si este receptor vigila ese contenedor; (False, None) si no."""
        with self._lock:
            if contenedor == self.contenedor:
                return True, (self.buffer[-1] if self.buffer else None)
            if contenedor in self._ultimas:
                return True, self._ultimas[contenedor]
            return False, None

    def asignar_contenedor(self, contenedor: str) -> bool:
        """Mueve el sensor (el celular) a otro contenedor sin reiniciar nada: las lecturas que lleguen
        desde ahora se guardan con ese código. El contenedor anterior conserva su última lectura."""
        contenedor = contenedor.strip().upper()
        if not contenedor or contenedor == self.contenedor:
            return False
        anterior = self.contenedor
        with self._lock:
            if self.buffer:
                self._ultimas[anterior] = self.buffer[-1]
            self.contenedor = contenedor
            self.buffer.clear()
            self._ultima_guardada = None
            self.total_guardadas = 0
            self.version += 1
        self.log(f"Sensor reasignado: {anterior} → {contenedor}.", "ok")
        self.cargar_historial()
        return True

    # ---------- Inicio ----------
    def cargar_historial(self, limite: int = 500) -> None:
        try:
            filas = self.repo.lecturas_recientes(self.contenedor, limite)
            total = self.repo.contar_lecturas(self.contenedor)
        except Exception as error:
            self.log(f"No se pudo leer el historial: {error}", "err")
            return
        with self._lock:
            self.buffer.extend(filas)
            self.total_guardadas = total
            self._ultima_guardada = filas[-1] if filas else None
            for f in filas:
                if f.get("timestamp_sensor") is not None:
                    self._vistos.append(f"{f['contenedor']}_{f['timestamp_sensor']}")
            self.version += 1
        self.log(f"Historial cargado desde {self.repo.nombre}: {len(filas)} lecturas (total {total}).", "ok")

    def iniciar(self, conectar: bool = True) -> None:
        self.log(f"Receptor iniciado para {self.contenedor}. Almacenamiento: {self.repo.nombre}.")
        self.cargar_historial()
        if conectar:
            self._conectar()

    def _conectar(self) -> None:
        import paho.mqtt.client as mqtt

        try:
            c = interpretar_url_mqtt(self.config["MQTT_URL"])
            cliente = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=f"sysdespacho-{uuid.uuid4().hex[:8]}",
                transport=c["transporte"], protocol=mqtt.MQTTv311, clean_session=True,
            )
            if c["transporte"] == "websockets":
                cliente.ws_set_options(path=c["ruta"])
            if c["tls"]:
                cliente.tls_set()
            cliente.reconnect_delay_set(min_delay=4, max_delay=30)
            cliente.on_connect = self._al_conectar
            cliente.on_disconnect = self._al_desconectar
            cliente.on_message = lambda _c, _u, m: self.procesar_mensaje(m.payload.decode("utf-8", "replace"))
            self.cliente = cliente
            self.estado_conexion = "conectando"
            self.log(f"Conectando a {self.config['MQTT_URL']}…")
            cliente.connect_async(c["host"], c["puerto"], keepalive=60)
            cliente.loop_start()
        except Exception as error:
            self.estado_conexion = "error"
            self.log(f"Error MQTT: {error}", "err")

    def _al_conectar(self, cliente, _u, _f, codigo, _p=None):
        if codigo == 0:
            self.estado_conexion = "conectado"
            cliente.subscribe(self.topic, qos=0)
            self.log(f"Conectado y suscrito a {self.topic}", "ok")
        else:
            self.estado_conexion = "error"
            self.log(f"No se pudo conectar. Código: {codigo}", "err")

    def _al_desconectar(self, _c, _u, _f, codigo, _p=None):
        self.estado_conexion = "reconectando"
        self.log(f"Sin conexión al broker (código {codigo}). Reconectando…", "warn")

    @property
    def conectado(self) -> bool:
        return self.cliente is not None and self.cliente.is_connected()

    # ---------- Lecturas ----------
    def _debe_guardarse(self, lectura: dict) -> bool:
        anterior = self._ultima_guardada
        if lectura["estado"] != "NORMAL" or anterior is None or anterior["estado"] != lectura["estado"]:
            return True
        transcurrido = (a_utc(lectura["recibido_en"]) - a_utc(anterior["recibido_en"])).total_seconds()
        return transcurrido >= self.segundos_normales

    def procesar_mensaje(self, texto: str) -> Optional[dict]:
        try:
            lectura = mensaje_a_lectura(texto, self.contenedor)
        except MensajeInvalido as error:
            self.log(str(error), "err")
            return None

        clave = f"{lectura['contenedor']}_{lectura['timestamp_sensor']}"
        with self._lock:
            if lectura["timestamp_sensor"] is not None and clave in self._vistos:
                return None
            self._vistos.append(clave)
            self.recibidas += 1
            guardar = self._debe_guardarse(lectura)

        if not guardar:
            return None  # NORMAL repetida: no se guarda para cuidar la cuota

        try:
            nueva = self.repo.guardar_lectura(lectura)
        except Exception as error:
            self.log(f"No se pudo guardar la lectura: {error}", "err")
            nueva = True  # igual se muestra en el panel
        with self._lock:
            if lectura["contenedor"] != self.contenedor:
                return None  # llegó justo mientras se reasignaba el sensor
            self.buffer.append(lectura)
            self._ultima_guardada = lectura
            if nueva:
                self.total_guardadas += 1
            self.version += 1
        nivel = {"IMPACTO": "imp", "MOVIMIENTO": "mov"}.get(lectura["estado"], "")
        self.log(f"Lectura: x={lectura['eje_x']:.2f}, y={lectura['eje_y']:.2f}, "
                 f"z={lectura['eje_z']:.2f}, estado={lectura['estado']}", nivel)

        if self.motor and lectura["estado"] == "IMPACTO":
            try:
                if self.motor.por_lectura(lectura):
                    self.log(f"Alerta de impacto emitida para {self.contenedor}.", "imp")
            except Exception as error:
                self.log(f"No se pudo emitir la alerta: {error}", "err")
        return lectura

    def simular(self, estado: str) -> Optional[dict]:
        mensaje = crear_mensaje_prueba(estado)
        lectura = self.procesar_mensaje(mensaje)
        if self.conectado:
            info = self.cliente.publish(self.topic, mensaje, qos=0)
            self.log(f"Lectura de prueba {estado} publicada en MQTT." if info.rc == 0
                     else f"No se pudo publicar la prueba (código {info.rc}).", "ok" if info.rc == 0 else "err")
        else:
            self.log(f"Lectura de prueba {estado} registrada solo en el panel (broker no conectado).", "warn")
        return lectura
