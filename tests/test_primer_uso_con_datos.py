"""Primer uso cuando la base ya trae datos y todavía no hay usuarios: el caso de la dueña (el programa quedó instalado
con su contabilidad importada de los Excel y ella crea su cuenta al abrirlo).

- Paso 1: la nota dice que sus datos ya están (cuántos movimientos y de qué fechas) y no ofrece «Ya tengo una copia
  de seguridad»: esa copia reemplazaba los movimientos sin avisar. El servidor es el guardián: GET/POST
  /primer-uso/copia y POST /primer-uso/recuperar no recuperan nada y vuelven al paso 1. Sin movimientos, todo como
  antes (test_copias_primer_uso.py).
- Una copia recuperada que no trae usuarios lo dice y lleva a crear la cuenta (antes: «Entre con su usuario de
  siempre… Usuarios: —» y «Entrar» volvía al primer uso).
- Paso 3: una cuenta sin saldo inicial viene en blanco y en blanco no se envía (antes venía en 0 y un clic en «Guardar
  y terminar» dejaba saldos de $ 0 que no eran reales). Lo de la página se prueba en el navegador; aquí, la plantilla
  y lo que el servidor hace con lo que ella envía.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.services import auth, escritorio, respaldo

ESTE = datetime.now().year
# Como la base de la dueña: del 1 de octubre de 2024 a mediados de este año
FECHAS = ("2024-10-01", "2025-06-15", f"{ESTE}-07-17")
RESUMEN = f"3 movimientos, del 1 de octubre de 2024 al 17 de julio de {ESTE}"


def _texto(html: str) -> str:
    """La página con los espacios y saltos de renglón juntos (las frases largas van en dos renglones)."""
    return re.sub(r"\s+", " ", html)


def _contar(app, tabla: str, donde: str = "") -> int:
    conn = db.conectar(app.state.settings.db_path)
    try:
        return db.escalar(conn, f"SELECT COUNT(*) FROM {tabla} {donde}")
    finally:
        conn.close()


def _poner_movimientos(ruta: Path, fechas=FECHAS) -> None:
    conn = db.conectar(ruta)
    try:
        with db.transaccion(conn):
            cuenta = db.escalar(conn, "SELECT id FROM cuentas ORDER BY id LIMIT 1")
            for fecha in fechas:
                conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, origen) "
                             "VALUES (?, 'ingreso', ?, 9000, 'importacion')", (fecha, cuenta))
    finally:
        conn.close()


def _copia(carpeta: Path) -> Path:
    """La copia de otro computador: la administradora «ana» y dos movimientos (como en test_copias_primer_uso.py)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "contabilidad_20261205_080000_manual.db"
    db.inicializar(ruta)
    conn = db.conectar(ruta)
    try:
        with db.transaccion(conn):
            uid = auth.crear_usuario(conn, "ana", "Ana Pérez", "clave-de-ana-123", "admin")
            db.bitacora(conn, uid, "primer_uso", "usuario", uid, None)
    finally:
        conn.close()
    _poner_movimientos(ruta, ("2026-12-04", "2026-12-05"))
    respaldo._borrar(Path(f"{ruta}-wal"), Path(f"{ruta}-shm"))
    return ruta


@pytest.fixture
def con_datos(app):
    """La base instalada con la contabilidad importada y sin usuarios."""
    _poner_movimientos(app.state.settings.db_path)
    assert _contar(app, "usuarios") == 0 and _contar(app, "movimientos") == 3
    return app


@pytest.fixture
def local(app):
    return TestClient(app, client=("127.0.0.1", 50124))


@pytest.fixture
def sin_cuadro(monkeypatch):
    """Con datos, el cuadro de Windows ni se abre."""
    def elegir_archivo(*a, **k):
        raise AssertionError("no debía abrirse el cuadro de Windows")

    monkeypatch.setattr(escritorio, "elegir_archivo", elegir_archivo)


