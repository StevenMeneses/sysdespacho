"""Genera los dos Excel del informe: el tipo de cambio y su verificación."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from sysdespacho.tiempo import formatear

CABECERA = PatternFill("solid", fgColor="16243A")


def _libro(titulo_hoja, encabezados, filas, formatos=None):
    libro = Workbook()
    hoja = libro.active
    hoja.title = titulo_hoja
    hoja.append(encabezados)
    for celda in hoja[1]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = CABECERA
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for fila in filas:
        hoja.append(fila)
    for columna, formato in (formatos or {}).items():
        for celda in hoja[columna][1:]:
            celda.number_format = formato
    for i, encabezado in enumerate(encabezados, start=1):
        largo = max([len(str(encabezado))] + [len(str(f[i - 1])) for f in filas if f[i - 1] is not None])
        hoja.column_dimensions[get_column_letter(i)].width = min(60, max(10, largo + 2))
    hoja.freeze_panes = "A2"
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def excel_tipo_cambio(resultado, zona="America/Lima") -> bytes:
    filas = [
        [n, r["fecha"], r["fecha_bcrp"], r["compra"], r["venta"], r["serie_compra"],
         r["serie_venta"], r["fuente"], formatear(r["consultado_en"], zona, "%d/%m/%Y %H:%M:%S")]
        for n, r in enumerate(resultado.registros, start=1)
    ]
    return _libro(
        "Tipo de cambio",
        ["N°", "Fecha", "Fecha según BCRP", "Compra (S/ por US$)", "Venta (S/ por US$)",
         "Serie compra", "Serie venta", "Fuente de consulta (URL)", "Fecha y hora de consulta"],
        filas, {"D": "0.000", "E": "0.000"},
    )


def excel_verificacion(resultado) -> bytes:
    filas = [[v["fecha"], v["compra_tabla"], v["compra_api"], v["venta_tabla"], v["venta_api"], v["resultado"]]
             for v in resultado.verificacion]
    return _libro(
        "Verificación",
        ["Fecha", "Compra (tabla)", "Compra (API)", "Venta (tabla)", "Venta (API)", "Resultado"],
        filas, {"B": "0.000", "C": "0.000", "D": "0.000", "E": "0.000"},
    )


def excel_despachos(filas_despacho) -> bytes:
    """Excel de despachos valorizados en soles (la mejora propuesta en el informe)."""
    encabezados = ["Contenedor", "Cliente", "Destino", "Hora programada", "Estado", "Sensor",
                   "Prioridad", "Valor (US$)", "TC compra", "Fecha TC", "Valor (S/)"]
    claves = ["contenedor", "cliente", "destino", "hora_programada", "estado", "estado_sensor",
              "prioridad", "valor_usd", "tipo_cambio_compra", "fecha_tipo_cambio", "valor_soles"]
    filas = [[f.get(c) for c in claves] for f in filas_despacho]
    return _libro("Despachos", encabezados, filas, {"H": "#,##0.00", "I": "0.000", "K": "#,##0.00"})
