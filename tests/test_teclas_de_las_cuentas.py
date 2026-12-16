"""Una sola tecla por cuenta (R2-09): la guardada es la que muestra Configuración › Cuentas y la que usa la caja.

Antes, la caja (js/caja.js, armarPagos) y la ayuda (app/web/ayuda._teclas_pago, su espejo en el servidor) le daban
sola a la cuenta activa sin tecla la primera libre: Banco Caja Social venía «Sin tecla» en Configuración y en la caja
tenía F5, y esa tecla cambiaba sola (al desactivar Nequi 2 el banco pasaba de F5 a F3). Ahora nadie inventa teclas: la
semilla trae F5 para el banco y m0017_teclas_de_las_cuentas guarda, en las bases que ya existen, la que la caja les
daba a las cuentas activas sin tecla. Una cuenta «Sin tecla» se elige en la caja con un clic.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path

import pytest

from app import db
from app.config import APP_DIR
from app.web import ayuda as ayuda_web

FABRICA = {"Efectivo (caja)": "F1", "Nequi 1": "F2", "Nequi 2": "F3", "Banco Caja Social": "F5"}
M0017 = "m0017_teclas_de_las_cuentas"


def _configuracion(admin) -> dict[str, str | None]:
    """{nombre: tecla} de las cuentas activas, como las muestra Configuración › Cuentas."""
    datos = admin.get("/configuracion/cuentas").context["datos"]
    return {c["nombre"]: c["atajo"] for c in datos["cuentas"] if c["activa"]}


def _caja(app) -> dict[str, str]:
    """{nombre: tecla} de las formas de pago de la caja (sin Crédito), con el armado de js/caja.js."""
    with closing(db.conectar(app.state.settings.db_path)) as conn:
        return {p["nombre"]: p["tecla"] for p in ayuda_web._teclas_pago(conn) if p["nombre"] != "Crédito"}


def test_con_los_datos_de_fabrica_la_caja_y_configuracion_dicen_la_misma_tecla(app, admin):
    assert _configuracion(admin) == FABRICA
    assert _caja(app) == FABRICA


def test_la_caja_no_le_da_tecla_a_la_cuenta_que_no_tiene(app, admin, cuentas):
    r = admin.put(f"/api/cuentas/{cuentas['banco']}", json={"atajo": None})
    assert r.status_code == 200 and r.json()["atajo"] is None
    assert _configuracion(admin)["Banco Caja Social"] is None
    assert "Banco Caja Social" not in _caja(app)            # se elige con un clic
    js = (APP_DIR / "static" / "js" / "caja.js").read_text(encoding="utf-8")
    assert "TECLAS_LIBRES" not in js


def test_desactivar_una_cuenta_no_le_cambia_la_tecla_a_otra(app, admin, cuentas):
    r = admin.put(f"/api/cuentas/{cuentas['nequi2']}", json={"activa": False, "confirmar_saldo": True})
    assert r.status_code == 200, r.text
    assert _caja(app) == {"Efectivo (caja)": "F1", "Nequi 1": "F2", "Banco Caja Social": "F5"}
    assert _configuracion(admin) == _caja(app)


# ------------------------------------------------------------------------------------- m0017 en las bases de antes
def _base_sin_m0017(tmp_path: Path, cambios: list[tuple[str, tuple]]) -> Path:
    """Base al día salvo m0017, con el banco sin tecla (como lo dejaba la semilla de antes) y estos cambios."""
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)
    with closing(db.conectar(ruta)) as conn:
        with db.transaccion(conn):
            conn.execute("UPDATE cuentas SET atajo = NULL WHERE clave = 'banco'")
            for sql, parametros in cambios:
                conn.execute(sql, parametros)
            conn.execute("DELETE FROM migraciones WHERE nombre = ?", (M0017,))
    return ruta


def _teclas(ruta: Path) -> dict[str, str | None]:
    with closing(db.conectar(ruta)) as conn:
        return {f["nombre"]: f["atajo"] for f in conn.execute("SELECT nombre, atajo FROM cuentas ORDER BY orden, id")}


EFECTIVO, NEQUI1, NEQUI2, BANCO = FABRICA
OTRAS = [("INSERT INTO cuentas(nombre, tipo, orden) VALUES (?, 'digital', ?)", (f"Cuenta {n}", 4 + n)) for n in range(1, 6)]


@pytest.mark.parametrize("cambios, esperadas", [
    # la semilla de antes: el banco sin tecla, y la caja le daba F5
    ([], FABRICA),
    # la caja leía la tecla en minúsculas y con espacios: queda escrita como la guarda Configuración
    ([("UPDATE cuentas SET atajo = ' f2 ' WHERE clave = 'nequi1'", ())], FABRICA),
    # F4 es de Crédito y una tecla repetida es de la primera cuenta: a las otras la caja les daba la primera libre
    ([("UPDATE cuentas SET atajo = 'F4' WHERE clave = 'efectivo'", ()),
      ("UPDATE cuentas SET atajo = 'F2' WHERE clave = 'nequi2'", ())], FABRICA),
    # la cuenta desactivada no cambia ni ocupa tecla: con Nequi 2 desactivada la caja le daba F3 al banco
    ([("UPDATE cuentas SET activa = 0, atajo = NULL WHERE clave = 'nequi2'", ())],
     {EFECTIVO: "F1", NEQUI1: "F2", NEQUI2: None, BANCO: "F3"}),
    # una tecla que la caja acepta se respeta tal cual (F9 también)
    ([("UPDATE cuentas SET atajo = 'F9' WHERE clave = 'banco'", ())], {**FABRICA, BANCO: "F9"}),
    # se dan solo las que se pueden elegir en Configuración (F1 a F8): las cuentas que sobran se eligen con un clic
    (OTRAS, {**FABRICA, "Cuenta 1": "F6", "Cuenta 2": "F7", "Cuenta 3": "F8", "Cuenta 4": None, "Cuenta 5": None}),
], ids=["fabrica", "minusculas", "f4-y-repetida", "desactivada", "f9", "muchas-cuentas"])
def test_m0017_guarda_la_tecla_que_la_caja_les_daba(tmp_path, cambios, esperadas):
    ruta = _base_sin_m0017(tmp_path, cambios)
    db.inicializar(ruta)
    assert _teclas(ruta) == esperadas
    with closing(db.conectar(ruta)) as conn:
        assert db.escalar(conn, "SELECT COUNT(*) FROM migraciones WHERE nombre = ?", (M0017,)) == 1
        # la ayuda (espejo de la caja) dice lo mismo que la base para las cuentas activas con tecla
        activas = {f["nombre"]: f["atajo"] for f in conn.execute(
            "SELECT nombre, atajo FROM cuentas WHERE activa = 1 AND atajo IS NOT NULL")}
        caja = {p["nombre"]: p["tecla"] for p in ayuda_web._teclas_pago(conn) if p["nombre"] != "Crédito"}
        assert caja == activas
    db.inicializar(ruta)                                      # volver a abrir no cambia nada
    assert _teclas(ruta) == esperadas


def test_m0017_en_una_base_nueva_no_hace_nada(tmp_path):
    """En una base nueva corre antes de la semilla (tabla vacía): las teclas son las de app/seed.py."""
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)
    assert _teclas(ruta) == FABRICA
    with closing(db.conectar(ruta)) as conn:
        assert db.escalar(conn, "SELECT COUNT(*) FROM migraciones WHERE nombre = ?", (M0017,)) == 1
