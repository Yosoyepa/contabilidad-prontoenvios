"""Calendario del mes y diferencias de cuadre (F07): services/calendario.py, sin servidor web."""
from __future__ import annotations

import pytest

from app import db
from app.services import calendario as cal
from app.services import caja as caja_srv
from app.services import conciliacion as conc
from app.services import movimientos as mv
from app.services import terceros
from app.util import ErrorValidacion


@pytest.fixture
def cuentas(conn):
    return {r["clave"]: r["id"] for r in conn.execute("SELECT id, clave FROM cuentas WHERE clave IS NOT NULL")}


@pytest.fixture
def categorias(conn):
    return {r["clave"]: r["id"] for r in conn.execute("SELECT id, clave FROM categorias WHERE clave IS NOT NULL")}


@pytest.fixture
def personas(conn):
    with db.transaccion(conn):
        ana = conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('ana', 'Ana', 'x', 'admin')"
                           ).lastrowid
        luis = conn.execute("INSERT INTO usuarios(usuario, nombre, clave_hash, rol) VALUES ('luis', 'Luis', 'x', "
                            "'cajero')").lastrowid
    return {"ana": ana, "luis": luis}


@pytest.fixture
def importacion(conn):
    with db.transaccion(conn):
        return conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('CAJA.xlsx', 'abc', "
                            "'caja_diaria')").lastrowid


@pytest.fixture
def mov(conn, cuentas):
    def _mov(fecha, valor=10000, tipo="ingreso", guia=None, cuenta="efectivo", **extra):
        with db.transaccion(conn):
            if extra.pop("credito", False):
                extra["tercero_id"] = terceros.obtener_o_crear(conn, "Cliente")
                return mv.crear(conn, fecha=fecha, tipo=tipo, valor=valor, es_credito=True, guia=guia, **extra)
            return mv.crear(conn, fecha=fecha, tipo=tipo, valor=valor, cuenta_id=cuentas[cuenta], guia=guia, **extra)
    return _mov


def cerrar(conn, fecha, usuario, diferencia=0):
    """Cierra la caja del día contando lo esperado más la diferencia (negativa: faltó)."""
    with db.transaccion(conn):
        contado = caja_srv.resumen_dia(conn, fecha)["efectivo_esperado"] + diferencia
        return caja_srv.cerrar(conn, fecha, {"otros": contado}, 0, None, "Revisado", usuario)


def dia(r, fecha):
    return next(d for d in r["dias"] if d["fecha"] == fecha)


def test_nombre_y_vecinos_del_mes(conn):
    r = cal.mes(conn, 2026, 1, hoy="2026-03-10")
    assert r["nombre"] == "Enero de 2026" and r["clave"] == "2026-01"
    assert r["anterior"] == "2025-12" and r["siguiente"] == "2026-02"
    assert r["desde"] == "2026-01-01" and r["hasta"] == "2026-01-31" and len(r["dias"]) == 31
    assert dia(r, "2026-01-05")["dia_semana"] == 0          # lunes
    assert cal.leer_mes("2026-03") == (2026, 3)
    for malo in ("2026-13", "26-03", "2026-3-1", "", None, "1999-12"):
        with pytest.raises(ErrorValidacion):
            cal.leer_mes(malo)


