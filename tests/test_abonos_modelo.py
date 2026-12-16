"""Abonos en Cartera: el modelo (app/services/abonos.py y la tabla pagos_creditos de m0018_abonos).

Una guía a crédito recibe «partes» de uno o varios pagos: su saldo es su valor menos lo abonado y queda pagada cuando
sus partes suman su valor (R1). Se revisan las expresiones SQL del módulo (ABONADO, SALDO, CON_ABONOS, abonado_al,
saldo_al y ES_ABONO), sus funciones (aplicar, repartir, recalcular, quitar_pago, mover_fecha y las lecturas) y las
invariantes I1 a I6 del diseño (abonos.revisar_invariantes) después de cada operación. Los datos se arman con SQL en
una base nueva: estas pruebas no dependen de las pantallas ni de los servicios que usan el módulo.
"""
from __future__ import annotations

import pytest

from app import db
from app.services import abonos, cartera, terceros
from app.util import ErrorValidacion

DIA = "2026-03-10"


class Datos:
    """Créditos y pagos de la base de la prueba, sin pasar por las pantallas (no confirma nada)."""

    def __init__(self, conn):
        self.conn = conn
        self.cuenta = db.escalar(conn, "SELECT id FROM cuentas WHERE clave = 'efectivo'")
        self.nombre_cuenta = db.escalar(conn, "SELECT nombre FROM cuentas WHERE id = ?", (self.cuenta,))
        self.envios = db.escalar(conn, "SELECT id FROM categorias WHERE clave = 'envios'")
        self.recaudo = db.escalar(conn, "SELECT id FROM categorias WHERE clave = 'recaudo'")

    def cliente(self, nombre: str) -> int:
        return terceros.obtener_o_crear(self.conn, nombre)

    def credito(self, valor: int, fecha: str = DIA, guia: str | None = None, tercero: int | None = None) -> int:
        return self.conn.execute(
            "INSERT INTO movimientos(fecha, tipo, valor, es_credito, categoria_id, guia, tercero_id) "
            "VALUES (?, 'ingreso', ?, 1, ?, ?, ?)", (fecha, valor, self.envios, guia, tercero)).lastrowid

    def pago(self, valor: int, fecha: str = DIA, origen: str = "cobro") -> int:
        return self.conn.execute(
            "INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, origen) "
            "VALUES (?, 'ingreso', ?, ?, ?, ?)", (fecha, self.cuenta, self.recaudo, valor, origen)).lastrowid

    def abonar(self, credito: int, valor: int, fecha: str = DIA) -> int:
        """Un pago de `valor` que le da todo a esa guía. Devuelve el pago."""
        pago = self.pago(valor, fecha)
        abonos.aplicar(self.conn, pago, [(credito, valor)])
        return pago

    def unido_sin_parte(self, credito: int, pago: int, fecha: str) -> None:
        """Crédito pagado como lo dejaba la versión anterior y lo deja la migración en lo que no recibe parte."""
        self.conn.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = ? WHERE id = ?", (pago, fecha, credito))

    def anular(self, pago: int) -> list[int]:
        """Lo que hace movimientos.anular con un pago (R6): quita sus partes y lo deja anulado."""
        sueltos = abonos.quitar_pago(self.conn, pago)
        self.conn.execute("UPDATE movimientos SET anulado = 1 WHERE id = ?", (pago,))
        return sueltos

    def estado(self, credito: int) -> tuple:
        return tuple(self.conn.execute("SELECT cobrado_en, pagado_con_id FROM movimientos WHERE id = ?",
                                       (credito,)).fetchone())

    def dado_por_pagado(self, credito: int) -> tuple:
        return tuple(self.conn.execute("SELECT cobrado_en, pagado_con_id, saldado_lote FROM movimientos WHERE id = ?",
                                       (credito,)).fetchone())

    def saldo(self, credito: int) -> int:
        return db.escalar(self.conn, f"SELECT {abonos.SALDO} FROM movimientos m WHERE m.id = ?", (credito,))

    def abonado(self, credito: int) -> int:
        return db.escalar(self.conn, f"SELECT {abonos.ABONADO} FROM movimientos m WHERE m.id = ?", (credito,))

    def partes(self) -> list[tuple]:
        return [tuple(r) for r in self.conn.execute(
            "SELECT pago_id, credito_id, valor, fecha FROM pagos_creditos ORDER BY pago_id, credito_id")]


