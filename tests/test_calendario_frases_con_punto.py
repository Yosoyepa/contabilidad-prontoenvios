"""Caja · mes, el mismo defecto de QA1-administradora-15 (el punto final repetido): lo que dice un día (el lector de
pantalla) y «Por hacer» no repiten el punto cuando la frase termina en un nombre («cerró Cajera N.») o en una
observación que ya lo trae; la lista de guías que ya estaban en la caja no termina en «….».

No hay motor de JavaScript en las pruebas: se revisa el código (en el navegador lo comprueba el guion de la corrección).
"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"


def _js(nombre: str) -> str:
    return (JS / nombre).read_text(encoding="utf-8")


def test_lo_que_dice_un_dia_no_repite_el_punto():
    js = _js("caja_mes.js")
    assert "p.join('. ') + '.'" not in js                    # «Caja cerrada por Cajera N.. Vendido …»
    assert re.search(r"const conPunto = t => ", js)
    assert "p.map(conPunto).join(' ')" in js


def test_por_hacer_no_repite_el_punto_tras_el_nombre_de_quien_cerro():
    js = _js("caja_mes.js")
    assert "`; cerró ${x.cerrado_por}.`" not in js           # «Faltaron $ 2.000; cerró Cajera N..»
    assert "conPunto(`${x.diferencia < 0 ? 'Faltaron' : 'Sobraron'}" in js


def test_las_guias_que_ya_estaban_no_terminan_en_puntos_suspensivos_y_punto():
    js = _js("caja_reporte.js")
    assert "'…' : ''}.`" not in js                           # «… 101, 102, 103….»
    assert "más" in js and "omitidas.length - 3" in js
