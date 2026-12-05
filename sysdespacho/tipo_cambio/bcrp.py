"""Bot del tipo de cambio del BCRP en Python (TA4).

Hace lo mismo que el flujo de n8n del informe:
1. Abre la tabla de resultados del portal de series estadísticas.
2. Lee las filas (td.periodo, td.dato) y convierte fechas como 09Oct26 o 01Set26.
3. Aparta los días «n.d.» y exige un mínimo de fechas.
4. Verifica cada fecha contra la API oficial (redondeando a 3 decimales).
"""

import re
import time
from decimal import ROUND_HALF_UP, Decimal
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

import requests
from bs4 import BeautifulSoup

MESES = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9, "sep": 9, "oct": 10, "nov": 11, "dic": 12,
}
PATRON_FECHA = re.compile(r"^(\d{1,2})\.?([A-Za-zÁÉÍÓÚáéíóú]{3})\.?(\d{2})$")
SIN_DATO = "n.d."


class ErrorBCRP(RuntimeError):
    """Incidencia que detiene el bot con un mensaje claro."""


def fecha_bcrp(texto: str) -> date:
    """'09Oct26' (tabla) o '09.Oct.26' (API) → date(2026, 10, 9)."""
    m = PATRON_FECHA.match(texto.strip())
    if not m:
        raise ValueError(f"Fecha del BCRP no reconocida: {texto!r}")
    dia, mes, anio = m.groups()
    numero_mes = MESES.get(mes.lower())
    if not numero_mes:
        raise ValueError(f"Mes del BCRP no reconocido: {mes!r}")
    return date(2000 + int(anio), numero_mes, int(dia))


def _valor(texto: str) -> Optional[float]:
    texto = texto.strip()
    if not texto or texto.lower() == SIN_DATO:
        return None
    return float(texto.replace(",", "."))


def _a_3_decimales(texto) -> Optional[float]:
    """Redondea como la tabla del BCRP (mitad hacia arriba): 3.3585 → 3.359.
    ``round()`` de Python daría 3.358 por la representación binaria."""
    texto = str(texto).strip()
    if not texto or texto.lower() == SIN_DATO:
        return None
    return float(Decimal(texto).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))


@dataclass
class ResultadoBot:
    inicio: date
    fin: date
    url_consulta: str
    url_api: str
    registros: List[dict] = field(default_factory=list)
    sin_dato: List[str] = field(default_factory=list)
    verificacion: List[dict] = field(default_factory=list)
    segundos_extraccion: float = 0.0
    segundos_total: float = 0.0
    consultado_en: Optional[datetime] = None
    aviso: str = ""

    @property
    def coincidencias(self) -> int:
        return sum(1 for v in self.verificacion if v["resultado"] == "Coincide")

    @property
    def verificado(self) -> bool:
        return bool(self.verificacion) and self.coincidencias == len(self.verificacion)