def test_estado_de_cada_dia(conn, mov, personas, importacion):
    mov("2026-03-02")                                        # registrado y cerrado en el programa
    cerrar(conn, "2026-03-02", personas["ana"])
    mov("2026-03-03")                                        # registrado y sin cerrar
    mov("2026-03-04", importacion_id=importacion)            # solo importado, sin cuadre
    mov("2026-03-05", importacion_id=importacion)            # importado con el cuadre del Excel
    mov("2026-03-06", importacion_id=importacion)            # cuadre importado y después una venta en el programa
    mov("2026-03-06")
    with db.transaccion(conn):
        for f, contado, esperado in (("2026-03-05", 9000, 10000), ("2026-03-06", 20000, 20000)):
            conn.execute("""INSERT INTO cierres(fecha, efectivo_contado, efectivo_esperado, diferencia, cerrado,
                                                cerrado_por, cerrado_en, importacion_id)
                            VALUES (?, ?, ?, ?, 1, ?, '2026-03-20 10:00:00', ?)""",
                         (f, contado, esperado, contado - esperado, personas["ana"], importacion))
    anulado = mov("2026-03-07")                              # solo un movimiento anulado
    with db.transaccion(conn):
        mv.anular(conn, anulado, "prueba")
    mov("2026-03-09")                                        # cerrado y reabierto
    cerrar(conn, "2026-03-09", personas["ana"])
    with db.transaccion(conn):
        caja_srv.reabrir(conn, "2026-03-09", personas["ana"])
    r = cal.mes(conn, 2026, 3, hoy="2026-03-20")
    estados = {f: dia(r, f)["estado"] for f in ("2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06",
                                                "2026-03-07", "2026-03-08", "2026-03-09")}
    assert estados == {"2026-03-02": "cerrada", "2026-03-03": "abierta", "2026-03-04": "importada",
                       "2026-03-05": "importada", "2026-03-06": "cerrada", "2026-03-07": None, "2026-03-08": None,
                       "2026-03-09": "abierta"}
    assert dia(r, "2026-03-05")["diferencia"] == -1000 and dia(r, "2026-03-05")["cuadre_importado"] is True
    assert dia(r, "2026-03-05")["cerrado_por"] is None          # el cuadre del Excel no lo cerró nadie aquí
    d = dia(r, "2026-03-02")
    assert d["cerrado_por"] == "Ana" and d["diferencia"] == 0 and d["cuadre_importado"] is False
    t = r["totales"]
    assert (t["dias_con_movimiento"], t["cerradas"], t["abiertas"], t["importadas"]) == (6, 2, 2, 2)
    # La palabra de un solo día (la usa la comparación con el reporte) es la misma del calendario
    assert {f: cal.estado_de_dia(conn, f) for f in estados} == estados


def test_cifras_del_dia(conn, mov, categorias):
    mov("2026-03-10", 10000, guia="G1")
    mov("2026-03-10", 12000, guia="G2", credito=True)         # el crédito es venta del día
    mov("2026-03-10", 5000)                                    # venta sin guía
    mov("2026-03-10", 7000, guia="G0", categoria_id=categorias["recaudo"])   # pago de un crédito: no es venta
    mov("2026-03-10", 3000, tipo="egreso", categoria_id=categorias.get("papeleria"), descripcion="Papel")
    mov("2026-03-10", 50000, tipo="egreso", categoria_id=categorias["propietaria"], descripcion="Entrega")
    d = dia(cal.mes(conn, 2026, 3, hoy="2026-03-20"), "2026-03-10")
    assert (d["vendido"], d["n_guias"], d["creditos"], d["pagos_credito"], d["gastos"], d["entregas"]) == (
        27000, 2, 12000, 7000, 3000, 50000)
    assert d["n_movimientos"] == 6 and d["estado"] == "abierta"


