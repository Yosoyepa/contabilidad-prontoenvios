"""Configuración › Gastos fijos: el aviso de los pagos que se repiten (QA1-administradora-21).

Decía «Estos pagos se repiten todos los meses» aunque uno de ellos (el agua) es cada 2 meses, y «Agregarlos» abría el
cuadro con las casillas vacías («Marque al menos uno») cuando ningún pago era reciente. Ahora el título no dice cada
cuánto (lo dice cada renglón del cuadro) y el botón dice lo que hace: «Agregarlos» abre con todos marcados; si alguno
es de hace tiempo (sale sin marcar), «Elegir cuáles agregar».
"""
from __future__ import annotations

from app.config import APP_DIR

HTML = (APP_DIR / "templates" / "config" / "_gastos_fijos.html").read_text(encoding="utf-8")
JS = (APP_DIR / "static" / "js" / "configuracion.js").read_text(encoding="utf-8")


def test_el_titulo_no_dice_todos_los_meses():
    assert "todos los meses" not in HTML
    assert "<strong>Estos pagos se repiten</strong>" in HTML


def test_el_boton_dice_lo_que_hace():
    assert '@click="abrirSugerencias()">Agregarlos</button>' not in HTML    # el texto fijo prometía más de lo que hacía
    assert '@click="abrirSugerencias()" x-text="botonSugerencias()"' in HTML
    assert "botonSugerencias()" in JS and "'Elegir cuáles agregar'" in JS and "'Agregarlos'" in JS
    # Las que salen marcadas son las recientes: con todas recientes, «Agregarlos» abre con todas marcadas
    assert "s.reciente ? i : -1" in JS
