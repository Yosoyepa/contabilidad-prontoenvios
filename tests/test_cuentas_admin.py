"""Bancos y Nequi: reglas de las cuentas en el servidor (CF3, SER-14).

POST /api/cuentas y PUT /api/cuentas/{id} (solo la administradora). Contrato para Configuración:
- F4 es la tecla de Crédito en la caja: ninguna cuenta la puede tener (400).
- Dos cuentas activas no pueden tener la misma tecla (400 con el nombre de la que la tiene).
- El nombre es obligatorio, de 60 caracteres como mucho, y único sin importar mayúsculas, tildes ni espacios (400).
- Desactivar una cuenta con saldo responde 409 {detail, mensaje, saldo, cuenta_id, nombre, requiere:
  "confirmar_saldo"}; reenviada con confirmar_saldo: true, se desactiva (y sigue en los saldos hasta quedar en cero).
- La cuenta de la caja no se desactiva ni deja de ser de efectivo (400).
- PUT parcial: lo que no se manda queda como estaba.
- Bitácora: crear, editar, activar, desactivar.
"""
from __future__ import annotations

import datetime as dt

from app.util import hoy_local

DIA = "2026-03-10"
MANANA = (dt.date.fromisoformat(hoy_local()) + dt.timedelta(days=1)).isoformat()


def _acciones(sql, cuenta_id) -> list[str]:
    return [b["accion"] for b in sql("SELECT accion FROM bitacora WHERE entidad = 'cuenta' AND entidad_id = ? "
                                     "ORDER BY id", (cuenta_id,))]


def test_crear_cuenta(admin, sql):
    r = admin.post("/api/cuentas", json={"nombre": "  Daviplata  ", "tipo": "digital", "atajo": "f6", "orden": 5})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["nombre"] == "Daviplata" and c["atajo"] == "F6" and c["activa"] == 1 and c["clave"] is None
    assert _acciones(sql, c["id"]) == ["crear"]
    s = next(x for x in admin.get("/api/cuentas/saldos").json() if x["id"] == c["id"])
    assert s["sin_partida"] is True and s["es_caja"] is False and s["saldo"] == 0


def test_f4_es_la_tecla_de_credito(admin, cuentas):
    r = admin.post("/api/cuentas", json={"nombre": "Daviplata", "tipo": "digital", "atajo": "F4"})
    assert r.status_code == 400
    assert r.json()["detail"] == "La tecla F4 es la de Crédito en la caja. Elija otra."
    r = admin.put(f"/api/cuentas/{cuentas['nequi1']}", json={"atajo": "f4"})
    assert r.status_code == 400 and "Crédito" in r.json()["detail"]


def test_tecla_repetida(admin, cuentas):
    r = admin.post("/api/cuentas", json={"nombre": "Daviplata", "tipo": "digital", "atajo": "F2"})
    assert r.status_code == 400
    assert r.json()["detail"] == "La tecla F2 ya es de «Nequi 1». Elija otra o quítesela a esa cuenta."
    # la misma cuenta conserva su tecla
    r = admin.put(f"/api/cuentas/{cuentas['nequi1']}", json={"nombre": "Nequi 1", "tipo": "digital", "atajo": "F2"})
    assert r.status_code == 200, r.text
    # una cuenta desactivada no ocupa su tecla, pero al volver a activarla se revisa
    assert admin.put(f"/api/cuentas/{cuentas['nequi2']}", json={"activa": False}).status_code == 200
    r = admin.post("/api/cuentas", json={"nombre": "Movii", "tipo": "digital", "atajo": "F3"})
    assert r.status_code == 200, r.text
    r = admin.put(f"/api/cuentas/{cuentas['nequi2']}", json={"activa": True})
    assert r.status_code == 400 and r.json()["detail"] == ("La tecla F3 ya es de «Movii». Elija otra o quítesela a "
                                                           "esa cuenta.")
    r = admin.put(f"/api/cuentas/{cuentas['nequi2']}", json={"activa": True, "atajo": None})
    assert r.status_code == 200 and r.json()["atajo"] is None and r.json()["activa"] == 1


def test_tipo_y_tecla_que_no_sirven(admin):
    assert admin.post("/api/cuentas", json={"nombre": "Otra", "tipo": "tarjeta"}).status_code == 400
    for atajo in ("F9", "Ctrl+A", "1"):
        r = admin.post("/api/cuentas", json={"nombre": "Otra", "tipo": "banco", "atajo": atajo})
        assert r.status_code == 400 and "F1" in r.json()["detail"], atajo


def test_nombre_obligatorio_y_unico(admin, cuentas):
    for nombre in ("", "   ", None):
        r = admin.post("/api/cuentas", json={"nombre": nombre, "tipo": "banco"})
        assert r.status_code == 400 and r.json()["detail"] == "Escriba el nombre de la cuenta.", nombre
    for nombre in ("nequi 1", "NEQUI   1", "Néqui 1"):
        r = admin.post("/api/cuentas", json={"nombre": nombre, "tipo": "digital"})
        assert r.status_code == 400, nombre
        assert r.json()["detail"] == "Ya hay una cuenta llamada «Nequi 1». Use otro nombre."
    r = admin.put(f"/api/cuentas/{cuentas['nequi2']}", json={"nombre": "Nequi 1"})
    assert r.status_code == 400 and "«Nequi 1»" in r.json()["detail"]
    r = admin.put(f"/api/cuentas/{cuentas['nequi1']}", json={"nombre": "NEQUI 1"})     # la misma cuenta, sí
    assert r.status_code == 200 and r.json()["nombre"] == "NEQUI 1"
    r = admin.post("/api/cuentas", json={"nombre": "x" * 61, "tipo": "banco"})
    assert r.status_code == 400 and "60" in r.json()["detail"]
    r = admin.put(f"/api/cuentas/{cuentas['banco']}", json={"nombre": ""})
    assert r.status_code == 400 and r.json()["detail"] == "Escriba el nombre de la cuenta."


