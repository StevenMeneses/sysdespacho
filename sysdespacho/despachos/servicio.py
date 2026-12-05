"""Lógica que une las cuatro TAs alrededor de un despacho."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional

from sysdespacho.despachos.clasificador import EstadoDespacho, clasificar, minutos_restantes
from sysdespacho.tiempo import a_local, a_utc, ahora_utc

PRIORIDADES = {
    "ALTA": "Revisar la carga: el sensor detectó un impacto.",
    "MEDIA": "Atención: despacho retrasado o con movimiento.",
    "BAJA": "Todo en orden.",
}


def prioridad(estado_tiempo: str, estado_sensor: Optional[str]) -> str:
    if estado_sensor == "IMPACTO":
        return "ALTA"
    if estado_tiempo == EstadoDespacho.RETRASADO or estado_sensor == "MOVIMIENTO":
        return "MEDIA"
    return "BAJA"


def nuevo_despacho(contenedor: str, cliente: str, destino: str, hora_programada: datetime,
                   valor_usd: float = 0.0, origen: str = "panel", zona: str = "America/Lima") -> dict:
    contenedor = contenedor.strip().upper()
    if not contenedor:
        raise ValueError("El código del contenedor es obligatorio.")
    if valor_usd < 0:
        raise ValueError("El valor en dólares no puede ser negativo.")
    return {
        "contenedor": contenedor,
        "cliente": cliente.strip(),
        "destino": destino.strip(),
        "hora_programada": a_utc(hora_programada, zona),
        "valor_usd": float(valor_usd),
        "origen": origen,
        "creado_en": ahora_utc(),
    }


@dataclass
class EstadoCompleto:
    despacho: dict
    minutos: int
    estado: str
    estado_sensor: Optional[str]
    ultima_lectura: Optional[dict]
    tipo_cambio: Optional[dict]
    valor_soles: Optional[float]
    prioridad: str

    def como_dict(self, zona: str = "America/Lima") -> dict:
        d = self.despacho
        return {
            "contenedor": d["contenedor"],
            "cliente": d.get("cliente", ""),
            "destino": d.get("destino", ""),
            "hora_programada": a_local(d["hora_programada"], zona).strftime("%d/%m/%Y %H:%M"),
            "minutos_restantes": self.minutos,
            "estado": self.estado,
            "estado_sensor": self.estado_sensor or "SIN_SENSOR",
            "valor_usd": round(d.get("valor_usd", 0.0), 2),
            "tipo_cambio_compra": self.tipo_cambio["compra"] if self.tipo_cambio else None,
            "fecha_tipo_cambio": self.tipo_cambio["fecha"] if self.tipo_cambio else None,
            "valor_soles": self.valor_soles,
            "prioridad": self.prioridad,
        }


class ServicioDespachos:
    """Combina despachos (TA1), tipo de cambio (TA4) y sensor (TA3)."""

    def __init__(self, repo, zona: str = "America/Lima", minutos_sensor_vigente: int = 10,
                 ultima_lectura_en_memoria=None, segundos_cache_tc: int = 300):
        self.repo = repo
        self.zona = zona
        self.vigencia_sensor = timedelta(minutes=minutos_sensor_vigente)
        # Función contenedor -> última lectura (o None si ese contenedor no tiene sensor
        # en este servidor). Evita leer Firestore en cada refresco del panel.
        self.ultima_lectura_en_memoria = ultima_lectura_en_memoria
        self._cache_tc = (None, [])  # (momento, lista ordenada desc)
        self.version = 0  # sube con cada cambio: las páginas lo usan para refrescar sus cachés
        self._segundos_cache_tc = segundos_cache_tc

    # ---------- caché del tipo de cambio ----------
    def _tipos_cambio(self):
        momento, filas = self._cache_tc
        if momento is None or (ahora_utc() - momento).total_seconds() > self._segundos_cache_tc:
            filas = self.repo.listar_tipos_cambio(400)  # ~1 año de días hábiles, 1 sola consulta
            self._cache_tc = (ahora_utc(), filas)
        return filas

    def invalidar_cache(self):
        self._cache_tc = (None, [])
        self.version += 1

    def _tc_hasta(self, fecha):
        objetivo = fecha.isoformat()
        for fila in self._tipos_cambio():  # ordenadas de la más reciente a la más antigua
            if fila["fecha"] <= objetivo:
                return fila
        return None

    def _ultima_lectura(self, contenedor):
        if self.ultima_lectura_en_memoria is not None:
            # El sistema tiene un solo sensor: los demás contenedores no tienen lecturas,
            # así que no se consulta la base por ellos.
            _vigilado, lectura = self.ultima_lectura_en_memoria(contenedor)
            return lectura
        lecturas = self.repo.lecturas_recientes(contenedor, limite=1)
        return lecturas[-1] if lecturas else None

    def registrar(self, **datos) -> dict:
        despacho = nuevo_despacho(zona=self.zona, **datos)
        self.repo.guardar_despacho(despacho)
        self.version += 1
        return despacho

    def valorizar(self, despacho: dict):
        """Valor en soles con el tipo de cambio COMPRA publicado hasta la fecha del despacho."""
        fecha = a_local(despacho["hora_programada"], self.zona).date()
        tc = self._tc_hasta(fecha)
        if not tc or not despacho.get("valor_usd"):
            return tc, None
        return tc, round(despacho["valor_usd"] * tc["compra"], 2)

    def estado(self, despacho: dict, ahora: Optional[datetime] = None) -> EstadoCompleto:
        ahora = ahora or ahora_utc()
        minutos = minutos_restantes(a_utc(despacho["hora_programada"]), ahora)
        estado = clasificar(a_utc(despacho["hora_programada"]), ahora).value

        ultima = self._ultima_lectura(despacho["contenedor"])
        estado_sensor = None
        if ultima and ahora - a_utc(ultima["recibido_en"]) <= self.vigencia_sensor:
            estado_sensor = ultima["estado"]

        tc, soles = self.valorizar(despacho)
        return EstadoCompleto(despacho, minutos, estado, estado_sensor, ultima, tc, soles,
                              prioridad(estado, estado_sensor))

    def obtener(self, contenedor: str) -> Optional[EstadoCompleto]:
        despacho = self.repo.obtener_despacho(contenedor.strip().upper())
        return self.estado(despacho) if despacho else None

    def todos(self, ahora: Optional[datetime] = None) -> List[EstadoCompleto]:
        return [self.estado(d, ahora) for d in self.repo.listar_despachos()]
