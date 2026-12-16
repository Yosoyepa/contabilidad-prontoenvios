"""Historial de cambios (F13): los soportes que se agregan y se borran (acciones «subir» y «borrar» de un adjunto).

El detalle lo escribe app/services/adjuntos.py con la misma forma en los dos casos:
«factura.jpg (movimiento 41, día AAAA-MM-DD, cliente 30, huella …)», con «-» donde no hay movimiento o día."""
from __future__ import annotations

from datetime import date

from app.services import historial

ANIO = date.today().year
D5 = f"{ANIO}-12-05"
NOMBRES = {"cuentas": {}, "categorias": {}, "terceros": {30: "Droguería La 14"}, "usuarios": {}}


def f(accion, detalle, entidad_id=7, en_movimiento=False):
    fila = {"accion": accion, "entidad": "adjunto", "detalle": detalle, "entidad_id": entidad_id}
    return historial.frase(fila, None, NOMBRES, en_movimiento=en_movimiento)


def test_agregar_un_soporte_tiene_frase_propia():
    assert historial.conocida("subir", "adjunto")
    assert f("subir", f"factura.jpg (movimiento 41, día {D5}, huella 0123456789abcdef)") == \
        "Agregó el soporte «factura.jpg» a un movimiento del 5 de diciembre."
    assert f("subir", f"recibo luz.pdf (movimiento -, día {D5}, huella 0123456789abcdef)") == \
        "Agregó el soporte «recibo luz.pdf» a la caja del 5 de diciembre."
    assert f("subir", "cedula.pdf (movimiento -, día -, cliente 30, huella 0123456789abcdef)") == \
        "Agregó el soporte «cedula.pdf» a los documentos de Droguería La 14."
    assert f("subir", "rut.pdf (movimiento -, día -, cliente 99, huella 0123456789abcdef)") == \
        "Agregó el soporte «rut.pdf» a los documentos de un cliente."
    # en la historia de un movimiento, sin repetir de cuál
    assert f("subir", f"factura.jpg (movimiento 41, día {D5}, huella 0123456789abcdef)", en_movimiento=True) == \
        "Agregó el soporte «factura.jpg»."


def test_borrar_un_soporte_de_la_caja_dice_el_dia():
    assert f("borrar", f"recibo.pdf (movimiento -, día {D5}, huella 0123456789abcdef)") == \
        "Borró el soporte «recibo.pdf» de la caja del 5 de diciembre; quedó en la papelera de la carpeta de datos."
    assert f("borrar", f"factura.jpg (movimiento 41, día {D5}, huella 0123456789abcdef)") == \
        "Borró el soporte «factura.jpg» de un movimiento del 5 de diciembre; quedó en la papelera de la carpeta de datos."
    assert f("borrar", "algo raro sin forma") == "Borró un soporte: algo raro sin forma."


def test_tema_y_enlace_de_un_soporte():
    fila = {"accion": "subir", "entidad": "adjunto", "entidad_id": 7,
            "detalle": f"factura.jpg (movimiento 41, día {D5}, huella 0123456789abcdef)"}
    assert historial.tema_de(fila) == "movimientos"
    assert not historial.es_delicado(fila)
    assert historial.enlace(fila) == {"url": f"/caja/{D5}", "texto": "Ver la caja"}


def test_la_historia_de_un_movimiento_incluye_los_soportes_agregados(admin, venta, app):
    from app import db

    r = venta(admin, guia="700012345678")
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    conn = db.conectar(app.state.settings.db_path)
    try:
        with db.transaccion(conn):
            db.bitacora(conn, None, "subir", "adjunto", 5,
                        f"factura.jpg (movimiento {mid}, día {D5}, huella 0123456789abcdef)")
            db.bitacora(conn, None, "subir", "adjunto", 6,
                        f"otra.jpg (movimiento {mid}0, día {D5}, huella 0123456789abcdef)")
    finally:
        conn.close()
    items = admin.get(f"/api/movimientos/{mid}/historia").json()["items"]
    frases = [i["frase"] for i in items]
    assert "Agregó el soporte «factura.jpg»." in frases
    assert not any("otra.jpg" in x for x in frases)
