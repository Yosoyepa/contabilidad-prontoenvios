"""Pruebas de la revision independiente de la base tecnica (capa de datos y capa web).

Cada prueba cubre un problema encontrado al probar el programa de verdad (servidor real, datos reales copiados) que
las pruebas anteriores no veian. Todas usan una carpeta de datos temporal.
"""
from __future__ import annotations

import io
import logging
import sqlite3

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import APP_DIR, Settings
from app.main import create_app
from app.services import auth
from app.util import a_pesos
from app.web import errores

CLAVE_ADMIN = "prueba-admin-123"
DIA = "2026-03-10"
GRANDE = 10 ** 30          # mas de lo que cabe en un entero de SQLite (19 cifras)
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
def cuentas(admin):
    return {c["clave"]: c["id"] for c in admin.get("/api/catalogos").json()["cuentas"] if c.get("clave")}


def _errores_registrados(caplog) -> list[logging.LogRecord]:
    return [x for x in caplog.records if x.name == "contabilidad" and x.levelno >= logging.ERROR]


# ---------------------------------------------------------------- numeros enormes: 400 claro, no 500
def test_un_numero_enorme_en_la_direccion_o_en_los_datos_no_da_error_500(admin, cuentas, caplog):
    efectivo = cuentas["efectivo"]
    pedidos = [
        ("GET", f"/api/movimientos?cuenta_id={GRANDE}", None),
        ("GET", f"/api/cartera/cliente/{GRANDE}", None),
        ("GET", f"/api/adjuntos?movimiento_id={GRANDE}", None),
        ("PUT", f"/api/movimientos/{GRANDE}", {"fecha": DIA, "tipo": "egreso", "valor": 1, "cuenta_id": efectivo}),
        ("POST", f"/api/movimientos/{GRANDE}/anular", {"motivo": "prueba"}),
        ("POST", "/api/movimientos", {"fecha": DIA, "tipo": "egreso", "valor": 1, "cuenta_id": GRANDE}),
        ("POST", "/api/movimientos", {"fecha": DIA, "tipo": "egreso", "valor": 1, "cuenta_id": efectivo,
                                      "categoria_id": GRANDE}),
        ("POST", "/api/cartera/cobrar", {"credito_ids": [GRANDE], "fecha": DIA, "cuenta_id": efectivo}),
        ("PUT", f"/api/terceros/{GRANDE}", {"nombre": "Cliente"}),
        ("DELETE", f"/api/adjuntos/{GRANDE}", None),
        ("GET", f"/adjuntos/{GRANDE}/foto.jpg", None),
    ]
    with caplog.at_level(logging.WARNING, logger="contabilidad"):
        for metodo, ruta, datos in pedidos:
            r = admin.request(metodo, ruta, json=datos) if datos is not None else admin.request(metodo, ruta)
            assert r.status_code == 400, (metodo, ruta, r.status_code, r.text)
            assert r.json() == {"detail": errores.MENSAJE_NUMERO_GRANDE}
    assert not _errores_registrados(caplog)
    assert any("demasiado grande" in x.getMessage() for x in caplog.records)   # queda anotado como aviso

    # al abrir una pagina con un numero enorme en la direccion: la pagina «no se encontro» del programa
    r = admin.get(f"/adjuntos/{GRANDE}/foto.jpg", headers=HTML)
    assert r.status_code == 404 and "text/html" in r.headers["content-type"]


def test_numeros_infinitos_en_la_configuracion_dan_un_mensaje_claro(admin, caplog):
    cuerpos = ['{"denominaciones": [1e400]}', '{"denominaciones": "[1e400]"}', '{"aviso_respaldo_dias": 1e400}',
               '{"cartera_plazo_dias": NaN}', '{"aviso_soporte_desde": -Infinity}',
               '{"aviso_respaldo_dias": "' + "9" * 5000 + '"}']
    antes = admin.get("/api/config").json()
    with caplog.at_level(logging.WARNING, logger="contabilidad"):
        for cuerpo in cuerpos:
            r = admin.put("/api/config", content=cuerpo, headers={"Content-Type": "application/json"})
            assert r.status_code == 400, (cuerpo[:60], r.status_code, r.text)
            assert "número" in r.json()["detail"]
    assert not _errores_registrados(caplog)
    assert admin.get("/api/config").json() == antes          # no se guardo nada


def test_a_pesos_no_acepta_infinito_ni_nan():
    assert a_pesos(float("inf")) is None
    assert a_pesos(float("-inf")) is None
    assert a_pesos(float("nan")) is None
    assert a_pesos("9" * 400) is None                        # tantas cifras que da infinito
    assert (a_pesos(1500.6), a_pesos("$ 1.234.567"), a_pesos("(2.500)")) == (1501, 1234567, -2500)   # lo de siempre


# ---------------------------------------------------------------- conteo de caja con cifras que no son 0-9
@pytest.mark.parametrize("denominacion", ["²", "١٠٠", "５０"])
def test_conteo_con_cifras_raras_no_cierra_ni_da_error_500(admin, denominacion, caplog):
    with caplog.at_level(logging.ERROR, logger="contabilidad"):
        r = admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {denominacion: 1}, "entrega": 0})
    assert r.status_code == 400, r.text
    assert "conteo" in r.json()["detail"]
    assert not _errores_registrados(caplog)
    assert not admin.get(f"/api/caja/{DIA}").json()["cerrado"]       # el dia sigue abierto