# ---------------------------------------------------------------- paso 1
def test_el_paso_1_dice_que_los_datos_ya_estan_y_no_ofrece_la_copia(con_datos, local):
    r = local.get("/primer-uso")
    assert r.status_code == 200
    assert (f"Sus datos ya están en el programa: {RESUMEN}. Cree su cuenta para entrar con ellos." in r.text)
    assert "Es la primera vez que se abre el programa" not in r.text
    assert 'href="/primer-uso/copia"' not in r.text and "Ya tengo una copia de seguridad" not in r.text
    assert 'id="form-cuenta"' in r.text                       # la cuenta se crea como siempre


def test_con_un_error_el_paso_1_lo_sigue_diciendo(con_datos, local):
    r = local.post("/primer-uso", data={"nombre": "Administradora", "usuario": "admin", "clave": "una-clave-larga",
                                        "clave2": "otra-clave-larga"})
    assert r.status_code == 400 and "Las contraseñas no coinciden." in r.text
    assert f"Sus datos ya están en el programa: {RESUMEN}." in r.text
    assert 'href="/primer-uso/copia"' not in r.text


def test_crear_la_cuenta_deja_los_datos(con_datos, local):
    r = local.post("/primer-uso", data={"nombre": "Administradora", "usuario": "admin", "clave": "una-clave-larga",
                                        "clave2": "una-clave-larga"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/primer-uso?paso=2"
    assert _contar(con_datos, "movimientos") == 3 and _contar(con_datos, "usuarios") == 1


# ---------------------------------------------------------------- el guardián: con datos no se recupera ninguna copia
def test_con_datos_la_copia_del_primer_uso_vuelve_al_paso_1_sin_tocar_nada(con_datos, local, sin_cuadro, tmp_path):
    copia = _copia(tmp_path / "memoria")          # otra contabilidad: «ana» y 2 movimientos
    antes = _contar(con_datos, "movimientos")
    for metodo, ruta, datos in (("GET", "/primer-uso/copia", None), ("POST", "/primer-uso/copia", None),
                                ("POST", "/primer-uso/recuperar", {"ruta": str(copia)})):
        r = local.request(metodo, ruta, data=datos, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/primer-uso", (metodo, ruta, r.text)
        assert _contar(con_datos, "movimientos") == antes == 3
        assert _contar(con_datos, "usuarios") == 0
    assert _contar(con_datos, "bitacora", "WHERE accion = 'recuperar_copia'") == 0
    # y siguiendo la redirección llega al paso 1, que dice por qué
    r = local.get("/primer-uso/copia")
    assert r.status_code == 200 and "Sus datos ya están en el programa" in r.text


def test_desde_otro_equipo_con_datos_tampoco(con_datos, sin_cuadro, tmp_path):
    copia = _copia(tmp_path / "memoria")
    otro = TestClient(con_datos)
    for ruta, datos in (("/primer-uso/copia", None), ("/primer-uso/recuperar", {"ruta": str(copia)})):
        r = otro.post(ruta, data=datos, follow_redirects=False)
        assert r.status_code in (303, 403)
    assert _contar(con_datos, "movimientos") == 3 and _contar(con_datos, "usuarios") == 0


# ---------------------------------------------------------------- sin datos: como siempre
def test_sin_datos_el_paso_1_ofrece_la_copia_como_siempre(app, local):
    r = local.get("/primer-uso")
    assert r.status_code == 200
    assert "Es la primera vez que se abre el programa en este computador." in r.text
    assert 'href="/primer-uso/copia"' in r.text and "Sus datos ya están" not in r.text
    assert local.get("/primer-uso/copia", follow_redirects=False).status_code == 200


# ---------------------------------------------------------------- una copia sin usuarios
def _copia_sin_usuarios(carpeta: Path) -> Path:
    """Una copia con movimientos y sin usuarios (como la base recién instalada con los Excel)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "contabilidad_20261209_080000_manual.db"
    db.inicializar(ruta)
    _poner_movimientos(ruta, ("2026-12-04", "2026-12-05"))
    respaldo._borrar(Path(f"{ruta}-wal"), Path(f"{ruta}-shm"))
    return ruta


def test_copia_sin_usuarios_lleva_a_crear_la_cuenta(app, local, monkeypatch, tmp_path):
    copia = _copia_sin_usuarios(tmp_path / "memoria")
    monkeypatch.setattr(escritorio, "elegir_archivo", lambda *a, **k: str(copia))
    r = local.post("/primer-uso/copia")
    assert r.status_code == 200 and "Revise la copia" in r.text
    assert "La copia no trae usuarios: después cree la cuenta de la administradora." in _texto(r.text)
    assert "Después entre con su usuario" not in _texto(r.text)
    r = local.post("/primer-uso/recuperar", data={"ruta": str(copia)})
    assert r.status_code == 200, r.text
    h = _texto(r.text)
    assert "La copia quedó recuperada" in h
    assert "Ya están los movimientos hasta el 5 de diciembre" in h
    assert "La copia no trae usuarios: cree la cuenta de la administradora para entrar." in h
    assert 'href="/primer-uso" autofocus>Crear la cuenta</a>' in h
    assert 'href="/login"' not in h and "contraseña de siempre" not in h
    assert "<dt>Usuarios</dt><dd>Ninguno</dd>" in h
    assert "Con una cuenta nueva" in h and "Con su usuario de siempre" not in h    # los pasos
    assert _contar(app, "movimientos") == 2 and _contar(app, "usuarios") == 0
    # el botón lleva al paso 1, que ya dice que los datos están y no ofrece otra copia
    r = local.get("/primer-uso")
    assert r.status_code == 200 and "Sus datos ya están en el programa: 2 movimientos" in r.text
    assert 'href="/primer-uso/copia"' not in r.text


def test_copia_con_usuarios_sigue_diciendo_entrar(app, local, monkeypatch, tmp_path):
    copia = _copia(tmp_path / "memoria")
    r = local.post("/primer-uso/recuperar", data={"ruta": str(copia)})
    h = _texto(r.text)
    assert r.status_code == 200 and 'href="/login" autofocus>Entrar</a>' in h
    assert "Entre con su usuario y su contraseña de siempre" in h
    assert "no trae usuarios" not in h and "<dt>Usuarios</dt><dd>ana</dd>" in h
    assert "Con su usuario de siempre" in h and "Con una cuenta nueva" not in h


# ---------------------------------------------------------------- paso 3: las cuentas en blanco no se guardan
def test_paso_3_en_blanco_no_es_cero(admin, app, sql):
    h = _texto(admin.get("/primer-uso?paso=3").text)
    assert "Si una cuenta empieza en cero, escriba 0; las que deje en blanco no cambian." in h
    assert "Lo registrado antes de la fecha de los saldos, como lo importado de los Excel, deja de contar para el saldo." in h
    assert "déjela en cero" not in h
    # la página: sin saldo inicial el campo viene en blanco; en blanco no se envía; todas en blanco = «Lo hago después»
    assert "entrada.value = c.fecha_saldo_inicial ? conPuntos(" in h
    assert "if (!s) return { vacio: true };" in h and "{ valor: 0 }" not in h
    assert "if (r.vacio) return;" in h
    assert "if (!saldos.length) { location.href = '/'; return; }" in h
    assert '<a class="btn btn-texto" href="/">Lo hago después</a>' in h
    # lo que lee la página: las cuentas nuevas no tienen saldo inicial (fecha vacía)
    cuentas = admin.get("/api/cuentas").json()
    assert cuentas and all(not c["fecha_saldo_inicial"] for c in cuentas)
    # lo que envía con una sola cuenta escrita (0 sigue siendo válido): las otras siguen sin saldo inicial
    efectivo = next(c["id"] for c in cuentas if c["tipo"] == "efectivo")
    hoy = datetime.now().strftime("%Y-%m-%d")
    r = admin.post("/api/cuentas/saldos-iniciales",
                   json={"fecha": hoy, "saldos": [{"cuenta_id": efectivo, "saldo_inicial": 0}]})
    assert r.status_code == 200, r.text
    filas = sql("SELECT id, saldo_inicial, fecha_saldo_inicial FROM cuentas WHERE activa = 1")
    assert [(f["saldo_inicial"], f["fecha_saldo_inicial"]) for f in filas if f["id"] == efectivo] == [(0, hoy)]
    assert all(f["fecha_saldo_inicial"] is None for f in filas if f["id"] != efectivo)
