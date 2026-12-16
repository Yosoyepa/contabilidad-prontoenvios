"""Depurar la cartera importada (F01): pagos que ya aparecen, dar por pagados los antiguos con alcance explícito,
créditos sin cliente, deshacer cada lote, terminar (clave cartera_depurada), el aviso de Pendientes y la migración
m0014_cartera. Al final, las mismas operaciones por la API (solo administración).
"""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from app import db
from app.services import abonos, cartera, pendientes, pendientes_cartera, periodos, terceros
from app.services import movimientos as mv
from app.services.categorizar import Categorizador
from app.util import ErrorValidacion

HOY = "2026-03-10"
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}
CAJERO = {"id": 2, "usuario": "cajero", "nombre": "Cajero", "rol": "cajero"}


def _envios(conn) -> int:
    return Categorizador(conn).id_por_clave("envios")


def _credito(conn, fecha, valor, tercero_id=None, guia=None, importacion_id=None) -> int:
    return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, es_credito=True, tercero_id=tercero_id, guia=guia,
                    categoria_id=_envios(conn), importacion_id=importacion_id, origen="importacion")


def _ingreso(conn, fecha, valor, guia=None, importacion_id=None) -> int:
    return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, cuenta_id=mv.cuentas_por_clave(conn)["efectivo"],
                    guia=guia, categoria_id=_envios(conn), importacion_id=importacion_id, origen="importacion")


def _clave_categoria(conn, mov_id) -> str:
    return db.escalar(conn, "SELECT c.clave FROM movimientos m JOIN categorias c ON c.id = m.categoria_id "
                            "WHERE m.id = ?", (mov_id,))


def _cerrar_mes(conn, anio, mes) -> None:
    conn.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_en) VALUES (?, ?, '2026-03-03 10:00:00')", (anio, mes))


@pytest.fixture
def dep(conn):
    """Cartera importada de Acme Service con pagos que ya aparecen en los libros, dos créditos sin cliente y uno
    reciente registrado en el programa."""
    with db.transaccion(conn):
        imp = conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('libro.xlsx', 'x', "
                           "'mensual')").lastrowid
        legal = terceros.obtener_o_crear(conn, "Acme Service")
        x = SimpleNamespace(conn=conn, legal=legal, imp=imp)
        x.c1 = _credito(conn, "2025-10-01", 12000, legal, "710000000001", imp)
        x.p1 = _ingreso(conn, "2025-10-15", 12000, "710000000001", imp)      # mismo valor, otro día: marcado
        x.c2 = _credito(conn, "2025-10-02", 9000, legal, "710000000002", imp)
        x.p2 = _ingreso(conn, "2025-10-02", 9000, "710000000002", imp)       # el mismo día: revisar
        x.c3 = _credito(conn, "2025-10-03", 8000, legal, "710000000003", imp)
        x.p3 = _ingreso(conn, "2025-10-20", 7000, "710000000003", imp)       # valor distinto: revisar
        x.c4 = _credito(conn, "2025-10-04", 5000, legal, "710000000004", imp)
        x.p4 = _ingreso(conn, "2025-10-01", 5000, "710000000004", imp)       # antes del crédito: no es su pago
        x.c5 = _credito(conn, "2025-11-05", 6000, None, "710000000005", imp)
        x.p5 = _ingreso(conn, "2025-11-20", 6000, "710000000005", imp)       # sin cliente, marcado
        x.c6 = _credito(conn, "2025-12-01", 4000, None, "710000000006", imp)
        x.c7 = mv.crear(conn, fecha="2026-03-01", tipo="ingreso", valor=10000, es_credito=True, tercero_id=legal,
                        guia="710000000007", categoria_id=_envios(conn))
    return x


# ---------------------------------------------------------------------------------------------------------------------
# Paso 1: pagos que ya aparecen
# ---------------------------------------------------------------------------------------------------------------------
def test_pagos_probables_marcados_y_para_revisar(dep):
    r = cartera.pagos_probables(dep.conn)
    assert [(p["credito_id"], p["pago_id"]) for p in r["marcados"]] == [(dep.c1, dep.p1), (dep.c5, dep.p5)]
    assert [(p["credito_id"], p["pago_id"], p["motivo"]) for p in r["revisar"]] == [
        (dep.c2, dep.p2, "El mismo día"), (dep.c3, dep.p3, "Valor distinto")]
    assert (r["n"], r["valor"], r["n_revisar"], r["valor_revisar"]) == (2, 18000, 2, 17000)
    uno = r["marcados"][0]
    assert (uno["cliente"], uno["credito_fecha"], uno["pago_fecha"], uno["dias"], uno["guia"]) == (
        "Acme Service", "2025-10-01", "2025-10-15", 14, "710000000001")
    assert uno["categoria_clave"] == "envios" and uno["cuenta"] and uno["mes_cerrado"] is None
    assert r["marcados"][1]["cliente"] is None
    assert cartera.contar_pagos_probables(dep.conn) == 2


