"""Mensajes con el formato de Sensor Spot y lecturas de prueba (TA3)."""

import json
import math
import random
import time
from datetime import datetime
from typing import Optional

from sysdespacho.iot.clasificacion import GRAVEDAD, clasificar_movimiento
from sysdespacho.tiempo import ahora_utc

TIPO_SIMULACION = "simulacion.panel_web"


class MensajeInvalido(ValueError):
    pass


def _numero(valor) -> Optional[float]:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def mensaje_a_lectura(texto: str, contenedor: str, ahora: Optional[datetime] = None) -> dict:
    try:
        datos = json.loads(texto)
    except (json.JSONDecodeError, TypeError) as error:
        raise MensajeInvalido(f"Mensaje inválido: {error}") from error
    valores = datos.get("values") if isinstance(datos, dict) else None
    if not isinstance(valores, list) or len(valores) < 3:
        raise MensajeInvalido("Mensaje inválido: La lectura no contiene los tres ejes")
    ejes = [_numero(v) for v in valores[:3]]
    if any(e is None for e in ejes):
        raise MensajeInvalido("Mensaje inválido: valores no numéricos")
    x, y, z = ejes
    c = clasificar_movimiento(x, y, z)
    marca = _numero(datos.get("timestamp"))
    return {
        "contenedor": contenedor,
        "tipo_sensor": str(datos.get("type") or "sensor_desconocido"),
        "eje_x": x, "eje_y": y, "eje_z": z,
        "magnitud": c["magnitud"], "variacion": c["variacion"], "estado": c["estado"],
        "timestamp_sensor": int(marca) if marca is not None else None,
        "recibido_en": ahora or ahora_utc(),
    }


def crear_mensaje_prueba(estado: str, aleatorio=random) -> str:
    r = aleatorio.uniform
    if estado == "IMPACTO":
        z = GRAVEDAD + r(3, 5)
    elif estado == "MOVIMIENTO":
        z = GRAVEDAD + r(0.9, 2.0)
    else:
        z = r(9.66, 9.86)
    return json.dumps({
        "type": TIPO_SIMULACION,
        "values": [round(r(-0.3, 0.3), 2), round(r(-0.3, 0.3), 2), round(z, 2)],
        "timestamp": int(time.time() * 1_000_000) + aleatorio.randrange(1000),
    })
