"""QA1-cajero-17: quien abre por la dirección (Atrás, un marcador, la casilla que se apagó con la pantalla abierta) una
pantalla que no puede ver llega a la caja de hoy CON el aviso de por qué, el mismo de la API y de la vista Mes: «No tiene
permiso para ver … Si lo necesita, pídale a la administradora que se lo habilite en Configuración.»

- comun.pagina lleva a /caja?sin-permiso=<casilla> (comun.ir_sin_permiso); las rutas propias de otras áreas que
  redirigen igual usan la misma función (pedido a Caja del día e Informes).
- base.html muestra el aviso solo si de verdad le falta esa casilla: la administradora, el cajero que sí la tiene, una
  casilla desconocida o la caja abierta sin el indicador no muestran nada.
- Entrar no cambia: el cajero sin «Informes y utilidad» empieza en la caja, sin aviso (no abrió nada prohibido).
"""
from __future__ import annotations

import html
import re

from fastapi.testclient import TestClient

from app.web import comun, deps

PANTALLAS = (("/movimientos", "movimientos"), ("/cuentas", "bancos"), ("/informes", "informes"))
NINGUNO = {"informes": False, "bancos": False, "movimientos": False, "cartera": False}


def _span(texto: str) -> dict[str, str] | None:
    """Los data- del aviso de base.html ({tipo, titulo, detalle, direccion}), o None si la página no lo trae."""
    m = re.search(r"<span hidden x-data data-aviso-sin-permiso([^>]*)>", texto)
    return {k: html.unescape(v) for k, v in re.findall(r'data-(\w+)="([^"]*)"', m[1])} if m else None


def _aviso(texto: str) -> tuple[str, str] | None:
    """(título, detalle) del aviso de base.html, o None si la página no lo trae."""
    d = _span(texto)
    return (d["titulo"], d["detalle"]) if d else None


def test_la_pantalla_sin_permiso_lleva_a_la_caja_con_el_aviso(cajero, permisos):
    permisos(**NINGUNO)
    for url, casilla in PANTALLAS:
        r = cajero.get(url, follow_redirects=False)
        assert r.status_code == 303, url
        assert r.headers["location"] == f"/caja?sin-permiso={casilla}", url
        llegada = cajero.get(r.headers["location"])
        assert llegada.status_code == 200 and llegada.template.name == "caja.html"
        aviso = _aviso(llegada.text)
        assert aviso, f"{url}: la caja no dice por qué llegó ahí"
        titulo, detalle = aviso
        assert f"{titulo}. {detalle}" == deps.mensaje_sin_permiso(casilla), url
        # un aviso informativo; se ve una vez: la barra queda con la dirección sin ?sin-permiso= (recargar no lo repite)
        d = _span(llegada.text)
        assert d["tipo"] == "info" and d["direccion"] == "/caja"
        assert "avisar($el.dataset.titulo, $el.dataset)" in llegada.text
        assert "window.history.replaceState(window.history.state, '', $el.dataset.direccion" in llegada.text


def test_la_direccion_limpia_conserva_lo_demas(cajero, permisos):
    permisos(**NINGUNO)
    d = _span(cajero.get("/caja?x=1&sin-permiso=movimientos&y=dos").text)
    assert d["direccion"] == "/caja?x=1&y=dos"


def test_el_aviso_es_el_de_la_vista_mes(cajero, permisos):
    """La vista Mes avisa con avisar('No tiene permiso para ver los movimientos de otros días', {detalle: …}): el mismo
    título y el mismo detalle."""
    permisos(**NINGUNO)
    titulo, detalle = _aviso(cajero.get("/caja?sin-permiso=movimientos").text)
    assert titulo == "No tiene permiso para ver los movimientos de otros días"
    assert detalle == "Si lo necesita, pídale a la administradora que se lo habilite en Configuración."


def test_sin_aviso_cuando_no_falta_nada(admin, cajero, permisos):
    permisos(**NINGUNO)
    assert _aviso(admin.get("/caja?sin-permiso=movimientos").text) is None            # la administradora lo ve todo
    assert _aviso(cajero.get("/caja").text) is None                                     # sin el indicador
    assert _aviso(cajero.get("/caja?sin-permiso=lo-que-sea").text) is None              # casilla desconocida
    assert _aviso(cajero.get("/caja?sin-permiso=").text) is None
    permisos(movimientos=True)                                                          # ya se la habilitaron
    assert _aviso(cajero.get("/caja?sin-permiso=movimientos").text) is None
    assert _aviso(cajero.get("/caja?sin-permiso=bancos").text) is None


def test_ir_sin_permiso():
    for casilla in ("informes", "bancos", "movimientos", "cartera"):
        r = comun.ir_sin_permiso(casilla)
        assert r.status_code == 303 and r.headers["location"] == f"{comun.DESTINO_SIN_PERMISO}?sin-permiso={casilla}"
    r = comun.ir_sin_permiso("nada")                         # desconocida: a la caja, sin aviso
    assert r.headers["location"] == comun.DESTINO_SIN_PERMISO


def test_entrar_sin_informes_empieza_en_la_caja_sin_aviso(app, admin, permisos):
    permisos(**NINGUNO)
    r = admin.post("/api/usuarios", json={"usuario": "caja2", "nombre": "Caja dos", "clave": "clave-caja-dos",
                                          "rol": "cajero"})
    assert r.status_code == 200, r.text
    c = TestClient(app)
    r = c.post("/login", data={"usuario": "caja2", "clave": "clave-caja-dos"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == comun.DESTINO_SIN_PERMISO
    assert _aviso(c.get(r.headers["location"]).text) is None
