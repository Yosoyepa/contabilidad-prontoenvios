"""Frases que terminan en un nombre, una hora o lo que escribió alguien (QA1-administradora-15): el punto final no se
repite. Antes: «Última copia fuera del computador: 7 dic 2026, 8:18 p. m..» (Inicio) y, en Pendientes, «Efectivo
(caja), Nequi 1 y Banco Ejemplo S.A.. Sin él, …». util.con_punto es la regla de las dos."""
from __future__ import annotations

import pytest

from app import db
from app.services import pendientes
from app.util import con_punto, marca_tiempo

ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}


@pytest.mark.parametrize("texto, esperado", [
    ("Falta en Nequi", "Falta en Nequi."),
    ("Cajero: Cajera N.", "Cajero: Cajera N."),
    (f"Última copia: {marca_tiempo('2026-12-07 20:18:00')}", f"Última copia: {marca_tiempo('2026-12-07 20:18:00')}"),
    (f"Copia: {marca_tiempo('2026-12-07 08:02:00')}", f"Copia: {marca_tiempo('2026-12-07 08:02:00')}"),
    ("Ya estaban: 101, 102, 103…", "Ya estaban: 101, 102, 103…"),
    ("¿Ya se revisó?", "¿Ya se revisó?"),
    ("Cuenta «Banco Ejemplo S.A.»", "Cuenta «Banco Ejemplo S.A.»."),     # el punto va después de las comillas
    ("Termina en espacios.   ", "Termina en espacios."),
    ("", ""),
])
def test_con_punto(texto, esperado):
    assert con_punto(texto) == esperado


def test_filtro_de_las_plantillas():
    from app.web import comun
    plantilla = comun.templates.env.from_string("{{ ('Se reabrió el ' ~ (momento|marca_tiempo))|con_punto }}"
                                                "|{{ 'Falta en Nequi'|con_punto }}")
    con_hora, sin_punto = plantilla.render(momento="2026-12-07 20:18:00").split("|")
    assert con_hora == f"Se reabrió el {marca_tiempo('2026-12-07 20:18:00')}"
    assert sin_punto == "Falta en Nequi."


def test_cuentas_sin_saldo_con_un_nombre_que_ya_termina_en_punto(conn):
    conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (1, 'admin', 'Administradora', "
                 "'x', 'admin')")
    db.set_config(conn, "fecha_inicio_uso", "2026-02-01")
    conn.execute("UPDATE cuentas SET fecha_saldo_inicial = NULL")
    conn.execute("UPDATE cuentas SET activa = 0 WHERE clave = 'nequi2'")
    conn.execute("UPDATE cuentas SET nombre = 'Banco Ejemplo S.A.' WHERE clave = 'banco'")
    conn.commit()
    items = {i["clave"]: i for i in pendientes.calcular(conn, ADMIN, "2026-03-20")["items"]}
    assert items["cuentas_sin_saldo"]["detalle"] == (
        "Efectivo (caja), Nequi 1 y Banco Ejemplo S.A. Sin él, el saldo de cada cuenta no se puede calcular.")
