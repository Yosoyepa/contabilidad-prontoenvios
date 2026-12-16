"""Informes, el Excel (app/exporters/excel_informes.py): el del mes, con el estado del mes, el dia por dia con
«Acumulado del mes», las categorias, la nota del saldo inicial (REN-04), el comparativo (F17) y la cartera al
cierre; y el del año (IF9). Nada dice «por cobrar» de lo vendido a credito (REN-07)."""
from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook

from test_informes_servicio import armar_marzo


@pytest.fixture
def marzo(admin, sql):
    return armar_marzo(sql)


def _libro(cliente, url, **params):
    r = cliente.get(url, params=params)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    return r, load_workbook(io.BytesIO(r.content))


def _textos(ws):
    return [c.value for f in ws.iter_rows() for c in f if isinstance(c.value, str)]


def _fila_con(ws, texto):
    for f in ws.iter_rows():
        if any(c.value == texto for c in f):
            return [c.value for c in f]
    raise AssertionError(f"No está «{texto}» en la hoja {ws.title}")


def test_excel_del_mes(admin, marzo, sql):
    sql("UPDATE cuentas SET saldo_inicial = 50000, fecha_saldo_inicial = '2026-03-15' WHERE clave = 'banco'")
    r, libro = _libro(admin, "/api/informes/mensual.xlsx", anio=2026, mes=3)
    assert 'filename="ingresos_egresos_marzo_2026.xlsx"' in r.headers["content-disposition"]
    assert libro.sheetnames == ["Ingresos y egresos", "Por categoría", "Comparativo", "Cartera al cierre",
                                "Movimientos"]
    ws = libro["Ingresos y egresos"]
    assert ws["A1"].value == "Prontoenvíos Pasto — Ingresos y egresos de marzo de 2026"
    textos = _textos(ws)
    assert "Ventas a crédito del mes" in textos and not any("por cobrar" in t for t in textos)   # REN-07
    assert "ACUMULADO DEL MES" in textos and "SALDO" not in textos                               # IF2
    assert 168000 in _fila_con(ws, "= Queda en el negocio")
    assert 8000 in _fila_con(ws, "De ellas, sin pagar al 31 de marzo")
    cats = _textos(libro["Por categoría"])
    assert any(t.startswith("Bancos y Nequi cuenta los movimientos desde el 15 de marzo de 2026") for t in cats)
    comp = libro["Comparativo"]
    fila = _fila_con(comp, "Vendido")
    assert fila[1:4] == [356000, 40000, 25000]
    assert "mes incompleto: con datos del 2 al 20" in _textos(comp)
    cartera = _textos(libro["Cartera al cierre"])
    assert "Acme Service" in cartera and "Notaría Segunda" not in cartera
    for hoja in libro.worksheets:                   # sin formulas en ninguna hoja
        for f in hoja.iter_rows():
            for c in f:
                assert c.data_type != "f", (hoja.title, c.coordinate)


def test_las_columnas_de_pesos_del_dia_por_dia_tienen_el_mismo_ancho_minimo(admin, marzo):
    """La columna «VENDIDO A CRÉDITO» tenía 12 de ancho, menos que todas las demás de pesos (16 a 20): las cifras quedaban
    pegadas al borde y el encabezado partido. Todas las de pesos del día por día, 16 o más."""
    _, libro = _libro(admin, "/api/informes/mensual.xlsx", anio=2026, mes=3)
    ws = libro["Ingresos y egresos"]
    encabezado = next(f for f in ws.iter_rows() if f[0].value == "FECHA")
    for c in encabezado[2:]:
        assert ws.column_dimensions[c.column_letter].width >= 16, (c.value, c.column_letter)


def test_excel_del_mes_suma_igual_que_el_informe(admin, marzo):
    totales = admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()["totales"]
    _, libro = _libro(admin, "/api/informes/mensual.xlsx", anio=2026, mes=3)
    ws = libro["Movimientos"]
    columnas = [c.value for c in ws[1]]
    filas = [dict(zip(columnas, [c.value for c in f])) for f in ws.iter_rows(min_row=2)]
    vigentes = [f for f in filas if f["ESTADO"] != "Anulado"]
    # PE-42: las columnas se leen por su encabezado, ENTRADA y SALIDA con las palabras del glosario (PE-37,
    # exporters/excel.py); antes eran INGRESO y EGRESO
    assert sum(f["ENTRADA"] or 0 for f in vigentes) == totales["ingresos"]
    assert sum(f["CRÉDITO"] or 0 for f in vigentes) == totales["creditos"]
    assert sum(f["SALIDA"] or 0 for f in vigentes) == totales["gastos"] + totales["retiros"]


def test_excel_del_anio(admin, marzo):
    r, libro = _libro(admin, "/api/informes/anual.xlsx", anio=2026)
    assert 'filename="resumen_2026.xlsx"' in r.headers["content-disposition"]
    assert libro.sheetnames == ["Resumen del año", "Gastos por categoría"]
    ws = libro["Resumen del año"]
    assert ws["A1"].value == "Prontoenvíos Pasto — Resumen del año 2026"
    marzo_fila = _fila_con(ws, "Marzo")
    assert marzo_fila[1:9] == [333000, 15000, 348000, 168000, 180000, 12000, 168000, 23000]
    enero = _fila_con(ws, "Enero")
    assert all(v is None for v in enero[1:9])        # mes sin datos: celdas vacias, no ceros
    total = _fila_con(ws, "Total del año")
    assert total[1] == 373000
    gastos = libro["Gastos por categoría"]
    personal = _fila_con(gastos, "Pagos a personal")
    assert personal[3] == 150000 and personal[-1] == 150000
