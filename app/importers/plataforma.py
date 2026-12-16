"""Reportes de guias de la plataforma (Certipostal): CSV corto o completo y copias en Excel.

* Corto: Guía; Destino; Total; sender_name; reseiver_name (valores como ' 10.000 ').
* Completo: mas de 150 columnas (Estado, Fecha creación, Código de impresión, remitente...),
  con nombres repetidos ('Tipo de servicio' aparece varias veces).

Se guardan en el catalogo guias_plataforma (una fila por guia). Al actualizar una guia
existente, los datos vacios del reporte no borran los que ya habia.
"""
from __future__ import annotations

import csv
import io
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from ..util import a_pesos, limpiar_texto, normalizar_guia
from .common import ErrorFormato, LibroImport, LibroXlsx, clave_texto

# campo de guias_plataforma -> encabezados posibles (normalizados), en orden de preferencia
CAMPOS: dict[str, list[str]] = {
    "guia": ["guia", "numero de guia", "no guia", "n guia"],
    "fecha": ["fecha creacion", "fecha de creacion", "f creacion"],
    "hora": ["hora creacion", "hora de creacion"],
    "origen": ["origen", "ciudad origen"],
    "destino": ["destino", "ciudad destino"],
    "valor": ["total", "valor total", "total del envio", "valor"],
    "remitente": ["sender name", "remitente", "nombre remitente", "cliente"],
    "remitente_doc": ["sender identification", "documento remitente", "identificacion remitente"],
    "remitente_tel": ["sender phone", "telefono remitente"],
    "destinatario": ["reseiver name", "receiver name", "destinatario", "nombre destinatario", "destintario"],
    "direccion": ["reseiver address", "receiver address", "direccion destinatario", "direccion"],
    "estado": ["estado"],
    "tipo_servicio": ["tipo de servicio"],
    "codigo_impresion": ["codigo de impresion", "codigo impresion"],
    "orden": ["orden"],
    "forma_pago": ["forma de pago"],
}
COLUMNAS = [c for c in CAMPOS if c != "guia"]
_OTROS_INDICIOS = {"sender name", "reseiver name", "receiver name", "remitente", "destinatario", "estado",
                   "reseiver address", "codigo de impresion", "nombre destinatario", "direccion destinatario",
                   "telefono destinatario", "contacto destinatario"}


def mapear_encabezados(encabezados: list, estricto: bool = True) -> dict[str, list[int]] | None:
    """Indices de columna por campo; None si no parece un reporte de guias.

    estricto (libros de Excel): ademas de Guía y Destino/Total debe haber columnas de remitente,
    destinatario o estado, para no confundir otras planillas con un reporte.
    """
    claves = [clave_texto(e) for e in encabezados]
    mapa: dict[str, list[int]] = {}
    for campo, opciones in CAMPOS.items():
        for opcion in opciones:
            idx = [i for i, k in enumerate(claves) if k == opcion]
            if idx:
                mapa[campo] = idx
                break
    if "guia" not in mapa or not ({"destino", "valor"} & set(mapa)):
        return None
    if estricto and not (_OTROS_INDICIOS & set(claves)):
        return None
    return mapa


def _fecha(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 30000 < v < 80000:
        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
    t = limpiar_texto(v)
    if not t:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})", t)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    return None


def _hora(v) -> str | None:
    if isinstance(v, float) and 0 <= v < 1:  # fraccion de dia de Excel
        seg = int(round(v * 86400))
        return f"{seg // 3600:02d}:{seg % 3600 // 60:02d}:{seg % 60:02d}"
    t = limpiar_texto(v)
    return t if t and re.match(r"^\d{1,2}:\d{2}", t) else None


