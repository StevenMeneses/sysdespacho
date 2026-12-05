"""Clasificación de lecturas del acelerómetro.

Es la misma regla de ``iot_backend/clasificacion.py`` del proyecto SysDespacho-IA.
"""

import math

GRAVEDAD = 9.81
LIMITE_MOVIMIENTO = 0.75
LIMITE_IMPACTO = 2.50
ESTADOS = ("NORMAL", "MOVIMIENTO", "IMPACTO")
COLORES = {"NORMAL": "#22C55E", "MOVIMIENTO": "#F59E0B", "IMPACTO": "#EF4444"}


def clasificar_movimiento(x: float, y: float, z: float) -> dict:
    magnitud = math.sqrt(x ** 2 + y ** 2 + z ** 2)
    variacion = abs(magnitud - GRAVEDAD)

    if variacion >= LIMITE_IMPACTO:
        estado = "IMPACTO"
    elif variacion >= LIMITE_MOVIMIENTO:
        estado = "MOVIMIENTO"
    else:
        estado = "NORMAL"

    return {
        "magnitud": round(magnitud, 4),
        "variacion": round(variacion, 4),
        "estado": estado,
    }


def indice_riesgo(variacion: float) -> int:
    """Porcentaje de riesgo (0-100) respecto del límite de impacto."""
    return min(100, round(variacion / LIMITE_IMPACTO * 100))
