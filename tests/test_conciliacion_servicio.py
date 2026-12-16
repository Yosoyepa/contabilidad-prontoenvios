"""Comparación de la caja de un día con el reporte de Certipostal (F05): services/conciliacion.py, sin servidor web."""
from __future__ import annotations

import pytest

from app import db
from app.services import conciliacion as conc
from app.services import movimientos as mv
from app.services import periodos
from app.services import terceros
from app.util import ErrorValidacion

DIA = "2026-03-10"


@pytest.fixture
def cuentas(conn):
    return {r["clave"]: r["id"] for r in conn.execute("SELECT id, clave FROM cuentas WHERE clave IS NOT NULL")}


@pytest.fixture
def usuario(conn):
    with db.transaccion(conn):
        return conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('ana', 'Ana', 'x', 'admin')"
                            ).lastrowid


@pytest.fixture
def venta(conn, cuentas):
    def _venta(guia, valor=10000, fecha=DIA, credito=False, **extra):
        with db.transaccion(conn):
            if credito:
                tercero = terceros.obtener_o_crear(conn, f"Cliente {guia}")
                return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, es_credito=True, tercero_id=tercero,
                                guia=guia, **extra)
            return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, cuenta_id=cuentas["efectivo"], guia=guia,
                            **extra)
    return _venta


def guardar(conn, guias, fecha=DIA, **opciones):
    with db.transaccion(conn):
        return conc.guardar_reporte(conn, fecha, [{"guia": g, "valor": v} for g, v in guias], **opciones)


# ---------------------------------------------------------------------------------------------------- separar
def test_separar_guias_por_fecha():
    guias = [{"guia": "A1", "valor": 1, "fecha": DIA}, {"guia": "A2", "valor": 2, "fecha": None},
             {"guia": "A3", "valor": 3, "fecha": "2026-03-09"}, {"guia": "A4", "valor": 4, "fecha": "2026-03-09"},
             {"guia": "A5", "valor": 5, "fecha": "2026-03-11"}]
    del_dia, otros, sin_fecha = conc.separar(guias, DIA)
    assert [g["guia"] for g in del_dia] == ["A1", "A2"]
    assert {f: [g["guia"] for g in gs] for f, gs in otros.items()} == {"2026-03-09": ["A3", "A4"],
                                                                        "2026-03-11": ["A5"]}
    assert sin_fecha == 1


def test_distancia_entre_guias():
    assert conc.distancia("2936953601165", "2936953601165") == 0
    assert conc.distancia("2936953601165", "2936953401165") == 1          # una cifra distinta
    assert conc.distancia("2936953601165", "2936956301165") == 2          # dos cifras al revés
    assert conc.distancia("2936953601165", "293695360116") == 1           # le falta una cifra
    assert conc.distancia("2936953601165", "1111111111111") == 3          # muy distintas: tope + 1
    assert conc.distancia("12", "123456") == 3


# ------------------------------------------------------------------------------------------- guardar reporte
def test_guardar_reporte_suma_un_segundo_reporte_del_mismo_dia(conn, usuario):
    r = guardar(conn, [("G1", 10000), ("G2", 12000)], archivo="report_1.csv", usuario_id=usuario)
    assert r["guias"] == 2 and r["valor"] == 22000 and r["nuevas"] == 2 and r["archivos"] == ["report_1.csv"]
    r = guardar(conn, [("G2", 12000), ("G3", 8000)], archivo="report_2.csv", usuario_id=usuario)
    assert r["guias"] == 3 and r["valor"] == 30000 and r["nuevas"] == 1 and r["ya_estaban"] == 1
    assert r["archivos"] == ["report_1.csv", "report_2.csv"]
    fila = db.fila(conn, "SELECT * FROM conciliaciones WHERE fecha = ?", (DIA,))
    assert fila["guias_reporte"] == 3 and fila["valor_reporte"] == 30000 and fila["cargada_por"] == usuario
    assert db.escalar(conn, "SELECT COUNT(*) FROM bitacora WHERE accion = 'comparar_reporte'") == 2


def test_guardar_reporte_reemplazar_empieza_de_nuevo(conn):
    guardar(conn, [("G1", 10000), ("G2", 12000)], archivo="a.csv")
    r = guardar(conn, [("G9", 5000)], archivo="b.csv", reemplazar=True)
    assert r["guias"] == 1 and r["archivos"] == ["b.csv"]
    assert [x[0] for x in conn.execute("SELECT guia FROM conciliacion_guias WHERE fecha = ?", (DIA,))] == ["G9"]