def test_un_pago_ya_usado_no_se_propone(dep):
    with db.transaccion(dep.conn):
        cartera.cobrar(dep.conn, [dep.c7], HOY, mv.cuentas_por_clave(dep.conn)["efectivo"])
        otro = _credito(dep.conn, "2026-03-02", 10000, dep.legal, "710000000007")    # la misma guía otra vez
    assert all(p["credito_id"] != otro for p in cartera.pagos_probables(dep.conn)["marcados"])


def test_unir_pagos_y_deshacer(dep):
    conn = dep.conn
    total = cartera.resumen(conn, HOY)["total"]
    with db.transaccion(conn):
        r = cartera.enlazar_pagos(conn, [{"credito_id": dep.c1, "pago_id": dep.p1},
                                         {"credito_id": dep.c5, "pago_id": dep.p5},
                                         {"credito_id": dep.c4, "pago_id": dep.p4}], usuario_id=None)
    assert (r["unidos"], r["valor"]) == (2, 18000) and r["lote"].startswith("E")
    assert r["omitidos"] == [{"credito_id": dep.c4, "pago_id": dep.p4, "motivo": "El pago es anterior al crédito."}]
    c1 = mv.obtener(conn, dep.c1)
    assert (c1["pagado_con_id"], c1["cobrado_en"]) == (dep.p1, "2025-10-15")
    assert _clave_categoria(conn, dep.p1) == "recaudo"          # deja de contarse como venta
    assert cartera.resumen(conn, HOY)["total"] == total - 18000
    nota = db.fila(conn, "SELECT * FROM bitacora WHERE accion = 'enlazar_pagos'")
    assert nota["entidad"] == "cartera" and "2 créditos quedaron pagados" in nota["detalle"] and r["lote"] in nota[
        "detalle"]

    # otra vez lo mismo: nada nuevo; un pago ya unido no paga otro crédito
    with db.transaccion(conn):
        r2 = cartera.enlazar_pagos(conn, [{"credito_id": dep.c1, "pago_id": dep.p1},
                                          {"credito_id": dep.c2, "pago_id": dep.p1},
                                          {"credito_id": dep.c3, "pago_id": dep.c6}])
    assert r2["unidos"] == 0 and r2["lote"] is None
    assert [o["motivo"] for o in r2["omitidos"]] == ["El crédito ya no está pendiente.",
                                                     "Ese pago ya está unido con otro crédito.",
                                                     "El pago ya no existe o fue anulado."]
    with pytest.raises(ErrorValidacion):
        cartera.enlazar_pagos(conn, [{"credito_id": "x", "pago_id": 1}])

    # deshacer uno
    with db.transaccion(conn):
        d1 = cartera.deshacer_enlace(conn, dep.c1)
    assert d1 == {"credito_id": dep.c1, "pago_id": dep.p1, "valor": 12000}
    c1 = mv.obtener(conn, dep.c1)
    assert (c1["pagado_con_id"], c1["cobrado_en"]) == (None, None)
    assert _clave_categoria(conn, dep.p1) == "envios"           # el pago recupera su categoría
    with pytest.raises(ErrorValidacion, match="no se unió"):
        cartera.deshacer_enlace(conn, dep.c1)

    # deshacer el lote: lo que queda unido
    with db.transaccion(conn):
        d = cartera.deshacer_lote(conn, r["lote"])
    assert d == {"tipo": "enlazar", "n": 1, "valor": 6000}
    assert cartera.resumen(conn, HOY)["total"] == total
    assert db.escalar(conn, "SELECT COUNT(*) FROM cartera_enlaces") == 0
    assert cartera.lotes(conn)[0]["deshecho_en"]
    with pytest.raises(ErrorValidacion, match="ya se deshizo"):
        cartera.deshacer_lote(conn, r["lote"])
    with pytest.raises(ErrorValidacion, match="No se encontró"):
        cartera.deshacer_lote(conn, "E-no-existe")


def test_unir_respeta_el_mes_cerrado(dep):
    conn = dep.conn
    _cerrar_mes(conn, 2025, 11)
    pares = {p["credito_id"]: p for p in cartera.pagos_probables(conn)["marcados"]}
    assert pares[dep.c5]["mes_cerrado"] == periodos.mensaje(periodos.mes_cerrado(conn, "2025-11-01"))  # pago de noviembre
    # pago de octubre (abierto), pero la cartera al 30 de noviembre (cerrado) cuenta ese crédito sin pagar (QA1-02)
    assert pares[dep.c1]["mes_cerrado"] == (
        "Noviembre de 2025 está cerrado desde el 3 de marzo de 2026 y su cartera al cierre cuenta esta guía como "
        "pendiente. Para unirla con su pago, la administradora debe reabrir el mes en Informes.")
    with db.transaccion(conn):
        r = cartera.enlazar_pagos(conn, [{"credito_id": dep.c5, "pago_id": dep.p5},
                                         {"credito_id": dep.c1, "pago_id": dep.p1}])
    assert r["unidos"] == 0
    assert [o["motivo"] for o in r["omitidos"]] == [pares[dep.c5]["mes_cerrado"], pares[dep.c1]["mes_cerrado"]]
    assert cartera.pagos_probables(conn)["cerrados"]["mensaje"].startswith(
        "Noviembre de 2025 está cerrado desde el 3 de marzo de 2026 y su cartera al cierre cuenta estas guías como "
        "pendientes. Para unirlas con su pago,")
    # unido con los meses abiertos, ya no se suelta si se cierra un mes posterior al pago, ni el mes del pago
    conn.execute("DELETE FROM meses_cerrados")
    with db.transaccion(conn):
        r = cartera.enlazar_pagos(conn, [{"credito_id": dep.c1, "pago_id": dep.p1}])
    assert r["unidos"] == 1
    for mes in (11, 10):
        _cerrar_mes(conn, 2025, mes)
        with pytest.raises(periodos.MesCerrado):
            cartera.deshacer_lote(conn, r["lote"])
    assert mv.obtener(conn, dep.c1)["cobrado_en"] == "2025-10-15"


