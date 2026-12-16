"""Primer uso, paso 1 (QA1-administradora-08): el error va al campo que lo tiene.

El navegador revisa el paso 1 antes de enviarlo (todos los campos que faltan, cada error debajo de su campo, el foco en
el primero y las contraseñas escritas se conservan): eso lo prueba el guion de teclado y ratón reales de la corrección.
Aquí, lo del servidor: si aun así llega un error, se marca el campo que lo tiene (borde, aria-invalid, la frase debajo
y el foco), no «Contraseña»; un error que no es de ningún campo va arriba, como antes. También Entrar: con el usuario
vacío el error es del usuario, no de la contraseña.
"""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.services import auth
from app.util import ErrorValidacion

CLAVE = "una-clave-larga"


def _entrada(html: str, id_: str) -> str:
    m = re.search(r'<input\b[^>]*\bid="%s"[^>]*>' % re.escape(id_), html)
    assert m, f"no está el campo {id_}"
    return m.group(0)


def _error(html: str, id_: str) -> str | None:
    """Texto del error de un campo (p.campo-error#<id_>-error) si se ve; None si está oculto."""
    m = re.search(r'<p class="campo-error[^"]*" id="%s-error"([^>]*)>(.*?)</p>' % re.escape(id_), html, re.S)
    assert m, f"no está el error de {id_}"
    if re.search(r"\bhidden\b", m.group(1)):
        return None
    return re.sub(r"<[^>]+>", "", m.group(2)).strip()


def _enviar(app, **cambios):
    datos = {"nombre": "Administradora", "usuario": "admin", "clave": CLAVE, "clave2": CLAVE, **cambios}
    return TestClient(app).post("/primer-uso", data=datos, follow_redirects=False)


def _marcados(html: str) -> list[str]:
    return [i for i in ("nombre", "usuario", "clave", "clave2") if 'aria-invalid="true"' in _entrada(html, i)]


def test_usuario_con_espacio_marca_el_usuario_no_la_contrasena(app):
    r = _enviar(app, usuario="ana gomez")
    assert r.status_code == 400
    h = r.text
    assert _marcados(h) == ["usuario"]
    usuario = _entrada(h, "usuario")
    assert re.search(r'aria-describedby="[^"]*\busuario-error\b', usuario)
    assert "autofocus" in usuario and "autofocus" not in _entrada(h, "nombre")
    assert _error(h, "usuario") == "El usuario para entrar no puede tener espacios. Use, por ejemplo, «ana.gomez»."
    assert _error(h, "nombre") is None and _error(h, "clave") is None
    assert 'id="error-paso"' not in h                 # el error está debajo de su campo, no arriba
    assert "clave.focus()" not in h                   # el foco ya no salta a «Contraseña»
    assert 'value="ana gomez"' in h and 'value="Administradora"' in h


def test_sin_usuario_marca_el_usuario(app):
    h = _enviar(app, usuario="  ").text
    assert _marcados(h) == ["usuario"]
    assert _error(h, "usuario") == "Escriba el usuario para entrar, por ejemplo «ana»."


def test_sin_nombre_marca_el_nombre(app):
    h = _enviar(app, nombre="   ").text
    assert _marcados(h) == ["nombre"]
    assert "autofocus" in _entrada(h, "nombre")
    assert _error(h, "nombre") == "Escriba el nombre de la persona."
    assert _error(h, "usuario") is None


def test_contrasenas_distintas_marcan_las_contrasenas(app):
    """Las contraseñas no vuelven del servidor: las dos quedan marcadas (hay que escribirlas otra vez), el error va
    debajo de las dos y el foco a «Contraseña»; el nombre y el usuario se conservan y no se marcan."""
    h = _enviar(app, clave2="otra-clave-larga").text
    assert _marcados(h) == ["clave", "clave2"]
    assert "autofocus" in _entrada(h, "clave") and "autofocus" not in _entrada(h, "nombre")
    assert _error(h, "clave") == "Las contraseñas no coinciden."
    for campo in ("clave", "clave2"):
        assert re.search(r'aria-describedby="regla-clave clave-error"', _entrada(h, campo))
    assert _error(h, "nombre") is None and _error(h, "usuario") is None
    assert 'value="Administradora"' in h and 'value="admin"' in h


def test_contrasena_corta_marca_las_contrasenas(app):
    h = _enviar(app, clave="corta", clave2="corta").text
    assert _marcados(h) == ["clave", "clave2"]
    assert "autofocus" in _entrada(h, "clave")
    assert _error(h, "clave") == "La contraseña de un administrador debe tener al menos 8 caracteres."


def test_error_que_no_es_de_un_campo_va_arriba(app, monkeypatch):
    def falla(*a, **k):
        raise ErrorValidacion("No se pudo crear la cuenta. Intente de nuevo.")

    monkeypatch.setattr(auth, "crear_usuario", falla)
    h = _enviar(app).text
    assert 'id="error-paso"' in h and "No se pudo crear la cuenta. Intente de nuevo." in h
    assert _marcados(h) == []
    assert _error(h, "nombre") is None and _error(h, "usuario") is None and _error(h, "clave") is None


def test_paso_1_revisa_en_el_navegador_con_las_reglas_del_servidor(app):
    """El formulario trae lo que necesita la revisión del navegador: errores ocultos debajo de cada campo, los largos
    del servidor y el mínimo de la contraseña de un administrador."""
    h = TestClient(app).get("/primer-uso").text
    assert re.search(r'<form method="post" action="/primer-uso" id="form-cuenta" novalidate>', h)
    assert f'maxlength="{auth.LARGO_NOMBRE}"' in _entrada(h, "nombre")
    assert f'maxlength="{auth.LARGO_USUARIO}"' in _entrada(h, "usuario")
    for campo in ("nombre", "usuario", "clave"):
        assert _error(h, campo) is None
    assert _marcados(h) == []
    assert "autofocus" in _entrada(h, "nombre")
    assert f"MINIMO_CLAVE = {auth.MINIMO_CLAVE['admin']}" in h
    # las frases del navegador son las del servidor
    for frase in ("Escriba el usuario para entrar, por ejemplo «ana».",
                  "El usuario para entrar no puede tener espacios. Use, por ejemplo, «ana.gomez».",
                  "Las contraseñas no coinciden."):
        assert frase in h


# ---------------------------------------------------------------- Entrar (el mismo defecto)
@pytest.fixture
def con_usuario(app):
    r = _enviar(app)
    assert r.status_code == 303
    return app


def test_entrar_con_el_usuario_vacio_marca_el_usuario(con_usuario):
    r = TestClient(con_usuario).post("/login", data={"usuario": "", "clave": "algo"})
    assert r.status_code == 401
    h = r.text
    assert 'aria-invalid="true"' in _entrada(h, "usuario")
    assert "aria-invalid" not in _entrada(h, "clave")
    assert "autofocus" in _entrada(h, "usuario")


def test_entrar_con_la_clave_equivocada_sigue_marcando_la_clave(con_usuario):
    h = TestClient(con_usuario).post("/login", data={"usuario": "admin", "clave": "equivocada"}).text
    assert 'aria-invalid="true"' in _entrada(h, "clave")
    assert "aria-invalid" not in _entrada(h, "usuario")
    assert 'value="admin"' in _entrada(h, "usuario")
