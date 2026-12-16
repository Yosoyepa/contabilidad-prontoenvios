"""Importar Excel › Revisar y Resultado: cada cuenta de avisos dice qué cuenta (QA1-administradora-18).

Revisar decía «El archivo tiene 4 avisos… las hojas con avisos están en «Con avisos»» con la pestaña «Con avisos 9», y
el Resultado «13 avisos quedaron guardados»: tres números del mismo libro sin decir qué era cada uno. Con un libro sin
hojas con avisos, la frase mandaba a una pestaña vacía («Con avisos 0»).
"""
from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
JS = (RAIZ / "app" / "static" / "js" / "importar.js").read_text(encoding="utf-8")
HTML = (RAIZ / "app" / "templates" / "importar.html").read_text(encoding="utf-8")


def _funcion(nombre: str) -> str:
    m = re.search(r"\n    " + re.escape(nombre) + r"\(\) \{\n(.*?)\n    \},", JS, re.S)
    assert m, nombre
    return m.group(1)


def test_revisar_nombra_los_avisos_generales_y_las_hojas_con_avisos():
    cuerpo = _funcion("textoAvisos")
    assert "diasConAvisos()" in cuerpo                 # la misma cuenta que la pestaña «Con avisos»
    assert "avisos generales" in cuerpo and "hoja con avisos" in cuerpo
    # «Con avisos» solo se nombra si hay hojas con avisos (h > 0)
    assert re.search(r"const hojas = h \?", cuerpo)
    assert "las hojas con avisos están en «Con avisos»" not in JS


def test_el_resultado_dice_que_sus_avisos_son_del_archivo_y_de_las_hojas():
    cuerpo = _funcion("textoAvisosResultado")
    assert "del archivo y de las hojas que entraron" in cuerpo
    assert 'x-text="textoAvisosResultado()"' in HTML
