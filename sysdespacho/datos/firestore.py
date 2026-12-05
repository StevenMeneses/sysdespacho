"""Almacenamiento en Cloud Firestore (proyecto Firebase ``sysdespacho-tic``).

Se usa el SDK de administrador (firebase-admin) con una cuenta de servicio, por
eso las reglas de seguridad pueden quedar cerradas para los clientes.
"""

import json
from datetime import date
from typing import List, Optional

import firebase_admin
from firebase_admin import credentials, firestore
from google.api_core.exceptions import AlreadyExists
from google.cloud.firestore_v1.base_query import FieldFilter

from sysdespacho.datos.repositorio import Repositorio, id_lectura

NOMBRE_APP = "sysdespacho"


def _app(ruta_credenciales=None, json_credenciales: str = ""):
    try:
        return firebase_admin.get_app(NOMBRE_APP)
    except ValueError:
        pass
    if json_credenciales:
        cred = credentials.Certificate(json.loads(json_credenciales))
    else:
        cred = credentials.Certificate(str(ruta_credenciales))
    return firebase_admin.initialize_app(cred, name=NOMBRE_APP)


def _doc(snapshot) -> dict:
    datos = snapshot.to_dict() or {}
    datos.setdefault("id", snapshot.id)
    return datos


class RepositorioFirestore(Repositorio):
    en_la_nube = True

    def __init__(self, ruta_credenciales=None, json_credenciales: str = "", cliente=None):
        if cliente is None:
            app = _app(ruta_credenciales, json_credenciales)
            cliente = firestore.client(app=app)
        self.db = cliente
        proyecto = getattr(cliente, "project", "")
        self.nombre = f"Firestore ({proyecto})" if proyecto else "Firestore"

    # ---------- Despachos ----------
    def guardar_despacho(self, despacho):
        self.db.collection("despachos").document(despacho["contenedor"]).set(despacho)

    def obtener_despacho(self, contenedor):
        snap = self.db.collection("despachos").document(contenedor).get()
        return _doc(snap) if snap.exists else None

    def listar_despachos(self, limite=200):
        consulta = self.db.collection("despachos").order_by("hora_programada").limit(limite)
        return [_doc(s) for s in consulta.stream()]

    def eliminar_despacho(self, contenedor):
        self.db.collection("despachos").document(contenedor).delete()

    # ---------- Lecturas IoT ----------
    def _lecturas(self, contenedor):
        # sensores/{contenedor}/lecturas → no necesita índices compuestos
        return self.db.collection("sensores").document(contenedor).collection("lecturas")

    def guardar_lectura(self, lectura):
        coleccion = self._lecturas(lectura["contenedor"])
        clave = id_lectura(lectura)
        if clave is None:
            coleccion.add(lectura)
            return True
        try:
            coleccion.document(clave).create(lectura)  # falla si ya existe → sin duplicados
            return True
        except AlreadyExists:
            return False

    def lecturas_recientes(self, contenedor, limite=100):
        consulta = (
            self._lecturas(contenedor)
            .order_by("recibido_en", direction=firestore.Query.DESCENDING)
            .limit(limite)
        )
        return list(reversed([_doc(s) for s in consulta.stream()]))

    def contar_lecturas(self, contenedor):
        resultado = self._lecturas(contenedor).count().get()
        return int(resultado[0][0].value)

    # ---------- Tipo de cambio ----------
    def guardar_tipos_cambio(self, registros):
        lote = self.db.batch()
        for r in registros:
            lote.set(self.db.collection("tipo_cambio").document(r["fecha"]), r)
        lote.commit()
        return len(registros)

    def tipo_cambio_hasta(self, fecha: date):
        consulta = (
            self.db.collection("tipo_cambio")
            .where(filter=FieldFilter("fecha", "<=", fecha.isoformat()))
            .order_by("fecha", direction=firestore.Query.DESCENDING)
            .limit(1)
        )
        filas = [_doc(s) for s in consulta.stream()]
        return filas[0] if filas else None

    def listar_tipos_cambio(self, limite=60):
        consulta = (
            self.db.collection("tipo_cambio")
            .order_by("fecha", direction=firestore.Query.DESCENDING)
            .limit(limite)
        )
        return [_doc(s) for s in consulta.stream()]

    # ---------- Alertas ----------
    def registrar_alerta(self, clave, alerta):
        try:
            self.db.collection("alertas").document(clave).create(alerta)
            return True
        except AlreadyExists:
            return False

    def actualizar_alerta(self, clave, cambios):
        self.db.collection("alertas").document(clave).set(cambios, merge=True)

    def listar_alertas(self, limite=50):
        consulta = (
            self.db.collection("alertas")
            .order_by("creado_en", direction=firestore.Query.DESCENDING)
            .limit(limite)
        )
        return [_doc(s) for s in consulta.stream()]