def test_si_el_pago_unido_se_anula_el_credito_queda_pendiente(dep):
    conn = dep.conn
    with db.transaccion(conn):
        r = cartera.enlazar_pagos(conn, [{"credito_id": dep.c1, "pago_id": dep.p1}])
        mv.anular(conn, dep.p1, "estaba repetido")
    assert mv.obtener(conn, dep.c1)["cobrado_en"] is None
    with db.transaccion(conn):
        assert cartera.deshacer_lote(conn, r["lote"])["n"] == 0
    assert db.escalar(conn, "SELECT COUNT(*) FROM cartera_enlaces") == 0


# ---------------------------------------------------------------------------------------------------------------------
# Paso 2: dar por pagados los antiguos
# ---------------------------------------------------------------------------------------------------------------------
def test_vista_previa_por_cliente_y_alcance(dep):
    v = cartera.vista_previa_saldar(dep.conn, "2025-12-31", "todos")
    assert (v["n"], v["valor"], v["clientes"], v["queda_n"], v["queda_valor"], v["mes_cerrado"]) == (
        6, 44000, 1, 1, 10000, None)
    (legal,) = v["por_cliente"]
    assert (legal["tercero_id"], legal["n"], legal["valor"], legal["queda_n"], legal["queda_valor"],
            legal["desde"]) == (dep.legal, 4, 34000, 1, 10000, "2025-10-01")
    assert v["sin_cliente"] == {"n": 2, "valor": 10000, "queda_n": 0, "queda_valor": 0, "desde": "2025-11-05"}
    sin = cartera.vista_previa_saldar(dep.conn, "2025-12-31", "sin_cliente")
    assert (sin["n"], sin["valor"], sin["por_cliente"]) == (2, 10000, [])
    con = cartera.vista_previa_saldar(dep.conn, "2025-12-31", "con_cliente")
    assert (con["n"], con["sin_cliente"]) == (4, None)
    uno = cartera.vista_previa_saldar(dep.conn, "2025-10-02", "cliente", dep.legal)
    assert (uno["n"], uno["valor"], uno["queda_n"]) == (2, 21000, 3)
    with pytest.raises(ErrorValidacion, match="Elija el cliente"):
        cartera.vista_previa_saldar(dep.conn, "2025-12-31", "cliente")
    with pytest.raises(ErrorValidacion, match="a quién"):
        cartera.vista_previa_saldar(dep.conn, "2025-12-31", "algunos")
    _cerrar_mes(dep.conn, 2025, 12)
    assert cartera.vista_previa_saldar(dep.conn, "2025-12-31")["mes_cerrado"].startswith("Diciembre de 2025")


def test_dar_por_pagados_solo_sin_cliente_y_deshacer(dep):
    conn = dep.conn
    with db.transaccion(conn):
        r = cartera.dar_por_pagados(conn, "2025-12-31", "sin_cliente")
    assert (r["n"], r["valor"], r["alcance"]) == (2, 10000, "sin_cliente") and r["lote"].startswith("S")
    c5 = mv.obtener(conn, dep.c5)
    assert (c5["cobrado_en"], c5["saldado_lote"], c5["pagado_con_id"]) == ("2025-12-31", r["lote"], None)
    assert mv.obtener(conn, dep.c1)["cobrado_en"] is None          # los de Acme Service no
    assert cartera.resumen(conn, HOY)["sin_cliente"] is None
    assert cartera.detalle(conn, None)["saldados"] == {"creditos": 2, "valor": 10000}
    nota = db.fila(conn, "SELECT * FROM bitacora WHERE accion = 'saldar_historico'")
    assert nota["entidad"] == "cartera" and nota["entidad_id"] is None
    assert re.match(r"hasta (\d{4}-\d{2}-\d{2}):\s*(\d+)\s+créditos?", nota["detalle"])     # la frase de Historial
    assert "solo sin cliente" in nota["detalle"]

    with db.transaccion(conn):
        d = cartera.deshacer_lote(conn, r["lote"])
    assert d == {"tipo": "saldar", "n": 2, "valor": 10000}
    c5 = mv.obtener(conn, dep.c5)
    assert (c5["cobrado_en"], c5["saldado_lote"]) == (None, None)
    assert db.fila(conn, "SELECT * FROM bitacora WHERE accion = 'deshacer_pagados'")["detalle"].startswith(
        "hasta 2025-12-31: 2 créditos")


