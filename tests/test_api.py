"""Pruebas de la API web: sesion, permisos del cajero, guias repetidas, cierre, cartera y descargas."""
from __future__ import annotations

import io
from datetime import date

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.pendientes import texto_dia
from app.util import hoy_local, pesos

# Claves solo para estas pruebas (cada prueba usa una base de datos temporal nueva)
CLAVE_ADMIN = "prueba-admin-123"
CLAVE_CAJERO = "prueba-cajero-123"
DIA = "2026-03-10"


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(data_dir=tmp_path, abrir_navegador=False))


@pytest.fixture
def admin(app):
    c = TestClient(app)
    r = c.post("/primer-uso", data={"negocio": "Prueba", "nombre": "Administradora", "usuario": "admin",
                                    "clave": CLAVE_ADMIN, "clave2": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c


@pytest.fixture
def cajero(app, admin):
    r = admin.post("/api/usuarios", json={"usuario": "cajero", "nombre": "Cajero", "clave": CLAVE_CAJERO, "rol": "cajero"})
    assert r.status_code == 200, r.text
    c = TestClient(app)
    r = c.post("/login", data={"usuario": "cajero", "clave": CLAVE_CAJERO}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c


@pytest.fixture
def cuentas(admin):
    return {c["clave"]: c["id"] for c in admin.get("/api/catalogos").json()["cuentas"] if c.get("clave")}


def venta(cliente, cuentas, guia=None, valor=12000, fecha=DIA, **extra):
    datos = {"fecha": fecha, "tipo": "ingreso", "valor": valor, "cuenta_id": cuentas["efectivo"], "guia": guia, **extra}
    return cliente.post("/api/movimientos", json=datos)


# ---------------------------------------------------------------- sesion
def test_sin_sesion(app):
    c = TestClient(app)
    r = c.get("/login", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/primer-uso"   # base nueva, sin usuarios
    r = c.get("/api/catalogos")
    assert r.status_code == 401
    r = c.get("/caja", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_login_incorrecto(admin, app):
    c = TestClient(app)
    r = c.post("/login", data={"usuario": "admin", "clave": "otra"}, follow_redirects=False)
    assert r.status_code == 401
    assert c.get("/api/catalogos").status_code == 401


def test_paginas_cargan(admin):
    for ruta in ("/", "/caja", f"/caja/{DIA}", "/movimientos", "/guias", "/cartera", "/cuentas", "/clientes",
                 "/informes", "/importar", "/configuracion", f"/imprimir/caja/{DIA}"):
        r = admin.get(ruta, follow_redirects=False)
        assert r.status_code == 200, ruta
    # una fecha mal escrita no llega a la plantilla
    r = admin.get("/caja/2026-03-10');alert(1);('", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/caja"
    r = admin.get("/imprimir/caja/xx", follow_redirects=False)
    assert r.status_code == 303


def test_tablero(admin, cuentas):
    assert venta(admin, cuentas, guia="T1", fecha=date.today().isoformat()).status_code == 200
    t = admin.get("/api/tablero").json()
    assert t["dia"]["totales"]["ventas"] == 12000 and t["dia"]["totales"]["n_guias"] == 1


# ---------------------------------------------------------------- guias y movimientos
def test_guia_repetida(admin, cuentas):
    r = venta(admin, cuentas, guia=" ab 123 ")
    assert r.status_code == 200, r.text
    guia = r.json()["guia"]
    r = venta(admin, cuentas, guia=guia, valor=9000)
    # la fecha como la lee la persona (con el dia de la semana; sin el año si es el de hoy) y el valor de la primera
    assert r.status_code == 409
    assert r.json()["detail"] == f"La guía {guia} ya se registró el {texto_dia(DIA, hoy_local())} por {pesos(12000)}."
    assert r.json()["fecha"] == DIA and r.json()["guia"] == guia
    assert venta(admin, cuentas, guia=guia, valor=9000, permitir_duplicado=True).status_code == 200
    # la busqueda de la guia muestra los dos registros
    assert len(admin.get(f"/api/guias/{guia}").json()["movimientos"]) == 2


def test_validaciones(admin, cuentas):
    assert venta(admin, cuentas, valor=0).status_code == 400
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "ingreso", "valor": 5000, "es_credito": True})
    assert r.status_code == 400 and "cliente" in r.json()["detail"]
    r = admin.post("/api/movimientos", json={"fecha": "10/03/2026", "tipo": "egreso", "valor": 5000, "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 400


def test_gasto_se_categoriza(admin, cuentas):
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 3500,
                                             "cuenta_id": cuentas["efectivo"], "descripcion": "Almuerzo mensajero"})
    assert r.status_code == 200
    assert r.json()["categoria_clave"] == "cafeteria"


# ---------------------------------------------------------------- permisos del cajero
def test_cajero_no_cambia_un_dia_cerrado(admin, cajero, cuentas):
    r = venta(cajero, cuentas, guia="C1")
    assert r.status_code == 200
    mid = r.json()["id"]
    r = cajero.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"10000": 1, "2000": 1}, "entrega": 0})
    assert r.status_code == 200 and r.json()["cerrado"] is True
    assert cajero.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {}, "entrega": 0}).status_code == 400

    assert venta(cajero, cuentas, guia="C2").status_code == 423
    m = admin.get(f"/api/caja/{DIA}").json()["movimientos"][0]
    assert cajero.put(f"/api/movimientos/{mid}", json={**m, "valor": 1}).status_code == 423
    assert cajero.post(f"/api/movimientos/{mid}/anular", json={"motivo": "x"}).status_code == 423
    assert cajero.post(f"/api/caja/{DIA}/reabrir").status_code == 403

    # la administradora si puede corregir y reabrir
    assert venta(admin, cuentas, guia="C3").status_code == 200
    assert admin.post(f"/api/caja/{DIA}/reabrir").status_code == 200
    assert venta(cajero, cuentas, guia="C2").status_code == 200