class BotTipoCambio:
    def __init__(self, base_url="https://estadisticas.bcrp.gob.pe", serie_compra="PD04637PD",
                 serie_venta="PD04638PD", minimo_fechas=10, sesion=None, reintentos=3, timeout=20):
        self.base = base_url.rstrip("/")
        self.serie_compra = serie_compra
        self.serie_venta = serie_venta
        self.minimo = minimo_fechas
        self.sesion = sesion or requests.Session()
        self.sesion.headers.setdefault("User-Agent", "SysDespacho-Bot/2.0 (+UTP TIC)")
        self.reintentos = reintentos
        self.timeout = timeout

    # ---------- URLs ----------
    @property
    def series(self) -> str:
        return f"{self.serie_compra}-{self.serie_venta}"

    def url_tabla(self, inicio: date, fin: date) -> str:
        return (f"{self.base}/estadisticas/series/diarias/resultados/"
                f"{self.series}/html/{inicio.isoformat()}/{fin.isoformat()}/")

    def url_api(self, inicio: date, fin: date) -> str:
        return (f"{self.base}/estadisticas/series/api/"
                f"{self.series}/json/{inicio.isoformat()}/{fin.isoformat()}/")

    # ---------- Red ----------
    def _get(self, url: str) -> requests.Response:
        ultimo_error = None
        for intento in range(self.reintentos):
            try:
                respuesta = self.sesion.get(url, timeout=self.timeout)
                if respuesta.status_code == 403:
                    raise ErrorBCRP(f"No se pudo abrir {url} — el portal denegó el acceso (error 403).")
                respuesta.raise_for_status()
                return respuesta
            except ErrorBCRP:
                raise
            except requests.exceptions.ConnectionError as error:
                ultimo_error = "no se encontró la dirección del portal o no hay conexión"
                if "Name or service not known" not in str(error) and "getaddrinfo" not in str(error):
                    ultimo_error = "no hay conexión con el portal"
            except requests.exceptions.Timeout:
                ultimo_error = "el portal no respondió a tiempo"
            except requests.exceptions.HTTPError as error:
                ultimo_error = f"el portal respondió con error {error.response.status_code}"
            if intento < self.reintentos - 1:
                time.sleep(1 + intento)
        raise ErrorBCRP(f"El bot no obtuvo datos. No se pudo abrir {url} — {ultimo_error}.")

    # ---------- Extracción ----------
    @staticmethod
    def leer_tabla(html: str):
        """Devuelve (registros, fechas_sin_dato) a partir del HTML del portal."""
        sopa = BeautifulSoup(html, "html.parser")
        tabla = sopa.select_one("table.series")
        if tabla is None:
            raise ErrorBCRP("La página del BCRP no contiene la tabla de resultados (table.series).")
        registros, sin_dato = [], []
        # El portal cierra filas con </tr> de más, lo que rompe el árbol de la tabla.
        # Por eso se recorren las celdas en el orden del documento: cada td.periodo
        # va seguido de sus dos td.dato (compra y venta).
        for periodo in tabla.find_all_next("td", class_="periodo"):
            datos = periodo.find_all_next("td", class_=["dato", "periodo"], limit=2)
            if len(datos) < 2 or any("periodo" in d.get("class", []) for d in datos):
                continue
            texto_fecha = periodo.get_text(strip=True)
            compra, venta = _valor(datos[0].get_text()), _valor(datos[1].get_text())
            if compra is None or venta is None:
                sin_dato.append(texto_fecha)
                continue
            registros.append({
                "fecha": fecha_bcrp(texto_fecha).isoformat(),
                "fecha_bcrp": texto_fecha,
                "compra": compra,
                "venta": venta,
            })
        registros.sort(key=lambda r: r["fecha"])
        return registros, sin_dato

    @staticmethod
    def leer_api(datos_json: dict) -> Dict[str, dict]:
        resultado = {}
        for periodo in datos_json.get("periods", []):
            valores = periodo.get("values", [])
            if len(valores) < 2:
                continue
            compra, venta = _a_3_decimales(valores[0]), _a_3_decimales(valores[1])
            if compra is None or venta is None:
                continue
            fecha = fecha_bcrp(periodo["name"]).isoformat()
            resultado[fecha] = {"compra": compra, "venta": venta}
        return resultado

    @staticmethod
    def comparar(registros: List[dict], api: Dict[str, dict]) -> List[dict]:
        filas = []
        for r in registros:
            oficial = api.get(r["fecha"])
            if oficial is None:
                resultado = "No está en la API"
            elif abs(oficial["compra"] - r["compra"]) < 0.0005 and abs(oficial["venta"] - r["venta"]) < 0.0005:
                resultado = "Coincide"
            else:
                resultado = "Diferente"
            filas.append({
                "fecha": r["fecha"],
                "compra_tabla": r["compra"], "venta_tabla": r["venta"],
                "compra_api": oficial["compra"] if oficial else None,
                "venta_api": oficial["venta"] if oficial else None,
                "resultado": resultado,
            })
        return filas

    def _leer_api_con_reintentos(self, url: str) -> Optional[Dict[str, dict]]:
        for intento in range(self.reintentos):
            try:
                return self.leer_api(self._get(url).json())
            except ValueError:  # la respuesta no fue JSON (página anti-bots)
                time.sleep(2 * (intento + 1))
        return None

    # ---------- Ejecución completa ----------
    def ejecutar(self, inicio: Optional[date] = None, fin: Optional[date] = None,
                 dias: int = 30, verificar: bool = True) -> ResultadoBot:
        t0 = time.perf_counter()
        fin = fin or date.today()
        inicio = inicio or fin - timedelta(days=dias)
        if inicio > fin:
            raise ErrorBCRP("La fecha de inicio es posterior a la fecha de fin.")

        resultado = ResultadoBot(inicio, fin, self.url_tabla(inicio, fin), self.url_api(inicio, fin),
                                 consultado_en=datetime.now(timezone.utc))
        # El portal tiene protección anti-bots: a veces responde con una página de
        # verificación en lugar de la tabla. En ese caso se espera y se reintenta.
        for intento in range(self.reintentos):
            html = self._get(resultado.url_consulta).text
            try:
                resultado.registros, resultado.sin_dato = self.leer_tabla(html)
                break
            except ErrorBCRP:
                if intento == self.reintentos - 1:
                    raise
                time.sleep(2 * (intento + 1))

        if len(resultado.registros) < self.minimo:
            raise ErrorBCRP(
                f"El BCRP devolvió solo {len(resultado.registros)} fechas con datos entre "
                f"{inicio.isoformat()} y {fin.isoformat()}; se necesitan al menos {self.minimo}. "
                "Amplíe el rango de fechas."
            )
        for r in resultado.registros:
            r.update({
                "serie_compra": self.serie_compra,
                "serie_venta": self.serie_venta,
                "fuente": resultado.url_consulta,
                "consultado_en": resultado.consultado_en,
            })
        resultado.segundos_extraccion = round(time.perf_counter() - t0, 3)

        if verificar:
            api = self._leer_api_con_reintentos(resultado.url_api)
            if api is None:
                resultado.aviso = ("No se pudo verificar con la API del BCRP (respondió con una "
                                   "página de verificación). Los datos de la tabla sí se guardaron.")
            else:
                resultado.verificacion = self.comparar(resultado.registros, api)
        resultado.segundos_total = round(time.perf_counter() - t0, 3)
        return resultado
