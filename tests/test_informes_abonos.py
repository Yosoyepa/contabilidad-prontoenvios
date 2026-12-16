"""Abonos en Informes e Importar: la cartera al cierre de cada mes, la cartera resumida, lo sin pagar del mes y la red de
seguridad de Importar (la cartera al cierre de los meses cerrados) se miden por el SALDO de cada guía a la fecha de
corte (abonos.saldo_al): un abono hecho después del corte no cuenta en ese corte. Si reemplazar un día borra un pago
con partes, las partes se quitan (abonos.quitar_pago) y cada guía vuelve a deber eso.

El caso: marzo de 2026 con una guía de $ 10.000, un abono de $ 4.000 en marzo y otro de $ 6.000 en abril. La cartera
al cierre de marzo dice $ 6.000 y la de abril $ 0.
"""
from __future__ import annotations

from datetime import date

import pytest

from app import db
from app.importers import runner
from app.services import abonos, informes

HOY = date(2026, 12, 7)


@pytest.fixture
def caso(conn):
    envios = db.escalar(conn, "SELECT id FROM categorias WHERE clave = 'envios'")
    recaudo = db.escalar(conn, "SELECT id FROM categorias WHERE clave = 'recaudo'")
    cuenta = db.escalar(conn, "SELECT id FROM cuentas WHERE clave = 'efectivo'")
    cliente = conn.execute("INSERT INTO terceros(nombre, nombre_norm, tipo) VALUES ('Notaría Segunda', "
                           "'notaria segunda', 'cliente')").lastrowid
    guia = conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, categoria_id, guia, tercero_id) "
                        "VALUES ('2026-03-05', 'ingreso', 10000, 1, ?, 'G100', ?)", (envios, cliente)).lastrowid

    def pago(valor, fecha):
        p = conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, origen) "
                         "VALUES (?, 'ingreso', ?, ?, ?, 'cobro')", (fecha, cuenta, recaudo, valor)).lastrowid
        abonos.aplicar(conn, p, [(guia, valor)])
        return p

    abono = pago(4000, "2026-03-20")
    final = pago(6000, "2026-04-10")
    assert abonos.revisar_invariantes(conn) == []
    return {"conn": conn, "guia": guia, "abono": abono, "final": final, "cliente": cliente}


def test_cartera_al_cierre_por_saldo_a_la_fecha(caso):
    conn = caso["conn"]
    assert informes.cartera_al(conn, "2026-03-10") == {"fecha": "2026-03-10", "creditos": 1, "valor": 10000}
    assert informes.cartera_al(conn, "2026-03-31") == {"fecha": "2026-03-31", "creditos": 1, "valor": 6000}
    assert informes.cartera_al(conn, "2026-04-30") == {"fecha": "2026-04-30", "creditos": 0, "valor": 0}


def test_estado_del_mes_y_lo_sin_pagar(caso):
    conn = caso["conn"]
    marzo = informes.mensual(conn, 2026, 3, HOY)
    assert marzo["cartera_al_cierre"]["valor"] == 6000
    assert marzo["creditos_sin_pagar"] == {"creditos": 1, "valor": 6000}
    abril = informes.mensual(conn, 2026, 4, HOY)
    assert abril["cartera_al_cierre"] == {"fecha": "2026-04-30", "creditos": 0, "valor": 0}
    assert abril["creditos_sin_pagar"] == {"creditos": 0, "valor": 0}
    assert informes.anual(conn, 2026) is not None


def test_cartera_por_cliente_resumida_y_lista(caso):
    conn = caso["conn"]
    detalle = informes.cartera_al_detalle(conn, "2026-03-31")
    assert [(c["cliente"], c["creditos"], c["valor"]) for c in detalle] == [("Notaría Segunda", 1, 6000)]
    resumen = informes.cartera_resumida(detalle)
    assert [c["valor"] for c in resumen["clientes"]] == [6000]
    lista = informes.cartera_al_lista(conn, "2026-03-31")
    assert [(g["guia"], g["valor"], g["valor_guia"]) for g in lista] == [("G100", 6000, 10000)]
    assert informes.cartera_al_detalle(conn, "2026-04-30") == []
    assert informes.cartera_al_lista(conn, "2026-04-30") == []


