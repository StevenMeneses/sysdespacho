from pathlib import Path

from sysdespacho.tipo_cambio.bcrp import BotTipoCambio
from sysdespacho.tipo_cambio.excel import excel_tipo_cambio, excel_verificacion


def crear_bot(config) -> BotTipoCambio:
    return BotTipoCambio(
        base_url=config["BCRP_URL"],
        serie_compra=config["BCRP_SERIE_COMPRA"],
        serie_venta=config["BCRP_SERIE_VENTA"],
        minimo_fechas=config.entero("BCRP_MINIMO_FECHAS"),
    )


def ejecutar_y_guardar(bot, repo, inicio=None, fin=None, dias=30, carpeta=None, zona="America/Lima"):
    """Ejecuta el bot, guarda en la base y (opcional) escribe los dos Excel en ``carpeta``."""
    resultado = bot.ejecutar(inicio=inicio, fin=fin, dias=dias)
    repo.guardar_tipos_cambio(resultado.registros)
    archivos = {}
    if carpeta:
        carpeta = Path(carpeta)
        carpeta.mkdir(parents=True, exist_ok=True)
        sello = resultado.consultado_en.strftime("%Y%m%d_%H%M%S")
        archivos["tipo_cambio"] = carpeta / f"tipo_cambio_bcrp_sysdespacho_{sello}.xlsx"
        archivos["tipo_cambio"].write_bytes(excel_tipo_cambio(resultado, zona))
        if resultado.verificacion:
            archivos["verificacion"] = carpeta / f"verificacion_tipo_cambio_{sello}.xlsx"
            archivos["verificacion"].write_bytes(excel_verificacion(resultado))
    return resultado, archivos


def main():
    """Uso por consola o tarea programada: ``python -m sysdespacho.tipo_cambio.servicio``."""
    from sysdespacho.config import cargar_config
    from sysdespacho.datos import crear_repositorio

    config = cargar_config()
    repo = crear_repositorio(config)
    resultado, archivos = ejecutar_y_guardar(
        crear_bot(config), repo, dias=config.entero("BCRP_DIAS"),
        carpeta=config["CARPETA_SALIDA"], zona=config.zona_horaria,
    )
    print(f"Fechas obtenidas: {len(resultado.registros)} ({resultado.inicio} a {resultado.fin})")
    print(f"Fechas sin dato: {', '.join(resultado.sin_dato) or 'ninguna'}")
    print(f"Verificación con la API: {resultado.coincidencias}/{len(resultado.verificacion)} coinciden")
    print(f"Guardado en: {repo.nombre}")
    for nombre, ruta in archivos.items():
        print(f"Excel ({nombre}): {ruta}")
    print(f"Duración: {resultado.segundos_total} s")


if __name__ == "__main__":
    main()