def test_dar_por_pagados_de_un_cliente_y_sin_nada(dep):
    conn = dep.conn
    with db.transaccion(conn):
        r = cartera.dar_por_pagados(conn, "2025-10-02", "cliente", dep.legal)
    assert r["n"] == 2
    assert db.fila(conn, "SELECT entidad_id FROM bitacora WHERE accion = 'saldar_historico'")["entidad_id"] == dep.legal
    with db.transaccion(conn):
        vacio = cartera.dar_por_pagados(conn, "2020-01-01")
    assert vacio == {"lote": None, "n": 0, "valor": 0, "hasta": "2020-01-01", "alcance": "todos"}
    assert db.escalar(conn, "SELECT COUNT(*) FROM bitacora WHERE accion = 'saldar_historico'") == 1
    # lo de antes: sin alcance ni cliente, todos (con y sin cliente); devuelve cuántos
    with db.transaccion(conn):
        assert cartera.saldar_historico(conn, "2025-12-31", None, None) == 4


def test_dar_por_pagados_hasta_un_dia_de_un_mes_cerrado(dep):
    with db.transaccion(dep.conn):
        r = cartera.dar_por_pagados(dep.conn, "2025-11-30", "sin_cliente")
    _cerrar_mes(dep.conn, 2025, 12)
    with pytest.raises(periodos.MesCerrado):
        cartera.dar_por_pagados(dep.conn, "2025-12-31", "todos")
    # hasta un día de noviembre (abierto) tampoco: la cartera al 31 de diciembre (cerrado) cuenta esas guías sin pagar
    with pytest.raises(periodos.MesCerrado, match="^Diciembre de 2025 está cerrado .* como pendientes"):
        cartera.dar_por_pagados(dep.conn, "2025-11-30", "con_cliente")
    # ni deshacer lo de noviembre: en la cartera al cierre de diciembre ya estaban pagadas
    with pytest.raises(periodos.MesCerrado, match="ya estaba pagada"):
        cartera.deshacer_lote(dep.conn, r["lote"])
    _cerrar_mes(dep.conn, 2025, 11)
    with pytest.raises(periodos.MesCerrado):
        cartera.deshacer_lote(dep.conn, r["lote"])


# ---------------------------------------------------------------------------------------------------------------------
# Paso 3: créditos sin cliente
# ---------------------------------------------------------------------------------------------------------------------
def test_sin_cliente_por_mes_con_el_remitente_propuesto(dep):
    conn = dep.conn
    conn.execute("INSERT INTO guias_plataforma(guia, remitente, destino, destinatario) VALUES "
                 "('710000000005', 'ACME SERVICE', 'IPIALES', 'JUAN PRUEBA'), "
                 "('710000000006', 'María López', 'TUMACO', 'ROSA DIAZ')")
    r = cartera.sin_cliente(conn)
    assert (r["n"], r["valor"], r["propuestos"]) == (2, 10000, 2)
    assert [(m["mes"], m["nombre"], m["n"], m["valor"], m["mes_cerrado"]) for m in r["meses"]] == [
        ("2025-11", "Noviembre de 2025", 1, 6000, None), ("2025-12", "Diciembre de 2025", 1, 4000, None)]
    g5 = r["meses"][0]["guias"][0]
    assert (g5["id"], g5["destino"], g5["destinatario"], g5["propuesto"]) == (
        dep.c5, "IPIALES", "JUAN PRUEBA", {"id": dep.legal, "nombre": "Acme Service"})
    assert r["meses"][1]["guias"][0]["propuesto"] == {"id": None, "nombre": "Maria Lopez"}
    _cerrar_mes(conn, 2025, 12)
    assert cartera.sin_cliente(conn)["meses"][1]["mes_cerrado"].startswith("Diciembre de 2025")


def test_asignar_cliente_y_deshacer(dep):
    conn = dep.conn
    with db.transaccion(conn):
        r = cartera.asignar_cliente(conn, [dep.c5, dep.c6, dep.c1], tercero_nombre="María López")
    assert (r["n"], r["valor"]) == (2, 10000) and r["lote"].startswith("A")
    assert r["omitidos"] == [{"credito_id": dep.c1, "motivo": "Ya tiene cliente."}]
    maria = r["tercero"]["id"]
    assert r["tercero"]["nombre"] == "María López"
    assert mv.obtener(conn, dep.c5)["tercero_id"] == maria
    assert cartera.resumen(conn, HOY)["sin_cliente"] is None
    nota = db.fila(conn, "SELECT * FROM bitacora WHERE accion = 'asignar_cliente'")
    assert nota["entidad_id"] == maria and "quedaron a nombre de María López" in nota["detalle"]
    # «Lo hecho» dice a nombre de quién quedaron (sin la lista de créditos)
    (hecho,) = cartera.lotes(conn)
    assert hecho["resumen"] == {"tercero_id": maria, "n": 2, "valor": 10000, "tercero_nombre": "María López"}

    with db.transaccion(conn):
        d = cartera.deshacer_lote(conn, r["lote"])
    assert d == {"tipo": "asignar", "n": 2, "valor": 10000}
    assert mv.obtener(conn, dep.c5)["tercero_id"] is None
    assert db.fila(conn, "SELECT * FROM bitacora WHERE accion = 'quitar_cliente'")["entidad_id"] == maria

    # a un cliente que ya existe; los de un mes cerrado se omiten
    _cerrar_mes(conn, 2025, 12)
    with db.transaccion(conn):
        r = cartera.asignar_cliente(conn, [dep.c5, dep.c6], tercero_id=dep.legal)
    assert r["n"] == 1 and r["omitidos"][0]["motivo"].startswith("Diciembre de 2025 está cerrado")
    with pytest.raises(ErrorValidacion, match="no existe"):
        cartera.asignar_cliente(conn, [dep.c6], tercero_id=99999)
    with pytest.raises(ErrorValidacion, match="nombre del cliente"):
        cartera.asignar_cliente(conn, [dep.c6], tercero_nombre="  ")
    with pytest.raises(ErrorValidacion, match="al menos un crédito"):
        cartera.asignar_cliente(conn, [], tercero_id=dep.legal)


