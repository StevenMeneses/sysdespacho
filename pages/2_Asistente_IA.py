"""Asistente IA (TA2): DespachoBot con acceso a despachos, sensor y tipo de cambio."""

import streamlit as st

from sysdespacho.ia.asistente import LimiteGroq, mensajes_iniciales, responder, transcribir_audio
from sysdespacho.ia.herramientas import HERRAMIENTAS
from sysdespacho.ui import configurar_pagina, datos_cambiaron

sistema = configurar_pagina("Asistente IA")
config = sistema.config

st.title("DespachoBot")
st.caption("Pregunta por texto o por voz sobre los despachos, el sensor, el dólar o el proyecto.")

if not config["GROQ_API_KEY"]:
    st.warning("Falta `GROQ_API_KEY` en el archivo `.env` (o en los secrets). El resto del sistema funciona igual.")
    st.stop()


@st.cache_resource
def cliente_groq(clave):
    from groq import Groq
    return Groq(api_key=clave)


cliente = cliente_groq(config["GROQ_API_KEY"])
st.session_state.setdefault("mensajes_api", mensajes_iniciales())
st.session_state.setdefault("mensajes_ui", [])

pregunta_audio = None
with st.sidebar:
    if st.button("Nueva conversación", width="stretch"):
        st.session_state.mensajes_api = mensajes_iniciales()
        st.session_state.mensajes_ui = []
        st.rerun()
    st.caption("Herramientas: " + ", ".join(h["function"]["name"] for h in HERRAMIENTAS))
    audio = st.audio_input("Consulta por voz", sample_rate=16000)
    if audio and st.button("Transcribir y enviar", type="primary"):
        try:
            with st.spinner("Transcribiendo con Whisper…"):
                pregunta_audio = transcribir_audio(cliente, config["GROQ_AUDIO_MODEL"], audio)
        except Exception as error:
            st.error(f"No se pudo transcribir: {error}")


def mostrar_herramientas(ejecuciones):
    for h in ejecuciones:
        with st.expander(f"Herramienta: {h['nombre']}"):
            st.code(h["argumentos"], language="json")
            st.code(h["resultado"], language="json")


for m in st.session_state.mensajes_ui:
    with st.chat_message(m["role"]):
        mostrar_herramientas(m.get("herramientas", []))
        st.markdown(m["content"])

SUGERENCIAS = ["¿Qué es SysDespacho y quiénes lo hicieron?", "¿Cómo va todo hoy?",
               "¿Cómo se unen las 4 TAs?", "¿Cómo está el sensor?", "¿A cuánto está el dólar?",
               "¿Qué tecnologías usamos?"]
sugerida = None
if not st.session_state.mensajes_ui:
    st.caption("Prueba con:")
    columnas = st.columns(3)
    for i, texto in enumerate(SUGERENCIAS):
        if columnas[i % 3].button(texto, key=f"sug_{i}", width="stretch"):
            sugerida = texto

pregunta = pregunta_audio or sugerida or st.chat_input("Escribe una consulta sobre un despacho o el proyecto")
if pregunta:
    visible = f"**Audio transcrito:** {pregunta}" if pregunta_audio else pregunta
    st.session_state.mensajes_api.append({"role": "user", "content": pregunta})
    st.session_state.mensajes_ui.append({"role": "user", "content": visible})
    with st.chat_message("user"):
        st.markdown(visible)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Pensando…"):
                texto, ejecuciones = responder(cliente, config["GROQ_MODEL"],
                                               st.session_state.mensajes_api, sistema.herramientas)
            mostrar_herramientas(ejecuciones)
            st.markdown(texto)
            st.session_state.mensajes_ui.append({"role": "assistant", "content": texto, "herramientas": ejecuciones})
            if any(e["nombre"] in ("registrar_despacho", "procesar_despacho_completo") for e in ejecuciones):
                datos_cambiaron()
        except LimiteGroq as error:
            st.session_state.mensajes_api.pop()  # se puede volver a preguntar
            st.session_state.mensajes_ui.pop()
            st.warning(str(error))
        except Exception as error:
            st.session_state.mensajes_api.pop()
            st.session_state.mensajes_ui.pop()
            st.error(f"No fue posible procesar la consulta: {error}")
