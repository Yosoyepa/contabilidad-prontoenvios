"""Bancos y Nequi: verificar el saldo de Nequi o del banco (F11) y el aviso en Pendientes.

GET  /api/cuentas/{id}/verificaciones -> {cuenta (como en saldos, con `fuente`), verificaciones (las 12 últimas),
                                          desde_sugerido}
POST /api/cuentas/{id}/verificar {fecha, saldo_real, observaciones?, punto_partida?} -> {verificacion, cuenta}
Las dos son de la administradora. Verificar no cambia ningún movimiento; «punto de partida» pone el saldo real como
saldo inicial desde el día siguiente (bitácora saldo_punto_partida). Si la fecha es hoy, el día no ha terminado: el
saldo es el de ahora, el saldo inicial queda hoy (lo que tenía la cuenta al empezar el día, según lo ya registrado) y
lo que se registre después cuenta (QA1-administradora-01).
Pendiente «cuentas_sin_verificar»: Nequi o banco activos, con saldo inicial y en uso, que no se verifican hace más
de aviso_verificacion_dias (15; 0 = no avisar). Solo la administradora.
"""
from __future__ import annotations

import datetime as dt

from app.util import fecha_corta, hoy_local

HOY = hoy_local()
MANANA = (dt.date.fromisoformat(HOY) + dt.timedelta(days=1)).isoformat()


def _hace(dias: int) -> str:
    return (dt.date.fromisoformat(HOY) - dt.timedelta(days=dias)).isoformat()


def _partida(cliente, cuenta_id, fecha, valor):
    r = cliente.post("/api/cuentas/saldos-iniciales", json={"fecha": fecha, "saldos": [{"cuenta_id": cuenta_id,
                                                                                         "valor": valor}]})
    assert r.status_code == 200, r.text


def _mov(cliente, **campos):
    datos = {"fecha": "2026-03-10", "tipo": "ingreso", "valor": 10000, **campos}
    r = cliente.post("/api/movimientos", json=datos)
    assert r.status_code == 200, r.text
    return r.json()


def _verificar(cliente, cuenta_id, **datos):
    return cliente.post(f"/api/cuentas/{cuenta_id}/verificar", json=datos)


def _nequi1_con_movimientos(admin, cuentas):
    n1 = cuentas["nequi1"]
    _partida(admin, n1, "2026-03-01", 100000)
    _mov(admin, cuenta_id=n1, fecha="2026-03-05", valor=20000)
    _mov(admin, cuenta_id=n1, fecha="2026-03-12", valor=7000)        # despues del dia que se verifica
    return n1


def test_verificar_un_saldo_que_coincide(admin, cuentas, sql):
    n1 = _nequi1_con_movimientos(admin, cuentas)
    r = _verificar(admin, n1, fecha="2026-03-10", saldo_real=120000)
    assert r.status_code == 200, r.text
    v, cuenta = r.json()["verificacion"], r.json()["cuenta"]
    assert v["fecha"] == "2026-03-10" and v["saldo_programa"] == 120000 and v["saldo_real"] == 120000
    assert v["diferencia"] == 0 and v["coincide"] is True and v["punto_partida"] is False
    assert v["usuario"] == "Administradora" and v["observaciones"] is None
    assert cuenta["ultima_verificacion"]["id"] == v["id"] and cuenta["saldo"] == 127000
    assert cuenta["fecha_saldo_inicial"] == "2026-03-01"                        # la partida no cambia
    linea = sql("SELECT entidad, entidad_id, detalle FROM bitacora WHERE accion = 'verificar_saldo'")
    assert len(linea) == 1 and linea[0]["entidad"] == "cuenta" and linea[0]["entidad_id"] == n1
    assert "coincide" in linea[0]["detalle"] and "10/03/2026" in linea[0]["detalle"]


