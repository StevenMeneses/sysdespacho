"""Canales de notificación de SysDespacho-IA (TA2): correo, WhatsApp y Google Sheets."""

import smtplib
import ssl
from email.message import EmailMessage

import requests


class CanalNoConfigurado(RuntimeError):
    pass


def _exigir(config, *claves):
    faltan = [c for c in claves if not config[c]]
    if faltan:
        raise CanalNoConfigurado(f"Falta configurar {', '.join(faltan)}.")


def enviar_correo(config, asunto: str, texto: str) -> dict:
    """Gmail SMTP con contraseña de aplicación."""
    _exigir(config, "SMTP_HOST", "SMTP_USER", "SMTP_APP_PASSWORD", "ALERT_EMAIL_TO")
    mensaje = EmailMessage()
    mensaje["From"] = config["SMTP_USER"]
    mensaje["To"] = config["ALERT_EMAIL_TO"]
    mensaje["Subject"] = asunto
    mensaje.set_content(texto)
    with smtplib.SMTP(config["SMTP_HOST"], int(config["SMTP_PORT"]), timeout=30) as servidor:
        servidor.starttls(context=ssl.create_default_context())
        servidor.login(config["SMTP_USER"], config["SMTP_APP_PASSWORD"])
        servidor.send_message(mensaje)
    return {"enviado": True, "canal": "correo"}


def enviar_whatsapp(config, texto: str, sesion_http=None) -> dict:
    """WhatsApp mediante WAHA (WhatsApp HTTP API)."""
    _exigir(config, "WAHA_URL", "WAHA_API_KEY", "WHATSAPP_TO")
    numero = "".join(c for c in config["WHATSAPP_TO"] if c.isdigit())
    http = sesion_http or requests
    respuesta = http.post(
        f"{config['WAHA_URL'].rstrip('/')}/api/sendText",
        headers={"Accept": "application/json", "Content-Type": "application/json",
                 "X-Api-Key": config["WAHA_API_KEY"]},
        json={"chatId": f"{numero}@c.us", "text": texto, "session": config["WAHA_SESSION"]},
        timeout=30,
    )
    respuesta.raise_for_status()
    return {"enviado": True, "canal": "whatsapp", "codigo_http": respuesta.status_code}


def registrar_en_sheets(config, fila: list) -> dict:
    """Agrega una fila en la pestaña configurada de Google Sheets."""
    _exigir(config, "GOOGLE_CREDENTIALS_FILE", "GOOGLE_SHEET_ID", "GOOGLE_WORKSHEET")
    import gspread
    from google.oauth2.service_account import Credentials

    credenciales = Credentials.from_service_account_file(
        config["GOOGLE_CREDENTIALS_FILE"], scopes=["https://www.googleapis.com/auth/spreadsheets"]
    )
    hoja = gspread.authorize(credenciales).open_by_key(config["GOOGLE_SHEET_ID"]).worksheet(
        config["GOOGLE_WORKSHEET"]
    )
    hoja.append_row(fila, value_input_option="USER_ENTERED")
    return {"registrado": True, "canal": "google_sheets"}


class Notificador:
    """Envía por varios canales y nunca lanza excepción: devuelve el resultado por canal."""

    def __init__(self, config, enviar_correo_fn=enviar_correo, enviar_whatsapp_fn=enviar_whatsapp):
        self.config = config
        self._correo = enviar_correo_fn
        self._whatsapp = enviar_whatsapp_fn

    def configurado(self, canal: str) -> bool:
        claves = {
            "correo": ("SMTP_HOST", "SMTP_USER", "SMTP_APP_PASSWORD", "ALERT_EMAIL_TO"),
            "whatsapp": ("WAHA_URL", "WAHA_API_KEY", "WHATSAPP_TO"),
            "sheets": ("GOOGLE_CREDENTIALS_FILE", "GOOGLE_SHEET_ID", "GOOGLE_WORKSHEET"),
        }[canal]
        return all(self.config[c] for c in claves)

    def enviar(self, asunto: str, texto: str, canales=None) -> dict:
        resultado = {}
        for canal in canales or self.config.canales_alerta:
            try:
                if canal == "correo":
                    self._correo(self.config, asunto, texto)
                elif canal == "whatsapp":
                    self._whatsapp(self.config, texto)
                else:
                    raise CanalNoConfigurado(f"Canal desconocido: {canal}")
                resultado[canal] = "enviado"
            except CanalNoConfigurado as error:
                resultado[canal] = f"no configurado ({error})"
            except Exception as error:  # SMTP, red, WAHA caído…
                resultado[canal] = f"error: {error}"
        return resultado
