"""Monitoreo IoT (TA3): acelerómetro del celular vía MQTT, con alertas automáticas por impacto."""

from datetime import datetime, timezone

import pandas as pd
import streamlit as st
from streamlit_echarts import st_echarts

from sysdespacho.iot import graficos
from sysdespacho.iot.clasificacion import ESTADOS, indice_riesgo
from sysdespacho.iot.mensajes import TIPO_SIMULACION
from sysdespacho.tiempo import a_local
from sysdespacho.ui import configurar_pagina, datos_cambiaron

sistema = configurar_pagina("Monitoreo IoT")
receptor = sistema.receptor
zona = sistema.config.zona_horaria

with st.sidebar:
    st.caption("SENSOR (CELULAR)")
    registrados = [d["contenedor"] for d in sistema.repo.listar_despachos()]
    opciones = sorted(set(registrados) | {receptor.contenedor})
    elegido = st.selectbox("Instalado en el contenedor", opciones, index=opciones.index(receptor.contenedor),
                           help="Simula mover el mismo celular a otra carga. Las lecturas nuevas se "
                                "guardan con este contenedor; el anterior conserva su última lectura.")
    if elegido != receptor.contenedor:
        receptor.asignar_contenedor(elegido)
        datos_cambiaron()
        st.rerun()
    limite = st.selectbox("Ventana de análisis", [50, 100, 250, 500], index=1,
                          format_func=lambda n: f"{n} lecturas")
    st.caption("LECTURA DE PRUEBA")
    cols = st.columns(3)
    for col, estado in zip(cols, ESTADOS):
        if col.button(estado.capitalize(), key=f"sim_{estado}", width="stretch"):
            receptor.simular(estado)
            if estado == "IMPACTO":
                datos_cambiaron()

st.title("Centro de monitoreo IoT")
if not sistema.repo.obtener_despacho(receptor.contenedor):
    st.info(f"El sensor está instalado en **{receptor.contenedor}**, pero ese contenedor todavía no está "
            "registrado como despacho. Regístralo en **Despachos** (o carga la demostración) para ver su "
            "cliente, destino, valor en soles y prioridad.", icon="ℹ️")
st.caption(f"Sensor instalado en **{receptor.contenedor}** · topic `{receptor.topic}` · "
           f"las NORMAL repetidas se guardan cada {receptor.segundos_normales} s para cuidar la cuota.")


@st.fragment(run_every=3)
def panel():
    filas = receptor.lecturas(limite)
    ultima = filas[-1] if filas else None
    textos = {"conectado": ("● Conectado al broker", "green"), "reconectando": ("Reconectando…", "orange"),
              "conectando": ("Conectando al broker…", "gray")}
    texto, color = textos.get(receptor.estado_conexion, ("Sin conexión al broker", "red"))
    linea = st.columns([1, 1, 3])
    linea[0].badge(texto, color=color)
    if ultima:
        fecha = a_local(ultima["recibido_en"], zona)
        seg = max(0, round((datetime.now(timezone.utc) - fecha).total_seconds()))
        if seg <= 30:
            linea[1].badge("✓ Datos recientes", color="green")
        else:
            linea[1].badge(f"Última lectura hace {seg if seg < 120 else round(seg / 60)} "
                           f"{'s' if seg < 120 else 'min'}", color="orange")
        linea[2].caption(f"Última recepción: {fecha:%d/%m/%Y %H:%M:%S} (hora de Lima)")
    else:
        linea[1].badge("Sin lecturas", color="gray")

    mags = [f["magnitud"] for f in filas]
    vars_ = [f["variacion"] for f in filas]
    m = st.columns(4)
    m[0].metric("Lecturas guardadas", f"{receptor.total_guardadas:,}", border=True)
    m[1].metric("Condición actual", ultima["estado"] if ultima else "—", border=True)
    m[2].metric("Magnitud", f"{ultima['magnitud']:.2f} m/s²" if ultima else "—",
                chart_data=mags[-30:] or None, border=True)
    m[3].metric("Variación", f"{ultima['variacion']:.2f} m/s²" if ultima else "—",
                chart_data=vars_[-30:] or None, chart_type="bar", border=True)

    if not ultima:
        st.info("Todavía no hay lecturas. Inicia Sensor Spot o envía una lectura de prueba.")
    elif ultima["estado"] == "IMPACTO":
        st.error("⚠ Posible impacto durante el traslado. Se generó una alerta automática.")
    elif ultima["estado"] == "MOVIMIENTO":
        st.warning("⚠ El contenedor registra movimiento.")
    else:
        st.success("✓ Operación estable.")

    conteos = {e: sum(1 for f in filas if f["estado"] == e) for e in ESTADOS}
    resumen, analitica, historial, bitacora = st.tabs(
        ["Resumen operativo", "Analítica", "Historial", "Bitácora MQTT"])
    with resumen:
        c = st.columns(3)
        with c[0].container(border=True):
            st.markdown("**Nivel de riesgo**")
            st_echarts(graficos.medidor_riesgo(indice_riesgo(ultima["variacion"]) if ultima else 0),
                       height="240px", key="gauge")
        with c[1].container(border=True):
            st.markdown("**Orientación del sensor**")
            ejes = (ultima["eje_x"], ultima["eje_y"], ultima["eje_z"]) if ultima else (0, 0, 0)
            st_echarts(graficos.radar_sensor(*ejes), height="240px", key="radar")
        with c[2].container(border=True):
            st.markdown("**Composición de estados**")
            st_echarts(graficos.distribucion_estados(conteos), height="240px", key="donut")
    with analitica:
        puntos = [{"hora": f"{a_local(f['recibido_en'], zona):%Y-%m-%d %H:%M:%S}",
                   "variacion": f["variacion"], "estado": f["estado"]} for f in filas]
        st_echarts(graficos.linea_variacion(puntos), height="360px", key="linea")
    with historial:
        if filas:
            df = pd.DataFrame([{
                "Fecha y hora": f"{a_local(f['recibido_en'], zona):%d/%m/%Y %H:%M:%S}",
                "X": round(f["eje_x"], 2), "Y": round(f["eje_y"], 2), "Z": round(f["eje_z"], 2),
                "Magnitud": round(f["magnitud"], 2), "Variación": round(f["variacion"], 2),
                "Estado": f["estado"], "Origen": "prueba" if f["tipo_sensor"] == TIPO_SIMULACION else "sensor",
            } for f in reversed(filas)])
            st.dataframe(df, hide_index=True, width="stretch", height=380)
            st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                               file_name=f"lecturas_{receptor.contenedor}.csv", mime="text/csv")
        else:
            st.caption("Sin lecturas para mostrar.")
    with bitacora:
        lineas = [t for t, _ in receptor.lineas_bitacora()]
        st.code("\n".join(lineas[-200:]) or "Sin eventos.", language=None)


panel()
