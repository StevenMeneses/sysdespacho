"""Alertas automáticas: une el sensor (TA4) y los despachos (TA1) con los avisos (TA2)."""

import logging
import threading

from sysdespacho.despachos.clasificador import EstadoDespacho, clasificar
from sysdespacho.tiempo import a_utc, ahora_utc, formatear

log = logging.getLogger(__name__)


class MotorAlertas:
    def __init__(self, repo, notificador, zona="America/Lima", activo=True, minutos_entre_impactos=5):
        self.repo = repo
        self.notificador = notificador
        self.zona = zona
        self.activo = activo
        self.ventana_impacto = max(1, int(minutos_entre_impactos)) * 60

    def _emitir(self, clave: str, tipo: str, contenedor: str, asunto: str, texto: str) -> bool:
        alerta = {"tipo": tipo, "contenedor": contenedor, "asunto": asunto, "mensaje": texto,
                  "creado_en": ahora_utc(), "canales": {}}
        if not self.repo.registrar_alerta(clave, alerta):
            return False  # ya se había emitido
        if self.activo:
            resultado = self.notificador.enviar(asunto, texto)
            self.repo.actualizar_alerta(clave, {"canales": resultado})
        else:
            self.repo.actualizar_alerta(clave, {"canales": {"todos": "alertas automáticas desactivadas"}})
        return True

    def por_lectura(self, lectura: dict) -> bool:
        """Emite una alerta cuando el sensor marca IMPACTO (máximo una cada N minutos por contenedor)."""
        if lectura.get("estado") != "IMPACTO":
            return False
        contenedor = lectura["contenedor"]
        cuando = a_utc(lectura["recibido_en"])
        ventana = int(cuando.timestamp()) // self.ventana_impacto
        despacho = self.repo.obtener_despacho(contenedor) or {}
        texto = (
            "SysDespacho · ALERTA DE IMPACTO\n"
            f"Contenedor: {contenedor}\n"
            f"Cliente: {despacho.get('cliente', '—')}\n"
            f"Destino: {despacho.get('destino', '—')}\n"
            f"Hora: {formatear(cuando, self.zona, '%d/%m/%Y %H:%M:%S')} (Lima)\n"
            f"Variación: {lectura['variacion']:.2f} m/s² (límite de impacto 2,50)\n"
            "Acción sugerida: revisar la carga."
        )
        return self._emitir(f"IMPACTO_{contenedor}_{ventana}", "IMPACTO", contenedor,
                            f"⚠ Impacto detectado en {contenedor}", texto)

    def revisar_retrasos(self, ahora=None) -> int:
        """Emite una alerta por cada despacho que pasó a RETRASADO (una sola vez por despacho)."""
        ahora = ahora or ahora_utc()
        emitidas = 0
        for d in self.repo.listar_despachos():
            hora = a_utc(d["hora_programada"])
            if clasificar(hora, ahora) != EstadoDespacho.RETRASADO:
                continue
            texto = (
                "SysDespacho · DESPACHO RETRASADO\n"
                f"Contenedor: {d['contenedor']}\n"
                f"Cliente: {d.get('cliente', '—')}\n"
                f"Destino: {d.get('destino', '—')}\n"
                f"Hora programada: {formatear(hora, self.zona)} (Lima)"
            )
            clave = f"RETRASO_{d['contenedor']}_{int(hora.timestamp())}"
            if self._emitir(clave, "RETRASO", d["contenedor"], f"Despacho retrasado: {d['contenedor']}", texto):
                emitidas += 1
        return emitidas


class VigilanteRetrasos(threading.Thread):
    """Revisa los retrasos en segundo plano cada ``intervalo`` segundos."""

    def __init__(self, motor: MotorAlertas, intervalo: int = 120):
        super().__init__(daemon=True, name="vigilante-retrasos")
        self.motor = motor
        self.intervalo = intervalo
        self._parar = threading.Event()
        self.ultimo_error = ""

    def run(self):
        while not self._parar.is_set():
            try:
                self.motor.revisar_retrasos()
                self.ultimo_error = ""
            except Exception as error:
                self.ultimo_error = str(error)
                log.warning("No se pudieron revisar los retrasos: %s", error)
            self._parar.wait(self.intervalo)

    def detener(self):
        self._parar.set()
