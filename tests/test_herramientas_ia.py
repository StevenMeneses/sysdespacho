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
            "consultar_tipo_cambio", "informacion_proyecto", "historial_sensor"} == nombres
    import json as _json
    assert len(_json.dumps(HERRAMIENTAS, ensure_ascii=False)) < 4500  # cuidar la cuota de tokens (antes eran ~6200)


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
    r = ejecutar(sistema, "informacion_proyecto", tema="ta4")
    assert "PD04637PD" in r["contenido"] and "n8n" in r["contenido"]
    equipo = ejecutar(sistema, "informacion_proyecto", tema="equipo")["contenido"]
    assert "Francheskoly Antonely Arone Nizama" in equipo and "Steven Michel Meneses Claudio" in equipo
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


def test_contexto_en_vivo_une_todo(sistema):
    from sysdespacho.ia.contexto import contexto_en_vivo
    sistema.repo.guardar_tipos_cambio([{"fecha": "2026-12-03", "compra": 3.472, "venta": 3.474}])
    sistema.despachos.invalidar_cache()
    sistema.despachos.registrar(contenedor="CONT-001", cliente="Frutas", destino="Callao",
                                hora_programada=datetime.now(timezone.utc) + timedelta(minutes=10), valor_usd=1000)
    sistema.receptor.simular("IMPACTO")
    texto = contexto_en_vivo(sistema)
    assert "hora de Lima" in texto and "S/ 3.472" in texto and "2026-12-03" in texto
    assert "CONT-001" in texto and "S/ 3,472.00" in texto and "prioridad ALTA" in texto
    assert "IMPACTO CONT-001" in texto and "correo ENVIADO" in texto and "no al cliente" in texto


def test_historial_sensor(sistema):
    sistema.receptor.simular("NORMAL")
    sistema.receptor.simular("MOVIMIENTO")
    sistema.receptor.simular("IMPACTO")
    r = ejecutar(sistema, "historial_sensor", minutos=30)
    assert r["impactos"] == 1 and r["movimientos"] == 1
    assert r["eventos"][0]["estado"] == "IMPACTO"  # el más reciente primero


def test_contexto_va_despues_del_sistema_y_no_se_guarda():
    from types import SimpleNamespace

    from sysdespacho.ia import asistente
    enviados = {}

    def crear(**kwargs):
        enviados.update(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))])

    cliente = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=crear)))
    mensajes = asistente.mensajes_iniciales() + [{"role": "user", "content": "hola"}]
    asistente.responder(cliente, "openai/gpt-oss-120b", mensajes, None, contexto="DATOS EN VIVO X")
    assert [m["role"] for m in enviados["messages"]] == ["system", "system", "user"]
    assert enviados["messages"][1]["content"] == "DATOS EN VIVO X"
    assert all(m.get("content") != "DATOS EN VIVO X" for m in mensajes)


def test_usa_modelo_de_respaldo(monkeypatch):
    from types import SimpleNamespace

    from sysdespacho.ia import asistente
    monkeypatch.setattr(asistente, "ESPERAS_429", ())

    class RateLimitError(Exception):
        pass

    usados = []

    def crear(**kwargs):
        usados.append(kwargs["model"])
        if kwargs["model"].endswith("120b"):
            raise RateLimitError()
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))])

    cliente = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=crear)))
    texto, _ = asistente.responder(cliente, "openai/gpt-oss-120b", asistente.mensajes_iniciales(), None,
                                   modelo_respaldo="openai/gpt-oss-20b")
    assert texto == "ok" and usados == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def test_contexto_avisa_si_el_contenedor_del_sensor_no_esta_registrado(sistema):
    from sysdespacho.ia.contexto import contexto_en_vivo
    sistema.receptor.simular("IMPACTO")
    assert "NO está registrado como despacho" in contexto_en_vivo(sistema)
    sistema.despachos.registrar(contenedor="CONT-001", cliente="A", destino="Callao",
                                hora_programada=datetime.now(timezone.utc) + timedelta(hours=1))
    assert "NO está registrado" not in contexto_en_vivo(sistema)


def test_minutos_hasta_elige_la_hora_mas_cercana():
    from datetime import datetime, timezone
    from sysdespacho.ia.herramientas import minutos_hasta
    ahora = datetime(2026, 12, 5, 21, 51, tzinfo=timezone.utc)  # 16:51 en Lima
    assert minutos_hasta("4:50", ahora) == -1
    assert minutos_hasta("16:50", ahora) == -1
    assert minutos_hasta("5:30 pm", ahora) == 39
    assert minutos_hasta("17:51", ahora) == 60


def test_llamada_mal_formada_pasa_al_modelo_de_respaldo():
    from sysdespacho.ia import asistente

    class Error400(Exception):
        status_code = 400

    usados = []

    class Completions:
        def create(self, model, **kwargs):
            usados.append(model)
            if model == "malo":
                raise Error400("Error code: 400 tool_use_failed")
            return "ok"

    class Cliente:
        chat = type("Chat", (), {"completions": Completions()})()

    assert asistente._crear_con_respaldo(Cliente(), ["malo", "bueno"], messages=[]) == "ok"
    assert usados == ["malo", "bueno"]


def test_historial_sensor_resume_5_10_30_minutos(sistema):
    import json as _json
    for z, ts in ((9.8, 1), (14, 2), (11, 3)):
        sistema.receptor.procesar_mensaje(_json.dumps({"values": [0, 0, z], "timestamp": ts}))
    r = ejecutar(sistema, "historial_sensor")
    assert set(r["resumen"]) == {"ultimos_5_min", "ultimos_10_min", "ultimos_30_min"}
    assert r["resumen"]["ultimos_5_min"]["impactos"] == 1 and r["resumen"]["ultimos_5_min"]["movimientos"] == 1
    assert r["ultimas_lecturas"][0]["estado"] == "MOVIMIENTO"


def test_despacho_creado_por_la_ia_sube_la_version(sistema):
    antes = sistema.despachos.version
    ejecutar(sistema, "registrar_despacho", contenedor="CONT-IA", cliente="X", destino="Callao",
             hora_salida="23:59", valor_usd=10)
    assert sistema.despachos.version > antes
    assert sistema.repo.obtener_despacho("CONT-IA")["origen"] == "asistente_ia"
