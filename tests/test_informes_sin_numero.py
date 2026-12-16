"""Informes › Comprobantes: los egresos que quedaron sin número (QA1-administradora-06 y QA1-cifras-03).

El talonario de comprobantes de egreso cubre gastos y entregas a la propietaria, pero las entregas no son gastos: la
pantalla las cuenta aparte («2 gastos y 1 entrega quedaron sin número»). La entrega que el programa crea al cerrar la
caja nace sin número y no tiene papel: no cuenta como un comprobante que falte (antes sumaba una por cada día cerrado).
"""
from __future__ import annotations

from pathlib import Path

from app import db
from app.services import informes

RAIZ = Path(__file__).resolve().parents[1]


def _mov(conn, fecha, valor, categoria=None, comprobante=None, **campos):
    cta = db.fila(conn, "SELECT id FROM cuentas WHERE clave = 'efectivo'")["id"]
    cat = db.fila(conn, "SELECT id FROM categorias WHERE clave = ?", (categoria,))["id"] if categoria else None
    datos = {"fecha": fecha, "tipo": "egreso", "valor": valor, "cuenta_id": cta, "categoria_id": cat,
             "comprobante": comprobante, **campos}
    db.filas(conn, f"INSERT INTO movimientos({', '.join(datos)}) VALUES ({', '.join('?' * len(datos))})",
             tuple(datos.values()))


def test_sin_numero_separa_gastos_y_entregas_y_no_cuenta_la_entrega_del_cierre(conn):
    _mov(conn, "2026-12-01", 3000, "papeleria")                       # gasto sin número
    _mov(conn, "2026-12-02", 2000, None, "  ")                        # gasto sin categoría, número en blanco
    _mov(conn, "2026-12-02", 4000, "propietaria")                     # entrega a la propietaria sin número
    _mov(conn, "2026-12-03", 7000, "otros_gastos", origen="cierre")   # la entrega automática del cierre
    _mov(conn, "2026-12-03", 9000, "papeleria", anulado=1)            # anulado: no cuenta
    _mov(conn, "2026-12-04", 5000, "papeleria", "501")                # con número: no cuenta
    _mov(conn, "2026-11-30", 8000, "papeleria")                       # otro mes
    conn.commit()
    sin = informes.comprobantes(conn, 2026, 12)["egresos_sin_comprobante"]
    assert sin == {"n": 3, "total": 9000,
                   "gastos": {"n": 2, "total": 5000},
                   "entregas": {"n": 1, "total": 4000}}


def test_la_pantalla_no_llama_gastos_a_las_entregas_sin_numero():
    html = (RAIZ / "app" / "templates" / "informes.html").read_text(encoding="utf-8")
    js = (RAIZ / "app" / "static" / "js" / "informes.js").read_text(encoding="utf-8")
    assert "Gastos sin número" not in html
    assert "<dt>Sin número</dt>" in html
    # la frase de la pantalla vacía cuenta gastos y entregas por separado
    assert "sinNumeroTexto" in js and "'entrega'" in js
