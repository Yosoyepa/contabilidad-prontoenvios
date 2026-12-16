"""Pruebas del importador: libros CONTROL CAJA DIARIA, INGRESOS Y EGRESOS (mensual) y reportes de la plataforma.

Los libros de prueba se escriben en tmp_path: la mayoria con un escritor .xlsx minimo (permite formulas
con el valor que Excel deja guardado) y algunos con openpyxl. La ultima prueba usa copias de los libros
reales si estan disponibles (variable IMPORTADOR_MUESTRAS) y se omite si no.
"""
from __future__ import annotations

import json
import os
import time
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import pytest
from openpyxl import Workbook

from app.importers import ErrorFormato, caja_diaria, commit, deshacer, detectar_plantilla, plataforma, preview
from app.importers.common import (
    Hoja, LibroXlsx, interpretar_referencias, nombre_tercero, parse_ref, parsear_nombre_fecha, ref_celda,
    resolver_fechas,
)
from app.services import movimientos as mv
from app.services.movimientos import ErrorValidacion

HOY = date(2026, 12, 6)

# ---------------------------------------------------------------------------
# Ayudas para construir hojas y libros
# ---------------------------------------------------------------------------


class F:
    """Celda con formula y el valor que Excel dejo guardado."""

    def __init__(self, formula: str, valor=None):
        self.formula = formula
        self.valor = valor


def tabla(filas, inicio: str = "A1") -> dict:
    """Celdas {ref: valor} de una tabla que empieza en 'inicio' (None = celda vacia)."""
    f0, c0 = parse_ref(inicio)
    celdas = {}
    for i, fila in enumerate(filas):
        for j, v in enumerate(fila):
            if v is not None:
                celdas[ref_celda(f0 + i, c0 + j)] = v
    return celdas


def hoja(nombre: str, celdas: dict) -> Hoja:
    valores, formulas = {}, {}
    for ref, v in celdas.items():
        pos = parse_ref(ref)
        if isinstance(v, F):
            formulas[pos] = v.formula
            v = v.valor
        if v is not None:
            valores[pos] = v
    return Hoja(nombre, valores, formulas)


def _celda_xml(ref: str, v) -> str:
    if isinstance(v, F):
        guardado = "" if v.valor is None else f"<v>{v.valor}</v>"
        return f'<c r="{ref}"><f>{escape(v.formula)}</f>{guardado}</c>'
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f'<c r="{ref}"><v>{v}</v></c>'
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>'


def _hoja_xml(celdas: dict) -> str:
    filas: dict[int, list] = {}
    for ref, v in celdas.items():
        f, c = parse_ref(ref)
        filas.setdefault(f, []).append((c, ref, v))
    partes = []
    for f in sorted(filas):
        celdas_fila = sorted(filas[f], key=lambda x: x[0])
        partes.append(f'<row r="{f}">' + "".join(_celda_xml(ref, v) for _, ref, v in celdas_fila) + "</row>")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(partes)}</sheetData></worksheet>')


def escribir_xlsx(ruta, hojas: dict[str, dict], modificado: datetime | None = None) -> Path:
    """Libro .xlsx minimo: una hoja por entrada {nombre: {ref: valor | F(...)}}."""
    ruta = Path(ruta)
    tipo_hoja = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{tipo_hoja}"/>'
                             for i in range(1, len(hojas) + 1))
                   + "</Types>")
        z.writestr("_rels/.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                   'officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name={quoteattr(n)} sheetId="{i}" r:id="rId{i}"/>'
                             for i, n in enumerate(hojas, 1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                             f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(hojas) + 1))
                   + "</Relationships>")
        for i, celdas in enumerate(hojas.values(), 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _hoja_xml(celdas))
        if modificado:
            z.writestr("docProps/core.xml",
                       '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
                       'core-properties" xmlns:dcterms="http://purl.org/dc/terms/" '
                       'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                       f'<dcterms:modified xsi:type="dcterms:W3CDTF">{modificado:%Y-%m-%dT%H:%M:%SZ}</dcterms:modified>'
                       '</cp:coreProperties>')
    return ruta


def dia_simple(ventas, gastos=()) -> dict:
    """Hoja de caja (formato 2025): ventas [(guia, orden, efectivo, nequi, credito)], gastos [(detalle, efectivo, nequi)]."""
    filas = [["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS "]]
    filas += [[i, *v] for i, v in enumerate(ventas, 1)]
    f_total = len(filas) + 1
    celdas = tabla(filas)
    celdas[f"A{f_total}"] = "TOTAL"
    for k, col in enumerate("DEF"):
        celdas[f"{col}{f_total}"] = F(f"SUM({col}2:{col}{f_total - 1})", sum(v[2 + k] or 0 for v in ventas))
    bloque = [["GASTOS"], ["DETALLE", "EFECTIVO", "NEQUI"], *[list(g) for g in gastos]]
    f_tg = 3 + len(bloque)
    bloque.append(["TOTAL GASTOS", F(f"SUM(I5:I{f_tg - 1})", sum(g[1] or 0 for g in gastos)),
                   F(f"SUM(J5:J{f_tg - 1})", sum(g[2] or 0 for g in gastos))])
    celdas.update(tabla(bloque, "H3"))
    return celdas


def celdas_caja_completa(total_nequi=11000) -> dict:
    """Un dia con todo: contado, Nequi, credito, varios pagos en una fila, recaudo, gastos, ENTREGAS y cuadre."""
    return {
        **tabla([
            ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS "],
            [1, 6110841000001, None, 10000, None, None],
            [2, 6110841000002, 1470, None, 8000, None],
            [3, 6110841000003, "FULANA DEBE", None, None, 12000],
            [4, 6110841000004, None, 5000, 3000, None],
            [5, None, "pago credito raul", 20000, None, None],
            [6, None, None, None, None, None],
            ["TOTAL", None, None, F("SUM(D2:D7)", 35000), F("SUM(E2:E7)", total_nequi), F("SUM(F2:F7)", 12000)],
        ]),
        **tabla([
            ["GASTOS"],
            ["DETALLE", "EFECTIVO", "NEQUI"],
            ["cafeteria 1602", 3000, None],
            ["recarga celular", None, 2000],
            [7781, 1500, None],
            ["TOTAL GASTOS", F("SUM(I5:I7)", 4500), F("SUM(J5:J7)", 2000)],
            [None],
            ["EFECTIVO", F("D8", 35000)],
            ["GASTOS", F("I8", 4500)],
            ["ENTREGAS", 20000],
            ["TOTAL", F("I10-I11-I12", 10500)],
            ["ENTREGO EFECTIVO", 10000],
        ], "H3"),
    }


