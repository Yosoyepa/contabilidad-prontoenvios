"""Pendientes de Caja · mes (services/pendientes_caja.py): cajas sin comparar con el reporte de Certipostal; los cuadres
con diferencia los avisa una sola línea (pendientes_base.diferencias_caja). Fecha fija: HOY = viernes 20 de marzo de
2026."""
from __future__ import annotations

import pytest

from app import db
from app.services import conciliacion, pendientes
from app.util import pesos

HOY = "2026-03-20"
ADMIN = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}
CAJERO = {"id": 2, "usuario": "cajero", "nombre": "Cajero", "rol": "cajero"}


@pytest.fixture
def base(conn):
    for u in (ADMIN, CAJERO):
        conn.execute("INSERT INTO usuarios(id, usuario, nombre, clave_hash, rol) VALUES (?, ?, ?, 'x', ?)",
                     (u["id"], u["usuario"], u["nombre"], u["rol"]))
    db.set_config(conn, "fecha_inicio_uso", "2026-02-01")
    conn.execute("UPDATE cuentas SET fecha_saldo_inicial = '2026-01-01'")
    conn.commit()
    return conn


def venta(conn, fecha: str, guia: str | None = None, valor: int = 9000) -> None:
    conn.execute("""INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, guia, creado_por)
                    VALUES (?, 'ingreso', (SELECT id FROM cuentas WHERE clave = 'efectivo'),
                            (SELECT id FROM categorias WHERE clave = 'envios'), ?, ?, 1)""", (fecha, valor, guia))
    conn.commit()


def cerrar(conn, fecha: str, diferencia: int = 0) -> None:
    conn.execute("INSERT INTO cierres(fecha, cerrado, diferencia, efectivo_contado, efectivo_esperado) "
                 "VALUES (?, 1, ?, 0, 0) ON CONFLICT(fecha) DO UPDATE SET cerrado = 1, diferencia = excluded.diferencia",
                 (fecha, diferencia))
    conn.commit()


def comparar(conn, fecha: str, guia: str) -> None:
    with db.transaccion(conn):
        conciliacion.guardar_reporte(conn, fecha, [{"guia": guia, "valor": 9000}])


def lista(conn, usuario=None) -> dict[str, dict]:
    return {i["clave"]: i for i in pendientes.calcular(conn, usuario or ADMIN, HOY)["items"]}


def test_comparar_con_el_reporte(base):
    for dia in ("2026-03-09", "2026-03-10", "2026-03-11", "2026-03-12", "2026-03-13", "2026-03-16", "2026-03-17",
                "2026-03-18"):
        venta(base, dia, None if dia == "2026-03-12" else f"G{dia[-2:]}")    # el 12 no vendió guías
        cerrar(base, dia)
    venta(base, "2026-03-19", "G19")                                         # abierta: todavía no
    assert "caja_sin_comparar" not in lista(base)            # la oficina nunca ha comparado: no se le pide

    comparar(base, "2026-03-16", "G16")
    c = lista(base)["caja_sin_comparar"]
    # de los 7 últimos días cerrados (del 10 al 18): el 12 no tiene guías y el 16 ya se comparó; el 9 queda por fuera
    assert c == {"clave": "caja_sin_comparar", "nivel": "baja", "titulo": "Comparar 5 cajas con el reporte de Certipostal",
                 "detalle": "Cerradas y sin comparar: 10, 11, 13, 17 y 18 de marzo. Empiece por la del martes 10 de "
                            "marzo.",
                 "cantidad": 5, "valor": 45000, "enlace": "/caja/mes/2026-03?comparar=2026-03-10",
                 "texto_enlace": "Comparar"}
    assert lista(base, CAJERO)["caja_sin_comparar"] == c     # el cajero también compara
    # sin «Movimientos de otros días» no puede abrir esos días: no se le pide
    sin_otros = {"informes": True, "bancos": True, "movimientos": False, "cartera": True}
    assert not any(i["clave"] == "caja_sin_comparar"
                   for i in pendientes.calcular(base, CAJERO, HOY, sin_otros)["items"])

    for dia in ("2026-03-10", "2026-03-11", "2026-03-13", "2026-03-17"):
        comparar(base, dia, f"G{dia[-2:]}")
    c = lista(base)["caja_sin_comparar"]
    assert c["titulo"] == "Comparar la caja del miércoles 18 de marzo con el reporte de Certipostal"
    assert c["detalle"] == f"Se cerró con 1 guía por {pesos(9000)} y todavía no se ha comparado."
    assert c["enlace"] == "/caja/mes/2026-03?comparar=2026-03-18" and c["cantidad"] == 1

    base.execute("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 3)")     # un mes cerrado no se compara
    base.commit()
    assert "caja_sin_comparar" not in lista(base)


def test_textos_de_los_dias():
    from app.services import pendientes_caja

    assert pendientes_caja._lista_de_dias(["2026-03-04", "2026-03-05", "2026-03-06"]) == "4, 5 y 6 de marzo"
    assert pendientes_caja._lista_de_dias(["2026-02-27", "2026-03-02", "2026-03-03"]) == (
        "27 de febrero, 2 y 3 de marzo")


def test_las_diferencias_de_cuadre_van_en_una_sola_linea(base):
    cerrar(base, "2026-03-18", diferencia=-330900)
    cerrar(base, "2026-03-12", diferencia=4999)                 # menos que el aviso (5.000): no
    cerrar(base, "2026-03-04", diferencia=8000)
    items = pendientes.calcular(base, ADMIN, HOY)["items"]
    sobre_cuadres = [i for i in items if "cuadre" in (i["titulo"] + i["detalle"]).lower()
                     or (i["enlace"] or "").startswith("/caja/2026-03-")]
    assert [i["clave"] for i in sobre_cuadres] == ["diferencias_caja"]
    assert "caja_diferencias_recientes" not in pendientes.REVISIONES      # el respaldo de antes ya no existe