def test_la_bitacora_de_depurar_concuerda_con_un_solo_credito(dep):
    """Revisión: con un solo crédito la bitácora (y el Historial que la lee) decía «1 créditos … quedaron»."""
    conn = dep.conn
    with db.transaccion(conn):
        r = cartera.asignar_cliente(conn, [dep.c6], tercero_id=dep.legal)
        cartera.deshacer_lote(conn, r["lote"])
        cartera.saldar_historico(conn, "2025-12-31", alcance="sin_cliente")
    textos = {f["accion"]: re.sub(r"\s+", " ", f["detalle"]) for f in db.filas(
        conn, "SELECT accion, detalle FROM bitacora WHERE accion IN ('asignar_cliente', 'quitar_cliente', "
              "'saldar_historico')")}
    assert re.match(r"1 crédito sin cliente \(\$ 4\.000\) quedó a nombre de Acme Service\. Lote A", textos["asignar_cliente"])
    assert re.match(r"1 crédito \(\$ 4\.000\) volvió a quedar sin cliente\. Lote A", textos["quitar_cliente"])
    assert re.match(r"hasta 2025-12-31: 2 créditos \(\$ 10\.000, solo sin cliente\)", textos["saldar_historico"])


def test_deshacer_asignar_despues_de_unificar_el_cliente(dep):
    """Revisión: en Depurar se crea «María López» con dos guías sin cliente; luego, en Clientes, se descubre que es
    Acme Service y se unifica. «Deshacer» del lote buscaba las guías a nombre de María (ya no existe): no soltaba
    ninguna, decía «Deshecho: 0 créditos» y el lote quedaba como deshecho para siempre. Al unificar, los lotes de
    Depurar pasan al cliente que se conserva: «Lo hecho» lo nombra y deshacer suelta las dos guías (y nada más)."""
    conn = dep.conn
    with db.transaccion(conn):
        r = cartera.asignar_cliente(conn, [dep.c5, dep.c6], tercero_nombre="María López")
        maria = r["tercero"]["id"]
        otro = terceros.obtener_o_crear(conn, "Otro Cliente")
        cartera._guardar_lote(conn, "S-de-otro", "saldar", {"hasta": "2025-12-31", "alcance": "cliente",
                                                            "tercero_id": otro, "n": 0, "valor": 0}, None)
    with db.transaccion(conn):
        terceros.unificar_detalle(conn, dep.legal, [maria])
    nombres = {l["lote"]: l["resumen"]["tercero_nombre"] for l in cartera.lotes(conn)}
    assert nombres == {r["lote"]: "Acme Service", "S-de-otro": "Otro Cliente"}
    with db.transaccion(conn):
        d = cartera.deshacer_lote(conn, r["lote"])
    assert d == {"tipo": "asignar", "n": 2, "valor": 10000}
    assert mv.obtener(conn, dep.c5)["tercero_id"] is None and mv.obtener(conn, dep.c6)["tercero_id"] is None
    assert mv.obtener(conn, dep.c1)["tercero_id"] == dep.legal           # lo que ya era de Acme Service, intacto
    nota = db.fila(conn, "SELECT * FROM bitacora WHERE accion = 'quitar_cliente'")
    assert nota["entidad_id"] == dep.legal and nota["detalle"].startswith("2 créditos ($ 10.000)")


# ---------------------------------------------------------------------------------------------------------------------
# Cifras, terminar y Pendientes
# ---------------------------------------------------------------------------------------------------------------------
def test_resumen_de_la_depuracion(dep):
    r = cartera.resumen_depuracion(dep.conn)
    assert (r["n_creditos"], r["total"], r["n_clientes"]) == (7, 54000, 1)
    assert r["sin_cliente"] == {"n": 2, "valor": 10000}
    assert r["pagos_probables"] == {"n": 2, "valor": 18000, "n_revisar": 2}
    assert r["importados"] == {"n": 6, "valor": 44000}
    assert r["depurada"] == "" and r["lotes"] == []
    assert (r["n_lotes"], r["lotes_vigentes"]) == (0, 0)