def test_valor_cero_no_pisa_el_valor_que_ya_traia(conn):
    guardar(conn, [("G1", 10000)])
    guardar(conn, [("G1", 0), (" g2 ", None)])
    valores = dict(conn.execute("SELECT guia, valor FROM conciliacion_guias WHERE fecha = ?", (DIA,)).fetchall())
    assert valores == {"G1": 10000, "G2": 0}          # la guía se normaliza como en la caja


def test_reporte_sin_guias_no_se_guarda(conn):
    with pytest.raises(ErrorValidacion):
        guardar(conn, [("", 1000)])
    assert db.escalar(conn, "SELECT COUNT(*) FROM conciliaciones") == 0


# -------------------------------------------------------------------------------------------------- comparar
def test_sin_reporte_el_dia_queda_sin_comparar(conn, venta):
    venta("G1")
    r = conc.comparar(conn, DIA)
    assert r["estado"] == "sin_comparar" and r["conciliacion"] is None
    assert r["totales"]["caja"] == {"guias": 1, "valor": 10000}
    assert conc.estado_dia(conn, DIA) == "sin_comparar"


def test_la_caja_coincide_con_el_reporte(conn, venta):
    venta("G1", 10000)
    venta("G2", 12000, credito=True)                   # las ventas a crédito también son del día
    guardar(conn, [("G1", 10000), ("G2", 12000)])
    r = conc.comparar(conn, DIA)
    assert r["estado"] == "coincide" and r["n_diferencias"] == 0
    assert r["faltan"] == [] and r["solo_en_caja"] == [] and r["valor_distinto"] == [] and r["otro_dia"] == []
    assert r["totales"] == {"reporte": {"guias": 2, "valor": 22000}, "caja": {"guias": 2, "valor": 22000},
                            "encima": {"guias": 0, "valor": 0}, "diferencia": {"guias": 0, "valor": 0}}
    assert r["por_encima"] == []
    assert conc.estado_dia(conn, DIA) == "coincide"


def test_las_tres_listas_de_diferencias(conn, venta, sql_catalogo):
    sql_catalogo("G3", destino="Ipiales, Nariño", destinatario="Luz", remitente="Pedro", orden="77")
    venta("G1", 10000)
    venta("G2", 12000)
    venta("X9", 7000)
    guardar(conn, [("G1", 10000), ("G2", 15000), ("G3", 9000)])
    r = conc.comparar(conn, DIA)
    assert r["estado"] == "diferencias" and r["n_diferencias"] == 3
    assert [(f["guia"], f["valor"], f["destino"], f["remitente"], f["orden"]) for f in r["faltan"]] == [
        ("G3", 9000, "Ipiales, Nariño", "Pedro", "77")]
    assert [(s["guia"], s["valor"]) for s in r["solo_en_caja"]] == [("X9", 7000)]
    assert r["solo_en_caja"][0]["movimiento"]["id"]                 # para «Ver» (editor de movimiento)
    d = r["valor_distinto"][0]
    assert (d["guia"], d["valor_caja"], d["valor_reporte"]) == ("G2", 12000, 15000) and d["movimiento"]["id"]
    assert r["totales"]["diferencia"] == {"guias": 0, "valor": 34000 - 29000}


def test_cobrar_por_encima_del_reporte_no_es_diferencia(conn, venta):
    """En los reportes reales de la oficina, 2.083 de 3.182 guías que también estaban en la caja se cobraron por
    encima del «Total» del reporte (la tarifa de Certipostal: 3.000 la notificación que la oficina cobra 10.000), y
    solo 9 por debajo. Por debajo sí es diferencia («Con valor distinto»); por encima va aparte y no cuenta."""
    venta("G1", 10000)
    venta("G2", 13000)
    venta("G3", 9000)
    guardar(conn, [("G1", 3000), ("G2", 3000), ("G3", 12000)])
    r = conc.comparar(conn, DIA)
    assert [(v["guia"], v["valor_caja"], v["valor_reporte"]) for v in r["valor_distinto"]] == [("G3", 9000, 12000)]
    assert [(v["guia"], v["valor_caja"], v["valor_reporte"]) for v in r["por_encima"]] == [
        ("G2", 13000, 3000), ("G1", 10000, 3000)]                  # primero la que más se aleja
    assert r["por_encima"][0]["movimiento"]["id"]                   # «Ver» abre la venta
    assert r["estado"] == "diferencias" and r["n_diferencias"] == 1
    assert r["totales"]["reporte"] == {"guias": 3, "valor": 18000}
    assert r["totales"]["caja"] == {"guias": 3, "valor": 32000}
    assert r["totales"]["encima"] == {"guias": 2, "valor": 17000}
    # la diferencia descuenta lo cobrado por encima: queda lo que hay que revisar (G3, 3.000)
    assert r["totales"]["diferencia"] == {"guias": 0, "valor": 3000}