def test_verificar_con_diferencia(admin, cuentas):
    n1 = _nequi1_con_movimientos(admin, cuentas)
    r = _verificar(admin, n1, fecha="2026-03-10", saldo_real=118500, observaciones="  Falta un 4x1000  ")
    assert r.status_code == 200, r.text
    v = r.json()["verificacion"]
    assert v["diferencia"] == -1500 and v["coincide"] is False and v["observaciones"] == "Falta un 4x1000"
    lista = admin.get(f"/api/cuentas/{n1}/verificaciones").json()
    assert lista["cuenta"]["fuente"] == "Nequi" and lista["cuenta"]["id"] == n1
    assert lista["verificaciones"][0]["id"] == v["id"] and lista["desde_sugerido"] == "2026-03-11"
    ultima = next(c for c in admin.get("/api/cuentas/saldos").json() if c["id"] == n1)["ultima_verificacion"]
    assert ultima["diferencia"] == -1500 and ultima["fecha"] == "2026-03-10"
    assert ultima["dias"] == (dt.date.fromisoformat(HOY) - dt.date(2026, 3, 10)).days
    # la fuente del banco
    assert admin.get(f"/api/cuentas/{cuentas['banco']}/verificaciones").json()["cuenta"]["fuente"] == "el banco"


def test_tomar_el_saldo_como_punto_de_partida(admin, cuentas, sql):
    n1 = _nequi1_con_movimientos(admin, cuentas)
    n_movs = len(sql("SELECT id FROM movimientos"))
    r = _verificar(admin, n1, fecha="2026-03-10", saldo_real=118500, punto_partida=True)
    assert r.status_code == 200, r.text
    v, cuenta = r.json()["verificacion"], r.json()["cuenta"]
    assert v["punto_partida"] is True and v["diferencia"] == -1500 and v["saldo_programa"] == 120000
    assert cuenta["saldo_inicial"] == 118500 and cuenta["fecha_saldo_inicial"] == "2026-03-11"
    assert cuenta["saldo"] == 125500                                            # 118.500 + lo del 12 de marzo
    assert len(sql("SELECT id FROM movimientos")) == n_movs                     # sin movimientos nuevos
    acciones = [b["accion"] for b in sql("SELECT accion FROM bitacora WHERE entidad = 'cuenta' AND entidad_id = ? "
                                         "ORDER BY id", (n1,))]
    assert acciones[-2:] == ["verificar_saldo", "saldo_punto_partida"]
    detalle = sql("SELECT detalle FROM bitacora WHERE accion = 'saldo_punto_partida'")[0]["detalle"]
    assert "$ 118.500" in detalle and "11/03/2026" in detalle and "$ 100.000" in detalle


def test_cuenta_sin_partida_empieza_con_la_verificacion(admin, cuentas, sql):
    """Sin saldo inicial el programa no conoce el saldo: no hay con qué comparar. Lo registrado contado desde cero
    no es un saldo, así que la verificación no guarda una «diferencia» con eso (Inicio y la lista la mostrarían como
    un descuadre que no hubo): queda como punto de partida, con el saldo real como el del programa."""
    n2 = cuentas["nequi2"]
    _mov(admin, cuenta_id=n2, fecha="2026-03-05", valor=3000)
    r = _verificar(admin, n2, fecha="2026-03-10", saldo_real=5000)
    assert r.status_code == 400 and "saldo inicial" in r.json()["detail"]
    r = _verificar(admin, n2, fecha="2026-03-10", saldo_real=5000, punto_partida=True, observaciones="Primera vez")
    assert r.status_code == 200, r.text
    cuenta, v = r.json()["cuenta"], r.json()["verificacion"]
    assert cuenta["sin_partida"] is False and cuenta["saldo"] == 5000 and cuenta["fecha_saldo_inicial"] == "2026-03-11"
    assert v["saldo_real"] == 5000 and v["saldo_programa"] == 5000 and v["diferencia"] == 0
    assert v["coincide"] is True and v["punto_partida"] is True
    assert cuenta["ultima_verificacion"]["id"] == v["id"] and cuenta["ultima_verificacion"]["coincide"] is True
    detalle = sql("SELECT detalle FROM bitacora WHERE accion = 'verificar_saldo'")[0]["detalle"]
    assert detalle == "Nequi 2 al 10/03/2026: según Nequi $ 5.000; sin saldo inicial, no había con qué comparar. " \
                      "Primera vez", detalle
    assert "$ 3.000" not in detalle


