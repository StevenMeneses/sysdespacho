import json
from datetime import datetime, timedelta, timezone

from sysdespacho.iot.mensajes import MensajeInvalido, mensaje_a_lectura
from sysdespacho.iot.receptor import interpretar_url_mqtt


def msg(z, ts):
    return json.dumps({"type": "android", "values": [0, 0, z], "timestamp": ts})


def test_mensaje_sensor_spot():
    l = mensaje_a_lectura(msg(9.8, 1), "CONT-001")
    assert l["estado"] == "NORMAL" and l["contenedor"] == "CONT-001"


def test_mensaje_invalido():
    import pytest
    with pytest.raises(MensajeInvalido):
        mensaje_a_lectura("{}", "CONT-001")


def test_url_mqtt():
    assert interpretar_url_mqtt("wss://broker.hivemq.com:8884/mqtt")["transporte"] == "websockets"
    assert interpretar_url_mqtt("mqtt://broker.hivemq.com")["puerto"] == 1883


def test_normales_repetidas_no_se_guardan(sistema):
    r = sistema.receptor
    assert r.procesar_mensaje(msg(9.8, 1)) is not None      # primera: se guarda
    assert r.procesar_mensaje(msg(9.81, 2)) is None         # NORMAL igual y reciente: no
    assert r.procesar_mensaje(msg(11.0, 3))["estado"] == "MOVIMIENTO"  # cambio: sí
    assert r.procesar_mensaje(msg(11.0, 3)) is None         # duplicado exacto
    assert sistema.repo.contar_lecturas("CONT-001") == 2
    assert r.recibidas == 3


def test_impacto_genera_una_alerta_por_ventana(sistema):
    sistema.receptor.procesar_mensaje(msg(14, 10))
    sistema.receptor.procesar_mensaje(msg(15, 11))  # mismo intervalo de 5 min → no repite
    alertas = sistema.repo.listar_alertas()
    assert len(alertas) == 1 and alertas[0]["tipo"] == "IMPACTO"
    assert alertas[0]["canales"] == {"correo": "enviado", "whatsapp": "enviado"}
    assert len(sistema.notificador.enviados) == 1


def test_retraso_se_avisa_una_sola_vez(sistema):
    ahora = datetime.now(timezone.utc)
    sistema.despachos.registrar(contenedor="C-1", cliente="A", destino="B", hora_programada=ahora - timedelta(minutes=5))
    sistema.despachos.registrar(contenedor="C-2", cliente="A", destino="B", hora_programada=ahora + timedelta(hours=2))
    assert sistema.alertas.revisar_retrasos() == 1
    assert sistema.alertas.revisar_retrasos() == 0
    assert "C-1" in sistema.notificador.enviados[0][0]


def test_alertas_desactivadas_no_envian(sistema):
    sistema.alertas.activo = False
    sistema.receptor.procesar_mensaje(msg(14, 20))
    assert sistema.notificador.enviados == []
    assert sistema.repo.listar_alertas()[0]["canales"] == {"todos": "alertas automáticas desactivadas"}


def test_notificador_sin_configurar_no_falla(config):
    from sysdespacho.notificaciones.canales import Notificador
    resultado = Notificador(config).enviar("a", "b")
    assert resultado["correo"].startswith("no configurado")
    assert resultado["whatsapp"].startswith("no configurado")


def test_celular_reasignado_a_otro_contenedor(sistema):
    hora = datetime.now(timezone.utc) + timedelta(hours=2)
    for cont in ("CONT-001", "CONT-002"):
        sistema.despachos.registrar(contenedor=cont, cliente="Cliente", destino="Callao",
                                    hora_programada=hora, valor_usd=1000)
    r = sistema.receptor
    r.procesar_mensaje(msg(14, 100))  # impacto en CONT-001
    assert r.asignar_contenedor("cont-002")
    assert r.contenedor == "CONT-002" and r.lecturas() == []
    r.procesar_mensaje(msg(11, 101))  # movimiento, ahora en CONT-002
    assert r.lecturas()[-1]["contenedor"] == "CONT-002"
    sistema.despachos.invalidar_cache()
    prioridades = {e.despacho["contenedor"]: e.prioridad for e in sistema.despachos.todos()}
    assert prioridades == {"CONT-001": "ALTA", "CONT-002": "MEDIA"}  # CONT-001 conserva su impacto
    assert r.asignar_contenedor("CONT-001") and r.lecturas()[-1]["estado"] == "IMPACTO"