def test_desactivar_con_saldo_pide_confirmacion(admin, cuentas, sql):
    n2 = cuentas["nequi2"]
    assert admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "ingreso", "valor": 6000,
                                                "cuenta_id": n2}).status_code == 200
    r = admin.put(f"/api/cuentas/{n2}", json={"activa": False})
    assert r.status_code == 409
    datos = r.json()
    assert datos["saldo"] == 6000 and datos["cuenta_id"] == n2 and datos["nombre"] == "Nequi 2"
    assert datos["requiere"] == "confirmar_saldo" and "$ 6.000" in datos["detail"] and datos["mensaje"]
    assert sql("SELECT activa FROM cuentas WHERE id = ?", (n2,))[0]["activa"] == 1
    r = admin.put(f"/api/cuentas/{n2}", json={"activa": False, "confirmar_saldo": True})
    assert r.status_code == 200 and r.json()["activa"] == 0
    assert _acciones(sql, n2)[-1] == "desactivar"
    r = admin.put(f"/api/cuentas/{n2}", json={"activa": True})
    assert r.status_code == 200 and r.json()["activa"] == 1
    assert _acciones(sql, n2)[-1] == "activar"


def test_la_cuenta_de_la_caja_no_se_desactiva_ni_cambia_de_tipo(admin, cuentas, sql):
    ef = cuentas["efectivo"]
    r = admin.put(f"/api/cuentas/{ef}", json={"activa": False, "confirmar_saldo": True})
    assert r.status_code == 400 and "caja" in r.json()["detail"]
    r = admin.put(f"/api/cuentas/{ef}", json={"tipo": "banco"})
    assert r.status_code == 400 and "efectivo" in r.json()["detail"]
    assert sql("SELECT activa, tipo FROM cuentas WHERE id = ?", (ef,))[0] == {"activa": 1, "tipo": "efectivo"}


def test_put_parcial_conserva_lo_demas(admin, cuentas, sql):
    n1 = cuentas["nequi1"]
    assert admin.post("/api/cuentas/saldos-iniciales", json={
        "fecha": "2026-03-01", "saldos": [{"cuenta_id": n1, "valor": 5000}]}).status_code == 200
    r = admin.put(f"/api/cuentas/{n1}", json={"nombre": "Nequi principal"})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["nombre"] == "Nequi principal" and c["tipo"] == "digital" and c["atajo"] == "F2"
    assert c["activa"] == 1 and c["orden"] == 2
    assert c["saldo_inicial"] == 5000 and c["fecha_saldo_inicial"] == "2026-03-01"
    linea = sql("SELECT accion, detalle FROM bitacora WHERE entidad = 'cuenta' AND entidad_id = ? "
                "ORDER BY id DESC LIMIT 1", (n1,))[0]
    assert linea["accion"] == "editar" and "Nequi principal" in linea["detalle"]
    r = admin.put(f"/api/cuentas/{n1}", json={"atajo": None})
    assert r.status_code == 200 and r.json()["atajo"] is None and r.json()["nombre"] == "Nequi principal"


def test_partida_desde_la_cuenta(admin, cuentas):
    """El saldo inicial que cambia Configuración respeta lo mismo que «Saldos iniciales»."""
    n1 = cuentas["nequi1"]
    r = admin.put(f"/api/cuentas/{n1}", json={"saldo_inicial": 1000, "fecha_saldo_inicial": MANANA})
    assert r.status_code == 400 and "posterior a hoy" in r.json()["detail"]
    r = admin.put(f"/api/cuentas/{n1}", json={"saldo_inicial": -5, "fecha_saldo_inicial": "2026-03-01"})
    assert r.status_code == 400 and "negativo" in r.json()["detail"]
    assert admin.post("/api/meses/2026/2/cerrar", json={}).status_code == 200
    r = admin.put(f"/api/cuentas/{n1}", json={"saldo_inicial": 1000, "fecha_saldo_inicial": "2026-02-10"})
    assert r.status_code == 423, r.text
    r = admin.put(f"/api/cuentas/{n1}", json={"saldo_inicial": 1000, "fecha_saldo_inicial": "2026-03-01"})
    assert r.status_code == 200 and r.json()["fecha_saldo_inicial"] == "2026-03-01"


def test_nombre_con_partida_en_un_mes_cerrado(admin, cuentas):
    """Renombrar una cuenta cuya partida quedó en un mes cerrado no toca la partida: se puede."""
    n1 = cuentas["nequi1"]
    assert admin.post("/api/cuentas/saldos-iniciales", json={
        "fecha": "2026-02-01", "saldos": [{"cuenta_id": n1, "valor": 5000}]}).status_code == 200
    assert admin.post("/api/meses/2026/2/cerrar", json={}).status_code == 200
    r = admin.put(f"/api/cuentas/{n1}", json={"nombre": "Nequi oficina", "tipo": "digital", "atajo": "F2",
                                              "activa": True, "orden": 2, "saldo_inicial": 5000,
                                              "fecha_saldo_inicial": "2026-02-01"})
    assert r.status_code == 200, r.text


def test_solo_la_administradora(cajero, cuentas):
    assert cajero.post("/api/cuentas", json={"nombre": "X", "tipo": "banco"}).status_code == 403
    assert cajero.put(f"/api/cuentas/{cuentas['banco']}", json={"nombre": "X"}).status_code == 403


def test_cuenta_que_no_existe(admin):
    r = admin.put("/api/cuentas/999999", json={"nombre": "X", "tipo": "banco"})
    assert r.status_code == 404 and r.json()["detail"] == "La cuenta no existe."
