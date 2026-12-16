"""Terceros (punto 8).

- F04: /api/terceros/buscar dice cuanto debe cada cliente (pendiente, n_pendientes, dias_mas_antiguo), para que la caja
  lo muestre al fiar. Pendiente = credito vigente sin cobrar (cartera.PENDIENTE): ni anulados ni cobrados.
- F09: terceros.obtener_o_crear(..., tipo=) y el movimiento crea al beneficiario de un gasto como proveedor (o como
  diga tercero_tipo), nunca como cliente.
"""
from __future__ import annotations

import datetime as dt

import pytest

from app import db
from app.services import terceros
from app.util import ErrorValidacion

HOY = dt.date.today()


def _hace(dias: int) -> str:
    return (HOY - dt.timedelta(days=dias)).isoformat()


def _buscar(cliente, q, **extra) -> list[dict]:
    r = cliente.get("/api/terceros/buscar", params={"q": q, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _credito(admin, venta, cliente, valor, fecha, guia):
    r = venta(admin, guia=guia, valor=valor, fecha=fecha, es_credito=True, tercero_nombre=cliente, cuenta_id=None)
    assert r.status_code == 200, r.text
    return r.json()


def test_buscar_dice_cuanto_debe_el_cliente(admin, venta, cuentas):
    viejo = _credito(admin, venta, "José Pérez", 30000, _hace(20), "800000000001")
    _credito(admin, venta, "José Pérez", 12000, _hace(5), "800000000002")
    cobrado = _credito(admin, venta, "José Pérez", 7000, _hace(40), "800000000003")
    anulado = _credito(admin, venta, "José Pérez", 9000, _hace(60), "800000000004")
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [cobrado["id"]], "fecha": HOY.isoformat(),
                                                "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text
    assert admin.post(f"/api/movimientos/{anulado['id']}/anular", json={"motivo": "prueba"}).status_code == 200

    [jose] = _buscar(admin, "jose")                    # sin tildes ni mayusculas
    assert jose["id"] == viejo["tercero_id"] and jose["nombre"] == "José Pérez"
    assert jose["tipo"] == "cliente"
    assert jose["pendiente"] == 42000 and jose["n_pendientes"] == 2
    assert jose["dias_mas_antiguo"] == 20
    assert {"documento", "telefono"} <= set(jose)      # lo que ya devolvia sigue


def test_cliente_sin_deuda(admin, venta):
    credito = _credito(admin, venta, "Ana Gómez", 5000, _hace(3), "800000000005")
    assert admin.post(f"/api/movimientos/{credito['id']}/anular", json={"motivo": "prueba"}).status_code == 200
    [ana] = _buscar(admin, "GOMEZ")
    assert (ana["pendiente"], ana["n_pendientes"], ana["dias_mas_antiguo"]) == (0, 0, None)


def test_cajero_tambien_lo_ve(admin, cajero, venta, permisos):
    """Lo usa la caja al fiar: no depende de la casilla «cartera» (F15)."""
    _credito(admin, venta, "Oficina Abogados", 15000, _hace(2), "800000000006")
    permisos(cartera=False)
    [oficina] = _buscar(cajero, "abogados")
    assert oficina["pendiente"] == 15000 and oficina["dias_mas_antiguo"] == 2


def test_orden_y_textos_raros(admin, venta):
    for nombre, guia in (("Adriana Prueba", "800000000010"), ("Ana Luna", "800000000011"), ("Luna", "800000000012")):
        _credito(admin, venta, nombre, 1000, _hace(1), guia)
    assert _buscar(admin, "luna")[0]["nombre"] == "Luna"                        # el exacto primero
    nombres = [t["nombre"] for t in _buscar(admin, "ana")]
    assert nombres.index("Ana Luna") < nombres.index("Adriana Prueba")           # luego los que empiezan asi
    assert _buscar(admin, "%") == [] and _buscar(admin, "a") == []              # muy corto o comodin: nada
    assert _buscar(admin, "_%_") == []
    assert _buscar(admin, "x" * 5000) == []


def test_filtro_por_tipo(admin, cuentas):
    r = admin.post("/api/movimientos", json={"fecha": _hace(1), "tipo": "egreso", "valor": 20000,
                                             "cuenta_id": cuentas["efectivo"], "tercero_nombre": "Mensajero Ipiales",
                                             "descripcion": "pago envios"})
    assert r.status_code == 200, r.text
    [mensajero] = _buscar(admin, "ipiales")
    assert mensajero["tipo"] == "proveedor" and mensajero["pendiente"] == 0
    assert _buscar(admin, "ipiales", tipo="cliente") == []
    assert len(_buscar(admin, "ipiales", tipo="proveedor")) == 1
    r = admin.get("/api/terceros/buscar", params={"q": "ipiales", "tipo": "jefe"})
    assert r.status_code == 400 and "Tipo" in r.json()["detail"]


# ---------------------------------------------------------------------------------------------------------------------
# F09: el beneficiario de un gasto no es un cliente
# ---------------------------------------------------------------------------------------------------------------------
def _tipo_de(sql, tercero_id) -> str:
    return sql("SELECT tipo FROM terceros WHERE id = ?", (tercero_id,))[0]["tipo"]


def test_gasto_crea_proveedor_y_venta_crea_cliente(admin, cuentas, venta, sql):
    gasto = admin.post("/api/movimientos", json={"fecha": _hace(1), "tipo": "egreso", "valor": 8000,
                                                 "cuenta_id": cuentas["efectivo"], "tercero_nombre": "Don Carlos"})
    assert gasto.status_code == 200, gasto.text
    assert _tipo_de(sql, gasto.json()["tercero_id"]) == "proveedor"
    credito = _credito(admin, venta, "Cliente Nuevo", 4000, _hace(1), "800000000020")
    assert _tipo_de(sql, credito["tercero_id"]) == "cliente"


def test_gasto_con_tipo_elegido(admin, cuentas, sql):
    r = admin.post("/api/movimientos", json={"fecha": _hace(1), "tipo": "egreso", "valor": 8000,
                                             "cuenta_id": cuentas["efectivo"], "tercero_nombre": "Luisa Mensajera",
                                             "tercero_tipo": "empleado"})
    assert r.status_code == 200, r.text
    assert _tipo_de(sql, r.json()["tercero_id"]) == "empleado"
    r = admin.post("/api/movimientos", json={"fecha": _hace(1), "tipo": "egreso", "valor": 8000,
                                             "cuenta_id": cuentas["efectivo"], "tercero_nombre": "Otra Persona",
                                             "tercero_tipo": "jefe"})
    assert r.status_code == 400 and "Tipo" in r.json()["detail"]


def test_un_tercero_que_ya_existe_conserva_su_tipo(admin, cuentas, venta, sql):
    credito = _credito(admin, venta, "Papelería Central", 4000, _hace(2), "800000000021")
    r = admin.post("/api/movimientos", json={"fecha": _hace(1), "tipo": "egreso", "valor": 3000,
                                             "cuenta_id": cuentas["efectivo"], "tercero_nombre": "PAPELERIA CENTRAL"})
    assert r.status_code == 200, r.text
    assert r.json()["tercero_id"] == credito["tercero_id"]
    assert _tipo_de(sql, credito["tercero_id"]) == "cliente"


def test_obtener_o_crear_con_tipo(conn):
    with db.transaccion(conn):
        empleado = terceros.obtener_o_crear(conn, "Marta Ruiz", tipo="empleado")
        otro = terceros.obtener_o_crear(conn, "Marta Ruíz", tipo="proveedor")        # el mismo nombre sin tilde
        cliente = terceros.obtener_o_crear(conn, "Dra. Elena Paz")                    # por defecto, cliente
    assert otro == empleado
    tipos = dict(conn.execute("SELECT id, tipo FROM terceros").fetchall())
    assert tipos == {empleado: "empleado", cliente: "cliente"}
    with pytest.raises(ErrorValidacion):
        terceros.obtener_o_crear(conn, "Alguien", tipo="jefe")
    assert terceros.obtener_o_crear(conn, "   ", tipo="proveedor") is None


@pytest.mark.parametrize("tipo_movimiento, esperado", [("ingreso", "cliente"), ("egreso", "proveedor"),
                                                        ("transferencia", "otro")])
def test_tipo_para_movimiento(tipo_movimiento, esperado):
    assert terceros.tipo_para_movimiento(tipo_movimiento) == esperado
