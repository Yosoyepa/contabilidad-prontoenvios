"""Pruebas del nucleo contable: categorias, totales de caja, cierre, cartera e informes."""
from __future__ import annotations

from app.services import caja, cartera, informes
from app.services import movimientos as mv
from app.services.categorizar import Categorizador

FECHA = "2026-03-10"


def _cuentas(conn):
    return mv.cuentas_por_clave(conn)


def _cat(conn, clave):
    return Categorizador(conn).id_por_clave(clave)


def _clave_de(conn, cat_id):
    return conn.execute("SELECT clave FROM categorias WHERE id = ?", (cat_id,)).fetchone()[0]


def test_categorizador_desempata_por_la_primera_palabra(conn):
    c = Categorizador(conn)
    assert _clave_de(conn, c.buscar("Almuerzo mensajero", "egreso")) == "cafeteria"
    assert _clave_de(conn, c.buscar("agua en bolsa", "egreso")) == "cafeteria"
    assert _clave_de(conn, c.buscar("pago transporte", "egreso")) == "transporte"
    assert _clave_de(conn, c.buscar("Pago agua", "egreso")) == "servicios_publicos"
    assert _clave_de(conn, c.buscar("TÍNTOS", "egreso")) == "cafeteria"   # sin tildes ni mayusculas
    assert c.buscar("xyz", "egreso") is None
    assert _clave_de(conn, c.categoria_para("xyz", "egreso")) == "otros_gastos"


def test_totales_separan_entregas_de_gastos(conn):
    cu = _cuentas(conn)
    with conn:
        mv.crear(conn, fecha=FECHA, tipo="ingreso", valor=10000, cuenta_id=cu["efectivo"], guia="111", categoria_id=_cat(conn, "envios"))
        mv.crear(conn, fecha=FECHA, tipo="egreso", valor=3000, cuenta_id=cu["efectivo"], categoria_id=_cat(conn, "cafeteria"))
        mv.crear(conn, fecha=FECHA, tipo="egreso", valor=5000, cuenta_id=cu["efectivo"], categoria_id=_cat(conn, "propietaria"))
    r = caja.resumen_dia(conn, FECHA)
    t = r["totales"]
    assert (t["ventas"], t["gastos"], t["entregas"], t["n_guias"]) == (10000, 3000, 5000, 1)
    ef = next(c for c in t["por_cuenta"] if c["cuenta_id"] == cu["efectivo"])
    assert (ef["egresos"], ef["retiros"], ef["neto"]) == (3000, 5000, 2000)
    assert r["efectivo_esperado"] == 2000

    m = informes.mensual(conn, 2026, 3)
    assert (m["totales"]["gastos"], m["totales"]["retiros"], m["totales"]["neto"], m["totales"]["flujo"]) == (3000, 5000, 7000, 2000)
    assert all(c["categoria"] != "Entregas a la propietaria" for c in m["categorias_egreso"])
    assert m["dias"][-1]["saldo"] == 2000


def test_cierre_cuadra_y_reabrir_anula_la_entrega(conn):
    cu = _cuentas(conn)
    with conn:
        caja.guardar_base(conn, FECHA, 10000, None)
        mv.crear(conn, fecha=FECHA, tipo="ingreso", valor=20000, cuenta_id=cu["efectivo"], categoria_id=_cat(conn, "envios"))
        r = caja.cerrar(conn, FECHA, {"20000": 1, "10000": 1}, entrega=25000)
    assert r["cerrado"] is True
    assert (r["cierre"]["efectivo_contado"], r["cierre"]["efectivo_esperado"], r["cierre"]["diferencia"]) == (30000, 30000, 0)
    assert r["cierre"]["queda_en_caja"] == 5000
    assert r["efectivo_esperado"] == 5000          # despues de la entrega
    assert r["totales"]["entregas"] == 25000 and r["totales"]["gastos"] == 0
    # el dia siguiente propone como base lo que quedo
    assert caja.sugerir_base(conn, "2026-03-11") == 5000

    with conn:
        caja.reabrir(conn, FECHA, None)
    activos = conn.execute("SELECT COUNT(*) FROM movimientos WHERE origen = 'cierre' AND anulado = 0").fetchone()[0]
    assert activos == 0
    with conn:
        caja.cerrar(conn, FECHA, {"20000": 1, "10000": 1}, entrega=25000)
    activos = conn.execute("SELECT COUNT(*) FROM movimientos WHERE origen = 'cierre' AND anulado = 0").fetchone()[0]
    assert activos == 1


def test_cierre_con_faltante_y_entrega_a_cuenta(conn):
    cu = _cuentas(conn)
    with conn:
        mv.crear(conn, fecha=FECHA, tipo="ingreso", valor=50000, cuenta_id=cu["efectivo"], categoria_id=_cat(conn, "envios"))
        r = caja.cerrar(conn, FECHA, {"20000": 2, "otros": 7000}, entrega=40000, cuenta_entrega_id=cu["banco"])
    assert r["cierre"]["diferencia"] == -3000
    traslado = conn.execute("SELECT * FROM movimientos WHERE tipo = 'transferencia'").fetchone()
    assert traslado["cuenta_destino_id"] == cu["banco"] and traslado["valor"] == 40000


def test_credito_cobro_y_anulacion_del_pago(conn):
    cu = _cuentas(conn)
    from app.services import terceros
    with conn:
        tid = terceros.obtener_o_crear(conn, "Dra. María Pérez")
        c1 = mv.crear(conn, fecha=FECHA, tipo="ingreso", valor=15000, es_credito=True, tercero_id=tid, guia="900", categoria_id=_cat(conn, "envios"))
        mv.crear(conn, fecha=FECHA, tipo="ingreso", valor=5000, es_credito=True, tercero_id=tid, guia="901", categoria_id=_cat(conn, "envios"))
    res = cartera.resumen(conn)
    assert res["total"] == 20000 and res["n_creditos"] == 2
    with conn:
        rid = cartera.cobrar(conn, [c1], "2026-03-12", cu["nequi1"], None)
    assert cartera.resumen(conn)["total"] == 5000
    pago = mv.obtener(conn, rid)
    assert pago["valor"] == 15000 and pago["guia"] == "900"
    # el pago no cuenta como guia vendida ese dia
    assert caja.resumen_dia(conn, "2026-03-12")["totales"]["n_guias"] == 0
    assert caja.resumen_dia(conn, "2026-03-12")["totales"]["recaudos"] == 15000
    with conn:
        mv.anular(conn, rid, "error", None)
    assert cartera.resumen(conn)["total"] == 20000


def test_saldar_historico(conn):
    from app.services import terceros
    with conn:
        tid = terceros.obtener_o_crear(conn, "Cliente Viejo")
        mv.crear(conn, fecha="2025-01-05", tipo="ingreso", valor=8000, es_credito=True, tercero_id=tid)
        mv.crear(conn, fecha="2026-03-01", tipo="ingreso", valor=9000, es_credito=True, tercero_id=tid)
        n = cartera.saldar_historico(conn, "2025-12-31", None, None)
    assert n == 1
    assert cartera.resumen(conn)["total"] == 9000
