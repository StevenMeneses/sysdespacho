"""Asistente IA (TA2): DespachoBot integrado con despachos (TA1), dólar BCRP (TA4) y sensor (TA3)."""

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import streamlit as st

from sysdespacho.ia.asistente import LimiteGroq, mensajes_iniciales, responder, transcribir_audio
from sysdespacho.ia.contexto import contexto_en_vivo, fecha_larga
from sysdespacho.ui import COLOR_ESTADO, configurar_pagina, datos_cambiaron

sistema = configurar_pagina("Asistente IA")
config = sistema.config
zona = config.zona_horaria

ETIQUETAS = {
    "clasificar_despacho": ("⏱️", "Clasificó por tiempo"),
    "registrar_despacho": ("📝", "Registró el despacho"),
    "consultar_despacho": ("📦", "Consultó el despacho"),
    "listar_despachos": ("📋", "Revisó los despachos"),
    "consultar_sensor": ("📡", "Leyó el sensor"),
    "historial_sensor": ("📈", "Revisó movimientos del sensor"),
    "consultar_tipo_cambio": ("💵", "Consultó el dólar BCRP"),
    "informacion_proyecto": ("📚", "Consultó la información del proyecto"),
    "resumen_del_sistema": ("🧭", "Armó el resumen del sistema"),
    "enviar_alerta_whatsapp": ("💬", "Envió WhatsApp"),
    "enviar_alerta_correo": ("✉️", "Envió correo"),
    "procesar_despacho_completo": ("⚙️", "Proceso completo"),
}

st.title("🤖 DespachoBot")
st.caption("Asistente con IA que conoce en vivo los despachos, el dólar del BCRP y el sensor del contenedor.")


# ---------- Tablero en vivo: lo mismo que "ve" la IA ----------
@st.fragment(run_every=15)
def tablero():
    ahora = datetime.now(timezone.utc).astimezone(ZoneInfo(zona))
    tipos = sistema.despachos._tipos_cambio()
    estados = sistema.despachos.todos()
    lecturas = sistema.receptor.lecturas(1)
    c = st.columns(4)
    c[0].metric("📅 Hoy (Lima)", f"{ahora:%d/%m %H:%M}", help=fecha_larga(ahora).capitalize(), border=True)
    if tipos:
        c[1].metric("💵 Dólar BCRP", f"S/ {tipos[0]['compra']:.3f}",
                    help=f"Compra, publicado el {tipos[0]['fecha']} · venta S/ {tipos[0]['venta']:.3f}", border=True)
    else:
        c[1].metric("💵 Dólar BCRP", "—", help="Ejecuta el bot en Tipo de cambio", border=True)
    altas = sum(1 for e in estados if e.prioridad == "ALTA")
    c[2].metric("📦 Despachos", len(estados), delta=f"{altas} en prioridad ALTA" if altas else None,
                delta_color="inverse", border=True)
    estado_sensor = lecturas[-1]["estado"] if lecturas else "Sin datos"
    c[3].metric(f"📡 Sensor {sistema.receptor.contenedor}", estado_sensor, border=True)


tablero()

if not config["GROQ_API_KEY"]:
    st.warning("Falta `GROQ_API_KEY` en `.env` (o en los *Secrets* de Streamlit Cloud). "
               "El resto del sistema funciona igual.")
    st.stop()


@st.cache_resource
def cliente_groq(clave):
    from groq import Groq
    return Groq(api_key=clave, max_retries=0)  # los reintentos los maneja asistente.py


cliente = cliente_groq(config["GROQ_API_KEY"])
st.session_state.setdefault("mensajes_api", mensajes_iniciales())
st.session_state.setdefault("mensajes_ui", [])

pregunta_audio = None
with st.sidebar:
    st.caption(f"Modelo: `{config['GROQ_MODEL']}` · respaldo `{config['GROQ_MODEL_RESPALDO']}`")
    if st.button("🧹 Nueva conversación", width="stretch"):
        st.session_state.mensajes_api = mensajes_iniciales()
        st.session_state.mensajes_ui = []
        st.rerun()
    audio = st.audio_input("🎙️ Consulta por voz", sample_rate=16000)
    if audio and st.button("Transcribir y enviar", type="primary", width="stretch"):
        try:
            with st.spinner("Transcribiendo con Whisper…"):
                pregunta_audio = transcribir_audio(cliente, config["GROQ_AUDIO_MODEL"], audio)
        except Exception as error:
            st.error(f"No se pudo transcribir: {error}")
    with st.expander("👁️ Lo que la IA ve ahora"):
        st.code(contexto_en_vivo(sistema), language=None, wrap_lines=True)


