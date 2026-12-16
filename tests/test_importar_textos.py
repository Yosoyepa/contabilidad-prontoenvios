"""Textos de Importar con un número delante (R2-07 de la ronda 2) y lo que promete la pantalla (R2-08).

R2-07: la revisión decía «1 hojas no indican el año» con una sola hoja sin año. El mismo descuido estaba en el libro del
mes («1 créditos no tienen día»), en «Lo que sigue» del resultado («Llegaron 1 crédito del Excel») y en el historial de
cambios al reemplazar días («1 días reemplazados (1 movimientos anteriores borrados)»).

R2-08: el paso 1 decía «toda importación se puede deshacer», y no es así si deshacerla cambiaría un mes cerrado.
"""
from __future__ import annotations

import re

from app.config import APP_DIR
from app.importers import commit, preview
from test_importers import F, dia_simple, escribir_xlsx, libro_mensual, tabla

PLANTILLA = APP_DIR / "templates" / "importar.html"
JS = APP_DIR / "static" / "js" / "importar.js"


def _avisos(pv) -> str:
    return " | ".join(pv["advertencias"])


def test_una_sola_hoja_sin_anio_se_dice_en_singular(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "30-12": dia_simple([(6110849700001, None, 1000, None, None)]),
        "02-01-2025": dia_simple([(6110849700002, None, 2000, None, None)]),
    })
    pv = preview(conn, ruta)
    assert ("1 hoja no indica el año; se dedujo por el orden de las hojas (2024). Revise la fecha marcada como "
            "«deducida».") in pv["advertencias"]
    assert "1 hojas" not in _avisos(pv)


def test_varias_hojas_sin_anio_siguen_en_plural(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "30-12": dia_simple([(6110849700011, None, 1000, None, None)]),
        "31-12": dia_simple([(6110849700012, None, 1500, None, None)]),
        "02-01-2025": dia_simple([(6110849700013, None, 2000, None, None)]),
    })
    assert ("2 hojas no indican el año; se dedujo por el orden de las hojas (2024). Revise las fechas marcadas como "
            "«deducida».") in preview(conn, ruta)["advertencias"]


def test_un_solo_credito_sin_dia_en_el_libro_del_mes(conn, tmp_path):
    ruta = libro_mensual(tmp_path / "INGRESOS Y EGRESOS JULIO - 2026.xlsm")
    avisos = _avisos(preview(conn, ruta))
    assert "«CUENTAS POR COBRAR»: 1 crédito no tiene día; se tomó el día de la fila anterior." in avisos
    assert "1 créditos" not in avisos


def test_lo_que_sigue_no_dice_llegaron_1_credito():
    js = JS.read_text(encoding="utf-8")
    assert "`Llegaron ${plural(n, 'crédito', 'créditos')}" not in js
    assert "${n === 1 ? 'Llegó' : 'Llegaron'} ${plural(n, 'crédito', 'créditos')} del Excel" in js


def test_el_historial_de_cambios_al_reemplazar_un_dia(conn, tmp_path):
    v1 = escribir_xlsx(tmp_path / "v1.xlsx", {"01-10-2024": dia_simple([(6110849700021, None, 1000, None, None)])})
    v2 = escribir_xlsx(tmp_path / "v2.xlsx", {"01-10-2024": dia_simple([(6110849700021, None, 1200, None, None)])})
    commit(conn, v1)
    r = commit(conn, v2, {"modo_duplicados": "reemplazar"})
    assert r["dias_reemplazados"] == 1
    detalle = conn.execute("SELECT detalle FROM bitacora WHERE accion = 'reemplazar_dias'").fetchone()[0]
    assert detalle.startswith("1 día reemplazado (1 movimiento anterior borrado)"), detalle


def test_el_paso_1_no_promete_deshacer_todo():
    texto = PLANTILLA.read_text(encoding="utf-8")
    assert "toda importación se puede deshacer" not in texto
    assert re.search(r"El programa solo lee los archivos\. Nada se duplica, y una importación se puede deshacer "
                     r"mientras no cambie un mes\s+cerrado\.", texto)


def test_la_tabla_de_un_libro_del_mes_con_un_credito_sin_dia_sigue_igual(conn, tmp_path):
    """El arreglo de R2-07 no cambia lo que se importa: solo el texto."""
    ruta = escribir_xlsx(tmp_path / "INGRESOS Y EGRESOS JULIO - 2026.xlsm", {
        "MENU": {"A1": "MENU PRINCIPAL"},
        "ingresos y egresos": tabla([["FECHA", "CONCEPTO", "INGRESOS", "EGRESOS"], [1, "VENTAS", 1000, None]]),
        "1": tabla([["CONTADOS"], ["guia", "Destino", "Total", "reseiver_name", None, "DETALLE", "TOTAL"],
                    [6110849700031, "PASTO", 1000, "CLIENTE", None, "TOTAL", 0],
                    ["TOTAL", None, F("SUM(C3:C3)", 1000)]]),
        "CUENTAS POR COBRAR": tabla([["FECHA", "GUIA", "DESTINO", "TOTAL", "REMITENTE"], ["JULIO"],
                                     [3, 6110849700032, "IPIALES", 5000, "CLIENTE UNO"],
                                     [None, 6110849700033, "TUMACO", 7000, "CLIENTE DOS"],
                                     [None, 6110849700034, "CALI", 9000, "CLIENTE TRES"]]),
    })
    pv = preview(conn, ruta)
    assert "«CUENTAS POR COBRAR»: 2 créditos no tienen día; se tomó el día de la fila anterior." in _avisos(pv)
    cartera = next(d for d in pv["dias"] if d["fuente"] == "mensual_cartera")
    assert (cartera["fecha"], cartera["n_movimientos"], cartera["creditos"]) == ("2026-07-03", 3, 21000)
