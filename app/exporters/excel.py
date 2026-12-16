"""Exportacion de movimientos a Excel (.xlsx) y piezas seguras que usan los demas libros (excel_informes.py,
excel_cartera.py, excel_cuentas.py, el historial): celda(), _encabezado(), _hoja_movimientos() y los formatos.

Seguridad de lo exportado (API-18, SER-10):
- Todo texto se escribe como texto: lo que empieza con = + - @ nunca queda como formula (y se marca con el prefijo
  de texto de Excel, asi tampoco se vuelve formula si la persona edita la celda).
- Los caracteres de control que Excel no acepta se quitan (antes hacian fallar la descarga).
- En la hoja de movimientos el valor va en columnas ENTRADA, SALIDA y TRASLADO (todas en positivo, las mismas cifras),
  para que no haya dudas de si un valor suma o resta. SALIDA y no GASTO: lleva los gastos y tambien las entregas a la
  propietaria, que no son gastos. Una venta a credito va en la columna CREDITO y no en ENTRADA: como en los informes
  del programa, no entra a la caja hasta que se paga (el pago de credito es otro movimiento, con su entrada). Asi la
  suma de ENTRADA no cuenta dos veces un credito pagado.
- TIPO y ESTADO con las palabras del glosario, las mismas del listado impreso (imprimir_movimientos.html, tipo_de):
  Venta, Ingreso, Pago de credito, Credito, Credito pagado, Gasto, Entrega, Traslado; «Pagado el dd/mm/aaaa» (PE-37).
- Lo anulado (SER-10) sigue a la vista con ESTADO «Anulado», pero su valor va escrito como texto tachado: se lee y
  ninguna suma de la columna lo cuenta (como en la pantalla: tachado y sin sumar).

Rapidez (hallazgos-rendimiento, REN): `movimientos()` escribe el libro directamente (XML dentro del zip), sin armar
cada celda con openpyxl: con todo el historial (11.000 movimientos) pasa de ~1,9 s a una fraccion. El libro es el
mismo: mismas columnas, formatos, encabezado fijo y filtro.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date, datetime, timezone
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.child import INVALID_TITLE_REGEX

from ..util import fecha_corta, pesos

MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FMT_PESOS = '_-"$" * #,##0_-;-"$" * #,##0_-;_-"$" * "-"_-;_-@_-'
FMT_FECHA = "DD/MM/YYYY"
_TITULO = Font(bold=True, size=14, color="1F3A5F")
_ENCABEZADO = Font(bold=True, color="FFFFFF")
_RELLENO = PatternFill("solid", fgColor="1F3A5F")
_TOTAL = Font(bold=True)
_ANULADO = Font(strike=True, color="8EA1AA")
_LINEA = Side(border_style="thin", color="C9D1DB")
_BORDE = Border(top=_LINEA, bottom=_LINEA, left=_LINEA, right=_LINEA)
_INICIO_DE_FORMULA = ("=", "+", "-", "@")


def tipo_de(m: dict) -> str:
    """La palabra del glosario para el movimiento, la misma del listado impreso (imprimir_movimientos.html, tipo_de):
    la categoria (categoria_clave de SQL_MOVS) separa la venta, el ingreso y el pago de credito, y el gasto de la
    entrega (tambien la del cierre de caja)."""
    clave, tipo = m.get("categoria_clave"), m.get("tipo")
    if m.get("es_credito"):
        return "Crédito pagado" if m.get("cobrado_en") else "Crédito"
    if tipo == "ingreso":
        return {"recaudo": "Pago de crédito", "otros_ingresos": "Ingreso"}.get(clave, "Venta")
    if tipo == "egreso":
        return "Entrega" if clave == "propietaria" or m.get("origen") == "cierre" else "Gasto"
    if tipo == "transferencia":
        return "Traslado"
    return str(tipo or "")


def texto_seguro(valor: str) -> str:
    """Texto sin los caracteres de control que Excel no acepta."""
    return ILLEGAL_CHARACTERS_RE.sub("", valor)


def celda(ws, fila: int, columna: int, valor=None):
    """Escribe una celda. Los textos quedan siempre como texto (nunca formula)."""
    c = ws.cell(row=fila, column=columna)
    if isinstance(valor, str):
        valor = texto_seguro(valor)
        c.value = valor
        if c.data_type != "s":          # openpyxl toma "=..." como formula y "#N/A" como error
            c.data_type = "s"
        if valor.lstrip().startswith(_INICIO_DE_FORMULA):
            c.quotePrefix = True
    else:
        c.value = valor
    return c


def _encabezado(ws, fila: int, columnas: list[str]) -> None:
    for i, texto in enumerate(columnas, start=1):
        c = celda(ws, fila, i, texto)
        c.font = _ENCABEZADO
        c.fill = _RELLENO
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDE


def _anchos(ws, anchos: list[int]) -> None:
    for i, w in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _guardar(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _fecha(valor):
    """Fecha de Excel si el texto es AAAA-MM-DD; si no, el texto tal cual (un dato viejo no impide exportar)."""
    try:
        return date.fromisoformat(str(valor)[:10])
    except (TypeError, ValueError):
        return str(valor or "")


COLUMNAS_MOVIMIENTOS = ["FECHA", "TIPO", "GUÍA", "ORDEN", "COMPROBANTE", "CLIENTE / TERCERO", "DESCRIPCIÓN",
                        "CATEGORÍA", "CUENTA", "CUENTA DESTINO", "ENTRADA", "SALIDA", "TRASLADO", "CRÉDITO", "ESTADO"]
ANCHOS_MOVIMIENTOS = [12, 16, 17, 10, 13, 30, 40, 30, 18, 18, 15, 15, 15, 15, 21]
_COLUMNA_VALOR = {"ingreso": 11, "egreso": 12, "transferencia": 13}
_COLUMNA_CREDITO = 14


def fila_movimiento(m: dict) -> tuple[list, int, bool]:
    """(valores de las 15 columnas, columna del valor (1..15), anulado). Lo usan las dos hojas de movimientos."""
    anulado = bool(m.get("anulado"))
    estado = "Anulado" if anulado else ""
    if m.get("es_credito"):
        estado = estado or ("Pagado el " + fecha_corta(m["cobrado_en"]) if m.get("cobrado_en") else "Pendiente")
    valores = [_fecha(m["fecha"]), tipo_de(m), m.get("guia"), m.get("orden"),
               m.get("comprobante"), m.get("tercero"), m.get("descripcion"), m.get("categoria"), m.get("cuenta"),
               m.get("cuenta_destino"), None, None, None, None, estado]
    columna = _COLUMNA_CREDITO if m.get("es_credito") else _COLUMNA_VALOR.get(m["tipo"], 11)
    # Lo anulado: el valor se lee (texto tachado) pero no suma en la columna
    valores[columna - 1] = pesos(m["valor"]) if anulado else m["valor"]
    return valores, columna, anulado


def _hoja_movimientos(ws, movimientos: list[dict]) -> None:
    """La hoja «Movimientos» dentro de un libro de openpyxl (la usan los informes, que tienen otras hojas)."""
    _encabezado(ws, 1, COLUMNAS_MOVIMIENTOS)
    for i, m in enumerate(movimientos, start=2):
        valores, columna, anulado = fila_movimiento(m)
        for col, v in enumerate(valores, start=1):
            c = celda(ws, i, col, v)
            if col == 1:
                c.number_format = FMT_FECHA
            elif 11 <= col <= _COLUMNA_CREDITO:
                c.number_format = FMT_PESOS
                if anulado and col == columna:
                    c.font = _ANULADO
                    c.alignment = Alignment(horizontal="right")
    _anchos(ws, ANCHOS_MOVIMIENTOS)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNAS_MOVIMIENTOS))}{max(1, len(movimientos) + 1)}"


def titulo_de_hoja(titulo: str, defecto: str = "Movimientos") -> str:
    """Nombre de hoja que Excel acepta: sin / \\ ? * : [ ], sin comilla simple al inicio o al final, maximo 31."""
    limpio = INVALID_TITLE_REGEX.sub(" ", texto_seguro(str(titulo or "")))
    limpio = " ".join(limpio.split()).strip("'")[:31].strip()
    return limpio or defecto


# ---------------------------------------------------------------------------------------------------------------------
# Libro de movimientos escrito directamente (sin openpyxl): el mismo libro, mucho mas rapido
# ---------------------------------------------------------------------------------------------------------------------
_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_PAQUETE = "http://schemas.openxmlformats.org/package/2006/relationships"
_CABECERA_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
# Ademas de los de control, XML no acepta U+FFFE ni U+FFFF
_NO_XML = re.compile("[￾￿]")
_DIA_CERO = date(1899, 12, 30)
_LETRAS = [get_column_letter(i) for i in range(1, len(COLUMNAS_MOVIMIENTOS) + 1)]
# Estilos (cellXfs) del libro directo
_E_ENCABEZADO, _E_FECHA, _E_PESOS, _E_PREFIJO, _E_ANULADO = 1, 2, 3, 4, 5

_ESTILOS = (_CABECERA_XML + f'<styleSheet xmlns="{_NS}">'
            '<numFmts count="2"><numFmt numFmtId="164" formatCode="' + escape(FMT_FECHA, {'"': "&quot;"}) + '"/>'
            '<numFmt numFmtId="165" formatCode="' + escape(FMT_PESOS, {'"': "&quot;"}) + '"/></numFmts>'
            '<fonts count="3">'
            '<font><sz val="11"/><name val="Calibri"/><family val="2"/></font>'
            '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/><family val="2"/></font>'
            '<font><strike/><sz val="11"/><color rgb="FF8EA1AA"/><name val="Calibri"/><family val="2"/></font>'
            '</fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FF1F3A5F"/><bgColor indexed="64"/></patternFill></fill>'
            '</fills>'
            '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
            '<border><left style="thin"><color rgb="FFC9D1DB"/></left><right style="thin"><color rgb="FFC9D1DB"/></right>'
            '<top style="thin"><color rgb="FFC9D1DB"/></top><bottom style="thin"><color rgb="FFC9D1DB"/></bottom>'
            '<diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="6">'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"'
            ' applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>'
            '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
            '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" quotePrefix="1"/>'
            '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1">'
            '<alignment horizontal="right"/></xf>'
            '</cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            '</styleSheet>')

_TIPOS_CONTENIDO = (_CABECERA_XML +
                    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                    '<Default Extension="xml" ContentType="application/xml"/>'
                    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                    'spreadsheetml.sheet.main+xml"/>'
                    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-'
                    'officedocument.spreadsheetml.worksheet+xml"/>'
                    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                    'spreadsheetml.styles+xml"/>'
                    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.'
                    'core-properties+xml"/>'
                    '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                    'extended-properties+xml"/>'
                    '</Types>')

_RELACIONES = (_CABECERA_XML + f'<Relationships xmlns="{_NS_PAQUETE}">'
               f'<Relationship Id="rId1" Type="{_NS_R}/officeDocument" Target="xl/workbook.xml"/>'
               f'<Relationship Id="rId2" Type="{_NS_PAQUETE}/metadata/core-properties" Target="docProps/core.xml"/>'
               f'<Relationship Id="rId3" Type="{_NS_R}/extended-properties" Target="docProps/app.xml"/>'
               '</Relationships>')

_RELACIONES_LIBRO = (_CABECERA_XML + f'<Relationships xmlns="{_NS_PAQUETE}">'
                     f'<Relationship Id="rId1" Type="{_NS_R}/worksheet" Target="worksheets/sheet1.xml"/>'
                     f'<Relationship Id="rId2" Type="{_NS_R}/styles" Target="styles.xml"/>'
                     '</Relationships>')

_APP = (_CABECERA_XML + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        '<Application>Microsoft Excel</Application></Properties>')


def _texto_xml(valor: str) -> str:
    return escape(_NO_XML.sub("", texto_seguro(valor)))


def _celda_xml(ref: str, valor, estilo: int = 0) -> str:
    """Una celda del XML de la hoja. Texto siempre en linea (nunca formula); fechas y pesos como numeros."""
    if valor is None or valor == "":
        return ""
    if isinstance(valor, bool):
        valor = int(valor)
    if isinstance(valor, (int, float)):
        s = f' s="{estilo}"' if estilo else ""
        return f'<c r="{ref}"{s}><v>{valor}</v></c>'
    if isinstance(valor, datetime):
        valor = valor.date()
    if isinstance(valor, date):
        return f'<c r="{ref}" s="{_E_FECHA}"><v>{(valor - _DIA_CERO).days}</v></c>'
    texto = str(valor)
    if not estilo and texto.lstrip().startswith(_INICIO_DE_FORMULA):
        estilo = _E_PREFIJO
    s = f' s="{estilo}"' if estilo else ""
    return f'<c r="{ref}" t="inlineStr"{s}><is><t xml:space="preserve">{_texto_xml(texto)}</t></is></c>'


def _hoja_xml(movs: list[dict]) -> str:
    ultima = len(movs) + 1
    area = f"A1:{_LETRAS[-1]}{ultima}"
    partes = [_CABECERA_XML, f'<worksheet xmlns="{_NS}" xmlns:r="{_NS_R}">', f'<dimension ref="{area}"/>',
              '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft"'
              ' state="frozen"/><selection pane="bottomLeft" activeCell="A2" sqref="A2"/></sheetView></sheetViews>',
              '<sheetFormatPr defaultRowHeight="15"/><cols>']
    partes += [f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
               for i, w in enumerate(ANCHOS_MOVIMIENTOS, start=1)]
    partes.append('</cols><sheetData><row r="1">')
    partes += [_celda_xml(f"{letra}1", titulo, _E_ENCABEZADO) for letra, titulo in zip(_LETRAS, COLUMNAS_MOVIMIENTOS)]
    partes.append("</row>")
    for fila, m in enumerate(movs, start=2):
        valores, columna, anulado = fila_movimiento(m)
        celdas = []
        for i, v in enumerate(valores):
            if v is None or v == "":
                continue
            estilo = 0
            if 10 <= i <= 13:                                   # ENTRADA, SALIDA, TRASLADO, CRÉDITO
                estilo = _E_ANULADO if (anulado and i == columna - 1) else _E_PESOS
            celdas.append(_celda_xml(f"{_LETRAS[i]}{fila}", v, estilo))
        partes.append(f'<row r="{fila}">{"".join(celdas)}</row>')
    partes.append(f'</sheetData><autoFilter ref="{area}"/>'
                  '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
                  '</worksheet>')
    return "".join(partes)


def _libro_xml(titulo: str, filas: int) -> str:
    nombre = escape(titulo, {'"': "&quot;"})
    referencia = "'" + titulo.replace("'", "''") + "'"
    filtro = f"{referencia}!$A$1:${_LETRAS[-1]}${filas + 1}"
    return (_CABECERA_XML + f'<workbook xmlns="{_NS}" xmlns:r="{_NS_R}">'
            '<bookViews><workbookView activeTab="0"/></bookViews>'
            f'<sheets><sheet name="{nombre}" sheetId="1" r:id="rId1"/></sheets>'
            f'<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'
            f'{escape(filtro)}</definedName></definedNames>'
            '</workbook>')


def _propiedades(ahora: datetime) -> str:
    momento = ahora.strftime("%Y-%m-%dT%H:%M:%SZ")
    return (_CABECERA_XML + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
            'core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"'
            ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<dc:creator>Contabilidad de la oficina</dc:creator>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{momento}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{momento}</dcterms:modified>'
            '</cp:coreProperties>')


def movimientos(movs: list[dict], titulo: str = "Movimientos") -> bytes:
    """Libro con una hoja de movimientos (las columnas de COLUMNAS_MOVIMIENTOS), escrito directamente."""
    nombre = titulo_de_hoja(titulo)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("[Content_Types].xml", _TIPOS_CONTENIDO)
        z.writestr("_rels/.rels", _RELACIONES)
        z.writestr("docProps/core.xml", _propiedades(datetime.now(timezone.utc)))
        z.writestr("docProps/app.xml", _APP)
        z.writestr("xl/workbook.xml", _libro_xml(nombre, len(movs)))
        z.writestr("xl/_rels/workbook.xml.rels", _RELACIONES_LIBRO)
        z.writestr("xl/styles.xml", _ESTILOS)
        z.writestr("xl/worksheets/sheet1.xml", _hoja_xml(movs).encode("utf-8"))
    return buf.getvalue()
