"""Herramientas comunes del importador: lectura rapida de Excel, celdas, textos y fechas.

Los libros se leen directamente del XML del archivo .xlsx/.xlsm (una sola pasada por hoja):
se obtienen a la vez los valores guardados por Excel y el texto de las formulas, que sirve
para distinguir valores escritos a mano de totales calculados.
"""
from __future__ import annotations

import hashlib
import json
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from ..services.movimientos import ErrorValidacion
from ..util import formato_pesos, limpiar_texto, normalizar_guia, texto_busqueda

# ---------------------------------------------------------------------------
# Errores y estructuras de datos
# ---------------------------------------------------------------------------


class ErrorFormato(ErrorValidacion):
    """El archivo no se puede leer o no tiene un formato reconocido (mensaje para el usuario).

    Hereda de ErrorValidacion para que la API lo muestre como un error 400 con este mensaje.
    """


# Cuentas logicas que usan los importadores; el runner las traduce a cuentas reales. Los nombres son los de las
# opciones de importacion de la pantalla (static/js/importar.js, IMP_CUENTAS).
CUENTAS_LOGICAS = {
    "efectivo": "Efectivo",
    "nequi1": "Nequi 1",
    "nequi2": "Nequi 2",
    "nequi_gastos": "Gastos pagados por Nequi",
    "bancos": "Bancos",
}


@dataclass
class MovImport:
    """Un movimiento leido de un libro, antes de guardarlo."""

    tipo: str                           # ingreso | egreso | transferencia
    valor: int
    cuenta: str | None                  # clave logica (CUENTAS_LOGICAS); None = venta a credito
    es_credito: bool = False
    categoria: str | None = None        # clave de categoria fija ('recaudo', 'propietaria'...)
    categoria_defecto: str | None = None  # clave si las reglas no encuentran nada
    texto_reglas: str | None = None     # texto que se evalua con las reglas de categorizacion
    guia: str | None = None
    orden: str | None = None
    comprobante: str | None = None
    tercero: str | None = None
    destino: str | None = None
    destinatario: str | None = None
    descripcion: str | None = None
    cuenta_destino: str | None = None
    ref: str = ""                       # 'hoja!celda' de donde salio


@dataclass
class DiaImport:
    """Bloque de movimientos de un dia y una fuente (unidad de control de duplicados)."""

    fuente: str                         # caja_diaria | mensual_dia | mensual_bancos | mensual_cartera | mensual_resumen
    hoja: str                           # etiqueta visible, unica dentro del archivo
    hoja_real: str                      # nombre real de la hoja en el Excel
    fecha_texto: str
    fecha: date | None = None
    confianza: str = "desconocida"      # exacta | inferida | corregida | desconocida
    movimientos: list[MovImport] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    info: dict = field(default_factory=dict)
    # Sumas de Excel cuya formula de la plantilla no abarca todas las filas (etiqueta, celda, formula): no son errores
    # de la hoja; el runner las agrupa en un solo aviso por columna.
    rangos: list[tuple[str, str, str]] = field(default_factory=list)
    # Motivo para no importar la hoja sin que la persona lo pida (p. ej. una copia de otra hoja del mismo libro).
    revisar: str | None = None

    @property
    def clave(self) -> str:
        return f"{self.fuente}|{self.hoja}"


@dataclass
class LibroImport:
    plantilla: str
    dias: list[DiaImport] = field(default_factory=list)
    guias: list[dict] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    modificado: datetime | None = None  # ultima vez que se guardo el libro (hora de este PC), si el libro lo dice


# ---------------------------------------------------------------------------
# Celdas y referencias
# ---------------------------------------------------------------------------

_REF = re.compile(r"^\$?([A-Z]{1,3})\$?(\d+)$")
_REF_EN_FORMULA = re.compile(r"(?<![A-Za-z_!])\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?")
_FORMULA_CONSTANTE = re.compile(r"[\d\s+\-*/().,%^]+")


def col_a_num(letras: str) -> int:
    n = 0
    for ch in letras.upper():
        n = n * 26 + (ord(ch) - 64)
    return n