def fila_a_guia(fila: list, mapa: dict[str, list[int]]) -> dict | None:
    def valor(campo):
        for i in mapa.get(campo, []):
            if i < len(fila):
                v = fila[i]
                if v is not None and (not isinstance(v, str) or v.strip()):
                    return v
        return None

    v_guia = valor("guia")
    if isinstance(v_guia, float) and v_guia.is_integer():
        v_guia = int(v_guia)
    guia = normalizar_guia(limpiar_texto(v_guia) if v_guia is not None else None)
    if not guia or not re.search(r"\d", guia) or len(guia) > 40:
        return None
    datos = {"guia": guia}
    for campo in COLUMNAS:
        v = valor(campo)
        if campo == "fecha":
            datos[campo] = _fecha(v)
        elif campo == "hora":
            datos[campo] = _hora(v)
        elif campo == "valor":
            datos[campo] = a_pesos(v)
        elif campo in ("remitente_doc", "remitente_tel", "codigo_impresion", "orden"):
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            t = limpiar_texto(v)
            datos[campo] = t if t not in ("0", "-") else None
        else:
            datos[campo] = limpiar_texto(v)
    return datos


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


FILAS_ENCABEZADO = 15      # el encabezado puede venir despues de varias lineas de titulo


def _decodificar(crudo: bytes, cortado: bool = False) -> str:
    """UTF-8 (con o sin BOM), UTF-16 (el «Texto Unicode» de Excel, con o sin BOM) o, si no, Windows-1252."""
    if crudo.startswith((b"\xff\xfe", b"\xfe\xff")):
        if cortado and len(crudo) % 2:
            crudo = crudo[:-1]
        return crudo.decode("utf-16", errors="replace")
    muestra = crudo[:4000]
    if len(muestra) >= 4 and muestra[1::2].count(0) > len(muestra) * 0.4:   # UTF-16 sin BOM (texto latino)
        if cortado and len(crudo) % 2:
            crudo = crudo[:-1]
        return crudo.decode("utf-16-le", errors="replace")
    if crudo.startswith(b"\xef\xbb\xbf"):
        return crudo[3:].decode("utf-8", errors="replace")
    try:
        return crudo.decode("utf-8")
    except UnicodeDecodeError as e:
        if cortado and e.start >= len(crudo) - 3:
            return crudo[:e.start].decode("utf-8", errors="replace")
        return crudo.decode("cp1252", errors="replace")


def leer_texto_csv(ruta: Path | str) -> str:
    """Texto del CSV: UTF-8 (con o sin BOM), UTF-16 o, si no, Windows-1252."""
    try:
        crudo = Path(ruta).read_bytes()
    except FileNotFoundError as e:
        raise ErrorFormato("No se encontró el archivo.") from e
    except OSError as e:
        raise ErrorFormato("No se pudo abrir el archivo: puede que otro programa lo tenga ocupado. Ciérrelo y vuelva "
                           "a intentarlo.") from e
    if not crudo:
        raise ErrorFormato("El archivo está vacío (no tiene nada guardado). Vuelva a copiarlo desde donde lo guardó.")
    return _decodificar(crudo)


def _filas_csv(texto: str, limite: int | None = None) -> list[list[str]]:
    muestra = "\n".join(texto.split("\n", FILAS_ENCABEZADO)[:FILAS_ENCABEZADO])
    separador = max((";", ",", "\t", "|"), key=muestra.count)
    filas: list[list[str]] = []
    try:
        for fila in csv.reader(io.StringIO(texto), delimiter=separador):
            filas.append(fila)
            if limite is not None and len(filas) >= limite:
                break
    except csv.Error as e:
        raise ErrorFormato(f"El reporte CSV está dañado cerca de la línea {len(filas) + 1} (puede tener una comilla "
                           "sin cerrar). Descárguelo de nuevo de la plataforma de Certipostal.") from e
    return filas


def es_csv_reporte(ruta: Path | str) -> bool:
    """Busca el encabezado en las primeras filas (puede haber un titulo antes, o saltos de linea en las celdas)."""
    try:
        with open(ruta, "rb") as f:
            crudo = f.read(40000)
    except OSError:
        return False
    if not crudo:
        return False
    cortado = len(crudo) == 40000
    if cortado and b"\n" in crudo[:-2]:
        corte = crudo.rfind(b"\n") + 1
        if crudo.startswith((b"\xff\xfe", b"\xfe\xff")) and corte % 2:
            corte += 1                       # en UTF-16 el salto de linea ocupa dos bytes
        crudo = crudo[:corte]                # no cortar una letra de varios bytes
    try:
        filas = _filas_csv(_decodificar(crudo, cortado), FILAS_ENCABEZADO)
    except ErrorFormato:
        return False
    return any(mapear_encabezados(f, estricto=False) for f in filas)