def test_antes_de_la_partida_no_se_verifica(admin, cuentas):
    n1 = cuentas["nequi1"]
    _partida(admin, n1, "2026-03-01", 100000)
    r = _verificar(admin, n1, fecha="2026-02-20", saldo_real=1)
    assert r.status_code == 400 and "saldo inicial" in r.json()["detail"]
    r = _verificar(admin, n1, fecha="2026-02-28", saldo_real=100000)           # al terminar el día anterior: sí
    assert r.status_code == 200 and r.json()["verificacion"]["coincide"] is True


def test_datos_que_no_sirven(admin, cajero, cuentas, sql):
    n1 = cuentas["nequi1"]
    _partida(admin, n1, "2026-03-01", 100000)
    casos = [
        ({"fecha": MANANA, "saldo_real": 1}, "posterior a hoy"),
        ({"fecha": "2026-03-10"}, "Escriba el saldo"),
        ({"fecha": "2026-03-10", "saldo_real": -5}, "negativo"),
        ({"fecha": "2026-03-10", "saldo_real": 10 ** 13}, "demasiado grande"),
        ({"fecha": "2026-03-10", "saldo_real": 1, "observaciones": "x" * 501}, "500"),
        ({"fecha": "2026-02-30", "saldo_real": 1}, "no existe"),
        ({"saldo_real": 1}, "fecha"),
    ]
    for datos, frase in casos:
        r = _verificar(admin, n1, **datos)
        assert r.status_code == 400, (datos, r.text)
        assert frase in r.json()["detail"], (datos, r.json()["detail"])
    assert _verificar(admin, 999999, fecha="2026-03-10", saldo_real=1).status_code == 404
    assert admin.get("/api/cuentas/999999/verificaciones").status_code == 404
    assert _verificar(cajero, n1, fecha="2026-03-10", saldo_real=1).status_code == 403
    assert cajero.get(f"/api/cuentas/{n1}/verificaciones").status_code == 403
    assert sql("SELECT COUNT(*) AS n FROM verificaciones_saldo")[0]["n"] == 0


def test_mes_cerrado(admin, cuentas):
    """Verificar un día de un mes cerrado se puede (no cambia nada del mes); tomarlo como punto de partida, no."""
    n1 = cuentas["nequi1"]
    _partida(admin, n1, "2026-02-01", 1000)
    assert admin.post("/api/meses/2026/2/cerrar", json={}).status_code == 200
    assert _verificar(admin, n1, fecha="2026-02-27", saldo_real=1000).status_code == 200
    r = _verificar(admin, n1, fecha="2026-02-26", saldo_real=1000, punto_partida=True)
    assert r.status_code == 423, r.text
    r = _verificar(admin, n1, fecha="2026-02-28", saldo_real=1200, punto_partida=True)     # partida el 1 de marzo
    assert r.status_code == 200 and r.json()["cuenta"]["fecha_saldo_inicial"] == "2026-03-01"