def test_lo_hecho_dice_cuantos_cambios_hay_aunque_traiga_los_mas_recientes(dep):
    """El mismo defecto de QA1-cifras-04 en «Lo hecho»: traía los 30 cambios más recientes y la pantalla contaba esos.
    «Ponerles su remitente» hace un cambio por cliente: con 40 decía «Lo hecho 30» y los 10 primeros no se podían
    deshacer. Ahora trae los totales aparte (n_lotes y lotes_vigentes) y, con limite_lotes, los que falten."""
    conn = dep.conn
    with db.transaccion(conn):
        for i in range(40):
            cartera._guardar_lote(conn, f"A-{i:02d}", "asignar", {"tercero_id": dep.legal, "n": 1, "valor": 1000}, None)
        conn.execute("UPDATE cartera_lotes SET deshecho_en = '2026-03-10 10:00:00' WHERE lote IN ('A-00', 'A-01', 'A-39')")
    r = cartera.resumen_depuracion(conn)
    assert (len(r["lotes"]), r["n_lotes"], r["lotes_vigentes"]) == (30, 40, 37)
    assert r["lotes"][0]["lote"] == "A-39"                                          # el más reciente primero
    todos = cartera.resumen_depuracion(conn, limite_lotes=100)
    assert [l["lote"] for l in todos["lotes"]] == [f"A-{i:02d}" for i in range(39, -1, -1)]
    assert len(cartera.resumen_depuracion(conn, limite_lotes=0)["lotes"]) >= 1


def test_terminar_la_depuracion(dep):
    conn = dep.conn
    with db.transaccion(conn):
        r = cartera.terminar_depuracion(conn, None, hoy=HOY)
    assert r["fecha"] == HOY and db.get_config(conn, "cartera_depurada") == HOY
    assert r["mensaje"] == ("La cartera quedó en $ 44.000 de 1 cliente. Quedan $ 10.000 en 2 créditos sin "
                            "cliente.")
    assert (r["valor_clientes"], r["n_clientes"], r["sin_cliente"]) == (44000, 1, {"n": 2, "valor": 10000})
    assert db.fila(conn, "SELECT detalle FROM bitacora WHERE accion = 'marcar_cartera_depurada'")["detalle"] == \
        r["mensaje"]
    assert cartera.resumen(conn, HOY)["depurada"] == HOY


def test_pendientes_avisa_mientras_no_se_depure(dep):
    conn = dep.conn
    ctx = pendientes.Contexto(conn, ADMIN, HOY)
    (item,) = pendientes_cartera.depurar_cartera(conn, ctx)
    assert item == {"titulo": "Depurar la cartera importada",
                    "detalle": "2 créditos ya aparecen pagados; 2 no tienen cliente.", "cantidad": 4, "valor": None,
                    "enlace": "/cartera/depurar", "texto_enlace": "Depurar", "nivel": "media"}
    claves = [i["clave"] for i in pendientes.calcular(conn, ADMIN, HOY)["items"]]
    assert "depurar_cartera" in claves
    assert "depurar_cartera" not in [i["clave"] for i in pendientes.calcular(conn, CAJERO, HOY)["items"]]
    db.set_config(conn, "cartera_depurada", HOY)
    assert pendientes_cartera.depurar_cartera(conn, pendientes.Contexto(conn, ADMIN, HOY)) == []


def test_pendientes_no_avisa_sin_cartera_importada(conn):
    with db.transaccion(conn):
        _credito(conn, "2026-03-01", 5000)                         # sin cliente pero registrado en el programa
        conn.execute("UPDATE movimientos SET importacion_id = NULL, origen = 'manual'")
    assert pendientes_cartera.depurar_cartera(conn, pendientes.Contexto(conn, ADMIN, HOY)) == []


def test_pendientes_en_singular(dep):
    with db.transaccion(dep.conn):
        cartera.enlazar_pagos(dep.conn, [{"credito_id": dep.c1, "pago_id": dep.p1}])
        cartera.asignar_cliente(dep.conn, [dep.c6], tercero_id=dep.legal)
    (item,) = pendientes_cartera.depurar_cartera(dep.conn, pendientes.Contexto(dep.conn, ADMIN, HOY))
    assert item["detalle"] == "1 crédito ya aparece pagado; 1 no tiene cliente." and item["cantidad"] == 2


