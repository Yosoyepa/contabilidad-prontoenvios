"""Formatos compartidos servidor/navegador (punto 7): dinero, fechas, marcas de tiempo y valor en letras.

app.js (Interaccion) tiene pesos(), fechaCorta(), fechaLarga() y marcaTiempo() con la MISMA salida: si cambia algo
aqui, cambie tambien app.js y sus pruebas (tests/navegador/pruebas-nucleo.html).
"""
from __future__ import annotations

from datetime import date, datetime

import pytest

from app import util
from app.web import comun

MENOS = "−"
NBSP = " "


# ---------------------------------------------------------------- dinero
@pytest.mark.parametrize("valor, esperado", [
    (0, "$ 0"), (5, "$ 5"), (1234567, "$ 1.234.567"), (186000, "$ 186.000"), (-19000, f"{MENOS} $ 19.000"),
    (-1, f"{MENOS} $ 1"), (None, ""), (1500.6, "$ 1.501"), (-0, "$ 0"), (10**12, "$ 1.000.000.000.000"),
])
def test_pesos(valor, esperado):
    # En pantalla (filtro |pesos y pesos() de app.js): espacios que no se parten (U+00A0)
    assert util.pesos(valor) == esperado.replace(" ", NBSP)
    # En texto corriente (mensajes del importador): espacios normales
    assert util.formato_pesos(valor) == esperado


def test_pesos_igual_que_app_js():
    """Salidas de pesos() en app.js (Interaccion, pedido IS-1)."""
    assert util.pesos(1234567) == "$ 1.234.567"
    assert util.pesos(-19000) == "− $ 19.000"
    assert util.pesos(0) == "$ 0" and util.pesos(None) == ""


def test_el_signo_negativo_es_el_menos_tipografico():
    for texto in (util.pesos(-2500), util.formato_pesos(-2500)):
        assert texto.startswith("−") and "-" not in texto


# ---------------------------------------------------------------- fechas
@pytest.mark.parametrize("valor, esperado", [
    ("2025-08-26", "26/08/2025"), (date(2026, 1, 5), "05/01/2026"), (datetime(2026, 12, 6, 14, 4), "06/12/2026"),
    ("2026-12-06 14:04:00", "06/12/2026"), (None, ""), ("", ""), ("no es fecha", "no es fecha"),
])
def test_fecha_corta(valor, esperado):
    assert util.fecha_corta(valor) == esperado


@pytest.mark.parametrize("valor, esperado", [
    ("2025-08-26", "martes 26 de agosto de 2025"), (date(2026, 12, 6), "domingo 6 de diciembre de 2026"),
    ("2026-03-01 08:00:00", "domingo 1 de marzo de 2026"), (None, ""), ("", ""),
])
def test_fecha_larga(valor, esperado):
    assert util.fecha_larga(valor) == esperado


@pytest.mark.parametrize("valor, esperado", [
    ("2026-12-06 14:04:00", f"6 dic 2026, 2:04{NBSP}p.{NBSP}m."),
    ("2026-12-06T09:05", f"6 dic 2026, 9:05{NBSP}a.{NBSP}m."),
    (datetime(2026, 1, 15, 0, 30), f"15 ene 2026, 12:30{NBSP}a.{NBSP}m."),
    (datetime(2026, 9, 1, 12, 0), f"1 sep 2026, 12:00{NBSP}p.{NBSP}m."),
    ("2026-05-28", "28 may 2026"), (date(2026, 7, 4), "4 jul 2026"), (None, ""), ("", ""), ("ayer", "ayer"),
])
def test_marca_tiempo(valor, esperado):
    assert util.marca_tiempo(valor) == esperado


# ---------------------------------------------------------------- valor en letras
@pytest.mark.parametrize("valor, esperado", [
    (0, "CERO PESOS M/CTE"),
    (1, "UN PESO M/CTE"),
    (21, "VEINTIÚN PESOS M/CTE"),
    (100, "CIEN PESOS M/CTE"),
    (101, "CIENTO UN PESOS M/CTE"),
    (1000, "MIL PESOS M/CTE"),
    (1000000, "UN MILLÓN DE PESOS M/CTE"),
    (2001021, "DOS MILLONES MIL VEINTIÚN PESOS M/CTE"),
    (186000, "CIENTO OCHENTA Y SEIS MIL PESOS M/CTE"),
    (16, "DIECISÉIS PESOS M/CTE"),
    (22, "VEINTIDÓS PESOS M/CTE"),
    (31000, "TREINTA Y UN MIL PESOS M/CTE"),
    (21000, "VEINTIÚN MIL PESOS M/CTE"),
    (100000, "CIEN MIL PESOS M/CTE"),
    (115500, "CIENTO QUINCE MIL QUINIENTOS PESOS M/CTE"),
    (1100000, "UN MILLÓN CIEN MIL PESOS M/CTE"),
    (21000000, "VEINTIÚN MILLONES DE PESOS M/CTE"),
    (1000000000, "MIL MILLONES DE PESOS M/CTE"),
    (2500000000, "DOS MIL QUINIENTOS MILLONES DE PESOS M/CTE"),
    (10**12, "UN BILLÓN DE PESOS M/CTE"),
    (999999, "NOVECIENTOS NOVENTA Y NUEVE MIL NOVECIENTOS NOVENTA Y NUEVE PESOS M/CTE"),
    (-5000, "MENOS CINCO MIL PESOS M/CTE"),
])
def test_valor_en_letras(valor, esperado):
    assert util.valor_en_letras(valor) == esperado


def test_valor_en_letras_fuera_de_rango():
    assert util.valor_en_letras(None) == ""
    with pytest.raises(ValueError):
        util.valor_en_letras(10**18)


# ---------------------------------------------------------------- filtros de Jinja
def test_filtros_de_jinja_en_todas_las_plantillas():
    plantilla = comun.templates.env.from_string(
        "{{ v|pesos }}|{{ f|fecha_corta }}|{{ f|fecha_larga }}|{{ t|marca_tiempo }}|{{ n|valor_en_letras }}")
    assert plantilla.render(v=-19000, f="2025-08-26", t="2026-12-06 14:04:00", n=186000) == (
        f"{MENOS}{NBSP}${NBSP}19.000|26/08/2025|martes 26 de agosto de 2025|6 dic 2026, 2:04{NBSP}p.{NBSP}m.|"
        "CIENTO OCHENTA Y SEIS MIL PESOS M/CTE")


def test_formatos_de_los_ejemplos_de_app_js():
    """Ejemplos de la tabla del pedido IS-1 (Interaccion)."""
    assert util.fecha_corta("2025-05-28") == "28/05/2025"
    assert util.fecha_larga("2025-05-28") == "miércoles 28 de mayo de 2025"
    assert util.marca_tiempo("2026-12-06 14:04:33") == f"6 dic 2026, 2:04{NBSP}p.{NBSP}m."
    assert util.marca_tiempo("2026-12-06 00:05:00") == f"6 dic 2026, 12:05{NBSP}a.{NBSP}m."
    assert util.marca_tiempo("2026-12-06 12:00:00") == f"6 dic 2026, 12:00{NBSP}p.{NBSP}m."