# ---------------------------------------------------------------------------------------------------------------------
# QA1-administradora-01: verificar hoy (el día no ha terminado) y tomarlo como punto de partida
# ---------------------------------------------------------------------------------------------------------------------
def test_verificar_hoy_como_punto_de_partida_cuenta_lo_que_se_registra_despues(admin, cuentas, sql):
    """El cuadro propone hoy. El saldo inicial quedaba para mañana: lo que se registraba después con la fecha de hoy
    (un traslado, una venta de la caja) no contaba para el saldo ni salía en el extracto, y el dinero aparecía en la
    otra cuenta sin salir de ninguna. El saldo de hoy es el de ahora: el saldo inicial queda hoy, con lo que tenía la
    cuenta al empezar el día según lo ya registrado, y lo que se registre después cuenta."""
    n1, banco = cuentas["nequi1"], cuentas["banco"]
    _mov(admin, cuenta_id=n1, fecha=_hace(2), valor=15000)            # antes de hoy: deja de contar
    _mov(admin, cuenta_id=n1, fecha=HOY, valor=20000)                 # hoy, antes de verificar: ya está en Nequi
    r = _verificar(admin, n1, fecha=HOY, saldo_real=500000, punto_partida=True)
    assert r.status_code == 200, r.text
    cuenta, v = r.json()["cuenta"], r.json()["verificacion"]
    assert v["fecha"] == HOY and v["saldo_real"] == 500000 and v["punto_partida"] is True and v["diferencia"] == 0
    assert cuenta["fecha_saldo_inicial"] == HOY and cuenta["saldo_inicial"] == 480000 and cuenta["saldo"] == 500000
    # después, el mismo día: un traslado al banco y una venta de la caja cobrada por Nequi 1
    _mov(admin, tipo="transferencia", cuenta_id=n1, cuenta_destino_id=banco, fecha=HOY, valor=200000)
    _mov(admin, cuenta_id=n1, fecha=HOY, valor=30000, guia="700099998888")
    saldos = {c["id"]: c for c in admin.get("/api/cuentas/saldos").json()}
    assert saldos[n1]["saldo"] == 330000
    e = admin.get(f"/api/cuentas/{n1}/extracto", params={"desde": _hace(3), "hasta": HOY}).json()
    assert e["partida"] == HOY and e["saldo_inicial"] == 480000 and e["saldo_final"] == 330000
    assert [f["efecto"] for f in e["filas"]] == [20000, -200000, 30000] and e["n_antes_de_partida"] == 1
    detalle = sql("SELECT detalle FROM bitacora WHERE accion = 'saldo_punto_partida'")[0]["detalle"]
    assert f"saldo inicial $ 480.000 desde el {fecha_corta(HOY)}" in detalle, detalle
    assert "según Nequi $ 500.000, menos $ 20.000 de lo registrado ese día" in detalle, detalle


def test_verificar_hoy_con_saldo_inicial_y_diferencia(admin, cuentas):
    """Con saldo inicial, la comparación es la de siempre (lo registrado hasta ahora); el nuevo saldo inicial queda
    hoy y lo que se registre después cuenta."""
    n1 = cuentas["nequi1"]
    _partida(admin, n1, _hace(10), 100000)
    _mov(admin, cuenta_id=n1, fecha=_hace(5), valor=20000)
    _mov(admin, cuenta_id=n1, fecha=HOY, tipo="egreso", valor=5000, descripcion="Papelería")
    r = _verificar(admin, n1, fecha=HOY, saldo_real=110000, punto_partida=True)
    assert r.status_code == 200, r.text
    v, cuenta = r.json()["verificacion"], r.json()["cuenta"]
    assert v["saldo_programa"] == 115000 and v["diferencia"] == -5000
    assert cuenta["fecha_saldo_inicial"] == HOY and cuenta["saldo_inicial"] == 115000 and cuenta["saldo"] == 110000
    _mov(admin, cuenta_id=n1, fecha=HOY, valor=7000)
    assert next(c for c in admin.get("/api/cuentas/saldos").json() if c["id"] == n1)["saldo"] == 117000
    # sin el punto de partida, verificar hoy no cambia el saldo inicial
    assert _verificar(admin, n1, fecha=HOY, saldo_real=117000).json()["cuenta"]["saldo_inicial"] == 115000


def test_verificar_hoy_con_menos_de_lo_que_entro_hoy(admin, cuentas, sql):
    """Si con lo registrado hoy la cuenta hubiera empezado el día en negativo, a lo de hoy le falta una salida o le
    sobra una entrada: se dice y no se guarda nada."""
    n1 = cuentas["nequi1"]
    _mov(admin, cuenta_id=n1, fecha=HOY, valor=20000)
    r = _verificar(admin, n1, fecha=HOY, saldo_real=5000, punto_partida=True)
    assert r.status_code == 400, r.text
    assert "habría empezado el día en − $ 15.000" in r.json()["detail"] and "movimientos de hoy" in r.json()["detail"]
    assert sql("SELECT COUNT(*) AS n FROM verificaciones_saldo")[0]["n"] == 0
    assert sql("SELECT fecha_saldo_inicial FROM cuentas WHERE id = ?", (n1,))[0]["fecha_saldo_inicial"] is None
    assert _verificar(admin, n1, fecha=HOY, saldo_real=20000, punto_partida=True).status_code == 200    # empieza en 0