def test_solo_por_encima_del_reporte_la_caja_coincide(conn, venta):
    venta("G1", 10000)
    venta("G2", 3000)
    guardar(conn, [("G1", 3000), ("G2", 3000)])
    r = conc.comparar(conn, DIA)
    assert r["estado"] == "coincide" and r["n_diferencias"] == 0 and r["valor_distinto"] == []
    assert [v["guia"] for v in r["por_encima"]] == ["G1"]
    assert r["totales"]["diferencia"] == {"guias": 0, "valor": 0}
    assert conc.estado_dia(conn, DIA) == "coincide"
    assert conc.resumen(conn, DIA, DIA)[DIA] == {"estado": "coincide", "diferencias": 0, "guias_reporte": 2,
                                                 "observacion": False}


def test_no_cuentan_los_anulados_ni_los_pagos_de_credito(conn, venta, cuentas):
    mid = venta("G1")
    with db.transaccion(conn):
        mv.anular(conn, mid, "prueba")
        recaudo = db.escalar(conn, "SELECT id FROM categorias WHERE clave = 'recaudo'")
        mv.crear(conn, fecha=DIA, tipo="ingreso", valor=5000, cuenta_id=cuentas["efectivo"], categoria_id=recaudo,
                 guia="G7")
    guardar(conn, [("G1", 10000)])
    r = conc.comparar(conn, DIA)
    assert [f["guia"] for f in r["faltan"]] == ["G1"] and r["solo_en_caja"] == []
    assert r["totales"]["caja"] == {"guias": 0, "valor": 0}


def test_guia_registrada_dos_veces_en_el_dia(conn, venta):
    venta("G1")
    venta("G1")
    guardar(conn, [("G1", 10000)])
    r = conc.comparar(conn, DIA)
    assert [(s["guia"], s["repetida"]) for s in r["solo_en_caja"]] == [("G1", True)]
    assert r["estado"] == "diferencias"


def test_valor_cero_en_el_reporte_no_compara_el_valor(conn, venta):
    venta("G1", 10000)
    guardar(conn, [("G1", 0)])
    r = conc.comparar(conn, DIA)
    assert r["estado"] == "coincide"
    # sin valor en el reporte no hay diferencia de valor (antes salía − $ 10.000 junto a «Coincide»)
    assert r["totales"]["diferencia"] == {"guias": 0, "valor": 0}


def test_posible_error_de_digitacion(conn, venta):
    venta("2936953401165", 10000)                       # se escribió un 4 en lugar de un 6
    venta("2936950001165", 12000)
    guardar(conn, [("2936953601165", 10000), ("2936950001165", 12000)])
    r = conc.comparar(conn, DIA)
    assert r["faltan"][0]["parecida"] == "2936953401165"
    assert r["solo_en_caja"][0]["parecida"] == "2936953601165"
    assert r["n_diferencias"] == 1                     # el par cuenta como una sola diferencia
    assert [(p["reporte"], p["caja"]) for p in r["parecidas"]] == [("2936953601165", "2936953401165")]


def test_parecidas_con_otro_valor_no_se_juntan(conn, venta):
    venta("2936953401165", 10000)
    guardar(conn, [("2936953601165", 12000)])
    r = conc.comparar(conn, DIA)
    assert r["faltan"][0]["parecida"] is None and r["parecidas"] == [] and r["n_diferencias"] == 2


