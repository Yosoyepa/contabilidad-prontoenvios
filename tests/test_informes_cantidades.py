"""Informes: toda cantidad lleva punto de mil, como las cifras de dinero (R2-12, QA1-administradora-14).

Con los libros reales la cartera pasa de mil créditos desde abril de 2026 (1.071 al cierre de julio) y varios meses
tienen más de mil movimientos (1.125 en mayo de 2025). Antes salía «Total 1071» en el informe impreso, «1125
movimientos del mes» en el Léame de la carpeta del mes, «Quedan 1071 créditos sin pagar» en la revisión antes de
cerrar y «Total · 1071 créditos» en la hoja «Cartera al cierre» del Excel.

El mes de prueba es marzo de 2026: 1.071 créditos sin pagar (1.000 de un cliente y 71 de otro), 1.000 gastos sin
categoría desde $ 100.000 (sin soporte) y 54 ventas de contado: 2.125 movimientos.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook

from app import db
from app.services import informes
from app.util import pesos
from app.web import meses

CREDITOS_GRANDE, CREDITOS_PEQUENO, GASTOS, CONTADO = 1000, 71, 1000, 54
VALOR_CREDITO, VALOR_GASTO = 10000, 100000
DIAS = ("2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06")


@pytest.fixture
def marzo_grande(app, admin):
    """Marzo de 2026 con más de mil créditos sin pagar al cierre y más de mil gastos sin clasificar."""
    c = db.conectar(app.state.settings.db_path)
    try:
        with db.transaccion(c):
            envios = db.fila(c, "SELECT id FROM categorias WHERE clave = 'envios'")["id"]
            efectivo = db.fila(c, "SELECT id FROM cuentas WHERE clave = 'efectivo'")["id"]
            clientes = []
            for nombre in ("Cliente Uno", "Cliente Dos"):
                clientes.append(c.execute("INSERT INTO terceros(nombre, nombre_norm, tipo) VALUES (?, ?, 'cliente')",
                                          (nombre, nombre.lower())).lastrowid)
            filas = []
            for i in range(CREDITOS_GRANDE + CREDITOS_PEQUENO):
                cliente = clientes[0] if i < CREDITOS_GRANDE else clientes[1]
                filas.append((DIAS[i % 5], "ingreso", None, envios, VALOR_CREDITO, 1, f"CR{i:05d}", cliente))
            for i in range(CONTADO):
                filas.append((DIAS[i % 5], "ingreso", efectivo, envios, 12000, 0, f"CO{i:05d}", None))
            for i in range(GASTOS):
                filas.append((DIAS[i % 5], "egreso", efectivo, None, VALOR_GASTO, 0, None, None))
            c.executemany("""INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, es_credito, guia,
                                                     tercero_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", filas)
    finally:
        c.close()
    return {"creditos": CREDITOS_GRANDE + CREDITOS_PEQUENO, "movimientos": len(filas)}


def _celda_de_creditos(html: str, rotulo: str) -> str:
    """El número de la columna «Créditos» del renglón `rotulo` en la cartera al cierre del documento."""
    m = re.search(r"<td>" + re.escape(rotulo) + r'</td><td class="cifra">([^<]*)</td>', html)
    assert m, f"No está el renglón «{rotulo}» de la cartera al cierre"
    return m.group(1)


# ---------------------------------------------------------------------------------------------------------------------
# Informe impreso (imprimir_informe.html)
# ---------------------------------------------------------------------------------------------------------------------
def test_el_informe_impreso_cuenta_los_creditos_con_punto_de_mil(admin, marzo_grande):
    h = admin.get("/imprimir/informe/2026/3").text
    assert _celda_de_creditos(h, "Total") == "1.071"                                    # antes «1071»
    assert re.search(r'<td class="doc-parte">Cliente Uno</td><td class="cifra">1\.000</td>', h)
    assert re.search(r'<td class="doc-parte">Cliente Dos</td><td class="cifra">71</td>', h)
    assert "1.071 créditos sin pagar</small>" in h                                      # la franja de arriba
    assert not re.search(r"(?<![\d.])1071(?![\d.])", h)


