"""Cartera (F04) en los servicios: resumen con antigüedad y vencidos, créditos sin cliente aparte (REN-06), detalle de
un cliente, estado de cuenta, recibo, recordatorio y cobro (token del envío, fecha, mes cerrado).

Las cuentas de días usan una fecha fija (HOY = 10 de marzo de 2026), no el reloj del computador.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app import db
from app.services import cartera, periodos, terceros
from app.services import movimientos as mv
from app.services.categorizar import Categorizador
from app.util import ErrorValidacion

HOY = "2026-03-10"


def _cliente(conn, nombre: str, **datos) -> int:
    tid = terceros.obtener_o_crear(conn, nombre)
    if datos:
        conn.execute(f"UPDATE terceros SET {', '.join(f'{k} = ?' for k in datos)} WHERE id = ?",
                     (*datos.values(), tid))
    return tid


def _credito(conn, fecha: str, valor: int, tercero_id=None, guia=None, **extra) -> int:
    return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, es_credito=True, tercero_id=tercero_id, guia=guia,
                    categoria_id=Categorizador(conn).id_por_clave("envios"), **extra)


def _efectivo(conn) -> int:
    return mv.cuentas_por_clave(conn)["efectivo"]


@pytest.fixture
def d(conn):
    """Ana debe cuatro créditos de distintas edades, Beto uno de ayer; dos sin cliente. Un crédito anulado y uno ya
    cobrado no cuentan."""
    with db.transaccion(conn):
        ana = _cliente(conn, "Ana Gómez", telefono="3001234567", documento="27111222")
        beto = _cliente(conn, "Beto Ruiz")
        x = SimpleNamespace(ana=ana, beto=beto)
        x.a5 = _credito(conn, "2026-03-05", 10000, ana, "700000000001")       # 5 días
        x.a40 = _credito(conn, "2026-01-29", 20000, ana, "700000000002")      # 40 días
        x.a75 = _credito(conn, "2025-12-25", 30000, ana, "700000000003")      # 75 días
        x.a120 = _credito(conn, "2025-11-10", 40000, ana, "700000000004")     # 120 días
        x.b1 = _credito(conn, "2026-03-09", 5000, beto, "700000000005")       # 1 día
        x.s160 = _credito(conn, "2025-10-01", 7000, None, "700000000006")     # sin cliente, 160 días
        x.s9 = _credito(conn, "2026-03-01", 3000, None, "700000000007")       # sin cliente, 9 días
        anulado = _credito(conn, "2026-02-01", 99000, ana, "700000000008")
        mv.anular(conn, anulado, "prueba")
        x.cobrado = _credito(conn, "2026-02-01", 88000, beto, "700000000009")
        x.pago = cartera.cobrar(conn, [x.cobrado], "2026-02-05", _efectivo(conn))
    x.conn = conn
    return x


# ---------------------------------------------------------------------------------------------------------------------
# Resumen: antigüedad, vencidos y sin cliente aparte
# ---------------------------------------------------------------------------------------------------------------------
def test_resumen_por_tramos_de_antiguedad(d):
    r = cartera.resumen(d.conn, HOY)
    assert r["hoy"] == HOY and r["plazo"] == 30
    ana, beto = r["clientes"]
    assert (ana["tercero_id"], ana["nombre"], ana["telefono"], ana["documento"]) == (
        d.ana, "Ana Gómez", "3001234567", "27111222")
    assert (ana["pendientes"], ana["valor"], ana["desde"], ana["hasta"], ana["dias_mas_antiguo"]) == (
        4, 100000, "2025-11-10", "2026-03-05", 120)
    assert ana["tramos"] == [10000, 20000, 30000, 40000]
    assert (ana["vencido"], ana["n_vencidos"]) == (90000, 3)
    assert (beto["valor"], beto["tramos"], beto["vencido"], beto["dias_mas_antiguo"]) == (5000, [5000, 0, 0, 0], 0, 1)


def test_resumen_deja_los_creditos_sin_cliente_aparte(d):
    """REN-06: el grupo «sin cliente» no es un cliente: no entra en la lista ni en n_clientes."""
    r = cartera.resumen(d.conn, HOY)
    assert [c["tercero_id"] for c in r["clientes"]] == [d.ana, d.beto]
    assert r["n_clientes"] == 2
    sin = r["sin_cliente"]
    assert (sin["tercero_id"], sin["nombre"], sin["pendientes"], sin["valor"]) == (None, None, 2, 10000)
    assert (sin["tramos"], sin["vencido"], sin["dias_mas_antiguo"]) == ([3000, 0, 0, 7000], 7000, 160)
    assert (r["total"], r["n_creditos"]) == (115000, 7)          # el total sí lo incluye
    assert r["con_cliente"] == {"valor": 105000, "creditos": 5, "tramos": [15000, 20000, 30000, 40000],
                                "vencido": 90000}
    assert r["tramos"] == [18000, 20000, 30000, 47000]
    assert r["vencido"] == {"valor": 97000, "creditos": 4, "clientes": 1}
    assert r["depurada"] == ""


def test_el_plazo_de_vencido_sale_de_la_configuracion(d):
    db.set_config(d.conn, "cartera_plazo_dias", "60")
    r = cartera.resumen(d.conn, HOY)
    assert r["plazo"] == 60 and r["clientes"][0]["vencido"] == 70000
    assert cartera.resumen(d.conn, HOY, plazo=100)["vencido"]["valor"] == 47000


def test_resumen_sin_creditos(conn):
    r = cartera.resumen(conn, HOY)
    assert (r["clientes"], r["sin_cliente"], r["n_clientes"], r["total"], r["n_creditos"]) == ([], None, 0, 0, 0)
    assert r["tramos"] == [0, 0, 0, 0] and r["vencido"] == {"valor": 0, "creditos": 0, "clientes": 0}


# ---------------------------------------------------------------------------------------------------------------------
# Detalle de un cliente
# ---------------------------------------------------------------------------------------------------------------------
def test_detalle_del_mas_antiguo_al_mas_reciente_con_dias(d):
    r = cartera.detalle(d.conn, d.ana, hoy=HOY)
    assert [p["id"] for p in r["pendientes"]] == [d.a120, d.a75, d.a40, d.a5]
    assert [p["dias"] for p in r["pendientes"]] == [120, 75, 40, 5]
    assert r["total_pendiente"] == 100000 and r["plazo"] == 30
    assert r["cobrados"] == [] and r["pagos"] == [] and r["saldados"] == {"creditos": 0, "valor": 0}


def test_detalle_trae_los_pagos_para_el_recibo(d):
    r = cartera.detalle(d.conn, d.beto, hoy=HOY)
    assert [p["id"] for p in r["pendientes"]] == [d.b1]
    assert [c["id"] for c in r["cobrados"]] == [d.cobrado]
    (pago,) = r["pagos"]
    assert (pago["id"], pago["fecha"], pago["valor"], pago["creditos"], pago["valor_creditos"], pago["guia"]) == (
        d.pago, "2026-02-05", 88000, 1, 88000, "700000000009")
    assert pago["cuenta"] and pago["origen"] == "cobro"


def test_detalle_sin_cliente(d):
    r = cartera.detalle(d.conn, None, hoy=HOY)
    assert [p["id"] for p in r["pendientes"]] == [d.s160, d.s9] and r["total_pendiente"] == 10000


def test_detalle_dice_cuantos_pagos_y_cobrados_hay_aunque_traiga_los_mas_recientes(conn):
    """QA1-cifras-04: con 144 pagos de créditos sin cliente, «Pagos recibidos» decía 100 y no avisaba que faltaban 44:
    la consulta traía los 100 más recientes y la pantalla contaba la lista. Ahora el detalle trae los totales aparte
    (n_pagos y n_cobrados) y, con limite_pagos, los pagos que falten. Lo mismo con los cobrados (los 200 más recientes)."""
    efectivo = _efectivo(conn)
    with db.transaccion(conn):
        creditos = [_credito(conn, f"2025-{1 + i // 25:02d}-{1 + i % 25:02d}", 1000, None, f"7{i:011d}")
                    for i in range(230)]
        for c in creditos[:105]:
            cartera.cobrar(conn, [c], "2025-12-15", efectivo)
        cartera.dar_por_pagados(conn, "2025-10-25", alcance="sin_cliente")
    r = cartera.detalle(conn, None, hoy=HOY)
    assert (len(r["pagos"]), r["n_pagos"]) == (100, 105)
    assert (len(r["cobrados"]), r["n_cobrados"]) == (200, 230)
    assert r["saldados"] == {"creditos": 125, "valor": 125000} and r["pendientes"] == []
    todos = cartera.detalle(conn, None, hoy=HOY, limite_pagos=300)
    assert (len(todos["pagos"]), todos["n_pagos"]) == (105, 105)
    assert [p["id"] for p in todos["pagos"][:100]] == [p["id"] for p in r["pagos"]]     # los mismos, del más reciente
    for raro in (0, -5, 10 ** 30):                                                       # ni error ni lista vacía
        assert len(cartera.detalle(conn, None, hoy=HOY, limite_pagos=raro)["pagos"]) >= 1
    ana = _cliente(conn, "Ana Gómez")
    assert (cartera.detalle(conn, ana, hoy=HOY)["n_pagos"], cartera.detalle(conn, ana, hoy=HOY)["n_cobrados"]) == (0, 0)


# ---------------------------------------------------------------------------------------------------------------------
# Estado de cuenta
# ---------------------------------------------------------------------------------------------------------------------
def test_estado_de_cuenta_por_mes(d):
    d.conn.execute("INSERT INTO guias_plataforma(guia, destino, destinatario) VALUES ('700000000004', 'IPIALES', "
                   "'CARLOS PRUEBA')")
    d.conn.execute("UPDATE movimientos SET destino = 'TUMACO' WHERE id = ?", (d.a75,))
    e = cartera.estado_cuenta(d.conn, d.ana, hoy=HOY)
    assert e["tercero"]["nombre"] == "Ana Gómez" and e["corte"] == HOY
    assert [(m["mes"], m["nombre"], m["n"], m["valor"]) for m in e["meses"]] == [
        ("2025-11", "Noviembre de 2025", 1, 40000), ("2025-12", "Diciembre de 2025", 1, 30000),
        ("2026-01", "Enero de 2026", 1, 20000), ("2026-03", "Marzo de 2026", 1, 10000)]
    assert (e["n"], e["total"], e["vencido"], e["mas_antigua"]) == (4, 100000, 90000, "2025-11-10")
    primera = e["guias"][0]
    assert (primera["guia"], primera["destino"], primera["destinatario"], primera["dias"]) == (
        "700000000004", "IPIALES", "CARLOS PRUEBA", 120)
    assert e["guias"][1]["destino"] == "TUMACO"            # lo del movimiento gana sobre el reporte
    assert e["incluir_pagos"] is False and e["pagos"] == []


def test_estado_de_cuenta_de_un_periodo(d):
    e = cartera.estado_cuenta(d.conn, d.ana, "2026-01-01", "2026-03-31", hoy=HOY)
    assert [g["id"] for g in e["guias"]] == [d.a40, d.a5] and e["total"] == 30000
    assert (e["desde"], e["hasta"]) == ("2026-01-01", "2026-03-31")
    with pytest.raises(ErrorValidacion, match="posterior a la final"):
        cartera.estado_cuenta(d.conn, d.ana, "2026-03-31", "2026-01-01", hoy=HOY)
    with pytest.raises(ErrorValidacion):
        cartera.estado_cuenta(d.conn, d.ana, "31/03/2026", hoy=HOY)
    assert cartera.estado_cuenta(d.conn, 9999, hoy=HOY) is None


def test_estado_de_cuenta_con_los_pagos(d):
    e = cartera.estado_cuenta(d.conn, d.beto, incluir_pagos=True, hoy=HOY)
    assert (e["pagos_desde"], e["pagos_hasta"]) == ("2025-12-10", HOY)       # los últimos tres meses
    (p,) = e["pagos"]
    assert (p["id"], p["fecha"], p["valor"], p["creditos"], p["guias"]) == (d.pago, "2026-02-05", 88000, 1,
                                                                            "700000000009")
    assert e["total_pagos"] == 88000
    assert cartera.estado_cuenta(d.conn, d.beto, "2026-03-01", incluir_pagos=True, hoy=HOY)["pagos"] == []


# ---------------------------------------------------------------------------------------------------------------------
# Recibo
# ---------------------------------------------------------------------------------------------------------------------
def test_recibo_de_un_pago(d):
    r = cartera.recibo(d.conn, d.pago)
    assert (r["n"], r["valor"], r["fecha"], r["anulado"], r["varios_clientes"]) == (1, 88000, "2026-02-05", False,
                                                                                    False)
    assert r["tercero"]["nombre"] == "Beto Ruiz"
    assert r["saldo"] == {"creditos": 1, "valor": 5000}                     # lo que sigue debiendo hoy
    assert [g["guia"] for g in r["guias"]] == ["700000000009"]
    assert r["pago"]["cuenta"]


def test_recibo_solo_de_pagos_de_creditos(d):
    venta = mv.crear(d.conn, fecha=HOY, tipo="ingreso", valor=5000, cuenta_id=_efectivo(d.conn))
    for mov_id in (d.a5, venta, 99999):
        assert cartera.recibo(d.conn, mov_id) is None
    mv.anular(d.conn, d.pago, "se registró dos veces")                     # los créditos vuelven a quedar pendientes
    # Defectos del manual (17:00): el recibo de un pago anulado ya no es None («No se encontró la página»): sale marcado
    # como anulado, con la guía que pagaba y sin saldo
    r = cartera.recibo(d.conn, d.pago)
    assert (r["anulado"], r["n"], [g["guia"] for g in r["guias"]], r["saldo"]) == (True, 1, ["700000000009"], None)


def test_recibo_de_creditos_de_dos_clientes(d):
    with db.transaccion(d.conn):
        pago = cartera.cobrar(d.conn, [d.a5, d.b1], HOY, _efectivo(d.conn))
    r = cartera.recibo(d.conn, pago)
    assert r["tercero"] is None and r["varios_clientes"] is True and r["saldo"] is None
    assert r["n"] == 2 and r["valor"] == 15000


# ---------------------------------------------------------------------------------------------------------------------
# Recordatorio (el programa no envía nada: da el texto para copiar)
# ---------------------------------------------------------------------------------------------------------------------
def test_recordatorio_con_el_texto_de_fabrica(d):
    r = cartera.recordatorio(d.conn, d.ana, "Prontoenvíos", hoy=HOY)
    assert r["texto"] == ("Buen día. Le escribimos de Prontoenvíos. A la fecha tiene 4 guías pendientes por "
                          "$ 100.000; la más antigua es del 10 de noviembre de 2025.")
    assert (r["cliente"], r["telefono"], r["n_guias"], r["valor"], r["fecha_mas_antigua"]) == (
        "Ana Gómez", "3001234567", 4, 100000, "2025-11-10")


def test_recordatorio_con_llaves_sueltas_y_una_sola_guia(d):
    """Las marcas se cambian con str.replace: un texto con otras llaves no falla (con format fallaría)."""
    db.set_config(d.conn, "texto_recordatorio",
                  "Hola {cliente}: {n_guias} guías por {valor} desde el {fecha_mas_antigua}. {otra} {{x}} {negocio} {")
    r = cartera.recordatorio(d.conn, d.beto, "Prontoenvíos", hoy=HOY)
    assert r["texto"] == "Hola Beto Ruiz: 1 guía por $ 5.000 desde el 9 de marzo. {otra} {{x}} Prontoenvíos {"


def test_recordatorio_de_quien_no_debe(d):
    with db.transaccion(d.conn):
        carla = _cliente(d.conn, "Carla Paz")
    r = cartera.recordatorio(d.conn, carla, "Prontoenvíos", hoy=HOY)
    assert r["texto"] is None and r["n_guias"] == 0 and r["valor"] == 0
    assert cartera.recordatorio(d.conn, 9999, "Prontoenvíos") is None


def test_fecha_en_texto():
    assert cartera.fecha_texto("2026-10-03", "2026-12-01") == "3 de octubre"
    assert cartera.fecha_texto("2025-10-03", "2026-12-01") == "3 de octubre de 2025"
    assert cartera.fecha_texto(None) == "" and cartera.fecha_texto("no") == ""
    assert cartera.nombre_mes("2025-07") == "Julio de 2025"


# ---------------------------------------------------------------------------------------------------------------------
# Cobrar
# ---------------------------------------------------------------------------------------------------------------------
def test_cobrar_con_el_mismo_token_no_cobra_dos_veces(d):
    with db.transaccion(d.conn):
        uno = cartera.cobrar(d.conn, [d.a5], HOY, _efectivo(d.conn), token_envio="cobro-prueba-0001")
    with db.transaccion(d.conn):
        dos = cartera.cobrar(d.conn, [d.a5], HOY, _efectivo(d.conn), token_envio="cobro-prueba-0001")
    assert uno == dos
    assert db.escalar(d.conn, "SELECT COUNT(*) FROM movimientos WHERE token_envio = 'cobro-prueba-0001'") == 1
    pago = mv.obtener(d.conn, uno)
    assert (pago["origen"], pago["valor"], pago["tercero_id"]) == ("cobro", 10000, d.ana)
    assert db.escalar(d.conn, "SELECT clave FROM categorias WHERE id = ?", (pago["categoria_id"],)) == "recaudo"
    assert mv.obtener(d.conn, d.a5)["cobrado_en"] == HOY


def test_la_nota_del_pago_va_detras_de_las_guias(d):
    """Revisión (ui.md §2.6, «CONSERVAR»: fecha, cuenta y nota): la nota de quien cobra no borra las guías que paga."""
    ef = _efectivo(d.conn)
    with db.transaccion(d.conn):
        uno = cartera.cobrar(d.conn, [d.a5], HOY, ef, descripcion="  pagó por   Nequi ")
        dos = cartera.cobrar(d.conn, [d.a40, d.a75], HOY, ef, descripcion="")
        tres = cartera.cobrar(d.conn, [d.b1], HOY, ef, descripcion="x" * 400)
    assert mv.obtener(d.conn, uno)["descripcion"] == "Pago de crédito: guía 700000000001 · pagó por Nequi"
    assert mv.obtener(d.conn, dos)["descripcion"].startswith("Pago de 2 créditos: guías ")
    assert len(mv.obtener(d.conn, tres)["descripcion"]) == 300


def test_cobrar_rechaza_lo_que_no_se_puede(d):
    ef = _efectivo(d.conn)
    # Revisión: la fecha del pago se compara con el crédito MÁS RECIENTE que paga. Con el más antiguo, el pago del
    # 10/02 de la guía del 29/01 y la del 05/03 pasaba y la del 05/03 quedaba cobrada antes de venderse (el editor
    # del pago ya exigía la más reciente: lo que se creaba no se podía volver a guardar con esa fecha).
    for fecha in ("2026-01-28", "2026-02-10", "2026-03-04"):
        with pytest.raises(ErrorValidacion, match="anterior al crédito más reciente que paga \\(05/03/2026\\)"):
            cartera.cobrar(d.conn, [d.a40, d.a5], fecha, ef)
    with pytest.raises(ErrorValidacion, match="ya no está pendiente"):
        cartera.cobrar(d.conn, [d.cobrado], HOY, ef)
    with pytest.raises(ErrorValidacion, match="al menos un crédito"):
        cartera.cobrar(d.conn, [], HOY, ef)
    with pytest.raises(ErrorValidacion):
        cartera.cobrar(d.conn, ["x"], HOY, ef)
    with pytest.raises(ErrorValidacion):
        cartera.cobrar(d.conn, [d.a5], "10/03/2026", ef)
    assert cartera.resumen(d.conn, HOY)["total"] == 115000                 # nada cambió
    with db.transaccion(d.conn):                                           # el día de la guía más reciente, sí
        pago = cartera.cobrar(d.conn, [d.a40, d.a5], "2026-03-05", ef)
    assert mv.obtener(d.conn, pago)["valor"] == 30000
    assert {mv.obtener(d.conn, c)["cobrado_en"] for c in (d.a40, d.a5)} == {"2026-03-05"}


def test_cobrar_en_un_mes_cerrado(d):
    d.conn.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_en) VALUES (2026, 2, '2026-03-03 10:00:00')")
    with pytest.raises(periodos.MesCerrado):
        cartera.cobrar(d.conn, [d.a40], "2026-02-20", _efectivo(d.conn))
    with db.transaccion(d.conn):                     # en marzo (abierto) sí, aunque el crédito sea de otro mes
        cartera.cobrar(d.conn, [d.a40], HOY, _efectivo(d.conn))
    assert mv.obtener(d.conn, d.a40)["cobrado_en"] == HOY
