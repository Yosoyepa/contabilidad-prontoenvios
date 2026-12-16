"""Fixtures comunes de pytest. Este archivo en la raiz pone el proyecto en sys.path.

Lo mantiene Servicios compartidos: las areas NO lo editan. Si una prueba necesita algo distinto, defina en su propio
archivo una fixture con el mismo nombre (la del archivo gana sobre esta).

Fixtures disponibles para cualquier archivo de tests/:

    db_path     ruta de una base nueva ya inicializada (sin servidor web)
    conn        conexion a esa base
    app         aplicacion web con una carpeta de datos temporal nueva (app.state.settings.db_path es su base)
    admin       TestClient con sesion de la administradora (creada por /primer-uso; negocio «Prontoenvíos Pasto»)
    cajero      TestClient con sesion de un cajero (usuario «cajero»), creado por la administradora
    entrar      entrar(usuario, clave) -> TestClient con sesion (falla la prueba si no puede ingresar)
    cuentas     {clave: id} de las cuentas de fabrica: efectivo, nequi1, nequi2, banco ...
    sql         sql(texto, parametros=()) -> lista de dicts; lee o escribe en la base de `app` (confirma al terminar).
                Sirve para preparar datos que la API no permite crear (fechas viejas, cierres, etc.)
    permisos    permisos(informes=False, ...) cambia lo que puede ver el cajero (F15), como lo haria Configuracion
    venta       venta(cliente, guia=None, valor=12000, fecha=DIA, **extra) -> respuesta de POST /api/movimientos
                (ingreso en efectivo)

Constantes: CLAVE_ADMIN, CLAVE_CAJERO y DIA (2026-03-10) estan en este archivo; en las pruebas use las fixtures.
"""
from __future__ import annotations

import json

import pytest

from app import db

CLAVE_ADMIN = "prueba-admin-123"
CLAVE_CAJERO = "prueba-cajero-123"
DIA = "2026-03-10"
NEGOCIO = "Prontoenvíos Pasto"


@pytest.fixture
def db_path(tmp_path):
    ruta = tmp_path / "prueba.db"
    db.inicializar(ruta)
    return ruta


@pytest.fixture
def conn(db_path):
    c = db.conectar(db_path)
    yield c
    c.close()


@pytest.fixture
def app(tmp_path):
    from app.config import Settings
    from app.main import create_app

    return create_app(Settings(data_dir=tmp_path / "datos", abrir_navegador=False))


@pytest.fixture
def entrar(app):
    from fastapi.testclient import TestClient

    def _entrar(usuario: str, clave: str):
        c = TestClient(app)
        r = c.post("/login", data={"usuario": usuario, "clave": clave}, follow_redirects=False)
        assert r.status_code == 303, r.text
        return c

    return _entrar


@pytest.fixture
def admin(app):
    from fastapi.testclient import TestClient

    c = TestClient(app)
    r = c.post("/primer-uso", data={"negocio": NEGOCIO, "nombre": "Administradora", "usuario": "admin",
                                    "clave": CLAVE_ADMIN, "clave2": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c


@pytest.fixture
def cajero(app, admin, entrar):
    r = admin.post("/api/usuarios", json={"usuario": "cajero", "nombre": "Cajero", "clave": CLAVE_CAJERO,
                                          "rol": "cajero"})
    assert r.status_code == 200, r.text
    return entrar("cajero", CLAVE_CAJERO)


@pytest.fixture
def cuentas(admin):
    return {c["clave"]: c["id"] for c in admin.get("/api/catalogos").json()["cuentas"] if c.get("clave")}


@pytest.fixture
def sql(app):
    def _sql(texto: str, parametros=()):
        c = db.conectar(app.state.settings.db_path)
        try:
            with db.transaccion(c):
                return db.filas(c, texto, parametros)
        finally:
            c.close()

    return _sql


@pytest.fixture
def permisos(admin):
    def _permisos(**valores):
        todos = {"informes": True, "bancos": True, "movimientos": True, "cartera": True, **valores}
        r = admin.put("/api/config", json={"permisos_cajero": json.dumps(todos)})
        assert r.status_code == 200, r.text
        return todos

    return _permisos


@pytest.fixture
def venta(cuentas):
    def _venta(cliente, guia=None, valor=12000, fecha=DIA, **extra):
        datos = {"fecha": fecha, "tipo": "ingreso", "valor": valor, "cuenta_id": cuentas["efectivo"], "guia": guia,
                 **extra}
        return cliente.post("/api/movimientos", json=datos)

    return _venta
