"""Lo que se debe es el SALDO (valor menos lo abonado) en todo lo que suma o muestra la cartera.

Una guía a crédito de $ 10.000 con un abono de $ 4.000 debe $ 6.000: así lo dicen la caja del día (créditos sin pagar),
Inicio (sin pagar del mes, cartera total y clientes que más deben), Clientes (búsqueda y ficha) y Pendientes (cartera
vencida). Los datos se arman con SQL y abonos.aplicar en una base nueva, como en test_abonos_modelo.py.
"""
from __future__ import annotations

from datetime import date

import pytest

from app import db
from app.services import abonos, caja, movimientos, pendientes, pendientes_base, tablero, terceros
from app.util import ErrorValidacion

VENTA = "2026-01-05"
HOY = "2026-03-10"
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}


@pytest.fixture
def guia(conn):
    """Guía de $ 10.000 a crédito de «Cliente Abonos» con un abono de $ 4.000 hoy. Devuelve (conn, tercero, credito)."""
    cuenta = db.escalar(conn, "SELECT id FROM cuentas WHERE clave = 'efectivo'")
    envios = db.escalar(conn, "SELECT id FROM categorias WHERE clave = 'envios'")
    recaudo = db.escalar(conn, "SELECT id FROM categorias WHERE clave = 'recaudo'")
    tercero = terceros.obtener_o_crear(conn, "Cliente Abonos")
    credito = conn.execute(
        "INSERT INTO movimientos(fecha, tipo, valor, es_credito, categoria_id, guia, tercero_id) "
        "VALUES (?, 'ingreso', 10000, 1, ?, 'RN900000001CO', ?)", (VENTA, envios, tercero)).lastrowid
    pago = conn.execute(
        "INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, origen) "
        "VALUES (?, 'ingreso', ?, ?, 4000, 'cobro')", (HOY, cuenta, recaudo)).lastrowid
    abonos.aplicar(conn, pago, [(credito, 4000)])
    assert db.escalar(conn, f"SELECT {abonos.SALDO} FROM movimientos m WHERE m.id = ?", (credito,)) == 6000
    return conn, tercero, credito


def test_caja_del_dia_suma_el_saldo(guia):
    conn, _, _ = guia
    cuentas = db.filas(conn, "SELECT * FROM cuentas ORDER BY id")
    t = caja.totales(caja.movimientos_dia(conn, VENTA), cuentas)
    assert (t["creditos"], t["creditos_sin_pagar"], t["n_creditos_sin_pagar"]) == (10000, 6000, 1)


def test_inicio_cartera_y_mes_usan_el_saldo(guia):
    conn, tercero, _ = guia
    c = tablero._cartera(conn)
    assert (c["total"], c["n_creditos"]) == (6000, 1)
    assert c["clientes"][0]["tercero_id"] == tercero and c["clientes"][0]["valor"] == 6000
    assert tablero._mes(conn, date(2026, 1, 31))["credito_sin_pagar"] == 6000


def test_clientes_buscar_y_ficha_usan_el_saldo(guia):
    conn, tercero, _ = guia
    (t,) = [t for t in terceros.buscar(conn, "Cliente Abonos", hoy=HOY) if t["id"] == tercero]
    assert (t["pendiente"], t["n_pendientes"]) == (6000, 1)
    f = terceros.ficha(conn, tercero, hoy=HOY)
    assert f["deuda"]["valor"] == 6000 and f["deuda"]["creditos"] == 1


def _pago_de(conn, credito):
    return db.escalar(conn, "SELECT pago_id FROM pagos_creditos WHERE credito_id = ?", (credito,))


def _saldo(conn, credito):
    return db.escalar(conn, f"SELECT {abonos.SALDO} FROM movimientos m WHERE m.id = ?", (credito,))


def test_anular_el_abono_devuelve_el_saldo_y_no_se_restaura(guia):
    conn, _, credito = guia
    pago = _pago_de(conn, credito)
    assert movimientos.tiene_creditos(conn, pago)
    movimientos.anular(conn, pago, "prueba")
    assert _saldo(conn, credito) == 10000
    assert db.escalar(conn, "SELECT COUNT(*) FROM pagos_creditos") == 0
    assert movimientos.razon_no_restaurable(movimientos.obtener(conn, pago))
    assert tablero._cartera(conn)["total"] == 10000


def test_guia_con_abonos_no_se_anula_ni_cambia_de_valor(guia):
    conn, _, credito = guia
    with pytest.raises(ErrorValidacion, match="Esta guía tiene abonos por .*Para anularla, anule primero esos pagos"):
        movimientos.anular(conn, credito, "prueba")
    with pytest.raises(ErrorValidacion, match="Esta guía tiene abonos por .*para cambiar su valor"):
        movimientos.actualizar(conn, credito, {"valor": 12000})
    with pytest.raises(ErrorValidacion, match="primer pago"):
        movimientos.actualizar(conn, credito, {"fecha": "2026-03-20"})
    lim = movimientos.limites(conn, movimientos.obtener(conn, credito))
    assert not lim["anulable"] and "abonos" in lim["motivo_anular"]
    assert set(lim["campos_fijos"]) == {"tipo", "valor", "es_credito"}


def test_el_pago_de_cartera_no_cambia_de_valor_y_su_fecha_mueve_las_partes(guia):
    conn, _, credito = guia
    pago = _pago_de(conn, credito)
    with pytest.raises(ErrorValidacion, match="anúlelo y regístrelo de nuevo desde Cartera"):
        movimientos.actualizar(conn, pago, {"valor": 3000})
    movimientos.actualizar(conn, pago, {"fecha": "2026-03-09"})
    assert db.escalar(conn, "SELECT fecha FROM pagos_creditos WHERE pago_id = ?", (pago,)) == "2026-03-09"
    assert _saldo(conn, credito) == 6000


def test_buscador_de_clientes_dice_el_saldo(guia):
    from app.services import buscar
    conn, tercero, _ = guia
    (c,) = [c for c in buscar._clientes(conn, "Cliente Abonos", 8) if c["id"] == tercero]
    assert (c["pendiente"], c["n_pendientes"]) == (6000, 1)


def test_buscar_guia_muestra_lo_abonado_y_el_saldo(guia):
    from app.web import guias as web_guias
    conn, tercero, _ = guia
    e = web_guias.consultar_guia("RN900000001CO", conn)["estado"]
    assert (e["clave"], e["texto"], e["cliente_id"]) == ("credito_pendiente", "A crédito, con abonos", tercero)
    assert (e["abonado"], e["saldo"], e["n_pagos"]) == (4000, 6000, 1)


def test_pendientes_cartera_vencida_usa_el_saldo(guia):
    conn, _, _ = guia
    (item,) = pendientes_base.cartera_vencida(conn, pendientes.Contexto(conn, ADMIN, HOY))
    assert item["valor"] == 6000
    assert item["detalle"].startswith("Debe $\xa06.000 en 1 crédito")