def num_a_col(n: int) -> str:
    letras = ""
    while n:
        n, resto = divmod(n - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def parse_ref(ref: str) -> tuple[int, int]:
    m = _REF.match(ref.strip().upper())
    if not m:
        raise ValueError(f"Referencia de celda no valida: {ref}")
    return int(m.group(2)), col_a_num(m.group(1))


def ref_celda(fila: int, col: int) -> str:
    return f"{num_a_col(col)}{fila}"


def refs_en_formula(formula: str | None, limite: int = 5000) -> set[tuple[int, int]]:
    """Celdas (fila, col) referenciadas por una formula; los rangos A1:B3 se expanden."""
    celdas: set[tuple[int, int]] = set()
    if not formula:
        return celdas
    for m in _REF_EN_FORMULA.finditer(formula.upper()):
        c1, f1 = col_a_num(m.group(1)), int(m.group(2))
        if m.group(3):
            c2, f2 = col_a_num(m.group(3)), int(m.group(4))
            if (abs(f2 - f1) + 1) * (abs(c2 - c1) + 1) > limite:
                continue
            for f in range(min(f1, f2), max(f1, f2) + 1):
                for c in range(min(c1, c2), max(c1, c2) + 1):
                    celdas.add((f, c))
        else:
            celdas.add((f1, c1))
    return celdas


def rangos_en_formula(formula: str | None) -> list[tuple[int, int, int, int]]:
    """Rangos (fila1, col1, fila2, col2) de una formula, sin expandirlos (una celda suelta es un rango de una celda).
    Las celdas de otras hojas ('01-10'!D5) no cuentan."""
    rangos: list[tuple[int, int, int, int]] = []
    if not formula:
        return rangos
    for m in _REF_EN_FORMULA.finditer(formula.upper()):
        c1, f1 = col_a_num(m.group(1)), int(m.group(2))
        c2, f2 = (col_a_num(m.group(3)), int(m.group(4))) if m.group(3) else (c1, f1)
        rangos.append((min(f1, f2), min(c1, c2), max(f1, f2), max(c1, c2)))
    return rangos


_FUNCION_SUMA = re.compile(r"\b(SUM|SUMA|SUBTOTAL|SUBTOTALES)\s*\(")


def clave_texto(valor) -> str:
    """Texto normalizado para comparar encabezados: minusculas, sin tildes ni signos."""
    if valor is None or isinstance(valor, bool):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    texto = limpiar_texto(valor)
    if not texto:
        return ""
    texto = texto_busqueda(texto)
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


MAX_CELDAS_COMBINADA = 2000             # rangos combinados mas grandes no se copian (son adornos de la hoja)


class Hoja:
    """Contenido de una hoja: valores guardados y formulas, indexados por (fila, columna).

    combinadas: rangos combinados (fila1, col1, fila2, col2). En Excel el texto de un rango combinado se ve en todas
    sus celdas, pero el archivo lo guarda solo en la primera: texto_combinado() lo devuelve para las demas.
    """

    def __init__(self, nombre: str, valores: dict, formulas: dict, combinadas: list | None = None):
        self.nombre = nombre
        self.valores = valores
        self.formulas = formulas
        self.max_fila = max((f for f, _ in valores), default=0)
        self.max_col = max((c for _, c in valores), default=0)
        por_fila: dict[int, dict[int, object]] = defaultdict(dict)
        for (f, c), v in valores.items():
            por_fila[f][c] = v
        self._por_fila = por_fila
        self._filas = sorted(por_fila)
        self.combinadas = list(combinadas or [])
        self._origen_combinada: dict[tuple[int, int], tuple[int, int]] = {}
        for f1, c1, f2, c2 in self.combinadas:
            if (f2 - f1 + 1) * (c2 - c1 + 1) > MAX_CELDAS_COMBINADA:
                continue
            for f in range(f1, f2 + 1):
                for c in range(c1, c2 + 1):
                    if (f, c) != (f1, c1):
                        self._origen_combinada[(f, c)] = (f1, c1)

    def filas(self, desde: int = 1, hasta: int | None = None) -> list[int]:
        """Numeros de las filas que tienen algun valor, en orden (IMP-11: nunca se recorre la hoja vacia)."""
        from bisect import bisect_left, bisect_right
        i = bisect_left(self._filas, desde)
        j = len(self._filas) if hasta is None else bisect_right(self._filas, hasta)
        return self._filas[i:j]

    def texto_combinado(self, f: int, c: int) -> str | None:
        """Texto de la celda o, si esta dentro de un rango combinado, el texto de la primera celda del rango (IMP-12).
        Los numeros no se copian."""
        v = self.valores.get((f, c))
        if v is not None:
            return v if isinstance(v, str) else None
        origen = self._origen_combinada.get((f, c))
        if origen:
            v0 = self.valores.get(origen)
            return v0 if isinstance(v0, str) else None
        return None

    def v(self, f: int, c: int):
        return self.valores.get((f, c))

    def texto(self, f: int, c: int) -> str | None:
        return limpiar_texto(self.v(f, c))

    def clave(self, f: int, c: int) -> str:
        return clave_texto(self.v(f, c))

    def fila(self, f: int) -> dict[int, object]:
        return self._por_fila.get(f, {})

    def formula(self, f: int, c: int) -> str | None:
        return self.formulas.get((f, c))

    def es_calculada(self, f: int, c: int) -> bool:
        """True si la celda tiene una formula que usa otras celdas (un total, no un valor escrito)."""
        fo = self.formulas.get((f, c))
        if fo is None:
            return False
        return not _FORMULA_CONSTANTE.fullmatch(fo.strip().lstrip("="))

    def es_suma(self, f: int, c: int) -> bool:
        """True si la celda suma su propia columna hacia arriba (SUM(D2:D9), D2+D3...): una fila de totales, aunque
        no diga TOTAL. Una formula que copia una sola celda (=D2) no es una suma."""
        fo = self.formulas.get((f, c))
        if not fo or not self.es_calculada(f, c):
            return False
        arriba = [(f1, f2) for f1, c1, f2, c2 in rangos_en_formula(fo) if c1 == c2 == c and f1 < f]
        if not arriba:
            return False
        if _FUNCION_SUMA.search(fo.upper()):
            return True
        return sum(min(f2, f - 1) - f1 + 1 for f1, f2 in arriba) >= 2

    def numero(self, f: int, c: int) -> int | float | None:
        v = self.valores.get((f, c))
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    def buscar(self, pred, fila_max: int | None = None) -> list[tuple[int, int]]:
        """Celdas de texto cuya clave normalizada cumple pred(clave), en orden de lectura."""
        encontradas = []
        for (f, c), v in self.valores.items():
            if fila_max is not None and f > fila_max:
                continue
            if isinstance(v, str) and pred(clave_texto(v)):
                encontradas.append((f, c))
        encontradas.sort()
        return encontradas

    def ref(self, f: int, c: int) -> str:
        return f"{self.nombre}!{ref_celda(f, c)}"


# ---------------------------------------------------------------------------
# Lectura de .xlsx / .xlsm
# ---------------------------------------------------------------------------

_NS_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_NS_PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _numero(texto: str):
    texto = texto.strip()
    try:
        return int(texto)
    except ValueError:
        pass
    try:
        n = float(texto)
    except ValueError:
        return texto
    if n.is_integer() and abs(n) < 1e15:
        return int(n)
    return n


_FIRMA_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"   # archivo compuesto de Office: .xls antiguo o libro con contrasena
MSJ_VACIO = "El archivo está vacío (no tiene nada guardado). Vuelva a copiarlo desde donde lo guardó."
MSJ_CONTRASENA = ("El libro tiene contraseña para abrirlo o es un .xls antiguo con otro nombre. Ábralo en Excel, "
                  "quítele la contraseña (Archivo > Información > Proteger libro) o guárdelo como .xlsx, y vuelva a "
                  "intentarlo.")
MSJ_DANADO = ("El archivo está incompleto o dañado (puede que la copia o la descarga se haya cortado). Vuelva a "
              "copiarlo; si sigue igual, ábralo en Excel y guárdelo de nuevo.")
MSJ_ABIERTO = ("No se pudo abrir el archivo: puede que otro programa lo tenga ocupado o que no haya permiso para "
               "leerlo. Ciérrelo en Excel y vuelva a intentarlo.")


class LibroXlsx:
    """Lector minimo y rapido de libros .xlsx/.xlsm (valores + formulas)."""

    def __init__(self, ruta: Path | str):
        self.ruta = Path(ruta)
        try:
            with open(self.ruta, "rb") as fh:
                inicio = fh.read(8)
        except FileNotFoundError as e:
            raise ErrorFormato("No se encontró el archivo.") from e
        except OSError as e:
            raise ErrorFormato(MSJ_ABIERTO) from e
        if not inicio:
            raise ErrorFormato(MSJ_VACIO)
        if inicio == _FIRMA_OLE:
            raise ErrorFormato(MSJ_CONTRASENA)
        try:
            self._zip = zipfile.ZipFile(self.ruta)
        except zipfile.BadZipFile as e:
            raise ErrorFormato(MSJ_DANADO) from e
        except OSError as e:
            raise ErrorFormato(MSJ_ABIERTO) from e
        self._archivos = set(self._zip.namelist())
        if "xl/workbook.xml" not in self._archivos:
            self._zip.close()
            raise ErrorFormato("El archivo no es un libro de Excel (le falta la lista de hojas). Ábralo en Excel y "
                               "guárdelo como .xlsx.")
        try:
            self._compartidos = self._leer_compartidos()
            self._hojas = self._leer_hojas()
        except (zipfile.BadZipFile, ET.ParseError, KeyError, EOFError, OSError) as e:
            self._zip.close()
            raise ErrorFormato(MSJ_DANADO) from e
        self._cache: dict[str, Hoja] = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self._zip.close()

    @property
    def nombres(self) -> list[str]:
        return [nombre for nombre, _ in self._hojas]

    def hoja(self, nombre: str) -> Hoja:
        if nombre not in self._cache:
            ruta = dict(self._hojas)[nombre]
            try:
                self._cache[nombre] = self._leer_hoja(nombre, ruta)
            except ErrorFormato:
                raise
            except (zipfile.BadZipFile, ET.ParseError, KeyError, EOFError, ValueError, OSError) as e:
                raise ErrorFormato(f"La hoja «{nombre}» del libro está dañada y no se pudo leer. Ábralo en Excel, "
                                   "guárdelo de nuevo y vuelva a intentarlo.") from e
        return self._cache[nombre]

    def modificado(self) -> datetime | None:
        """Ultima vez que se guardo el libro (docProps/core.xml), en la hora de este PC y sin zona.

        Excel la guarda en hora universal ('...Z'); en Colombia son 5 horas menos, asi un libro guardado a las 10 p. m.
        queda en su dia y no en el siguiente.
        """
        if "docProps/core.xml" not in self._archivos:
            return None
        try:
            raiz = ET.fromstring(self._zip.read("docProps/core.xml"))
        except (ET.ParseError, KeyError, zipfile.BadZipFile, OSError):
            return None
        for el in raiz:
            if el.tag.endswith("}modified") and el.text:
                try:
                    valor = datetime.fromisoformat(el.text.strip().replace("Z", "+00:00"))
                except ValueError:
                    return None
                if valor.tzinfo is not None:
                    valor = valor.astimezone().replace(tzinfo=None)
                return valor
        return None

    # -- internos --

    def _leer_compartidos(self) -> list[str]:
        if "xl/sharedStrings.xml" not in self._archivos:
            return []
        textos: list[str] = []
        with self._zip.open("xl/sharedStrings.xml") as fh:
            for _evento, el in ET.iterparse(fh, events=("end",)):
                if el.tag != _NS_M + "si":
                    continue
                partes = []
                for hijo in el:
                    if hijo.tag == _NS_M + "t":
                        partes.append(hijo.text or "")
                    elif hijo.tag == _NS_M + "r":
                        for t in hijo.iter(_NS_M + "t"):
                            partes.append(t.text or "")
                textos.append("".join(partes))
                el.clear()
        return textos

    def _leer_hojas(self) -> list[tuple[str, str]]:
        destinos: dict[str, str] = {}
        rels = "xl/_rels/workbook.xml.rels"
        if rels in self._archivos:
            for rel in ET.fromstring(self._zip.read(rels)):
                if rel.tag == _NS_PR + "Relationship":
                    destino = rel.get("Target", "")
                    if destino.startswith("/"):
                        destino = destino.lstrip("/")
                    else:
                        destino = posixpath.normpath(posixpath.join("xl", destino))
                    destinos[rel.get("Id", "")] = destino
        hojas = []
        raiz = ET.fromstring(self._zip.read("xl/workbook.xml"))
        for hoja in raiz.iter(_NS_M + "sheet"):
            ruta = destinos.get(hoja.get(_NS_R + "id", ""))
            if ruta and ruta in self._archivos:
                hojas.append((hoja.get("name", ""), ruta))
        return hojas

    def _leer_hoja(self, nombre: str, ruta: str) -> Hoja:
        valores: dict[tuple[int, int], object] = {}
        formulas: dict[tuple[int, int], str] = {}
        combinadas: list[tuple[int, int, int, int]] = []
        fila_actual, col_actual = 0, 0

        def danada(que: str) -> ErrorFormato:
            return ErrorFormato(f"La hoja «{nombre}» del libro está dañada ({que}). Ábralo en Excel, guárdelo de "
                                "nuevo y vuelva a intentarlo.")

        with self._zip.open(ruta) as fh:
            for evento, el in ET.iterparse(fh, events=("start", "end")):
                tag = el.tag
                if evento == "start":
                    if tag == _NS_M + "row":
                        r = (el.get("r") or "").strip()
                        if r and not r.isdigit():
                            raise danada(f"tiene una fila con el número «{r[:20]}»")
                        fila_actual = int(r) if r else fila_actual + 1
                        col_actual = 0
                    continue
                if tag == _NS_M + "mergeCell":
                    partes = (el.get("ref") or "").upper().split(":")
                    if len(partes) == 2 and _REF.match(partes[0]) and _REF.match(partes[1]):
                        (f1, c1), (f2, c2) = parse_ref(partes[0]), parse_ref(partes[1])
                        combinadas.append((min(f1, f2), min(c1, c2), max(f1, f2), max(c1, c2)))
                    el.clear()
                    continue
                if tag == _NS_M + "c":
                    ref = el.get("r")
                    if ref:
                        if not _REF.match(ref.strip().upper()):
                            raise danada(f"tiene una celda con la dirección «{ref[:20]}»")
                        f, c = parse_ref(ref)
                    else:
                        f, c = fila_actual, col_actual + 1
                    col_actual = c
                    tipo = el.get("t")
                    nodo_v = el.find(_NS_M + "v")
                    nodo_f = el.find(_NS_M + "f")
                    texto_v = nodo_v.text if nodo_v is not None else None
                    valor = None
                    if tipo == "s":
                        if texto_v is not None and texto_v.strip().isdigit():
                            i = int(texto_v)
                            valor = self._compartidos[i] if i < len(self._compartidos) else None
                    elif tipo == "inlineStr":
                        nodo_is = el.find(_NS_M + "is")
                        if nodo_is is not None:
                            valor = "".join(t.text or "" for t in nodo_is.iter(_NS_M + "t"))
                    elif tipo in ("str", "d"):
                        valor = texto_v
                    elif tipo == "b":
                        valor = (texto_v or "").strip() == "1" if texto_v is not None else None
                    elif tipo == "e":
                        valor = None
                    elif texto_v is not None:
                        valor = _numero(texto_v)
                    if valor is not None and valor != "":
                        valores[(f, c)] = valor
                    if nodo_f is not None:
                        formulas[(f, c)] = nodo_f.text or ""
                    el.clear()
                elif tag == _NS_M + "row":
                    el.clear()
        return Hoja(nombre, valores, formulas, combinadas)


def sha256_archivo(ruta: Path | str) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as fh:
        for bloque in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Interpretacion de textos de las planillas
# ---------------------------------------------------------------------------

_SERVICIO = re.compile(
    r"whats|wasap|envio|sobre|acompan|diligenc|recibo|guia|apostill|certificad|notificac|correo|paquete|"
    r"document|tramite|fotocop|oficio|factura|reposicion|devolucion|instrumento|contraentrega|cotejo|"
    r"impresion|excedente|faltante|sobrante",
)
_RECAUDO = re.compile(
    r"\b(pag[oa]s?\s+(de\s+|del\s+|el\s+)?(credito|cartera|deuda|saldo)|abon[oa]s?|abono\s+a|recaudo|pago\s+ingreso|"
    r"cobro\s+(de\s+|del\s+)?credito|cancel[oa]\s+(el\s+)?credito)\b")


def es_texto_servicio(texto: str | None) -> bool:
    """True si el texto describe un servicio (no un nombre de cliente)."""
    return bool(texto and _SERVICIO.search(texto_busqueda(texto)))


def es_recaudo(texto: str | None) -> bool:
    """True si el texto indica el pago de un credito ('pago credito', 'abono'...)."""
    return bool(texto and _RECAUDO.search(texto_busqueda(texto)))


_PALABRAS_NO_NOMBRE = {
    "de", "del", "el", "la", "los", "las", "dia", "dias", "fecha", "por", "en", "y", "a", "al", "n", "no",
    "nequi", "efectivo", "pagado", "pago", "pendiente", "lunes", "martes", "miercoles", "jueves", "viernes",
    "sabado", "domingo", "anular", "anulada", "anulado", "eliminar", "eliminada", "eliminado", "hoy", "ayer",
    "pagaron", "pagada", "pagadas", "pagados", "pagos", "cancelado", "cancelada", "cancelo", "cancelaron", "con",
    "transferencia", "consignacion", "daviplata", "bancolombia",
}
# Prefijos que acompanan al nombre en las planillas ('debe ...', 'pago credito ...')
_PREFIJOS_NOMBRE = [tuple(p.split()) for p in (
    "pago de credito", "pago credito", "pago ingreso", "abono de", "abono", "credito de", "credito", "cobro",
    "cliente", "debe",
)]
# Palabras que se quitan al final ('FULANA DEBE', 'ANA LOPEZ OS 1378')
_SUFIJOS_NOMBRE = {"debe", "os", "n", "no", "nro", "rec", "recibo", "orden", "credito", "pendiente"}


def nombre_tercero(texto: str | None) -> str | None:
    """Nombre de cliente a partir de textos como 'debe rosa diaz', 'pago credito raul' o 'FULANA DEBE'.

    Devuelve None si no queda un nombre (p. ej. 'PAGO CREDITO ago 22' o 'pagado el dia 12 oct').
    Un mes solo cuenta como fecha si esta junto a un numero ('07 nov', '04 de oct'), asi
    'JULIO PRUEBA' sigue siendo un nombre.
    """
    limpio = limpiar_texto(texto)
    if not limpio:
        return None
    tokens = limpio.split()
    norm = [re.sub(r"[^a-z0-9]", "", texto_busqueda(t)) for t in tokens]
    n = len(norm)
    fecha = [False] * n
    for k, p in enumerate(norm):
        if p.isdigit():
            fecha[k] = True
        elif 3 <= len(p) <= 10 and mes_de_palabra(p) is not None:
            fecha[k] = any(norm[x].isdigit() for x in range(max(0, k - 2), min(n, k + 3)))

    def descartable(k: int) -> bool:
        return norm[k] == "" or fecha[k] or norm[k] in _PALABRAS_NO_NOMBRE

    i, j = 0, n
    while i < j:
        for pref in _PREFIJOS_NOMBRE:
            if tuple(norm[i:i + len(pref)]) == pref:
                i += len(pref)
                break
        else:
            if descartable(i):
                i += 1
                continue
            break
    while j > i and (descartable(j - 1) or norm[j - 1] in _SUFIJOS_NOMBRE):
        j -= 1
    partes = [k for k in range(i, j) if norm[k] != "debe"]
    if not any(re.search(r"[a-z]{2,}", norm[k]) and not descartable(k) for k in partes):
        return None
    return " ".join(tokens[k] for k in partes)


def extraer_comprobante(texto: str | None) -> str | None:
    """Numero de comprobante al final de un detalle ('cafeteria 1602' -> '1602')."""
    limpio = limpiar_texto(texto)
    if not limpio:
        return None
    m = re.search(r"(?:^|\s)(?:n[o°º]?\.?\s*)?(\d{3,6})\s*$", limpio)
    return m.group(1) if m else None


def interpretar_referencias(valor_guia, valor_orden=None) -> dict:
    """Separa guia, orden, comprobante y descripcion de las columnas GUIA y ORDEN.

    - Numeros de 9 o mas digitos son guias; los cortos son numeros de orden o recibo.
    - '1470 envio whatsapp' -> orden 1470 + descripcion.
    - 'recibo 77261' -> comprobante 77261 + descripcion.
    """
    res = {"guia": None, "orden": None, "comprobante": None, "descripcion": None}
    textos: list[str] = []

    def numero(v) -> str | None:
        if isinstance(v, bool):
            return None
        if isinstance(v, (int, float)):
            return normalizar_guia(v)
        if isinstance(v, str) and re.fullmatch(r"\s*\d[\d\s]*", v):
            return normalizar_guia(v)
        return None

    def asignar_numero(n: str) -> None:
        if len(n) >= 9 and res["guia"] is None:
            res["guia"] = n
        elif res["orden"] is None:
            res["orden"] = n
        elif res["comprobante"] is None:
            res["comprobante"] = n
        else:
            textos.append(n)

    def procesar_texto(t: str) -> None:
        m = re.match(r"^\s*(\d{2,7})\s*[-.:]?\s+(\S.*)$", t)
        if m:
            asignar_numero(m.group(1))
            textos.append(m.group(2).strip())
            return
        m = re.search(r"\b(?:recibo|rec|factura|fact|comprobante|comp)\b\.?\s*(?:no\.?|n[°º]|#)?\s*(\d{2,9})\b",
                      texto_busqueda(t))
        if m and res["comprobante"] is None:
            res["comprobante"] = m.group(1)
        textos.append(t)

    for v in (valor_guia, valor_orden):
        if v is None:
            continue
        n = numero(v)
        if n:
            asignar_numero(n)
            continue
        t = limpiar_texto(v)
        if t:
            procesar_texto(t)
    if textos:
        res["descripcion"] = " · ".join(textos)
    return res


# ---------------------------------------------------------------------------
# Fechas
# ---------------------------------------------------------------------------

NOMBRES_MES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
               "septiembre", "octubre", "noviembre", "diciembre"]


