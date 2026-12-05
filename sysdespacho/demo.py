"""Datos de demostración para la presentación.

    python -m sysdespacho.demo            → crea 5 despachos y trae el tipo de cambio
    python -m sysdespacho.demo --borrar   → elimina los despachos de demostración
"""

import sys
from datetime import timedelta

from sysdespacho.tiempo import ahora_utc

DESPACHOS = [
    # contenedor, cliente, destino, minutos desde ahora, valor US$
    ("CONT-001", "Frutas del Norte SAC", "Puerto del Callao", 45, 25000),   # tiene el sensor
    ("CONT-002", "Agroexport Andina", "Puerto de Paita", 15, 18500),       # PROXIMO
    ("CONT-003", "Pacific Berries", "Puerto de Chancay", -20, 31200),      # RETRASADO
    ("CONT-004", "Mango Export Perú", "Puerto del Callao", 180, 12800),    # A_TIEMPO
    ("CONT-005", "Arándanos Huaral", "Puerto de Paita", 95, 22400),        # A_TIEMPO
]


def cargar(sistema, traer_tipo_cambio: bool = True) -> dict:
    ahora = ahora_utc()
    for contenedor, cliente, destino, minutos, valor in DESPACHOS:
        sistema.despachos.registrar(contenedor=contenedor, cliente=cliente, destino=destino,
                                    hora_programada=ahora + timedelta(minutes=minutos),
                                    valor_usd=valor, origen="demo")
    resultado = {"despachos": len(DESPACHOS), "tipo_cambio": "ya había datos"}
    if traer_tipo_cambio and not sistema.repo.listar_tipos_cambio(1):
        try:
            r = sistema.bot_bcrp.ejecutar(dias=30)
            sistema.repo.guardar_tipos_cambio(r.registros)
            resultado["tipo_cambio"] = f"{len(r.registros)} fechas del BCRP"
        except Exception as error:
            resultado["tipo_cambio"] = f"no se pudo traer: {error}"
    sistema.despachos.invalidar_cache()
    return resultado


def borrar(sistema) -> int:
    n = 0
    for d in sistema.repo.listar_despachos():
        if d.get("origen") == "demo":
            sistema.repo.eliminar_despacho(d["contenedor"])
            n += 1
    return n


def main():
    from sysdespacho.sistema import crear_sistema

    sistema = crear_sistema(conectar_mqtt=False, vigilar_retrasos=False)
    if "--borrar" in sys.argv:
        print(f"Despachos de demostración eliminados: {borrar(sistema)}")
    else:
        print(cargar(sistema), "→", sistema.repo.nombre)


if __name__ == "__main__":
    main()