_NOTACION_CIENTIFICA = re.compile(r"^\s*\d+(?:[.,]\d+)?\s*[eE]\s*[+-]?\d+\s*$")


def _guias_de_filas(filas: list[list], fuente: str, resultado: LibroImport, estricto: bool = True) -> int:
    encabezado = None
    mapa = None
    for i, fila in enumerate(filas[:FILAS_ENCABEZADO]):
        mapa = mapear_encabezados(fila, estricto)
        if mapa:
            encabezado = i
            break
    if mapa is None:
        return 0
    n = sin_guia = 0
    cientificas: list[str] = []
    ejemplos: list[str] = []
    for fila in filas[encabezado + 1:]:
        if not any(v not in (None, "") and (not isinstance(v, str) or v.strip()) for v in fila):
            continue
        crudas = [fila[i] for i in mapa["guia"] if i < len(fila) and isinstance(fila[i], str)]
        if any(_NOTACION_CIENTIFICA.match(c) for c in crudas):
            cientificas.append(next(c.strip() for c in crudas if _NOTACION_CIENTIFICA.match(c)))
            continue
        g = fila_a_guia(fila, mapa)
        if g is None:
            # la fila de TOTAL al final del reporte no es un error
            if not any(clave_texto(v).startswith("total") for v in fila if isinstance(v, str)):
                sin_guia += 1
                rotulo = next((limpiar_texto(fila[i]) for i in mapa["guia"]
                               if i < len(fila) and limpiar_texto(fila[i])), None)
                if rotulo and len(ejemplos) < 3 and f"«{rotulo}»" not in ejemplos:
                    ejemplos.append(f"«{rotulo[:30]}»")
            continue
        resultado.guias.append(g)
        n += 1
    if sin_guia:
        cuales = f" (p. ej. {', '.join(ejemplos)})" if ejemplos else ""
        resultado.advertencias.append(
            f"{fuente}: {sin_guia} {'fila no tiene' if sin_guia == 1 else 'filas no tienen'} número de guía{cuales}; "
            "parecen notas o cuentas escritas a mano y no se importaron.")
    if cientificas:
        resultado.advertencias.append(
            f"{fuente}: {len(cientificas)} guías están abreviadas en notación científica (p. ej. «{cientificas[0]}»); "
            "Excel recortó el número y no se puede recuperar, así que se omitieron. Use el reporte original "
            "descargado de la plataforma de Certipostal.")
    return n


def parsear_csv(ruta: Path | str) -> LibroImport:
    resultado = LibroImport(plantilla="reporte_plataforma")
    filas = _filas_csv(leer_texto_csv(ruta))
    if not any(mapear_encabezados(f, estricto=False) for f in filas[:FILAS_ENCABEZADO]):
        raise ErrorFormato("El archivo CSV no parece un reporte de guías de Certipostal (Guía, Destino, Total…).")
    _guias_de_filas(filas, Path(ruta).name, resultado, estricto=False)
    _sin_guias(resultado)
    _quitar_repetidas(resultado)
    return resultado


def _sin_guias(resultado: LibroImport) -> None:
    """Aviso de archivo sin guias, salvo que otro aviso ya diga por que (guias recortadas por Excel)."""
    if not resultado.guias and not any("notación científica" in a for a in resultado.advertencias):
        resultado.advertencias.append("No se encontraron guías en el archivo.")


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------


def _es_csv_pegado(filas: list[list]) -> bool:
    """Un reporte CSV pegado en Excel sin separar las columnas: cada linea quedo como texto en la columna A (y, si
    Excel la partio por las comas, en las columnas siguientes). El encabezado se reconoce al partirlo por ';'."""
    for fila in filas[:FILAS_ENCABEZADO]:
        primera = fila[0] if fila else None
        if isinstance(primera, str) and primera.count(";") >= 2:
            linea = ",".join("" if v is None else str(v) for v in fila)
            if mapear_encabezados(linea.split(";"), estricto=False):
                return True
    return False