def libro_mensual(ruta, modificado: datetime | None = None) -> Path:
    """Libro mensual de julio con hojas de dia, control bancos, CUENTAS POR COBRAR y el resumen."""
    resumen = tabla([
        ["FECHA", "CONCEPTO", "INGRESOS", "EGRESOS", "BANCOS CAJA SOCIAL"],
        [1, "VENTAS", 50000, None, None],
        [None, "GASTOS", None, 7000, None],
        [None, "IMPUESTO ICA", None, 30000, None],
        [2, "VENTAS", 99999, None, None],
        [None, "RETIRO PROPIETARIA", None, 50000, None],
        [None, "SALDO INICIAL", 500000, None, None],
        [None, None, None, None, 25000],
        [None, "CONTADOR", None, None, None],
        [5, "ARRIENDO", None, 900000, None],
    ])
    encabezado_dia = ["guia", "Destino", "Total", "reseiver_name", None, "DETALLE", "TOTAL"]
    dia1 = tabla([
        ["CONTADOS", None, None, None, None, "GASTOS"],
        encabezado_dia,
        [6110841234567, "PASTO NARINO", 20000, "JUAN PEREZ", None, "cafeteria 1602", 7000],
        ["pago credito", None, 30000, "FULANA DEBE", None, "TOTAL", F("SUM(G3:G3)", 7000)],
        ["TOTAL", None, F("SUM(C3:C4)", 50000)],
    ])
    dia2 = tabla([
        ["CONTADOS"],
        encabezado_dia,
        [6110845555555, "IPIALES", 10000, "ANA", None, "TOTAL", 0],
        ["TOTAL", None, F("SUM(C3:C3)", 10000)],
    ])
    dia3 = tabla([["CONTADOS"], encabezado_dia])          # plantilla vacia
    bancos = tabla([
        ["Columna1", "GUIA", "REMITENTE", "CONCEPTO", "ENTRADAS", "SALIDAS", "SALDO"],
        [1, 6110849999999, "ANA LOPEZ", None, 40000, None, None],
        [None, None, None, "cuota de manejo", None, 15000, None],
        [3, None, "FULANA", "pago credito", 13000, None, None],
        [None, None, None, "SALDO INICIAL", 100000, None, None],
    ])
    cartera = tabla([
        ["FECHA", "GUIA", "DESTINO", "TOTAL", "REMITENTE"],
        ["JUNIO"],
        [10, 6110841111111, "IPIALES", 12000, "COLEGIO PRUEBA NORTE", "pendiente"],
        [None, 6110842222222, "TUMACO", 8000, "LUIS PEREZ"],
        ["OCTUBRE"],
        [5, 6110843333333, "CALI", 9000, "ROSA DIAZ"],
        ["JULIO"],
        [2, 6110844444444, "PASTO", "abono", "PEDRO"],
    ])
    return escribir_xlsx(ruta, {"MENU": {"A1": "MENU PRINCIPAL"}, "ingresos y egresos": resumen, "1": dia1,
                                "2": dia2, "3": dia3, "control bancos": bancos, "CUENTAS POR COBRAR ": cartera},
                         modificado)


def libro_fechas(ruta) -> Path:
    """Libro de caja con hojas sin ano, fechas mal digitadas, una hoja sin fecha y hojas que no son de caja."""
    nombres = ["30-12", "31-12", "02-01-2025", "03-01-2025", "04-03-2025", "06-01-2025", "13-01-2005", "14-01-2025",
               "SABADO"]
    hojas = {"FORMATO CUADRE DE CAJA": {"A1": "FORMATO CUADRE DE CAJA", "A3": "EFECTIVO", "B3": 0}}
    for i, n in enumerate(nombres):
        hojas[n] = dia_simple([(6110843000000 + i, None, 1000 * (i + 1), None, None)])
    hojas["Hoja1"] = {"A1": "notas varias"}
    return escribir_xlsx(ruta, hojas)


def _movs(conn, importacion_id=None) -> list[dict]:
    sql = """SELECT m.*, c.clave AS cat, cu.clave AS cta, t.nombre AS tercero
             FROM movimientos m LEFT JOIN categorias c ON c.id = m.categoria_id
             LEFT JOIN cuentas cu ON cu.id = m.cuenta_id LEFT JOIN terceros t ON t.id = m.tercero_id"""
    if importacion_id is None:
        return [dict(r) for r in conn.execute(sql + " ORDER BY m.id")]
    return [dict(r) for r in conn.execute(sql + " WHERE m.importacion_id = ? ORDER BY m.id", (importacion_id,))]


def _contar(conn, tabla_sql: str, where: str = "", *args) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {tabla_sql} {where}", args).fetchone()[0]


# ---------------------------------------------------------------------------
# Textos y fechas
# ---------------------------------------------------------------------------


def test_parsear_nombre_fecha_variantes():
    f = parsear_nombre_fecha("01-10", hoy=HOY)
    assert (f.dia, f.mes, f.anio) == (1, 10, None)
    f = parsear_nombre_fecha("25022025", hoy=HOY)
    assert (f.dia, f.mes, f.anio) == (25, 2, 2025)
    f = parsear_nombre_fecha("18y20-01-205", hoy=HOY)
    assert (f.dia, f.mes, f.anio, f.anio_texto, f.dias_extra) == (18, 1, None, "205", [20])
    assert f.anio_invalido
    f = parsear_nombre_fecha("31 DE MAYO Y 3 DE JUNIO DE 2025", hoy=HOY)
    assert (f.dia, f.mes, f.anio, f.dias_extra) == (31, 5, 2025, [3])
    f = parsear_nombre_fecha("13-06-2005", hoy=HOY)
    assert (f.dia, f.mes, f.anio, f.anio_texto) == (13, 6, None, "2005")
    f = parsear_nombre_fecha("SABADO", hoy=HOY)
    assert f.dia is None and f.mes is None


def test_resolver_fechas_infiere_el_anio_y_corrige_digitacion():
    nombres = ["30-12", "31-12", "02-01-2025", "03-01-2025", "04-03-2025", "06-01-2025", "13-01-2005", "14-01-2025"]
    r = resolver_fechas([parsear_nombre_fecha(n, hoy=HOY) for n in nombres], hoy=HOY)
    assert [x.fecha.isoformat() for x in r] == ["2024-12-30", "2024-12-31", "2025-01-02", "2025-01-03", "2025-01-04",
                                               "2025-01-06", "2025-01-13", "2025-01-14"]
    assert [x.confianza for x in r] == ["inferida", "inferida", "exacta", "exacta", "corregida", "exacta", "corregida",
                                       "exacta"]
    assert "04-03-2025" in r[4].nota and "04-01-2025" in r[4].nota
    assert "«2005»" in r[6].nota


def test_resolver_fechas_sin_anio_usa_el_anio_indicado_o_la_fecha_de_guardado():
    items = [parsear_nombre_fecha(n, hoy=HOY) for n in ("30-12", "31-12", "02-01")]
    r = resolver_fechas(items, anio_base=2023, hoy=HOY)
    assert [x.fecha for x in r] == [date(2023, 12, 30), date(2023, 12, 31), date(2024, 1, 2)]
    assert {x.confianza for x in r} == {"inferida"}
    r = resolver_fechas(items, ultima_modificacion=datetime(2025, 1, 5, 18, 0), hoy=HOY)
    assert [x.fecha for x in r] == [date(2024, 12, 30), date(2024, 12, 31), date(2025, 1, 2)]
    r = resolver_fechas(items, hoy=HOY)
    assert [x.fecha for x in r] == [None, None, None]
    assert {x.confianza for x in r} == {"desconocida"}


def test_nombre_tercero_limpia_los_textos_de_las_planillas():
    assert nombre_tercero("FULANA DEBE") == "FULANA"
    assert nombre_tercero("teresa diaz debe") == "teresa diaz"
    assert nombre_tercero("debe rosa diaz") == "rosa diaz"
    assert nombre_tercero("07 nov ANA LOPEZ OS 1378") == "ANA LOPEZ"
    assert nombre_tercero("pago credito raul") == "raul"
    assert nombre_tercero("JULIO PRUEBA") == "JULIO PRUEBA"      # un mes sin numero al lado es un nombre
    assert nombre_tercero("PAGO CREDITO ago 22") is None
    assert nombre_tercero("pago ingreso 18 octubre") is None
    assert nombre_tercero("pagado el dia 12 oct") is None
    assert nombre_tercero("") is None


def test_interpretar_referencias_separa_guia_orden_y_comprobante():
    assert interpretar_referencias(6110841234567)["guia"] == "6110841234567"
    r = interpretar_referencias(6110841234567, 1408)
    assert (r["guia"], r["orden"]) == ("6110841234567", "1408")
    r = interpretar_referencias(None, "1470 envio whatsapp")
    assert (r["orden"], r["descripcion"]) == ("1470", "envio whatsapp")
    r = interpretar_referencias(None, "recibo 77261")
    assert r["comprobante"] == "77261" and r["guia"] is None


# ---------------------------------------------------------------------------
# Caja diaria (hojas en memoria)
# ---------------------------------------------------------------------------


