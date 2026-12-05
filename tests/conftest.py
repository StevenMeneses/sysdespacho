import pytest

from sysdespacho.config import Config
from sysdespacho.datos.repositorio import RepositorioMemoria
from sysdespacho.notificaciones.canales import Notificador
from sysdespacho.sistema import crear_sistema


class NotificadorFalso(Notificador):
    def __init__(self, config):
        super().__init__(config)
        self.enviados = []

    def enviar(self, asunto, texto, canales=None):
        self.enviados.append((asunto, texto, canales))
        return {c: "enviado" for c in (canales or ["correo", "whatsapp"])}


@pytest.fixture
def config():
    return Config({"DATOS_BACKEND": "memoria", "IOT_CONTENEDOR": "CONT-001"})


@pytest.fixture
def sistema(config):
    return crear_sistema(config, repo=RepositorioMemoria(), conectar_mqtt=False,
                         vigilar_retrasos=False, notificador=NotificadorFalso(config))
