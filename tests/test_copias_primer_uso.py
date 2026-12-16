"""Primer uso con una copia de seguridad (F02, «Ya tengo una copia de seguridad»): /primer-uso/copia y
/primer-uso/recuperar (web/sesion.py, plantilla primer_uso.html)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.services import auth, escritorio, respaldo

CLAVE_ANA = "clave-de-ana-123"


def _copia(carpeta: Path) -> Path:
    """La copia de otro computador: la administradora «ana» y dos movimientos."""
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "contabilidad_20261205_080000_manual.db"
    db.inicializar(ruta)
    conn = db.conectar(ruta)
    try:
        with db.transaccion(conn):
            uid = auth.crear_usuario(conn, "ana", "Ana Pérez", CLAVE_ANA, "admin")
            db.bitacora(conn, uid, "primer_uso", "usuario", uid, None)
            db.set_config(conn, "nombre_negocio", "Prontoenvíos Pasto")
            cuenta = db.escalar(conn, "SELECT id FROM cuentas ORDER BY id LIMIT 1")
            for fecha in ("2026-12-04", "2026-12-05"):
                conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor) VALUES (?, 'ingreso', ?, 9000)",
                             (fecha, cuenta))
    finally:
        conn.close()
    respaldo._borrar(Path(f"{ruta}-wal"), Path(f"{ruta}-shm"))
    return ruta


@pytest.fixture
def local(app):
    return TestClient(app, client=("127.0.0.1", 50124))


@pytest.fixture
def elegido(monkeypatch):
    """Lo que «elige» la persona en el cuadro de Windows (una ruta, None si cancela, o una excepción)."""
    estado = {"ruta": None}

    def elegir_archivo(titulo=None, tipos=(), inicial=None, al_mostrar=None):
        assert "copia" in titulo.lower() and tipos == [("Copia de la contabilidad (.db o .zip)", "*.db;*.zip")]
        if isinstance(estado["ruta"], Exception):
            raise estado["ruta"]
        return estado["ruta"]

    monkeypatch.setattr(escritorio, "elegir_archivo", elegir_archivo)
    return estado


def test_el_primer_uso_ofrece_recuperar_una_copia(local):
    r = local.get("/primer-uso")
    assert r.status_code == 200 and 'href="/primer-uso/copia"' in r.text
    assert "Ya tengo una copia de seguridad" in r.text
    r = local.get("/primer-uso/copia")
    assert r.status_code == 200
    assert "Recupere su copia de seguridad" in r.text and "Buscar la copia" in r.text
    assert 'aria-label="Pasos para recuperar la copia"' in r.text and "Paso 1 de 3 · Recuperar una copia" in r.text
    assert "/api/config" not in r.text and "form-negocio" not in r.text    # los pasos 2 y 3 no corren aquí


def test_desde_otro_equipo_no(app, elegido, tmp_path):
    elegido["ruta"] = str(_copia(tmp_path / "memoria"))
    r = TestClient(app).post("/primer-uso/copia")
    assert r.status_code == 403 and "solo se puede usar en el computador" in r.text
    r = TestClient(app).post("/primer-uso/recuperar", data={"ruta": elegido["ruta"]})
    assert r.status_code == 403
    assert not db.escalar(db.conectar(app.state.settings.db_path), "SELECT COUNT(*) FROM usuarios")


def test_cancelar_cuadro_ocupado_y_archivo_que_no_sirve(local, elegido, tmp_path):
    r = local.post("/primer-uso/copia")                       # canceló el cuadro
    assert r.status_code == 200 and "Buscar la copia" in r.text and 'role="alert"' not in r.text
    elegido["ruta"] = escritorio.CuadroOcupado()
    r = local.post("/primer-uso/copia")
    assert r.status_code == 409 and "Ya hay un cuadro de Windows abierto" in r.text
    nota = tmp_path / "nota.db"
    nota.write_text("no soy una copia", encoding="utf-8")
    elegido["ruta"] = str(nota)
    r = local.post("/primer-uso/copia")
    assert r.status_code == 400 and "no es una copia de seguridad de este programa" in r.text


def test_recuperar_la_copia_y_entrar(app, local, elegido, tmp_path):
    copia = _copia(tmp_path / "memoria")
    elegido["ruta"] = str(copia)
    r = local.post("/primer-uso/copia")
    assert r.status_code == 200, r.text
    assert "Revise la copia" in r.text and copia.name in r.text and "Prontoenvíos Pasto" in r.text
    assert "2 movimientos, del 4 de diciembre al 5 de diciembre" in r.text and ">ana<" in r.text
    assert f'name="ruta" value="{copia}"' in r.text
    assert "Paso 2 de 3" in r.text
    r = local.post("/primer-uso/recuperar", data={"ruta": str(copia)})
    assert r.status_code == 200, r.text
    assert "La copia quedó recuperada" in r.text and 'href="/login"' in r.text
    assert "Ya están los movimientos hasta el 5 de diciembre" in r.text
    # un solo verbo para la sesión: «Entrar», nunca «Ingresar» (decisión 8)
    assert 'href="/login" autofocus>Entrar</a>' in r.text and "Ingresar" not in r.text
    conn = db.conectar(app.state.settings.db_path)
    try:
        assert db.escalar(conn, "SELECT usuario FROM usuarios") == "ana"
        assert db.escalar(conn, "SELECT COUNT(*) FROM movimientos") == 2
        detalle = db.escalar(conn, "SELECT detalle FROM bitacora WHERE accion = 'recuperar_copia'")
        assert detalle.startswith(f"{copia.name}: 2 movimientos hasta el 2026-12-05") and "desde el primer uso" in detalle
    finally:
        conn.close()
    # ya hay usuarios: el primer uso no se repite y se entra con la contraseña de siempre
    assert local.get("/primer-uso/copia", follow_redirects=False).headers["location"] == "/login"
    r = local.post("/primer-uso/recuperar", data={"ruta": str(copia)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    r = local.post("/login", data={"usuario": "ana", "clave": CLAVE_ANA}, follow_redirects=False)
    assert r.status_code == 303
    assert [p.name for p in app.state.settings.temp_dir.iterdir()] == []


def test_ruta_que_no_existe(local):
    r = local.post("/primer-uso/recuperar", data={"ruta": r"C:\no-existe\contabilidad.db"})
    assert r.status_code == 400 and "No se encuentra ese archivo" in r.text
