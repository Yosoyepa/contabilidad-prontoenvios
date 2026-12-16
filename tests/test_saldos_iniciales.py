"""Saldos iniciales en bloque (punto 8b): POST /api/cuentas/saldos-iniciales {fecha, saldos: [{cuenta_id, valor}]}.

Solo la administradora; fija saldo_inicial y fecha_saldo_inicial de varias cuentas a la vez, todo o nada, con una
linea de bitacora por cuenta que cambio. Fecha valida y no posterior a hoy; valores enteros, no negativos y razonables.
Lo usa el paso 3 del primer uso (primer_uso.html manda `saldo_inicial` en vez de `valor`: se aceptan los dos).
"""
from __future__ import annotations

import datetime as dt

import pytest

from app.util import hoy_local

RUTA = "/api/cuentas/saldos-iniciales"


def _cuentas(cliente) -> dict[int, dict]:
    return {c["id"]: c for c in cliente.get("/api/cuentas").json()}


def _bitacora(sql) -> list[dict]:
    return sql("SELECT usuario_id, accion, entidad, entidad_id, detalle FROM bitacora WHERE accion = 'saldo_inicial' "
               "ORDER BY id")


def test_fija_varias_cuentas_a_la_vez(admin, cuentas, sql):
    r = admin.post(RUTA, json={"fecha": "2026-03-01", "saldos": [
        {"cuenta_id": cuentas["efectivo"], "valor": 250000},
        {"cuenta_id": cuentas["nequi1"], "valor": 1_234_567},
    ]})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "cambiadas": 2}
    guardadas = _cuentas(admin)
    assert guardadas[cuentas["efectivo"]]["saldo_inicial"] == 250000
    assert guardadas[cuentas["efectivo"]]["fecha_saldo_inicial"] == "2026-03-01"
    assert guardadas[cuentas["nequi1"]]["saldo_inicial"] == 1_234_567
    assert guardadas[cuentas["nequi1"]]["fecha_saldo_inicial"] == "2026-03-01"
    assert guardadas[cuentas["nequi2"]]["fecha_saldo_inicial"] in (None, "")     # las demas no cambian
    lineas = _bitacora(sql)
    assert [(b["entidad"], b["entidad_id"]) for b in lineas] == [("cuenta", cuentas["efectivo"]),
                                                                  ("cuenta", cuentas["nequi1"])]
    assert all(b["usuario_id"] for b in lineas)
    assert "$ 250.000" in lineas[0]["detalle"] and "01/03/2026" in lineas[0]["detalle"]
    assert "antes $ 0" in lineas[0]["detalle"]


def test_el_saldo_de_la_cuenta_parte_de_ahi(admin, cuentas, venta):
    assert venta(admin, valor=10000, fecha="2026-02-28").status_code == 200       # antes de la fecha: no cuenta
    assert venta(admin, valor=12000, fecha="2026-03-10").status_code == 200
    r = admin.post(RUTA, json={"fecha": "2026-03-01", "saldos": [{"cuenta_id": cuentas["efectivo"], "valor": 50000}]})
    assert r.status_code == 200, r.text
    saldos = {c["id"]: c["saldo"] for c in admin.get("/api/cuentas/saldos").json()}
    assert saldos[cuentas["efectivo"]] == 62000


def test_acepta_saldo_inicial_como_lo_manda_el_primer_uso(admin, cuentas):
    r = admin.post(RUTA, json={"fecha": hoy_local(), "saldos": [
        {"cuenta_id": cuentas["efectivo"], "saldo_inicial": 80000},
        {"cuenta_id": cuentas["banco"], "saldo_inicial": 0},
    ]})
    assert r.status_code == 200, r.text
    guardadas = _cuentas(admin)
    assert guardadas[cuentas["efectivo"]]["saldo_inicial"] == 80000
    assert guardadas[cuentas["banco"]]["saldo_inicial"] == 0
    assert guardadas[cuentas["banco"]]["fecha_saldo_inicial"] == hoy_local()     # cero con fecha: ya tiene partida


def test_saca_las_cuentas_de_los_pendientes(admin, cuentas):
    def sin_saldo():
        return [p for p in admin.get("/api/pendientes").json()["items"] if p["clave"] == "cuentas_sin_saldo"]

    assert sin_saldo()
    activas = [c for c in admin.get("/api/cuentas").json() if c["activa"]]
    r = admin.post(RUTA, json={"fecha": hoy_local(), "saldos": [{"cuenta_id": c["id"], "valor": 0} for c in activas]})
    assert r.status_code == 200, r.text
    assert sin_saldo() == []


