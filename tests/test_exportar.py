"""Pruebas de la exportacion a Excel (API-18, SER-10): nada se vuelve formula, los caracteres que Excel no acepta no
impiden descargar y la hoja de movimientos separa ingresos, egresos y traslados."""
from __future__ import annotations

import io
import zipfile

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.exporters import excel
from app.main import create_app

CLAVE_ADMIN = "prueba-admin-123"
DIA = "2026-03-10"
PELIGROSOS = ["=1+1", "+57 300 000 0000", "-12", "@SUMA(A1)", "=HYPERLINK(\"http://sitio-malo.example\",\"ver\")",
              " =cmd|' /C calc'!A0", "#N/A"]


def _movimiento(**datos):
    base = {"fecha": DIA, "tipo": "egreso", "valor": 5000, "guia": None, "orden": None, "comprobante": None,
            "tercero": None, "descripcion": None, "categoria": None, "cuenta": "Efectivo", "cuenta_destino": None,
            "es_credito": 0, "anulado": 0, "cobrado_en": None}
    return {**base, **datos}


def _sin_formulas(contenido: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        for nombre in z.namelist():
            if nombre.startswith("xl/worksheets/"):
                assert b"<f>" not in z.read(nombre) and b"<f " not in z.read(nombre), nombre


def test_ningun_texto_se_vuelve_formula():
    movs = [_movimiento(descripcion=t, guia=t, tercero=t, categoria=t, orden=t, comprobante=t) for t in PELIGROSOS]
    contenido = excel.movimientos(movs)
    _sin_formulas(contenido)
    ws = openpyxl.load_workbook(io.BytesIO(contenido)).active
    encabezado = [c.value for c in ws[1]]
    for fila, texto in zip(ws.iter_rows(min_row=2), PELIGROSOS):
        celdas = dict(zip(encabezado, fila))
        for columna in ("GUÍA", "ORDEN", "COMPROBANTE", "CLIENTE / TERCERO", "DESCRIPCIÓN", "CATEGORÍA"):
            assert celdas[columna].value == texto and celdas[columna].data_type == "s", (columna, texto)
        if texto.lstrip()[0] in "=+-@":
            assert celdas["DESCRIPCIÓN"].quotePrefix


def test_caracteres_de_control_no_impiden_exportar():
    movs = [_movimiento(descripcion="Pago\x07 urgente\x00", tercero="Cliente\x1b uno")]
    ws = openpyxl.load_workbook(io.BytesIO(excel.movimientos(movs))).active
    encabezado = [c.value for c in ws[1]]
    celdas = dict(zip(encabezado, ws[2]))
    assert celdas["DESCRIPCIÓN"].value == "Pago urgente" and celdas["CLIENTE / TERCERO"].value == "Cliente uno"
    libro = openpyxl.load_workbook(io.BytesIO(excel.movimientos([], titulo="Mov\x01imientos de marzo / abril? *")))
    assert libro.sheetnames == ["Movimientos de marzo abril"]
    assert excel.titulo_de_hoja("'[]'") == "Movimientos"


def test_columnas_de_la_hoja_de_movimientos():
    movs = [
        _movimiento(tipo="ingreso", valor=12000, guia="G1"),
        _movimiento(tipo="egreso", valor=3000, descripcion="tintos"),
        _movimiento(tipo="transferencia", valor=1000, cuenta_destino="Banco"),
        _movimiento(tipo="ingreso", valor=18000, es_credito=1, tercero="Notaría"),
        _movimiento(tipo="ingreso", valor=9000, es_credito=1, cobrado_en="2026-03-15"),
        _movimiento(tipo="egreso", valor=700, anulado=1),
        _movimiento(fecha="fecha vieja mal escrita"),
    ]
    ws = openpyxl.load_workbook(io.BytesIO(excel.movimientos(movs))).active
    assert [c.value for c in ws[1]] == excel.COLUMNAS_MOVIMIENTOS == [
        "FECHA", "TIPO", "GUÍA", "ORDEN", "COMPROBANTE", "CLIENTE / TERCERO", "DESCRIPCIÓN", "CATEGORÍA", "CUENTA",
        "CUENTA DESTINO", "ENTRADA", "SALIDA", "TRASLADO", "CRÉDITO", "ESTADO"]
    filas = [dict(zip(excel.COLUMNAS_MOVIMIENTOS, [c.value for c in f])) for f in ws.iter_rows(min_row=2)]
    assert len(filas) == len(movs)                    # sin fila de totales
    ingreso, egreso, traslado, credito, cobrado, anulado, vieja = filas
    assert (ingreso["TIPO"], ingreso["ENTRADA"], ingreso["SALIDA"], ingreso["TRASLADO"]) == ("Venta", 12000, None, None)
    assert (egreso["TIPO"], egreso["ENTRADA"], egreso["SALIDA"]) == ("Gasto", None, 3000)
    assert (traslado["TIPO"], traslado["TRASLADO"], traslado["CUENTA DESTINO"]) == ("Traslado", 1000, "Banco")
    # Revision: la venta a credito va en CRÉDITO y no en ENTRADA (como en los informes: no entra a la caja hasta que se
    # paga; el pago de credito es otro movimiento con su propia entrada). Asi la suma de ENTRADA no cuenta dos veces.
    assert (credito["ENTRADA"], credito["CRÉDITO"], credito["ESTADO"]) == (None, 18000, "Pendiente")
    assert (cobrado["ENTRADA"], cobrado["CRÉDITO"], cobrado["ESTADO"]) == (None, 9000, "Pagado el 15/03/2026")
    assert ingreso["CRÉDITO"] is None and egreso["CRÉDITO"] is None
    assert ws.cell(row=5, column=14).number_format == excel.FMT_PESOS
    assert anulado["ESTADO"] == "Anulado"
    assert ingreso["FECHA"].date().isoformat() == DIA
    assert vieja["FECHA"] == "fecha vieja mal escrita"


@pytest.fixture
def admin(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "datos", abrir_navegador=False))
    c = TestClient(app)
    r = c.post("/primer-uso", data={"negocio": "=Negocio", "nombre": "Administradora", "usuario": "admin",
                                    "clave": CLAVE_ADMIN, "clave2": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c


def test_descargas_con_textos_peligrosos(admin):
    cuentas = {c["clave"]: c["id"] for c in admin.get("/api/catalogos").json()["cuentas"] if c.get("clave")}
    cat = admin.post("/api/categorias", json={"nombre": "=HYPERLINK(\"http://x\")", "tipo": "egreso"}).json()
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 2500, "categoria_id": cat["id"],
                                             "cuenta_id": cuentas["efectivo"], "descripcion": "=1+1 \x07 tintos"})
    assert r.status_code == 200, r.text
    admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "ingreso", "valor": 9000, "es_credito": True,
                                         "tercero_nombre": "@Cliente", "guia": "G1"})
    for url, params in (("/api/informes/mensual.xlsx", {"anio": 2026, "mes": 3}),
                        ("/api/movimientos/exportar", {"desde": "2026-03-01", "hasta": "2026-03-31"})):
        r = admin.get(url, params=params)
        assert r.status_code == 200 and r.headers["content-type"] == excel.MIME, url
        _sin_formulas(r.content)
        libro = openpyxl.load_workbook(io.BytesIO(r.content))
        textos = [c.value for ws in libro.worksheets for fila in ws.iter_rows() for c in fila
                  if isinstance(c.value, str)]
        assert any(t.startswith("=1+1") for t in textos)
        assert not any("\x07" in t for t in textos)
    libro = openpyxl.load_workbook(io.BytesIO(admin.get("/api/informes/mensual.xlsx",
                                                        params={"anio": 2026, "mes": 3}).content))
    hoja = libro["Ingresos y egresos"]
    assert hoja["A1"].value.startswith("=Negocio") and hoja["A1"].data_type == "s"
    etiquetas = [c.value for fila in hoja.iter_rows() for c in fila if isinstance(c.value, str)]
    assert "Ventas a crédito del mes" in etiquetas
    assert not any("por cobrar" in t for t in etiquetas)
