"""Pruebas de util.normalizar_fecha y de su uso al registrar movimientos (SER-09, SER-16, API-01)."""
from __future__ import annotations

from datetime import date, datetime

import pytest

from app import util
from app.services import movimientos as mv
from app.util import ErrorValidacion, normalizar_fecha


@pytest.mark.parametrize("valor, esperado", [
    ("2026-03-10", "2026-03-10"),
    ("  2026-03-10 ", "2026-03-10"),
    ("2026-03-10T10:00", "2026-03-10"),              # lo que envian algunos campos de fecha y hora
    ("2026-03-10 10:00:00", "2026-03-10"),
    ("2026-03-10T23:59:59.123456", "2026-03-10"),
    ("2024-02-29", "2024-02-29"),                    # bisiesto
    ("2000-01-01", "2000-01-01"),
    ("2099-12-31", "2099-12-31"),
    (date(2026, 3, 10), "2026-03-10"),
    (datetime(2026, 3, 10, 18, 30), "2026-03-10"),
])
def test_fechas_aceptadas(valor, esperado):
    assert normalizar_fecha(valor) == esperado


def test_mensaje_del_formato_equivocado():
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha("10/03/2026")
    assert str(info.value) == 'La fecha "10/03/2026" no es válida. Use el formato del calendario.'


@pytest.mark.parametrize("valor", [
    "2026-3-10", "2026-03-1", "10/03/2026", "2026/03/10", "10-03-2026", "20260310", "26-03-10", "2026-03-10x",
    "2026-03-10T25:00", "2026-03-10T10:61", "2026-03-10 10", "2026-03-10T10:00:00Z", "hoy", "２０２６-03-10",
])
def test_formatos_rechazados(valor):
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha(valor)
    assert str(info.value) == f'La fecha "{valor}" no es válida. Use el formato del calendario.'


@pytest.mark.parametrize("valor", ["0025-03-10", "0000-01-01", "1999-12-31", "2100-01-01", "9999-12-31"])
def test_anio_fuera_de_rango(valor):
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha(valor)
    assert str(info.value) == (f'La fecha "{valor}" no es válida: revise el año (debe estar entre 2000 y 2099).')


def test_anio_fuera_de_rango_en_objeto_fecha():
    with pytest.raises(ErrorValidacion, match="revise el año"):
        normalizar_fecha(date(1999, 12, 31))


@pytest.mark.parametrize("valor", ["2026-02-30", "2025-02-29", "2026-04-31", "2026-13-01", "2026-00-10", "2026-03-00"])
def test_dias_que_no_existen(valor):
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha(valor)
    assert str(info.value) == f'La fecha "{valor}" no es válida: ese día no existe en el calendario.'


@pytest.mark.parametrize("valor", [None, "", "   "])
def test_fecha_vacia(valor):
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha(valor)
    assert str(info.value) == "Escriba la fecha."


def test_nombre_del_campo_en_el_mensaje():
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha("ayer", "fecha de pago")
    assert str(info.value) == 'La fecha de pago "ayer" no es válida. Use el formato del calendario.'
    with pytest.raises(ErrorValidacion, match="^Escriba la fecha de pago.$"):
        normalizar_fecha("", campo="fecha de pago")


def test_texto_largo_se_recorta_en_el_mensaje():
    with pytest.raises(ErrorValidacion) as info:
        normalizar_fecha("x" * 200)
    assert str(info.value) == f'La fecha "{"x" * 30}…" no es válida. Use el formato del calendario.'


def test_error_de_validacion_es_uno_solo():
    assert mv.ErrorValidacion is util.ErrorValidacion
    assert issubclass(ErrorValidacion, ValueError)
    assert mv.normalizar_fecha is normalizar_fecha


def test_hoy_local():
    hoy = util.hoy_local()
    assert hoy == date.today().isoformat()
    assert normalizar_fecha(hoy) == hoy


# ---------------------------------------------------------------------------------------------------------------------
# Movimientos: la fecha que se guarda es la misma que se reviso
# ---------------------------------------------------------------------------------------------------------------------
def _efectivo(conn) -> int:
    return mv.cuentas_por_clave(conn)["efectivo"]


def test_movimiento_guarda_la_fecha_normalizada(conn):
    with conn:
        mov_id = mv.crear(conn, fecha="2026-03-10T10:00", tipo="ingreso", cuenta_id=_efectivo(conn), valor=8000)
    assert mv.obtener(conn, mov_id)["fecha"] == "2026-03-10"
    with conn:
        mov_id = mv.crear(conn, fecha=date(2026, 3, 11), tipo="ingreso", cuenta_id=_efectivo(conn), valor=8000)
    assert mv.obtener(conn, mov_id)["fecha"] == "2026-03-11"


@pytest.mark.parametrize("mala, mensaje", [
    ("10/03/2026", 'La fecha "10/03/2026" no es válida. Use el formato del calendario.'),
    ("2026-3-10", 'La fecha "2026-3-10" no es válida. Use el formato del calendario.'),
    ("0025-03-10", 'La fecha "0025-03-10" no es válida: revise el año (debe estar entre 2000 y 2099).'),
    ("2026-02-30", 'La fecha "2026-02-30" no es válida: ese día no existe en el calendario.'),
    (None, "Escriba la fecha."),
])
def test_movimiento_con_fecha_mal_escrita_no_se_guarda(conn, mala, mensaje):
    antes = conn.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0]
    with pytest.raises(ErrorValidacion) as info:
        mv.crear(conn, fecha=mala, tipo="ingreso", cuenta_id=_efectivo(conn), valor=8000)
    assert str(info.value) == mensaje
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0] == antes


def test_editar_con_fecha_mal_escrita_no_cambia_nada(conn):
    with conn:
        mov_id = mv.crear(conn, fecha="2026-03-10", tipo="ingreso", cuenta_id=_efectivo(conn), valor=8000)
    with pytest.raises(ErrorValidacion, match="no es válida"):
        mv.actualizar(conn, mov_id, {"fecha": "10/03/2026"})
    conn.rollback()
    assert mv.obtener(conn, mov_id)["fecha"] == "2026-03-10"
    with conn:
        mv.actualizar(conn, mov_id, {"fecha": "2026-03-12 09:30:00"})
    assert mv.obtener(conn, mov_id)["fecha"] == "2026-03-12"