def test_lo_mismo_otra_vez_no_cambia_nada(admin, cuentas, sql):
    datos = {"fecha": "2026-03-01", "saldos": [{"cuenta_id": cuentas["efectivo"], "valor": 5000}]}
    assert admin.post(RUTA, json=datos).json() == {"ok": True, "cambiadas": 1}
    assert admin.post(RUTA, json=datos).json() == {"ok": True, "cambiadas": 0}
    assert len(_bitacora(sql)) == 1


def test_solo_la_administradora(cajero, cuentas):
    r = cajero.post(RUTA, json={"fecha": "2026-03-01", "saldos": [{"cuenta_id": cuentas["efectivo"], "valor": 1}]})
    assert r.status_code == 403
    assert "administrador" in r.json()["detail"]


def test_sin_sesion(app, cuentas):
    from fastapi.testclient import TestClient

    r = TestClient(app).post(RUTA, json={"fecha": "2026-03-01", "saldos": [{"cuenta_id": cuentas["efectivo"],
                                                                             "valor": 1}]})
    assert r.status_code == 401


MANANA = (dt.date.today() + dt.timedelta(days=1)).isoformat()


@pytest.mark.parametrize("fecha, frase", [
    (MANANA, "no puede ser posterior a hoy"),
    ("2026-02-30", "no existe en el calendario"),
    ("01/03/2026", "no es válida"),
    ("1899-12-31", "revise el año"),
    ("", "Escriba la fecha de los saldos"),
])
def test_fecha_no_valida(admin, cuentas, fecha, frase):
    r = admin.post(RUTA, json={"fecha": fecha, "saldos": [{"cuenta_id": cuentas["efectivo"], "valor": 1000}]})
    assert r.status_code == 400, r.text
    assert frase in r.json()["detail"]
    assert _cuentas(admin)[cuentas["efectivo"]]["fecha_saldo_inicial"] in (None, "")


def test_todo_o_nada(admin, cuentas, sql):
    """Un valor malo al final: no se guarda ninguno (tampoco los de antes) ni queda bitacora."""
    r = admin.post(RUTA, json={"fecha": "2026-03-01", "saldos": [
        {"cuenta_id": cuentas["efectivo"], "valor": 250000},
        {"cuenta_id": cuentas["nequi1"], "valor": -5000},
    ]})
    assert r.status_code == 400, r.text
    detalle = r.json()["detail"]
    assert "no puede ser negativo" in detalle
    nequi = _cuentas(admin)[cuentas["nequi1"]]["nombre"]
    assert f"«{nequi}»" in detalle
    assert _cuentas(admin)[cuentas["efectivo"]]["saldo_inicial"] == 0
    assert _bitacora(sql) == []


@pytest.mark.parametrize("saldos, frase", [
    ([], "No llegó ningún saldo"),
    ([{"cuenta_id": 999999, "valor": 1}], "no existe"),
    ([{"cuenta_id": "efectivo", "valor": 1}, {"cuenta_id": "efectivo", "valor": 2}], "dos veces"),
    ([{"cuenta_id": "efectivo"}], "Escriba el saldo"),
    ([{"cuenta_id": "efectivo", "valor": 10 ** 13}], "demasiado grande"),
])
def test_saldos_no_validos(admin, cuentas, saldos, frase):
    saldos = [{**s, "cuenta_id": cuentas.get(s["cuenta_id"], s["cuenta_id"])} for s in saldos]
    r = admin.post(RUTA, json={"fecha": "2026-03-01", "saldos": saldos})
    assert r.status_code == 400, r.text
    assert frase in r.json()["detail"]


def test_datos_mal_formados(admin, cuentas):
    r = admin.post(RUTA, json={"fecha": "2026-03-01", "saldos": [{"cuenta_id": cuentas["efectivo"], "valor": "mil"}]})
    assert r.status_code in (400, 422)
    assert "detail" in r.json()
    r = admin.post(RUTA, json={"fecha": "2026-03-01", "saldos": [{"cuenta_id": cuentas["efectivo"], "valor": 1}] * 501})
    assert r.status_code == 400 and "Demasiadas cuentas" in r.json()["detail"]