def test_cajero_no_administra(cajero):
    assert cajero.get("/api/usuarios").status_code == 403
    assert cajero.put("/api/config", json={"nombre_negocio": "X"}).status_code == 403
    assert cajero.get("/api/copias").status_code == 403
    assert cajero.get("/api/historial").status_code == 403
    assert cajero.post("/api/importar/carpeta", json={"ruta": "C:\\"}).status_code == 403
    assert cajero.post("/api/importar/desde-ruta", json={"ruta": "C:\\x.xlsx"}).status_code == 403
    assert cajero.post("/api/importar/vista-previa", json={"token": "x", "opciones": {}}).status_code == 403
    assert cajero.post("/api/importar/confirmar", json={"token": "x", "opciones": {}}).status_code == 403
    assert cajero.post("/api/importaciones/1/deshacer").status_code == 403
    assert cajero.post("/api/cartera/saldar-historico", json={"hasta_fecha": DIA}).status_code == 403
    assert cajero.get("/importar", follow_redirects=False).status_code == 303
    assert cajero.get("/configuracion").status_code == 200     # para cambiar su contrasena
    assert cajero.post("/api/mi-clave", json={"actual": "mala", "nueva": "otra-clave-456"}).status_code == 400
    assert cajero.post("/api/mi-clave", json={"actual": CLAVE_CAJERO, "nueva": "otra-clave-456"}).status_code == 200


# ---------------------------------------------------------------- cierre y entregas
def test_cierre_con_entrega_y_reabrir(admin, cuentas):
    assert admin.post(f"/api/caja/{DIA}/base", json={"base": 50000}).json()["base_inicial"] == 50000
    venta(admin, cuentas, guia="E1", valor=30000)
    admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 4000,
                                         "cuenta_id": cuentas["efectivo"], "descripcion": "tintos"})
    r = admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"50000": 1, "20000": 1, "5000": 1, "1000": 1},
                                                    "entrega": 26000, "observaciones": "ok"})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["cierre"]["diferencia"] == 0 and c["cierre"]["queda_en_caja"] == 50000
    assert c["totales"]["gastos"] == 4000 and c["totales"]["entregas"] == 26000
    entrega = next(m for m in c["movimientos"] if m["origen"] == "cierre")

    admin.post(f"/api/caja/{DIA}/reabrir")
    r = admin.post(f"/api/movimientos/{entrega['id']}/restaurar")
    assert r.status_code == 400                      # restaurarla duplicaria la entrega
    r = admin.post(f"/api/caja/{DIA}/cerrar", json={"conteo": {"50000": 1, "20000": 1, "5000": 1, "1000": 1},
                                                    "entrega": 26000})
    assert r.json()["totales"]["entregas"] == 26000
    # el informe del mes no cuenta la entrega como gasto
    m = admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()
    assert m["totales"]["gastos"] == 4000 and m["totales"]["retiros"] == 26000 and m["totales"]["neto"] == 26000


