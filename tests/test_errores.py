"""Pruebas de los errores de la capa web (API-12, API-15, SER-15): mensajes en espanol, pagina de error propia,
registro del detalle tecnico y codigos de respuesta."""
from __future__ import annotations

import logging
import sqlite3

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import db
from app.config import Settings
from app.main import create_app
from app.web import errores

CLAVE_ADMIN = "prueba-admin-123"
DIA = "2026-03-10"
HTML = {"Accept": "text/html,application/xhtml+xml"}


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(data_dir=tmp_path / "datos", abrir_navegador=False))


@pytest.fixture
def admin(app):
    c = TestClient(app)
    r = c.post("/primer-uso", data={"negocio": "Prueba", "nombre": "Administradora", "usuario": "admin",
                                    "clave": CLAVE_ADMIN, "clave2": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c


@pytest.fixture
def fallas(app):
    """Rutas de prueba que fallan de distintas maneras."""
    @app.get("/api/prueba/falla")
    def falla_api():
        raise RuntimeError("detalle técnico secreto")

    @app.get("/prueba/falla")
    def falla_pagina():
        raise RuntimeError("detalle técnico secreto")

    @app.get("/api/prueba/ocupada")
    def ocupada():
        raise db.BaseOcupada(db.MENSAJE_OCUPADA)

    @app.get("/api/prueba/bloqueada")
    def bloqueada():
        raise sqlite3.OperationalError("database is locked")

    @app.get("/api/prueba/base-rota")
    def base_rota():
        raise sqlite3.OperationalError("no such table: inventada")

    @app.get("/api/prueba/llave")
    def llave():
        raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")

    @app.get("/api/prueba/http-ingles")
    def http_ingles():
        raise HTTPException(status_code=400, detail="Bad Request")

    return app


def test_un_error_inesperado_queda_registrado_y_la_persona_ve_un_mensaje_claro(admin, fallas, caplog):
    with caplog.at_level(logging.ERROR, logger="contabilidad"):
        r = admin.get("/api/prueba/falla")
    assert r.status_code == 500
    assert r.json() == {"detail": errores.MENSAJE_500}
    assert "secreto" not in r.text and "Traceback" not in r.text
    registro = [x for x in caplog.records if x.name == "contabilidad" and x.levelno >= logging.ERROR]
    assert registro and "/api/prueba/falla" in registro[-1].getMessage()
    assert "detalle técnico secreto" in str(registro[-1].exc_info[1])

    # al abrir una pagina: la pagina de error del programa
    r = admin.get("/prueba/falla", headers=HTML)
    assert r.status_code == 500 and r.headers["content-type"].startswith("text/html")
    assert "secreto" not in r.text
    assert r.context["mensaje"] == errores.MENSAJE_500 and r.context["pagina"] == "error"
    assert r.context["usuario"]["usuario"] == "admin"        # con su menu, para seguir trabajando


def test_la_pagina_de_error_funciona_sin_sesion(app, fallas):
    c = TestClient(app)
    r = c.get("/prueba/falla", headers=HTML)
    assert r.status_code == 500 and r.context["usuario"] is None and r.context["menu"] == []


def test_si_la_plantilla_de_error_falla_hay_una_pagina_fija(admin, fallas, monkeypatch):
    def plantilla_rota(*a, **k):
        raise RuntimeError("plantilla rota")

    monkeypatch.setattr(errores.comun, "render", plantilla_rota)
    r = admin.get("/prueba/falla", headers=HTML)
    assert r.status_code == 500 and "Algo salió mal" in r.text and "Volver al inicio" in r.text


def test_pagina_que_no_existe(admin):
    r = admin.get("/no-existe", headers=HTML)
    assert r.status_code == 404 and r.headers["content-type"].startswith("text/html")
    assert r.context["titulo"] == "No se encontró la página"
    r = admin.get("/api/no-existe")
    assert r.status_code == 404 and r.json() == {"detail": "No se encontró lo que busca."}
    r = admin.delete("/api/catalogos")
    assert r.status_code == 405 and r.json() == {"detail": "Esa acción no está disponible en esta dirección."}


def test_base_ocupada_responde_503_para_intentar_de_nuevo(admin, fallas):
    for ruta in ("/api/prueba/ocupada", "/api/prueba/bloqueada"):
        r = admin.get(ruta)
        assert r.status_code == 503 and r.headers["retry-after"] == "5"
        assert r.json() == {"detail": db.MENSAJE_OCUPADA}


def test_otros_errores_de_la_base(admin, fallas, caplog):
    with caplog.at_level(logging.ERROR, logger="contabilidad"):
        r = admin.get("/api/prueba/base-rota")
    assert r.status_code == 500 and r.json() == {"detail": errores.MENSAJE_500}
    assert any("base-rota" in x.getMessage() for x in caplog.records)
    r = admin.get("/api/prueba/llave")
    assert r.status_code == 400 and "ya no existe" in r.json()["detail"]
    r = admin.get("/api/prueba/http-ingles")
    assert r.status_code == 400 and r.json()["detail"] == "No se pudo completar la solicitud."


def test_mensajes_de_restricciones_de_la_base():
    m = errores.mensaje_integridad
    assert "ya no existe" in m(sqlite3.IntegrityError("FOREIGN KEY constraint failed"))
    assert m(sqlite3.IntegrityError("UNIQUE constraint failed: cuentas.nombre")) == "Ya existe una cuenta con esos datos."
    assert "Falta un dato" in m(sqlite3.IntegrityError("NOT NULL constraint failed: movimientos.fecha"))
    assert "no es válido" in m(sqlite3.IntegrityError("CHECK constraint failed: valor > 0"))
    regla = "Fecha no válida: use AAAA-MM-DD, con año entre 2000 y 2099."
    assert m(sqlite3.IntegrityError(regla)) == regla       # las reglas de la base ya traen su mensaje


def test_datos_incompletos_con_nombres_en_espanol(admin):
    r = admin.post("/api/movimientos", json={"fecha": DIA, "valor": "abc"})
    assert r.status_code == 422
    detalle = r.json()["detail"]
    assert detalle.startswith("Datos incompletos o no válidos:")
    assert "tipo (falta)" in detalle and "valor (debe ser un número entero)" in detalle
    r = admin.post("/api/movimientos", content=b"{esto no es json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "no se pudo leer" in r.json()["detail"]
    r = admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 13})
    assert r.status_code == 422 and "mes (es mayor que lo permitido)" in r.json()["detail"]
    r = admin.get("/api/movimientos", params={"por_pagina": 100000})
    assert r.status_code == 422 and "filas por página" in r.json()["detail"]


def test_datos_que_antes_daban_error_500_o_se_guardaban_mal(admin):
    """Casos de la revision (API-12): ahora responden 400 o 422 con un mensaje, y no guardan nada."""
    cuentas = {c["clave"]: c["id"] for c in admin.get("/api/catalogos").json()["cuentas"] if c.get("clave")}
    efectivo = cuentas["efectivo"]
    casos = [
        ("POST", "/api/movimientos", {"fecha": DIA, "tipo": "egreso", "valor": 100, "cuenta_id": 999999}, 400),
        ("POST", "/api/movimientos", {"fecha": DIA, "tipo": "egreso", "valor": 100, "cuenta_id": efectivo,
                                      "categoria_id": 999999}, 400),
        ("POST", "/api/movimientos", {"fecha": DIA, "tipo": "egreso", "valor": 10 ** 30, "cuenta_id": efectivo}, 400),
        ("POST", f"/api/caja/{DIA}/cerrar", {"conteo": {"abc": 1}}, 400),
        ("POST", f"/api/caja/{DIA}/cerrar", {"conteo": {"1000": 10 ** 9}}, 400),
        ("POST", f"/api/caja/{DIA}/cerrar", {"conteo": {}, "entrega": 1000, "cuenta_entrega_id": 999999}, 400),
        ("POST", f"/api/conciliacion/{DIA}/agregar", {"guias": [{"guia": "123", "valor": 0}]}, 400),
        ("POST", f"/api/conciliacion/{DIA}/agregar", {"guias": [{"guia": "123", "valor": 100, "cuenta_id": 999999}]},
         400),
        ("POST", "/api/reglas", {"patron": "resma", "categoria_id": 999999}, 400),
        ("GET", "/api/informes/mensual?anio=0&mes=1", None, 422),
        ("GET", "/api/informes/anual?anio=10000", None, 422),
        ("GET", "/api/informes/mensual.xlsx?anio=1&mes=1", None, 422),
        ("GET", "/api/movimientos?por_pagina=-1", None, 422),
        ("GET", "/api/historial?pagina=0", None, 422),
        ("PUT", "/api/config", {"denominaciones": [0, -500, 1000]}, 400),
        ("PUT", f"/api/cuentas/{efectivo}", {"nombre": "Efectivo", "tipo": "efectivo",
                                             "fecha_saldo_inicial": "mañana"}, 400),
    ]
    for metodo, ruta, datos, codigo in casos:
        r = admin.request(metodo, ruta, json=datos)
        assert r.status_code == codigo, (metodo, ruta, r.text)
        assert r.json()["detail"], ruta
    yo = admin.get("/api/usuarios").json()[0]
    r = admin.put(f"/api/usuarios/{yo['id']}", json={"usuario": "admin", "nombre": "   ", "rol": "admin"})
    assert r.status_code == 400
    for campos in ({"tercero_id": "999999"}, {"fecha": "no-es-fecha"}):
        r = admin.post("/api/adjuntos", files=[("archivos", ("a.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 16, "image/jpeg"))],
                       data=campos)
        assert r.status_code == 400, campos
    assert admin.get("/api/movimientos").json()["totales"]["n"] == 0
    assert admin.get(f"/api/caja/{DIA}").json()["cerrado"] is False


def test_cambiar_algo_que_no_existe_responde_404(admin):
    datos_mov = {"fecha": DIA, "tipo": "egreso", "valor": 100}
    casos = [
        ("PUT", "/api/movimientos/999999", datos_mov),
        ("POST", "/api/movimientos/999999/anular", {"motivo": "x"}),
        ("POST", "/api/movimientos/999999/restaurar", None),
        ("PUT", "/api/categorias/999999", {"nombre": "X", "tipo": "egreso"}),
        ("DELETE", "/api/reglas/999999", None),
        ("PUT", "/api/usuarios/999999", {"usuario": "x", "nombre": "X", "rol": "cajero"}),
        ("PUT", "/api/terceros/999999", {"nombre": "X"}),
        ("PUT", "/api/cuentas/999999", {"nombre": "X", "tipo": "banco"}),
        ("POST", "/api/importaciones/999999/deshacer", None),
        ("DELETE", "/api/adjuntos/999999", None),
        ("POST", "/api/terceros/unificar", {"conservar_id": 999999, "eliminar_ids": [1]}),
        ("POST", "/api/cartera/saldar-historico", {"hasta_fecha": DIA, "tercero_id": 999999}),
        ("GET", "/api/copias/contabilidad_no_existe.db/descargar", None),
        ("GET", "/adjuntos/999999/x.jpg", None),
    ]
    for metodo, ruta, datos in casos:
        r = admin.request(metodo, ruta, json=datos)
        assert r.status_code == 404, (metodo, ruta, r.text)
        detalle = r.json()["detail"]
        assert detalle and detalle != "Not Found" and "No se encontró lo que busca" not in detalle, (ruta, detalle)


def test_sin_sesion(app, admin):
    c = TestClient(app)
    r = c.get("/api/catalogos")
    assert r.status_code == 401 and r.json() == {"detail": errores.MENSAJE_SESION}
    r = c.post("/api/movimientos", json={})
    assert r.status_code == 401
    r = c.get("/caja", headers=HTML, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_solo_administrador(app, admin):
    admin.post("/api/usuarios", json={"usuario": "cajero", "nombre": "Cajero", "clave": "prueba-cajero-123",
                                      "rol": "cajero"})
    c = TestClient(app)
    c.post("/login", data={"usuario": "cajero", "clave": "prueba-cajero-123"})
    r = c.get("/api/usuarios")
    assert r.status_code == 403 and r.json() == {"detail": "Esta acción solo la puede hacer un administrador."}


def test_quiere_pagina():
    from starlette.requests import Request

    def pedido(ruta, metodo="GET", **cabeceras):
        return Request({"type": "http", "method": metodo, "path": ruta, "query_string": b"",
                        "headers": [(k.lower().encode(), v.encode()) for k, v in cabeceras.items()]})

    assert errores.quiere_pagina(pedido("/caja", Accept="text/html"))
    assert errores.quiere_pagina(pedido("/caja", **{"Sec-Fetch-Dest": "document"}))
    assert not errores.quiere_pagina(pedido("/api/caja", Accept="text/html"))
    assert not errores.quiere_pagina(pedido("/static/x.css", Accept="text/html"))
    assert not errores.quiere_pagina(pedido("/caja", "POST", Accept="text/html"))
    assert not errores.quiere_pagina(pedido("/caja", Accept="*/*"))
