"""Importar Excel: el nombre del archivo se ve completo (QA1-administradora-12).

Lo que distingue un libro de otro (mes, año, número de copia) va al final del nombre: «INGRESOS Y EGRESOS JULIO - 20…»
o «Copia de CONTROL CAJA DIA…» lo escondían justo a la vista, con espacio libre al lado. El nombre parte en renglones
en la lista, en el resultado, en «Importaciones hechas», en el título de la revisión y en «Última importación»; el botón
del resultado dice «Revisar el siguiente archivo» y el nombre sale en el título de la pantalla siguiente.
"""
from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _regla(css: str, selector: str) -> str:
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert m, selector
    return m.group(1)


def test_las_celdas_del_nombre_no_cortan_con_puntos_suspensivos():
    html = (RAIZ / "app" / "templates" / "importar.html").read_text(encoding="utf-8")
    for celda in ('<td class="celda-2 imp-nombre" :title="x.ruta || x.nombre"><span x-text="x.nombre">',
                  '<td class="celda-2 imp-nombre" :title="x.nombre"><span x-text="x.nombre">',
                  '<td class="celda-2 imp-nombre" :title="tituloHist(h)"><span class="tachar" x-text="h.archivo">'):
        assert celda in html, celda
    assert "'Revisar el siguiente: '" not in html
    assert "Revisar el siguiente archivo" in html


def test_el_css_deja_partir_el_nombre():
    css = (RAIZ / "app" / "static" / "css" / "paginas" / "importar.css").read_text(encoding="utf-8")
    for selector in (".imp-ultima-archivo", ".imp-titulo-archivo", ".imp-tabla td.imp-nombre", ".imp-cola-nombre > span"):
        regla = _regla(css, selector)
        assert "nowrap" not in regla and "ellipsis" not in regla, selector
        assert "overflow-wrap: anywhere" in regla, selector
