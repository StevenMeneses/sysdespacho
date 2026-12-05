"""Despachos (TA1): registrar, ver el semáforo y exportar a Excel con el valor en soles."""

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from sysdespacho import demo
from sysdespacho.tipo_cambio.excel import excel_despachos
from sysdespacho.tiempo import a_local, ahora_utc
from sysdespacho.ui import ICONO_PRIORIDAD, configurar_pagina, datos_cambiaron, despachos_con_estado, version_datos

sistema = configurar_pagina("Despachos")
zona = sistema.config.zona_horaria

st.title("Despachos")
st.caption("Estado por hora (A_TIEMPO / PROXIMO / RETRASADO) + sensor + valor en soles = prioridad.")
if "aviso_despachos" in st.session_state:
    st.success(st.session_state.pop("aviso_despachos"))

with st.expander("Registrar despacho", expanded=False, icon="➕"):
    ahora = a_local(ahora_utc(), zona) + timedelta(hours=1)
    with st.form("nuevo_despacho", clear_on_submit=True):
        c = st.columns(3)
        contenedor = c[0].text_input("Contenedor", placeholder="CONT-001")
        cliente = c[1].text_input("Cliente")
        destino = c[2].selectbox("Destino", ["Puerto del Callao", "Puerto de Paita", "Puerto de Chancay", "Otro"])
        c = st.columns(3)
        fecha = c[0].date_input("Fecha programada", value=ahora.date(), format="DD/MM/YYYY")
        hora = c[1].time_input("Hora programada (Lima)", value=ahora.time().replace(second=0, microsecond=0))
        valor = c[2].number_input("Valor (US$)", min_value=0.0, step=1000.0, format="%.2f")
        if st.form_submit_button("Registrar", type="primary"):
            try:
                sistema.despachos.registrar(contenedor=contenedor, cliente=cliente, destino=destino,
                                            hora_programada=datetime.combine(fecha, hora), valor_usd=valor)
                datos_cambiaron()
                st.success(f"Despacho {contenedor.strip().upper()} registrado en {sistema.repo.nombre}.")
            except Exception as error:
                st.error(f"No se pudo registrar: {error}")


ORIGENES = {"asistente_ia": "🤖 Asistente IA", "automatizacion_completa": "🤖 Asistente IA (con avisos)",
            "panel": "📝 Formulario", "demo": "🎬 Demostración"}


@st.fragment(run_every=10)
def tabla():
    despachos = despachos_con_estado(sistema, version_datos())
    if not despachos:
        st.info("No hay despachos registrados.")
        return
    filtro = st.segmented_control("Prioridad", ["Todas", "ALTA", "MEDIA", "BAJA"], default="Todas")
    visibles = [d for d in despachos if filtro in (None, "Todas") or d["prioridad"] == filtro]
    st.dataframe(pd.DataFrame([{
        "Prioridad": f"{ICONO_PRIORIDAD[d['prioridad']]} {d['prioridad']}",
        "Contenedor": d["contenedor"], "Cliente": d["cliente"], "Destino": d["destino"],
        "Hora programada": d["hora_programada"], "Minutos": d["minutos_restantes"],
        "Estado": d["estado"], "Sensor": d["estado_sensor"], "US$": d["valor_usd"],
        "TC compra": d["tipo_cambio_compra"], "S/": d["valor_soles"],
        "Creado por": ORIGENES.get(d.get("origen"), d.get("origen") or "Panel"),
    } for d in visibles]), hide_index=True, width="stretch",
        column_config={"US$": st.column_config.NumberColumn(format="%.2f"),
                       "S/": st.column_config.NumberColumn(format="%.2f"),
                       "TC compra": st.column_config.NumberColumn(format="%.3f")})
    sin_tc = sum(1 for d in despachos if d["valor_usd"] and d["valor_soles"] is None)
    if sin_tc:
        st.caption(f"{sin_tc} despacho(s) sin valor en soles: ejecuta el bot en **Tipo de cambio**.")
    st.download_button("Descargar Excel (con valor en soles)", excel_despachos(despachos),
                       file_name="despachos_sysdespacho.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


tabla()

with st.expander("Datos de demostración", icon="🎬"):
    st.caption("Crea 5 despachos de ejemplo (uno retrasado, uno próximo y CONT-001 con el sensor) "
               "y trae el tipo de cambio si no hay. Ojo: si las alertas están configuradas, "
               "el despacho retrasado enviará un aviso real.")
    c = st.columns(2)
    if c[0].button("Cargar demostración", width="stretch"):
        with st.spinner("Cargando…"):
            r = demo.cargar(sistema)
        datos_cambiaron()
        st.session_state["aviso_despachos"] = f"Demostración cargada: {r['despachos']} despachos · tipo de cambio: {r['tipo_cambio']}"
        st.rerun()
    if c[1].button("Borrar demostración", width="stretch"):
        st.session_state["aviso_despachos"] = f"Despachos de demostración eliminados: {demo.borrar(sistema)}"
        datos_cambiaron()
        st.rerun()

with st.expander("Eliminar despacho", icon="🗑️"):
    codigos = [d["contenedor"] for d in despachos_con_estado(sistema, version_datos())]
    elegido = st.selectbox("Contenedor", codigos, index=None, placeholder="Elige un contenedor")
    if elegido and st.button(f"Eliminar {elegido}", type="secondary"):
        sistema.repo.eliminar_despacho(elegido)
        datos_cambiaron()
        st.rerun()
