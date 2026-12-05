import json
from datetime import datetime, timedelta, timezone

import pytest

from sysdespacho.ia.herramientas import HERRAMIENTAS


def ejecutar(sistema, nombre, **args):
    return json.loads(sistema.herramientas.ejecutar(nombre, json.dumps(args)))


def test_herramientas_declaradas():
    nombres = {h["function"]["name"] for h in HERRAMIENTAS}
    assert {"clasificar_despacho", "registrar_despacho", "enviar_alerta_whatsapp", "enviar_alerta_correo",
            "procesar_despacho_completo", "consultar_despacho", "consultar_sensor",
            "consultar_tipo_cambio", "listar_despachos", "informacion_proyecto",
            "resumen_del_sistema"} == nombres


def test_clasificar(sistema):
    assert ejecutar(sistema, "clasificar_despacho", minutos_restantes=15)["estado"] == "PROXIMO"


def test_desconocida(sistema):
    with pytest.raises(ValueError):
        sistema.herramientas.ejecutar("inexistente", "{}")


def test_registrar_y_consultar(sistema):
    sistema.repo.guardar_tipos_cambio([{"fecha": "2000-01-01", "compra": 3.4, "venta": 3.41}])
    r = ejecutar(sistema, "registrar_despacho", contenedor="cont-050", cliente="B", destino="Paita",
                 minutos_restantes=90, valor_usd=2000)
    assert r["registrado"] and r["estado"] == "A_TIEMPO" and r["google_sheets"] == "no configurado"
    c = ejecutar(sistema, "consultar_despacho", contenedor="CONT-050")
    assert c["encontrado"] and c["valor_soles"] == 6800.0 and c["prioridad"] == "BAJA"
    assert ejecutar(sistema, "listar_despachos")["cantidad"] == 1
    assert not ejecutar(sistema, "consultar_despacho", contenedor="NO-EXISTE")["encontrado"]


def test_sensor_y_tipo_de_cambio(sistema):
    assert ejecutar(sistema, "consultar_sensor")["lecturas"] == 0
    sistema.receptor.simular("IMPACTO")
    s = ejecutar(sistema, "consultar_sensor", contenedor="cont-001")
    assert s["estado_actual"] == "IMPACTO"
    assert not ejecutar(sistema, "consultar_sensor", contenedor="CONT-999")["monitoreado"]
    assert not ejecutar(sistema, "consultar_tipo_cambio")["encontrado"]
    sistema.repo.guardar_tipos_cambio([{"fecha": "2026-11-06", "compra": 3.427, "venta": 3.429}])
    tc = ejecutar(sistema, "consultar_tipo_cambio", fecha="2026-11-08")
    assert tc["fecha_publicacion"] == "2026-11-06" and tc["compra"] == 3.427


def test_alerta_usa_datos_registrados(sistema):
    sistema.despachos.registrar(contenedor="CONT-002", cliente="Cliente B", destino="Paita",
                                hora_programada=datetime.now(timezone.utc) - timedelta(minutes=3))
    r = ejecutar(sistema, "enviar_alerta_correo", contenedor="CONT-002")
    assert r["estado"] == "RETRASADO" and r["cliente"] == "Cliente B" and r["correo"] == "enviado"
    assert "error" in ejecutar(sistema, "enviar_alerta_whatsapp", contenedor="CONT-404")


def test_informacion_del_proyecto(sistema):
    r = ejecutar(sistema, "informacion_proyecto", tema="ta3")
    assert "PD04637PD" in r["contenido"] and "n8n" in r["contenido"]
    assert "Steven" in ejecutar(sistema, "informacion_proyecto", tema="equipo")["contenido"]
    assert len(ejecutar(sistema, "informacion_proyecto", tema="todo")) >= 10
    assert "error" in ejecutar(sistema, "informacion_proyecto", tema="otra_cosa")


def test_resumen_del_sistema(sistema):
    sistema.despachos.registrar(contenedor="CONT-001", cliente="A", destino="Callao",
                                hora_programada=datetime.now(timezone.utc) - timedelta(minutes=1))
    sistema.receptor.simular("IMPACTO")
    r = ejecutar(sistema, "resumen_del_sistema")
    assert r["despachos"] == 1 and r["por_prioridad"] == {"ALTA": 1}
    assert r["sensor"]["estado"] == "IMPACTO" and r["alertas_recientes"][0]["tipo"] == "IMPACTO"


def test_recorte_del_historial_no_corta_herramientas():
    from sysdespacho.ia.asistente import recortar
    msgs = [{"role": "system", "content": "s"}]
    for i in range(10):
        msgs += [{"role": "user", "content": str(i)},
                 {"role": "assistant", "content": "", "tool_calls": []},
                 {"role": "tool", "content": "{}"},
                 {"role": "assistant", "content": "ok"}]
    corto = recortar(msgs, 6)
    assert corto[0]["role"] == "system" and corto[1]["role"] == "user" and len(corto) <= 7


def test_reintenta_si_groq_limita(monkeypatch):
    from types import SimpleNamespace

    from sysdespacho.ia import asistente
    monkeypatch.setattr(asistente, "ESPERAS_429", (0, 0))

    class RateLimitError(Exception):
        pass

    llamadas = {"n": 0}

    def crear(**kwargs):
        llamadas["n"] += 1
        if llamadas["n"] < 3:
            raise RateLimitError()
        assert kwargs["max_completion_tokens"] == asistente.MAX_TOKENS
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="hola", tool_calls=None))])

    cliente = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=crear)))
    texto, _ = asistente.responder(cliente, "openai/gpt-oss-20b", asistente.mensajes_iniciales(), None)
    assert texto == "hola" and llamadas["n"] == 3

    llamadas["n"] = -10
    with pytest.raises(asistente.LimiteGroq):
        asistente.responder(cliente, "openai/gpt-oss-20b", asistente.mensajes_iniciales(), None)