def test_el_informe_impreso_del_cajero_sin_la_cartera_completa(admin, cajero, permisos, marzo_grande):
    permisos(cartera=False)
    h = cajero.get("/imprimir/informe/2026/3").text
    assert "Cliente Uno" not in h
    assert _celda_de_creditos(h, "Créditos sin pagar") == "1.071"


# ---------------------------------------------------------------------------------------------------------------------
# Revisión antes de cerrar el mes (services/informes.revision)
# ---------------------------------------------------------------------------------------------------------------------
def test_la_revision_antes_de_cerrar_cuenta_con_punto_de_mil(admin, marzo_grande):
    r = admin.get("/api/informes/mensual/revision", params={"anio": 2026, "mes": 3})
    assert r.status_code == 200, r.text
    items = {i["clave"]: i for i in r.json()["items"]}
    assert items["cartera"]["texto"] == f"Quedan 1.071 créditos sin pagar por {pesos(1071 * VALOR_CREDITO)}."
    assert items["gastos_sin_clasificar"]["texto"].startswith(f"1.000 gastos por {pesos(GASTOS * VALOR_GASTO)} están ")
    assert items["gastos_sin_soporte"]["texto"] == (
        f"1.000 gastos desde {pesos(100000)} no tienen soporte: {pesos(GASTOS * VALOR_GASTO)}.")
    assert (items["cartera"]["n"], items["gastos_sin_clasificar"]["n"], items["gastos_sin_soporte"]["n"]) == (
        1071, 1000, 1000)                                       # los números de la API siguen siendo números


def test_la_revision_en_singular(conn):
    efectivo = db.fila(conn, "SELECT id FROM cuentas WHERE clave = 'efectivo'")["id"]
    conn.execute("INSERT INTO movimientos(fecha, tipo, valor, es_credito, guia) "
                 "VALUES ('2026-03-02', 'ingreso', 5000, 1, 'G1')")
    conn.execute("INSERT INTO movimientos(fecha, tipo, cuenta_id, valor) VALUES ('2026-03-02', 'egreso', ?, 200000)",
                 (efectivo,))
    conn.commit()
    items = {i["clave"]: i for i in informes.revision(conn, 2026, 3, hoy=date(2026, 12, 9))["items"]}
    assert items["cartera"]["texto"] == f"Queda 1 crédito sin pagar por {pesos(5000)}."
    assert items["gastos_sin_clasificar"]["texto"].startswith(f"1 gasto por {pesos(200000)} está sin categoría")
    assert items["gastos_sin_soporte"]["texto"] == f"1 gasto desde {pesos(100000)} no tiene soporte: {pesos(200000)}."


@pytest.mark.parametrize("plazo, estado, texto", [
    ("15", "aviso", "Sin verificar en los últimos 15 días del mes: Nequi 1 (nunca se ha verificado)."),
    ("1", "aviso", "Sin verificar en el último día del mes: Nequi 1 (nunca se ha verificado)."),
    # 0 = no avisar (Configuración › Avisos y plazos), como en Pendientes: antes decía «en los últimos 0 días del mes»
    ("0", "info", "El aviso de saldos sin verificar está apagado en Configuración."),
])
def test_la_revision_de_saldos_sin_verificar_segun_el_plazo(conn, plazo, estado, texto):
    conn.execute("UPDATE cuentas SET saldo_inicial = 0, fecha_saldo_inicial = '2026-03-01' WHERE clave = 'nequi1'")
    conn.execute("INSERT OR REPLACE INTO config(clave, valor) VALUES ('aviso_verificacion_dias', ?)", (plazo,))
    conn.commit()
    r = informes.revision(conn, 2026, 3, hoy=date(2026, 12, 9))
    item = next(i for i in r["items"] if i["clave"] == "cuentas_sin_verificar")
    assert (item["estado"], item["texto"]) == (estado, texto)
    assert (item["n"], bool(item["enlace"])) == ((1, True) if estado == "aviso" else (0, False))


