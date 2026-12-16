"""Archivos inventados para los datos de muestra: libros de Excel con la forma de los de la oficina, el reporte de
Certipostal del día y fotos de recibos (soportes).

Todo se escribe en la carpeta de la corrida (salida\\_trabajo\\corrida-<n>), que se borra al terminar. Los libros y
reportes reales de la oficina no se abren: la forma (encabezados, bloques, totales con fórmula) es la que leen los
importadores del programa (app\\importers), y los datos salen de datos_demo.py.

    escribir_xlsx(ruta, hojas, modificado)   un .xlsx mínimo: celdas con valor, o con fórmula y el valor que Excel deja
                                             guardado (como un libro de verdad)
    libro_caja_diaria(ruta, dias, ...)       CONTROL CAJA DIARIA: una hoja por día
    libro_mensual(ruta, ...)                 INGRESOS Y EGRESOS de un mes
    reporte_certipostal(ruta, guias)         el archivo report_….csv del día
    soporte_png(ruta, n)                     la foto de un recibo (PNG hecho a mano, sin librerías)
"""
from __future__ import annotations

import datetime as dt
import struct
import zipfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

MESES = ("ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE",
         "NOVIEMBRE", "DICIEMBRE")


class F:
    """Celda con fórmula y el valor que Excel dejó guardado."""

    def __init__(self, formula: str, valor=None):
        self.formula = formula
        self.valor = valor


def columna(n: int) -> str:
    letras = ""
    while n:
        n, r = divmod(n - 1, 26)
        letras = chr(65 + r) + letras
    return letras


def ref(fila: int, col: int) -> str:
    return f"{columna(col)}{fila}"


def _fila_col(r: str) -> tuple[int, int]:
    letras = "".join(c for c in r if c.isalpha())
    n = 0
    for c in letras:
        n = n * 26 + ord(c) - 64
    return int(r[len(letras):]), n


def _celda_xml(r: str, v) -> str:
    if isinstance(v, F):
        guardado = "" if v.valor is None else f"<v>{v.valor}</v>"
        return f'<c r="{r}"><f>{escape(v.formula)}</f>{guardado}</c>'
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f'<c r="{r}"><v>{v}</v></c>'
    return f'<c r="{r}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>'


def _hoja_xml(celdas: dict) -> str:
    filas: dict[int, list] = {}
    for r, v in celdas.items():
        f, c = _fila_col(r)
        filas.setdefault(f, []).append((c, r, v))
    partes = []
    for f in sorted(filas):
        partes.append(f'<row r="{f}">' + "".join(_celda_xml(r, v) for _, r, v in sorted(filas[f])) + "</row>")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(partes)}</sheetData></worksheet>')


