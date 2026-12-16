"""Inicio · puesta en marcha (QA1-administradora-15): una frase que termina en una hora («8:18 p. m.») o en un nombre
que ya trae su punto («S.A.», «N.») no lleva otro punto. Antes: «Última copia fuera del computador: 7 dic 2026,
8:18 p. m..»."""
from __future__ import annotations

from app import db
from app.services import puesta_en_marcha as pm
from app.util import marca_tiempo

MOMENTO = "2026-12-07 20:18:00"


def _detalles(conn) -> dict[str, str]:
    return {p["clave"]: p["detalle"] for p in pm.calcular(conn)["pasos"]}


def test_ultima_copia_fuera_del_computador_sin_doble_punto(conn):
    with db.transaccion(conn):
        db.set_config(conn, "carpeta_respaldo_externo", "E:\\Copias")
        db.set_config(conn, "respaldo_externo_ultimo", MOMENTO)
    d = _detalles(conn)["copia"]
    assert d == f"Última copia fuera del computador: {marca_tiempo(MOMENTO)}"
    assert d.endswith("p.\u00a0m.") and not d.endswith("..")


def test_un_nombre_que_ya_termina_en_punto_no_lleva_otro(conn):
    with db.transaccion(conn):
        conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('cajera', 'Cajera N.', 'x', "
                     "'cajero')")
        conn.execute("UPDATE cuentas SET nombre = 'Banco Ejemplo S.A.' WHERE clave = 'banco'")
    d = _detalles(conn)
    assert d["personas"] == "Cajero: Cajera N. Ve todo el programa."
    assert d["saldos"].endswith("Banco Ejemplo S.A.") and not d["saldos"].endswith("..")


def test_ningun_paso_dice_doble_punto(conn):
    with db.transaccion(conn):
        db.set_config(conn, "carpeta_respaldo_externo", "E:\\Copias")
        db.set_config(conn, "respaldo_externo_ultimo", MOMENTO)
        conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('cajera', 'Cajera N.', 'x', "
                     "'cajero')")
        conn.execute("UPDATE cuentas SET nombre = 'Banco Ejemplo S.A.' WHERE clave = 'banco'")
    for clave, detalle in _detalles(conn).items():
        assert ".." not in detalle, (clave, detalle)