@pytest.fixture
def d(conn) -> Datos:
    return Datos(conn)


def _cartera_al(conn, corte: str) -> tuple:
    """Lo que se debía al final del día `corte`: los créditos de informes.cartera_al, por su saldo a esa fecha (1.6)."""
    return tuple(conn.execute(f"""
        SELECT COUNT(*), COALESCE(SUM({abonos.saldo_al()}), 0) FROM movimientos m
        WHERE m.es_credito = 1 AND m.anulado = 0 AND m.fecha <= :corte
          AND (m.cobrado_en IS NULL OR m.cobrado_en > :corte)""", {"corte": corte}).fetchone())


# ---------------------------------------------------------------------------------------------------------------- R1
def test_saldo_es_el_valor_menos_lo_abonado(d):
    c = d.credito(30000, guia="G1")
    d.abonar(c, 10000, "2026-03-12")
    assert (d.abonado(c), d.saldo(c)) == (10000, 20000)
    assert d.estado(c) == (None, None)                                   # sigue pendiente
    assert abonos.saldos(d.conn, [c]) == {c: {"id": c, "valor": 30000, "abonado": 10000, "saldo": 20000,
                                              "fecha": DIA, "guia": "G1", "tercero_id": None}}
    assert abonos.resumen_credito(d.conn, c) == {"valor": 30000, "abonado": 10000, "saldo": 20000, "n_pagos": 1,
                                                 "primer_pago": "2026-03-12", "ultimo_pago": "2026-03-12",
                                                 "pendiente": True}
    sin_abonos = d.credito(8000)
    assert (d.abonado(sin_abonos), d.saldo(sin_abonos)) == (0, 8000)      # sin partes debe su valor
    assert abonos.resumen_credito(d.conn, sin_abonos)["n_pagos"] == 0
    assert abonos.resumen_credito(d.conn, d.pago(1000)) is None           # un pago no es una guía


def test_guia_pagada_cuando_las_partes_suman_su_valor(d):
    c = d.credito(30000, guia="G1")
    d.abonar(c, 10000, "2026-03-12")
    final = d.abonar(c, 20000, "2026-03-15")
    assert d.estado(c) == ("2026-03-15", final)
    assert (d.abonado(c), d.saldo(c)) == (30000, 0)
    assert abonos.saldos(d.conn, [c]) == {}                                # ya no está pendiente
    assert db.escalar(d.conn, f"SELECT COUNT(*) FROM movimientos m WHERE m.id = ? AND {cartera.PENDIENTE}", (c,)) == 0
    assert abonos.resumen_credito(d.conn, c) == {"valor": 30000, "abonado": 30000, "saldo": 0, "n_pagos": 2,
                                                 "primer_pago": "2026-03-12", "ultimo_pago": "2026-03-15",
                                                 "pendiente": False}
    # un solo pago por el valor completo la deja pagada, como hoy
    otra = d.credito(8000)
    pago = d.abonar(otra, 8000, "2026-03-11")
    assert d.estado(otra) == ("2026-03-11", pago)
    assert abonos.revisar_invariantes(d.conn) == []


def test_con_abonos_es_pendiente_con_partes(d):
    sin_partes = d.credito(10000)
    con_abonos = d.credito(10000)
    pagada = d.credito(10000)
    d.abonar(con_abonos, 4000)
    d.abonar(pagada, 4000)
    d.abonar(pagada, 6000)
    anulada = d.credito(10000)
    d.conn.execute("UPDATE movimientos SET anulado = 1 WHERE id = ?", (anulada,))
    ids = {r[0] for r in d.conn.execute(f"SELECT m.id FROM movimientos m WHERE {abonos.CON_ABONOS}")}
    assert ids == {con_abonos}
    assert sin_partes not in ids
    # la condición de pendiente es la de Cartera: abonos.py la escribe (no la importa: cartera.py importa
    # movimientos.py, que usa abonos.py) y aquí se revisa que sea la misma
    assert abonos.PENDIENTE == cartera.PENDIENTE
    assert cartera.PENDIENTE in abonos.CON_ABONOS