def mes_de_palabra(palabra: str) -> int | None:
    """Numero de mes para 'julio', 'sep', 'MAYOY' (con letras de mas); None para otras palabras."""
    p = texto_busqueda(palabra)
    if len(p) < 3:
        return None
    for num, nombre in enumerate(NOMBRES_MES):
        if num and (nombre.startswith(p) or p.startswith(nombre)):
            return num
    if "setiembre".startswith(p) or p.startswith("setiembre"):
        return 9
    return None


def anio_plausible(anio: int | None, hoy: date | None = None) -> bool:
    hoy = hoy or date.today()
    return anio is not None and 2010 <= anio <= hoy.year + 1


@dataclass
class FechaHoja:
    texto: str
    dia: int | None = None
    mes: int | None = None
    anio: int | None = None
    anio_texto: str | None = None       # el ano tal como venia (p. ej. '205' o '2005')
    dias_extra: list[int] = field(default_factory=list)

    @property
    def anio_invalido(self) -> bool:
        return self.anio_texto is not None and self.anio is None


def parsear_nombre_fecha(texto: str, hoy: date | None = None) -> FechaHoja:
    """Interpreta nombres de hoja como '01-10', '25022025', '18y20-01-205', '31 DE MAYO Y 3 DE JUNIO DE 2025'."""
    resultado = FechaHoja(texto=texto)
    s = texto_busqueda(limpiar_texto(texto) or "")
    if not s:
        return resultado
    meses = [m for m in (mes_de_palabra(p) for p in re.findall(r"[a-z]+", s)) if m]
    numeros = re.findall(r"\d+", s)
    fichas: list[str] = []
    for i, tok in enumerate(numeros):
        if len(tok) == 8:
            fichas += [tok[:2], tok[2:4], tok[4:]]
        elif len(tok) == 6:
            fichas += [tok[:2], tok[2:]] if i > 0 else [tok[:2], tok[2:4], tok[4:]]
        elif len(tok) == 4 and len(numeros) == 1 and int(tok) < 1900:
            fichas += [tok[:2], tok[2:]]
        else:
            fichas.append(tok)
    if not fichas:
        return resultado

    # Ano: ultimo numero de 3-4 cifras, o 'dd-mm-yy'
    if len(fichas) >= 2 and len(fichas[-1]) in (3, 4):
        resultado.anio_texto = fichas.pop()
        anio = int(resultado.anio_texto)
        resultado.anio = anio if anio_plausible(anio, hoy) else None
    elif len(fichas) >= 3 and len(fichas[-1]) == 2 and not meses:
        if 1 <= int(fichas[-2]) <= 12 and 10 <= int(fichas[-1]) <= 60:
            resultado.anio_texto = fichas.pop()
            anio = 2000 + int(resultado.anio_texto)
            resultado.anio = anio if anio_plausible(anio, hoy) else None

    # Mes: por nombre o el ultimo numero que queda
    if meses:
        resultado.mes = meses[0]
    elif len(fichas) >= 2:
        m = int(fichas.pop())
        resultado.mes = m if 1 <= m <= 12 else None
    dias = [int(t) for t in fichas if 1 <= int(t) <= 31]
    if dias:
        resultado.dia = dias[0]
        resultado.dias_extra = dias[1:]
    if resultado.mes and resultado.dia:
        anio_ref = resultado.anio or 2024  # 2024 es bisiesto: acepta 29-02
        if resultado.dia > monthrange(anio_ref, resultado.mes)[1]:
            resultado.dia = None
    return resultado


