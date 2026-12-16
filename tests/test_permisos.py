"""Lo que ve el cajero (F15). La administradora decide en Configuracion (clave permisos_cajero) y el servidor lo cumple:
no basta con esconder el menu. Por defecto el cajero ve todo, como antes.

Una prueba por ruta: informes (casilla «informes»), bancos (casilla «bancos»), movimientos de otros dias (casilla
«movimientos»: sin ella, solo hoy y lo que esa persona registro), cartera completa (casilla «cartera»: sin ella no ve
la lista, pero si lo que debe el cliente que tiene al frente) y el tablero (sin informes, solo el dia).
"""
from __future__ import annotations

from datetime import date
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.web import comun, deps

HOY = date.today().isoformat()
OTRO_DIA = "2026-03-10"
CLAVE_CAJERO = "prueba-cajero-123"
SUFIJO = " Si lo necesita, pídale a la administradora que se lo habilite en Configuración."

RUTAS = {
    "informes": ["/api/informes/mensual?anio=2026&mes=3", "/api/informes/mensual.xlsx?anio=2026&mes=3",
                 "/api/informes/anual?anio=2026", "/api/informes/anios"],
    "bancos": ["/api/cuentas", "/api/cuentas/saldos", "/api/cuentas/saldos?fecha=2026-03-10",
               "/api/cuentas/1/extracto?desde=2026-03-01&hasta=2026-03-31"],
    "cartera": ["/api/cartera"],
}
MENSAJES = {
    "informes": "No tiene permiso para ver los informes ni la utilidad." + SUFIJO,
    "bancos": "No tiene permiso para ver los saldos de bancos y Nequi." + SUFIJO,
    "cartera": "No tiene permiso para ver la cartera completa. Para cobrar, busque al cliente: verá lo que debe.",
    "movimientos": "No tiene permiso para ver los movimientos de otros días." + SUFIJO,
}
CASOS = [(permiso, ruta) for permiso, rutas in RUTAS.items() for ruta in rutas]


def _menu(ctx) -> set[str]:
    return {i["clave"] for g in comun.menu_para(ctx["usuario"], ctx["pagina"], ctx["permisos"]) for i in g["items"]}


def test_por_defecto_el_cajero_ve_todo(cajero):
    for _, ruta in CASOS:
        assert cajero.get(ruta).status_code == 200, ruta
    ctx = cajero.get("/caja").context
    assert ctx["permisos"] == {"informes": True, "bancos": True, "movimientos": True, "cartera": True}
    assert {"movimientos", "cuentas", "informes", "cartera", "clientes"} <= _menu(ctx)


@pytest.mark.parametrize("permiso, ruta", CASOS)
def test_ruta_sin_permiso(admin, cajero, permisos, permiso, ruta):
    permisos(**{permiso: False})
    r = cajero.get(ruta)
    assert r.status_code == 403, r.text
    assert r.json() == {"detail": MENSAJES[permiso], "mensaje": MENSAJES[permiso], "permiso": permiso}
    assert admin.get(ruta).status_code == 200          # la administradora siempre
    permisos(**{permiso: True})
    assert cajero.get(ruta).status_code == 200


@pytest.mark.parametrize("pagina, clave, permiso", [("/informes", "informes", "informes"),
                                                    ("/cuentas", "cuentas", "bancos"),
                                                    ("/movimientos", "movimientos", "movimientos")])
def test_pantalla_sin_permiso_lleva_a_la_caja(admin, cajero, permisos, pagina, clave, permiso):
    permisos(**{permiso: False})
    r = cajero.get(pagina, follow_redirects=False)
    # a la caja, con el aviso de la casilla que le falta (comun.ir_sin_permiso, QA1-cajero-17)
    assert r.status_code == 303 and r.headers["location"] == f"/caja?sin-permiso={permiso}"
    ctx = cajero.get("/caja").context
    assert ctx["permisos"][permiso] is False and clave not in _menu(ctx)
    assert admin.get(pagina).status_code == 200


def test_sin_nada_el_cajero_conserva_su_trabajo(cajero, permisos, venta):
    """Caja, guias, cartera (pantalla), clientes, inicio, catalogos y la caja de cualquier dia nunca se restringen."""
    permisos(informes=False, bancos=False, movimientos=False, cartera=False)
    for ruta in ("/", "/caja", f"/caja/{OTRO_DIA}", "/guias", "/cartera", "/clientes", "/ayuda", "/api/catalogos",
                 f"/api/caja/{HOY}", f"/api/caja/{OTRO_DIA}", "/api/guias/6110841000001", "/api/terceros",
                 "/api/meses-cerrados", "/api/tablero"):
        assert cajero.get(ruta, follow_redirects=False).status_code == 200, ruta
    assert venta(cajero, guia="P1", fecha=HOY).status_code == 200
    ctx = cajero.get("/caja").context
    assert _menu(ctx) == {"inicio", "caja", "guias", "cartera", "clientes", "configuracion", "ayuda"}


