"""Tipo de cambio (TA4): el bot RPA del BCRP, ahora en Python y guardando en la nube."""

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from sysdespacho.tipo_cambio.bcrp import ErrorBCRP
from sysdespacho.tipo_cambio.excel import excel_tipo_cambio, excel_verificacion
from sysdespacho.ui import configurar_pagina, datos_cambiaron, tipos_de_cambio, version_datos

sistema = configurar_pagina("Tipo de cambio")
config = sistema.config

st.title("Tipo de cambio BCRP")
st.caption(f"Series {config['BCRP_SERIE_COMPRA']} (compra) y {config['BCRP_SERIE_VENTA']} (venta) · "
           "TC interbancario S/ por US$ · Se usa la COMPRA para valorizar los despachos.")

with st.container(border=True):
    c = st.columns([1, 1, 1])
    fin = c[1].date_input("Hasta", value=date.today(), format="DD/MM/YYYY")
    inicio = c[0].date_input("Desde", value=date.today() - timedelta(days=config.entero("BCRP_DIAS")),
                             format="DD/MM/YYYY")
    c[2].write("")
    ejecutar = c[2].button("Ejecutar bot", type="primary", width="stretch")

if ejecutar:
    try:
        with st.status("Ejecutando el bot del BCRP…", expanded=True) as estado:
            st.write("Abriendo la tabla de resultados del portal…")
            resultado = sistema.bot_bcrp.ejecutar(inicio=inicio, fin=fin)
            st.write(f"{len(resultado.registros)} fechas leídas; verificando con la API oficial…")
            sistema.repo.guardar_tipos_cambio(resultado.registros)
            st.write(f"Guardado en {sistema.repo.nombre}.")
            estado.update(label="Bot completado", state="complete")
        st.session_state["resultado_bcrp"] = resultado
        datos_cambiaron()
    except ErrorBCRP as error:
        st.error(str(error))

resultado = st.session_state.get("resultado_bcrp")
if resultado:
    c = st.columns(4)
    c[0].metric("Fechas con dato", len(resultado.registros), border=True)
    c[1].metric("Fechas «n.d.»", len(resultado.sin_dato), border=True)
    c[2].metric("Coinciden con la API", f"{resultado.coincidencias}/{len(resultado.verificacion)}", border=True)
    c[3].metric("Duración", f"{resultado.segundos_total:.1f} s", border=True)
    if resultado.aviso:
        st.warning(resultado.aviso)
    if resultado.sin_dato:
        st.caption("Sin dato (feriados u otros): " + ", ".join(resultado.sin_dato))
    d = st.columns(2)
    sello = resultado.consultado_en.strftime("%Y%m%d_%H%M%S")
    d[0].download_button("Descargar Excel del tipo de cambio", excel_tipo_cambio(resultado, config.zona_horaria),
                         file_name=f"tipo_cambio_bcrp_sysdespacho_{sello}.xlsx", width="stretch")
    if resultado.verificacion:
        d[1].download_button("Descargar Excel de verificación", excel_verificacion(resultado),
                             file_name=f"verificacion_tipo_cambio_{sello}.xlsx", width="stretch")
    with st.expander("Verificación fecha por fecha"):
        st.dataframe(pd.DataFrame(resultado.verificacion), hide_index=True, width="stretch")

st.subheader("Guardado en la base de datos")
guardados = tipos_de_cambio(sistema, version_datos(), 60)
if not guardados:
    st.info("Todavía no hay tipos de cambio guardados. Pulsa **Ejecutar bot**.")
else:
    tabla = pd.DataFrame(guardados)[["fecha", "compra", "venta"]].sort_values("fecha")
    st.line_chart(tabla.set_index("fecha"), height=260, y_label="S/ por US$")
    st.dataframe(tabla.sort_values("fecha", ascending=False), hide_index=True, width="stretch",
                 column_config={"compra": st.column_config.NumberColumn(format="%.3f"),
                                "venta": st.column_config.NumberColumn(format="%.3f")})