def test_diferencia_soportes_y_comparacion(conn, mov, personas):
    mov("2026-03-10", 10000, guia="G1")
    cerrar(conn, "2026-03-10", personas["luis"], -3500)       # faltaron 3.500
    mov("2026-03-11", 10000, guia="G2")
    mov("2026-03-12", 10000)                                  # sin guías: no hay nada que comparar
    with db.transaccion(conn):
        conc.guardar_reporte(conn, "2026-03-11", [{"guia": "G2", "valor": 10000}, {"guia": "G3", "valor": 5000}])
        for borrado in (None, "2026-03-11 10:00:00", None):
            conn.execute("INSERT INTO adjuntos(fecha, nombre, ruta, borrado_en) VALUES ('2026-03-10', 'p.pdf', 'x', ?)",
                         (borrado,))
        conn.execute("INSERT INTO adjuntos(movimiento_id, nombre, ruta) VALUES (1, 'r.jpg', 'y')")
    r = cal.mes(conn, 2026, 3, hoy="2026-03-20")
    d10, d11, d12 = dia(r, "2026-03-10"), dia(r, "2026-03-11"), dia(r, "2026-03-12")
    assert d10["diferencia"] == -3500 and d10["cerrado_por"] == "Luis" and d10["n_soportes"] == 2
    assert d10["comparacion"] == "sin_comparar" and d11["comparacion"] == "diferencias"
    assert d11["diferencias_reporte"] == 1 and d12["comparacion"] is None and d11["n_soportes"] == 0
    t = r["totales"]
    assert (t["comparadas"], t["coinciden"], t["con_diferencias_reporte"], t["sin_comparar"]) == (1, 0, 1, 1)
    assert (t["faltantes"], t["sobrantes"], t["diferencia_neta"], t["con_diferencia"]) == (3500, 0, -3500, 1)


def test_hoy_futuro_y_domingos(conn, mov):
    r = cal.mes(conn, 2026, 3, hoy="2026-03-10")
    assert dia(r, "2026-03-10")["es_hoy"] and dia(r, "2026-03-11")["es_futuro"]
    assert not dia(r, "2026-03-09")["es_futuro"] and r["con_domingo"] is False
    mov("2026-03-08")                                         # domingo con movimiento
    assert cal.mes(conn, 2026, 3, hoy="2026-03-10")["con_domingo"] is True


def test_mes_cerrado(conn, personas):
    with db.transaccion(conn):
        conn.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_por) VALUES (2026, 2, ?)", (personas["ana"],))
    assert cal.mes(conn, 2026, 2)["mes_cerrado"]["nombre"] == "Febrero de 2026"
    assert cal.mes(conn, 2026, 3)["mes_cerrado"] is None


def test_diferencias_de_cuadre(conn, mov, personas, importacion):
    for f, dif, quien in (("2026-03-02", -1000, "luis"), ("2026-03-03", 0, "luis"),
                          ("2026-03-04", 1500, "ana"), ("2026-03-05", -2000, "luis")):
        mov(f, 10000)
        cerrar(conn, f, personas[quien], dif)
    with db.transaccion(conn):
        conn.execute("""INSERT INTO cierres(fecha, efectivo_contado, efectivo_esperado, diferencia, cerrado, cerrado_por,
                                            cerrado_en, importacion_id, observaciones)
                        VALUES ('2026-03-06', 1000, 1500, -500, 1, ?, '2026-03-20 10:00:00', ?, 'Importado de Excel')""",
                     (personas["ana"], importacion))
    r = cal.diferencias(conn, "2026-03-01", "2026-03-31")
    assert [(f["fecha"], f["diferencia"], f["acumulado"]) for f in r["filas"]] == [
        ("2026-03-02", -1000, -1000), ("2026-03-04", 1500, 500), ("2026-03-05", -2000, -1500),
        ("2026-03-06", -500, -2000)]
    assert r["filas"][0]["cerrado_por"] == "Luis" and r["filas"][0]["esperado"] == 10000
    assert r["filas"][0]["contado"] == 9000 and r["filas"][0]["observaciones"] == "Revisado"
    assert r["filas"][3]["importado"] is True and r["filas"][3]["cerrado_por"] is None
    assert r["totales"] == {"cuadres": 5, "con_diferencia": 4, "faltantes": 3500, "sobrantes": 1500, "neto": -2000}
    por = {p["nombre"]: p for p in r["por_cajero"]}
    assert (por["Luis"]["cuadres"], por["Luis"]["con_diferencia"], por["Luis"]["faltantes"], por["Luis"]["neto"]) == (
        3, 2, 3000, -3000)
    assert por["Ana"]["sobrantes"] == 1500 and por["Importado de Excel"]["neto"] == -500
    assert [p["nombre"] for p in r["por_cajero"]] == ["Luis", "Ana", "Importado de Excel"]
