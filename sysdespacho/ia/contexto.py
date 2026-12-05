"""Contexto en vivo para DespachoBot.

El modelo no sabe qué día es ni qué pasa en el sistema. Antes de cada consulta se le
envía un resumen compacto (≈300 tokens) con la fecha y hora de Lima, el dólar del BCRP,
los despachos, el sensor (incluidos los últimos movimientos e impactos) y las alertas.
Todo sale de memoria o de cachés: no agrega lecturas a Firestore.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sysdespacho.tiempo import a_local, a_utc

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def fecha_larga(momento: datetime) -> str:
    return f"{DIAS[momento.weekday()]} {momento.day} de {MESES[momento.month - 1]} de {momento.year}"


def eventos_sensor(lecturas, minutos: int = 60, ahora=None, limite: int = 10):
    """Movimientos e impactos de los últimos ``minutos``, del más reciente al más antiguo."""
    ahora = ahora or datetime.now(timezone.utc)
    desde = ahora - timedelta(minutes=minutos)
    eventos = [l for l in lecturas if l["estado"] != "NORMAL" and a_utc(l["recibido_en"]) >= desde]
    return list(reversed(eventos))[:limite]


VENTANAS = (5, 10, 30)


def resumen_por_ventanas(lecturas, ahora=None, ventanas=VENTANAS) -> dict:
    """Lecturas del registro de monitoreo agrupadas en los últimos 5, 10 y 30 minutos."""
    ahora = ahora or datetime.now(timezone.utc)
    resumen = {}
    for minutos in ventanas:
        desde = ahora - timedelta(minutes=minutos)
        filas = [l for l in lecturas if a_utc(l["recibido_en"]) >= desde]
        resumen[f"ultimos_{minutos}_min"] = {
            "lecturas": len(filas),
            "normales": sum(1 for l in filas if l["estado"] == "NORMAL"),
            "movimientos": sum(1 for l in filas if l["estado"] == "MOVIMIENTO"),
            "impactos": sum(1 for l in filas if l["estado"] == "IMPACTO"),
            "variacion_max": round(max((l["variacion"] for l in filas), default=0.0), 2),
        }
    return resumen


def contexto_en_vivo(sistema, ahora=None) -> str:
    zona = sistema.config.zona_horaria
    ahora = ahora or datetime.now(timezone.utc)
    local = ahora.astimezone(ZoneInfo(zona))
    lineas = [f"DATOS EN VIVO (no los menciones como 'contexto'; úsalos para responder).",
              f"Ahora: {fecha_larga(local)}, {local:%H:%M} (hora de Lima)."]

    # Dólar (TA4)
    tipos = sistema.despachos._tipos_cambio()
    if tipos:
        tc = tipos[0]
        lineas.append(f"Dólar BCRP (último publicado, {tc['fecha']}): compra S/ {tc['compra']:.3f}, "
                      f"venta S/ {tc['venta']:.3f}. El BCRP no publica fines de semana ni feriados.")
    else:
        lineas.append("Dólar BCRP: aún no se ejecutó el bot (página Tipo de cambio).")

    # Despachos (TA1 + TA4 + TA3)
    estados = sistema.despachos.todos(ahora)
    if estados:
        total_soles = sum(e.valor_soles or 0 for e in estados)
        lineas.append(f"Despachos registrados: {len(estados)} (valor total S/ {total_soles:,.2f}).")
        orden = {"ALTA": 0, "MEDIA": 1, "BAJA": 2}
        for e in sorted(estados, key=lambda e: (orden[e.prioridad], e.minutos))[:8]:
            d = e.despacho
            hora = a_local(d["hora_programada"], zona)
            soles = f"S/ {e.valor_soles:,.2f}" if e.valor_soles is not None else "sin valor en S/"
            lineas.append(f"- {d['contenedor']}: {d.get('cliente', '')} → {d.get('destino', '')}, "
                          f"{hora:%d/%m %H:%M}, {e.estado} ({e.minutos} min), sensor "
                          f"{e.estado_sensor or 'sin sensor'}, US$ {d.get('valor_usd', 0):,.2f} = {soles}, "
                          f"prioridad {e.prioridad}")
        if len(estados) > 8:
            lineas.append(f"- … y {len(estados) - 8} más (usa listar_despachos).")
    else:
        lineas.append("Despachos registrados: ninguno.")

    # Sensor (TA3)
    r = sistema.receptor
    lecturas = r.lecturas(300)
    registrado = any(e.despacho["contenedor"] == r.contenedor for e in estados)
    if not registrado:
        lineas.append(f"OJO: el sensor está instalado en {r.contenedor}, pero {r.contenedor} "
                      "NO está registrado como despacho: no tiene cliente, hora, valor ni prioridad. "
                      "Si preguntan, explícalo y sugiere registrarlo (página Despachos o pidiéndotelo).")
    if lecturas:
        u = lecturas[-1]
        hace = int((ahora - a_utc(u["recibido_en"])).total_seconds() // 60)
        lineas.append(f"Sensor en {r.contenedor} (conexión MQTT: {r.estado_conexion}): última lectura "
                      f"{u['estado']} hace {hace} min, variación {u['variacion']:.2f} m/s².")
        ventanas = resumen_por_ventanas(lecturas, ahora)
        lineas.append("Registro de monitoreo (lecturas guardadas): " + "; ".join(
            f"últimos {m} min: {v['lecturas']} lecturas ({v['movimientos']} mov., {v['impactos']} imp.)"
            for m, v in zip(VENTANAS, ventanas.values())) + ".")
        eventos = eventos_sensor(lecturas, 60, ahora, 5)
        if eventos:
            lineas.append("Movimientos/impactos de la última hora: " + "; ".join(
                f"{a_local(e['recibido_en'], zona):%H:%M:%S} {e['estado']} ({e['variacion']:.2f})" for e in eventos))
        else:
            lineas.append("Sin movimientos ni impactos en la última hora.")
    else:
        lineas.append(f"Sensor en {r.contenedor} (conexión MQTT: {r.estado_conexion}): sin lecturas todavía.")

    # Alertas (TA2)
    try:
        alertas = sistema.repo.listar_alertas(3)
    except Exception:
        alertas = []
    if alertas:
        def canales(a):
            res = a.get("canales") or {}
            if not res:
                return "envío pendiente"
            return ", ".join(f"{k} {'ENVIADO' if v == 'enviado' else 'NO enviado (' + v.split(' (')[0] + ')'}"
                             for k, v in res.items())
        lineas.append("Últimas alertas automáticas (avisos al correo/WhatsApp del responsable de despachos "
                      "configurado en el sistema, no al cliente): " + "; ".join(
            f"{a['tipo']} {a['contenedor']} {a_local(a['creado_en'], zona):%d/%m %H:%M} → {canales(a)}"
            for a in alertas))
    else:
        lineas.append("Últimas alertas automáticas: ninguna.")
    return "\n".join(lineas)
