"""Comparar con el reporte de Certipostal: el foco después de «Usar el valor del reporte», «Usar el número del reporte»
y «Son guías distintas» (QA1-cajero-16).

El renglón sale de su lista y su botón queda fuera de la página. Dentro de un método que llamó ese botón, `this.$root`
de Alpine se busca desde el botón: ya suelto, da undefined, _volverAlLugar fallaba («Cannot read properties of
undefined») y el foco quedaba en el cuerpo de la página (Tab volvía a «Cerrar»). Con teclado real (guion p16_reporte.py
de la ronda 1) el foco pasa al mismo botón del renglón siguiente, a 1366 × 697 y a 1920 × 1009, sin errores en la
consola. Aquí se revisa que el componente use su raíz guardada al empezar.
"""
from __future__ import annotations

import re

from app.config import APP_DIR

JS = (APP_DIR / "static" / "js" / "caja_reporte.js").read_text(encoding="utf-8")


def test_la_raiz_del_componente_no_se_busca_desde_el_boton():
    codigo = re.sub(r"/\*.*?\*/", "", JS, flags=re.S)                 # sin los comentarios
    usos = [linea.strip() for linea in codigo.splitlines() if "this.$root" in linea]
    assert usos == ["_raiz() { return this._raizEl || this.$root; },", "this._raizEl = this.$root;"]
    assert "this._raiz().querySelector('.dialogo-reporte')" in JS        # _focoPerdido
    assert "this._raiz().querySelectorAll('section.cr-lista[data-diferencias]')" in JS   # _volverAlLugar


def test_despues_de_corregir_el_foco_vuelve_al_lugar():
    for metodo in ("usarValor", "usarGuia"):
        m = re.search(r"\n      async " + metodo + r"\(.*?\n      },\n", JS, re.S)
        assert m, metodo
        assert "const lugar = this._lugarDe(boton);" in m.group(0)
        assert "this.$nextTick(() => this._volverAlLugar(lugar));" in m.group(0)
