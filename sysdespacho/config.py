"""Configuración única del sistema.

Orden de lectura: variables de entorno (incluido ``.env``), luego los
*secrets* de Streamlit y, al final, los valores por defecto.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

from dotenv import load_dotenv

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ_PROYECTO / ".env")

POR_DEFECTO = {
    # Datos
    "DATOS_BACKEND": "",  # firestore | memoria (vacío = automático)
    "FIREBASE_CREDENTIALS": "",  # ruta al .json de la cuenta de servicio
    "FIREBASE_CREDENTIALS_JSON": "",  # o su contenido (para Streamlit Cloud)
    "ZONA_HORARIA": "America/Lima",
    # TA1 · Despachos
    "MINUTOS_PROXIMO": "30",
    # TA2 · IA
    "GROQ_API_KEY": "",
    "GROQ_MODEL": "openai/gpt-oss-120b",
    "GROQ_MODEL_RESPALDO": "openai/gpt-oss-20b",
    "GROQ_AUDIO_MODEL": "whisper-large-v3-turbo",
    # TA4 · Tipo de cambio
    "BCRP_URL": "https://estadisticas.bcrp.gob.pe",
    "BCRP_SERIE_COMPRA": "PD04637PD",
    "BCRP_SERIE_VENTA": "PD04638PD",
    "BCRP_MINIMO_FECHAS": "10",
    "BCRP_DIAS": "30",
    "CARPETA_SALIDA": "salida",
    # TA3 · IoT
    "MQTT_URL": "wss://broker.hivemq.com:8884/mqtt",
    "MQTT_TOPIC": "sysdespacho/grupo4tic/tafinal/acelerometro",
    "IOT_CONTENEDOR": "CONT-001",
    "IOT_SEGUNDOS_ENTRE_NORMALES": "10",
    # Alertas automáticas
    "ALERTAS_AUTOMATICAS": "true",
    "ALERTA_CANALES": "correo,whatsapp",
    "ALERTAS_INTERVALO_SEGUNDOS": "120",
    "MINUTOS_ENTRE_ALERTAS_IMPACTO": "5",
    # Notificaciones (las mismas variables de SysDespacho-IA)
    "SMTP_HOST": "smtp.gmail.com",
    "SMTP_PORT": "587",
    "SMTP_USER": "",
    "SMTP_APP_PASSWORD": "",
    "ALERT_EMAIL_TO": "",
    "WAHA_URL": "",
    "WAHA_API_KEY": "",
    "WAHA_SESSION": "default",
    "WHATSAPP_TO": "",
    "GOOGLE_CREDENTIALS_FILE": "",
    "GOOGLE_SHEET_ID": "",
    "GOOGLE_WORKSHEET": "Despachos",
}


def _a_bool(texto: str) -> bool:
    return str(texto).strip().lower() in ("1", "true", "si", "sí", "yes", "on")


@dataclass
class Config:
    valores: dict = field(default_factory=dict)

    def __getitem__(self, clave: str) -> str:
        return self.valores.get(clave, POR_DEFECTO.get(clave, ""))

    def get(self, clave: str, defecto: str = "") -> str:
        valor = self[clave]
        return valor if valor != "" else defecto

    def entero(self, clave: str) -> int:
        return int(self[clave])

    def booleano(self, clave: str) -> bool:
        return _a_bool(self[clave])

    @property
    def zona_horaria(self) -> str:
        return self["ZONA_HORARIA"]

    @property
    def canales_alerta(self):
        return [c.strip() for c in self["ALERTA_CANALES"].split(",") if c.strip()]

    def ruta_credenciales_firebase(self) -> Optional[Path]:
        """Ruta configurada o, si no hay, el primer ``*firebase-adminsdk*.json``
        encontrado en la carpeta del proyecto o en la carpeta superior."""
        if self["FIREBASE_CREDENTIALS"]:
            ruta = Path(self["FIREBASE_CREDENTIALS"])
            if not ruta.is_absolute():
                ruta = RAIZ_PROYECTO / ruta
            return ruta if ruta.exists() else None
        for carpeta in (RAIZ_PROYECTO, RAIZ_PROYECTO.parent):
            encontrados = sorted(carpeta.glob("*firebase-adminsdk*.json"))
            if encontrados:
                return encontrados[0]
        return None

    @property
    def tiene_firebase(self) -> bool:
        return bool(self["FIREBASE_CREDENTIALS_JSON"]) or self.ruta_credenciales_firebase() is not None

    @property
    def backend_datos(self) -> str:
        if self["DATOS_BACKEND"]:
            return self["DATOS_BACKEND"].lower()
        return "firestore" if self.tiene_firebase else "memoria"


def cargar_config(secretos: Optional[Mapping] = None) -> Config:
    valores = {}
    secretos = secretos or {}
    for clave in POR_DEFECTO:
        if os.getenv(clave):
            valores[clave] = os.environ[clave]
            continue
        try:
            if clave in secretos and secretos[clave] not in (None, ""):
                valor = secretos[clave]
                # En secrets.toml la cuenta de servicio puede ir como tabla.
                if isinstance(valor, Mapping):
                    import json
                    valor = json.dumps(dict(valor))
                valores[clave] = str(valor)
        except Exception:
            pass
    return Config(valores)
