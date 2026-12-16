"""Bancos y Nequi: saldos de las cuentas (F06, SER-05, REN-05) y saldo antes de la partida.

GET /api/cuentas/saldos[?fecha] -> la lista de siempre (todas las columnas de la cuenta y `saldo`) con claves nuevas:
sin_partida, inactiva, es_caja, segun_ultimo_cuadre {fecha, valor, saldo_programa, diferencia, coincide} (solo la
cuenta de la caja) y ultima_verificacion. Las cuentas desactivadas con saldo distinto de cero siguen en la lista.
GET /api/cuentas/saldos-de-partida?fecha= y POST /api/cuentas/{id}/ajustar-al-cuadre son de la administradora.
"""
from __future__ import annotations

import datetime as dt

import pytest

from app.util import hoy_local

DIA = "2026-03-10"
HOY = hoy_local()
MANANA = (dt.date.fromisoformat(HOY) + dt.timedelta(days=1)).isoformat()


def _saldos(cliente, **params) -> dict[str, dict]:
    r = cliente.get("/api/cuentas/saldos", params=params)
    assert r.status_code == 200, r.text
    return {c["clave"] or c["nombre"]: c for c in r.json()}


def _partida(cliente, fecha, **valores):
    """valores: {clave: valor} con las claves de fabrica (efectivo, nequi1...)."""
    ids = {c["clave"]: c["id"] for c in cliente.get("/api/cuentas").json()}
    r = cliente.post("/api/cuentas/saldos-iniciales",
                     json={"fecha": fecha, "saldos": [{"cuenta_id": ids[k], "valor": v} for k, v in valores.items()]})
    assert r.status_code == 200, r.text


def _mov(cliente, **campos):
    datos = {"fecha": DIA, "tipo": "ingreso", "valor": 10000, **campos}
    r = cliente.post("/api/movimientos", json=datos)
    assert r.status_code == 200, r.text
    return r.json()


def _cierre(sql, fecha, queda, cerrado=1):
    sql("INSERT INTO cierres(fecha, base_inicial, conteo, efectivo_contado, efectivo_esperado, diferencia, "
        "entrega_cierre, queda_en_caja, cerrado) VALUES (?, 0, '{}', ?, ?, 0, 0, ?, ?)",
        (fecha, queda, queda, queda, cerrado))


# ---------------------------------------------------------------------------------------------------------------------
# Forma de la respuesta
# ---------------------------------------------------------------------------------------------------------------------
def test_conserva_la_forma_y_agrega_las_claves_nuevas(admin, cuentas):
    lista = admin.get("/api/cuentas/saldos").json()
    assert [c["clave"] for c in lista] == ["efectivo", "nequi1", "nequi2", "banco"]
    for c in lista:
        for clave in ("id", "nombre", "tipo", "clave", "atajo", "activa", "orden", "saldo_inicial",
                      "fecha_saldo_inicial", "saldo", "sin_partida", "inactiva", "es_caja", "segun_ultimo_cuadre",
                      "ultima_verificacion", "fuente"):
            assert clave in c, clave
        assert c["saldo"] == 0 and c["sin_partida"] is True and c["inactiva"] is False
        assert c["ultima_verificacion"] is None and c["segun_ultimo_cuadre"] is None
    assert [c["es_caja"] for c in lista] == [True, False, False, False]
    # contra qué se verifica el saldo (la pantalla lo nombra: «Nequi tenía $ 1.500 menos»)
    assert [c["fuente"] for c in lista] == ["el conteo", "Nequi", "Nequi", "el banco"]


def test_sin_partida_se_quita_al_poner_el_saldo_de_partida(admin, cuentas):
    _partida(admin, "2026-03-01", efectivo=50000)
    s = _saldos(admin)
    assert s["efectivo"]["sin_partida"] is False and s["efectivo"]["saldo"] == 50000
    assert s["nequi1"]["sin_partida"] is True