def test_credito_pagado_sin_partes_se_lee_como_antes(caso):
    """Lo de antes de los abonos: un crédito que apunta a su pago sin tener partes se lee como pagado completo."""
    conn = caso["conn"]
    viejo = conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, guia, pagado_con_id, cobrado_en) "
                         "VALUES ('2026-03-06', 'ingreso', 3000, 1, 'G101', ?, '2026-04-02')",
                         (caso["final"],)).lastrowid
    assert viejo
    assert informes.cartera_al(conn, "2026-03-31")["valor"] == 6000 + 3000
    assert informes.cartera_al(conn, "2026-04-30")["valor"] == 0


def test_importar_compara_el_saldo_al_cierre(caso):
    conn = caso["conn"]
    assert runner._cartera_al_corte(conn, "2026-03-31") == [("2026-03-05", 6000)]
    assert runner._cartera_al_corte(conn, "2026-04-30") == []
    # Un abono más dentro de marzo cambia lo que se debía al cierre de marzo aunque la guía siga sin pagar
    antes = runner._cartera_al_corte(conn, "2026-03-31")
    conn.execute("UPDATE pagos_creditos SET fecha = '2026-03-25' WHERE pago_id = ?", (caso["final"],))
    assert runner._cartera_al_corte(conn, "2026-03-31") != antes


def test_reemplazar_un_dia_quita_las_partes_del_pago(caso):
    conn = caso["conn"]
    runner._borrar_movimientos(conn, [caso["final"]])
    assert db.escalar(conn, "SELECT COUNT(*) FROM pagos_creditos WHERE pago_id = ?", (caso["final"],)) == 0
    assert abonos.saldos(conn, [caso["guia"]])[caso["guia"]]["saldo"] == 6000      # conserva el abono de marzo
    assert abonos.revisar_invariantes(conn) == []
    assert informes.cartera_al(conn, "2026-04-30")["valor"] == 6000
    runner._borrar_movimientos(conn, [caso["abono"]])
    assert abonos.saldos(conn, [caso["guia"]])[caso["guia"]]["saldo"] == 10000
    assert abonos.revisar_invariantes(conn) == []


def test_el_pago_nuevo_del_dia_reemplazado_da_lo_que_daba_el_viejo(caso):
    conn = caso["conn"]
    info = runner._borrar_movimientos(conn, [caso["final"]])
    assert info["partes_pago"] == {caso["final"]: [(caso["guia"], 6000)]}
    nuevo = conn.execute("INSERT INTO movimientos(fecha, tipo, valor, cuenta_id) SELECT '2026-04-10', 'ingreso', 6000, "
                         "id FROM cuentas WHERE clave = 'efectivo'").lastrowid
    abonos.aplicar(conn, nuevo, info["partes_pago"][caso["final"]])
    assert informes.cartera_al(conn, "2026-03-31")["valor"] == 6000
    assert informes.cartera_al(conn, "2026-04-30")["valor"] == 0
    assert abonos.revisar_invariantes(conn) == []


def test_el_credito_nuevo_del_dia_reemplazado_conserva_sus_abonos(caso):
    conn = caso["conn"]
    info = runner._borrar_movimientos(conn, [caso["guia"]])
    partes = info["partes_credito"][caso["guia"]]
    assert [(p["pago_id"], p["valor"]) for p in partes] == [(caso["abono"], 4000), (caso["final"], 6000)]
    nuevo = conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, guia) "
                         "VALUES ('2026-03-05', 'ingreso', 10000, 1, 'G100')").lastrowid
    assert runner._pasar_partes_credito(conn, partes, nuevo)
    assert informes.cartera_al(conn, "2026-03-31")["valor"] == 6000
    assert informes.cartera_al(conn, "2026-04-30")["valor"] == 0
    assert abonos.revisar_invariantes(conn) == []
    # Si el crédito nuevo vale menos que lo abonado, queda como antes (sin partes)
    menor = conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito) "
                         "VALUES ('2026-03-05', 'ingreso', 5000, 1)").lastrowid
    assert not runner._pasar_partes_credito(conn, partes, menor)
    assert db.escalar(conn, "SELECT COUNT(*) FROM pagos_creditos WHERE credito_id = ?", (menor,)) == 0