def test_guias_de_otro_dia_van_aparte_y_no_cuentan(conn, venta):
    venta("G1", 10000, fecha="2026-03-09")             # del reporte de hoy, registrada ayer
    venta("G5", 8000)                                    # registrada hoy, está en el reporte de ayer
    guardar(conn, [("G5", 8000)], fecha="2026-03-09")
    guardar(conn, [("G1", 10000)])
    r = conc.comparar(conn, DIA)
    assert r["estado"] == "coincide" and r["faltan"] == [] and r["solo_en_caja"] == []
    lados = {(o["guia"], o["lado"], o["fecha"]) for o in r["otro_dia"]}
    assert lados == {("G1", "reporte", "2026-03-09"), ("G5", "caja", "2026-03-09")}
    assert conc.estado_dia(conn, "2026-03-09") == "coincide"
    # tampoco cuentan en la diferencia (antes: $ 2.000 de diferencia junto a «Coincide»)
    assert r["totales"]["reporte"] == {"guias": 1, "valor": 10000} and r["totales"]["caja"] == {"guias": 1, "valor": 8000}
    assert r["totales"]["diferencia"] == {"guias": 0, "valor": 0}


def test_guia_del_reporte_en_la_caja_de_otro_dia_no_es_diferencia(conn, venta):
    venta("G1", 10000)
    venta("G2", 12000, fecha="2026-03-09")             # del reporte de hoy, registrada ayer
    guardar(conn, [("G1", 10000), ("G2", 12000)])
    r = conc.comparar(conn, DIA)
    assert r["estado"] == "coincide" and [o["guia"] for o in r["otro_dia"]] == ["G2"]
    # antes: «El reporte trae 1 guía más» y $ 12.000 de diferencia con la caja que coincide
    assert r["totales"]["diferencia"] == {"guias": 0, "valor": 0}


def test_la_diferencia_es_la_suma_de_las_listas(conn, venta):
    """Diferencia = lo que falta en la caja + lo cobrado por debajo − lo que sobra en la caja."""
    venta("G1", 10000)
    venta("G2", 6000)                                    # el reporte dice 7.000: 1.000 por debajo
    venta("G3", 20000)                                   # el reporte dice 3.000: por encima, no cuenta
    venta("X1", 4000)                                    # sobra
    venta("G9", 5000, fecha="2026-03-09")              # del reporte de hoy, en la caja de ayer: no cuenta
    guardar(conn, [("G1", 10000), ("G2", 7000), ("G3", 3000), ("G4", 9000), ("G9", 5000)])
    r = conc.comparar(conn, DIA)
    assert r["n_diferencias"] == 3                       # G4 falta, G2 por debajo, X1 sobra
    assert r["totales"]["diferencia"] == {"guias": 0, "valor": 9000 + 1000 - 4000}


def test_pista_del_catalogo_para_una_guia_que_sobra(conn, venta, sql_catalogo):
    sql_catalogo("G8", fecha="2026-03-07")
    venta("G8")
    guardar(conn, [("G1", 10000)])
    r = conc.comparar(conn, DIA)
    assert r["solo_en_caja"][0]["fecha_catalogo"] == "2026-03-07"


def test_resumen_de_un_rango(conn, venta):
    venta("G1")
    guardar(conn, [("G1", 10000)])
    venta("G2", fecha="2026-03-11")
    guardar(conn, [("G2", 10000), ("G3", 5000)], fecha="2026-03-11")
    r = conc.resumen(conn, "2026-03-01", "2026-03-31")
    assert r["2026-03-10"]["estado"] == "coincide" and r["2026-03-10"]["diferencias"] == 0
    assert r["2026-03-11"]["estado"] == "diferencias" and r["2026-03-11"]["diferencias"] == 1
    assert "2026-03-12" not in r


def test_pista_de_fecha_de_un_reporte_sin_fecha(conn, venta):
    for g in ("G1", "G2", "G3"):
        venta(g, fecha="2026-03-09")
    venta("G9")
    sin_fecha = [{"guia": g, "valor": 10000} for g in ("G1", "G2", "G3", "G4")]
    assert conc.pista_de_fecha(conn, DIA, sin_fecha) == {"fecha": "2026-03-09", "guias": 3, "total": 4}
    assert conc.pista_de_fecha(conn, "2026-03-09", sin_fecha) is None      # es su día
    assert conc.pista_de_fecha(conn, DIA, sin_fecha[:2]) is None              # muy pocas para decir algo
    assert conc.pista_de_fecha(conn, DIA, [{"guia": g, "valor": 1} for g in ("G9", "G5", "G6", "G7")]) is None