def test_el_tablero_de_inicio_recibe_lo_mismo(admin, cuentas):
    _partida(admin, "2026-03-01", efectivo=50000)
    tablero = admin.get("/api/tablero").json()["saldos"]
    efectivo = next(c for c in tablero if c["clave"] == "efectivo")
    assert efectivo["saldo"] == 50000 and efectivo["sin_partida"] is False


# ---------------------------------------------------------------------------------------------------------------------
# REN-05: cuentas desactivadas
# ---------------------------------------------------------------------------------------------------------------------
def test_cuenta_desactivada_con_saldo_sigue_en_los_saldos(admin, cuentas):
    _mov(admin, cuenta_id=cuentas["nequi2"], valor=6000)
    r = admin.put(f"/api/cuentas/{cuentas['nequi2']}", json={"nombre": "Nequi 2", "tipo": "digital", "activa": False,
                                                            "confirmar_saldo": True})
    assert r.status_code == 200, r.text
    lista = admin.get("/api/cuentas/saldos").json()
    nequi2 = next(c for c in lista if c["id"] == cuentas["nequi2"])
    assert nequi2["inactiva"] is True and nequi2["saldo"] == 6000 and nequi2["activa"] == 0
    assert lista[-1]["id"] == cuentas["nequi2"]                 # las desactivadas van al final


def test_cuenta_desactivada_sin_saldo_no_aparece(admin, cuentas):
    r = admin.put(f"/api/cuentas/{cuentas['banco']}", json={"nombre": "Banco Caja Social", "tipo": "banco",
                                                           "activa": False})
    assert r.status_code == 200, r.text
    assert cuentas["banco"] not in {c["id"] for c in admin.get("/api/cuentas/saldos").json()}


# ---------------------------------------------------------------------------------------------------------------------
# Antes del saldo inicial el saldo no se conoce
# ---------------------------------------------------------------------------------------------------------------------
def test_saldo_antes_de_la_partida_no_se_conoce(admin, cuentas):
    _mov(admin, cuenta_id=cuentas["efectivo"], fecha="2026-02-20", valor=7000)        # antes: no cuenta
    _mov(admin, cuenta_id=cuentas["efectivo"], fecha="2026-03-05", valor=12000)
    _partida(admin, "2026-03-01", efectivo=50000)
    assert _saldos(admin, fecha="2026-02-15")["efectivo"]["saldo"] is None
    assert _saldos(admin, fecha="2026-02-28")["efectivo"]["saldo"] == 50000    # al terminar el día anterior
    assert _saldos(admin, fecha="2026-03-04")["efectivo"]["saldo"] == 50000
    assert _saldos(admin, fecha="2026-03-05")["efectivo"]["saldo"] == 62000
    assert _saldos(admin)["efectivo"]["saldo"] == 62000


# ---------------------------------------------------------------------------------------------------------------------
# SER-05: según el último cuadre
# ---------------------------------------------------------------------------------------------------------------------
def test_segun_ultimo_cuadre_solo_en_la_caja(admin, cuentas, sql):
    _cierre(sql, "2026-03-09", 40000)
    _cierre(sql, "2026-03-10", 50000)
    _cierre(sql, "2026-03-11", None)                     # importado: sin lo que quedó
    _cierre(sql, "2026-03-12", 99000, cerrado=0)         # reabierto: no cuenta
    s = _saldos(admin)
    cuadre = s["efectivo"]["segun_ultimo_cuadre"]
    assert cuadre["fecha"] == "2026-03-10" and cuadre["valor"] == 50000
    assert cuadre["saldo_programa"] == 0 and cuadre["diferencia"] == 50000 and cuadre["coincide"] is False
    assert all(s[k]["segun_ultimo_cuadre"] is None for k in ("nequi1", "nequi2", "banco"))
    # con fecha: el último cuadre hasta ese día
    assert _saldos(admin, fecha="2026-03-09")["efectivo"]["segun_ultimo_cuadre"]["valor"] == 40000


