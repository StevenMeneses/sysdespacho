"""Utilidades de fecha y hora (todo se guarda en UTC y se muestra en hora de Lima)."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def a_utc(fecha: datetime, zona: str = "America/Lima") -> datetime:
    """Convierte a UTC; si la fecha no tiene zona, se asume la hora local de ``zona``."""
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=ZoneInfo(zona))
    return fecha.astimezone(timezone.utc)


def a_local(fecha, zona: str = "America/Lima") -> datetime:
    if isinstance(fecha, str):
        fecha = datetime.fromisoformat(fecha.replace("Z", "+00:00"))
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(ZoneInfo(zona))


def formatear(fecha, zona: str = "America/Lima", formato: str = "%d/%m/%Y %H:%M") -> str:
    return a_local(fecha, zona).strftime(formato) if fecha else "—"
