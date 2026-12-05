"""SysDespacho · Inicio. Ejecutar con:  streamlit run app.py"""

import pandas as pd
import streamlit as st

from sysdespacho.ui import (COLOR_ESTADO, ICONO_PRIORIDAD, alertas_recientes, configurar_pagina,
                            despachos_con_estado, tipos_de_cambio, version_datos)

sistema = configurar_pagina("Inicio")

st.title("SysDespacho")
st.caption("Control de despachos de contenedores de Agroindustrias Huaral · Despachos (TA1) · "
           "Asistente IA (TA2) · Tipo de cambio BCRP (TA3) · Sensor IoT (TA4)")


@st.fragment(run_every=15)
def resumen():
    v = version_datos()
    despachos = despachos_con_estado(sistema, v)
    alertas = alertas_recientes(sistema, v, 10)
    tipos = tipos_de_cambio(sistema, v, 1)
    lecturas = sistema.receptor.lecturas(1)

    c = st.columns(4)
    c[0].metric("Despachos registrados", len(despachos), border=True)
    retrasados = sum(1 for d in despachos if d["estado"] == "RETRASADO")
    c[1].metric("Retrasados", retrasados, border=True)
    total_soles = sum(d["valor_soles"] or 0 for d in despachos)
    c[2].metric("Valor despachado", f"S/ {total_soles:,.2f}", border=True)
    if tipos:
        c[3].metric("Dólar BCRP (compra)", f"S/ {tipos[0]['compra']:.3f}",
                    help=f"Publicado el {tipos[0]['fecha']}", border=True)
    else:
        c[3].metric("Dólar BCRP (compra)", "—", help="Ejecuta el bot en Tipo de cambio", border=True)

    izquierda, derecha = st.columns([3, 2])
    with izquierda.container(border=True):
        st.subheader("Semáforo de despachos")
        if not despachos:
            st.info("Todavía no hay despachos. Regístralos en la página **Despachos** o pídeselo al asistente.")
        else:
            orden = {"ALTA": 0, "MEDIA": 1, "BAJA": 2}
            filas = sorted(despachos, key=lambda d: (orden[d["prioridad"]], d["minutos_restantes"]))
            st.dataframe(pd.DataFrame([{
                "Prioridad": f"{ICONO_PRIORIDAD[d['prioridad']]} {d['prioridad']}",
                "Contenedor": d["contenedor"], "Destino": d["destino"], "Hora": d["hora_programada"],
                "Estado": d["estado"], "Sensor": d["estado_sensor"],
                "Valor S/": d["valor_soles"],
            } for d in filas]), hide_index=True, width="stretch",
                column_config={"Valor S/": st.column_config.NumberColumn(format="%.2f")})

    with derecha.container(border=True):
        st.subheader("Sensor IoT")
        r = sistema.receptor
        conexion = {"conectado": ("● Conectado al broker", "green"), "conectando": ("Conectando…", "gray"),
                    "reconectando": ("Reconectando…", "orange")}.get(r.estado_conexion, ("Sin conexión", "red"))
        st.badge(conexion[0], color=conexion[1])
        if lecturas:
            ultima = lecturas[-1]
            st.markdown(f"**{r.contenedor}** · última lectura: ")
            st.badge(ultima["estado"], color=COLOR_ESTADO[ultima["estado"]])
            st.caption(f"Variación {ultima['variacion']:.2f} m/s² · {r.total_guardadas:,} lecturas guardadas")
        else:
            st.caption(f"{r.contenedor}: sin lecturas todavía.")

    with st.container(border=True):
        st.subheader("Últimas alertas automáticas")
        if not alertas:
            st.caption("Sin alertas. Se generan solas cuando el sensor detecta un impacto o un despacho se retrasa.")
        for a in alertas:
            canales = ", ".join(f"{k}: {v.split(' (')[0]}" for k, v in (a.get("canales") or {}).items())
            icono = "💥" if a["tipo"] == "IMPACTO" else "⏰"
            st.markdown(f"{icono} **{a['asunto']}** · {a['creado']}  \n<small>{canales}</small>",
                        unsafe_allow_html=True)


resumen()
