"""Avisos flotantes (app.js): no tapan controles ni cifras (QA1-administradora-07) y el de «Su sesión terminó» se
quita al volver a entrar (QA1-cajero-19).

La prueba de verdad es con Edge y teclado reales (guion p07_avisos.py de la ronda 1: en Bancos y Nequi, Depurar,
Caja, Movimientos y Copias ningún botón ni cifra queda debajo del aviso a 1366 × 697 ni a 1920 × 1009). Aquí se
revisa que el código siga en su lugar.
"""
from __future__ import annotations

import re

from app.config import APP_DIR

JS = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")


def _cuerpo(nombre: str) -> str:
    m = re.search(r"\nfunction " + nombre + r"\(.*?\n}\n", JS, re.S)
    assert m, nombre
    return m.group(0)


def test_el_aviso_se_ubica_sin_tapar_lo_que_se_usa():
    ubicar = _cuerpo("_ubicarAvisos")
    assert "_hayCuadroAbierto()" in ubicar                   # con un cuadro abierto manda sistema.css (arriba)
    assert "elementsFromPoint" in _cuerpo("_seVeEnFranja")   # solo cuenta lo que se ve
    assert "c.style.bottom" in ubicar and "_AVISO_ARRIBA" in ubicar
    assert "'[class*=\"-pie\"], tr, li, dl'" in ubicar       # el pie o el renglón entero, con el nombre del total
    avisar = _cuerpo("avisar")
    assert avisar.count("_reubicarAvisos()") == 2            # al aparecer y al quitarse
    assert JS.count("_reubicarAvisos();") >= 4               # y al abrir y cerrar un cuadro


def test_el_aviso_de_sesion_se_quita_al_volver_a_entrar():
    error = _cuerpo("avisarError")
    assert "data-sesion" in error or "dataset.sesion" in error          # el aviso de «Su sesión terminó» se reconoce
    m = re.search(r"addEventListener\('sesion-renovada', \(\) => \{(.*?)\n}\);", JS, re.S)
    assert m and "[data-sesion]" in m.group(1) and ".cerrar()" in m.group(1)