def _filas_hoja(libro: LibroXlsx, nombre: str, max_filas: int | None = None) -> list[list]:
    """Filas con algo (IMP-11: una celda suelta en XFD30000 no crea una tabla gigante), cada una hasta su ultima
    columna con valor. Si la hoja es un CSV pegado como texto, se vuelve a leer como CSV."""
    h = libro.hoja(nombre)
    numeros = h.filas()
    if max_filas is not None:
        numeros = numeros[:max_filas]
    salida = []
    for f in numeros:
        fila = h.fila(f)
        ultima = max(fila) if fila else 0
        salida.append([fila.get(c) for c in range(1, ultima + 1)])
    if _es_csv_pegado(salida):
        texto = "\n".join(",".join("" if v is None else str(v) for v in fila) for fila in salida)
        return _filas_csv(texto, max_filas)
    return salida


def es_hoja_reporte(libro: LibroXlsx, nombre: str) -> bool:
    return any(mapear_encabezados(f) for f in _filas_hoja(libro, nombre, FILAS_ENCABEZADO))


def es_libro_reporte(libro: LibroXlsx, max_hojas: int = 6) -> bool:
    return any(es_hoja_reporte(libro, n) for n in libro.nombres[:max_hojas])


def parsear_libro(libro: LibroXlsx) -> LibroImport:
    resultado = LibroImport(plantilla="reporte_plataforma", modificado=libro.modificado())
    for nombre in libro.nombres:
        filas = _filas_hoja(libro, nombre)
        _guias_de_filas(filas, f"Hoja «{nombre}»", resultado)
    _sin_guias(resultado)
    _quitar_repetidas(resultado)
    return resultado


def _quitar_repetidas(resultado: LibroImport) -> None:
    """Una guia repetida en el mismo archivo: se combinan sus datos (los ultimos no vacios ganan)."""
    vistas: dict[str, dict] = {}
    repetidas = 0
    for g in resultado.guias:
        if g["guia"] in vistas:
            repetidas += 1
            previa = vistas[g["guia"]]
            for k, v in g.items():
                if v is not None:
                    previa[k] = v
        else:
            vistas[g["guia"]] = g
    if repetidas:
        resultado.advertencias.append(
            f"{repetidas} {'guía aparece' if repetidas == 1 else 'guías aparecen'} más de una vez en el archivo (en "
            "varias hojas o repetidas); se guardó una sola vez cada una, con todos sus datos.")
    resultado.guias = list(vistas.values())


# ---------------------------------------------------------------------------
# Guardar en el catalogo
# ---------------------------------------------------------------------------


def existentes(conn: sqlite3.Connection, guias: list[dict]) -> set[str]:
    """Las guias de la lista que ya estan en el catalogo."""
    vistas: set[str] = set()
    lista = [g["guia"] for g in guias]
    for i in range(0, len(lista), 500):
        parte = lista[i:i + 500]
        marcas = ",".join("?" * len(parte))
        vistas |= {r[0] for r in conn.execute(f"SELECT guia FROM guias_plataforma WHERE guia IN ({marcas})", parte)}
    return vistas


def guardar(conn: sqlite3.Connection, guias: list[dict], importacion_id: int | None) -> dict:
    """Inserta o actualiza las guias. Devuelve cuantas eran nuevas y cuantas se actualizaron."""
    lista = [g["guia"] for g in guias]
    existentes_ = existentes(conn, guias)
    columnas = ["guia"] + COLUMNAS + ["importacion_id"]
    sets = ", ".join(f"{c} = COALESCE(excluded.{c}, guias_plataforma.{c})" for c in COLUMNAS)
    sql = (f"INSERT INTO guias_plataforma({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))}) "
           f"ON CONFLICT(guia) DO UPDATE SET {sets}, importacion_id = excluded.importacion_id, "
           f"actualizado_en = datetime('now', 'localtime')")
    conn.executemany(sql, [[g.get(c) for c in ["guia"] + COLUMNAS] + [importacion_id] for g in guias])
    return {"nuevas": len(set(lista) - existentes_), "actualizadas": len(set(lista) & existentes_)}


def contar_existentes(conn: sqlite3.Connection, guias: list[dict]) -> int:
    return len(existentes(conn, guias))