def test_pagado_con_es_el_pago_de_la_ultima_parte(d):
    c = d.credito(30000, fecha="2026-03-01")
    tarde = d.abonar(c, 10000, "2026-03-20")
    temprano = d.abonar(c, 20000, "2026-03-12")         # se registra después, con una fecha anterior
    assert d.estado(c) == ("2026-03-20", tarde)          # la última por fecha, no la última que se registró
    # con la misma fecha, la del pago de número mayor
    otra = d.credito(20000, fecha="2026-03-01")
    a, b = d.pago(10000, "2026-03-15"), d.pago(10000, "2026-03-15")
    abonos.aplicar(d.conn, b, [(otra, 10000)])
    abonos.aplicar(d.conn, a, [(otra, 10000)])
    assert d.estado(otra) == ("2026-03-15", b)
    # ES_ABONO: las partes que no terminaron de pagar su guía
    son_abono = {r[0] for r in d.conn.execute(
        f"SELECT pc.pago_id FROM pagos_creditos pc JOIN movimientos c ON c.id = pc.credito_id WHERE {abonos.ES_ABONO}")}
    assert son_abono == {temprano, a}
    assert abonos.revisar_invariantes(d.conn) == []


# ---------------------------------------------------------------------------------------------------------------- R2
def test_ninguna_parte_pasa_del_saldo(d):
    c = d.credito(10000, guia="G1")
    d.abonar(c, 4000)
    pago = d.pago(7000)
    with pytest.raises(ErrorValidacion) as e:
        abonos.aplicar(d.conn, pago, [(c, 7000)])
    assert str(e.value) == "A la guía G1 le tocan $ 7.000 y debe $ 6.000: no puede recibir más de lo que debe."
    # dos partes de la misma guía en un pago se suman antes de revisar
    with pytest.raises(ErrorValidacion, match=r"le tocan \$ 7\.000 y debe \$ 6\.000"):
        abonos.aplicar(d.conn, pago, [(c, 3500), {"credito_id": c, "valor": 3500}])
    assert d.abonado(c) == 4000                                            # no se guardó nada
    assert abonos.aplicar(d.conn, pago, [(c, 6000)]) == [c]                # justo el saldo: la paga
    assert d.estado(c) == (DIA, pago)
    # una guía que ya no está pendiente no recibe más (el texto de hoy, R19)
    otro = d.pago(1000)
    with pytest.raises(ErrorValidacion, match="^Algún crédito ya no está pendiente. Actualice la página.$"):
        abonos.aplicar(d.conn, otro, [(c, 1000)])
    # ni un pago anulado da partes, ni se aceptan valores negativos
    nueva = d.credito(5000)
    d.conn.execute("UPDATE movimientos SET anulado = 1 WHERE id = ?", (otro,))
    with pytest.raises(ErrorValidacion, match="^El pago ya no existe o fue anulado.$"):
        abonos.aplicar(d.conn, otro, [(nueva, 1000)])
    with pytest.raises(ErrorValidacion):
        abonos.aplicar(d.conn, d.pago(1000), [(nueva, -1)])
    assert d.saldo(nueva) == 5000
    assert abonos.revisar_invariantes(d.conn) == []