def test_cantidad():
    assert informes.cantidad(0, "crédito", "créditos") == "0 créditos"
    assert informes.cantidad(1, "crédito", "créditos") == "1 crédito"
    assert informes.cantidad(999, "crédito", "créditos") == "999 créditos"
    assert informes.cantidad(1071, "crédito", "créditos") == "1.071 créditos"
    assert informes.cantidad(1234567, "guía", "guías") == "1.234.567 guías"


def test_la_pantalla_cuenta_los_renglones_con_plural():
    """Comprobantes: «2 renglones el mismo día» pasa por plural() de app.js (punto de mil), como las demás cantidades."""
    js = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "informes.js").read_text(encoding="utf-8")
    assert "${f.renglones} renglones" not in js
    assert js.count("plural(f.renglones, 'renglón', 'renglones')") == 2


# ---------------------------------------------------------------------------------------------------------------------
# Excel del mes y carpeta del mes (app/web/meses.py)
# ---------------------------------------------------------------------------------------------------------------------
def _textos(ws) -> list[str]:
    return [c.value for f in ws.iter_rows() for c in f if isinstance(c.value, str)]


def test_el_excel_del_mes_cuenta_la_cartera_con_punto_de_mil(admin, marzo_grande):
    r = admin.get("/api/informes/mensual.xlsx", params={"anio": 2026, "mes": 3})
    assert r.status_code == 200, r.text
    hoja = load_workbook(io.BytesIO(r.content))["Cartera al cierre"]
    assert "Total · 1.071 créditos" in _textos(hoja)                                    # antes «Total · 1071 créditos»


def test_la_carpeta_del_mes_cuenta_con_punto_de_mil(admin, marzo_grande):
    r = admin.get("/api/meses/2026/3/paquete")
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    leame = z.read("Marzo de 2026/Léame.txt").decode("utf-8-sig")
    assert ("Movimientos de marzo de 2026.xlsx: 2.125 movimientos del mes, uno por renglón; los anulados dicen "
            "«Anulado».") in leame                                                         # antes «2125 movimientos»
    assert "Cartera al 31 de marzo de 2026.xlsx: 1.071 créditos que seguían sin pagar ese día." in leame
    assert not re.search(r"(?<![\d.])(2125|1071)(?![\d.])", leame)
    cartera = load_workbook(io.BytesIO(z.read("Marzo de 2026/Cartera al 31 de marzo de 2026.xlsx"))).active
    assert "Total · 1.071 créditos" in _textos(cartera)


def test_el_leame_con_mil_soportes_y_en_singular(conn):
    """El Léame solo, con las cantidades que una prueba de la API no alcanza (mil soportes) y en singular."""
    inf = informes.mensual(conn, 2025, 5, hoy=date(2026, 12, 9))
    usuario = {"nombre": "Administradora"}
    texto = meses._leame(inf, None, "Prontoenvíos", usuario, 1125, [{"valor": 1000}] * 1071, 1000, [])
    assert "Movimientos de mayo de 2025.xlsx: 1.125 movimientos del mes, uno por renglón" in texto
    assert "Cartera al 31 de mayo de 2025.xlsx: 1.071 créditos que seguían sin pagar ese día." in texto
    assert "Soportes: 1.000 archivos (fotos y PDF)." in texto
    assert not re.search(r"(?<![\d.])(1125|1071|1000)(?![\d.])", texto)
    uno = meses._leame(inf, None, "Prontoenvíos", usuario, 1, [{"valor": 1000}], 1, [])
    assert "1 movimiento del mes, uno por renglón" in uno
    assert "1 crédito que seguía sin pagar ese día." in uno
    assert "Soportes: 1 archivo (fotos y PDF)." in uno
