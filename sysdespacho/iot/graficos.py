"""Opciones de ECharts para los gráficos del panel (mismo diseño que la versión web)."""

from typing import List

from sysdespacho.iot.clasificacion import (
    COLORES,
    ESTADOS,
    LIMITE_IMPACTO,
    LIMITE_MOVIMIENTO,
)

TEXTO = {"color": "#CBD5E1"}


def medidor_riesgo(riesgo: int) -> dict:
    return {
        "textStyle": TEXTO,
        "series": [{
            "type": "gauge", "min": 0, "max": 100, "startAngle": 210, "endAngle": -30, "radius": "92%",
            "axisLine": {"lineStyle": {"width": 16, "color": [[0.3, "#22C55E"], [0.6, "#F59E0B"], [1, "#EF4444"]]}},
            "pointer": {"width": 6, "itemStyle": {"color": "#2F80ED"}},
            "axisTick": {"distance": -16, "length": 6, "lineStyle": {"color": "#fff", "width": 1}},
            "splitLine": {"distance": -16, "length": 16, "lineStyle": {"color": "#fff", "width": 2}},
            "axisLabel": {"color": "#CBD5E1", "distance": 22, "fontSize": 11},
            "detail": {"valueAnimation": True, "formatter": "{value}%", "color": "#F3F6FA",
                       "fontSize": 26, "offsetCenter": [0, "62%"]},
            "title": {"offsetCenter": [0, "86%"], "color": "#94A3B8", "fontSize": 13},
            "data": [{"value": riesgo, "name": "Índice de riesgo"}],
        }],
    }


def radar_sensor(eje_x: float, eje_y: float, eje_z: float) -> dict:
    ejes = [abs(eje_x), abs(eje_y), abs(eje_z)]
    maximo = max(12, *ejes) * 1.05
    return {
        "textStyle": TEXTO,
        "tooltip": {"trigger": "item"},
        "radar": {
            "indicator": [{"name": n, "max": maximo} for n in ("Eje X", "Eje Y", "Eje Z")],
            "radius": "62%",
            "axisName": TEXTO,
            "splitLine": {"lineStyle": {"color": "#26364D"}},
            "splitArea": {"areaStyle": {"color": ["#111C2E", "#16243A"]}},
            "axisLine": {"lineStyle": {"color": "#26364D"}},
        },
        "series": [{
            "type": "radar",
            "data": [{"value": [round(v, 2) for v in ejes], "name": "Aceleración (m/s²)"}],
            "areaStyle": {"color": "rgba(47,128,237,.35)"},
            "lineStyle": {"color": "#2F80ED", "width": 2},
            "itemStyle": {"color": "#2F80ED"},
        }],
    }


def distribucion_estados(conteos: dict) -> dict:
    return {
        "textStyle": TEXTO,
        "tooltip": {"trigger": "item", "formatter": "{b}: {c} ({d}%)"},
        "legend": {"bottom": 0, "textStyle": TEXTO},
        "series": [{
            "type": "pie", "radius": ["48%", "70%"], "center": ["50%", "45%"],
            "label": {"color": "#CBD5E1", "formatter": "{b}\n{d}%"},
            "data": [
                {"name": e, "value": conteos[e], "itemStyle": {"color": COLORES[e]}}
                for e in ESTADOS if conteos.get(e, 0) > 0
            ],
        }],
    }


def linea_variacion(puntos: List[dict]) -> dict:
    """``puntos``: lista de {"hora": "AAAA-MM-DD HH:MM:SS" (hora local), "variacion", "estado"}."""
    gris = {"color": "#94A3B8"}
    return {
        "textStyle": TEXTO,
        "animation": False,
        "tooltip": {"trigger": "axis"},
        "grid": {"left": 48, "right": 72, "top": 36, "bottom": 40},
        "xAxis": {
            "type": "time", "axisLabel": {**gris, "formatter": "{HH}:{mm}:{ss}"},
            "axisLine": {"lineStyle": {"color": "#26364D"}},
            "name": "Fecha y hora", "nameLocation": "middle", "nameGap": 28, "nameTextStyle": gris,
        },
        "yAxis": {
            "type": "value", "name": "Variación (m/s²)", "nameTextStyle": gris,
            "axisLabel": gris, "splitLine": {"lineStyle": {"color": "#1E2B40"}},
        },
        "series": [{
            "type": "line", "showSymbol": True, "symbolSize": 5,
            "data": [
                {"value": [p["hora"], p["variacion"]], "itemStyle": {"color": COLORES[p["estado"]]}}
                for p in puntos
            ],
            "lineStyle": {"color": "#2F80ED", "width": 1.5},
            "markLine": {
                "symbol": "none",
                "label": {"color": "#CBD5E1", "formatter": "{b}", "position": "end"},
                "data": [
                    {"yAxis": LIMITE_MOVIMIENTO, "name": "Movimiento",
                     "lineStyle": {"color": "#F59E0B", "type": "dashed"}},
                    {"yAxis": LIMITE_IMPACTO, "name": "Impacto",
                     "lineStyle": {"color": "#EF4444", "type": "dashed"}},
                ],
            },
        }],
    }