# ---------------------------------------------------------------------------------------------------------- R3 y R4
def test_repartir_de_la_mas_antigua_a_la_mas_reciente(d):
    a = d.credito(10000, fecha="2026-03-01", guia="A")
    b = d.credito(8000, fecha="2026-03-05", guia="B")
    c = d.credito(12000, fecha="2026-03-03", guia="C")
    e = d.credito(6000, fecha="2026-03-03", guia="E")             # el mismo día que C, número mayor: después
    d.abonar(b, 3000, "2026-03-06")                                 # B debe 5.000
    guias = abonos.saldos(d.conn, [b, e, c, a])
    assert list(guias) == [a, c, e, b]
    assert abonos.repartir(guias, 15000) == [(a, 10000), (c, 5000)]
    assert abonos.repartir(guias, 33000) == [(a, 10000), (c, 12000), (e, 6000), (b, 5000)]
    assert abonos.repartir(guias, 1) == [(a, 1)]
    # también con una lista de guías, en cualquier orden
    assert abonos.repartir(list(guias.values())[::-1], 25000) == [(a, 10000), (c, 12000), (e, 3000)]


def test_repartir_no_acepta_mas_de_lo_que_se_debe(d):
    a = d.credito(10000, fecha="2026-03-01")
    b = d.credito(20000, fecha="2026-03-02")
    d.abonar(b, 3000)
    guias = abonos.saldos(d.conn, [a, b])                           # deben 27.000
    with pytest.raises(ErrorValidacion) as e:
        abonos.repartir(guias, 27001)
    assert str(e.value) == ("El valor es mayor que lo que deben las guías marcadas ($ 27.000). Devuelva el cambio y "
                            "registre $ 27.000.")
    for valor in (0, -5000):
        with pytest.raises(ErrorValidacion, match="^Escriba un valor mayor que cero.$"):
            abonos.repartir(guias, valor)
    assert abonos.repartir(guias, 27000) == [(a, 10000), (b, 17000)]


# --------------------------------------------------------------------------------------------------------------- R13
def test_saldo_al_cuenta_solo_las_partes_hasta_esa_fecha(d):
    c = d.credito(60000, fecha="2026-07-15")
    d.abonar(c, 5000, "2026-08-10")
    septiembre = d.abonar(c, 7000, "2026-09-05")
    cierres = ("2026-07-14", "2026-07-31", "2026-08-31", "2026-09-30")
    assert [_cartera_al(d.conn, x) for x in cierres] == [(0, 0), (1, 60000), (1, 55000), (1, 48000)]
    d.abonar(c, 48000, "2026-10-01")
    assert _cartera_al(d.conn, "2026-09-30") == (1, 48000)        # lo de octubre no cambia el cierre de septiembre
    assert _cartera_al(d.conn, "2026-10-31") == (0, 0)            # en octubre la guía sale de la cartera
    assert db.escalar(d.conn, f"SELECT {abonos.abonado_al(':dia')} FROM movimientos m WHERE m.id = :id",
                      {"dia": "2026-09-04", "id": c}) == 5000
    # anular el pago de septiembre: la guía vuelve a deber 7.000 desde septiembre
    assert d.anular(septiembre) == [c]
    assert (d.saldo(c), d.estado(c)) == (7000, (None, None))
    assert [_cartera_al(d.conn, x) for x in ("2026-08-31", "2026-09-30", "2026-10-31")] == [
        (1, 55000), (1, 55000), (1, 7000)]
    assert abonos.revisar_invariantes(d.conn) == []


# --------------------------------------------------------------------------------------------------------------- R10
def test_recalcular_no_toca_una_guia_dada_por_pagada(d):
    cliente = d.cliente("Cliente de prueba")
    c = d.credito(20000, fecha="2026-03-01", guia="G9", tercero=cliente)
    abono = d.abonar(c, 5000, "2026-03-10")
    lote = cartera.dar_por_pagados(d.conn, "2026-03-20", "cliente", cliente)["lote"]
    assert d.dado_por_pagado(c) == ("2026-03-20", None, lote)
    assert abonos.recalcular(d.conn, [c]) == []
    assert d.dado_por_pagado(c) == ("2026-03-20", None, lote)
    # anular el abono: sigue dada por pagada y lo que ese pago le había dado queda dentro de lo dado por pagado (R6)
    assert d.anular(abono) == [c]
    assert d.dado_por_pagado(c) == ("2026-03-20", None, lote)
    assert d.abonado(c) == 0
    with pytest.raises(ErrorValidacion, match="ya no está pendiente"):
        abonos.aplicar(d.conn, d.pago(1000, "2026-03-21"), [(c, 1000)])
    assert abonos.revisar_invariantes(d.conn) == []