_COPIA_PREFIJO = re.compile(r"^\s*copia\s+(de\s+)?", re.IGNORECASE)
_COPIA_SUFIJO = re.compile(r"(\s*-?\s*copia)?\s*\(\s*\d{1,3}\s*\)\s*$|\s*-?\s*copia\s*$", re.IGNORECASE)


def quitar_copia(nombre: str) -> tuple[str, bool]:
    """Nombre de la hoja sin las marcas que Excel pone al copiarla: '12-08-2025 (2)' o 'Copia de 14-08-2025'.

    Devuelve (nombre sin la marca, True si la tenia). Asi la copia conserva la fecha de su hoja original y no se
    confunde el '(2)' con un mes.
    """
    texto = (nombre or "").strip()
    base = _COPIA_SUFIJO.sub("", _COPIA_PREFIJO.sub("", texto)).strip()
    if base and base != texto:
        return base, True
    return texto, False


def fecha_segura(anio: int, mes: int, dia: int) -> date | None:
    try:
        return date(anio, mes, dia)
    except ValueError:
        return None


@dataclass
class FechaResuelta:
    fecha: date | None
    confianza: str
    nota: str | None = None


def resolver_fechas(items: list[FechaHoja], anio_base: int | None = None,
                    ultima_modificacion: datetime | None = None,
                    hoy: date | None = None) -> list[FechaResuelta]:
    """Completa anos faltantes y corrige fechas fuera de orden usando las hojas vecinas.

    Las hojas de un libro de caja van en orden cronologico; una fecha que rompe ese orden
    casi siempre es un error de digitacion del mes o del ano.
    """
    hoy = hoy or date.today()
    n = len(items)
    fechas: list[date | None] = [None] * n
    confianza = ["desconocida"] * n
    notas: list[str | None] = [None] * n

    for i, it in enumerate(items):
        if it.dia and it.mes and it.anio:
            fechas[i] = fecha_segura(it.anio, it.mes, it.dia)
            if fechas[i]:
                confianza[i] = "exacta"

    def candidata(it: FechaHoja, anio: int) -> date | None:
        return fecha_segura(anio, it.mes, it.dia) if it.dia and it.mes else None

    def marcar_inferida(i: int) -> None:
        it = items[i]
        if it.anio_invalido:
            confianza[i] = "corregida"
            notas[i] = (f"La hoja «{it.texto}» tiene el año «{it.anio_texto}», que no es válido; "
                        f"se tomó {fechas[i].strftime('%d-%m-%Y')} según las hojas vecinas.")
        else:
            confianza[i] = "inferida"

    # Si ninguna hoja trae ano, anclar con el ano indicado o con la fecha de modificacion
    if not any(fechas) and n:
        if anio_base:
            for i, it in enumerate(items):
                if it.dia and it.mes:
                    fechas[i] = candidata(it, anio_base)
                    if fechas[i]:
                        marcar_inferida(i)
                    break
        elif ultima_modificacion:
            for i in range(n - 1, -1, -1):
                it = items[i]
                if it.dia and it.mes:
                    lim = ultima_modificacion.date()
                    anio = lim.year if (it.mes, it.dia) <= (lim.month, lim.day) else lim.year - 1
                    fechas[i] = candidata(it, anio)
                    if fechas[i]:
                        marcar_inferida(i)
                    break

    # Pasada hacia adelante: el ano de la hoja anterior (o el siguiente si el mes reinicia)
    previa: date | None = None
    for i, it in enumerate(items):
        if fechas[i]:
            previa = fechas[i]
            continue
        if not (it.dia and it.mes) or previa is None:
            continue
        opciones = [d for d in (candidata(it, previa.year), candidata(it, previa.year + 1)) if d]
        validas = [d for d in opciones if d >= previa - timedelta(days=7)]
        if validas:
            fechas[i] = min(validas)
            marcar_inferida(i)
            previa = fechas[i]

    # Pasada hacia atras para las primeras hojas sin ano
    siguiente: date | None = None
    for i in range(n - 1, -1, -1):
        it = items[i]
        if fechas[i]:
            siguiente = fechas[i]
            continue
        if not (it.dia and it.mes) or siguiente is None:
            continue
        opciones = [d for d in (candidata(it, siguiente.year), candidata(it, siguiente.year - 1)) if d]
        validas = [d for d in opciones if d <= siguiente + timedelta(days=7)]
        if validas:
            fechas[i] = max(validas)
            marcar_inferida(i)
            siguiente = fechas[i]

    # Correccion de fechas fuera de orden (mes o ano mal digitado). Una fecha escrita completa en el nombre de la hoja
    # solo se corrige comparandola con otras fechas completas: una hoja vecina de fecha deducida (o mal escrita) no
    # puede arrastrarla.
    exactas = [confianza[i] == "exacta" for i in range(n)]
    for i in range(n):
        d = fechas[i]
        if d is None:
            continue

        def sirve(j: int) -> bool:
            return bool(fechas[j]) and (not exactas[i] or exactas[j])

        previa = next((fechas[j] for j in range(i - 1, -1, -1) if sirve(j)), None)
        siguiente = None
        for j in range(i + 1, n):
            if sirve(j) and (previa is None or fechas[j] >= previa):
                siguiente = fechas[j]
                break
        ok_previa = previa is None or d >= previa
        ok_siguiente = siguiente is None or d <= siguiente
        if ok_previa and ok_siguiente:
            continue
        if previa and siguiente:
            minimo, maximo = previa, siguiente
        elif previa:
            minimo, maximo = previa, previa + timedelta(days=10)
        elif siguiente:
            minimo, maximo = siguiente - timedelta(days=10), siguiente
        else:
            continue
        candidatos = []
        vecinos = [x for x in (previa, siguiente) if x]
        meses = {d.month} | {x.month for x in vecinos}
        anios = {d.year} | {x.year for x in vecinos}
        for mes in meses:
            for anio in anios:
                for dia, mes_c in ((d.day, mes), (mes, d.day)):
                    c = fecha_segura(anio, mes_c, dia) if 1 <= mes_c <= 12 else None
                    if c and minimo <= c <= maximo and c != d:
                        cambios = (c.month != d.month) + (c.year != d.year) + (c.day != d.day)
                        candidatos.append((cambios, (c - minimo).days, c))
        if candidatos:
            candidatos.sort()
            nueva = candidatos[0][2]
            rango = " y ".join(x.strftime("%d-%m-%Y") for x in vecinos)
            notas[i] = (f"La hoja «{items[i].texto}» quedaría el {d.strftime('%d-%m-%Y')}, fuera del orden de las "
                        f"hojas vecinas ({rango}); se tomó {nueva.strftime('%d-%m-%Y')}. Verifique.")
            fechas[i] = nueva
            confianza[i] = "corregida"
        else:
            notas[i] = (f"La hoja «{items[i].texto}» ({d.strftime('%d-%m-%Y')}) está fuera del orden de las "
                        f"hojas vecinas. Verifique la fecha.")

    return [FechaResuelta(fechas[i], confianza[i] if fechas[i] else "desconocida", notas[i]) for i in range(n)]


