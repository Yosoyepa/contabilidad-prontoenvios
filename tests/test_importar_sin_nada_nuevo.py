"""Importar Excel › Elegir los archivos: un libro que ya está todo en el programa (QA1-administradora-19).

Después de importar «Copia de CONTROL CAJA DIARIA.xlsx», «CONTROL CAJA DIARIA (5).xlsx» seguía «Por importar» y
marcado: el pie ofrecía «Importar 1 archivo» y «Revisar el siguiente» llevaba a una revisión con las 220 hojas «Ya
importado» y «Nada para importar». Ahora, cuando la vista previa dice que todas sus hojas con movimientos ya están
(estado «duplicado»), el archivo queda «Sin nada nuevo», sin marcar, fuera de «por importar» y del botón «Revisar el
siguiente archivo». Se sabe al revisarlo y, después de cada importación, con los libros que siguen marcados.
El importador (app/importers) no cambia: se usa su vista previa tal como está.
"""
from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
JS = (RAIZ / "app" / "static" / "js" / "importar.js").read_text(encoding="utf-8")


def _cuerpo(firma: str) -> str:
    m = re.search(r"\n    " + re.escape(firma) + r" \{\n(.*?)\n    \},", JS, re.S)
    assert m, firma
    return m.group(1)


def test_todas_las_hojas_ya_importadas_es_sin_nada_nuevo():
    regla = _cuerpo("_nadaNuevo(pv)")
    assert "IMP_LIBROS.includes(pv.plantilla)" in regla
    assert "d.estado === 'duplicado'" in regla and "pv.dias.every(" in regla
    # un libro con un día que cambió en el libro («diferente») sí pide revisión: no es «Sin nada nuevo»
    assert "diferente" not in regla
    anotar = _cuerpo("_anotarNadaNuevo(x, pv)")
    assert "x.sin_nada = true;" in anotar and "x.marcado = false;" in anotar


def test_el_estado_y_el_boton_del_siguiente():
    estado = _cuerpo("estadoArchivo(x)")
    assert "Sin nada nuevo" in estado
    assert estado.index("x.sin_nada") < estado.index("'Por importar'")
    assert "!x.comprobando" in _cuerpo("siguienteArchivo()")


def test_se_comprueba_despues_de_cada_importacion_y_al_revisar():
    assert "this._anotarNadaNuevo(x, r);" in _cuerpo("async vistaPrevia()")
    assert "this._comprobarLosQueSiguen();" in _cuerpo("async importarRevisado()")
    assert "this._comprobarLosQueSiguen();" in _cuerpo("async correrLote()")
