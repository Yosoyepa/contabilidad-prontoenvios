"""Entrar sin escribir el usuario (QA1-cajero-20).

En /login, con «Usuario» vacío y solo la contraseña, salía «Usuario o contraseña incorrectos.», se marcaba
«Contraseña» y la bitácora anotaba un «inicio_fallido» con usuario «» que contaba para el freno de intentos del
equipo. Ahora dice «Escriba su usuario.», login.html marca «Usuario» (un error sin nada escrito) y no cuenta como
intento: no hay a quién revisarle la contraseña. Lo mismo en POST /api/sesion/ingresar (el cuadro «Su sesión terminó»).
"""
from __future__ import annotations

from fastapi.testclient import TestClient

CLAVE_ADMIN = "prueba-admin-123"


def _fallidos(sql) -> int:
    return len(sql("SELECT id FROM bitacora WHERE accion = 'inicio_fallido'"))


def test_login_sin_usuario_pide_el_usuario_y_no_es_un_intento_fallido(app, admin, sql):
    c = TestClient(app)
    antes = _fallidos(sql)
    r = c.post("/login", data={"usuario": "   ", "clave": CLAVE_ADMIN})
    assert r.status_code == 401
    assert "Escriba su usuario." in r.text and "Usuario o contraseña incorrectos." not in r.text
    assert r.context["usuario_escrito"] == ""                  # login.html marca «Usuario» y pone ahí el cursor
    assert _fallidos(sql) == antes
    # no cuenta para el freno: muchos envíos sin usuario y después entra sin esperar
    for _ in range(25):
        assert c.post("/login", data={"usuario": "", "clave": "x"}).status_code == 401
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303


def test_el_cuadro_de_la_sesion_sin_usuario(app, admin, sql):
    antes = _fallidos(sql)
    r = TestClient(app).post("/api/sesion/ingresar", json={"usuario": "", "clave": CLAVE_ADMIN})
    assert r.status_code == 401 and r.json()["detail"] == "Escriba su usuario."
    assert _fallidos(sql) == antes


def test_recuperar_una_copia_con_fechas_de_anios_distintos_dice_los_dos_anios():
    """QA1-administradora-13 (pedido de Bancos y Nequi): «del 1 de octubre de 2024 al 7 de diciembre» se leía como 2024."""
    from datetime import datetime

    from app.web import sesion
    este = datetime.now().year
    r = sesion._lo_que_trae({"movimientos": 11067, "desde": "2024-10-01", "hasta": f"{este}-12-07"})
    assert r["movimientos"] == f"11.067 movimientos, del 1 de octubre de 2024 al 7 de diciembre de {este}"
    # con el mismo año, como antes
    r = sesion._lo_que_trae({"movimientos": 1, "desde": f"{este}-01-02", "hasta": f"{este}-12-07"})
    assert r["movimientos"] == "1 movimiento, del 2 de enero al 7 de diciembre"