# ---------------------------------------------------------------- cartera
def test_credito_y_cobro(admin, cuentas):
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "ingreso", "valor": 18000, "es_credito": True,
                                             "tercero_nombre": "Notaría Primera", "guia": "CR1", "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text
    credito = r.json()
    assert credito["cuenta_id"] is None and credito["tercero"] == "Notaría Primera"
    cart = admin.get("/api/cartera").json()
    assert cart["total"] == 18000
    tid = cart["clientes"][0]["tercero_id"]
    assert admin.get(f"/api/cartera/cliente/{tid}").json()["total_pendiente"] == 18000

    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [credito["id"]], "fecha": "2026-03-15",
                                                "cuenta_id": cuentas["nequi1"]})
    assert r.status_code == 200, r.text
    pago = r.json()
    assert pago["valor"] == 18000 and pago["categoria_clave"] == "recaudo" and pago["origen"] == "cobro"
    assert admin.get("/api/cartera").json()["total"] == 0
    # cobrar dos veces el mismo credito no se puede
    assert admin.post("/api/cartera/cobrar", json={"credito_ids": [credito["id"]], "fecha": "2026-03-15",
                                                   "cuenta_id": cuentas["nequi1"]}).status_code == 400
    # el pago no se puede editar a otro valor; si se anula, el credito vuelve a quedar pendiente
    assert admin.put(f"/api/movimientos/{pago['id']}", json={**pago, "valor": 1000}).status_code == 400
    assert admin.post(f"/api/movimientos/{pago['id']}/anular", json={"motivo": "error"}).status_code == 200
    assert admin.get("/api/cartera").json()["total"] == 18000
    assert admin.post(f"/api/movimientos/{pago['id']}/restaurar").status_code == 400
    # un credito pendiente se puede anular; uno cobrado no
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [credito["id"]], "fecha": "2026-03-16",
                                                "cuenta_id": cuentas["efectivo"]})
    assert admin.post(f"/api/movimientos/{credito['id']}/anular", json={}).status_code == 400


# ---------------------------------------------------------------- descargas
def test_descargas_excel(admin, cuentas):
    venta(admin, cuentas, guia="X1", valor=15000)
    admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 2000, "cuenta_id": cuentas["efectivo"],
                                         "descripcion": "Entrega", "categoria_id": None})
    for url, params in (("/api/informes/mensual.xlsx", {"anio": 2026, "mes": 3}),
                        ("/api/movimientos/exportar", {"desde": "2026-03-01", "hasta": "2026-03-31"})):
        r = admin.get(url, params=params)
        assert r.status_code == 200, url
        assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
        libro = openpyxl.load_workbook(io.BytesIO(r.content))
        assert libro.sheetnames
    assert admin.get("/api/informes/anual", params={"anio": 2026}).json()["totales"]["ventas"] == 15000


REPORTE_CSV = ("Guía;Destino;Total;sender_name;reseiver_name\n"
               "123456789012;BOGOTA;9.000;Notaría Segunda;Juan Pérez\n"
               "123456789013;CALI;12.000;Notaría Segunda;Ana Gómez\n")


