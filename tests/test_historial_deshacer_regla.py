"""Historial de cambios: deshacer una clasificación que creó una regla (QA1-administradora-17).

Con «Recordar para los próximos», Clasificar gastos crea una regla; el «Deshacer» del aviso la quita
(gastos.deshacer anota regla_borrada). El historial seguía mostrando «Creó la regla…» y la línea del deshacer no decía
que la regla ya no estaba.
"""
from __future__ import annotations

import json

from app.services import historial


def _frase(detalle: dict) -> str:
    fila = {"accion": "deshacer_clasificacion", "entidad": "gastos", "entidad_id": 7, "detalle": json.dumps(detalle)}
    return historial.frase(fila, None, {})


def test_el_deshacer_dice_que_se_quito_la_regla():
    assert _frase({"restaurados": 2, "omitidos": 0, "regla_borrada": True}) == (
        "Deshizo una clasificación de gastos: 2 gastos volvieron a su categoría anterior y se quitó la regla que se "
        "había creado con ella.")


def test_sin_regla_la_frase_no_cambia():
    assert _frase({"restaurados": 1, "omitidos": 0, "regla_borrada": False}) == (
        "Deshizo una clasificación de gastos: 1 gasto volvió a su categoría anterior.")