# --------------------------------------------------------------------------------------------------------------- R20
def test_unificar_clientes_no_cambia_saldos(d):
    uno, dos = d.cliente("Cliente Uno"), d.cliente("Cliente Dos")
    a = d.credito(10000, tercero=uno)
    b = d.credito(15000, tercero=dos)
    d.abonar(a, 4000)
    d.abonar(b, 5000)
    partes = d.partes()
    assert terceros.unificar(d.conn, uno, [dos]) == 1
    assert d.partes() == partes                                     # las partes son de guías y pagos, no de clientes
    assert (d.saldo(a), d.saldo(b)) == (6000, 10000)
    debe = db.escalar(d.conn, f"SELECT SUM({abonos.SALDO}) FROM movimientos m WHERE m.tercero_id = ? "
                              f"AND {abonos.PENDIENTE}", (uno,))
    assert debe == 16000


# ------------------------------------------------------------------------------------------------------- I1 a I6
def test_invariantes_despues_de_cada_operacion(d):
    cliente = d.cliente("Cliente Invariantes")
    a = d.credito(30000, "2026-03-01", "A", cliente)
    b = d.credito(20000, "2026-03-02", "B", cliente)
    c = d.credito(10000, "2026-03-03", "C")
    assert abonos.revisar_invariantes(d.conn) == []

    # aplicar: un pago para dos guías, una completa y la otra con abono
    p1 = d.pago(35000, "2026-03-05")
    assert abonos.aplicar(d.conn, p1, abonos.repartir(abonos.saldos(d.conn, [a, b]), 35000)) == [a, b]
    assert d.estado(a) == ("2026-03-05", p1) and d.saldo(b) == 15000
    assert abonos.revisar_invariantes(d.conn) == []
    p2 = d.abonar(b, 5000, "2026-03-08")
    p3 = d.abonar(b, 10000, "2026-03-09")
    assert d.estado(b) == ("2026-03-09", p3)
    assert abonos.revisar_invariantes(d.conn) == []

    # mover la fecha de un pago (actualizar cambia la del movimiento y abonos.mover_fecha la de sus partes)
    d.conn.execute("UPDATE movimientos SET fecha = '2026-03-12' WHERE id = ?", (p2,))
    assert abonos.mover_fecha(d.conn, p2, "2026-03-12") == [b]
    assert d.estado(b) == ("2026-03-12", p2)
    assert abonos.revisar_invariantes(d.conn) == []

    # anular un abono: la guía vuelve a deber lo que ese pago le dio y conserva los otros
    assert d.anular(p2) == [b]
    assert d.estado(b) == (None, None) and d.saldo(b) == 5000
    assert abonos.revisar_invariantes(d.conn) == []

    # anular un pago de varias guías
    assert d.anular(p1) == [a, b]
    assert (d.saldo(a), d.saldo(b)) == (30000, 10000)
    assert abonos.revisar_invariantes(d.conn) == []

    # dar por pagados, con un abono anterior a la fecha
    r = cartera.dar_por_pagados(d.conn, "2026-03-20", "todos")
    assert r["n"] == 3
    assert abonos.revisar_invariantes(d.conn) == []
    # una guía dada por pagada no queda con un abono posterior a esa fecha (I6, R8)
    with pytest.raises(ErrorValidacion) as e:
        abonos.mover_fecha(d.conn, p3, "2026-03-21")
    assert str(e.value) == ("La guía B se dio por pagada el 20/03/2026: este pago no puede quedar con una fecha "
                            "posterior.")
    # anular el abono de una guía dada por pagada: sigue dada por pagada
    assert d.anular(p3) == [b]
    assert d.dado_por_pagado(b)[0] == "2026-03-20"
    assert abonos.revisar_invariantes(d.conn) == []
    assert d.partes() == []