# ------------------------------------------------------------------------------------------------ observacion
def test_observacion_y_quitar(conn, usuario):
    with pytest.raises(ErrorValidacion):
        with db.transaccion(conn):
            conc.guardar_observacion(conn, DIA, "Sin reporte todavía", usuario)
    guardar(conn, [("G1", 10000)])
    with db.transaccion(conn):
        conc.guardar_observacion(conn, DIA, "  La guía G1 se anuló en la plataforma.  ", usuario)
    c = conc.comparar(conn, DIA)["conciliacion"]
    assert c["observaciones"] == "La guía G1 se anuló en la plataforma." and c["revisada_por_nombre"] == "Ana"
    with pytest.raises(ErrorValidacion):
        with db.transaccion(conn):
            conc.guardar_observacion(conn, DIA, "x" * 501, usuario)
    with db.transaccion(conn):
        assert conc.quitar(conn, DIA, usuario) is True
    assert conc.estado_dia(conn, DIA) == "sin_comparar"
    assert db.escalar(conn, "SELECT COUNT(*) FROM conciliacion_guias") == 0
    acciones = [r[0] for r in conn.execute("SELECT accion FROM bitacora ORDER BY id")]
    assert "observacion_reporte" in acciones and "quitar_comparacion" in acciones


# ------------------------------------------------------------------------------------------------ mes cerrado
def test_mes_cerrado_no_deja_cambiar_la_comparacion(conn, usuario, venta):
    guardar(conn, [("G1", 10000)])
    with db.transaccion(conn):
        conn.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_por) VALUES (2026, 3, ?)", (usuario,))
    for accion in (lambda: conc.guardar_reporte(conn, DIA, [{"guia": "G2", "valor": 1}]),
                   lambda: conc.guardar_observacion(conn, DIA, "x", usuario),
                   lambda: conc.quitar(conn, DIA, usuario),
                   lambda: conc.agregar(conn, DIA, [{"guia": "G1", "valor": 10000, "cuenta_id": 1}], usuario)):
        with pytest.raises(periodos.MesCerrado):
            with db.transaccion(conn):
                accion()
    assert conc.comparar(conn, DIA)["estado"] == "diferencias"     # leer sí se puede


# -------------------------------------------------------------------------------------------- agregar guías
def test_agregar_las_que_faltan(conn, usuario, cuentas, sql_catalogo):
    sql_catalogo("G1", destino="Túquerres, Nariño", destinatario="Rosa", remitente="Notaría 2", orden="501")
    guardar(conn, [("G1", 10000), ("G2", 12000), ("G3", 9000)])
    with db.transaccion(conn):
        r = conc.agregar(conn, DIA, [{"guia": "G1", "valor": 10000, "cuenta_id": cuentas["nequi1"]},
                                     {"guia": "G2", "valor": 12500, "es_credito": True, "cliente": "Notaría 2"}],
                         usuario, token="lote-prueba-1")
    assert r["creados"] == 2 and r["omitidos"] == [] and r["valor"] == 22500
    m1 = db.fila(conn, "SELECT m.*, k.clave FROM movimientos m JOIN categorias k ON k.id = m.categoria_id "
                       "WHERE guia = 'G1'")
    assert (m1["origen"], m1["clave"], m1["cuenta_id"], m1["destino"], m1["destinatario"], m1["orden"]) == (
        "reporte", "envios", cuentas["nequi1"], "Túquerres, Nariño", "Rosa", "501")
    m2 = db.fila(conn, "SELECT m.*, t.nombre FROM movimientos m JOIN terceros t ON t.id = m.tercero_id "
                       "WHERE guia = 'G2'")
    assert m2["es_credito"] == 1 and m2["valor"] == 12500 and m2["nombre"] == "Notaría 2"
    assert db.escalar(conn, "SELECT COUNT(*) FROM bitacora WHERE accion = 'agregar_del_reporte'") == 1
    # el mismo envío otra vez (doble clic, reintento): no duplica
    with db.transaccion(conn):
        r = conc.agregar(conn, DIA, [{"guia": "G1", "valor": 10000, "cuenta_id": cuentas["nequi1"]},
                                     {"guia": "G2", "valor": 12500, "es_credito": True, "cliente": "Notaría 2"}],
                         usuario, token="lote-prueba-1")
    assert r["creados"] == 2 and db.escalar(conn, "SELECT COUNT(*) FROM movimientos") == 2
    # otro envío con una guía ya registrada: se omite
    with db.transaccion(conn):
        r = conc.agregar(conn, DIA, [{"guia": "G1", "valor": 10000, "cuenta_id": cuentas["efectivo"]}], usuario,
                         token="lote-prueba-2")
    assert r["creados"] == 0 and r["omitidos"] == ["G1"]
    assert conc.comparar(conn, DIA)["faltan"][0]["guia"] == "G3"