def mostrar_herramientas(ejecuciones):
    if not ejecuciones:
        return
    chips = " ".join(f"{ETIQUETAS.get(h['nombre'], ('🔧', h['nombre']))[0]} "
                     f"{ETIQUETAS.get(h['nombre'], ('🔧', h['nombre']))[1]}" for h in ejecuciones)
    with st.expander(chips, icon=":material/build:"):
        for h in ejecuciones:
            st.caption(f"`{h['nombre']}`  ·  argumentos: `{h['argumentos'] or '{}'}`")
            try:
                st.json(json.loads(h["resultado"]), expanded=False)
            except ValueError:
                st.code(h["resultado"])


AVATAR = {"user": "🧑‍💼", "assistant": "🤖"}
for m in st.session_state.mensajes_ui:
    with st.chat_message(m["role"], avatar=AVATAR[m["role"]]):
        if m["role"] == "assistant":
            mostrar_herramientas(m.get("herramientas", []))
        st.markdown(m["content"])

SUGERENCIAS = {
    "📊 Hoy": ["¿Cómo va todo hoy?", "¿Qué contenedor tiene más riesgo y por qué?",
              "¿Cuánto valen todos los despachos en soles?"],
    "📡 Sensor": ["¿Hubo golpes o movimientos en la última hora?", "¿Cómo está el contenedor del sensor?",
                 "¿Qué significa la variación del sensor?"],
    "💵 Dólar": ["¿A cuánto está el dólar y de qué fecha es?", "¿Cuánto vale el CONT-001 en soles?",
                "¿De dónde sale el tipo de cambio?"],
    "🎓 Proyecto": ["¿Qué es SysDespacho y quiénes lo hicieron?", "¿Cómo se unen las 4 TAs?",
                   "¿Qué tecnologías usamos?"],
}
sugerida = None
if not st.session_state.mensajes_ui:
    st.markdown("##### Prueba con una pregunta")
    for pestana, (titulo, preguntas) in zip(st.tabs(list(SUGERENCIAS)), SUGERENCIAS.items()):
        with pestana:
            cols = st.columns(len(preguntas))
            for i, texto in enumerate(preguntas):
                if cols[i].button(texto, key=f"sug_{titulo}_{i}", width="stretch"):
                    sugerida = texto

pregunta = pregunta_audio or sugerida or st.chat_input("Pregunta por un despacho, el sensor, el dólar o el proyecto…")
if pregunta:
    visible = f"🎙️ {pregunta}" if pregunta_audio else pregunta
    st.session_state.mensajes_api.append({"role": "user", "content": pregunta})
    st.session_state.mensajes_ui.append({"role": "user", "content": visible})
    with st.chat_message("user", avatar=AVATAR["user"]):
        st.markdown(visible)
    with st.chat_message("assistant", avatar=AVATAR["assistant"]):
        try:
            with st.status("Pensando con datos en vivo…", expanded=False) as estado:
                texto, ejecuciones = responder(
                    cliente, config["GROQ_MODEL"], st.session_state.mensajes_api, sistema.herramientas,
                    contexto=contexto_en_vivo(sistema), modelo_respaldo=config["GROQ_MODEL_RESPALDO"])
                for h in ejecuciones:
                    icono, etiqueta = ETIQUETAS.get(h["nombre"], ("🔧", h["nombre"]))
                    st.write(f"{icono} {etiqueta}")
                estado.update(label="Listo", state="complete")
            mostrar_herramientas(ejecuciones)
            st.markdown(texto)
            st.session_state.mensajes_ui.append({"role": "assistant", "content": texto, "herramientas": ejecuciones})
            if any(e["nombre"] in ("registrar_despacho", "procesar_despacho_completo") for e in ejecuciones):
                datos_cambiaron()  # la página Despachos lo muestra al instante (en todas las sesiones)
                st.toast("Despacho guardado: ya aparece en la página Despachos.", icon="📝")
            if sugerida:
                st.rerun()
        except LimiteGroq as error:
            st.session_state.mensajes_api.pop()
            st.session_state.mensajes_ui.pop()
            st.warning(str(error))
        except Exception as error:
            st.session_state.mensajes_api.pop()
            st.session_state.mensajes_ui.pop()
            st.error(f"No fue posible procesar la consulta: {error}")