def test_revisar_invariantes_encuentra_lo_que_esta_mal(d):
    c = d.credito(10000, guia="G1")
    pago = d.abonar(c, 4000, "2026-03-12")
    d.conn.execute("UPDATE movimientos SET cobrado_en = '2026-03-12' WHERE id = ?", (c,))           # I2
    d.conn.execute("UPDATE pagos_creditos SET fecha = '2026-03-13' WHERE pago_id = ?", (pago,))      # I4
    problemas = abonos.revisar_invariantes(d.conn)
    assert any(p.startswith("I2") for p in problemas) and any(p.startswith("I4") for p in problemas)


# -------------------------------------------------------------------------------------- lecturas (R6, R8 y R17)
def test_partes_de_un_pago_dan_las_mismas_cifras_cada_vez(d):
    a = d.credito(30000, "2026-03-01", "A")
    b = d.credito(12000, "2026-03-02", "B")
    p1 = d.pago(20000, "2026-03-05")
    abonos.aplicar(d.conn, p1, [(a, 10000), (b, 10000)])

    def cifras(pago):
        return [(x["credito_id"], x["guia"], x["debia"], x["parte"], x["queda"], x["termino"])
                for x in abonos.partes_de_pago(d.conn, pago)]

    antes = cifras(p1)
    assert antes == [(a, "A", 30000, 10000, 20000, False), (b, "B", 12000, 10000, 2000, False)]
    p2 = d.pago(22000, "2026-03-09")
    abonos.aplicar(d.conn, p2, [(b, 2000), (a, 20000)])
    assert cifras(p2) == [(a, "A", 20000, 20000, 0, True), (b, "B", 2000, 2000, 0, True)]
    assert cifras(p1) == antes                                  # lo de un pago no cambia con los que vienen después
    assert [(x["pago_id"], x["fecha"], x["parte"], x["debia"], x["queda"], x["termino"], x["cuenta"], x["origen"])
            for x in abonos.partes_de_credito(d.conn, a)] == [
        (p1, "2026-03-05", 10000, 30000, 20000, False, d.nombre_cuenta, "cobro"),
        (p2, "2026-03-09", 20000, 20000, 0, True, d.nombre_cuenta, "cobro")]
    # un crédito pagado como lo dejaba la versión anterior (sin parte) se lee como pagado completo por ese pago
    vieja = d.credito(9000, "2026-03-01", "V")
    p3 = d.pago(9000, "2026-03-04", origen="importacion")
    d.unido_sin_parte(vieja, p3, "2026-03-04")
    assert cifras(p3) == [(vieja, "V", 9000, 9000, 0, True)]
    assert [(x["pago_id"], x["parte"], x["termino"]) for x in abonos.partes_de_credito(d.conn, vieja)] == [
        (p3, 9000, True)]
    assert abonos.resumen_credito(d.conn, vieja) == {"valor": 9000, "abonado": 9000, "saldo": 0, "n_pagos": 1,
                                                     "primer_pago": "2026-03-04", "ultimo_pago": "2026-03-04",
                                                     "pendiente": False}


def test_quitar_un_pago_suelta_tambien_los_creditos_que_lo_apuntan_sin_parte(d):
    vieja = d.credito(9000, "2026-03-01")
    con_abono = d.credito(10000, "2026-03-01")
    anterior = d.abonar(con_abono, 4000, "2026-03-02")
    pago = d.pago(15000, "2026-03-04")
    abonos.aplicar(d.conn, pago, [(con_abono, 6000)])
    d.unido_sin_parte(vieja, pago, "2026-03-04")
    assert abonos.quitar_pago(d.conn, pago) == sorted([vieja, con_abono])
    assert d.estado(vieja) == (None, None) and d.estado(con_abono) == (None, None)
    assert (d.saldo(vieja), d.saldo(con_abono)) == (9000, 6000)      # conserva el abono anterior
    assert [p[0] for p in d.partes()] == [anterior]
    assert abonos.quitar_pago(d.conn, pago) == []                    # otra vez no hace nada


