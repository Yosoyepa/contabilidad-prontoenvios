"""Migración m0018_abonos (abonos en Cartera, diseño 1.7): no cambia ninguna cifra.

Se arma una base como la dejaba la versión anterior del programa (todas las migraciones menos m0018) con lo que puede
traer una base de verdad: pagos de Cartera de una y de varias guías; uniones de «Depurar la cartera», dos por otro
valor (un pago de 12.000 unido a un crédito de 10.000 y la venta de 60.000 unida a la guía de 61.200); créditos dados
por pagados; un pago anulado que soltó su crédito; lo que la migración deja sin parte (un crédito con pagado_con_id y
sin cobrado_en, un crédito anulado con pagado_con_id, un pago anulado al que todavía apunta un crédito, un crédito dado
por pagado que todavía apunta a un pago, un «pago» que es un gasto y una guía de $ 0); un mes cerrado y guías sin
cliente. Antes de actualizar se calculan las cifras con las fórmulas de hoy, escritas aquí; después, con las de
app/services/abonos.py (saldo y saldo a una fecha, diseño 1.6): deben ser las mismas.

test_m0018_en_una_copia_de_la_base_real hace lo mismo con una copia de la base real (diseño 1.8). Solo corre si la
variable de entorno ABONOS_COPIA_BASE lleva a una copia (nunca a la carpeta datos del programa): la vuelve a copiar en
la carpeta temporal de la prueba, leyéndola sin cambiarla, y escribe solo totales.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import db, migraciones
from app.config import APP_DIR
from app.services import abonos
from app.util import formato_pesos, hoy_local

M0018 = "m0018_abonos"
HOY = "2026-04-30"
PEND = "m.es_credito = 1 AND m.anulado = 0 AND m.cobrado_en IS NULL"      # cartera.PENDIENTE de la versión anterior


@pytest.fixture
def anterior(tmp_path, monkeypatch):
    """Base de la versión anterior (todas las migraciones menos m0018). .datos(armar) escribe en ella; .actualizar() la
    abre con este programa (aplica m0018, como al instalar)."""
    reales = migraciones.descubrir()
    assert M0018 in [m.nombre for m in reales]
    monkeypatch.setattr(migraciones, "descubrir", lambda: [m for m in reales if m.nombre != M0018])
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)

    def datos(armar, *, llaves: bool = True):
        with closing(db.conectar(ruta)) as c:
            if not llaves:
                c.execute("PRAGMA foreign_keys = OFF")
            with db.transaccion(c):
                return armar(c)

    def actualizar():
        monkeypatch.setattr(migraciones, "descubrir", lambda: list(reales))
        db.inicializar(ruta)

    return SimpleNamespace(ruta=ruta, datos=datos, actualizar=actualizar)


def _ids_de(c: sqlite3.Connection) -> SimpleNamespace:
    def una(sql):
        return c.execute(sql).fetchone()[0]

    return SimpleNamespace(cuenta=una("SELECT id FROM cuentas WHERE clave = 'efectivo'"),
                           envios=una("SELECT id FROM categorias WHERE clave = 'envios'"),
                           recaudo=una("SELECT id FROM categorias WHERE clave = 'recaudo'"),
                           gastos=una("SELECT id FROM categorias WHERE clave = 'otros_gastos'"))


def _escenario(c: sqlite3.Connection) -> SimpleNamespace:
    """Lo que puede traer una base de la versión anterior (ver el comentario del módulo). Devuelve los números."""
    k = _ids_de(c)
    c.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (1, 'admin', 'Administradora', 'x', "
              "'admin')")
    uno = c.execute("INSERT INTO terceros(nombre, nombre_norm) VALUES ('Cliente Uno', 'CLIENTE UNO')").lastrowid
    dos = c.execute("INSERT INTO terceros(nombre, nombre_norm) VALUES ('Cliente Dos', 'CLIENTE DOS')").lastrowid

    def credito(fecha, valor, tercero, guia):
        return c.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, categoria_id, tercero_id, guia, "
                         "creado_por) VALUES (?, 'ingreso', ?, 1, ?, ?, ?, 1)",
                         (fecha, valor, k.envios, tercero, guia)).lastrowid

    def pago(fecha, valor, origen="cobro", tipo="ingreso", categoria=None):
        return c.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, origen, creado_por) "
                         "VALUES (?, ?, ?, ?, ?, ?, 1)",
                         (fecha, tipo, k.cuenta, categoria or k.recaudo, valor, origen)).lastrowid

    def pagar(credito_id, pago_id, cobrado_en):
        c.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = ? WHERE id = ?",
                  (pago_id, cobrado_en, credito_id))

    x = SimpleNamespace(uno=uno, dos=dos)
    # Pagos de Cartera: uno de una guía y uno de tres
    x.c1 = credito("2026-01-05", 15000, uno, "G1")
    x.p1 = pago("2026-01-20", 15000)
    pagar(x.c1, x.p1, "2026-01-20")
    x.c2, x.c3 = credito("2026-01-10", 10000, uno, "G2"), credito("2026-01-12", 12000, uno, "G3")
    x.c4 = credito("2026-01-15", 8000, dos, "G4")
    x.p2 = pago("2026-02-03", 30000)
    for cid in (x.c2, x.c3, x.c4):
        pagar(cid, x.p2, "2026-02-03")
    # Uniones de Depurar, las dos por otro valor
    x.c5 = credito("2026-02-01", 10000, dos, "G5")
    x.v1 = pago("2026-02-10", 12000, origen="importacion")
    pagar(x.c5, x.v1, "2026-02-10")
    x.c6 = credito("2026-02-05", 61200, None, "G6")
    x.v2 = pago("2026-02-20", 60000, origen="importacion")
    pagar(x.c6, x.v2, "2026-02-20")
    c.execute("INSERT INTO cartera_lotes(lote, tipo, resumen, creado_por) VALUES ('E-PRUEBA', 'enlazar', '{}', 1)")
    c.executemany("INSERT INTO cartera_enlaces(credito_id, pago_id, categoria_antes, lote, creado_por) "
                  "VALUES (?, ?, ?, 'E-PRUEBA', 1)", [(x.c5, x.v1, k.envios), (x.c6, x.v2, k.envios)])
    # Dados por pagados
    x.c7, x.c8 = credito("2026-01-08", 5000, uno, "G7"), credito("2026-01-09", 7000, None, "G8")
    c.execute("INSERT INTO cartera_lotes(lote, tipo, resumen, creado_por) VALUES ('S-PRUEBA', 'saldar', '{}', 1)")
    c.execute("UPDATE movimientos SET cobrado_en = '2026-02-28', saldado_lote = 'S-PRUEBA' WHERE id IN (?, ?)",
              (x.c7, x.c8))
    # Un pago anulado que soltó su crédito (PE-31)
    x.c9 = credito("2026-02-25", 9000, dos, "G9")
    x.p3 = pago("2026-03-02", 9000)
    c.execute("UPDATE movimientos SET anulado = 1, creditos_soltados = ? WHERE id = ?", (f"[{x.c9}]", x.p3))
    # Lo que la migración deja sin parte
    x.c10 = credito("2026-03-01", 6000, uno, "G10")                 # pagado_con_id sin cobrado_en: pendiente
    x.p4 = pago("2026-03-05", 6000)
    c.execute("UPDATE movimientos SET pagado_con_id = ? WHERE id = ?", (x.p4, x.c10))
    x.c11 = credito("2026-03-03", 4000, dos, "G11")                 # crédito anulado con pagado_con_id
    x.p5 = pago("2026-03-06", 4000)
    pagar(x.c11, x.p5, "2026-03-06")
    c.execute("UPDATE movimientos SET anulado = 1 WHERE id = ?", (x.c11,))
    x.c12 = credito("2026-03-04", 3000, None, "G12")                # pago anulado al que todavía apunta
    x.p6 = pago("2026-03-07", 3000)
    pagar(x.c12, x.p6, "2026-03-07")
    c.execute("UPDATE movimientos SET anulado = 1 WHERE id = ?", (x.p6,))
    x.c16 = credito("2026-03-01", 2000, dos, "G16")                 # dado por pagado que todavía apunta a un pago
    x.p8 = pago("2026-03-02", 2000)
    c.execute("UPDATE movimientos SET pagado_con_id = ? WHERE id = ?", (x.p8, x.c16))
    c.execute("UPDATE movimientos SET cobrado_en = '2026-03-20', saldado_lote = 'S-PRUEBA' WHERE id = ?", (x.c16,))
    x.c17 = credito("2026-03-02", 1000, None, "G17")                # «pagado» con un gasto
    x.e1 = pago("2026-03-08", 1000, origen="manual", tipo="egreso", categoria=k.gastos)
    pagar(x.c17, x.e1, "2026-03-08")
    x.c18, x.c19 = credito("2026-03-05", 0, uno, "G18"), credito("2026-03-05", 5000, uno, "G19")   # guía de $ 0
    x.p9 = pago("2026-03-09", 5000)
    pagar(x.c18, x.p9, "2026-03-09")
    pagar(x.c19, x.p9, "2026-03-09")
    # Pagado con cobrado_en distinto de la fecha del pago: la parte lleva la de cobrado_en (la que usa la cartera)
    x.c13 = credito("2026-03-12", 7000, uno, "G13")
    x.p7 = pago("2026-03-15", 7000)
    pagar(x.c13, x.p7, "2026-03-16")
    # Pendientes, con y sin cliente, una venta de contado y un mes cerrado
    x.c14, x.c15 = credito("2026-03-10", 11000, None, "G14"), credito("2026-04-02", 9500, uno, "G15")
    pago("2026-03-10", 8000, origen="manual", categoria=k.envios)
    c.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_por) VALUES (2026, 1, 1)")
    return x


# ---------------------------------------------------------------------------------------------------------------------
# Las cifras, antes y después
# ---------------------------------------------------------------------------------------------------------------------
def _dias(conn: sqlite3.Connection, hoy: str):
    d = date.fromisoformat(conn.execute("SELECT MIN(substr(fecha, 1, 10)) FROM movimientos WHERE es_credito = 1")
                           .fetchone()[0])
    while d.isoformat() <= hoy:
        yield d.isoformat()
        d += timedelta(days=1)


def _meses(conn: sqlite3.Connection, hoy: str):
    for (mes,) in conn.execute("SELECT DISTINCT substr(fecha, 1, 7) FROM movimientos WHERE es_credito = 1 ORDER BY 1"):
        anio, m = int(mes[:4]), int(mes[5:7])
        fin = (date(anio + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).isoformat()
        yield mes, mes + "-01", min(fin, hoy)


def _pagos_por_mes(conn: sqlite3.Connection) -> dict:
    """Pagos de créditos de cada mes (categoría «recaudo»): son movimientos, la migración no los toca."""
    return {("pagos_mes", r[0]): (r[1], r[2]) for r in conn.execute(
        "SELECT substr(m.fecha, 1, 7), COUNT(*), SUM(m.valor) FROM movimientos m JOIN categorias k ON "
        "k.id = m.categoria_id WHERE k.clave = 'recaudo' AND m.anulado = 0 AND m.es_credito = 0 GROUP BY 1")}


def cifras_de_hoy(conn: sqlite3.Connection, hoy: str) -> dict:
    """Las cifras de la cartera con las fórmulas de antes de los abonos (informes, Cartera, Clientes, Inicio y la caja)."""
    salida = {}
    for x in _dias(conn, hoy):          # informes.cartera_al: lo que se debía al final de cada día
        salida[("cartera_al", x)] = tuple(conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(valor), 0) FROM movimientos WHERE es_credito = 1 AND anulado = 0 "
            "AND fecha <= ? AND (cobrado_en IS NULL OR cobrado_en > ?)", (x, x)).fetchone())
    for mes, desde, corte in _meses(conn, hoy):     # informes.mensual: lo vendido en el mes que seguía sin pagar
        salida[("sin_pagar_mes", mes)] = tuple(conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(valor), 0) FROM movimientos WHERE es_credito = 1 AND anulado = 0 "
            "AND fecha BETWEEN ? AND ? AND (cobrado_en IS NULL OR cobrado_en > ?)", (desde, corte, corte)).fetchone())
    for r in conn.execute(f"SELECT COALESCE(m.tercero_id, 0), COUNT(*), SUM(m.valor) FROM movimientos m "
                          f"WHERE {PEND} GROUP BY 1"):        # lo que debe cada cliente (y las guías sin cliente)
        salida[("cliente", r[0])] = (r[1], r[2])
    for r in conn.execute("SELECT fecha, COUNT(*), SUM(valor) FROM movimientos WHERE es_credito = 1 AND anulado = 0 "
                          "AND pagado_con_id IS NULL AND cobrado_en IS NULL GROUP BY fecha"):   # caja.totales
        salida[("caja_sin_pagar", r[0])] = (r[1], r[2])
    salida.update(_pagos_por_mes(conn))
    salida[("hoy", "")] = tuple(conn.execute(
        f"SELECT COUNT(*), COALESCE(SUM(m.valor), 0) FROM movimientos m WHERE {PEND}").fetchone())
    return salida


def cifras_con_abonos(conn: sqlite3.Connection, hoy: str) -> dict:
    """Las mismas cifras con las fórmulas de app/services/abonos.py (diseño 1.6, columna «Con abonos»)."""
    al = abonos.saldo_al(":x")
    salida = {}
    for x in _dias(conn, hoy):
        salida[("cartera_al", x)] = tuple(conn.execute(
            f"SELECT COUNT(*), COALESCE(SUM({al}), 0) FROM movimientos m WHERE m.es_credito = 1 AND m.anulado = 0 "
            "AND m.fecha <= :x AND (m.cobrado_en IS NULL OR m.cobrado_en > :x)", {"x": x}).fetchone())
    for mes, desde, corte in _meses(conn, hoy):
        salida[("sin_pagar_mes", mes)] = tuple(conn.execute(
            f"SELECT COUNT(*), COALESCE(SUM({al}), 0) FROM movimientos m WHERE m.es_credito = 1 AND m.anulado = 0 "
            "AND m.fecha BETWEEN :desde AND :x AND (m.cobrado_en IS NULL OR m.cobrado_en > :x)",
            {"desde": desde, "x": corte}).fetchone())
    for r in conn.execute(f"SELECT COALESCE(m.tercero_id, 0), COUNT(*), SUM({abonos.SALDO}) FROM movimientos m "
                          f"WHERE {abonos.PENDIENTE} GROUP BY 1"):
        salida[("cliente", r[0])] = (r[1], r[2])
    for r in conn.execute(f"SELECT m.fecha, COUNT(*), SUM({abonos.SALDO}) FROM movimientos m WHERE m.es_credito = 1 "
                          "AND m.anulado = 0 AND m.pagado_con_id IS NULL AND m.cobrado_en IS NULL GROUP BY m.fecha"):
        salida[("caja_sin_pagar", r[0])] = (r[1], r[2])
    salida.update(_pagos_por_mes(conn))
    salida[("hoy", "")] = tuple(conn.execute(
        f"SELECT COUNT(*), COALESCE(SUM({abonos.SALDO}), 0) FROM movimientos m WHERE {abonos.PENDIENTE}").fetchone())
    return salida


def _distintas(antes: dict, despues: dict) -> list:
    return sorted(k for k in set(antes) | set(despues) if antes.get(k) != despues.get(k))


def _llave_primaria(c: sqlite3.Connection, tabla: str) -> list[str]:
    return [r[1] for r in sorted((r for r in c.execute(f"PRAGMA table_info({tabla})") if r[5]), key=lambda r: r[5])]


def _partes(c: sqlite3.Connection) -> list[tuple]:
    return [tuple(r) for r in c.execute("SELECT pago_id, credito_id, valor, fecha FROM pagos_creditos "
                                        "ORDER BY credito_id, pago_id")]


# ---------------------------------------------------------------------------------------------------------------------
# Pruebas
# ---------------------------------------------------------------------------------------------------------------------
def test_m0018_no_cambia_ninguna_cifra(anterior):
    x = anterior.datos(_escenario)
    with closing(sqlite3.connect(str(anterior.ruta))) as c:
        assert M0018 not in {r[0] for r in c.execute("SELECT nombre FROM migraciones")}
        assert _llave_primaria(c, "cartera_enlaces") == ["credito_id"]
        antes = cifras_de_hoy(c, HOY)
        movimientos = c.execute("SELECT * FROM movimientos ORDER BY id").fetchall()

    anterior.actualizar()

    with closing(sqlite3.connect(str(anterior.ruta))) as c:
        assert M0018 in {r[0] for r in c.execute("SELECT nombre FROM migraciones")}
        assert c.execute("SELECT * FROM movimientos ORDER BY id").fetchall() == movimientos   # ningún movimiento cambia
        despues = cifras_con_abonos(c, HOY)
        assert tuple(c.execute("SELECT COUNT(*), SUM(valor) FROM pagos_creditos").fetchone()) == (8, 128200)
    assert _distintas(antes, despues) == []
    # Las cifras no son vacías: lo que se debía al cierre del mes cerrado (enero), hoy y por cliente
    assert antes[("cartera_al", "2026-01-31")] == (5, 42000)
    assert antes[("hoy", "")] == (4, 35500)
    assert {k[1]: v for k, v in antes.items() if k[0] == "cliente"} == {x.uno: (2, 15500), x.dos: (1, 9000),
                                                                         0: (1, 11000)}
    assert len([k for k in antes if k[0] == "cartera_al"]) == 116


def test_m0018_no_crea_partes_de_anulados_ni_de_creditos_sin_cobrado_en(anterior):
    x = anterior.datos(_escenario)
    anterior.actualizar()
    with closing(sqlite3.connect(str(anterior.ruta))) as c:
        con_parte = {r[0] for r in c.execute("SELECT credito_id FROM pagos_creditos")}
        assert con_parte == {x.c1, x.c2, x.c3, x.c4, x.c5, x.c6, x.c13, x.c19}
        # lo que queda sin parte conserva su pagado_con_id, como estaba
        apuntan = dict(c.execute("SELECT id, pagado_con_id FROM movimientos WHERE id IN (?, ?, ?, ?, ?, ?)",
                                 (x.c10, x.c11, x.c12, x.c16, x.c17, x.c18)).fetchall())
        assert apuntan == {x.c10: x.p4, x.c11: x.p5, x.c12: x.p6, x.c16: x.p8, x.c17: x.e1, x.c18: x.p9}
        assert {r[0] for r in c.execute("SELECT pago_id FROM pagos_creditos")}.isdisjoint({x.p3, x.p4, x.p5, x.p6,
                                                                                          x.p8, x.e1})
        # la fecha de la parte es la de cobrado_en (16 de marzo), no la del pago (15 de marzo)
        assert c.execute("SELECT fecha FROM pagos_creditos WHERE credito_id = ?", (x.c13,)).fetchone()[0] == "2026-03-16"
        # cada guía con parte quedó pagada por su valor completo; ninguna pendiente tiene partes
        assert c.execute("""SELECT COUNT(*) FROM movimientos m WHERE m.id IN (SELECT credito_id FROM pagos_creditos)
                            AND (m.cobrado_en IS NULL OR m.valor <> (SELECT SUM(valor) FROM pagos_creditos pc
                                                                     WHERE pc.credito_id = m.id))""").fetchone()[0] == 0
        assert c.execute(f"SELECT COUNT(*) FROM movimientos m WHERE {abonos.CON_ABONOS}").fetchone()[0] == 0


def test_m0018_copia_las_uniones_de_depurar(anterior):
    x = anterior.datos(_escenario)
    columnas = "credito_id, pago_id, categoria_antes, lote, creado_en, creado_por"
    with closing(sqlite3.connect(str(anterior.ruta))) as c:
        uniones = c.execute(f"SELECT {columnas} FROM cartera_enlaces ORDER BY credito_id").fetchall()
    assert [u[:2] for u in uniones] == [(x.c5, x.v1), (x.c6, x.v2)]

    anterior.actualizar()

    with closing(db.conectar(anterior.ruta)) as c:
        assert [tuple(u) for u in c.execute(f"SELECT {columnas} FROM cartera_enlaces ORDER BY credito_id")] == uniones
        assert _llave_primaria(c, "cartera_enlaces") == ["credito_id", "pago_id"]
        assert {"ix_cartera_enlaces_pago", "ix_cartera_enlaces_lote"} <= {
            r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE tbl_name = 'cartera_enlaces'")}
        # una guía puede recibir otra venta unida al depurar; la misma pareja otra vez se reemplaza
        otra = c.execute("SELECT id FROM movimientos WHERE origen = 'manual' AND tipo = 'ingreso' AND es_credito = 0") \
            .fetchone()[0]
        with c:
            c.execute("INSERT INTO cartera_enlaces(credito_id, pago_id, lote) VALUES (?, ?, 'E-OTRA')", (x.c6, otra))
            c.execute("INSERT OR REPLACE INTO cartera_enlaces(credito_id, pago_id, lote) VALUES (?, ?, 'E-OTRA')",
                      (x.c6, x.v2))
        assert [tuple(r) for r in c.execute("SELECT pago_id, lote FROM cartera_enlaces WHERE credito_id = ? "
                                            "ORDER BY pago_id", (x.c6,))] == [(x.v2, "E-OTRA"), (otra, "E-OTRA")]
        with pytest.raises(sqlite3.IntegrityError):
            c.execute("INSERT INTO cartera_enlaces(credito_id, pago_id) VALUES (?, ?)", (x.c6, otra))
        c.rollback()
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []


def test_m0018_no_deja_llaves_rotas(anterior):
    """Un pago cuyo usuario ya no existe (una referencia rota que una base vieja puede traer) da su parte sin usuario, y
    una unión de Depurar con una referencia rota se copia igual: la migración no deja ninguna referencia rota nueva."""
    def armar(c):
        k = _ids_de(c)
        credito = c.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, categoria_id) "
                            "VALUES ('2026-03-01', 'ingreso', 5000, 1, ?)", (k.envios,)).lastrowid
        pago = c.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, origen, creado_por) "
                         "VALUES ('2026-03-05', 'ingreso', ?, ?, 5000, 'cobro', 99)", (k.cuenta, k.recaudo)).lastrowid
        c.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = '2026-03-05' WHERE id = ?", (pago, credito))
        c.execute("INSERT INTO cartera_enlaces(credito_id, pago_id, categoria_antes, lote, creado_por) "
                  "VALUES (?, ?, ?, 'E-1', 99)", (credito, pago, k.envios))
        return credito, pago

    credito, pago = anterior.datos(armar, llaves=False)
    with closing(sqlite3.connect(str(anterior.ruta))) as c:
        rotas = sorted((r[0], r[2], r[3]) for r in c.execute("PRAGMA foreign_key_check"))
    assert [r[:2] for r in rotas] == [("cartera_enlaces", "usuarios"), ("movimientos", "usuarios")]

    anterior.actualizar()

    with closing(db.conectar(anterior.ruta)) as c:
        assert db.escalar(c, "SELECT COUNT(*) FROM migraciones WHERE nombre = ?", (M0018,)) == 1
        assert [tuple(r) for r in c.execute("SELECT pago_id, credito_id, valor, creado_por FROM pagos_creditos")] == [
            (pago, credito, 5000, None)]
        assert c.execute("PRAGMA foreign_key_check(pagos_creditos)").fetchall() == []
        assert sorted((r[0], r[2], r[3]) for r in c.execute("PRAGMA foreign_key_check")) == rotas   # las de antes
        assert [tuple(r) for r in c.execute("SELECT credito_id, pago_id, creado_por FROM cartera_enlaces")] == [
            (credito, pago, 99)]


def test_m0018_la_parte_vale_lo_del_credito_aunque_el_pago_sea_distinto(anterior):
    x = anterior.datos(_escenario)
    with closing(sqlite3.connect(str(anterior.ruta))) as c:
        estado = c.execute("SELECT id, cobrado_en, pagado_con_id FROM movimientos WHERE id IN (?, ?) ORDER BY id",
                           (x.c5, x.c6)).fetchall()
    anterior.actualizar()
    with closing(db.conectar(anterior.ruta)) as c:
        partes = [p for p in _partes(c) if p[0] in (x.v1, x.v2)]
        assert partes == [(x.v1, x.c5, 10000, "2026-02-10"), (x.v2, x.c6, 61200, "2026-02-20")]
        # las dos guías siguen pagadas como estaban, sin saldo
        assert [tuple(r) for r in c.execute("SELECT id, cobrado_en, pagado_con_id FROM movimientos WHERE id IN (?, ?) "
                                            "ORDER BY id", (x.c5, x.c6))] == [tuple(r) for r in estado]
        assert [db.escalar(c, f"SELECT {abonos.SALDO} FROM movimientos m WHERE m.id = ?", (i,)) for i in (x.c5, x.c6)] \
            == [0, 0]
        # la venta de 60.000 reparte 61.200: así ninguna cifra cambia (diseño 1.7)
        assert db.escalar(c, "SELECT valor FROM movimientos WHERE id = ?", (x.v2,)) == 60000


def _es_de_la_carpeta_datos(ruta: Path) -> bool:
    datos = (APP_DIR.parent / "datos").resolve()
    return ruta.resolve() == datos or datos in ruta.resolve().parents


def test_m0018_en_una_copia_de_la_base_real(tmp_path):
    """Diseño 1.8: la misma comparación sobre una copia de la base real (ABONOS_COPIA_BASE). Escribe solo totales."""
    valor = os.environ.get("ABONOS_COPIA_BASE", "").strip()
    if not valor:
        pytest.skip("sin ABONOS_COPIA_BASE: la comprobación con una copia de la base real se corre a mano (diseño 1.8)")
    origen = Path(valor)
    if not origen.is_file():
        pytest.fail(f"ABONOS_COPIA_BASE no lleva a una base: {origen}")
    if _es_de_la_carpeta_datos(origen):
        pytest.fail("ABONOS_COPIA_BASE debe ser una copia de la base, nunca la de la carpeta datos del programa.")
    ruta = tmp_path / "real" / "contabilidad.db"
    ruta.parent.mkdir()
    modo = "mode=ro" if Path(f"{origen}-wal").exists() else "mode=ro&immutable=1"
    with closing(sqlite3.connect(f"{origen.resolve().as_uri()}?{modo}", uri=True)) as leer, \
            closing(sqlite3.connect(str(ruta))) as c:
        leer.backup(c)
    hoy = hoy_local()
    with closing(sqlite3.connect(str(ruta))) as c:
        antes = cifras_de_hoy(c, hoy)
        pagados = tuple(c.execute(
            "SELECT COUNT(*), COALESCE(SUM(c.valor), 0) FROM movimientos c JOIN movimientos p ON p.id = c.pagado_con_id "
            "WHERE c.es_credito = 1 AND c.valor > 0 AND c.anulado = 0 AND c.cobrado_en IS NOT NULL "
            "AND c.saldado_lote IS NULL AND p.anulado = 0 AND p.tipo = 'ingreso' AND p.es_credito = 0").fetchone())
        migraciones_antes = [r[0] for r in c.execute("SELECT nombre FROM migraciones ORDER BY nombre")]

    db.inicializar(ruta)

    with closing(db.conectar(ruta)) as c:
        despues = cifras_con_abonos(c, hoy)
        partes = tuple(c.execute("SELECT COUNT(*), COALESCE(SUM(valor), 0) FROM pagos_creditos").fetchone())
        rotas = c.execute("PRAGMA foreign_key_check").fetchall()
        mal_pagadas = c.execute("""SELECT COUNT(*) FROM movimientos m WHERE m.id IN (SELECT credito_id FROM pagos_creditos)
                                   AND (m.cobrado_en IS NULL OR m.valor <> (SELECT SUM(valor) FROM pagos_creditos pc
                                                                            WHERE pc.credito_id = m.id))""").fetchone()[0]
        con_abonos = c.execute(f"SELECT COUNT(*) FROM movimientos m WHERE {abonos.CON_ABONOS}").fetchone()[0]
        aplicadas = [r[0] for r in c.execute("SELECT nombre FROM migraciones ORDER BY nombre")]
    distintas = _distintas(antes, despues)
    tipos = sorted({k[0] for k in antes})

    def guias(cuantas_y_valor):
        return f"{cuantas_y_valor[0]} guías por {formato_pesos(cuantas_y_valor[1])}"

    print(f"\nMigraciones que aplicó el programa: {', '.join(n for n in aplicadas if n not in migraciones_antes)}")
    for tipo in tipos:
        n = len([k for k in antes if k[0] == tipo])
        print(f"  {tipo}: {n} cifras comparadas, {len([k for k in distintas if k[0] == tipo])} distintas")
    print(f"  Cartera de hoy ({hoy}): antes {guias(antes[('hoy', '')])}; después {guias(despues[('hoy', '')])}")
    print(f"  Partes creadas: {partes[0]} por {formato_pesos(partes[1])} (créditos pagados con un pago vigente: "
          f"{guias(pagados)}); llaves rotas: {len(rotas)}; guías con partes que no suman su valor: {mal_pagadas}; "
          f"guías pendientes con partes: {con_abonos}")
    print("  RESULTADO:", "IGUALES" if not distintas else f"{len(distintas)} DISTINTAS")
    assert distintas == []
    assert partes == pagados
    assert (len(rotas), mal_pagadas, con_abonos) == (0, 0, 0)
    assert M0018 in aplicadas
