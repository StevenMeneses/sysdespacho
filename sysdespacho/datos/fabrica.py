from sysdespacho.config import Config
from sysdespacho.datos.repositorio import Repositorio, RepositorioMemoria


def crear_repositorio(config: Config) -> Repositorio:
    if config.backend_datos == "firestore":
        from sysdespacho.datos.firestore import RepositorioFirestore

        return RepositorioFirestore(
            ruta_credenciales=config.ruta_credenciales_firebase(),
            json_credenciales=config["FIREBASE_CREDENTIALS_JSON"],
        )
    return RepositorioMemoria()
