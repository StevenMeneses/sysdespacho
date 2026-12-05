"""Contrato de almacenamiento y una implementación en memoria (para pruebas y modo demo).

Colecciones:
- despachos   (id = contenedor)
- sensores/{contenedor}/lecturas (id = contenedor_timestampSensor) ← sensor IoT
- tipo_cambio (id = AAAA-MM-DD)                 ← bot BCRP
- alertas     (id = clave única de la alerta)
"""

import threading
from copy import deepcopy
from datetime import date
from typing import List, Optional


class Repositorio:
    nombre = "abstracto"
    en_la_nube = False

    # Despachos
    def guardar_despacho(self, despacho: dict) -> None: raise NotImplementedError
    def obtener_despacho(self, contenedor: str) -> Optional[dict]: raise NotImplementedError
    def listar_despachos(self, limite: int = 200) -> List[dict]: raise NotImplementedError
    def eliminar_despacho(self, contenedor: str) -> None: raise NotImplementedError

    # Lecturas IoT
    def guardar_lectura(self, lectura: dict) -> bool: raise NotImplementedError
    def lecturas_recientes(self, contenedor: str, limite: int = 100) -> List[dict]: raise NotImplementedError
    def contar_lecturas(self, contenedor: str) -> int: raise NotImplementedError

    # Tipo de cambio
    def guardar_tipos_cambio(self, registros: List[dict]) -> int: raise NotImplementedError
    def tipo_cambio_hasta(self, fecha: date) -> Optional[dict]: raise NotImplementedError
    def listar_tipos_cambio(self, limite: int = 60) -> List[dict]: raise NotImplementedError

    # Alertas
    def registrar_alerta(self, clave: str, alerta: dict) -> bool: raise NotImplementedError
    def actualizar_alerta(self, clave: str, cambios: dict) -> None: raise NotImplementedError
    def listar_alertas(self, limite: int = 50) -> List[dict]: raise NotImplementedError


def id_lectura(lectura: dict) -> Optional[str]:
    if lectura.get("timestamp_sensor") is None:
        return None
    return f"{lectura['contenedor']}_{lectura['timestamp_sensor']}"


class RepositorioMemoria(Repositorio):
    nombre = "Memoria (modo demo, se borra al reiniciar)"
    en_la_nube = False

    def __init__(self):
        self._lock = threading.Lock()
        self._despachos = {}
        self._lecturas = {}
        self._contador = 0
        self._tipos = {}
        self._alertas = {}

    def guardar_despacho(self, despacho):
        with self._lock:
            self._despachos[despacho["contenedor"]] = deepcopy(despacho)

    def obtener_despacho(self, contenedor):
        with self._lock:
            d = self._despachos.get(contenedor)
            return deepcopy(d) if d else None

    def listar_despachos(self, limite=200):
        with self._lock:
            filas = sorted(self._despachos.values(), key=lambda d: d["hora_programada"])
            return deepcopy(filas[:limite])

    def eliminar_despacho(self, contenedor):
        with self._lock:
            self._despachos.pop(contenedor, None)

    def guardar_lectura(self, lectura):
        with self._lock:
            clave = id_lectura(lectura)
            if clave is None:
                self._contador += 1
                clave = f"auto_{self._contador}"
            if clave in self._lecturas:
                return False
            self._lecturas[clave] = deepcopy(lectura)
            return True

    def lecturas_recientes(self, contenedor, limite=100):
        with self._lock:
            filas = [l for l in self._lecturas.values() if l["contenedor"] == contenedor]
            filas.sort(key=lambda l: l["recibido_en"])
            return deepcopy(filas[-limite:])

    def contar_lecturas(self, contenedor):
        with self._lock:
            return sum(1 for l in self._lecturas.values() if l["contenedor"] == contenedor)

    def guardar_tipos_cambio(self, registros):
        with self._lock:
            for r in registros:
                self._tipos[r["fecha"]] = deepcopy(r)
            return len(registros)

    def tipo_cambio_hasta(self, fecha):
        with self._lock:
            validas = [f for f in self._tipos if f <= fecha.isoformat()]
            return deepcopy(self._tipos[max(validas)]) if validas else None

    def listar_tipos_cambio(self, limite=60):
        with self._lock:
            filas = sorted(self._tipos.values(), key=lambda r: r["fecha"], reverse=True)
            return deepcopy(filas[:limite])

    def registrar_alerta(self, clave, alerta):
        with self._lock:
            if clave in self._alertas:
                return False
            self._alertas[clave] = deepcopy(alerta)
            return True

    def actualizar_alerta(self, clave, cambios):
        with self._lock:
            if clave in self._alertas:
                self._alertas[clave].update(deepcopy(cambios))

    def listar_alertas(self, limite=50):
        with self._lock:
            filas = sorted(self._alertas.values(), key=lambda a: a["creado_en"], reverse=True)
            return deepcopy(filas[:limite])
