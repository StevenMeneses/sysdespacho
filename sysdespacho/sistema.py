"""Arma todo el sistema: una sola base de datos compartida por las cuatro TAs."""

from dataclasses import dataclass
from typing import Optional

from sysdespacho.alertas import MotorAlertas, VigilanteRetrasos
from sysdespacho.config import Config, cargar_config
from sysdespacho.datos import crear_repositorio
from sysdespacho.despachos.servicio import ServicioDespachos
from sysdespacho.ia.herramientas import Herramientas
from sysdespacho.iot.receptor import ReceptorIoT
from sysdespacho.notificaciones.canales import Notificador
from sysdespacho.tipo_cambio.servicio import crear_bot


@dataclass
class Sistema:
    config: Config
    repo: object
    despachos: ServicioDespachos
    notificador: Notificador
    alertas: MotorAlertas
    receptor: ReceptorIoT
    bot_bcrp: object
    herramientas: Optional[Herramientas] = None
    vigilante: Optional[VigilanteRetrasos] = None


def crear_sistema(config: Optional[Config] = None, repo=None, conectar_mqtt: bool = True,
                  vigilar_retrasos: bool = True, notificador=None) -> Sistema:
    config = config or cargar_config()
    repo = repo or crear_repositorio(config)
    zona = config.zona_horaria
    notificador = notificador or Notificador(config)
    alertas = MotorAlertas(repo, notificador, zona, activo=config.booleano("ALERTAS_AUTOMATICAS"),
                           minutos_entre_impactos=config.entero("MINUTOS_ENTRE_ALERTAS_IMPACTO"))
    receptor = ReceptorIoT(config, repo, alertas)
    servicio = ServicioDespachos(repo, zona, ultima_lectura_en_memoria=receptor.ultima_lectura_de)
    sistema = Sistema(config, repo, servicio, notificador, alertas, receptor, crear_bot(config))
    sistema.herramientas = Herramientas(sistema)
    receptor.iniciar(conectar=conectar_mqtt)
    if vigilar_retrasos:
        sistema.vigilante = VigilanteRetrasos(alertas, config.entero("ALERTAS_INTERVALO_SEGUNDOS"))
        sistema.vigilante.start()
    return sistema