def test_cuadre_que_coincide_con_el_programa(admin, cuentas, sql):
    _partida(admin, "2026-03-01", efectivo=30000)
    _mov(admin, cuenta_id=cuentas["efectivo"], fecha="2026-03-10", valor=20000)
    _cierre(sql, "2026-03-10", 50000)
    cuadre = _saldos(admin)["efectivo"]["segun_ultimo_cuadre"]
    assert cuadre["saldo_programa"] == 50000 and cuadre["diferencia"] == 0 and cuadre["coincide"] is True


def test_ajustar_al_ultimo_cuadre(admin, cuentas, sql):
    _mov(admin, cuenta_id=cuentas["efectivo"], fecha="2026-03-10", valor=999000)     # historia que no cuadra
    _mov(admin, cuenta_id=cuentas["efectivo"], fecha="2026-03-11", valor=5000)       # despues del cierre: cuenta
    _cierre(sql, "2026-03-10", 50000)
    n_movs = len(sql("SELECT id FROM movimientos"))
    r = admin.post(f"/api/cuentas/{cuentas['efectivo']}/ajustar-al-cuadre", json={"fecha": "2026-03-10"})
    assert r.status_code == 200, r.text
    cuenta = r.json()
    assert cuenta["saldo_inicial"] == 50000 and cuenta["fecha_saldo_inicial"] == "2026-03-11"
    assert cuenta["saldo"] == 55000 and cuenta["segun_ultimo_cuadre"]["coincide"] is True
    assert len(sql("SELECT id FROM movimientos")) == n_movs                          # sin movimientos nuevos
    linea = sql("SELECT usuario_id, entidad, entidad_id, detalle FROM bitacora WHERE accion = 'ajustar_saldo_cuadre'")
    assert len(linea) == 1 and linea[0]["entidad"] == "cuenta" and linea[0]["entidad_id"] == cuentas["efectivo"]
    assert "$ 50.000" in linea[0]["detalle"] and "10/03/2026" in linea[0]["detalle"] and linea[0]["usuario_id"]


def test_ajustar_al_cuadre_de_hoy_deja_la_partida_manana(admin, cuentas, sql):
    _cierre(sql, HOY, 70000)
    r = admin.post(f"/api/cuentas/{cuentas['efectivo']}/ajustar-al-cuadre", json={"fecha": HOY})
    assert r.status_code == 200, r.text
    assert r.json()["fecha_saldo_inicial"] == MANANA and r.json()["saldo"] == 70000


def test_ajustar_al_cuadre_errores(admin, cajero, cuentas, sql):
    efectivo = cuentas["efectivo"]
    r = admin.post(f"/api/cuentas/{efectivo}/ajustar-al-cuadre", json={})
    assert r.status_code == 400 and "No hay un cuadre" in r.json()["detail"]
    _cierre(sql, "2026-03-10", 50000)
    _cierre(sql, "2026-03-12", 60000)
    r = admin.post(f"/api/cuentas/{efectivo}/ajustar-al-cuadre", json={"fecha": "2026-03-10"})
    assert r.status_code == 409 and "más reciente" in r.json()["detail"]
    assert r.json()["fecha"] == "2026-03-12" and r.json()["valor"] == 60000
    r = admin.post(f"/api/cuentas/{cuentas['nequi1']}/ajustar-al-cuadre", json={})
    assert r.status_code == 400 and "caja" in r.json()["detail"]
    assert admin.post("/api/cuentas/999999/ajustar-al-cuadre", json={}).status_code == 404
    assert cajero.post(f"/api/cuentas/{efectivo}/ajustar-al-cuadre", json={}).status_code == 403
    assert sql("SELECT fecha_saldo_inicial FROM cuentas WHERE id = ?", (efectivo,))[0]["fecha_saldo_inicial"] is None


