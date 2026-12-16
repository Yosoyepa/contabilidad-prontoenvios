"""La ayuda nombra los botones como se ven en la pantalla de la oficina (QA1-cajero-21, decisión de vocabulario 16).

Hasta la ronda 2, por debajo de 1600 px la caja mostraba rótulos cortos («Reporte», «Reabrir» e «Imprimir» solo con
el ícono). Desde R2-10 los botones de la caja dicen siempre su rótulo completo y, con menos de 1760 px, «Soportes»,
«Imprimir» y «Reabrir la caja» van en el menú «Más» (caja.html y caja.css). La ayuda no nombra los rótulos cortos que
ya no se ven. Si algún día un botón vuelve a tener rótulo corto (.caja-largo / .caja-corto), la ayuda que nombre el
largo nombra también el corto, que es el que se ve a 1366 px.
"""
from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PLANTILLAS = RAIZ / "app" / "templates"


def _pares_de_la_caja() -> list[tuple[str, str]]:
    caja = (PLANTILLAS / "caja.html").read_text(encoding="utf-8")
    pares = re.findall(r'<span class="caja-largo">([^<{]+)</span><span\s+class="caja-corto">([^<{]+)</span>', caja)
    return [(largo.strip(), corto.strip()) for largo, corto in pares]


def test_la_caja_ya_no_tiene_rotulos_cortos():
    assert _pares_de_la_caja() == []


def test_la_ayuda_no_nombra_los_rotulos_cortos_de_antes():
    viejos = ("«Reporte»", "«Reabrir»", "pantalla ancha dice")
    quedan = []
    for pagina in sorted((PLANTILLAS / "ayuda").glob("*.html")):
        texto = pagina.read_text(encoding="utf-8")
        quedan += [f"{pagina.name}: {v}" for v in viejos if v in texto]
    assert not quedan, quedan


def test_la_ayuda_nombra_tambien_el_rotulo_corto():
    pares = _pares_de_la_caja()
    faltan = []
    for pagina in sorted((PLANTILLAS / "ayuda").glob("*.html")):
        texto = pagina.read_text(encoding="utf-8")
        for largo, corto in pares:
            if f"«{largo}»" in texto and f"«{corto}»" not in texto:
                faltan.append(f"{pagina.name}: «{largo}» sin «{corto}»")
    assert not faltan, faltan