def test_reporte_de_la_plataforma_en_la_caja(admin, cuentas):
    """Comparar con el reporte de Certipostal (Caja · mes, /api/conciliacion/...): las guías que faltan se agregan a la
    caja del día con los datos del reporte; la segunda vez ya están registradas."""
    r = admin.post(f"/api/conciliacion/{DIA}/reporte",
                   files={"archivo": ("report_1.csv", REPORTE_CSV.encode("utf-8"), "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["carga"]["guias_dia"] == 2              # el reporte no trae fecha: sus guías son de ese día
    lote = {"guias": [{"guia": "123456789012", "valor": 9000, "cuenta_id": cuentas["efectivo"]},
                      {"guia": "123456789013", "valor": 12000, "es_credito": True}]}   # cliente = remitente
    r = admin.post(f"/api/conciliacion/{DIA}/agregar", json=lote)
    assert r.status_code == 200, r.text
    assert (r.json()["resultado"]["creados"], r.json()["resultado"]["omitidos"]) == (2, [])
    r = admin.post(f"/api/conciliacion/{DIA}/agregar", json=lote).json()["resultado"]
    assert r["creados"] == 0 and sorted(r["omitidos"]) == ["123456789012", "123456789013"]
    caja = admin.get(f"/api/caja/{DIA}").json()
    assert caja["totales"]["ventas"] == 9000 and caja["totales"]["creditos"] == 12000 and caja["totales"]["n_guias"] == 2
    credito = next(m for m in caja["movimientos"] if m["es_credito"])
    assert credito["tercero"] == "Notaría Segunda" and credito["destino"] == "CALI" and credito["origen"] == "reporte"
    g = admin.get("/api/guias/123456789012").json()
    assert g["plataforma"]["destino"] == "BOGOTA" and len(g["movimientos"]) == 1
    # un archivo que no es reporte se rechaza
    r = admin.post(f"/api/conciliacion/{DIA}/reporte", files={"archivo": ("otro.csv", b"a;b\n1;2\n", "text/csv")})
    assert r.status_code == 400


def test_importar_por_la_api_y_deshacer(admin):
    r = admin.post("/api/importar/subir", files={"archivo": ("report_2.csv", REPORTE_CSV.encode("utf-8"), "text/csv")})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    pv = admin.post("/api/importar/vista-previa", json={"token": token, "opciones": {}}).json()
    assert pv["plantilla"] == "reporte_plataforma" and pv["guias_plataforma"] == 2 and pv["ya_importado"] is False
    res = admin.post("/api/importar/confirmar", json={"token": token, "opciones": {}}).json()
    assert res["guias_nuevas"] == 2 and res["importacion_id"]
    assert admin.post("/api/importar/vista-previa", json={"token": token, "opciones": {}}).json()["ya_importado"] is True
    hist = admin.get("/api/importaciones").json()
    assert hist[0]["archivo"] == "report_2.csv" and hist[0]["deshecha"] == 0
    assert admin.post(f"/api/importaciones/{res['importacion_id']}/deshacer").status_code == 200
    assert admin.get("/api/importaciones").json()[0]["deshecha"] == 1
    # un token inventado o fuera de la carpeta de importaciones no sirve
    for malo in ("../contabilidad.db", "nada/archivo.xlsx"):
        assert admin.post("/api/importar/vista-previa", json={"token": malo, "opciones": {}}).status_code == 404
    r = admin.post("/api/importar/subir", files={"archivo": ("virus.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400


def test_copia_automatica_se_puede_desactivar(app, admin):
    # con `admin` la base ya tiene su administradora: una base sin personas (primer uso sin terminar) no se copia
    from app import db
    s = app.state.settings

    def poner(valor):
        conn = db.conectar(s.db_path)
        with conn:
            db.set_config(conn, "respaldo_automatico", valor)
        conn.close()

    poner("no")
    with TestClient(app):
        pass
    assert not list(s.respaldos_dir.glob("contabilidad_*.db"))
    poner("si")
    with TestClient(app):
        pass
    assert len(list(s.respaldos_dir.glob("contabilidad_*.db"))) == 1


def test_restablecer_clave_desde_la_consola(tmp_path, monkeypatch):
    import run
    from app import config, db
    from app.services import auth
    ini = tmp_path / "config.ini"
    ini.write_text(f"[datos]\ncarpeta = {tmp_path / 'datos'}\n", encoding="utf-8")
    monkeypatch.setattr(run, "cargar_settings", lambda: config.cargar_settings(ini))
    s = config.cargar_settings(ini)
    s.ensure_dirs()
    db.inicializar(s.db_path)
    conn = db.conectar(s.db_path)
    with conn:
        auth.crear_usuario(conn, "admin", "Administradora", "vieja-1234", "admin")
    conn.close()
    respuestas = iter(["nueva-5678", "nueva-5678"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(respuestas))
    assert run.restablecer_clave("ADMIN") == 0
    assert run.restablecer_clave("nadie") == 1
    conn = db.conectar(s.db_path)
    assert auth.autenticar(conn, "admin", "nueva-5678") and not auth.autenticar(conn, "admin", "vieja-1234")
    conn.close()


def test_saldos_y_extracto(admin, cuentas):
    venta(admin, cuentas, guia="S1", valor=10000)
    admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "transferencia", "valor": 4000,
                                         "cuenta_id": cuentas["efectivo"], "cuenta_destino_id": cuentas["banco"]})
    saldos = {s["id"]: s["saldo"] for s in admin.get("/api/cuentas/saldos").json()}
    assert saldos[cuentas["efectivo"]] == 6000 and saldos[cuentas["banco"]] == 4000
    ext = admin.get(f"/api/cuentas/{cuentas['banco']}/extracto", params={"desde": "2026-03-01", "hasta": "2026-03-31"})
    assert ext.status_code == 200 and len(ext.json()["filas"]) == 1
