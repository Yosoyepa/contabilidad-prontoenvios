"""QA1-administradora-02 por la puerta de Movimientos (pedidos PC-1 y PC-2 de la ronda 1).

La cartera al cierre de un mes cuenta los créditos con fecha hasta el fin de ese mes y sin pagar a esa fecha. Con
noviembre de 2025 cerrado y octubre abierto, anular un pago de créditos del 15 de octubre los dejaba pendientes y la
cartera al 30 de noviembre cambiaba sin aviso. Ahora Movimientos lo rechaza con 423 (periodos.CierrePosterior), como
Cartera, con una frase que dice qué hacer; lo que no toca los meses cerrados sigue igual.
"""
from __future__ import annotations

import pytest

from app import db
from app.services import cartera, periodos, terceros
from app.services import movimientos as mv
from app.services.categorizar import Categorizador

OCT, OCT2, DIC = "2025-10-01", "2025-10-15", "2025-12-02"
FRASE = ("Noviembre de 2025 está cerrado y su cartera al cierre cambiaría. {para}, la administradora debe reabrir el "
         "mes en Informes.")


def _credito(conn, fecha=OCT, valor=10000) -> int:
    with db.transaccion(conn):
        return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, es_credito=True,
                        tercero_id=terceros.obtener_o_crear(conn, "Cliente de prueba"))


def _pago(conn, credito_id, fecha=OCT2, valor=10000) -> int:
    with db.transaccion(conn):
        pago = mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, cuenta_id=mv.cuentas_por_clave(conn)["efectivo"],
                        categoria_id=Categorizador(conn).id_por_clave("recaudo"), origen="cobro")
        conn.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = ? WHERE id = ?", (pago, fecha, credito_id))
    return pago


def _cerrar_noviembre(conn) -> None:
    with db.transaccion(conn):
        conn.execute("INSERT INTO meses_cerrados(anio, mes) VALUES (2025, 11)")


def _rechazo(conn, fn, *args, para: str) -> None:
    with pytest.raises(periodos.CierrePosterior) as e:
        with db.transaccion(conn):
            fn(conn, *args)
    assert str(e.value) == e.value.mensaje == FRASE.format(para=para)
    assert (e.value.anio, e.value.mes, e.value.meses) == (2025, 11, [(2025, 11)])
    assert isinstance(e.value, periodos.MesCerrado)          # la capa web responde 423


def test_un_credito_no_se_crea_anula_ni_cambia_antes_de_un_mes_cerrado(conn):
    credito = _credito(conn)
    _cerrar_noviembre(conn)
    with pytest.raises(periodos.CierrePosterior):
        _credito(conn)
    # el editor lo sabe antes de intentarlo (MV9), con la misma frase
    lim = mv.limites(conn, mv.obtener(conn, credito))
    assert (lim["anulable"], lim["motivo_anular"]) == (False, FRASE.format(para="Para anular este crédito"))
    _rechazo(conn, mv.anular, credito, "No era", para="Para anular este crédito")
    _rechazo(conn, mv.actualizar, credito, {"valor": 12000}, para="Para cambiar este crédito")
    _rechazo(conn, mv.actualizar, credito, {"fecha": DIC}, para="Para cambiar la fecha de este crédito")
    # lo que no cambia si estaba pendiente al cierre de noviembre, sí
    with db.transaccion(conn):
        mv.actualizar(conn, credito, {"fecha": OCT2, "destino": "Ipiales"})
    assert mv.obtener(conn, credito)["destino"] == "Ipiales"


def test_un_pago_de_creditos_no_se_anula_ni_cambia_de_mes_antes_de_un_mes_cerrado(conn):
    credito = _credito(conn)
    pago = _pago(conn, credito)
    _cerrar_noviembre(conn)
    lim = mv.limites(conn, mv.obtener(conn, pago))
    assert (lim["anulable"], lim["motivo_anular"]) == (False, FRASE.format(para="Para anular este pago"))
    _rechazo(conn, mv.anular, pago, "No era", para="Para anular este pago")
    _rechazo(conn, mv.actualizar, pago, {"fecha": DIC}, para="Para cambiar la fecha de este pago")
    assert mv.obtener(conn, credito)["pagado_con_id"] == pago       # nada se escribió
    with db.transaccion(conn):                                        # dentro de octubre no cambia noviembre
        mv.actualizar(conn, pago, {"fecha": "2025-10-20"})
    assert mv.obtener(conn, credito)["cobrado_en"] == "2025-10-20"


def test_sin_meses_cerrados_despues_todo_sigue_igual(conn):
    credito = _credito(conn, DIC)
    pago = _pago(conn, credito, "2025-12-05")
    _cerrar_noviembre(conn)                                           # antes de las fechas: no cambia nada
    assert mv.limites(conn, mv.obtener(conn, pago))["anulable"] is True
    with db.transaccion(conn):
        mv.actualizar(conn, pago, {"fecha": "2025-12-06"})
        mv.anular(conn, pago, "Prueba")
        mv.anular(conn, credito, "Prueba")
        mv.restaurar(conn, credito)
    assert mv.obtener(conn, credito)["anulado"] == 0


def test_una_sola_regla_para_cartera_y_movimientos():
    assert cartera.CierrePosterior is periodos.CierrePosterior
    cerrados = {(2025, 11): {"anio": 2025, "mes": 11}, (2026, 1): {"anio": 2026, "mes": 1}}
    assert [f["mes"] for f in periodos.cerrados_desde(None, "2025-10-15", todos=cerrados)] == [11, 1]
    assert [f["mes"] for f in periodos.cerrados_desde(None, "2025-10-15", "2025-12-01", todos=cerrados)] == [11]
    assert periodos.cerrados_desde(None, "2026-02-01", todos=cerrados) == []
    varios = [{"anio": 2025, "mes": m} for m in (9, 10, 11, 12)]
    assert periodos.frase_cartera_al_cierre(varios, "Para anular este pago") == (
        "Hay 4 meses cerrados entre septiembre y diciembre de 2025 y la cartera al cierre de esos meses "
        "cambiaría. Para anular este pago, la administradora debe reabrir esos meses en Informes.")