def test_desde_sugerido_no_pasa_de_hoy(admin, cuentas):
    """La lista del cuadro va desde el día siguiente a la última verificación; si esa fue hoy, desde hoy."""
    n1 = cuentas["nequi1"]
    _partida(admin, n1, _hace(3), 1000)
    assert _verificar(admin, n1, fecha=HOY, saldo_real=1000).status_code == 200
    assert admin.get(f"/api/cuentas/{n1}/verificaciones").json()["desde_sugerido"] == HOY


def test_lista_de_verificaciones(admin, cuentas):
    n1 = cuentas["nequi1"]
    _partida(admin, n1, "2026-03-01", 0)
    for dia in range(1, 16):
        assert _verificar(admin, n1, fecha=f"2026-03-{dia:02d}", saldo_real=0).status_code == 200
    lista = admin.get(f"/api/cuentas/{n1}/verificaciones").json()
    assert len(lista["verificaciones"]) == 12 and lista["verificaciones"][0]["fecha"] == "2026-03-15"
    assert lista["desde_sugerido"] == "2026-03-16"
    sin = admin.get(f"/api/cuentas/{cuentas['nequi2']}/verificaciones").json()
    assert sin["verificaciones"] == [] and sin["desde_sugerido"] is None


# ---------------------------------------------------------------------------------------------------------------------
# Pendientes
# ---------------------------------------------------------------------------------------------------------------------
def _avisos(cliente) -> dict[str, dict]:
    return {i["clave"]: i for i in cliente.get("/api/pendientes").json()["items"]
            if i["clave"].startswith("cuentas_sin_verificar")}


def test_aviso_de_cuentas_sin_verificar(admin, cajero, cuentas):
    n1, banco = cuentas["nequi1"], cuentas["banco"]
    _partida(admin, n1, _hace(20), 1000)
    _partida(admin, banco, _hace(40), 1000)                    # sin movimientos: no está en uso, no se pide
    _mov(admin, cuenta_id=n1, fecha=_hace(3), valor=500)
    _mov(admin, cuenta_id=cuentas["nequi2"], fecha=_hace(3), valor=500)        # sin partida: no se pide
    avisos = _avisos(admin)
    assert list(avisos) == [f"cuentas_sin_verificar:{n1}"]
    aviso = avisos[f"cuentas_sin_verificar:{n1}"]
    assert aviso["titulo"] == "Verificar el saldo de Nequi 1" and aviso["nivel"] == "baja"
    assert aviso["detalle"].startswith("Nequi 1 no se ha verificado desde el saldo inicial")
    assert "hace 20 días" in aviso["detalle"] and aviso["cantidad"] == 20
    assert aviso["enlace"] == f"/cuentas?verificar={n1}" and aviso["texto_enlace"] == "Verificar"
    assert _avisos(cajero) == {}
    # verificada hace 16 días: se pide; hace 15, no
    assert _verificar(admin, n1, fecha=_hace(16), saldo_real=1000).status_code == 200
    assert _avisos(admin)[f"cuentas_sin_verificar:{n1}"]["detalle"] == "Nequi 1 no se verifica hace 16 días."
    assert _verificar(admin, n1, fecha=_hace(15), saldo_real=1000).status_code == 200
    assert _avisos(admin) == {}


def test_aviso_apagado_o_con_otro_plazo(admin, cuentas):
    n1 = cuentas["nequi1"]
    _partida(admin, n1, _hace(20), 1000)
    _mov(admin, cuenta_id=n1, fecha=_hace(3), valor=500)
    assert admin.put("/api/config", json={"aviso_verificacion_dias": "0"}).status_code == 200
    assert _avisos(admin) == {}
    assert admin.put("/api/config", json={"aviso_verificacion_dias": "25"}).status_code == 200
    assert _avisos(admin) == {}
    assert admin.put("/api/config", json={"aviso_verificacion_dias": "19"}).status_code == 200
    assert list(_avisos(admin)) == [f"cuentas_sin_verificar:{n1}"]
