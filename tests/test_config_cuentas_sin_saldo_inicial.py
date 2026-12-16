"""Configuración › Cuentas: una cuenta sin saldo inicial no tiene «Saldo hoy» (QA1-administradora-05).

Sin saldo inicial el programa no conoce el saldo: Bancos y Nequi lo muestra con «—» y «Sin saldo inicial ·
Configurar» (cuentas.html, `c.sin_partida ? null : c.saldo`). Configuración › Cuentas mostraba como «Saldo hoy» la suma
de toda la historia (una suma muy grande en la caja de la base de prueba) y «$ 0 sin fecha» como saldo inicial.
"""
from __future__ import annotations

from app.config import APP_DIR

DIA = "2026-03-10"


def _cuentas_config(admin) -> dict[str, dict]:
    r = admin.get("/configuracion/cuentas")
    assert r.status_code == 200
    return {c["clave"]: c for c in r.context["datos"]["cuentas"] if c.get("clave")}


def _saldos(admin) -> dict[str, dict]:
    return {c["clave"]: c for c in admin.get("/api/cuentas/saldos").json() if c.get("clave")}


def test_la_pagina_dice_que_cuentas_no_tienen_saldo_inicial(admin, venta, sql):
    assert venta(admin, valor=12000, fecha=DIA).status_code == 200
    cuentas = _cuentas_config(admin)
    saldos = _saldos(admin)
    for clave, c in cuentas.items():
        assert "sin_partida" in c, clave
        if clave in saldos:                                      # la misma regla que Bancos y Nequi
            assert c["sin_partida"] is saldos[clave]["sin_partida"], clave
    assert cuentas["efectivo"]["sin_partida"] is True

    sql("UPDATE cuentas SET saldo_inicial = 50000, fecha_saldo_inicial = ? WHERE clave = 'efectivo'", ("2026-03-01",))
    c = _cuentas_config(admin)["efectivo"]
    assert c["sin_partida"] is False and c["saldo"] == 62000
    assert _saldos(admin)["efectivo"]["saldo"] == 62000


def test_la_tabla_y_el_dialogo_no_muestran_la_suma_de_la_historia_como_saldo():
    html = (APP_DIR / "templates" / "config" / "_cuentas.html").read_text(encoding="utf-8")
    assert 'x-pesos="c.saldo"' not in html                      # la columna «Saldo hoy» sin condición
    assert 'x-pesos="c.sin_partida ? null : c.saldo"' in html
    assert 'x-pesos="antes.saldo"' not in html                  # el detalle del cuadro «Editar la cuenta»
    assert 'x-pesos="antes.sin_partida ? null : antes.saldo"' in html
    assert "Sin saldo inicial" in html and 'href="/cuentas?saldos=partida"' in html
    assert "sin fecha" not in html                              # ya no «$ 0 sin fecha»

    js = (APP_DIR / "static" / "js" / "configuracion.js").read_text(encoding="utf-8")
    assert "sin_partida: !!c.sin_partida" in js                 # el cuadro «Editar» lo sabe
    assert "sin_partida: !r.fecha_saldo_inicial" in js          # una cuenta nueva no tiene saldo inicial
