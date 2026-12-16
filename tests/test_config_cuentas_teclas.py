"""Configuración › Cuentas: la tecla de cada cuenta y su orden dicen lo que hace la caja (R2-09).

La tecla de una cuenta es la que está guardada (cuentas.atajo): la que muestra la columna «Tecla en la caja» y la que
usa la caja para elegirla. Lo que hace la caja se lee con app/web/ayuda._teclas_pago, su espejo en el servidor (el
mismo armado de js/caja.js, armarPagos). «Agregar cuenta» propone la primera tecla libre sin quitarle la suya a otra
cuenta, «Orden en las listas» ya no promete que las formas de pago de la caja salen en ese orden (van por su tecla) y
la nota de abajo dice que una cuenta «Sin tecla» se elige en la caja con un clic.
"""
from __future__ import annotations

import re
from contextlib import closing

from app import db
from app.config import APP_DIR
from app.web import ayuda as ayuda_web

JS = APP_DIR / "static" / "js" / "configuracion.js"
PLANTILLA = APP_DIR / "templates" / "config" / "_cuentas.html"


def _config(admin) -> dict:
    r = admin.get("/configuracion/cuentas")
    assert r.status_code == 200
    return r.context["datos"]


def _formas_de_pago(app) -> list[dict]:
    """[{tecla, nombre}] las formas de pago de la caja, en el orden en que salen (Crédito incluido)."""
    with closing(db.conectar(app.state.settings.db_path)) as conn:
        return ayuda_web._teclas_pago(conn)


def _tecla_en_la_caja(app) -> dict[str, str]:
    return {p["nombre"]: p["tecla"] for p in _formas_de_pago(app) if p["nombre"] != "Crédito"}


def _metodo(js: str, nombre: str) -> str:
    m = re.search(r"\n        " + re.escape(nombre) + r"\(\) \{\n(.*?)\n        \},", js, re.S)
    assert m, f"no está {nombre}() en configuracion.js"
    return m.group(1)


def test_la_tecla_de_la_tabla_es_la_que_usa_la_caja(app, admin, cuentas):
    datos = _config(admin)
    assert datos["teclas"] == ["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8"] and datos["tecla_credito"] == "F4"
    caja = _tecla_en_la_caja(app)
    con_tecla = [c for c in datos["cuentas"] if c["activa"] and c["atajo"]]
    assert len(con_tecla) >= 3
    for c in con_tecla:
        assert caja[c["nombre"]] == c["atajo"], c["nombre"]

    # la tecla se cambia en Configuración: la tabla y la caja dicen la misma
    r = admin.put(f"/api/cuentas/{cuentas['nequi2']}", json={"atajo": "F7"})
    assert r.status_code == 200 and r.json()["atajo"] == "F7"
    fila = next(c for c in _config(admin)["cuentas"] if c["id"] == cuentas["nequi2"])
    assert fila["atajo"] == "F7" == _tecla_en_la_caja(app)["Nequi 2"]

    # la tabla pinta la tecla guardada; sin tecla guardada dice «Sin tecla»
    html = PLANTILLA.read_text(encoding="utf-8")
    assert '<span class="tecla" x-text="c.atajo"></span>' in html
    assert '<template x-if="!c.atajo"><span class="gris">Sin tecla</span></template>' in html


def test_la_nota_dice_como_se_elige_en_la_caja_una_cuenta_sin_tecla(admin):
    """«Cada cuenta se elige con su tecla» no vale para una cuenta «Sin tecla»: en la caja se elige con un clic."""
    pagina = admin.get("/configuracion/cuentas").text
    assert ('En la caja, cada cuenta se elige con su tecla; una cuenta «Sin tecla», con un clic. '
            '<span class="tecla">F4</span> es siempre Crédito.') in pagina


def test_agregar_cuenta_propone_la_primera_tecla_libre_sin_quitarsela_a_otra():
    js = JS.read_text(encoding="utf-8")
    assert "atajo: this._teclaPropuesta()" in _metodo(js, "nueva")
    propuesta = _metodo(js, "_teclaPropuesta")
    # solo cuentan las cuentas activas. Una activa «Sin tecla» ya no impide proponer: desde que la caja no le da tecla
    # sola a ninguna cuenta (R2-09, js/caja.js), proponer la primera libre no le quita la suya a otra
    assert "this.cuentas.filter(c => c.activa)" in propuesta
    assert "!limpio(c.atajo))) return ''" not in propuesta
    assert "TECLAS_LIBRES" not in (APP_DIR / "static" / "js" / "caja.js").read_text(encoding="utf-8")
    # la primera de F1 a F8 que no sea la de Crédito ni la de otra cuenta activa
    assert "this.teclas.find(t => t !== this.credito && !usadas.has(t)) || ''" in propuesta


def test_el_orden_de_las_cuentas_no_promete_el_orden_de_la_caja(app, admin, cuentas):
    html = PLANTILLA.read_text(encoding="utf-8")
    assert "Orden en la caja" not in html and "Las cuentas salen en la caja de menor a mayor" not in html
    pagina = admin.get("/configuracion/cuentas").text
    assert "Orden en las listas" in pagina
    assert "Las cuentas salen de menor a mayor en las listas y en los totales." in pagina
    assert "En la caja, las formas de pago van en el orden de su tecla." in pagina

    # con el orden 0, el banco sale de primero en las listas...
    r = admin.put(f"/api/cuentas/{cuentas['banco']}", json={"orden": 0})
    assert r.status_code == 200, r.text
    assert _config(admin)["cuentas"][0]["id"] == cuentas["banco"]
    assert admin.get("/api/catalogos").json()["cuentas"][0]["id"] == cuentas["banco"]
    # ...pero en la caja las formas de pago siguen yendo por su tecla: el banco no pasa adelante
    pagos = _formas_de_pago(app)
    teclas = [p["tecla"] for p in pagos]
    assert teclas == sorted(teclas, key=lambda t: int(t[1:]))
    assert pagos[0]["nombre"] != "Banco Caja Social"