# ---------------------------------------------------------------------------------------------------------------------
# Migración
# ---------------------------------------------------------------------------------------------------------------------
def test_migracion_m0014(conn):
    assert db.escalar(conn, "SELECT 1 FROM migraciones WHERE nombre = 'm0014_cartera'") == 1
    columnas = {r["name"] for r in conn.execute("PRAGMA table_info(cartera_lotes)")}
    assert {"lote", "tipo", "resumen", "creado_en", "creado_por", "deshecho_en", "deshecho_por"} <= columnas
    columnas = {r["name"] for r in conn.execute("PRAGMA table_info(cartera_enlaces)")}
    assert {"credito_id", "pago_id", "categoria_antes", "lote"} <= columnas
    with pytest.raises(Exception):
        conn.execute("INSERT INTO cartera_lotes(lote, tipo) VALUES ('X1', 'otro')")
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_migracion_m0014_en_una_base_de_antes_con_datos(tmp_path):
    """Una base que todavía no tiene m0014, con movimientos, se pone al día sin perder nada (con su copia «antes de
    actualizar»), y volver a abrirla no cambia nada."""
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)
    con = db.conectar(ruta)
    try:
        with db.transaccion(con):
            _credito(con, "2026-03-01", 5000)
            con.execute("DROP TABLE cartera_enlaces")
            con.execute("DROP TABLE cartera_lotes")
            con.execute("DELETE FROM migraciones WHERE nombre = 'm0014_cartera'")
    finally:
        con.close()
    db.inicializar(ruta)
    db.inicializar(ruta)
    con = db.conectar(ruta)
    try:
        assert db.escalar(con, "SELECT COUNT(*) FROM migraciones WHERE nombre = 'm0014_cartera'") == 1
        assert db.escalar(con, "SELECT COUNT(*) FROM movimientos") == 1
        assert db.escalar(con, "SELECT COUNT(*) FROM cartera_lotes") == 0
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        con.close()
    assert list((tmp_path / "copias").glob("*antes-de-actualizar*"))


# ---------------------------------------------------------------------------------------------------------------------
# API (solo administración)
# ---------------------------------------------------------------------------------------------------------------------
def _credito_api(admin, cliente, guia, valor, fecha):
    r = admin.post("/api/movimientos", json={"fecha": fecha, "tipo": "ingreso", "valor": valor, "es_credito": True,
                                             "tercero_nombre": cliente, "guia": guia})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_api_del_asistente(admin, cuentas, sql):
    c1 = _credito_api(admin, "Acme Service", "720000000001", 12000, "2026-01-05")
    p1 = admin.post("/api/movimientos", json={"fecha": "2026-01-20", "tipo": "ingreso", "valor": 12000,
                                              "cuenta_id": cuentas["efectivo"], "guia": "720000000001",
                                              "permitir_duplicado": True}).json()["id"]
    sin = _credito_api(admin, "Quien Sea", "720000000002", 4000, "2026-01-07")
    sql("UPDATE movimientos SET tercero_id = NULL WHERE id = ?", (sin,))      # como llegan del Excel
    r = admin.get("/api/cartera/depurar")
    assert r.status_code == 200 and r.json()["pagos_probables"]["n"] == 1
    probables = admin.get("/api/cartera/depurar/pagos-probables").json()
    assert [(p["credito_id"], p["pago_id"]) for p in probables["marcados"]] == [(c1, p1)]

    r = admin.post("/api/cartera/depurar/enlazar", json={"pares": [{"credito_id": c1, "pago_id": p1}]})
    assert r.status_code == 200 and r.json()["unidos"] == 1
    lote = r.json()["lote"]
    assert admin.post("/api/cartera/depurar/deshacer", json={"lote": lote}).json()["n"] == 1
    r = admin.post("/api/cartera/depurar/enlazar", json={"pares": [{"credito_id": c1, "pago_id": p1}]})
    assert admin.post(f"/api/cartera/desenlazar/{c1}").json()["valor"] == 12000
    assert admin.post(f"/api/cartera/desenlazar/{c1}").status_code == 400

    r = admin.get("/api/cartera/sin-cliente").json()
    assert r["n"] == 1 and r["meses"][0]["guias"][0]["id"] == sin
    r = admin.post("/api/cartera/asignar-cliente", json={"credito_ids": [sin], "tercero_nombre": "Rosa Díaz"})
    assert r.status_code == 200 and r.json()["n"] == 1 and r.json()["tercero"]["nombre"] == "Rosa Díaz"

    v = admin.get("/api/cartera/saldar-historico/vista-previa", params={"hasta": "2026-01-31", "alcance": "todos"})
    assert v.status_code == 200 and v.json()["n"] == 2
    assert admin.get("/api/cartera/saldar-historico/vista-previa", params={"hasta": "31/01/2026"}).status_code == 400
    r = admin.post("/api/cartera/saldar-historico", json={"hasta_fecha": "2026-01-31", "alcance": "con_cliente"})
    assert r.status_code == 200 and r.json()["saldados"] == 2 and r.json()["valor"] == 16000
    assert admin.post("/api/cartera/saldar-historico/deshacer", json={"lote": r.json()["lote"]}).json()["n"] == 2
    assert admin.post("/api/cartera/depurar/deshacer", json={"lote": r.json()["lote"]}).status_code == 400

    r = admin.post("/api/cartera/depurar/terminar")
    assert r.status_code == 200 and r.json()["mensaje"] == "La cartera quedó en $ 16.000 de 2 clientes."
    assert sql("SELECT valor FROM config WHERE clave = 'cartera_depurada'")[0]["valor"] == r.json()["fecha"]
    # la clave no se cambia desde Configuración (PUT /api/config la ignora)
    admin.put("/api/config", json={"cartera_depurada": "2020-01-01"})
    assert sql("SELECT valor FROM config WHERE clave = 'cartera_depurada'")[0]["valor"] == r.json()["fecha"]


