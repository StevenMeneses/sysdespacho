import json
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook

from sysdespacho.tipo_cambio.bcrp import BotTipoCambio, ErrorBCRP, _a_3_decimales, fecha_bcrp
from sysdespacho.tipo_cambio.excel import excel_tipo_cambio, excel_verificacion

FIX = Path(__file__).parent / "fixtures"


def leer(nombre):
    return (FIX / nombre).read_text(encoding="utf-8", errors="replace")


@pytest.mark.parametrize("texto,esperado", [
    ("09Oct26", date(2026, 10, 9)), ("01Set26", date(2026, 9, 1)), ("15Sep26", date(2026, 9, 15)),
    ("02.Nov.26", date(2026, 11, 2)), ("31Dic26", date(2026, 12, 31)), ("05Ene27", date(2027, 1, 5)),
])
def test_fechas_del_bcrp(texto, esperado):
    assert fecha_bcrp(texto) == esperado


def test_fecha_invalida():
    with pytest.raises(ValueError):
        fecha_bcrp("2026-10-09")


def test_lee_tabla_real_con_tr_sobrantes():
    registros, sin_dato = BotTipoCambio.leer_tabla(leer("bcrp_noviembre.html"))
    assert len(registros) == 7 and sin_dato == []
    assert registros[0] == {"fecha": "2026-11-02", "fecha_bcrp": "02Nov26", "compra": 3.459, "venta": 3.461}


def test_setiembre_y_dias_sin_dato():
    registros, sin_dato = BotTipoCambio.leer_tabla(leer("bcrp_setiembre.html"))
    assert registros[0]["fecha_bcrp"] == "01Set26"
    assert "08Oct26" in sin_dato  # feriado
    assert all(r["fecha"] != "2026-10-08" for r in registros)


def test_redondeo_como_el_bcrp():
    assert _a_3_decimales("3.3585") == 3.359
    assert _a_3_decimales("3.44978") == 3.45
    assert _a_3_decimales("n.d.") is None


def test_api_y_comparacion():
    api = BotTipoCambio.leer_api(json.loads(leer("bcrp_api_noviembre.json")))
    registros, _ = BotTipoCambio.leer_tabla(leer("bcrp_noviembre.html"))
    comparacion = BotTipoCambio.comparar(registros, api)
    assert all(c["resultado"] == "Coincide" for c in comparacion)


class Respuesta:
    def __init__(self, texto="", datos=None, status=200):
        self.text, self._datos, self.status_code = texto, datos, status

    def raise_for_status(self):
        pass

    def json(self):
        if self._datos is None:
            raise ValueError("no es JSON")
        return self._datos


class SesionFalsa:
    def __init__(self, html, api):
        self.headers, self.html, self.api = {}, html, api

    def get(self, url, timeout=None):
        return Respuesta(self.html) if "/html/" in url else Respuesta(datos=self.api)


def test_ejecucion_completa_y_minimo():
    bot = BotTipoCambio(sesion=SesionFalsa(leer("bcrp_setiembre.html"), {"periods": []}), minimo_fechas=10)
    r = bot.ejecutar(inicio=date(2026, 9, 1), fin=date(2026, 10, 10))
    assert len(r.registros) >= 10 and r.registros[0]["fuente"].endswith("/2026-09-01/2026-10-10/")
    assert {v["resultado"] for v in r.verificacion} == {"No está en la API"}

    corto = BotTipoCambio(sesion=SesionFalsa(leer("bcrp_noviembre.html"), {}), minimo_fechas=10)
    with pytest.raises(ErrorBCRP, match="se necesitan al menos 10"):
        corto.ejecutar(inicio=date(2026, 11, 1), fin=date(2026, 11, 10))


def test_pagina_sin_tabla_da_error_claro():
    bot = BotTipoCambio(sesion=SesionFalsa("<html>verificando…</html>", {}), reintentos=1)
    with pytest.raises(ErrorBCRP, match="table.series"):
        bot.ejecutar(dias=30)


def test_excels():
    bot = BotTipoCambio(sesion=SesionFalsa(leer("bcrp_noviembre.html"),
                                           json.loads(leer("bcrp_api_noviembre.json"))), minimo_fechas=5)
    r = bot.ejecutar(inicio=date(2026, 11, 1), fin=date(2026, 11, 10))
    hoja = load_workbook(BytesIO(excel_tipo_cambio(r)))["Tipo de cambio"]
    assert hoja["A1"].value == "N°" and hoja["D2"].value == 3.459 and hoja.max_row == 8
    verif = load_workbook(BytesIO(excel_verificacion(r)))["Verificación"]
    assert verif["F2"].value == "Coincide"
