"""Clasificación de despachos por tiempo (TA1).

- Más de 30 minutos  → A_TIEMPO
- Entre 0 y 30       → PROXIMO
- Hora ya pasada     → RETRASADO
"""

import math
from datetime import datetime
from enum import Enum

LIMITE_PROXIMO = 30


class EstadoDespacho(str, Enum):
    A_TIEMPO = "A_TIEMPO"
    PROXIMO = "PROXIMO"
    RETRASADO = "RETRASADO"

    def __str__(self) -> str:
        return self.value


def clasificar_por_minutos(minutos_restantes: float, limite: int = LIMITE_PROXIMO) -> EstadoDespacho:
    if minutos_restantes > limite:
        return EstadoDespacho.A_TIEMPO
    if minutos_restantes >= 0:
        return EstadoDespacho.PROXIMO
    return EstadoDespacho.RETRASADO


def minutos_restantes(hora_programada: datetime, ahora: datetime) -> int:
    """Minutos que faltan; trunca hacia cero como ``Duration.toMinutes()`` de Java."""
    return math.trunc((hora_programada - ahora).total_seconds() / 60)


def clasificar(hora_programada: datetime, ahora: datetime, limite: int = LIMITE_PROXIMO) -> EstadoDespacho:
    return clasificar_por_minutos(minutos_restantes(hora_programada, ahora), limite)