def test_recalcular_no_toca_lo_que_la_migracion_dejo_sin_parte(d):
    """Un crédito que apunta a un pago sin tener partes (lo que la migración dejó como estaba) se sigue leyendo como
    hoy: recalcular no lo deja pendiente ni le quita el pago."""
    vieja = d.credito(9000, "2026-03-01")
    pago = d.pago(9000, "2026-03-04", origen="importacion")
    d.unido_sin_parte(vieja, pago, "2026-03-04")
    sin_cobrado = d.credito(6000, "2026-03-01")                      # apunta a un pago y sigue pendiente
    otro = d.pago(6000, "2026-03-05", origen="importacion")
    d.conn.execute("UPDATE movimientos SET pagado_con_id = ? WHERE id = ?", (otro, sin_cobrado))
    assert abonos.recalcular(d.conn, [vieja, sin_cobrado]) == []
    assert d.estado(vieja) == ("2026-03-04", pago) and d.estado(sin_cobrado) == (None, otro)
    assert _cartera_al(d.conn, "2026-03-31") == (1, 6000)


def test_mover_la_fecha_de_un_pago_mueve_sus_partes(d):
    c = d.credito(30000, "2026-03-01", "G1")
    p1 = d.abonar(c, 10000, "2026-03-10")
    p2 = d.abonar(c, 20000, "2026-03-15")
    assert d.estado(c) == ("2026-03-15", p2)
    d.conn.execute("UPDATE movimientos SET fecha = '2026-03-08' WHERE id = ?", (p2,))
    assert abonos.mover_fecha(d.conn, p2, "2026-03-08") == [c]
    assert d.partes() == [(p1, c, 10000, "2026-03-10"), (p2, c, 20000, "2026-03-08")]
    assert d.estado(c) == ("2026-03-10", p1)                         # ahora la última parte es la del 10
    assert abonos.revisar_invariantes(d.conn) == []
    # un pago que la migración dejó sin parte mueve cobrado_en de sus créditos, como hoy
    vieja = d.credito(5000, "2026-03-01")
    p3 = d.pago(5000, "2026-03-04")
    d.unido_sin_parte(vieja, p3, "2026-03-04")
    assert abonos.mover_fecha(d.conn, p3, "2026-03-06") == [vieja]
    assert d.estado(vieja) == ("2026-03-06", p3)
    # el día en que se dio por pagada la guía sí se puede
    cliente = d.cliente("Cliente Fecha")
    g = d.credito(20000, "2026-03-01", "G7", cliente)
    abono = d.abonar(g, 5000, "2026-03-10")
    cartera.dar_por_pagados(d.conn, "2026-03-20", "cliente", cliente)
    with pytest.raises(ErrorValidacion, match="^La guía G7 se dio por pagada el 20/03/2026: este pago no puede "):
        abonos.mover_fecha(d.conn, abono, "2026-03-21")
    assert abonos.mover_fecha(d.conn, abono, "2026-03-20") == [g]
    with pytest.raises(ErrorValidacion, match="no es válida"):
        abonos.mover_fecha(d.conn, abono, "20/03/2026")


def test_guia_de_cero_pesos_queda_pagada_con_el_pago_sin_parte(d):
    cero = d.credito(0, "2026-03-01")
    otra = d.credito(5000, "2026-03-01")
    pago = d.pago(5000, "2026-03-04")
    assert abonos.aplicar(d.conn, pago, [(cero, 0), (otra, 5000)]) == [cero, otra]
    assert d.estado(cero) == ("2026-03-04", pago) and d.estado(otra) == ("2026-03-04", pago)
    assert [p[1] for p in d.partes()] == [otra]                      # una parte siempre es mayor que 0
    assert abonos.revisar_invariantes(d.conn) == []
    assert abonos.quitar_pago(d.conn, pago) == [cero, otra]
    assert d.estado(cero) == (None, None)
    # una guía que debe y recibe $ 0 no entra en el pago
    p2 = d.pago(1000, "2026-03-05")
    assert abonos.aplicar(d.conn, p2, [(otra, 0), (cero, 0)]) == [cero]
    assert d.estado(otra) == (None, None)
