"""Migraciones de Movimientos. m0013_movimientos: identificador del envío de los soportes con índice único (IS-4),
categoría revisada (F09) y reglas (SER-06: la palabra suelta «pago» al final y las reglas de la persona de primeras).
m0016_creditos_soltados: los créditos que soltó un pago al anularse (PE-31)."""
from __future__ import annotations

import importlib
import sqlite3
from contextlib import closing

import pytest

from app import db, migraciones
from app.migraciones import m0013_movimientos as m0013
from app.services.categorizar import PRIORIDAD_ULTIMA, Categorizador

M0016 = "m0016_creditos_soltados"


def _id_regla(conn, clave, patron):
    return conn.execute("""SELECT r.id FROM reglas r JOIN categorias k ON k.id = r.categoria_id
                           WHERE k.clave = ? AND r.patron = ?""", (clave, patron)).fetchone()[0]


def _prioridad(conn, regla_id):
    return conn.execute("SELECT prioridad FROM reglas WHERE id = ?", (regla_id,)).fetchone()[0]


def test_base_nueva_con_columnas_e_indice(conn):
    assert "token_envio" in migraciones.columnas(conn, "adjuntos")
    assert "categoria_revisada" in migraciones.columnas(conn, "movimientos")
    assert conn.execute("SELECT 1 FROM migraciones WHERE nombre = ?", (m0013.NOMBRE,)).fetchone()
    insertar = "INSERT INTO adjuntos(fecha, nombre, ruta, token_envio) VALUES ('2026-03-10', 'a.jpg', ?, ?)"
    conn.execute(insertar, ("a1.jpg", "envio-0001"))
    conn.execute(insertar, ("a2.jpg", None))
    conn.execute(insertar, ("a3.jpg", None))              # muchos sin token
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insertar, ("a4.jpg", "envio-0001"))  # el mismo envío no se guarda dos veces
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insertar, ("a5.jpg", "corto"))
    conn.rollback()


def test_reglas_pago_al_final_y_las_de_la_persona_de_primeras(conn):
    pago = _id_regla(conn, "personal", "pago")
    quincena = _id_regla(conn, "personal", "quincena*")
    conn.execute("UPDATE reglas SET prioridad = 60 WHERE id = ?", (pago,))
    propia = conn.execute("""INSERT INTO reglas(patron, categoria_id, prioridad)
                             VALUES ('mensajero juan', (SELECT id FROM categorias WHERE clave = 'corresponsales'), 50)
                          """).lastrowid
    m0013.reglas(conn)
    assert (_prioridad(conn, pago), _prioridad(conn, propia), _prioridad(conn, quincena)) == (900, 1, 60)
    m0013.reglas(conn)                                      # dos veces no cambia nada
    assert (_prioridad(conn, pago), _prioridad(conn, propia)) == (900, 1)
    conn.rollback()


def test_pago_va_de_ultima_aunque_la_base_lo_tenga_con_la_prioridad_de_fabrica(conn):
    """En una base nueva la semilla crea «pago» después de las migraciones: el categorizador igual lo deja de último."""
    pago = _id_regla(conn, "personal", "pago")
    conn.execute("UPDATE reglas SET prioridad = 60 WHERE id = ?", (pago,))
    cat = Categorizador(conn)
    regla = cat.buscar_regla("pago a Pedro", "egreso")
    assert regla["regla_id"] == pago and regla["comodin"] and regla["prioridad"] >= PRIORIDAD_ULTIMA
    aseo = conn.execute("SELECT id FROM categorias WHERE clave = 'aseo'").fetchone()[0]
    assert cat.buscar("pago señora del aseo", "egreso") == aseo
    assert cat.buscar_regla("pago a Pedro", "egreso", sin_comodin=True) is None
    conn.rollback()


# ---------------------------------------------------------------------------------------------------- m0016
def test_m0016_forma_y_base_nueva(conn):
    m0016 = importlib.import_module(f"app.migraciones.{M0016}")
    assert m0016.NOMBRE == M0016 and m0016.PASOS
    descripcion = next(m.descripcion for m in migraciones.descubrir() if m.nombre == M0016)
    assert "anular" in descripcion
    assert "creditos_soltados" in migraciones.columnas(conn, "movimientos")
    assert conn.execute("SELECT 1 FROM migraciones WHERE nombre = ?", (M0016,)).fetchone()
    cuenta = conn.execute("SELECT id FROM cuentas ORDER BY id LIMIT 1").fetchone()[0]
    insertar = "INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, creditos_soltados) VALUES ('2026-03-10', " \
               "'ingreso', ?, 1000, ?)"
    conn.execute(insertar, (cuenta, "[3, 4]"))
    conn.execute(insertar, (cuenta, None))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insertar, (cuenta, "3, 4"))          # solo una lista JSON
    conn.rollback()


def test_m0016_en_una_base_de_antes_conserva_lo_que_habia(tmp_path):
    ruta = tmp_path / "contabilidad.db"
    db.inicializar(ruta)
    with closing(sqlite3.connect(str(ruta))) as c:      # la base como estaba antes de m0016, con un pago anulado
        c.execute("ALTER TABLE movimientos DROP COLUMN creditos_soltados")
        c.execute("DELETE FROM migraciones WHERE nombre = ?", (M0016,))
        cuenta = c.execute("SELECT id FROM cuentas ORDER BY id LIMIT 1").fetchone()[0]
        c.execute("""INSERT INTO movimientos(fecha, tipo, cuenta_id, valor, anulado, motivo_anulacion)
                     VALUES ('2026-03-10', 'ingreso', ?, 12000, 1, 'no era ese pago')""", (cuenta,))
        c.commit()
        assert db.revisar_migraciones(c)["pendientes"] == [M0016]
    db.inicializar(ruta)
    with closing(db.conectar(ruta)) as c:
        assert "creditos_soltados" in migraciones.columnas(c, "movimientos")
        filas = [tuple(f) for f in c.execute("SELECT valor, anulado, creditos_soltados FROM movimientos")]
        assert filas == [(12000, 1, None)]
        assert db.revisar_migraciones(c)["pendientes"] == []
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