def test_ajustar_al_cuadre_respeta_el_mes_cerrado(admin, cuentas, sql):
    _cierre(sql, "2026-02-27", 50000)
    assert admin.post("/api/meses/2026/2/cerrar", json={}).status_code == 200
    r = admin.post(f"/api/cuentas/{cuentas['efectivo']}/ajustar-al-cuadre", json={"fecha": "2026-02-27"})
    assert r.status_code == 423, r.text
    assert sql("SELECT fecha_saldo_inicial FROM cuentas WHERE id = ?",
               (cuentas["efectivo"],))[0]["fecha_saldo_inicial"] is None


# ---------------------------------------------------------------------------------------------------------------------
# F06: «Saldos iniciales»
# ---------------------------------------------------------------------------------------------------------------------
def test_propuestas_de_los_saldos_de_partida(admin, cuentas, sql):
    _cierre(sql, "2026-03-09", 45000)
    _cierre(sql, "2026-03-10", 50000)
    _partida(admin, "2026-03-01", nequi1=100000)
    _mov(admin, cuenta_id=cuentas["nequi1"], fecha="2026-03-05", valor=3000)
    _mov(admin, cuenta_id=cuentas["nequi1"], fecha="2026-03-10", valor=900)          # ese día: no va en la propuesta
    r = admin.get("/api/cuentas/saldos-de-partida", params={"fecha": "2026-03-10"})
    assert r.status_code == 200, r.text
    datos = r.json()
    assert datos["fecha"] == "2026-03-10"
    por_clave = {c["clave"]: c for c in datos["cuentas"]}
    assert list(por_clave) == ["efectivo", "nequi1", "nequi2", "banco"]
    efectivo = por_clave["efectivo"]
    assert efectivo["es_caja"] is True and efectivo["propuesta"] == 45000 and efectivo["origen"] == "cuadre"
    assert efectivo["cuadre"] == {"fecha": "2026-03-09", "valor": 45000}           # el último ANTES de ese día
    assert por_clave["nequi1"]["propuesta"] == 103000 and por_clave["nequi1"]["origen"] == "programa"
    assert por_clave["nequi1"]["sin_partida"] is False
    assert por_clave["nequi2"]["propuesta"] is None and por_clave["nequi2"]["sin_partida"] is True
    # sin fecha: hoy
    assert admin.get("/api/cuentas/saldos-de-partida").json()["fecha"] == HOY


def test_saldos_de_partida_solo_la_administradora_y_fecha_valida(admin, cajero, cuentas):
    assert cajero.get("/api/cuentas/saldos-de-partida").status_code == 403
    r = admin.get("/api/cuentas/saldos-de-partida", params={"fecha": MANANA})
    assert r.status_code == 400 and "posterior a hoy" in r.json()["detail"]
    assert admin.get("/api/cuentas/saldos-de-partida", params={"fecha": "2026-02-30"}).status_code == 400


def test_saldos_iniciales_respeta_el_mes_cerrado(admin, cuentas):
    assert admin.post("/api/meses/2026/2/cerrar", json={}).status_code == 200
    r = admin.post("/api/cuentas/saldos-iniciales",
                   json={"fecha": "2026-02-10", "saldos": [{"cuenta_id": cuentas["efectivo"], "valor": 1000}]})
    assert r.status_code == 423, r.text
    assert admin.post("/api/cuentas/saldos-iniciales", json={
        "fecha": "2026-03-01", "saldos": [{"cuenta_id": cuentas["efectivo"], "valor": 1000}]}).status_code == 200


@pytest.mark.parametrize("ruta", ["/api/cuentas/saldos", "/api/cuentas/saldos?fecha=2026-03-10"])
def test_saldos_con_el_cajero(cajero, cuentas, permisos, ruta):
    assert cajero.get(ruta).status_code == 200
    permisos(bancos=False)
    assert cajero.get(ruta).status_code == 403