def mes_anio_de_nombre(nombre: str) -> tuple[int | None, int | None]:
    """Mes y ano en un nombre de archivo como 'INGRESOS Y EGRESOS JULIO - 2026.xlsm'."""
    s = texto_busqueda(Path(nombre).stem)
    mes = None
    for palabra in re.findall(r"[a-z]+", s):
        mes = mes_de_palabra(palabra)
        if mes:
            break
    anios = re.findall(r"(?<!\d)(20\d{2})(?!\d)", s)
    return mes, (int(anios[-1]) if anios else None)


def dias_de_etiqueta(valor) -> list[int]:
    """Dias en etiquetas como 3, '3-4', '4 y 6', '21 Y 23', '14-16'."""
    if valor is None or isinstance(valor, bool):
        return []
    if isinstance(valor, (int, float)):
        d = int(valor)
        return [d] if 1 <= d <= 31 else []
    return [int(t) for t in re.findall(r"\d+", str(valor)) if 1 <= int(t) <= 31][:4]


# ---------------------------------------------------------------------------
# Resumenes
# ---------------------------------------------------------------------------


def huella(movs: list[MovImport]) -> str:
    """Huella del contenido de un bloque, para saber si ya se importo igual."""
    datos = sorted(
        (m.tipo, m.valor, m.cuenta or "", int(m.es_credito), m.guia or "", m.orden or "",
         texto_busqueda(m.descripcion or "")[:60])
        for m in movs
    )
    return hashlib.sha256(json.dumps(datos, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]


def pesos(n: int | None) -> str:
    return formato_pesos(n or 0)
