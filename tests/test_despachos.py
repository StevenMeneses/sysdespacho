from datetime import datetime, timedelta, timezone

import pytest

from sysdespacho.despachos.clasificador import EstadoDespacho, clasificar, clasificar_por_minutos
from sysdespacho.despachos.servicio import nuevo_despacho, prioridad

T = datetime(2026, 9, 2, 10, 0, tzinfo=timezone.utc)


# Las mismas pruebas de la TA1
def test_a_tiempo():
    assert clasificar(T, T - timedelta(hours=1)) == EstadoDespacho.A_TIEMPO


def test_proximo():
    assert clasificar(T, T - timedelta(minutes=15)) == EstadoDespacho.PROXIMO


def test_retrasado():
    assert clasificar(T, T + timedelta(minutes=20)) == EstadoDespacho.RETRASADO


def test_trunca_como_java():
    assert clasificar(T, T + timedelta(seconds=30)) == EstadoDespacho.PROXIMO
    assert clasificar(T, T + timedelta(seconds=60)) == EstadoDespacho.RETRASADO


# Las mismas pruebas de la TA2
@pytest.mark.parametrize("minutos,estado", [(31, "A_TIEMPO"), (30, "PROXIMO"), (0, "PROXIMO"), (-1, "RETRASADO")])
def test_por_minutos(minutos, estado):
    assert clasificar_por_minutos(minutos).value == estado


@pytest.mark.parametrize("tiempo,sensor,esperado", [
    ("A_TIEMPO", None, "BAJA"), ("A_TIEMPO", "NORMAL", "BAJA"), ("RETRASADO", None, "MEDIA"),
    ("PROXIMO", "MOVIMIENTO", "MEDIA"), ("A_TIEMPO", "IMPACTO", "ALTA"), ("RETRASADO", "IMPACTO", "ALTA"),
])
def test_prioridad(tiempo, sensor, esperado):
    assert prioridad(tiempo, sensor) == esperado


def test_hora_local_se_guarda_en_utc():
    d = nuevo_despacho("cont-1", "A", "Callao", datetime(2026, 12, 5, 10, 0))
    assert d["contenedor"] == "CONT-1"
    assert d["hora_programada"] == datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)


def test_valida_datos():
    with pytest.raises(ValueError):
        nuevo_despacho("  ", "A", "Callao", T)
    with pytest.raises(ValueError):
        nuevo_despacho("C-1", "A", "Callao", T, valor_usd=-5)


def test_estado_completo_une_las_tas(sistema):
    ahora = datetime.now(timezone.utc)
    sistema.despachos.registrar(contenedor="CONT-001", cliente="A", destino="Callao",
                                hora_programada=ahora + timedelta(minutes=20), valor_usd=1000)
    sistema.repo.guardar_tipos_cambio([{"fecha": "2000-01-03", "compra": 3.5, "venta": 3.51}])
    sistema.receptor.simular("MOVIMIENTO")

    e = sistema.despachos.obtener("cont-001")
    assert e.estado == "PROXIMO"
    assert e.estado_sensor == "MOVIMIENTO"
    assert e.valor_soles == 3500.0
    assert e.prioridad == "MEDIA"


def test_sin_tipo_de_cambio_no_hay_soles(sistema):
    sistema.despachos.registrar(contenedor="C-9", cliente="A", destino="B",
                                hora_programada=datetime.now(timezone.utc), valor_usd=1000)
    assert sistema.despachos.obtener("C-9").valor_soles is None