def test_un_abono_no_es_la_venta_que_paga_su_guia(app, admin, cuentas, sql):
    """D13 del manual: la guía de $ 22.000 de Julián Montenegro tiene un abono de $ 10.000 por Nequi 1. Depurar ofrecía
    ese abono en «Para revisar» como la venta que paga la guía y, al unirlos, la guía quedaba pagada del todo y sus
    $ 12.000 salían de la cartera. Un pago que ya repartió su valor entre guías nunca es candidato; una guía con abonos
    tampoco se empareja como si debiera el valor completo; y unir los rechaza aunque se pidan a mano."""
    guia = _credito_api(admin, "Julián Montenegro", "720000000013", 22000, "2026-02-02")
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [guia], "fecha": "2026-02-09",
                                                "cuenta_id": cuentas["nequi1"], "valor": 10000})
    assert r.status_code == 200, r.text
    abono = r.json()["id"]
    probables = admin.get("/api/cartera/depurar/pagos-probables").json()
    assert (probables["marcados"], probables["revisar"]) == ([], [])
    # otra venta de la misma guía, por lo que vale: la guía con abonos no se empareja como si debiera todo
    venta = admin.post("/api/movimientos", json={"fecha": "2026-02-20", "tipo": "ingreso", "valor": 22000,
                                                 "cuenta_id": cuentas["efectivo"], "guia": "720000000013",
                                                 "permitir_duplicado": True}).json()["id"]
    probables = admin.get("/api/cartera/depurar/pagos-probables").json()
    assert (probables["marcados"], probables["revisar"]) == ([], [])
    assert admin.get("/api/cartera/depurar").json()["pagos_probables"] == {"n": 0, "valor": 0, "n_revisar": 0}

    r = admin.post("/api/cartera/depurar/enlazar", json={"pares": [{"credito_id": guia, "pago_id": abono},
                                                                   {"credito_id": guia, "pago_id": venta}]})
    assert r.status_code == 200 and (r.json()["unidos"], r.json()["lote"]) == (0, None)
    assert [o["motivo"] for o in r.json()["omitidos"]] == [
        "Ese pago ya se registró en Cartera como pago de créditos.",
        "Esta guía tiene abonos por $ 10.000: lo que falta se registra en Cartera."]
    julian = sql("SELECT tercero_id FROM movimientos WHERE id = ?", (guia,))[0]["tercero_id"]
    d = admin.get(f"/api/cartera/cliente/{julian}").json()
    assert d["total_pendiente"] == 12000 and [(g["id"], g["saldo"]) for g in d["pendientes"]] == [(guia, 12000)]
    assert sql("SELECT clave FROM categorias WHERE id = (SELECT categoria_id FROM movimientos WHERE id = ?)",
               (venta,))[0]["clave"] != "recaudo"                       # la venta sigue siendo venta
    c = db.conectar(app.state.settings.db_path)
    try:
        assert abonos.revisar_invariantes(c) == []
    finally:
        c.close()


def test_api_lo_hecho_por_partes(admin, sql):
    """«Lo hecho» con más de 30 cambios: n_lotes y lotes_vigentes cuentan todos; ?lotes=N trae los N más recientes."""
    for i in range(35):
        sql("INSERT INTO cartera_lotes(lote, tipo, resumen) VALUES (?, 'saldar', ?)",
            (f"S-{i:02d}", '{"n": 1, "valor": 1000}'))
    r = admin.get("/api/cartera/depurar").json()
    assert (len(r["lotes"]), r["n_lotes"], r["lotes_vigentes"]) == (30, 35, 35)
    r = admin.get("/api/cartera/depurar?lotes=60").json()
    assert (len(r["lotes"]), r["n_lotes"]) == (35, 35) and r["lotes"][-1]["lote"] == "S-00"


def test_api_del_asistente_es_solo_de_la_administradora(admin, cajero, permisos):
    permisos()                                                # el cajero lo ve todo y aun así no depura
    for metodo, ruta, cuerpo in (
            ("GET", "/api/cartera/depurar", None), ("GET", "/api/cartera/depurar/pagos-probables", None),
            ("POST", "/api/cartera/depurar/enlazar", {"pares": []}), ("POST", "/api/cartera/desenlazar/1", None),
            ("GET", "/api/cartera/sin-cliente", None),
            ("POST", "/api/cartera/asignar-cliente", {"credito_ids": [1], "tercero_id": 1}),
            ("POST", "/api/cartera/depurar/terminar", None), ("POST", "/api/cartera/depurar/deshacer", {"lote": "x"}),
            ("POST", "/api/cartera/saldar-historico/deshacer", {"lote": "x"}),
            ("GET", "/api/cartera/saldar-historico/vista-previa?hasta=2026-01-31", None),
            ("POST", "/api/cartera/saldar-historico", {"hasta_fecha": "2026-01-31"})):
        r = cajero.request(metodo, ruta, json=cuerpo)
        assert r.status_code == 403, (ruta, r.status_code)
    r = cajero.get("/cartera/depurar", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/cartera"
    r = admin.get("/cartera/depurar")
    assert r.status_code == 200 and "Depurar la cartera importada" in r.text