def test_caja_encabezados_de_los_distintos_formatos():
    enc = caja_diaria.encontrar_encabezado
    # Octubre 2024 y 2025: No. | GUIA | ORDEN | EFECTIVO | NEQUI | CREDITOS (con titulo arriba)
    h = hoja("01-10", tabla([["CONTROL CAJA DIARIA"], [None], ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS "]]))
    assert enc(h) == (3, 2, 3, [(4, "efectivo"), (5, "nequi1"), (6, "credito")])
    # NEQUI 1 / NEQUI 2, sin columna No. ni ORDEN
    h = hoja("x", tabla([["GUIA", "EFECTIVO", "NEQUI 1", "NEQUI 2", "POR COBRAR"]]))
    assert enc(h) == (1, 1, None, [(2, "efectivo"), (3, "nequi1"), (4, "nequi2"), (5, "credito")])
    # Encabezados con la codificacion danada ('GuÃ\xada' = 'Guía')
    danado = ["No.", "Guía".encode("utf-8").decode("cp1252"), "ORDEN", "EFECTIVO",
              "CRÉDITOS".encode("utf-8").decode("cp1252")]
    assert enc(hoja("x", tabla([danado]))) == (1, 2, 3, [(4, "efectivo"), (5, "credito")])
    # Un reporte de guias no es una hoja de caja
    assert enc(hoja("x", tabla([["Guía", "Destino", "Total"]]))) is None


def test_caja_lee_ventas_creditos_gastos_entregas_y_cuadre():
    dia = caja_diaria.leer_hoja(hoja("05-10-2024", celdas_caja_completa()))
    assert dia.advertencias == []
    ingresos = [(m.valor, m.cuenta, m.es_credito, m.categoria, m.tercero) for m in dia.movimientos if m.tipo == "ingreso"]
    assert ingresos == [
        (10000, "efectivo", False, None, None),
        (8000, "nequi1", False, None, None),
        (12000, None, True, None, "FULANA"),          # credito: el cliente sale de 'FULANA DEBE'
        (5000, "efectivo", False, None, None),        # una fila con dos pagos -> dos movimientos
        (3000, "nequi1", False, None, None),
        (20000, "efectivo", False, "recaudo", "raul"),
    ]
    orden = next(m for m in dia.movimientos if m.valor == 8000)
    assert (orden.guia, orden.orden, orden.ref) == ("6110841000002", "1470", "05-10-2024!E3")
    egresos = [(m.valor, m.cuenta, m.categoria, m.comprobante) for m in dia.movimientos if m.tipo == "egreso"]
    assert egresos == [
        (3000, "efectivo", None, "1602"),
        (2000, "nequi_gastos", None, None),
        (1500, "efectivo", None, "7781"),
        (20000, "efectivo", "propietaria", None),     # ENTREGAS del cuadre
    ]
    assert dia.info["efectivo_esperado"] == 10500
    assert dia.info["efectivo_entregado"] == 10000


def test_caja_avisa_si_el_total_de_excel_no_coincide_con_las_filas():
    dia = caja_diaria.leer_hoja(hoja("05-10-2024", celdas_caja_completa(total_nequi=9000)))
    assert len(dia.advertencias) == 1
    aviso = dia.advertencias[0]
    assert "NEQUI" in aviso and "$ 9.000" in aviso and "$ 11.000" in aviso and "SUM(E2:E7)" in aviso
    assert len(dia.movimientos) == 10        # se importan las filas, no el total


def test_caja_por_cobrar_nequi_nombrado_textos_y_negativos():
    celdas = {
        **tabla([
            ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI 1", "NEQUI 2"],
            [1, 6110842000001, None, 15000, None, None],          # marcado por la formula POR COBRAR
            [2, 6110842000002, "nequi 2", None, 7000, None],        # el pago entro a Nequi 2
            [3, 6110842000003, None, "pendiente", 4000, None],      # texto en EFECTIVO
            [4, 6110842000004, None, -5000, None, None],            # negativo
            [5, 6110842000005, "anular", 6000, None, None],         # dice anular pero tiene valor
            [6, 6110842000006, None, "no pago", None, None],        # solo texto
            [None, "TOTAL", None, F("SUM(D2:D7)", 16000), F("SUM(E2:E7)", 11000), F("SUM(F2:F7)", 0)],
        ]),
        **tabla([["POR COBRAR", F("D2", 15000)]], "J20"),
    }
    dia = caja_diaria.leer_hoja(hoja("02-10", celdas))
    movs = [(m.valor, m.cuenta, m.es_credito) for m in dia.movimientos]
    assert movs == [(15000, None, True), (7000, "nequi2", False), (4000, "nequi1", False), (6000, "efectivo", False)]
    texto = next(m for m in dia.movimientos if m.valor == 4000)
    assert texto.descripcion == "pendiente"
    avisos = " | ".join(dia.advertencias)
    assert len(dia.advertencias) == 5
    assert "POR COBRAR" in avisos and "1 ventas" in avisos
    assert "02-10!D4: texto «pendiente»" in avisos
    assert "02-10!D5: valor negativo" in avisos
    assert "dice «anular»" in avisos
    assert "02-10!D7: la fila tiene texto «no pago»" in avisos


def test_caja_gastos_sin_encabezados():
    celdas = {
        **tabla([["GUIA", "EFECTIVO"], [6110843000001, 9000], ["TOTAL", F("SUM(B2:B2)", 9000)]]),
        **tabla([["GASTOS"], ["bolsas", 2000, None], ["taxi", None, 3000], ["TOTAL", F("SUM(E2:E3)", 2000)]], "D1"),
    }
    dia = caja_diaria.leer_hoja(hoja("07-10", celdas))
    assert [(m.tipo, m.valor, m.cuenta) for m in dia.movimientos] == [
        ("ingreso", 9000, "efectivo"), ("egreso", 2000, "efectivo"), ("egreso", 3000, "nequi_gastos")]
    assert any("no tienen encabezados" in a for a in dia.advertencias)


# ---------------------------------------------------------------------------
# Deteccion y errores de formato
# ---------------------------------------------------------------------------


def test_detectar_plantilla(tmp_path):
    caja = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    assert detectar_plantilla(caja) == "caja_diaria"
    assert detectar_plantilla(libro_mensual(tmp_path / "INGRESOS Y EGRESOS JULIO - 2026.xlsm")) == "mensual"
    csv = tmp_path / "report.csv"
    csv.write_text("Guía;Destino;Total;sender_name;reseiver_name\n6110841234567;PASTO; 3.000 ;A;B\n", encoding="utf-8")
    assert detectar_plantilla(csv) == "reporte_plataforma"

    wb = Workbook()
    wb.active.append(["Producto", "Cantidad"])
    wb.active.append(["Sobres", 3])
    otro = tmp_path / "otro.xlsx"
    wb.save(otro)
    assert detectar_plantilla(otro) is None
    roto = tmp_path / "roto.xlsx"
    roto.write_bytes(b"esto no es un zip")
    assert detectar_plantilla(roto) is None
    viejo = tmp_path / "viejo.xls"
    viejo.write_bytes(b"\xd0\xcf\x11\xe0")
    assert detectar_plantilla(viejo) is None
    texto = tmp_path / "notas.csv"
    texto.write_text("a;b;c\n1;2;3\n", encoding="utf-8")
    assert detectar_plantilla(texto) is None


def test_errores_de_formato_son_errores_de_validacion(conn, tmp_path):
    assert issubclass(ErrorFormato, ErrorValidacion)
    viejo = tmp_path / "viejo.xls"
    viejo.write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(ErrorFormato, match=r"\.xls"):
        preview(conn, viejo)
    roto = tmp_path / "roto.xlsx"
    roto.write_bytes(b"esto no es un zip")
    with pytest.raises(ErrorFormato):
        preview(conn, roto)
    with pytest.raises(ErrorFormato):
        preview(conn, tmp_path / "no_existe.xlsx")
    wb = Workbook()
    wb.active.append(["Producto", "Cantidad"])
    otro = tmp_path / "otro.xlsx"
    wb.save(otro)
    with pytest.raises(ErrorFormato, match="No se reconoce"):
        commit(conn, otro)
    texto = tmp_path / "notas.csv"
    texto.write_text("a;b;c\n1;2;3\n", encoding="utf-8")
    with pytest.raises(ErrorFormato):
        preview(conn, texto)
    caja = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    with pytest.raises(ErrorValidacion, match="modo_duplicados"):
        preview(conn, caja, {"modo_duplicados": "sumar"})
    assert _contar(conn, "importaciones") == 0


def test_libro_de_caja_escrito_con_openpyxl(conn, tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "FORMATO CUADRE DE CAJA"
    ws["A1"] = "FORMATO CUADRE DE CAJA"
    ws = wb.create_sheet("03-02-2025")
    for fila in (["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS"],
                 [1, 6110845000001, "1450 envio whatsapp", 4000, None, None],
                 [2, 6110845000002, None, None, 6000, None],
                 ["TOTAL", None, None, "=SUM(D2:D3)", "=SUM(E2:E3)", "=SUM(F2:F3)"]):
        ws.append(fila)
    ruta = tmp_path / "caja_openpyxl.xlsx"
    wb.save(ruta)
    assert detectar_plantilla(ruta) == "caja_diaria"
    pv = preview(conn, ruta)
    assert pv["advertencias"] == []
    (d,) = pv["dias"]
    assert (d["fecha"], d["confianza"], d["n_movimientos"], d["ingresos"]) == ("2025-02-03", "exacta", 2, 10000)
    assert d["por_cuenta"] == {"efectivo": {"ingresos": 4000, "egresos": 0}, "nequi1": {"ingresos": 6000, "egresos": 0}}


# ---------------------------------------------------------------------------
# Vista previa, importacion, duplicados, reemplazo y deshacer
# ---------------------------------------------------------------------------


def test_preview_no_guarda_nada_y_cumple_el_contrato(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    tablas = ("movimientos", "importaciones", "dias_importados", "cierres", "terceros", "guias_plataforma", "bitacora")
    antes = {t: _contar(conn, t) for t in tablas}
    pv = preview(conn, ruta)
    assert {t: _contar(conn, t) for t in tablas} == antes
    assert not conn.in_transaction
    for clave in ("archivo", "sha256", "plantilla", "ya_importado", "advertencias", "dias", "guias_plataforma", "totales"):
        assert clave in pv
    assert (pv["archivo"], pv["plantilla"], pv["ya_importado"]) == ("caja.xlsx", "caja_diaria", False)
    tot = pv["totales"]
    assert (tot["dias"], tot["movimientos"], tot["ingresos"], tot["egresos"], tot["creditos"]) == (1, 10, 46000, 26500, 12000)
    (d,) = pv["dias"]
    for clave in ("clave", "hoja", "fuente", "fecha", "fecha_texto", "confianza", "estado", "n_movimientos", "ingresos",
                  "egresos", "creditos", "por_cuenta", "advertencias"):
        assert clave in d
    assert (d["clave"], d["fuente"], d["fecha"], d["confianza"], d["estado"]) == (
        "caja_diaria|05-10-2024", "caja_diaria", "2024-10-05", "exacta", "nuevo")
    assert d["por_cuenta"] == {"efectivo": {"ingresos": 35000, "egresos": 24500},
                               "nequi1": {"ingresos": 11000, "egresos": 0},
                               "nequi_gastos": {"ingresos": 0, "egresos": 2000}}
    assert pv["cuentas"]["nequi_gastos"] == pv["cuentas"]["nequi1"]


def test_commit_guarda_movimientos_cierre_e_importacion(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    r = commit(conn, ruta, usuario_id=None)
    for clave in ("importacion_id", "dias_importados", "dias_omitidos", "movimientos", "guias_plataforma", "advertencias"):
        assert clave in r
    assert (r["dias_importados"], r["dias_omitidos"], r["movimientos"], r["guias_plataforma"], r["cierres"]) == (1, 0, 10, 0, 1)
    imp = conn.execute("SELECT * FROM importaciones WHERE id = ?", (r["importacion_id"],)).fetchone()
    assert (imp["archivo"], imp["plantilla"], imp["deshecha"]) == ("caja.xlsx", "caja_diaria", 0)
    assert len(imp["sha256"]) == 64
    assert json.loads(imp["resumen"])["importacion_id"] == r["importacion_id"]
    assert json.loads(imp["opciones"]) == {}

    movs = _movs(conn, r["importacion_id"])
    assert {m["fecha"] for m in movs} == {"2024-10-05"}
    assert {m["origen"] for m in movs} == {"importacion"}
    por_valor = {(m["tipo"], m["valor"]): m for m in movs}
    assert por_valor[("ingreso", 10000)]["cat"] == "envios" and por_valor[("ingreso", 10000)]["cta"] == "efectivo"
    credito = por_valor[("ingreso", 12000)]
    assert (credito["es_credito"], credito["cuenta_id"], credito["tercero"]) == (1, None, "FULANA")
    recaudo = por_valor[("ingreso", 20000)]
    assert (recaudo["cat"], recaudo["tercero"]) == ("recaudo", "RAUL")
    assert por_valor[("egreso", 3000)]["cat"] == "cafeteria"
    assert (por_valor[("egreso", 2000)]["cta"], por_valor[("egreso", 2000)]["cat"]) == ("nequi1", "servicios_publicos")
    assert por_valor[("egreso", 1500)]["cat"] == "otros_gastos"
    assert por_valor[("egreso", 20000)]["cat"] == "propietaria"
    assert por_valor[("ingreso", 8000)]["ref_origen"] == "05-10-2024!E3"

    cierre = conn.execute("SELECT * FROM cierres WHERE fecha = '2024-10-05'").fetchone()
    assert (cierre["cerrado"], cierre["importacion_id"], cierre["efectivo_esperado"]) == (1, r["importacion_id"], 10500)
    # IMP-05: «ENTREGO EFECTIVO» es una entrega de turno, no el conteo; el cierre queda sin conteo ni diferencia
    assert (cierre["efectivo_contado"], cierre["diferencia"]) == (None, None)
    assert cierre["observaciones"].startswith("Importado de Excel")
    assert "ENTREGO EFECTIVO $ 10.000" in cierre["observaciones"]
    assert _contar(conn, "dias_importados") == 1


def test_duplicados_omitir_diferente_y_reemplazar(conn, tmp_path):
    v1 = escribir_xlsx(tmp_path / "caja_v1.xlsx", {
        "05-10-2024": dia_simple([(6110844000001, None, 10000, None, None)]),
        "06-10-2024": dia_simple([(6110844000002, None, 7000, None, None)], [("tinto", 1000, None)]),
    })
    r1 = commit(conn, v1)
    assert (r1["dias_importados"], r1["movimientos"]) == (2, 3)

    pv = preview(conn, v1)
    assert pv["ya_importado"] and pv["importacion_previa"] == r1["importacion_id"]
    assert [d["estado"] for d in pv["dias"]] == ["duplicado", "duplicado"]
    assert pv["totales"]["dias"] == 0 and pv["totales"]["dias_duplicados"] == 2
    r2 = commit(conn, v1)
    assert (r2["dias_importados"], r2["dias_omitidos"], r2["omitidos"]["duplicados"]) == (0, 2, 2)

    # Version corregida del libro: el 05-10 cambio, el 06-10 sigue igual
    v2 = escribir_xlsx(tmp_path / "caja_v2.xlsx", {
        "05-10-2024": dia_simple([(6110844000001, None, 11000, None, None), (6110844000003, None, 2000, None, None)]),
        "06-10-2024": dia_simple([(6110844000002, None, 7000, None, None)], [("tinto", 1000, None)]),
    })
    pv = preview(conn, v2)
    assert not pv["ya_importado"]
    assert [(d["estado"], d["importar"]) for d in pv["dias"]] == [("diferente", False), ("duplicado", False)]
    pv = preview(conn, v2, {"modo_duplicados": "reemplazar"})
    # IMP-03: reemplazar solo toca el dia que cambio; el 06-10 sigue igual y no se borra ni se vuelve a crear
    assert [d["importar"] for d in pv["dias"]] == [True, False]
    assert pv["duplicados_guia"] == 0       # las guias del dia que se reemplaza no cuentan como repetidas
    assert pv["totales"]["movimientos"] == 2

    r3 = commit(conn, v2, {"modo_duplicados": "reemplazar"})
    assert (r3["dias_reemplazados"], r3["movimientos_reemplazados"], r3["movimientos"]) == (1, 1, 2)
    assert _contar(conn, "movimientos", "WHERE importacion_id = ?", r1["importacion_id"]) == 2
    assert sorted(m["valor"] for m in _movs(conn)) == [1000, 2000, 7000, 11000]
    assert _contar(conn, "dias_importados", "WHERE importacion_id = ?", r3["importacion_id"]) == 1
    assert {r["importacion_id"] for r in conn.execute("SELECT importacion_id FROM cierres")} == {
        r1["importacion_id"], r3["importacion_id"]}
    # El libro anterior conserva su dia 06-10 en el programa
    assert preview(conn, v1)["ya_importado"]


def test_reemplazar_un_libro_no_borra_otras_fuentes_del_mismo_dia(conn, tmp_path):
    caja_v1 = escribir_xlsx(tmp_path / "caja_v1.xlsx",
                            {"01-07-2026": dia_simple([(6110841100001, None, 10000, None, None)])})
    mensual_ruta = libro_mensual(tmp_path / "INGRESOS Y EGRESOS JULIO - 2026.xlsm")
    r1 = commit(conn, caja_v1)
    r2 = commit(conn, mensual_ruta)
    assert r2["movimientos"] == 12
    caja_v2 = escribir_xlsx(tmp_path / "caja_v2.xlsx", {
        "01-07-2026": dia_simple([(6110841100001, None, 11000, None, None), (6110841100002, None, 5000, None, None)])})
    r3 = commit(conn, caja_v2, {"modo_duplicados": "reemplazar"})
    assert (r3["dias_reemplazados"], r3["movimientos_reemplazados"]) == (1, 1)
    assert _contar(conn, "movimientos", "WHERE importacion_id = ?", r1["importacion_id"]) == 0
    assert _contar(conn, "movimientos", "WHERE importacion_id = ?", r2["importacion_id"]) == 12
    fuentes = dict(conn.execute("SELECT fuente, importacion_id FROM dias_importados WHERE fecha = '2026-07-01'").fetchall())
    assert fuentes == {"caja_diaria": r3["importacion_id"], "mensual_dia": r2["importacion_id"],
                       "mensual_bancos": r2["importacion_id"], "mensual_resumen": r2["importacion_id"]}

    d = deshacer(conn, r3["importacion_id"])
    assert (d["movimientos"], d["cierres"], d["dias"]) == (2, 1, 1)
    assert _contar(conn, "movimientos", "WHERE importacion_id = ?", r2["importacion_id"]) == 12


def test_guia_ya_registrada_no_se_importa_otra_vez(conn, tmp_path):
    cuentas = mv.cuentas_por_clave(conn)
    with conn:
        mv.crear(conn, fecha="2024-10-01", tipo="ingreso", valor=10000, cuenta_id=cuentas["efectivo"],
                 guia="6110847000001")
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": dia_simple([
        (6110847000001, None, 10000, None, None),
        (6110847000002, None, 5000, None, None),
        (6110847000001, "FULANA", None, None, 8000),      # a credito: otra clave, si se importa
    ])})
    pv = preview(conn, ruta)
    assert pv["duplicados_guia"] == 1 and pv["dias"][0]["duplicados_guia"] == 1
    assert pv["totales"]["movimientos"] == 2
    assert any("ya está registrada" in a for a in pv["advertencias"])
    r = commit(conn, ruta)
    assert (r["duplicados_guia"], r["movimientos"]) == (1, 2)


def test_recaudo_se_enlaza_con_su_credito(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "01-10-2024": dia_simple([(6110848000001, "FULANA", None, None, 12000)]),
        "02-10-2024": dia_simple([(6110848000001, "pago credito FULANA", 12000, None, None)]),
    })
    r = commit(conn, ruta)
    assert r["creditos_enlazados"] == 1
    credito, recaudo = _movs(conn, r["importacion_id"])
    assert credito["es_credito"] == 1 and recaudo["cat"] == "recaudo"
    assert (credito["pagado_con_id"], credito["cobrado_en"]) == (recaudo["id"], "2024-10-02")
    assert credito["tercero_id"] == recaudo["tercero_id"] and credito["tercero"] == "FULANA"
    d = deshacer(conn, r["importacion_id"])
    assert d["movimientos"] == 2 and _contar(conn, "movimientos") == 0


def test_fechas_elegidas_dias_excluidos_y_dias_sin_fecha(conn, tmp_path):
    ruta = libro_fechas(tmp_path / "caja_fechas.xlsx")
    pv = preview(conn, ruta)
    assert "La hoja «Hoja1» no tiene el formato de caja diaria; se omitió." in pv["advertencias"]
    assert any("2 hojas no indican el año" in a and "2024" in a for a in pv["advertencias"])
    dias = {d["hoja"]: d for d in pv["dias"]}
    assert "FORMATO CUADRE DE CAJA" not in dias and "Hoja1" not in dias
    assert (dias["30-12"]["fecha"], dias["30-12"]["confianza"]) == ("2024-12-30", "inferida")
    assert (dias["04-03-2025"]["fecha"], dias["04-03-2025"]["confianza"]) == ("2025-01-04", "corregida")
    assert (dias["13-01-2005"]["fecha"], dias["13-01-2005"]["confianza"]) == ("2025-01-13", "corregida")
    assert (dias["SABADO"]["fecha"], dias["SABADO"]["confianza"], dias["SABADO"]["importar"]) == (None, "desconocida", False)
    assert pv["totales"]["fechas"] == {"exacta": 4, "inferida": 2, "corregida": 2, "desconocida": 1}
    assert (pv["totales"]["dias"], pv["totales"]["dias_sin_fecha"]) == (8, 1)

    opciones = {"fechas": {"caja_diaria|SABADO": "2025-01-11"}, "excluir": ["caja_diaria|30-12"]}
    pv = preview(conn, ruta, opciones)
    dias = {d["hoja"]: d for d in pv["dias"]}
    assert (dias["SABADO"]["fecha"], dias["SABADO"]["confianza"], dias["SABADO"]["importar"]) == ("2025-01-11", "exacta", True)
    assert dias["SABADO"]["advertencias"] == ["Fecha indicada por el usuario: 11-01-2025."]
    assert dias["30-12"]["excluido"] and not dias["30-12"]["importar"]
    assert (pv["totales"]["dias"], pv["totales"]["dias_excluidos"]) == (8, 1)

    junto = preview(conn, ruta, {"fechas": {"caja_diaria|SABADO": "2025-01-14"}})
    sabado = next(d for d in junto["dias"] if d["hoja"] == "SABADO")
    assert any("misma fecha" in a for a in sabado["advertencias"])

    r = commit(conn, ruta)
    assert (r["dias_importados"], r["omitidos"]["sin_fecha"]) == (8, 1)
    assert "«SABADO» no tiene fecha; no se importó." in r["advertencias"]
    r = commit(conn, ruta, opciones)
    assert (r["dias_importados"], r["omitidos"]["excluidos"], r["omitidos"]["duplicados"]) == (1, 1, 7)
    assert conn.execute("SELECT 1 FROM dias_importados WHERE fecha = '2025-01-11'").fetchone()


def test_anio_del_libro_de_caja_por_opcion_o_fecha_de_guardado(conn, tmp_path):
    hojas = {n: dia_simple([(6110846100000 + i, None, 1000, None, None)]) for i, n in enumerate(("01-10", "02-10"))}
    sin_nada = escribir_xlsx(tmp_path / "a.xlsx", hojas)
    assert [d["fecha"] for d in preview(conn, sin_nada)["dias"]] == [None, None]
    assert [d["fecha"] for d in preview(conn, sin_nada, {"anio": 2024})["dias"]] == ["2024-10-01", "2024-10-02"]
    guardado = escribir_xlsx(tmp_path / "b.xlsx", hojas, modificado=datetime(2025, 10, 20, 15, 0))
    pv = preview(conn, guardado)
    assert [(d["fecha"], d["confianza"]) for d in pv["dias"]] == [("2025-10-01", "inferida"), ("2025-10-02", "inferida")]


def test_cierre_existente_no_se_toca(conn, tmp_path):
    with conn:
        conn.execute("INSERT INTO cierres(fecha, entrega_cierre, cerrado, observaciones) VALUES ('2024-10-05', 0, 1, 'manual')")
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    r = commit(conn, ruta)
    assert r["cierres"] == 0
    deshacer(conn, r["importacion_id"])
    cierre = conn.execute("SELECT * FROM cierres WHERE fecha = '2024-10-05'").fetchone()
    assert (cierre["observaciones"], cierre["importacion_id"]) == ("manual", None)


def test_deshacer(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    r = commit(conn, ruta)
    d = deshacer(conn, r["importacion_id"])
    assert (d["movimientos"], d["cierres"], d["dias"], d["ya_deshecha"]) == (10, 1, 1, False)
    assert _contar(conn, "movimientos") == _contar(conn, "cierres") == _contar(conn, "dias_importados") == 0
    assert conn.execute("SELECT deshecha FROM importaciones WHERE id = ?", (r["importacion_id"],)).fetchone()[0] == 1
    assert deshacer(conn, r["importacion_id"])["ya_deshecha"] is True
    with pytest.raises(ErrorValidacion):
        deshacer(conn, 9999)
    pv = preview(conn, ruta)
    assert not pv["ya_importado"] and pv["dias"][0]["estado"] == "nuevo"
    assert commit(conn, ruta)["dias_importados"] == 1


def test_deshacer_conserva_los_soportes_adjuntos(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    r = commit(conn, ruta)
    mid = conn.execute("SELECT id FROM movimientos WHERE importacion_id = ? LIMIT 1", (r["importacion_id"],)).fetchone()[0]
    with conn:
        conn.execute("INSERT INTO adjuntos(movimiento_id, nombre, ruta) VALUES (?, 'recibo.jpg', 'x/recibo.jpg')", (mid,))
    deshacer(conn, r["importacion_id"])
    a = conn.execute("SELECT movimiento_id, fecha FROM adjuntos").fetchone()
    assert a["movimiento_id"] is None and a["fecha"] == "2024-10-05"


def test_cuentas_elegidas_invalidas_y_faltantes(conn, tmp_path):
    ids = {r["clave"]: r["id"] for r in conn.execute("SELECT id, clave FROM cuentas")}
    ruta = escribir_xlsx(tmp_path / "caja.xlsx",
                         {"05-10-2024": dia_simple([(6110846000001, None, 1000, 2000, None)], [("bolsas", None, 500)])})
    pv = preview(conn, ruta, {"cuentas": {"nequi1": "nequi2", "efectivo": str(ids["banco"])}})
    assert pv["cuentas"]["nequi1"]["id"] == ids["nequi2"]
    assert pv["cuentas"]["nequi_gastos"]["id"] == ids["nequi2"]        # sigue a Nequi 1
    assert pv["cuentas"]["efectivo"]["id"] == ids["banco"]
    assert pv["cuentas_faltantes"] == []                                # la pantalla deja importar

    pv = preview(conn, ruta, {"cuentas": {"nequi2": "no_existe"}})
    assert "no existe" in pv["advertencias"][0]
    assert pv["cuentas_faltantes"] == ["nequi2"]                        # la pantalla abre las opciones en esa cuenta
    with pytest.raises(ErrorValidacion, match="no existe"):
        commit(conn, ruta, {"cuentas": {"nequi2": "no_existe"}})
    assert _contar(conn, "importaciones") == 0 and _contar(conn, "movimientos") == 0   # todo o nada

    commit(conn, ruta, {"cuentas": {"nequi1": "nequi2"}})
    assert sorted(m["cta"] for m in _movs(conn)) == ["efectivo", "nequi2", "nequi2"]

    with conn:
        conn.execute("UPDATE cuentas SET clave = NULL WHERE clave = 'banco'")
    mensual_ruta = libro_mensual(tmp_path / "INGRESOS Y EGRESOS JULIO - 2026.xlsm")
    pv = preview(conn, mensual_ruta)
    assert "No hay una cuenta para «Bancos»" in pv["advertencias"][0]     # nombres entre comillas de la oficina
    assert pv["cuentas_faltantes"] == ["bancos"]
    with pytest.raises(ErrorValidacion, match="Bancos"):
        commit(conn, mensual_ruta)
    r = commit(conn, mensual_ruta, {"cuentas": {"bancos": ids["banco"]}})
    assert r["movimientos"] == 12


# ---------------------------------------------------------------------------
# Libro mensual
# ---------------------------------------------------------------------------


def test_libro_mensual_completo(conn, tmp_path):
    ruta = libro_mensual(tmp_path / "INGRESOS Y EGRESOS  JULIO - 2026 .xlsm")
    pv = preview(conn, ruta)
    assert pv["plantilla"] == "mensual"
    dias = [(d["hoja"], d["fuente"], d["fecha"], d["confianza"], d["n_movimientos"]) for d in pv["dias"]]
    assert dias == [
        ("1", "mensual_dia", "2026-07-01", "exacta", 3),
        ("2", "mensual_dia", "2026-07-02", "exacta", 1),
        ("control bancos · día 1", "mensual_bancos", "2026-07-01", "exacta", 2),
        ("control bancos · día 3", "mensual_bancos", "2026-07-03", "exacta", 1),
        ("CUENTAS POR COBRAR · OCTUBRE · día 5", "mensual_cartera", "2025-10-05", "inferida", 1),
        ("CUENTAS POR COBRAR · JUNIO · día 10", "mensual_cartera", "2026-06-10", "exacta", 2),
        ("ingresos y egresos · día 1", "mensual_resumen", "2026-07-01", "exacta", 1),
        ("ingresos y egresos · día 2", "mensual_resumen", "2026-07-02", "exacta", 1),
    ]
    tot = pv["totales"]
    assert (tot["dias"], tot["movimientos"], tot["ingresos"], tot["egresos"], tot["creditos"]) == (
        8, 12, 113000, 102000, 29000)
    avisos = " | ".join(pv["advertencias"])
    assert "SALDO INICIAL" in avisos and "BANCOS CAJA SOCIAL" in avisos
    assert "texto «abono» en la columna TOTAL" in avisos
    assert "1 crédito no tiene día" in avisos           # R2-07: en singular
    dia2 = next(d for d in pv["dias"] if d["hoja"] == "2")
    assert any("VENTAS $ 99.999" in a and "$ 10.000" in a for a in dia2["advertencias"])
    assert next(d for d in pv["dias"] if d["hoja"] == "1")["advertencias"] == []

    r = commit(conn, ruta)
    assert (r["dias_importados"], r["movimientos"], r["cierres"]) == (8, 12, 0)
    movs = {(m["tipo"], m["valor"]): m for m in _movs(conn, r["importacion_id"])}
    venta = movs[("ingreso", 20000)]
    assert (venta["guia"], venta["destino"], venta["destinatario"], venta["cta"], venta["cat"]) == (
        "6110841234567", "PASTO NARINO", "JUAN PEREZ", "efectivo", "envios")
    pago = movs[("ingreso", 30000)]
    assert (pago["cat"], pago["tercero"], pago["destinatario"]) == ("recaudo", "FULANA", None)
    assert (movs[("ingreso", 40000)]["cta"], movs[("ingreso", 40000)]["descripcion"]) == ("banco", "ANA LOPEZ")
    assert (movs[("egreso", 15000)]["cta"], movs[("egreso", 15000)]["cat"]) == ("banco", "impuestos")
    assert (movs[("ingreso", 13000)]["cat"], movs[("ingreso", 13000)]["tercero"]) == ("recaudo", "FULANA")
    colegio = next(m for m in _movs(conn, r["importacion_id"]) if m["guia"] == "6110841111111")
    assert (colegio["es_credito"], colegio["cuenta_id"], colegio["tercero"], colegio["fecha"]) == (
        1, None, "COLEGIO PRUEBA NORTE", "2026-06-10")
    assert (colegio["destino"], colegio["descripcion"]) == ("IPIALES", "pendiente")
    assert (movs[("egreso", 30000)]["cat"], movs[("egreso", 30000)]["cta"]) == ("impuestos", "efectivo")
    assert (movs[("egreso", 50000)]["cat"], movs[("egreso", 50000)]["fecha"]) == ("propietaria", "2026-07-02")
    assert ("egreso", 900000) not in movs         # despues de CONTADOR no se lee
    assert _contar(conn, "terceros") == 4         # FULANA, COLEGIO PRUEBA NORTE, LUIS PEREZ, ROSA DIAZ


def test_periodo_del_libro_mensual(conn, tmp_path):
    sin_nombre = libro_mensual(tmp_path / "libro.xlsm")
    pv = preview(conn, sin_nombre)
    assert any("No se encontró el mes y el año" in a for a in pv["advertencias"])
    assert pv["totales"]["dias"] == 0 and pv["totales"]["dias_sin_fecha"] == 8

    pv = preview(conn, sin_nombre, {"anio": 2026, "mes": 7})
    assert pv["totales"]["dias"] == 8
    assert next(d for d in pv["dias"] if d["hoja"] == "1")["fecha"] == "2026-07-01"

    pv = preview(conn, sin_nombre, {"nombre_archivo": "INGRESOS Y EGRESOS JUNIO - 2025.xlsm"})
    assert pv["archivo"] == "INGRESOS Y EGRESOS JUNIO - 2025.xlsm"
    assert next(d for d in pv["dias"] if d["hoja"] == "1")["fecha"] == "2025-06-01"

    guardado = libro_mensual(tmp_path / "libro2.xlsm", modificado=datetime(2026, 7, 31, 20, 0))
    pv = preview(conn, guardado)
    assert any("se usó julio de 2026" in a for a in pv["advertencias"])
    d1 = next(d for d in pv["dias"] if d["hoja"] == "1")
    assert (d1["fecha"], d1["confianza"]) == ("2026-07-01", "inferida")


# ---------------------------------------------------------------------------
# Reportes de la plataforma
# ---------------------------------------------------------------------------


def test_csv_corto_con_bom_y_valores_con_puntos(conn, tmp_path):
    ruta = tmp_path / "report_corto.csv"
    texto = ("Guía;Destino;Total;sender_name;reseiver_name\r\n"
             "6110841234567;PASTO NARIÑO; 10.000 ;JUAN PEREZ;ANA DIAZ\r\n"
             "6110841234568;IPIALES; 3.000 ;;\r\n")
    ruta.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    assert detectar_plantilla(ruta) == "reporte_plataforma"
    res = plataforma.parsear_csv(ruta)
    assert res.advertencias == []
    assert [(g["guia"], g["valor"], g["destino"], g["remitente"]) for g in res.guias] == [
        ("6110841234567", 10000, "PASTO NARIÑO", "JUAN PEREZ"), ("6110841234568", 3000, "IPIALES", None)]
    pv = preview(conn, ruta)
    assert (pv["plantilla"], pv["guias_plataforma"], pv["guias_nuevas"], pv["valor_guias"]) == (
        "reporte_plataforma", 2, 2, 13000)
    assert pv["dias"] == []


def test_csv_windows_1252_con_titulo_y_saltos_de_linea_en_el_encabezado(tmp_path):
    ruta = tmp_path / "report_cp1252.csv"
    texto = ('REPORTE SEPTIEMBRE;;;;;;;\r\n'
             'GUÍA;ORDEN;"FECHA DE\nCREACIÓN";CLIENTE;DESTINATARIO;DIRECCIÓN;DESTINO; VALOR \r\n'
             '3120636501165;;1/09/2025;OFICINA JURÍDICA;PEDRO PRUEBA;CRA 1 # 1-01;PASTO NARIÑO; 3.000 \r\n'
             ';;;;;;TOTAL; 3.000 \r\n')
    ruta.write_bytes(texto.encode("cp1252"))
    assert detectar_plantilla(ruta) == "reporte_plataforma"
    res = plataforma.parsear_csv(ruta)
    assert res.advertencias == []                 # la fila TOTAL del final no es un error
    (g,) = res.guias
    assert (g["guia"], g["fecha"], g["remitente"], g["destinatario"], g["direccion"], g["valor"], g["orden"]) == (
        "3120636501165", "2025-09-01", "OFICINA JURÍDICA", "PEDRO PRUEBA", "CRA 1 # 1-01", 3000, None)


def test_csv_completo_con_columnas_repetidas_y_guias_en_notacion_cientifica(tmp_path):
    encabezado = ["Guía", "Orden", "Estado", "Fecha creación", "Hora creación", "Origen", "Destino", "Tipo de servicio",
                  "Valor total", "Total", "Tipo de servicio", "sender_name", "sender_identification", "sender_phone",
                  "reseiver_name", "reseiver_address", "Código de impresión", "Forma de pago"]
    filas = [
        ["6110840000001", "1408", "ENTREGADO", "2025-09-16", "10:30:00", "PASTO NARIÑO", "IPIALES NARIÑO", "",
         "15000", "12000", "CERTIFICADO", "JUAN PEREZ", "12345", "3001234567", "ANA DIAZ", "CRA 1 # 2-3", "ABC123",
         "CONTADO"],
        ["6,11084E+11", "", "ENTREGADO", "2025-09-16", "", "", "PASTO", "", "", "5000", "", "X", "", "", "Y", "", "", ""],
    ]
    ruta = tmp_path / "report_completo.csv"
    ruta.write_text("\n".join(",".join(f'"{v}"' for v in f) for f in [encabezado, *filas]) + "\n", encoding="utf-8")
    assert detectar_plantilla(ruta) == "reporte_plataforma"
    res = plataforma.parsear_csv(ruta)
    (g,) = res.guias
    assert g == {"guia": "6110840000001", "fecha": "2025-09-16", "hora": "10:30:00", "origen": "PASTO NARIÑO",
                 "destino": "IPIALES NARIÑO", "valor": 12000, "remitente": "JUAN PEREZ", "remitente_doc": "12345",
                 "remitente_tel": "3001234567", "destinatario": "ANA DIAZ", "direccion": "CRA 1 # 2-3",
                 "estado": "ENTREGADO", "tipo_servicio": "CERTIFICADO", "codigo_impresion": "ABC123", "orden": "1408",
                 "forma_pago": "CONTADO"}
    assert len(res.advertencias) == 1 and "notación científica" in res.advertencias[0]


def test_reporte_en_excel_combina_guias_repetidas(conn, tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Guía", "Destino", "Total", "sender_name", "reseiver_name"])
    ws.append([6110841234567, "PASTO", 10000, "JUAN", "ANA"])
    ws.append([6110841234567, "PASTO", None, None, "ANA MARIA"])
    ruta = tmp_path / "copia_reporte.xlsx"
    wb.save(ruta)
    assert detectar_plantilla(ruta) == "reporte_plataforma"
    r = commit(conn, ruta)
    assert (r["guias_plataforma"], r["guias_nuevas"]) == (1, 1)
    assert any("más de una vez" in a for a in r["advertencias"])
    g = conn.execute("SELECT * FROM guias_plataforma").fetchone()
    assert (g["guia"], g["valor"], g["remitente"], g["destinatario"]) == ("6110841234567", 10000, "JUAN", "ANA MARIA")


def test_guias_plataforma_se_actualizan_sin_borrar_datos_y_deshacer_las_conserva(conn, tmp_path):
    a = tmp_path / "report_a.csv"
    a.write_text("Guía;Destino;Total;sender_name;reseiver_name\n"
                 "6110849000001;PASTO; 10.000 ;JUAN PEREZ;ANA DIAZ\n"
                 "6110849000002;IPIALES; 5.000 ;LUIS;ROSA\n", encoding="utf-8")
    b = tmp_path / "report_b.csv"
    b.write_text("Guía,Estado,Fecha creación,Destino,Total,sender_name,reseiver_name\n"
                 "6110849000001,ENTREGADO,2025-09-16,PASTO,12000,,\n"
                 "6110849000003,EN TRANSITO,2025-09-17,TUMACO,7000,MARIA,PEDRO\n", encoding="utf-8")
    ra = commit(conn, a)
    rb = commit(conn, b)
    assert (ra["guias_nuevas"], rb["guias_nuevas"], rb["guias_actualizadas"]) == (2, 1, 1)
    g = {r["guia"]: dict(r) for r in conn.execute("SELECT * FROM guias_plataforma")}
    uno = g["6110849000001"]
    assert (uno["valor"], uno["remitente"], uno["destinatario"], uno["estado"], uno["fecha"]) == (
        12000, "JUAN PEREZ", "ANA DIAZ", "ENTREGADO", "2025-09-16")
    assert uno["importacion_id"] == rb["importacion_id"]
    assert g["6110849000002"]["importacion_id"] == ra["importacion_id"]

    pv = preview(conn, a)
    assert pv["ya_importado"] and (pv["guias_nuevas"], pv["guias_existentes"]) == (0, 2)
    d = deshacer(conn, rb["importacion_id"])
    assert (d["guias_plataforma"], d["movimientos"]) == (2, 0)
    g = {r["guia"]: dict(r) for r in conn.execute("SELECT * FROM guias_plataforma")}
    assert len(g) == 3
    assert g["6110849000001"]["importacion_id"] is None and g["6110849000003"]["importacion_id"] is None
    assert g["6110849000002"]["importacion_id"] == ra["importacion_id"]
    assert g["6110849000001"]["estado"] == "ENTREGADO"


def test_la_vista_previa_del_reporte_muestra_sus_guias(conn, tmp_path):
    """Para reconocer el reporte antes de traerlo: sus guías, con destino, destinatario y valor, y si ya estaban."""
    from app.importers.runner import MUESTRA_GUIAS
    a = tmp_path / "report_a.csv"
    a.write_text("Guía,Fecha creación,Destino,Total,sender_name,reseiver_name\n"
                 "6110849100001,2025-09-16,PASTO,12000,JUAN PEREZ,ANA DIAZ\n"
                 "6110849100002,2025-09-17,TUMACO,7000,,PEDRO\n", encoding="utf-8")
    pv = preview(conn, a)
    assert pv["muestra"] == [
        {"guia": "6110849100001", "fecha": "2025-09-16", "destino": "PASTO", "remitente": "JUAN PEREZ",
         "destinatario": "ANA DIAZ", "valor": 12000, "nueva": True},
        {"guia": "6110849100002", "fecha": "2025-09-17", "destino": "TUMACO", "remitente": None,
         "destinatario": "PEDRO", "valor": 7000, "nueva": True}]
    commit(conn, a)
    assert [g["nueva"] for g in preview(conn, a)["muestra"]] == [False, False]
    # un reporte grande muestra solo las primeras
    filas = "".join(f"61108492{i:05d},2025-09-16,PASTO,1000,,\n" for i in range(MUESTRA_GUIAS + 5))
    b = tmp_path / "report_b.csv"
    b.write_text("Guía,Fecha creación,Destino,Total,sender_name,reseiver_name\n" + filas, encoding="utf-8")
    pv = preview(conn, b)
    assert (len(pv["muestra"]), pv["guias_plataforma"]) == (MUESTRA_GUIAS, MUESTRA_GUIAS + 5)


# ---------------------------------------------------------------------------
# Rendimiento y libros reales
# ---------------------------------------------------------------------------


def test_libro_grande_se_lee_una_sola_vez(conn, tmp_path, monkeypatch):
    hojas = {}
    for i in range(220):
        d = date(2025, 1, 1) + timedelta(days=i)
        ventas = [(6110840000000 + i * 100 + k, None, 1000 * (k + 1), None, None) for k in range(40)]
        hojas[d.strftime("%d-%m-%Y")] = dia_simple(ventas, [("cafeteria", 2000, None)] * 5)
    ruta = escribir_xlsx(tmp_path / "caja_grande.xlsx", hojas)

    aperturas = []
    lecturas = Counter()
    init_original, leer_original = LibroXlsx.__init__, LibroXlsx._leer_hoja

    def init(self, *args, **kwargs):
        aperturas.append(1)
        init_original(self, *args, **kwargs)

    def leer(self, nombre, ruta_hoja):
        lecturas[nombre] += 1
        return leer_original(self, nombre, ruta_hoja)

    monkeypatch.setattr(LibroXlsx, "__init__", init)
    monkeypatch.setattr(LibroXlsx, "_leer_hoja", leer)
    t = time.perf_counter()
    pv = preview(conn, ruta)
    assert time.perf_counter() - t < 30
    assert len(aperturas) == 1 and len(lecturas) == 220 and max(lecturas.values()) == 1
    assert (pv["totales"]["dias"], pv["totales"]["movimientos"]) == (220, 220 * 45)


MUESTRAS = Path(os.environ.get("IMPORTADOR_MUESTRAS",
                               str(Path(__file__).parent / "muestras_reales")))
CAJA_REAL = MUESTRAS / "control_caja_diaria_2.xlsx"
MENSUAL_REAL = MUESTRAS / "ingresos_egresos_julio_2026.xlsm"


@pytest.mark.skipif(not (CAJA_REAL.is_file() and MENSUAL_REAL.is_file()),
                    reason="no están las copias de los libros reales (indique la carpeta en IMPORTADOR_MUESTRAS)")
def test_libros_reales(conn):
    assert detectar_plantilla(MENSUAL_REAL) == "mensual"
    pvm = preview(conn, MENSUAL_REAL)
    # La hoja '21' (21-07-2026) es posterior al guardado del libro (17-07-2026): queda para revisar (IMP-06), con sus
    # 2 movimientos; y 3 guias repetidas con el mismo valor en otra hoja del libro se descartan (IMP-07).
    assert (pvm["totales"]["dias"], pvm["totales"]["movimientos"]) == (65, 702)
    assert (pvm["totales"]["dias_revisar"], len(pvm["descartadas"])) == (1, 3)
    assert pvm["totales"]["fechas"]["exacta"] == 66

    assert detectar_plantilla(CAJA_REAL) == "caja_diaria"
    t = time.perf_counter()
    pv = preview(conn, CAJA_REAL)
    assert time.perf_counter() - t < 30
    tot = pv["totales"]
    # Antes se importaban como ventas las filas de sumas sin la palabra TOTAL de '29-10' y '13-01-25' (IMP-01, 6
    # movimientos de mas) y 24 guias repetidas con el mismo valor en otra hoja del libro (IMP-07).
    assert (tot["dias"], tot["movimientos"]) == (219, 10323)
    assert len(pv["descartadas"]) == 24
    assert tot["fechas"]["corregida"] == 7 and tot["fechas"]["desconocida"] == 0

    r = commit(conn, CAJA_REAL)
    assert (r["dias_importados"], r["movimientos"], r["cierres"]) == (219, 10323, 219)
    pv2 = preview(conn, CAJA_REAL)
    assert pv2["ya_importado"] and pv2["totales"]["dias"] == 0
    assert {d["estado"] for d in pv2["dias"] if d["n_movimientos"]} == {"duplicado"}


def test_los_mensajes_citan_con_comillas_latinas():
    """Hojas, textos y conceptos se citan «así», como en el resto del programa, no con comillas rectas."""
    import re
    raiz = Path(__file__).resolve().parent.parent / "app" / "importers"
    rectas = []
    for archivo in sorted(raiz.glob("*.py")):
        for n, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), 1):
            if not linea.lstrip().startswith("#") and '"""' not in linea and re.search(r"'\{[^}\n]*\}'", linea):
                rectas.append(f"{archivo.name}:{n}")
    assert not rectas, rectas
