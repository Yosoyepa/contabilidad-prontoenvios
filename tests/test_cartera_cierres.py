"""La cartera de un mes cerrado no cambia (F14, hallazgo QA1-administradora-02).

La cartera al cierre de un mes cuenta las guías vendidas hasta su último día que seguían sin pagar ese día. Dar una guía
por pagada (o devolverla a pendiente) con una fecha anterior a un mes cerrado cambiaba esa cifra aunque el mes de la
fecha estuviera abierto: «Dar por pagados» hasta el 30/04/2025 con mayo de 2025 cerrado bajaba la cartera al 31 de mayo
de 703 guías a 302, y su «Deshacer» la volvía a subir, sin reabrir mayo. Lo mismo un pago de crédito fechado en abril o
unir un pago de abril con su crédito. Ahora cada una de esas operaciones revisa también los meses cerrados después de
su fecha: se rechaza con 423 (o se omite con el motivo) y la frase dice qué mes y qué hacer.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app import db
from app.services import cartera, informes, periodos, terceros
from app.services import movimientos as mv
from app.services.categorizar import Categorizador

HOY = date(2026, 12, 7)


def _cerrar(conn, anio, mes):
    with db.transaccion(conn):
        periodos.cerrar_mes(conn, anio, mes, None, hoy=HOY)
        conn.execute("UPDATE meses_cerrados SET cerrado_en = '2025-06-03 09:00:00' WHERE anio = ? AND mes = ?",
                     (anio, mes))


def _reabrir(conn, anio, mes):
    with db.transaccion(conn):
        periodos.reabrir_mes(conn, anio, mes, None, "prueba")


def _foto(conn):
    """Lo que dice la cartera al cierre de mayo y de junio de 2025, y lo que cambiaría en la base."""
    return {"mayo": informes.cartera_al(conn, "2025-05-31"), "junio": informes.cartera_al(conn, "2025-06-30"),
            "creditos": db.filas(conn, "SELECT id, cobrado_en, pagado_con_id, saldado_lote, tercero_id FROM movimientos "
                                       "WHERE es_credito = 1 ORDER BY id"),
            "categorias": db.filas(conn, "SELECT id, categoria_id FROM movimientos ORDER BY id"),
            "lotes": db.filas(conn, "SELECT lote, deshecho_en FROM cartera_lotes ORDER BY lote"),
            "bitacora": db.escalar(conn, "SELECT COUNT(*) FROM bitacora WHERE entidad = 'cartera'")}


@pytest.fixture
def abril(conn):
    """Guías a crédito de marzo y abril de 2025 que siguen sin pagar; una de abril tiene su venta posterior (el pago que
    ya aparece en los libros)."""
    envios = Categorizador(conn).id_por_clave("envios")
    efectivo = mv.cuentas_por_clave(conn)["efectivo"]
    with db.transaccion(conn):
        legal = terceros.obtener_o_crear(conn, "Acme Service")
        x = SimpleNamespace(conn=conn, legal=legal, efectivo=efectivo)
        x.marzo = mv.crear(conn, fecha="2025-03-10", tipo="ingreso", valor=5000, es_credito=True, guia="730000000001",
                           categoria_id=envios, origen="importacion")
        x.sin = mv.crear(conn, fecha="2025-04-02", tipo="ingreso", valor=10000, es_credito=True, guia="730000000002",
                         categoria_id=envios, origen="importacion")
        x.con = mv.crear(conn, fecha="2025-04-03", tipo="ingreso", valor=7000, es_credito=True, tercero_id=legal,
                         guia="730000000003", categoria_id=envios, origen="importacion")
        x.pago = mv.crear(conn, fecha="2025-04-20", tipo="ingreso", valor=7000, cuenta_id=efectivo,
                          guia="730000000003", categoria_id=envios, origen="importacion")
    return x


# ---------------------------------------------------------------------------------------------------------------------
# Dar por pagados los antiguos
# ---------------------------------------------------------------------------------------------------------------------
def test_dar_por_pagados_antes_de_un_mes_cerrado_no_cambia_su_cartera(abril):
    conn = abril.conn
    _cerrar(conn, 2025, 5)
    assert informes.cartera_al(conn, "2025-05-31") == {"fecha": "2025-05-31", "creditos": 3, "valor": 22000}
    antes = _foto(conn)

    v = cartera.vista_previa_saldar(conn, "2025-04-30", "sin_cliente")
    assert v["n"] == 2
    assert v["mes_cerrado"] == (
        "Mayo de 2025 está cerrado desde el 3 de junio y su cartera al cierre cuenta estas guías como pendientes. "
        "Para darlas por pagadas hasta el 30 de abril de 2025, la administradora debe reabrir el mes en Informes.")

    with pytest.raises(periodos.MesCerrado) as e:
        cartera.dar_por_pagados(conn, "2025-04-30", "sin_cliente")
    assert (e.value.anio, e.value.mes) == (2025, 5)
    assert str(e.value) == v["mes_cerrado"] and e.value.datos()["mensaje"] == v["mes_cerrado"]
    conn.rollback()
    assert _foto(conn) == antes


def test_dar_por_pagados_con_varios_meses_cerrados_despues(abril):
    conn = abril.conn
    _cerrar(conn, 2025, 5)
    _cerrar(conn, 2025, 6)
    v = cartera.vista_previa_saldar(conn, "2025-04-30", "todos")
    assert v["mes_cerrado"] == (
        "Mayo y junio de 2025 están cerrados y la cartera al cierre de esos meses cuenta estas guías como pendientes. "
        "Para darlas por pagadas hasta el 30 de abril de 2025, la administradora debe reabrir esos meses en Informes.")
    for m in (7, 8, 9):
        _cerrar(conn, 2025, m)
    with pytest.raises(periodos.MesCerrado) as e:
        cartera.dar_por_pagados(conn, "2025-04-30", "todos")
    assert str(e.value).startswith("Hay 5 meses cerrados entre mayo y septiembre de 2025 y la cartera al cierre de "
                                   "esos meses cuenta estas guías como pendientes.")
    assert e.value.meses == [(2025, m) for m in range(5, 10)]
    assert (e.value.anio, e.value.mes) == (2025, 5)
    conn.rollback()


def test_un_mes_cerrado_antes_de_la_fecha_no_estorba(abril):
    """Marzo cerrado: lo vendido en marzo sigue sin pagar al 31 de marzo aunque se dé por pagado el 30 de abril."""
    conn = abril.conn
    _cerrar(conn, 2025, 3)
    marzo = informes.cartera_al(conn, "2025-03-31")
    assert cartera.vista_previa_saldar(conn, "2025-04-30", "todos")["mes_cerrado"] is None
    with db.transaccion(conn):
        r = cartera.dar_por_pagados(conn, "2025-04-30", "todos")
    assert r["n"] == 3
    assert informes.cartera_al(conn, "2025-03-31") == marzo


def test_sin_guias_que_dar_por_pagadas_no_hay_nada_que_cambie(abril):
    conn = abril.conn
    _cerrar(conn, 2025, 5)
    assert cartera.vista_previa_saldar(conn, "2025-01-31", "todos")["mes_cerrado"] is None
    with db.transaccion(conn):
        assert cartera.dar_por_pagados(conn, "2025-01-31", "todos")["n"] == 0


def test_deshacer_dar_por_pagados_con_un_mes_cerrado_despues(abril):
    conn = abril.conn
    with db.transaccion(conn):
        r = cartera.dar_por_pagados(conn, "2025-04-30", "sin_cliente")
    _cerrar(conn, 2025, 5)
    antes = _foto(conn)
    with pytest.raises(periodos.MesCerrado) as e:
        cartera.deshacer_lote(conn, r["lote"])
    assert str(e.value) == ("Mayo de 2025 está cerrado desde el 3 de junio y en su cartera al cierre estas guías ya "
                            "estaban pagadas. Para deshacerlo, la administradora debe reabrir el mes en Informes.")
    conn.rollback()
    assert _foto(conn) == antes
    _reabrir(conn, 2025, 5)
    with db.transaccion(conn):
        assert cartera.deshacer_lote(conn, r["lote"])["n"] == 2


# ---------------------------------------------------------------------------------------------------------------------
# Pago de crédito
# ---------------------------------------------------------------------------------------------------------------------
def test_pago_de_credito_con_fecha_anterior_a_un_mes_cerrado(abril):
    conn = abril.conn
    _cerrar(conn, 2025, 5)
    antes = _foto(conn)
    with pytest.raises(periodos.MesCerrado) as e:
        cartera.cobrar(conn, [abril.sin], "2025-04-15", abril.efectivo)
    assert str(e.value) == (
        "Mayo de 2025 está cerrado desde el 3 de junio y su cartera al cierre cuenta esta guía como pendiente. "
        "Para registrar el pago con esa fecha, la administradora debe reabrir el mes en Informes; si no, use una fecha "
        "desde el 1 de junio de 2025.")
    conn.rollback()
    assert _foto(conn) == antes
    # después del último mes cerrado, sí (un crédito de abril se paga en junio)
    with db.transaccion(conn):
        cartera.cobrar(conn, [abril.sin], "2025-06-02", abril.efectivo)
    assert informes.cartera_al(conn, "2025-05-31") == antes["mayo"]


# ---------------------------------------------------------------------------------------------------------------------
# Depurar: unir un pago que ya aparece y soltarlo
# ---------------------------------------------------------------------------------------------------------------------
def test_unir_un_pago_anterior_a_un_mes_cerrado(abril):
    conn = abril.conn
    _cerrar(conn, 2025, 5)
    probables = cartera.pagos_probables(conn)
    (par,) = probables["marcados"]
    assert (par["credito_id"], par["pago_id"]) == (abril.con, abril.pago)
    frase = ("Mayo de 2025 está cerrado desde el 3 de junio y su cartera al cierre cuenta esta guía como pendiente. "
             "Para unirla con su pago, la administradora debe reabrir el mes en Informes.")
    assert par["mes_cerrado"] == frase
    assert probables["cerrados"] == {"n": 1, "mensaje": frase}        # la frase de la pantalla, para todos ellos
    antes = _foto(conn)
    with db.transaccion(conn):
        r = cartera.enlazar_pagos(conn, [{"credito_id": abril.con, "pago_id": abril.pago}])
    assert (r["unidos"], r["lote"]) == (0, None)
    assert r["omitidos"] == [{"credito_id": abril.con, "pago_id": abril.pago, "motivo": frase}]
    assert _foto(conn) == antes


def test_soltar_un_pago_unido_con_un_mes_cerrado_despues(abril):
    conn = abril.conn
    with db.transaccion(conn):
        r = cartera.enlazar_pagos(conn, [{"credito_id": abril.con, "pago_id": abril.pago}])
    assert r["unidos"] == 1
    _cerrar(conn, 2025, 6)
    antes = _foto(conn)
    for deshacer in (lambda: cartera.deshacer_enlace(conn, abril.con), lambda: cartera.deshacer_lote(conn, r["lote"])):
        with pytest.raises(periodos.MesCerrado) as e:
            deshacer()
        assert str(e.value).startswith("Junio de 2025 está cerrado desde el 3 de junio y en su cartera al cierre esta "
                                       "guía ya estaba pagada. Para deshacerlo,")
        conn.rollback()
        assert _foto(conn) == antes


# ---------------------------------------------------------------------------------------------------------------------
# Por la API: 423 con la frase y los datos del mes
# ---------------------------------------------------------------------------------------------------------------------
def test_api_rechaza_lo_que_cambia_la_cartera_de_un_mes_cerrado(admin, cuentas, sql):
    r = admin.post("/api/movimientos", json={"fecha": "2025-04-02", "tipo": "ingreso", "valor": 10000,
                                             "es_credito": True, "tercero_nombre": "Quien Sea", "guia": "740000000001"})
    assert r.status_code == 200, r.text
    credito = r.json()["id"]
    sql("UPDATE movimientos SET tercero_id = NULL WHERE id = ?", (credito,))          # como llegan del Excel
    assert admin.post("/api/meses/2025/5/cerrar", json={}).status_code == 200
    mayo = lambda: sql("SELECT COUNT(*) AS n FROM movimientos WHERE es_credito = 1 AND anulado = 0 "
                       "AND fecha <= '2025-05-31' AND (cobrado_en IS NULL OR cobrado_en > '2025-05-31')")[0]["n"]
    assert mayo() == 1

    v = admin.get("/api/cartera/saldar-historico/vista-previa", params={"hasta": "2025-04-30", "alcance": "sin_cliente"})
    assert v.status_code == 200 and v.json()["n"] == 1
    assert v.json()["mes_cerrado"].startswith("Mayo de 2025 está cerrado")

    r = admin.post("/api/cartera/saldar-historico", json={"hasta_fecha": "2025-04-30", "alcance": "sin_cliente"})
    assert r.status_code == 423, r.text
    cuerpo = r.json()
    assert (cuerpo["cerrado"], cuerpo["anio"], cuerpo["mes"]) == ("mes", 2025, 5)
    assert cuerpo["detail"] == cuerpo["mensaje"] == v.json()["mes_cerrado"]
    assert "esta guía como pendiente. Para darla por pagada hasta el 30 de abril de 2025" in cuerpo["detail"]

    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [credito], "fecha": "2025-04-15",
                                                "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 423 and r.json()["mes"] == 5
    assert mayo() == 1
    assert not sql("SELECT id FROM movimientos WHERE origen = 'cobro'")
