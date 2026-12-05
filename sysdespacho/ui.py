"""Piezas compartidas por las páginas de Streamlit."""

import streamlit as st

from sysdespacho.config import cargar_config
from sysdespacho.sistema import crear_sistema
from sysdespacho.tiempo import formatear

COLOR_ESTADO = {"A_TIEMPO": "green", "PROXIMO": "orange", "RETRASADO": "red",
                "NORMAL": "green", "MOVIMIENTO": "orange", "IMPACTO": "red", "SIN_SENSOR": "gray"}
COLOR_PRIORIDAD = {"ALTA": "red", "MEDIA": "orange", "BAJA": "green"}
ICONO_PRIORIDAD = {"ALTA": "🔴", "MEDIA": "🟡", "BAJA": "🟢"}


def _secretos():
    try:
        return dict(st.secrets)
    except Exception:
        return {}


def _huella_secretos() -> str:
    """Cambia cuando se editan los Secrets de Streamlit Cloud (sin exponer su contenido)."""
    import hashlib
    import json
    return hashlib.sha256(json.dumps(_secretos(), sort_keys=True, default=str).encode()).hexdigest()


@st.cache_resource(show_spinner="Conectando con la base de datos…", max_entries=1)
def _sistema_para(huella: str):
    return crear_sistema(cargar_config(_secretos()))


def obtener_sistema():
    """Un sistema por configuración: si cambian los Secrets, se arma de nuevo con las claves nuevas."""
    return _sistema_para(_huella_secretos())


def configurar_pagina(titulo: str):
    st.set_page_config(page_title=f"SysDespacho | {titulo}", page_icon="🚢", layout="wide")
    sistema = obtener_sistema()
    with st.sidebar:
        st.caption("SYSDESPACHO · Agroindustrias Huaral")
        nube = "☁️" if sistema.repo.en_la_nube else "💾"
        st.markdown(f"{nube} **Datos:** {sistema.repo.nombre}")
        if not sistema.repo.en_la_nube:
            st.caption("Sin clave de Firebase: los datos se borran al reiniciar.")
    return sistema


@st.cache_data(ttl=30, show_spinner=False)
def despachos_con_estado(_sistema, version: int):
    zona = _sistema.config.zona_horaria
    return [{**e.como_dict(zona), "origen": e.despacho.get("origen", "panel")} for e in _sistema.despachos.todos()]


@st.cache_data(ttl=30, show_spinner=False)
def alertas_recientes(_sistema, version: int, limite: int = 50):
    zona = _sistema.config.zona_horaria
    filas = _sistema.repo.listar_alertas(limite)
    for f in filas:
        f["creado"] = formatear(f.get("creado_en"), zona, "%d/%m/%Y %H:%M:%S")
    return filas


@st.cache_data(ttl=300, show_spinner=False)
def tipos_de_cambio(_sistema, version: int, limite: int = 60):
    return _sistema.repo.listar_tipos_cambio(limite)


def version_datos() -> int:
    """Cambia cuando alguien (una página o el asistente IA) modifica datos, para refrescar las cachés
    en todas las sesiones abiertas."""
    return obtener_sistema().despachos.version * 1000 + st.session_state.setdefault("version_datos", 0)


def datos_cambiaron():
    st.session_state["version_datos"] = version_datos() + 1
    obtener_sistema().despachos.invalidar_cache()
    despachos_con_estado.clear()
    alertas_recientes.clear()
    tipos_de_cambio.clear()