def test_agregar_revisa_cada_guia(conn, usuario, cuentas, sql_catalogo):
    sql_catalogo("G2", remitente="Juzgado 3")
    guardar(conn, [("G1", 10000), ("G2", 12000)])
    casos = [([{"guia": "G1", "valor": 0, "cuenta_id": cuentas["efectivo"]}], "no tiene valor"),
             ([{"guia": "G1", "valor": 10000}], "forma de pago"),
             ([{"guia": "G9", "valor": 10000, "cuenta_id": cuentas["efectivo"]}], "no está en el reporte"),
             ([], "Marque al menos una guía")]
    for guias, frase in casos:
        with pytest.raises(ErrorValidacion, match=frase):
            with db.transaccion(conn):
                conc.agregar(conn, DIA, guias, usuario)
    with db.transaccion(conn):                         # a crédito sin cliente: el remitente del reporte
        conc.agregar(conn, DIA, [{"guia": "G2", "valor": 12000, "es_credito": True}], usuario)
    assert db.escalar(conn, "SELECT t.nombre FROM movimientos m JOIN terceros t ON t.id = m.tercero_id") == "Juzgado 3"
    with pytest.raises(ErrorValidacion, match="escriba el cliente"):
        with db.transaccion(conn):
            conc.agregar(conn, DIA, [{"guia": "G1", "valor": 10000, "es_credito": True}], usuario)
    assert db.escalar(conn, "SELECT COUNT(*) FROM movimientos") == 1


# --------------------------------------------------------------------------------------- corregir desde ahí
def test_usar_el_valor_del_reporte(conn, usuario, venta):
    mid = venta("G1", 12000)
    guardar(conn, [("G1", 15000)])
    with db.transaccion(conn):
        m = conc.usar_valor(conn, DIA, mid, usuario)
    assert m["valor"] == 15000 and conc.estado_dia(conn, DIA) == "coincide"
    assert db.escalar(conn, "SELECT COUNT(*) FROM bitacora WHERE accion = 'editar' AND entidad_id = ?", (mid,)) == 1
    otra = venta("G2", 5000, fecha="2026-03-11")
    with pytest.raises(ErrorValidacion):
        with db.transaccion(conn):
            conc.usar_valor(conn, DIA, otra, usuario)       # no es de ese día


def test_usar_el_numero_del_reporte(conn, usuario, venta, sql_catalogo):
    sql_catalogo("2936953601165", destino="Pasto, Nariño")
    mid = venta("2936953401165", 10000)
    guardar(conn, [("2936953601165", 10000)])
    with db.transaccion(conn):
        m = conc.usar_guia(conn, DIA, mid, "2936953601165", usuario)
    assert m["guia"] == "2936953601165" and m["destino"] == "Pasto, Nariño"
    assert conc.estado_dia(conn, DIA) == "coincide"
    # si el número del reporte ya está registrado en otra venta, no se cambia
    otra = venta("2936953401166", 9000)
    guardar(conn, [("2936953401165", 9000)])
    venta("2936953401165", 9000, fecha="2026-03-01")
    with pytest.raises(ErrorValidacion, match="ya está registrada"):
        with db.transaccion(conn):
            conc.usar_guia(conn, DIA, otra, "2936953401165", usuario)


# ------------------------------------------------------------------------------------------------- fixtures
@pytest.fixture
def sql_catalogo(conn):
    def _guia(guia, **datos):
        columnas = ["guia", *datos]
        with db.transaccion(conn):
            conn.execute(f"INSERT INTO guias_plataforma({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))})",
                         [guia, *datos.values()])
    return _guia