def test_movimientos_sin_permiso_solo_hoy_y_lo_suyo(admin, cajero, permisos, venta):
    assert venta(admin, guia="ADMIN-HOY", fecha=HOY).status_code == 200
    assert venta(admin, guia="ADMIN-OTRO", fecha=OTRO_DIA).status_code == 200
    assert venta(cajero, guia="CAJERO-OTRO", fecha="2026-03-11").status_code == 200
    todas = {"ADMIN-HOY", "ADMIN-OTRO", "CAJERO-OTRO"}
    assert {f["guia"] for f in cajero.get("/api/movimientos").json()["filas"]} == todas

    permisos(movimientos=False)
    r = cajero.get("/api/movimientos").json()
    assert {f["guia"] for f in r["filas"]} == {"ADMIN-HOY", "CAJERO-OTRO"}
    assert r["totales"]["n"] == 2 and r["solo_hoy_y_propios"] is True
    # los filtros no lo esquivan
    r = cajero.get("/api/movimientos", params={"desde": "2026-03-01", "hasta": "2026-03-31", "q": "ADMIN"}).json()
    assert r["filas"] == [] and r["totales"]["n"] == 0
    # el Excel tampoco
    libro = load_workbook(BytesIO(cajero.get("/api/movimientos/exportar").content))
    textos = {str(c.value) for hoja in libro for fila in hoja.iter_rows() for c in fila if c.value is not None}
    assert "ADMIN-HOY" in textos and "CAJERO-OTRO" in textos and "ADMIN-OTRO" not in textos
    # la administradora ve todo
    assert {f["guia"] for f in admin.get("/api/movimientos").json()["filas"]} == todas
    assert admin.get("/api/movimientos").json()["solo_hoy_y_propios"] is False


def test_cartera_sin_permiso_si_ve_al_cliente_que_tiene_al_frente(admin, cajero, permisos, cuentas):
    credito = admin.post("/api/movimientos", json={"fecha": OTRO_DIA, "tipo": "ingreso", "valor": 8000,
                                                   "es_credito": True, "tercero_nombre": "Cliente Uno"}).json()
    permisos(cartera=False)
    assert cajero.get("/api/cartera").status_code == 403
    r = cajero.get(f"/api/cartera/cliente/{credito['tercero_id']}")
    assert r.status_code == 200 and r.json()["total_pendiente"] == 8000
    # la lista de clientes no muestra saldos (seria la cartera completa)
    clientes = cajero.get("/api/terceros").json()
    assert clientes and all(c["saldo_pendiente"] is None for c in clientes)
    assert admin.get("/api/terceros").json()[0]["saldo_pendiente"] == 8000
    # y le puede cobrar
    r = cajero.post("/api/cartera/cobrar", json={"credito_ids": [credito["id"]], "fecha": HOY,
                                                 "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text


def test_tablero_sin_informes_solo_el_dia(admin, cajero, permisos, venta):
    assert venta(cajero, guia="T1", fecha=HOY).status_code == 200
    completo = admin.get("/api/tablero").json()
    assert completo["reducido"] is False and completo["mes"] and completo["cartera"] and completo["saldos"]
    assert completo["dias_sin_cerrar"] == []          # hoy no cuenta (regla de /api/pendientes)

    permisos(informes=False)
    t = cajero.get("/api/tablero").json()
    assert t["reducido"] is True and t["dia"]["totales"]["ventas"] == 12000 and t["dia"]["n_movimientos"] == 1
    assert (t["mes"], t["serie"], t["cartera"], t["saldos"]) == (None, [], None, [])
    assert set(completo) == set(t)                    # mismas claves: la pantalla no se rompe
    assert t["permisos"] == {"informes": False, "bancos": True, "movimientos": True, "cartera": True}

    permisos(bancos=False, cartera=False)
    t = cajero.get("/api/tablero").json()
    assert t["reducido"] is True and t["mes"] is not None and t["serie"]
    assert (t["cartera"], t["saldos"]) == (None, [])


def test_al_ingresar_el_cajero_sin_informes_va_a_la_caja(app, admin, cajero, permisos):
    def destino():
        r = TestClient(app).post("/login", data={"usuario": "cajero", "clave": CLAVE_CAJERO}, follow_redirects=False)
        assert r.status_code == 303
        return r.headers["location"]

    assert destino() == "/"
    permisos(informes=False)
    assert destino() == "/caja"


def test_requiere_permiso_la_administradora_siempre_pasa(conn):
    admin = {"id": 1, "usuario": "admin", "nombre": "A", "rol": "admin"}
    cajero = {"id": 2, "usuario": "cajero", "nombre": "C", "rol": "cajero"}
    conn.execute("INSERT INTO config(clave, valor) VALUES ('permisos_cajero', "
                 "'{\"informes\": false, \"bancos\": false, \"movimientos\": false, \"cartera\": false}')")
    for nombre in ("informes", "bancos", "movimientos", "cartera"):
        assert deps.tiene_permiso(conn, admin, nombre) is True
        assert deps.tiene_permiso(conn, cajero, nombre) is False
    with pytest.raises(ValueError):
        deps.requiere_permiso("no-existe")
