"""Informes impresos (imprimir_informe.html e imprimir_entregas.html): en papel no hay cómo ver lo que se corta ni pasar
el ratón por encima.

- QA1-administradora-11: la categoría de gastos salía «Impuestos, tasas y gastos banca…» (clase .corta, con «…»).
  La categoría, el cliente de la cartera y el detalle de cada entrega parten en dos renglones.
- QA1-administradora-14: «Total 1071» en la cartera al cierre: las cantidades llevan punto de mil, como las demás.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from test_informes_servicio import armar_marzo

RAIZ = Path(__file__).resolve().parents[1]
PLANTILLAS = RAIZ / "app" / "templates"


@pytest.fixture
def marzo(admin, sql):
    return armar_marzo(sql)


def _leer(nombre: str) -> str:
    return (PLANTILLAS / nombre).read_text(encoding="utf-8")


def test_los_nombres_no_se_cortan_con_puntos_suspensivos_en_papel():
    for nombre in ("imprimir_informe.html", "imprimir_entregas.html"):
        assert 'class="corta"' not in _leer(nombre), nombre
    informe = _leer("imprimir_informe.html")
    assert '<td class="doc-parte">{{ c.categoria }}' in informe
    assert '<td class="doc-parte">{{ c.cliente }}' in informe
    css = (RAIZ / "app" / "static" / "css" / "paginas" / "informes.css").read_text(encoding="utf-8")
    regla = re.search(r"\.doc-tabla td\.doc-parte \{([^}]*)\}", css)
    assert regla and "white-space: normal" in regla.group(1)


def test_las_cantidades_del_impreso_llevan_punto_de_mil():
    informe = _leer("imprimir_informe.html")
    # ninguna cantidad de créditos sale cruda: pasan por cifra() o plural(), que ponen el punto de mil
    assert "{{ inf.cartera_al_cierre.creditos }}" not in informe
    assert "{{ c.creditos }}" not in informe
    entregas = _leer("imprimir_entregas.html")
    assert "{{ e.n }}" not in entregas and "{{ c.n }}" not in entregas and "~ e.n ~" not in entregas


def test_el_informe_impreso_con_la_cartera_se_ve(admin, marzo):
    r = admin.get("/imprimir/informe/2026/3")
    assert r.status_code == 200
    assert 'class="doc-parte"' in r.text and 'class="corta"' not in r.text
    e = admin.get("/imprimir/entregas?desde=2026-03-01&hasta=2026-03-31")
    assert e.status_code == 200 and 'class="corta"' not in e.text