def escribir_xlsx(ruta: Path, hojas: dict[str, dict], modificado: dt.datetime | None = None) -> Path:
    """Libro .xlsx mínimo: una hoja por entrada {nombre: {"A1": valor | F(...)}}."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tipo_hoja = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
    n = len(hojas)
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/docProps/core.xml" '
                   'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{tipo_hoja}"/>'
                             for i in range(1, n + 1)) + "</Types>")
        z.writestr("_rels/.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                   'officeDocument" Target="xl/workbook.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/'
                   'metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name={quoteattr(nombre)} sheetId="{i}" r:id="rId{i}"/>'
                             for i, nombre in enumerate(hojas, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                             f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, n + 1))
                   + "</Relationships>")
        for i, celdas in enumerate(hojas.values(), 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _hoja_xml(celdas))
        modificado = modificado or dt.datetime.now()
        z.writestr("docProps/core.xml",
                   '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
                   'core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/'
                   'terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:creator>Prontoenvíos</dc:creator>'
                   f'<dcterms:modified xsi:type="dcterms:W3CDTF">{modificado:%Y-%m-%dT%H:%M:%SZ}</dcterms:modified>'
                   '</cp:coreProperties>')
    return ruta


def _poner(celdas: dict, fila: int, col: int, valores: list) -> None:
    for j, v in enumerate(valores):
        if v is not None:
            celdas[ref(fila, col + j)] = v


# ---------------------------------------------------------------------------------------------------------------------
# CONTROL CAJA DIARIA (app\importers\caja_diaria.py)
# ---------------------------------------------------------------------------------------------------------------------
def hoja_caja(ventas: list[tuple], gastos: list[tuple], entregas: int) -> dict:
    """Una hoja de caja: ventas [(guia, orden, efectivo, nequi1, nequi2, credito)], gastos [(detalle, efectivo, nequi)]
    y ENTREGAS (el efectivo que se le entregó a la propietaria). Totales con fórmula y su valor guardado."""
    celdas: dict = {}
    _poner(celdas, 1, 1, ["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI 1", "NEQUI 2", "CREDITOS"])
    for i, v in enumerate(ventas, 1):
        _poner(celdas, i + 1, 1, [i, *v])
    f_total = len(ventas) + 2
    celdas[ref(f_total, 1)] = "TOTAL"
    for k, col in enumerate("DEFG"):
        celdas[f"{col}{f_total}"] = F(f"SUM({col}2:{col}{f_total - 1})", sum(v[2 + k] or 0 for v in ventas))
    _poner(celdas, 3, 9, ["GASTOS"])
    _poner(celdas, 4, 9, ["DETALLE", "EFECTIVO", "NEQUI"])
    gastos = list(gastos) or [("Tinto", 2000, None)]
    for i, g in enumerate(gastos):
        _poner(celdas, 5 + i, 9, list(g))
    f_tg = 5 + len(gastos)
    gastos_ef = sum(g[1] or 0 for g in gastos)
    _poner(celdas, f_tg, 9, ["TOTAL GASTOS", F(f"SUM(J5:J{f_tg - 1})", gastos_ef),
                             F(f"SUM(K5:K{f_tg - 1})", sum(g[2] or 0 for g in gastos))])
    efectivo = sum(v[2] or 0 for v in ventas)
    f = f_tg + 2
    _poner(celdas, f, 9, ["EFECTIVO", F(f"D{f_total}", efectivo)])
    _poner(celdas, f + 1, 9, ["GASTOS", F(f"J{f_tg}", gastos_ef)])
    _poner(celdas, f + 2, 9, ["ENTREGAS", entregas])
    _poner(celdas, f + 3, 9, ["TOTAL", F(f"J{f}-J{f + 1}-J{f + 2}", efectivo - gastos_ef - entregas)])
    return celdas


def libro_caja_diaria(ruta: Path, dias: list[dict], modificado: dt.datetime | None = None) -> Path:
    """dias: [{"hoja": "05-10-2026", "ventas": [...], "gastos": [...], "entregas": 0}] (ver hoja_caja)."""
    hojas = {d["hoja"]: hoja_caja(d["ventas"], d["gastos"], d.get("entregas", 0)) for d in dias}
    return escribir_xlsx(ruta, hojas, modificado)


def nombre_caja_diaria(anio: int, mes: int) -> str:
    return f"CONTROL CAJA DIARIA {MESES[mes - 1]} {anio}.xlsx"


# ---------------------------------------------------------------------------------------------------------------------
# INGRESOS Y EGRESOS, el libro mensual (app\importers\mensual.py)
# ---------------------------------------------------------------------------------------------------------------------
def libro_mensual(ruta: Path, dias: list[dict], bancos: list[list], cartera: list[list], resumen_extra: list[list],
                  modificado: dt.datetime | None = None) -> Path:
    """dias: [{"dia": 3, "contados": [(guia, destino, total, destinatario)], "gastos": [(detalle, total)]}];
    bancos: filas de «control bancos» [dia, guia, remitente, concepto, entradas, salidas];
    cartera: filas de «CUENTAS POR COBRAR» [dia, guia, destino, total, remitente] (o [MES] para el título del mes);
    resumen_extra: conceptos sueltos de «ingresos y egresos» [dia, concepto, ingresos, egresos]."""
    resumen = [["FECHA", "CONCEPTO", "INGRESOS", "EGRESOS", "BANCOS CAJA SOCIAL"]]
    hojas: dict[str, dict] = {"MENU": {"A1": "MENÚ PRINCIPAL", "A3": "Ingresos y egresos del mes"}}
    for d in dias:
        resumen.append([d["dia"], "VENTAS", sum(c[2] for c in d["contados"]), None, None])
        resumen.append([None, "GASTOS", None, sum(g[1] for g in d["gastos"]), None])
    resumen += [list(x) + [None] * (5 - len(x)) for x in resumen_extra]
    celdas: dict = {}
    for i, fila in enumerate(resumen, 1):
        _poner(celdas, i, 1, fila)
    hojas["ingresos y egresos"] = celdas
    for d in dias:
        c: dict = {}
        _poner(c, 1, 1, ["CONTADOS", None, None, None, None, "GASTOS"])
        _poner(c, 2, 1, ["guia", "Destino", "Total", "reseiver_name", None, "DETALLE", "TOTAL"])
        for i, (guia, destino, total, destinatario) in enumerate(d["contados"]):
            _poner(c, 3 + i, 1, [guia, destino, total, destinatario])
        f_total = 3 + len(d["contados"])
        _poner(c, f_total, 1, ["TOTAL", None, F(f"SUM(C3:C{f_total - 1})", sum(x[2] for x in d["contados"]))])
        for i, (detalle, total) in enumerate(d["gastos"]):
            _poner(c, 3 + i, 6, [detalle, total])
        f_tg = 3 + len(d["gastos"])
        _poner(c, f_tg, 6, ["TOTAL", F(f"SUM(G3:G{max(f_tg - 1, 3)})", sum(g[1] for g in d["gastos"]))])
        hojas[str(d["dia"])] = c
    c = {}
    _poner(c, 1, 1, ["Columna1", "GUIA", "REMITENTE", "CONCEPTO", "ENTRADAS", "SALIDAS", "SALDO"])
    for i, fila in enumerate(bancos):
        _poner(c, 2 + i, 1, fila)
    hojas["control bancos"] = c
    c = {}
    _poner(c, 1, 1, ["FECHA", "GUIA", "DESTINO", "TOTAL", "REMITENTE"])
    for i, fila in enumerate(cartera):
        _poner(c, 2 + i, 1, fila)
    hojas["CUENTAS POR COBRAR"] = c
    return escribir_xlsx(ruta, hojas, modificado)


def nombre_mensual(anio: int, mes: int) -> str:
    return f"INGRESOS Y EGRESOS {MESES[mes - 1]} - {anio}.xlsx"


# ---------------------------------------------------------------------------------------------------------------------
# Reporte de Certipostal (app\importers\plataforma.py): el CSV del día
# ---------------------------------------------------------------------------------------------------------------------
def reporte_certipostal(ruta: Path, guias: list[dict]) -> Path:
    """guias: [{"guia", "fecha" (date), "hora" ("08:14"), "destino", "valor", "remitente", "destinatario"}]."""
    lineas = ["Guía;Fecha creación;Hora creación;Origen;Destino;Total;sender_name;reseiver_name;Estado"]
    for g in guias:
        valor = f" {g['valor']:,} ".replace(",", ".")
        lineas.append(";".join([g["guia"], g["fecha"].strftime("%d/%m/%Y"), g["hora"], "PASTO", g["destino"].upper(),
                                valor, (g.get("remitente") or "").upper(), (g.get("destinatario") or "").upper(),
                                "ADMITIDA"]))
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("\r\n".join(lineas) + "\r\n", encoding="utf-8-sig")
    return ruta


# ---------------------------------------------------------------------------------------------------------------------
# Soportes: la foto de un recibo
# ---------------------------------------------------------------------------------------------------------------------
def soporte_png(ruta: Path, n: int = 1, ancho: int = 300, alto: int = 400) -> Path:
    """Un recibo de papel sobre una mesa: hoja clara con renglones grises de distinto largo y un total abajo."""
    fondo, papel, linea, tinta = (214, 210, 202), (250, 249, 245), (205, 205, 200), (92, 96, 104)
    x0, y0, x1, y1 = 28, 22, ancho - 28, alto - 22
    largos = [0.55, 0.8, 0.35, 0.7, 0.62, 0.45, 0.75, 0.5]
    renglones = []
    y = y0 + 34
    for i in range(8):
        largo = largos[(i + n) % len(largos)]
        renglones.append((y, x0 + 22, x0 + 22 + int((x1 - x0 - 44) * largo)))
        y += 30
    total_y = y1 - 60
    filas = bytearray()
    for yy in range(alto):
        filas.append(0)
        for xx in range(ancho):
            color = fondo
            if x0 <= xx < x1 and y0 <= yy < y1:
                color = papel
                if yy == y0 + 14 and x0 + 10 <= xx < x1 - 10:
                    color = linea
                for ry, rx0, rx1 in renglones:
                    if ry <= yy < ry + 7 and rx0 <= xx < rx1:
                        color = tinta if xx < rx0 + 70 else linea
                if total_y <= yy < total_y + 10 and x1 - 120 <= xx < x1 - 22:
                    color = tinta
            filas += bytes(color)

    def trozo(tipo: bytes, datos: bytes) -> bytes:
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0))
           + trozo(b"IDAT", zlib.compress(bytes(filas), 9)) + trozo(b"IEND", b""))
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(png)
    return ruta