# ---------------------------------------------------------------- cobro con demasiados creditos
def test_cobro_con_demasiados_creditos_da_un_mensaje_claro(admin, cuentas, caplog):
    with caplog.at_level(logging.ERROR, logger="contabilidad"):
        r = admin.post("/api/cartera/cobrar", json={"credito_ids": list(range(1, 40_001)), "fecha": DIA,
                                                    "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 400, r.text
    assert "20.000" in r.json()["detail"]
    assert not _errores_registrados(caplog)


# ---------------------------------------------------------------- textos con caracteres que no se pueden guardar
def test_texto_con_un_caracter_partido_da_un_mensaje_claro(admin, caplog):
    # Un emoji partido por la mitad (un "surrogate" suelto) llega como \ud83d: SQLite no lo puede guardar.
    with caplog.at_level(logging.ERROR, logger="contabilidad"):
        r = admin.post("/api/terceros", content='{"nombre": "Cliente \\ud83d"}',
                       headers={"Content-Type": "application/json"})
        assert r.status_code == 400, r.text
        assert r.json() == {"detail": errores.MENSAJE_CARACTERES}
        r = admin.post("/api/mi-clave", content='{"actual": "%s", "nueva": "clave-nueva-\\ud83d"}' % CLAVE_ADMIN,
                       headers={"Content-Type": "application/json"})
        assert r.status_code == 400, r.text
    assert not _errores_registrados(caplog)
    r = admin.get("/api/catalogos")
    assert r.status_code == 200          # la contrasena no cambio y la sesion sigue


# ---------------------------------------------------------------- Excel: la suma de INGRESO cuadra con el informe
def test_en_el_excel_la_suma_de_ingresos_cuadra_con_el_informe(admin, cuentas):
    efectivo = cuentas["efectivo"]

    def mov(**datos):
        r = admin.post("/api/movimientos", json={"fecha": DIA, "cuenta_id": efectivo, **datos})
        assert r.status_code == 200, r.text
        return r.json()["id"]

    mov(tipo="ingreso", valor=12000, guia="RB1")
    mov(tipo="ingreso", valor=18000, es_credito=True, tercero_nombre="Notaría Segunda", guia="RB2")
    cobrado = mov(tipo="ingreso", valor=9000, es_credito=True, tercero_nombre="Notaría Segunda", guia="RB3")
    mov(tipo="egreso", valor=3000, descripcion="tintos")
    anulado = mov(tipo="ingreso", valor=5000, guia="RB4")
    assert admin.post(f"/api/movimientos/{anulado}/anular", json={"motivo": "repetido"}).status_code == 200
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [cobrado], "fecha": DIA, "cuenta_id": efectivo})
    assert r.status_code == 200, r.text

    totales = admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()["totales"]
    assert (totales["ingresos"], totales["creditos"]) == (21000, 27000)   # venta + pago de credito; creditos aparte

    r = admin.get("/api/informes/mensual.xlsx", params={"anio": 2026, "mes": 3})
    assert r.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(r.content))["Movimientos"]
    columnas = [c.value for c in ws[1]]
    filas = [dict(zip(columnas, [c.value for c in f])) for f in ws.iter_rows(min_row=2)]
    vigentes = [f for f in filas if f["ESTADO"] != "Anulado"]
    assert sum(f["ENTRADA"] or 0 for f in vigentes) == totales["ingresos"]
    assert sum(f["CRÉDITO"] or 0 for f in vigentes) == totales["creditos"]
    assert sum(f["SALIDA"] or 0 for f in vigentes) == totales["gastos"]


# ---------------------------------------------------------------- run.py --restablecer-clave con una base vieja
def test_restablecer_clave_con_una_base_sin_actualizar(tmp_path, monkeypatch, capsys):
    import getpass

    import run

    datos = tmp_path / "datos"
    datos.mkdir()
    ruta = datos / "contabilidad.db"
    con = sqlite3.connect(ruta)                       # una base de la version 1: schema.sql, sin migraciones
    con.executescript((APP_DIR / "schema.sql").read_text(encoding="utf-8"))
    con.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('admin', 'Administradora', ?, 'admin')",
                (auth.hash_clave("clave-vieja-123"),))
    con.commit()
    con.close()
    monkeypatch.setattr(run, "cargar_settings", lambda: Settings(data_dir=datos, abrir_navegador=False))
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": "Clave-nueva-2026")

    assert run.restablecer_clave("admin") == 0, capsys.readouterr().out
    assert "Listo" in capsys.readouterr().out
    conn = db.conectar(ruta)
    try:
        assert "m0002_base_v2" in [r[0] for r in conn.execute("SELECT nombre FROM migraciones")]
        guardada = db.escalar(conn, "SELECT clave_hash FROM usuarios WHERE usuario = 'admin'")
        assert auth.verificar_clave("Clave-nueva-2026", guardada)
        assert db.escalar(conn, "SELECT sesiones_desde FROM usuarios WHERE usuario = 'admin'")
    finally:
        conn.close()
