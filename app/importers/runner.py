"""Orquestador del importador: detectar la plantilla, vista previa, importar y deshacer.

    detectar_plantilla(path) -> 'caja_diaria' | 'mensual' | 'reporte_plataforma' | None
    preview(conn, path, opciones=None) -> dict          (no guarda nada)
    commit(conn, path, opciones=None, usuario_id=None) -> dict   (una sola transaccion)
    deshacer(conn, importacion_id, usuario_id=None) -> dict
    detalle(conn, importacion_id) -> dict               (lo que quitaria «Deshacer», para confirmarlo)

opciones (todas opcionales):
    modo_duplicados: 'omitir' (defecto) | 'reemplazar'   que hacer con los dias que cambiaron desde que se importaron
    incluir: [clave_dia]                 dias para revisar que si se importan; en un dia que cambio, reemplazarlo
    incluir_filas: ['hoja!celda']        ventas descartadas por guia repetida que si se importan
    cuentas: {'efectivo','nequi1','nequi2','nequi_gastos','bancos'} -> id o clave de una cuenta
    fechas: {clave_dia: 'YYYY-MM-DD'}    fecha elegida por el usuario para un dia
    excluir: [clave_dia]                 dias que no se importan
    anio, mes: periodo del libro mensual (o ano base para hojas de caja sin ano)
    nombre_archivo: nombre original, si el archivo se guardo con otro nombre

Un "dia" es un bloque (fecha + fuente): la hoja de un dia de caja, un dia de 'control bancos',
un dia de 'CUENTAS POR COBRAR'... Cada bloque se importa una sola vez (tabla dias_importados).

Estados de un bloque: 'nuevo', 'duplicado' (ya se importo igual) y 'diferente' (cambio desde que se importo). Un dia
queda para revisar (no se importa si no se incluye) cuando es posterior a la ultima vez que se guardo el libro, cuando
ese dia ya se llevo en el programa o cuando la hoja es una copia de otra del mismo libro. Un dia que cambio no se
reemplaza solo si tiene trabajo hecho en el programa (anulaciones, cobros, categorias elegidas, soportes...) o si el
archivo es mas viejo que el que lo trajo; al reemplazarlo, lo hecho pasa a los movimientos iguales del archivo nuevo.

Meses cerrados (F14): los dias de un mes cerrado no se importan (`mes_cerrado`). Tampoco un dia de un mes abierto que
cambiaria la cartera al cierre de un mes cerrado DESPUES (R2-13, la regla de periodos.cerrados_desde): trae creditos
que estarian sin pagar el ultimo dia de ese mes, el pago de un credito que el programa tenia sin pagar ese dia o, al
reemplazarlo, cambian sus creditos sin pagar a ese cierre (`cartera_cerrada`, con sus causas y la frase de periodos).
La vista previa lo pone aparte y commit lo omite; ademas commit compara la cartera al cierre de esos meses antes y
despues y, si cambiara, no guarda nada (periodos.CierrePosterior, 423).
"""
from __future__ import annotations

import calendar
import json
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from ..db import bitacora
from ..services import abonos
from ..services import movimientos as mv
from ..services import periodos
from ..services import terceros as terceros_srv
from ..services.categorizar import Categorizador
from ..services.movimientos import ErrorValidacion
from ..util import MESES, ahora
from . import caja_diaria, mensual, plataforma
from .common import (
    CUENTAS_LOGICAS, MSJ_ABIERTO, MSJ_DANADO, DiaImport, ErrorFormato, LibroImport, LibroXlsx, MovImport, huella, pesos,
    sha256_archivo,
)

EXT_LIBRO = {".xlsx", ".xlsm"}
CUENTA_POR_DEFECTO = {"efectivo": "efectivo", "nequi1": "nequi1", "nequi2": "nequi2", "bancos": "banco"}
MODOS = ("omitir", "reemplazar")
MAX_ADVERTENCIAS_GUARDADAS = 300
MAX_DESCARTADAS = 300
MUESTRA_GUIAS = 200          # guías del reporte que se muestran en la vista previa
_PIDE_FECHA = ("No se pudo leer la fecha", "No se pudo saber la fecha")
# Bloques que son "el dia de la oficina": si ese dia ya se llevo en el programa, importarlo lo duplicaria (IMP-08)
FUENTES_DEL_DIA = {caja_diaria.FUENTE, mensual.FUENTE_DIA}


# ---------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------


def _n(n: int, singular: str, plural: str | None = None) -> str:
    """«1 día», «12 días», «1.250 ventas» (miles con punto, como en la oficina)."""
    return f"{n:,}".replace(",", ".") + f" {singular if n == 1 else (plural or singular + 's')}"


def _dma(fecha) -> str:
    """'2024-10-05' o date -> '05-10-2024'."""
    if isinstance(fecha, (date, datetime)):
        return fecha.strftime("%d-%m-%Y")
    texto = str(fecha or "")[:10]
    try:
        return date.fromisoformat(texto).strftime("%d-%m-%Y")
    except ValueError:
        return texto


def _enumerar(cosas: list[str], maximo: int = 5) -> str:
    """'a', 'a y b', 'a, b y c', 'a, b, c, d, e y 3 más'."""
    cosas = [c for c in cosas if c]
    if len(cosas) > maximo:
        return ", ".join(cosas[:maximo]) + f" y {len(cosas) - maximo} más"
    if len(cosas) <= 1:
        return "".join(cosas)
    return ", ".join(cosas[:-1]) + " y " + cosas[-1]


def _lista(valor) -> set[str]:
    return {str(x) for x in valor} if isinstance(valor, (list, tuple, set)) else set()


def _partes(lista: list, tam: int = 500):
    for i in range(0, len(lista), tam):
        yield lista[i:i + tam]


# ---------------------------------------------------------------------------
# Lectura del archivo
# ---------------------------------------------------------------------------


def _plantilla_de_libro(libro: LibroXlsx) -> str | None:
    if mensual.es_libro_mensual(libro):
        return "mensual"
    if caja_diaria.es_libro_caja(libro):
        return "caja_diaria"
    if plataforma.es_libro_reporte(libro):
        return "reporte_plataforma"
    return None


def detectar_plantilla(path) -> str | None:
    """Plantilla del archivo o None si no se reconoce (o no se puede leer)."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".csv":
            return "reporte_plataforma" if plataforma.es_csv_reporte(p) else None
        if ext in EXT_LIBRO:
            with LibroXlsx(p) as libro:
                return _plantilla_de_libro(libro)
    except (ErrorFormato, OSError, zipfile.BadZipFile, ET.ParseError, KeyError, ValueError, IndexError, EOFError):
        return None
    return None


MSJ_XLS = ("Los archivos .xls (Excel 97-2003) no se pueden leer. Ábralo en Excel, use «Guardar como» y elija «Libro de "
           "Excel (.xlsx)».")
MSJ_NO_RECONOCIDO = ("No se reconoce el formato de este archivo: no parece un libro de caja diaria, un libro de ingresos "
                     "y egresos del mes ni un reporte de Certipostal.")


def reconocer(conn: sqlite3.Connection, path, sha: str | None = None) -> dict:
    """Lo que se sabe de un archivo sin analizarlo completo, para la lista de archivos de la pantalla:

        {plantilla, sha256, ya_importado, importacion_previa, libro_modificado, error}

    `error` es la frase que explica por que no se puede leer (contrasena, danado, ocupado por Excel, .xls) o None.
    """
    p = Path(path)
    datos = {"plantilla": None, "sha256": sha, "ya_importado": False, "importacion_previa": None,
             "libro_modificado": None, "error": None}
    ext = p.suffix.lower()
    try:
        if ext == ".xls":
            datos["error"] = MSJ_XLS
            return datos
        if ext == ".csv":
            datos["plantilla"] = "reporte_plataforma" if plataforma.es_csv_reporte(p) else None
        elif ext in EXT_LIBRO:
            with LibroXlsx(p) as libro:
                datos["libro_modificado"] = _iso(libro.modificado())
                datos["plantilla"] = _plantilla_de_libro(libro)
        if datos["sha256"] is None:
            datos["sha256"] = sha256_archivo(p)
    except ErrorFormato as e:
        datos["plantilla"], datos["error"] = None, str(e)
    except PermissionError:
        datos["plantilla"], datos["error"] = None, MSJ_ABIERTO
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError, ValueError, IndexError, EOFError):
        datos["plantilla"], datos["error"] = None, MSJ_DANADO
    if datos["plantilla"] and datos["sha256"]:
        previa = _importacion_vigente(conn, datos["sha256"], datos["plantilla"])
        datos.update(ya_importado=previa is not None, importacion_previa=previa)
    return datos


def _leer(p: Path, opciones: dict) -> tuple[str, LibroImport]:
    """Lee y analiza el archivo una sola vez."""
    ext = p.suffix.lower()
    if not p.is_file():
        raise ErrorFormato("No se encontró el archivo a importar.")
    if ext == ".csv":
        return "reporte_plataforma", plataforma.parsear_csv(p)
    if ext == ".xls":
        raise ErrorFormato(MSJ_XLS)
    if ext not in EXT_LIBRO:
        raise ErrorFormato("Solo se pueden importar libros de Excel (.xlsx, .xlsm) o reportes .csv.")
    nombre = opciones.get("nombre_archivo") or p.name
    try:
        with LibroXlsx(p) as libro:
            plantilla = _plantilla_de_libro(libro)
            if plantilla == "mensual":
                return plantilla, mensual.parsear(libro, opciones, nombre)
            if plantilla == "caja_diaria":
                return plantilla, caja_diaria.parsear(libro, opciones)
            if plantilla == "reporte_plataforma":
                return plantilla, plataforma.parsear_libro(libro)
    except ErrorValidacion:
        raise
    except PermissionError as e:
        raise ErrorFormato(MSJ_ABIERTO) from e
    except (zipfile.BadZipFile, ET.ParseError, KeyError, IndexError, EOFError, ValueError, OSError) as e:
        raise ErrorFormato(MSJ_DANADO) from e
    raise ErrorFormato(MSJ_NO_RECONOCIDO)


def _importacion_vigente(conn: sqlite3.Connection, sha: str, plantilla: str) -> int | None:
    """Ultima importacion no deshecha de este mismo archivo que aun tenga datos en el programa.

    Un libro cuenta solo si conserva algun dia (no si todos sus dias se omitieron o se reemplazaron despues).
    """
    for r in conn.execute("SELECT id FROM importaciones WHERE sha256 = ? AND deshecha = 0 ORDER BY id DESC", (sha,)):
        if plantilla == "reporte_plataforma" or conn.execute(
                "SELECT 1 FROM dias_importados WHERE importacion_id = ? LIMIT 1", (r["id"],)).fetchone():
            return r["id"]
    return None


def _modo(opciones: dict) -> str:
    modo = (opciones.get("modo_duplicados") or "omitir").strip().lower()
    if modo not in MODOS:
        raise ErrorValidacion("modo_duplicados debe ser 'omitir' o 'reemplazar'.")
    return modo


def _iso(valor: datetime | None) -> str | None:
    return valor.isoformat(timespec="minutes") if valor else None


# ---------------------------------------------------------------------------
# Lo que ya hay en el programa
# ---------------------------------------------------------------------------


def _tiene_tabla(conn: sqlite3.Connection, nombre: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (nombre,)).fetchone() is not None


def fuente_de_ref(plantilla: str, ref_origen: str | None) -> str | None:
    """Fuente (bloque) de un movimiento importado, segun la hoja de su ref_origen 'hoja!celda'."""
    hoja = (ref_origen or "").rsplit("!", 1)[0]
    if plantilla == "caja_diaria":
        return caja_diaria.FUENTE
    if plantilla == "mensual":
        return mensual.fuente_de_hoja(hoja)
    return None


def _importacion(conn: sqlite3.Connection, imp: int, cache: dict) -> dict:
    """{plantilla, sha256, archivo, libro_modificado (datetime | None)} de una importacion (con cache)."""
    if imp not in cache:
        fila = conn.execute("SELECT plantilla, sha256, archivo, resumen FROM importaciones WHERE id = ?",
                            (imp,)).fetchone()
        datos = {"plantilla": "", "sha256": None, "archivo": None, "libro_modificado": None}
        if fila:
            datos.update(plantilla=fila["plantilla"], sha256=fila["sha256"], archivo=fila["archivo"])
            try:
                mod = json.loads(fila["resumen"] or "{}").get("libro_modificado")
                datos["libro_modificado"] = datetime.fromisoformat(mod) if mod else None
            except (ValueError, TypeError, AttributeError):
                pass
        cache[imp] = datos
    return cache[imp]


def _filas_bloque(conn: sqlite3.Connection, previo: dict, cache: dict) -> list[dict]:
    """Movimientos que trajo un bloque ya importado, con lo que se hizo con ellos en el programa."""
    imp = previo["importacion_id"]
    plantilla = _importacion(conn, imp, cache)["plantilla"]
    if _tiene_tabla(conn, "cartera_enlaces"):
        enlaces = """, (SELECT 1 FROM cartera_enlaces e WHERE e.credito_id = m.id) AS enlazado,
                       (SELECT COUNT(*) FROM cartera_enlaces e WHERE e.pago_id = m.id) AS pagos_enlazados"""
    else:
        enlaces = ", NULL AS enlazado, 0 AS pagos_enlazados"
    filas = [dict(r) for r in conn.execute(
        f"""SELECT m.*, p.origen AS pago_origen,
                   (SELECT COUNT(*) FROM adjuntos a WHERE a.movimiento_id = m.id AND a.borrado_en IS NULL) AS n_soportes
                   {enlaces}
            FROM movimientos m LEFT JOIN movimientos p ON p.id = m.pagado_con_id
            WHERE m.importacion_id = ? AND m.fecha = ? ORDER BY m.id""", (imp, previo["fecha"]))]
    return [f for f in filas if fuente_de_ref(plantilla, f["ref_origen"]) == previo["fuente"]]


def _resumen_filas(filas: list[dict]) -> dict:
    s = {"n_movimientos": len(filas), "ingresos": 0, "egresos": 0, "creditos": 0,
         "anulados": sum(1 for f in filas if f["anulado"])}
    for f in filas:
        if f["es_credito"]:
            s["creditos"] += f["valor"]
        elif f["tipo"] == "ingreso":
            s["ingresos"] += f["valor"]
        elif f["tipo"] == "egreso":
            s["egresos"] += f["valor"]
    return s


def _cuenta_trabajo(filas: list[dict]) -> dict[str, int]:
    """Lo que la persona hizo en el programa con los movimientos de un bloque importado."""
    ids = {f["id"] for f in filas}
    c = {"anulados": 0, "cobrados": 0, "saldados": 0, "pagos_unidos": 0, "categorias": 0, "corregidos": 0,
         "soportes": 0}
    for f in filas:
        c["soportes"] += f["n_soportes"] or 0
        if f["anulado"]:
            c["anulados"] += 1
            continue
        if f["es_credito"] and f["pagado_con_id"] and f["pagado_con_id"] not in ids \
                and (f["pago_origen"] == "cobro" or f["enlazado"]):
            c["cobrados"] += 1
        elif f["es_credito"] and not f["pagado_con_id"] and f["cobrado_en"] and f.get("saldado_lote"):
            c["saldados"] += 1
        if f["pagos_enlazados"]:
            c["pagos_unidos"] += 1
        if f.get("categoria_revisada"):
            c["categorias"] += 1
        elif f.get("modificado_en") and not f["pagos_enlazados"]:
            c["corregidos"] += 1
    return c


def _movidos_de_dia(conn: sqlite3.Connection, previo: dict, cache: dict) -> dict[tuple[str, int], int]:
    """{(celda, valor): cuantos} de los movimientos que trajo ese dia y que la persona paso a otro dia en el programa
    (la misma importacion, una celda de las hojas de ese dia, otra fecha). _filas_bloque no los ve (busca por fecha):
    al reemplazar el dia se quedan en su dia nuevo y la misma celda del archivo nuevo no entra otra vez."""
    imp = previo["importacion_id"]
    if ("movidos", imp) not in cache:
        cache[("movidos", imp)] = [dict(r) for r in conn.execute(
            """SELECT fecha, ref_origen, valor FROM movimientos
               WHERE importacion_id = ? AND modificado_en IS NOT NULL AND ref_origen LIKE '%!%'""", (imp,))]
    hojas = {h.strip() for h in str(previo.get("hoja") or "").split(" + ") if h.strip()}
    movidos: dict[tuple[str, int], int] = defaultdict(int)
    for f in cache[("movidos", imp)]:
        if str(f["fecha"])[:10] != previo["fecha"] and f["ref_origen"].rsplit("!", 1)[0].strip() in hojas:
            movidos[(f["ref_origen"], f["valor"])] += 1
    return dict(movidos)


def _trabajo(filas: list[dict]) -> list[str]:
    c = _cuenta_trabajo(filas)
    textos = {
        "anulados": ("movimiento anulado", "movimientos anulados"),
        "cobrados": ("crédito cobrado en Cartera", "créditos cobrados en Cartera"),
        "saldados": ("crédito dado por pagado", "créditos dados por pagados"),
        "pagos_unidos": ("pago unido con su crédito", "pagos unidos con su crédito"),
        "categorias": ("categoría elegida a mano", "categorías elegidas a mano"),
        "corregidos": ("movimiento corregido", "movimientos corregidos"),
        "soportes": ("soporte adjunto", "soportes adjuntos"),
    }
    return [_n(c[k], *textos[k]) for k in textos if c[k]]


# Un cierre importado queda cerrado y sin conteo. Si la persona lo reabrio en Caja (cerrado = 0) o lo volvio a hacer
# (Caja siempre guarda el conteo), ese cierre es trabajo suyo: ni «Reemplazar» ni «Deshacer» lo borran.
_CIERRE_TOCADO = "(cerrado = 0 OR conteo IS NOT NULL)"
# Al volver a cerrarlo, Caja lo deja como cierre del programa (services/caja.cerrar: importacion_id = NULL, IM-P5): ya
# no esta ligado a la importacion. Sigue siendo trabajo de la persona sobre un dia que trajo la importacion: es el cierre
# del programa de ese dia hecho despues de importarla (cerrado_en no cambia al reabrir: tambien si se reabrio otra vez).
_REHECHO = ("c.importacion_id IS NULL AND c.cerrado_en IS NOT NULL "
            "AND c.cerrado_en >= (SELECT i.creado_en FROM importaciones i WHERE i.id = :i)")


def _cierre_rehecho(conn: sqlite3.Connection, fecha: str, importacion_id: int):
    """La fila (fecha, cerrado) del cierre del programa de ese dia hecho despues de la importacion, o None."""
    return conn.execute(f"SELECT c.fecha, c.cerrado FROM cierres c WHERE c.fecha = :f AND {_REHECHO}",
                        {"f": fecha, "i": importacion_id}).fetchone()


def _cierres_rehechos(conn: sqlite3.Connection, importacion_id: int) -> list[str]:
    """Fechas de los dias de caja que trajo la importacion cuyo cierre se volvio a hacer en Caja despues de importarla.
    Lea antes de borrar sus dias_importados."""
    return [r[0] for r in conn.execute(
        f"""SELECT c.fecha FROM cierres c
            JOIN dias_importados d ON d.fecha = c.fecha AND d.importacion_id = :i AND d.fuente = :fuente
            WHERE {_REHECHO} ORDER BY c.fecha""", {"i": importacion_id, "fuente": caja_diaria.FUENTE})]


def _cierre_tocado(conn: sqlite3.Connection, fecha: str, importacion_id: int) -> str | None:
    """«la caja reabierta» o «el cierre de caja hecho de nuevo» si el cierre que trajo esa importacion para ese dia se
    cambio en Caja (o se volvio a hacer alli despues de importarla); None si sigue como se importo (o no hay)."""
    r = conn.execute("SELECT cerrado, conteo FROM cierres WHERE fecha = ? AND importacion_id = ?",
                     (fecha, importacion_id)).fetchone()
    if r is None:
        rehecho = _cierre_rehecho(conn, fecha, importacion_id)
        if rehecho is None:
            return None
        return "el cierre de caja hecho de nuevo" if rehecho["cerrado"] else "la caja reabierta"
    if not r["cerrado"]:
        return "la caja reabierta"
    if r["conteo"] is not None:
        return "el cierre de caja hecho de nuevo"
    return None


def _quitar_cierres(conn: sqlite3.Connection, donde: str, args: tuple) -> tuple[int, list[str]]:
    """Borra los cierres importados que siguen como se importaron. Los que se reabrieron o se volvieron a hacer en Caja
    se conservan, ya como cierres del programa (sin importacion_id), con su conteo y su entrega. Devuelve (borrados,
    fechas de los conservados)."""
    conservados = [r[0] for r in conn.execute(f"SELECT fecha FROM cierres WHERE {donde} AND {_CIERRE_TOCADO} "
                                              "ORDER BY fecha", args)]
    if conservados:
        conn.execute(f"UPDATE cierres SET importacion_id = NULL WHERE {donde} AND {_CIERRE_TOCADO}", args)
    return conn.execute(f"DELETE FROM cierres WHERE {donde}", args).rowcount, conservados


def _aviso_cierres_conservados(fechas: list[str]) -> str:
    uno = len(fechas) == 1
    dias = _enumerar([_dma(f) for f in fechas])
    if uno:
        return (f"La caja del {dias} se reabrió o se volvió a cerrar en el programa: su cierre se conserva como está en "
                "Caja.")
    return (f"Las cajas de los días {dias} se reabrieron o se volvieron a cerrar en el programa: sus cierres se "
            "conservan como están en Caja.")


def _dias_llevados(conn: sqlite3.Connection, fechas: list[str]) -> dict[str, dict]:
    """Dias que ya se llevaron en el programa: movimientos registrados a mano (no importados ni cobros de Cartera) y
    cajas cerradas en el programa."""
    res: dict[str, dict] = {}
    for parte in _partes(sorted(set(fechas))):
        marcas = ",".join("?" * len(parte))
        for r in conn.execute(
                f"""SELECT fecha, COUNT(*) AS n FROM movimientos
                    WHERE anulado = 0 AND origen NOT IN ('importacion', 'cobro') AND fecha IN ({marcas})
                    GROUP BY fecha""", parte):
            res.setdefault(r["fecha"], {"movimientos": 0, "cerrada": False})["movimientos"] = r["n"]
        for r in conn.execute(f"""SELECT fecha FROM cierres
                                  WHERE cerrado = 1 AND importacion_id IS NULL AND fecha IN ({marcas})""", parte):
            res.setdefault(r["fecha"], {"movimientos": 0, "cerrada": False})["cerrada"] = True
    return res


# ---------------------------------------------------------------------------
# Plan: fechas elegidas, exclusiones, bloques, estados y dias para revisar
# ---------------------------------------------------------------------------


@dataclass
class Bloque:
    fecha: date
    fuente: str
    dias: list[DiaImport] = field(default_factory=list)
    huella: str = ""
    previo: dict | None = None          # fila de dias_importados si ya se importo
    estado: str = "nuevo"               # nuevo | duplicado | diferente
    importar: bool = False
    incluido: bool = False              # la persona lo incluyo a mano (opcion incluir)
    revisar: list[str] = field(default_factory=list)   # motivos para no importarlo sin que lo pidan
    razones: set[str] = field(default_factory=set)     # «posterior» (al guardado del libro) | «llevado» (ya en el programa)
    protegido: bool = False             # dia que cambio y no se reemplaza solo
    motivo_protegido: str | None = None
    trabajo: list[str] = field(default_factory=list)
    antes: dict | None = None           # lo que hay hoy en el programa de ese dia (si cambio)
    viejos: list[dict] | None = None    # movimientos que se reemplazarian
    mismo_archivo: bool = False         # cambio aunque el archivo es el mismo (el programa lo lee distinto)
    version_nueva: datetime | None = None   # el dia vino de un libro guardado despues que este (este es mas viejo)
    mes_cerrado: bool = False
    movidos: dict = field(default_factory=dict)    # (celda, valor) -> movimientos que se pasaron a otro dia a mano
    # R2-13: meses cerrados despues (filas de periodos.cerrados, en orden) cuya cartera al cierre cambiaria, y por que
    cartera_cerrada: list[dict] = field(default_factory=list)
    causas_cartera: list[str] = field(default_factory=list)

    @property
    def movimientos(self) -> list[MovImport]:
        return [m for d in self.dias for m in d.movimientos]

    @property
    def hoja(self) -> str:
        return " + ".join(d.hoja for d in self.dias)

    @property
    def motivo(self) -> str | None:
        partes = ([self.motivo_protegido] if self.motivo_protegido else []) + self.revisar
        return " ".join(partes) or None


@dataclass
class Plan:
    dias: list[DiaImport]
    bloques: list[Bloque]
    bloque_de: dict[int, Bloque]        # id(dia) -> bloque
    excluidos: set[str]
    incluir: set[str]
    advertencias: list[str]


def _planificar(conn: sqlite3.Connection, res: LibroImport, opciones: dict, modo: str, sha: str) -> Plan:
    avisos: list[str] = []
    fechas = opciones.get("fechas") or {}
    if not isinstance(fechas, dict):
        fechas = {}
    excluidos = _lista(opciones.get("excluir"))
    incluir = _lista(opciones.get("incluir"))
    for d in res.dias:
        valor = fechas.get(d.clave)
        if not valor:
            continue
        try:
            nueva = date.fromisoformat(str(valor)[:10])
        except ValueError:
            avisos.append(f"La fecha indicada para «{d.hoja}» ({valor}) no es válida; se usa la del libro.")
            continue
        if nueva != d.fecha:
            # los avisos que pedian la fecha ya no aplican
            d.advertencias[:] = [a for a in d.advertencias if not a.startswith(_PIDE_FECHA)]
            d.advertencias.insert(0, f"Fecha indicada por el usuario: {nueva.strftime('%d-%m-%Y')}.")
        d.fecha, d.confianza = nueva, "exacta"

    bloques: dict[tuple[date, str], Bloque] = {}
    bloque_de: dict[int, Bloque] = {}
    for d in res.dias:
        if d.fecha is None or d.clave in excluidos or not d.movimientos:
            continue
        if d.revisar and d.clave not in incluir:
            continue                    # p. ej. una copia de otra hoja: queda fuera si no se incluye
        b = bloques.get((d.fecha, d.fuente))
        if b is None:
            b = bloques[(d.fecha, d.fuente)] = Bloque(fecha=d.fecha, fuente=d.fuente)
        elif b.dias:
            d.advertencias.append(f"Tiene la misma fecha ({d.fecha.strftime('%d-%m-%Y')}) que «{b.dias[0].hoja}»; "
                                  "se importan juntas como un solo día.")
        b.dias.append(d)
        bloque_de[id(d)] = b

    previos: dict[tuple[str, str], dict] = {}
    fuentes = sorted({b.fuente for b in bloques.values()})
    if fuentes:
        marcas = ",".join("?" * len(fuentes))
        for r in conn.execute(f"SELECT * FROM dias_importados WHERE fuente IN ({marcas})", fuentes):
            previos[(r["fecha"], r["fuente"])] = dict(r)
    cerrados = periodos.cerrados(conn)
    modificado = res.modificado
    cache: dict[int, dict] = {}
    for b in bloques.values():
        b.huella = huella(b.movimientos)
        b.previo = previos.get((b.fecha.isoformat(), b.fuente))
        b.incluido = any(d.clave in incluir for d in b.dias)
        b.mes_cerrado = (b.fecha.year, b.fecha.month) in cerrados
        if b.previo:
            b.estado = "duplicado" if b.previo["huella"] == b.huella else "diferente"
    llevados = _dias_llevados(conn, [b.fecha.isoformat() for b in bloques.values()
                                     if b.estado == "nuevo" and b.fuente in FUENTES_DEL_DIA])

    for b in bloques.values():
        if b.estado == "diferente":
            b.viejos = _filas_bloque(conn, b.previo, cache)
            b.antes = _resumen_filas(b.viejos)
            b.trabajo = _trabajo(b.viejos)
            con_movimientos = bool(b.trabajo)
            b.movidos = _movidos_de_dia(conn, b.previo, cache)
            if b.movidos:
                b.trabajo.append(_n(sum(b.movidos.values()), "movimiento cambiado de día",
                                    "movimientos cambiados de día"))
            cierre = (_cierre_tocado(conn, b.previo["fecha"], b.previo["importacion_id"])
                      if b.fuente == caja_diaria.FUENTE else None)
            if cierre:
                b.trabajo.append(cierre)
            anterior = _importacion(conn, b.previo["importacion_id"], cache)
            b.mismo_archivo = bool(anterior["sha256"] and anterior["sha256"] == sha)
            motivos = []
            if modificado and anterior["libro_modificado"] and modificado < anterior["libro_modificado"]:
                b.version_nueva = anterior["libro_modificado"]
                motivos.append(f"Este archivo se guardó el {_dma(modificado)}, antes que el libro que trajo este día "
                               f"({_dma(anterior['libro_modificado'])}): puede ser una versión vieja.")
            if b.trabajo:
                que_pasa = (["lo hecho pasa a los movimientos iguales del archivo nuevo"] if con_movimientos else []) + (
                    ["lo que se cambió de día se queda en su día nuevo"] if b.movidos else []) + (
                    ["la caja se queda como está en el programa"] if cierre else [])
                motivos.append(f"Ese día tiene trabajo hecho en el programa ({_enumerar(b.trabajo)}); si lo "
                               f"reemplaza, {' y '.join(que_pasa)}.")
            if motivos:
                b.protegido = True
                b.motivo_protegido = " ".join(motivos) + " No se reemplaza si no lo incluye."
        elif b.estado == "nuevo":
            if modificado and b.fecha > modificado.date():
                b.razones.add("posterior")
                b.revisar.append(f"La hoja es del {_dma(b.fecha)}, posterior a la última vez que se guardó el libro "
                                 f"({_dma(modificado)}): puede ser una hoja preparada de antemano o una fecha mal "
                                 "escrita. Si está bien, inclúyala.")
            llevado = llevados.get(b.fecha.isoformat()) if b.fuente in FUENTES_DEL_DIA else None
            if llevado:
                partes = []
                if llevado["movimientos"]:
                    partes.append(_n(llevado["movimientos"], "movimiento registrado", "movimientos registrados"))
                if llevado["cerrada"]:
                    partes.append("la caja cerrada")
                b.razones.add("llevado")
                b.revisar.append(f"Ese día ya se llevó en el programa ({' y '.join(partes)}). Si lo importa, lo de "
                                 "ese día quedaría dos veces; inclúyalo solo si lo del programa es otra cosa.")
        # Que se importa
        if b.mes_cerrado or b.estado == "duplicado":
            b.importar = False
        elif b.estado == "diferente":
            b.importar = b.incluido or (modo == "reemplazar" and not b.protegido)
        else:
            b.importar = b.incluido or not b.revisar
    # Ni lo que cambiaria la cartera al cierre de un mes cerrado despues (R2-13): ni incluyendolo se importa
    _proteger_cartera_al_cierre(conn, list(bloques.values()), _lista(opciones.get("incluir_filas")), cerrados)
    return Plan(res.dias, list(bloques.values()), bloque_de, excluidos, incluir, avisos)


# ---------------------------------------------------------------------------
# Guias repetidas (IMP-07) y pagos de credito (IMP-02)
# ---------------------------------------------------------------------------


def _clave_guia(m: MovImport) -> tuple:
    """Una venta se reconoce por su guia, si es a credito y su valor: el pago de otro valor (un excedente) o el
    credito de la misma guia son otros movimientos."""
    return (m.guia, int(bool(m.es_credito)), m.valor)


def _guias_en_bd(conn: sqlite3.Connection, guias: set[str], ignorar: set[int]) -> dict[tuple, str]:
    """{(guia, es_credito, valor): donde esta} de los ingresos ya registrados con esas guias (tambien los anulados:
    una venta anulada en el programa no vuelve a entrar)."""
    claves: dict[tuple, str] = {}
    for parte in _partes(sorted(guias)):
        marcas = ",".join("?" * len(parte))
        for r in conn.execute(
                f"""SELECT m.id, m.guia, m.es_credito, m.valor, m.fecha, m.anulado, i.archivo
                    FROM movimientos m LEFT JOIN importaciones i ON i.id = m.importacion_id
                    WHERE m.tipo = 'ingreso' AND m.guia IN ({marcas}) ORDER BY m.anulado, m.fecha, m.id""", parte):
            if r["id"] in ignorar:
                continue
            k = (r["guia"], int(r["es_credito"]), r["valor"])
            if k in claves:
                continue
            de = f"importada de «{r['archivo']}»" if r["archivo"] else "registrada a mano"
            if r["anulado"]:
                de += ", anulada"
            claves[k] = f"ya está en el programa el {_dma(r['fecha'])} ({de})"
    return claves


class ControlGuias:
    """Decide que ventas no entran porque su guia ya esta (con el mismo valor) en el programa o en otro dia del mismo
    archivo. La misma guia dos veces el mismo dia si entra: no se sabe cual sobra."""

    def __init__(self, conn: sqlite3.Connection, guias: set[str], ignorar: set[int], incluir_filas: set[str]):
        self.en_bd = _guias_en_bd(conn, guias, ignorar) if guias else {}
        self.vistas: dict[tuple, tuple[int, str, str]] = {}
        self.incluir_filas = incluir_filas

    def donde(self, b: Bloque, m: MovImport) -> str | None:
        if m.tipo != "ingreso" or not m.guia or m.ref in self.incluir_filas:
            return None
        k = _clave_guia(m)
        if k in self.en_bd:
            return self.en_bd[k]
        vista = self.vistas.get(k)
        if vista and vista[0] != id(b):
            return f"ya está en la hoja «{vista[1]}» de este archivo ({vista[2]})"
        return None

    def anotar(self, b: Bloque, d: DiaImport, m: MovImport) -> None:
        if m.tipo == "ingreso" and m.guia:
            self.vistas.setdefault(_clave_guia(m), (id(b), d.hoja, _dma(b.fecha)))


@dataclass
class Decision:
    credito: dict | None = None         # credito pendiente que este pago paga
    pago: dict | None = None            # pago ya registrado que paga este credito
    reclasificar: bool = False          # venta que en realidad es el pago de un credito (IMP-02)
    aviso: str | None = None


class ControlCreditos:
    """Une los pagos de credito con su credito (misma guia y valor), dentro del archivo y con lo que ya esta en el
    programa. Una venta de la guia y el valor de un credito anterior aun pendiente es el pago de ese credito."""

    def __init__(self, conn: sqlite3.Connection, guias: set[str], excluir: set[int]):
        self.pendientes: dict[tuple, list[dict]] = defaultdict(list)    # (guia, valor) -> creditos sin cobrar
        self.pagos: dict[tuple, list[dict]] = defaultdict(list)         # (guia, valor) -> pagos sin credito
        self.valores_credito: dict[str, set[int]] = defaultdict(set)
        self.valores_pago: dict[str, set[int]] = defaultdict(set)
        for parte in _partes(sorted(guias)):
            marcas = ",".join("?" * len(parte))
            for r in conn.execute(
                    f"""SELECT id, guia, valor, fecha, tercero_id FROM movimientos
                        WHERE es_credito = 1 AND anulado = 0 AND cobrado_en IS NULL AND guia IN ({marcas})
                        ORDER BY fecha, id""", parte):
                if r["id"] not in excluir:
                    self._agregar_credito(r["guia"], r["valor"], str(r["fecha"])[:10], r["id"], r["tercero_id"])
            for r in conn.execute(
                    f"""SELECT m.id, m.guia, m.valor, m.fecha FROM movimientos m
                        JOIN categorias c ON c.id = m.categoria_id
                        WHERE m.es_credito = 0 AND m.anulado = 0 AND m.tipo = 'ingreso' AND c.clave = 'recaudo'
                          AND m.guia IN ({marcas})
                          AND NOT EXISTS (SELECT 1 FROM movimientos x WHERE x.pagado_con_id = m.id)
                        ORDER BY m.fecha, m.id""", parte):
                if r["id"] not in excluir:
                    self._agregar_pago(r["guia"], r["valor"], str(r["fecha"])[:10], r["id"])

    def _agregar_credito(self, guia, valor, fecha, mov_id, tercero_id) -> None:
        self.pendientes[(guia, valor)].append({"id": mov_id, "fecha": fecha, "tercero_id": tercero_id})
        self.valores_credito[guia].add(valor)

    def _agregar_pago(self, guia, valor, fecha, mov_id) -> None:
        self.pagos[(guia, valor)].append({"id": mov_id, "fecha": fecha})
        self.valores_pago[guia].add(valor)

    @staticmethod
    def _tomar(lista: list[dict], cumple) -> dict | None:
        for i, x in enumerate(lista):
            if cumple(x["fecha"]):
                return lista.pop(i)
        return None

    def _otro_valor(self, tabla: dict, valores: dict, guia: str, valor: int, cumple) -> tuple[int, dict] | None:
        for v in sorted(valores.get(guia, ())):
            if v == valor:
                continue
            for x in tabla.get((guia, v), []):
                if cumple(x["fecha"]):
                    return v, x
        return None

    def decidir(self, m: MovImport, fecha: str) -> Decision:
        dec = Decision()
        if m.tipo != "ingreso" or not m.guia:
            return dec
        clave = (m.guia, m.valor)
        if m.es_credito:
            dec.pago = self._tomar(self.pagos[clave], lambda f: f >= fecha)
            if dec.pago is None:
                otro = self._otro_valor(self.pagos, self.valores_pago, m.guia, m.valor, lambda f: f >= fecha)
                if otro:
                    dec.aviso = (f"La guía {m.guia}: el crédito de {pesos(m.valor)} ({m.ref}) no coincide con el pago "
                                 f"de {pesos(otro[0])} del {_dma(otro[1]['fecha'])}; no se unieron porque el valor es "
                                 "distinto. Revíselo en Cartera, «Depurar la cartera».")
        elif m.categoria == "recaudo":
            dec.credito = self._tomar(self.pendientes[clave], lambda f: f <= fecha)
            if dec.credito is None:
                otro = self._otro_valor(self.pendientes, self.valores_credito, m.guia, m.valor, lambda f: f <= fecha)
                if otro:
                    dec.aviso = (f"La guía {m.guia}: el pago de {pesos(m.valor)} ({m.ref}) no coincide con el crédito "
                                 f"de {pesos(otro[0])} del {_dma(otro[1]['fecha'])}; no se unieron porque el valor es "
                                 "distinto. Revíselo en Cartera, «Depurar la cartera».")
        else:
            dec.credito = self._tomar(self.pendientes[clave], lambda f: f < fecha)
            dec.reclasificar = dec.credito is not None
        return dec

    def registrar(self, m: MovImport, fecha: str, dec: Decision, mov_id: int | None, tercero_id: int | None) -> None:
        """Lo que queda suelto despues de insertar: un credito sin cobrar o un pago sin su credito."""
        if m.tipo != "ingreso" or not m.guia:
            return
        if m.es_credito and dec.pago is None:
            self._agregar_credito(m.guia, m.valor, fecha, mov_id, tercero_id)
        elif not m.es_credito and dec.credito is None and m.categoria == "recaudo":
            self._agregar_pago(m.guia, m.valor, fecha, mov_id)


# ---------------------------------------------------------------------------
# La cartera al cierre de los meses cerrados despues (R2-13: QA1-administradora-02 por la puerta de Importar)
# ---------------------------------------------------------------------------
# Un credito cuenta en la cartera al cierre de un mes si es de ese dia o antes y no se habia pagado al terminar el ultimo
# dia del mes (informes.cartera_al). Importar un dia de un mes abierto la cambia en los meses cerrados despues si trae
# creditos que estarian sin pagar ese dia, si paga un credito que el programa tenia sin pagar o si, al reemplazarlo, sus
# creditos sin pagar a ese cierre no quedan iguales (mismo valor). Esos dias no se importan: la administradora debe
# reabrir el mes. Lo demas se importa como siempre.


def _fin_de_mes(anio: int, mes: int) -> str:
    return f"{anio:04d}-{mes:02d}-{calendar.monthrange(anio, mes)[1]:02d}"


def _sin_pagar_al(fecha, cobrado, corte: str) -> bool:
    """El credito de `fecha` seguia sin pagar al final del dia `corte` (la misma comparacion de informes.cartera_al)."""
    return str(fecha) <= corte and (cobrado is None or str(cobrado) > corte)


def _par(fila: dict) -> tuple[int, int]:
    return int(fila["anio"]), int(fila["mes"])


def _meses_texto(filas: list[dict]) -> str:
    """«noviembre de 2025», «noviembre y diciembre de 2025», «diciembre de 2025 y enero de 2026»; con mas de tres, «los
    meses cerrados de agosto a diciembre de 2025»."""
    pares = sorted({_par(f) for f in filas})
    (a0, m0), (a1, m1) = pares[0], pares[-1]
    if len(pares) > 3:
        desde = MESES[m0 - 1] if a0 == a1 else f"{MESES[m0 - 1]} de {a0}"
        return f"los meses cerrados de {desde} a {MESES[m1 - 1]} de {a1}"
    if a0 == a1:
        return _enumerar([MESES[m - 1] for _, m in pares]) + f" de {a0}"
    return _enumerar([f"{MESES[m - 1]} de {a}" for a, m in pares])


@dataclass
class _CreditoSimulado:
    valor: int
    fecha: str
    cobrado: str | None = None
    anulado: bool = False


def _simular_creditos(conn: sqlite3.Connection, importables: list[Bloque], incluir_filas: set[str]) -> dict[int, dict]:
    """Lo que haria commit con los creditos de esos dias, sin escribir nada: las mismas decisiones de guias repetidas,
    pagos de credito (IMP-02) y dias que se reemplazan (lo que hereda cada movimiento nuevo y los creditos de otros dias
    que se vuelven a unir). Por bloque: {nuevos: [_CreditoSimulado] (con su pago final), pagados: [fecha de los creditos
    del programa que pagaria], sueltos: [fecha de pago de los creditos de otros dias que se quedarian sin su pago]}."""
    ignorar = {f["id"] for b in importables if b.viejos for f in b.viejos}
    guias = {m.guia for b in importables for m in b.movimientos if m.tipo == "ingreso" and m.guia}
    control = ControlGuias(conn, guias, ignorar, incluir_filas)
    creditos = ControlCreditos(conn, guias, ignorar)
    simulados: dict[tuple, _CreditoSimulado] = {}
    salida: dict[int, dict] = {}
    for b in importables:
        fecha = b.fecha.isoformat()
        s = salida[id(b)] = {"nuevos": [], "pagados": [], "sueltos": []}
        pareja, ids_viejos, externos = {}, set(), {}
        if b.viejos:
            ids_viejos = {f["id"] for f in b.viejos}
            pareja = _emparejar(b.viejos, b.movimientos)
            externos = _externos(conn, list(ids_viejos))
        movidos = dict(b.movidos) if b.previo else {}
        unidos: set[int] = set()            # pagos viejos que pasan a un movimiento nuevo con sus creditos de otros dias
        for d in b.dias:
            for m in d.movimientos:
                if movidos.get((m.ref, m.valor)):
                    movidos[(m.ref, m.valor)] -= 1      # se queda en el dia al que la persona lo paso
                    continue
                if control.donde(b, m):
                    continue
                control.anotar(b, d, m)
                viejo = pareja.get(id(m))
                fijo = _fijo(viejo, ids_viejos, externos)
                dec = Decision() if fijo else creditos.decidir(m, fecha)
                clave = ("simulado", len(simulados) + 1)
                if m.es_credito:
                    c = simulados[clave] = _CreditoSimulado(m.valor, fecha)
                    if viejo and viejo["anulado"]:
                        c.anulado = True                # _traspasar lo anula como el viejo
                    elif fijo:
                        c.cobrado = viejo["cobrado_en"]   # cobrado en Cartera o dado por pagado: lo hereda
                    elif dec.pago:
                        c.cobrado = dec.pago["fecha"]
                    s["nuevos"].append(c)
                else:
                    simulados[clave] = None
                if dec.credito:
                    pagado = simulados.get(dec.credito["id"]) if isinstance(dec.credito["id"], tuple) else None
                    if pagado is not None:
                        pagado.cobrado = fecha
                    else:
                        s["pagados"].append(str(dec.credito["fecha"])[:10])
                if viejo and externos.get(viejo["id"]) and not viejo["anulado"] and not m.es_credito:
                    unidos.add(viejo["id"])
                if not fijo:
                    creditos.registrar(m, fecha, dec, clave, None)
        for pago_id, lista in externos.items():
            if pago_id not in unidos:
                s["sueltos"].extend(str(cobrado)[:10] for _credito, cobrado in lista if cobrado)
    return salida


def _cartera_que_cambia(conn: sqlite3.Connection, importables: list[Bloque], incluir_filas: set[str],
                        todos: dict) -> dict[int, tuple[list[dict], list[str]]]:
    """{id(bloque): (meses cerrados cuya cartera al cierre cambiaria, causas)} de los bloques que la cambian."""
    sim = _simular_creditos(conn, importables, incluir_filas)
    tocados: dict[int, tuple[list[dict], list[str]]] = {}
    for b in importables:
        despues = periodos.cerrados_desde(None, b.fecha, None, todos)
        if not despues:
            continue
        s = sim[id(b)]
        meses: dict[tuple[int, int], dict] = {}
        causas: list[str] = []
        # Sus creditos sin pagar al cierre de cada mes: los que hay hoy (si se reemplaza) y los que quedarian
        viejos = [f for f in (b.viejos or []) if f["es_credito"] and not f["anulado"]]
        nuevos = [c for c in s["nuevos"] if not c.anulado]
        cambian, contados = [], set()
        for f in despues:
            corte = _fin_de_mes(*_par(f))
            antes = sorted(v["valor"] for v in viejos if _sin_pagar_al(v["fecha"], v["cobrado_en"], corte))
            quedan = [c for c in nuevos if _sin_pagar_al(c.fecha, c.cobrado, corte)]
            if antes != sorted(c.valor for c in quedan):
                cambian.append(f)
                contados.update(id(c) for c in quedan)
        if cambian:
            meses.update((_par(f), f) for f in cambian)
            if b.previo:
                causas.append(f"Al reemplazarlo cambiarían los créditos sin pagar al cierre de {_meses_texto(cambian)}.")
            else:
                n = len(contados)
                causas.append(f"Trae {_n(n, 'crédito', 'créditos')} que {'estaría' if n == 1 else 'estarían'} sin pagar "
                              f"al cierre de {_meses_texto(cambian)}.")
        if s["pagados"]:
            # el credito del programa estaba sin pagar al cierre de todos los meses cerrados desde la fecha del pago
            n = len(s["pagados"])
            meses.update((_par(f), f) for f in despues)
            causas.append(f"Trae el pago de {_n(n, 'crédito', 'créditos')} que {'estaba' if n == 1 else 'estaban'} sin "
                          f"pagar al cierre de {_meses_texto(despues)}.")
        sueltos = [(x, periodos.cerrados_desde(None, x, None, todos)) for x in s["sueltos"]]
        sueltos = [(x, filas) for x, filas in sueltos if filas]
        if sueltos:
            n = len(sueltos)
            de_sueltos = {_par(f): f for _x, filas in sueltos for f in filas}
            meses.update(de_sueltos)
            causas.append(f"Al reemplazarlo, {_n(n, 'crédito de otro día', 'créditos de otros días')} "
                          f"{'quedaría' if n == 1 else 'quedarían'} sin pagar al cierre de "
                          f"{_meses_texto(list(de_sueltos.values()))}.")
        if meses:
            tocados[id(b)] = ([meses[k] for k in sorted(meses)], causas)
    return tocados


def _proteger_cartera_al_cierre(conn: sqlite3.Connection, bloques: list[Bloque], incluir_filas: set[str],
                                todos: dict) -> None:
    """Deja sin importar (b.importar = False, b.cartera_cerrada y b.causas_cartera) los bloques que cambiarian la cartera
    al cierre de un mes cerrado despues. Quitar uno puede dejar otro sin su pago (o sin el credito que pagaba): se vuelve
    a simular hasta que lo que queda no cambia ninguna."""
    if not todos:
        return
    ultimo = max(todos)
    importables = sorted((b for b in bloques if b.importar), key=lambda b: (b.fecha, b.fuente))
    if not any((b.fecha.year, b.fecha.month) < ultimo for b in importables):
        return                          # todo es posterior al ultimo mes cerrado
    while importables:
        tocados = _cartera_que_cambia(conn, importables, incluir_filas, todos)
        if not tocados:
            return
        for b in importables:
            if id(b) in tocados:
                b.importar = False
                b.cartera_cerrada, b.causas_cartera = tocados[id(b)]
        importables = [b for b in importables if b.importar]


def _cartera_cerrada_dia(b: Bloque | None) -> dict | None:
    """Lo que la vista previa dice de un dia que no se importa por la cartera al cierre de un mes cerrado despues."""
    if not b or not b.cartera_cerrada:
        return None
    return {"meses": [periodos.nombre_mes(*_par(f)) for f in b.cartera_cerrada],
            "causas": list(b.causas_cartera),
            "frase": periodos.frase_cartera_al_cierre(b.cartera_cerrada, "Para importar este día")}


def _aviso_cartera_cerrada(fechas: list[str], cierres: list[dict], futuro: bool) -> str:
    """«1 día (01-10-2025) no se importará porque noviembre de 2025 está cerrado y su cartera al cierre cambiaría. Para
    importarlo, la administradora debe reabrir el mes en Informes.»"""
    fechas = sorted(set(fechas))
    uno = len(fechas) == 1
    verbo = ("no se importará" if futuro else "no se importó") if uno else (
        "no se importarán" if futuro else "no se importaron")
    frase = periodos.frase_cartera_al_cierre(cierres, "Para importarlo" if uno else "Para importarlos")
    return f"{_n(len(fechas), 'día', 'días')} ({_enumerar([_dma(f) for f in fechas])}) {verbo} porque " \
           f"{frase[:1].lower()}{frase[1:]}"


def _foto_cartera(conn: sqlite3.Connection, importables: list[Bloque]) -> dict[tuple[int, int], tuple[dict, list]]:
    """La cartera al cierre de cada mes cerrado desde el mes del primer dia que se importa: [(fecha, valor)] de los
    creditos sin pagar el ultimo dia del mes. Para comparar antes y despues de importar (la red de seguridad de commit)."""
    if not importables:
        return {}
    foto = {}
    for f in periodos.cerrados_desde(conn, min(b.fecha for b in importables)):
        foto[_par(f)] = (f, _cartera_al_corte(conn, _fin_de_mes(*_par(f))))
    return foto


def _cartera_al_corte(conn: sqlite3.Connection, corte: str) -> list[tuple]:
    """(fecha, saldo) de cada credito sin pagar al final del dia `corte`: lo que debia ese dia (abonos.saldo_al)."""
    return [tuple(r) for r in conn.execute(
        f"""SELECT m.fecha, {abonos.saldo_al(':corte')} AS saldo FROM movimientos m
            WHERE m.es_credito = 1 AND m.anulado = 0 AND m.fecha <= :corte
              AND (m.cobrado_en IS NULL OR m.cobrado_en > :corte)
            ORDER BY m.fecha, saldo""", {"corte": corte})]


def _verificar_cartera(conn: sqlite3.Connection, foto: dict) -> None:
    """periodos.CierrePosterior (423; commit no guarda nada) si la cartera al cierre de algun mes cerrado de la foto ya
    no es la misma."""
    cambiados = [fila for am, (fila, antes) in sorted(foto.items())
                 if _cartera_al_corte(conn, _fin_de_mes(*am)) != antes]
    if cambiados:
        raise periodos.CierrePosterior(cambiados, periodos.frase_cartera_al_cierre(cambiados,
                                                                                    "Para importar este archivo"))


# ---------------------------------------------------------------------------
# Cuentas y sumas
# ---------------------------------------------------------------------------


def _resolver_cuentas(conn: sqlite3.Connection, opciones: dict) -> tuple[dict[str, dict | None], list[str]]:
    """Cuenta real (id, nombre) para cada cuenta logica, y las que el usuario eligio mal."""
    filas = [dict(r) for r in conn.execute("SELECT id, nombre, clave FROM cuentas")]
    por_id = {r["id"]: r for r in filas}
    por_clave = {r["clave"]: r for r in filas if r["clave"]}
    elegidas = opciones.get("cuentas") or {}
    if not isinstance(elegidas, dict):
        elegidas = {}

    def buscar(v):
        if isinstance(v, bool):
            return None
        if isinstance(v, int) or (isinstance(v, str) and v.strip().isdigit()):
            return por_id.get(int(v))
        return por_clave.get(str(v).strip())

    res: dict[str, dict | None] = {}
    invalidas: list[str] = []
    for logica in ("efectivo", "nequi1", "nequi2", "bancos", "nequi_gastos"):
        v = elegidas.get(logica)
        if v not in (None, ""):
            res[logica] = buscar(v)
            if res[logica] is None:
                invalidas.append(logica)
        elif logica == "nequi_gastos":
            res[logica] = res.get("nequi1")
        else:
            res[logica] = por_clave.get(CUENTA_POR_DEFECTO[logica])
    return {k: ({"id": v["id"], "nombre": v["nombre"]} if v else None) for k, v in res.items()}, invalidas


def _cuentas_faltantes(cuentas: dict, movimientos) -> list[str]:
    usadas = set()
    for m in movimientos:
        if m.cuenta and not m.es_credito:
            usadas.add(m.cuenta)
        if m.cuenta_destino:
            usadas.add(m.cuenta_destino)
    return sorted(c for c in usadas if not cuentas.get(c))


def _mensaje_cuentas(faltan: list[str], invalidas: list[str]) -> str:
    partes = []
    if invalidas:
        partes.append("La cuenta elegida para " + ", ".join(f"«{CUENTAS_LOGICAS.get(c, c)}»" for c in invalidas)
                      + " no existe.")
    if faltan:
        partes.append("No hay una cuenta para " + ", ".join(f"«{CUENTAS_LOGICAS.get(c, c)}»" for c in faltan)
                      + ": elíjala en las opciones de importación o créela en Configuración.")
    return " ".join(partes)


def _detector_de_entregas(cat: Categorizador):
    """m -> True si es una entrega a la propietaria (categoría «propietaria», fija o por las reglas, como al guardar).
    Las entregas siguen dentro de «egresos»; se cuentan aparte porque no son gastos (glosario)."""
    id_prop = cat.id_por_clave("propietaria")
    cache: dict[tuple, bool] = {}

    def es_entrega(m: MovImport) -> bool:
        if m.tipo != "egreso" or id_prop is None:
            return False
        if m.categoria:
            return m.categoria == "propietaria"
        clave = (m.texto_reglas, m.categoria_defecto)
        if clave not in cache:
            cache[clave] = cat.categoria_para(m.texto_reglas, m.tipo, m.categoria_defecto) == id_prop
        return cache[clave]
    return es_entrega


def _sumas(movs, es_entrega=None) -> dict:
    s = {"n_movimientos": 0, "ingresos": 0, "egresos": 0, "entregas": 0, "creditos": 0, "por_cuenta": {}}
    for m in movs:
        s["n_movimientos"] += 1
        if m.tipo == "ingreso" and m.es_credito:
            s["creditos"] += m.valor
            continue
        if m.tipo == "ingreso":
            s["ingresos"] += m.valor
        elif m.tipo == "egreso":
            s["egresos"] += m.valor
            if es_entrega and es_entrega(m):
                s["entregas"] += m.valor
        if m.cuenta:
            pc = s["por_cuenta"].setdefault(m.cuenta, {"ingresos": 0, "egresos": 0})
            pc["ingresos" if m.tipo == "ingreso" else "egresos"] += m.valor
    return s


def _avisos_rangos(dias: list[DiaImport]) -> list[str]:
    """Un aviso por columna para las sumas de la plantilla que no abarcan todas las filas (no son errores de datos)."""
    grupos: dict[str, dict] = {}
    for d in dias:
        for etiqueta, _celda, formula in d.rangos:
            g = grupos.setdefault(etiqueta, {"hojas": [], "formulas": []})
            if d.hoja not in g["hojas"]:
                g["hojas"].append(d.hoja)
            if formula not in g["formulas"]:
                g["formulas"].append(formula)
    avisos = []
    for etiqueta, g in grupos.items():
        n = len(g["hojas"])
        avisos.append(f"En {_n(n, 'hoja', 'hojas')} la suma de {etiqueta} de Excel ({_enumerar(g['formulas'], 3)}) no "
                      f"abarca todas las filas ({_enumerar([f'«{h}»' for h in g['hojas']], 3)}). Es un detalle de la "
                      "plantilla, no de los datos: se importan todas las filas.")
    return avisos


def _cambio_de_dia(fecha: str, antes: int, ahora: int) -> str:
    """«29-10-2024 pasó de 79 a 76 movimientos» o, si tiene los mismos, «27-11-2024 con cambios en sus 45 movimientos»
    (sin comas adentro: el detalle se enumera con comas)."""
    if antes != ahora:
        return f"{fecha} pasó de {antes} a {_n(ahora, 'movimiento', 'movimientos')}"
    if antes == 1:
        return f"{fecha} con cambios en su movimiento"
    return f"{fecha} con cambios en sus {antes} movimientos"


def _aviso_cambiados(lista: list[tuple[str, int, int]], mismo_archivo: bool) -> str:
    n = len(lista)
    detalle = _enumerar([_cambio_de_dia(f, a, b) for f, a, b in lista], 5)
    if mismo_archivo:
        return (f"{_n(n, 'día se lee', 'días se leen')} distinto que cuando se importó ({detalle}), aunque el "
                "archivo es el mismo: el programa ahora lee mejor algunas filas. No se tocó; para corregirlo, importe "
                "de nuevo con «Reemplazar los días que cambiaron».")
    if n == 1:
        return (f"1 día cambió en el libro desde que se importó ({detalle}); no se tocó. Para traer la versión nueva, "
                "importe de nuevo con «Reemplazar los días que cambiaron».")
    return (f"{n} días cambiaron en el libro desde que se importaron ({detalle}); no se tocaron. Para traer la versión "
            "nueva, importe de nuevo con «Reemplazar los días que cambiaron».")


def _aviso_version_vieja(fechas: list[str], nuevas: set, modificado) -> str:
    """Dias que ya vinieron de un libro guardado despues que este archivo: se dejan como estan (no se reemplazan)."""
    guardadas = sorted(nuevas)
    cuando = (f"guardada el {_dma(guardadas[0])}" if len(guardadas) == 1
              else f"guardadas entre el {_dma(guardadas[0])} y el {_dma(guardadas[-1])}")
    propia = f" (guardado el {_dma(modificado)})" if modificado else ""
    if len(fechas) == 1:
        cuerpo = f"1 día ya se había importado de una versión más nueva ({cuando}) y se dejó como estaba"
    else:
        cuerpo = (f"{len(fechas)} días ya se habían importado de una versión más nueva ({cuando}) y se dejaron como "
                  "estaban")
    return f"Este archivo es una versión anterior del libro{propia}: {cuerpo} ({_enumerar(fechas)})."


# ---------------------------------------------------------------------------
# Vista previa
# ---------------------------------------------------------------------------


def _totales_vacios() -> dict:
    # dias: partes (fecha, fuente) que entran; dias_distintos: fechas distintas (el libro del mes trae el mismo dia en
    # la hoja del dia, en control bancos y en el resumen: la pantalla dice cuantos dias son)
    return {"dias": 0, "dias_distintos": 0, "movimientos": 0, "ingresos": 0, "egresos": 0, "entregas": 0, "creditos": 0,
            "dias_encontrados": 0, "dias_duplicados": 0, "dias_cambiados": 0, "dias_protegidos": 0,
            "dias_version_vieja": 0, "dias_revisar": 0, "dias_sin_fecha": 0, "dias_excluidos": 0, "dias_mes_cerrado": 0,
            "dias_cartera_cerrada": 0, "pagos_de_credito": 0, "desde": None, "hasta": None}


def preview(conn: sqlite3.Connection, path, opciones: dict | None = None) -> dict:
    """Lo que se importaria, dia por dia, sin guardar nada."""
    opciones = dict(opciones or {})
    p = Path(path)
    modo = _modo(opciones)
    plantilla, res = _leer(p, opciones)
    sha = sha256_archivo(p)
    previa = _importacion_vigente(conn, sha, plantilla)
    salida = {
        "archivo": opciones.get("nombre_archivo") or p.name,
        "sha256": sha,
        "plantilla": plantilla,
        "ya_importado": previa is not None,
        "importacion_previa": previa,
        "modo_duplicados": modo,
        "libro_modificado": _iso(res.modificado),
        "advertencias": list(res.advertencias),
        "dias": [],
        "guias_plataforma": len(res.guias),
        "duplicados_guia": 0,
        "descartadas": [],
        "cuentas_faltantes": [],
        "totales": _totales_vacios(),
    }
    if plantilla == "reporte_plataforma":
        ya = plataforma.existentes(conn, res.guias)
        fechas = sorted(g["fecha"] for g in res.guias if g.get("fecha"))
        salida.update(guias_nuevas=len(res.guias) - len(ya), guias_existentes=len(ya),
                      valor_guias=sum(g.get("valor") or 0 for g in res.guias),
                      guias_desde=fechas[0] if fechas else None, guias_hasta=fechas[-1] if fechas else None,
                      # las primeras guías, para reconocer el reporte antes de traerlo
                      muestra=[{"guia": g["guia"], "fecha": g.get("fecha"), "destino": g.get("destino"),
                                "remitente": g.get("remitente"), "destinatario": g.get("destinatario"),
                                "valor": g.get("valor"), "nueva": g["guia"] not in ya}
                               for g in res.guias[:MUESTRA_GUIAS]])
        return salida

    plan = _planificar(conn, res, opciones, modo, sha)
    salida["advertencias"].extend(plan.advertencias)
    cuentas, invalidas = _resolver_cuentas(conn, opciones)
    salida["cuentas"] = cuentas
    importables = sorted((b for b in plan.bloques if b.importar), key=lambda b: (b.fecha, b.fuente))
    faltan = _cuentas_faltantes(cuentas, [m for b in importables for m in b.movimientos])
    # Cuentas logicas sin una cuenta real: con alguna, «Importar» no se puede (commit lo rechaza)
    salida["cuentas_faltantes"] = sorted(set(faltan) | set(invalidas))
    if faltan or invalidas:
        salida["advertencias"].insert(0, _mensaje_cuentas(faltan, invalidas))

    # Simulacion de lo que hara commit con las guias, en el mismo orden (por fecha)
    ignorar = {f["id"] for b in importables if b.viejos for f in b.viejos}
    guias = {m.guia for b in importables for m in b.movimientos if m.tipo == "ingreso" and m.guia}
    control = ControlGuias(conn, guias, ignorar, _lista(opciones.get("incluir_filas")))
    creditos = ControlCreditos(conn, guias, ignorar)
    descartada: set[int] = set()
    pago: set[int] = set()
    avisos_valor: list[str] = []
    for b in importables:
        f_iso = b.fecha.isoformat()
        pareja, ids_viejos, externos = {}, set(), {}
        if b.viejos:
            ids_viejos = {f["id"] for f in b.viejos}
            pareja = _emparejar(b.viejos, b.movimientos)
            externos = _externos(conn, list(ids_viejos))
        for d in b.dias:
            for m in d.movimientos:
                donde = control.donde(b, m)
                if donde:
                    descartada.add(id(m))
                    if len(salida["descartadas"]) < MAX_DESCARTADAS:
                        salida["descartadas"].append({"guia": m.guia, "valor": m.valor, "ref": m.ref, "hoja": d.hoja,
                                                      "fecha": f_iso, "credito": m.es_credito, "donde": donde})
                    continue
                control.anotar(b, d, m)
                if _fijo(pareja.get(id(m)), ids_viejos, externos):
                    continue
                dec = creditos.decidir(m, f_iso)
                if dec.reclasificar:
                    pago.add(id(m))
                if dec.aviso:
                    avisos_valor.append(dec.aviso)
                creditos.registrar(m, f_iso, dec, None, None)

    tot = salida["totales"]
    es_entrega = _detector_de_entregas(Categorizador(conn))
    conteo_fechas = {"exacta": 0, "inferida": 0, "corregida": 0, "desconocida": 0}
    cambiados: list[tuple[str, int, int]] = []
    cambiados_mismo = True
    de_version_vieja: list[str] = []
    nuevas: set = set()
    meses_cerrados: set[tuple[int, int]] = set()
    fechas_cartera: list[str] = []
    meses_cartera: dict[tuple[int, int], dict] = {}
    fechas_que_entran: set[str] = set()
    for d in plan.dias:
        b = plan.bloque_de.get(id(d))
        excluido = d.clave in plan.excluidos
        s = _sumas(d.movimientos, es_entrega)
        conteo_fechas[d.confianza if d.fecha else "desconocida"] += 1
        importa = bool(b and b.importar)
        dup = [m for m in d.movimientos if id(m) in descartada] if importa else []
        pagos_d = sum(1 for m in d.movimientos if id(m) in pago) if importa else 0
        revisar = bool(d.revisar) or bool(b and b.revisar)
        motivo = (b.motivo if b else None) or d.revisar
        salida["dias"].append({
            "clave": d.clave, "hoja": d.hoja, "fuente": d.fuente,
            "fecha": d.fecha.isoformat() if d.fecha else None, "fecha_texto": d.fecha_texto,
            "confianza": d.confianza if d.fecha else "desconocida",
            "estado": b.estado if b else "nuevo",
            "importar": importa,
            "excluido": excluido,
            "incluido": d.clave in plan.incluir,
            "revisar": revisar,
            "protegido": bool(b and b.protegido),
            "version_vieja": bool(b and b.version_nueva),
            "motivo": motivo,
            "trabajo": list(b.trabajo) if b else [],
            "antes": b.antes if b else None,
            "mes_cerrado": bool(b and b.mes_cerrado),
            "cartera_cerrada": _cartera_cerrada_dia(b),
            "n_movimientos": s["n_movimientos"], "ingresos": s["ingresos"], "egresos": s["egresos"],
            "entregas": s["entregas"], "creditos": s["creditos"], "por_cuenta": s["por_cuenta"],
            "duplicados_guia": len(dup),
            "pagos_de_credito": pagos_d,
            "advertencias": list(d.advertencias),
        })
        tot["dias_encontrados"] += 1
        if excluido:
            tot["dias_excluidos"] += 1
        elif d.fecha is None:
            tot["dias_sin_fecha"] += 1
        elif b is None:
            if d.revisar:
                tot["dias_revisar"] += 1
        elif b.mes_cerrado:
            tot["dias_mes_cerrado"] += 1
            meses_cerrados.add((b.fecha.year, b.fecha.month))
        elif b.cartera_cerrada:
            tot["dias_cartera_cerrada"] += 1
            fechas_cartera.append(b.fecha.isoformat())
            meses_cartera.update((_par(f), f) for f in b.cartera_cerrada)
        elif not b.importar:
            if b.estado == "duplicado":
                tot["dias_duplicados"] += 1
            elif b.estado == "diferente" and b.version_nueva:
                tot["dias_version_vieja"] += 1
                de_version_vieja.append(_dma(b.fecha))
                nuevas.add(b.version_nueva)
            elif b.estado == "diferente":
                tot["dias_cambiados"] += 1
                if b.protegido:
                    tot["dias_protegidos"] += 1
                cambiados.append((_dma(b.fecha), b.antes["n_movimientos"] if b.antes else 0, len(b.movimientos)))
                cambiados_mismo = cambiados_mismo and b.mismo_archivo
            elif b.revisar:
                tot["dias_revisar"] += 1
        if importa:
            ids_dup = {id(m) for m in dup}
            s2 = _sumas([m for m in d.movimientos if id(m) not in ids_dup], es_entrega)
            tot["dias"] += 1
            tot["movimientos"] += s2["n_movimientos"]
            tot["ingresos"] += s2["ingresos"]
            tot["egresos"] += s2["egresos"]
            tot["entregas"] += s2["entregas"]
            tot["creditos"] += s2["creditos"]
            tot["pagos_de_credito"] += pagos_d
            salida["duplicados_guia"] += len(dup)
            f_iso = d.fecha.isoformat()
            fechas_que_entran.add(f_iso)
            tot["desde"] = min(tot["desde"] or f_iso, f_iso)
            tot["hasta"] = max(tot["hasta"] or f_iso, f_iso)
    tot["dias_distintos"] = len(fechas_que_entran)
    tot["fechas"] = conteo_fechas
    if de_version_vieja:
        salida["advertencias"].append(_aviso_version_vieja(de_version_vieja, nuevas, res.modificado))
    if cambiados:
        salida["advertencias"].append(_aviso_cambiados(cambiados, cambiados_mismo))
    if tot["pagos_de_credito"]:
        salida["advertencias"].append(
            f"{_n(tot['pagos_de_credito'], 'venta tiene', 'ventas tienen')} la guía y el valor de un crédito anterior "
            "que estaba sin cobrar: se importan como pago de un crédito, no como venta nueva.")
    if salida["duplicados_guia"]:
        salida["advertencias"].append(
            f"{_n(salida['duplicados_guia'], 'venta tiene', 'ventas tienen')} una guía que ya está registrada con el "
            "mismo valor (en el programa o en otra hoja de este archivo); no se importarán de nuevo. Puede traer una "
            "a mano desde la lista de descartadas.")
    salida["advertencias"].extend(avisos_valor)
    salida["advertencias"].extend(_avisos_rangos([d for b in importables for d in b.dias]))
    # Los avisos de los meses cerrados van primero en la lista (el del mes cerrado, luego el de la cartera al cierre de
    # uno posterior) y, además, aparte: la pantalla los muestra a la vista, con el candado
    salida["aviso_cartera_cerrada"] = None
    if tot["dias_cartera_cerrada"]:
        salida["aviso_cartera_cerrada"] = _aviso_cartera_cerrada(
            fechas_cartera, [meses_cartera[k] for k in sorted(meses_cartera)], futuro=True)
        salida["advertencias"].insert(0, salida["aviso_cartera_cerrada"])
    salida["aviso_mes_cerrado"] = None
    if tot["dias_mes_cerrado"]:
        salida["aviso_mes_cerrado"] = periodos.aviso_dias_omitidos(tot["dias_mes_cerrado"], meses_cerrados, futuro=True)
        salida["advertencias"].insert(0, salida["aviso_mes_cerrado"])
    return salida


# ---------------------------------------------------------------------------
# Importar
# ---------------------------------------------------------------------------


def _borrar_movimientos(conn: sqlite3.Connection, ids: list[int]) -> dict:
    """Borra movimientos importados. Devuelve lo que se solto al borrarlos, para volverlo a unir o revisarlo:

    pagos: pagos de otros dias que pagaban creditos de estos movimientos (SER-12)
    categorias: {pago: categoria que tenia antes de «Depurar la cartera»} de esos pagos
    enlaces_credito: {credito: fila de cartera_enlaces} de los creditos borrados
    creditos_externos: {credito de otro dia: (pago borrado, fecha en que se cobro)}
    enlaces_pago: filas de cartera_enlaces de pagos borrados con creditos de otros dias
    partes_pago: {pago borrado: [(credito de otro dia, parte)]}: lo que le daba (abonos incluidos; se quita con
        abonos.quitar_pago y la guia vuelve a deber eso)
    partes_credito: {credito borrado: [fila de pagos_creditos de un pago de otro dia]}
    """
    info = {"pagos": set(), "categorias": {}, "enlaces_credito": {}, "creditos_externos": {}, "enlaces_pago": [],
            "partes_pago": {}, "partes_credito": {}}
    if not ids:
        return info
    conjunto = set(ids)
    enlaces = _tiene_tabla(conn, "cartera_enlaces")
    for parte in _partes(list(ids)):
        marcas = ",".join("?" * len(parte))
        for r in conn.execute(f"""SELECT DISTINCT pagado_con_id FROM movimientos
                                  WHERE id IN ({marcas}) AND pagado_con_id IS NOT NULL""", parte):
            if r[0] not in conjunto:
                info["pagos"].add(r[0])
        if enlaces:
            for r in conn.execute(f"SELECT * FROM cartera_enlaces WHERE credito_id IN ({marcas})", parte):
                if r["pago_id"] not in conjunto:
                    info["categorias"].setdefault(r["pago_id"], r["categoria_antes"])
                    info["enlaces_credito"][r["credito_id"]] = dict(r)
            for r in conn.execute(f"SELECT * FROM cartera_enlaces WHERE pago_id IN ({marcas})", parte):
                if r["credito_id"] not in conjunto:
                    info["enlaces_pago"].append(dict(r))
        for r in conn.execute(f"SELECT id, pagado_con_id, cobrado_en FROM movimientos WHERE pagado_con_id IN ({marcas})",
                              parte):
            if r["id"] not in conjunto:
                info["creditos_externos"][r["id"]] = (r["pagado_con_id"], r["cobrado_en"])
        # Lo que estos pagos le dieron a cada guia (sus partes, abonos incluidos) se quita: cada guia vuelve a deber eso
        # y conserva sus otros abonos. Se guardan las partes que unen estos movimientos con los de otros dias, para
        # pasarlas a los movimientos nuevos (_traspasar)
        if _tiene_tabla(conn, "pagos_creditos"):
            for r in conn.execute(f"""SELECT pago_id, credito_id, valor, fecha, creado_por FROM pagos_creditos
                                      WHERE pago_id IN ({marcas}) OR credito_id IN ({marcas})
                                      ORDER BY fecha, pago_id""", parte + parte).fetchall():
                if r["pago_id"] in conjunto and r["credito_id"] not in conjunto:
                    info["partes_pago"].setdefault(r["pago_id"], []).append((r["credito_id"], r["valor"]))
                elif r["credito_id"] in conjunto and r["pago_id"] not in conjunto:
                    info["partes_credito"].setdefault(r["credito_id"], []).append(dict(r))
            for r in conn.execute(f"SELECT DISTINCT pago_id FROM pagos_creditos WHERE pago_id IN ({marcas})",
                                  parte).fetchall():
                abonos.quitar_pago(conn, r[0])
        # Los creditos cobrados con estos movimientos vuelven a quedar pendientes
        conn.execute(f"UPDATE movimientos SET pagado_con_id = NULL, cobrado_en = NULL WHERE pagado_con_id IN ({marcas})",
                     parte)
        # Las fotos o escaneos que el usuario adjunto no se pierden: quedan como soportes de ese dia
        conn.execute(f"""UPDATE adjuntos SET movimiento_id = NULL, fecha = COALESCE(fecha,
                             (SELECT m.fecha FROM movimientos m WHERE m.id = adjuntos.movimiento_id))
                         WHERE movimiento_id IN ({marcas})""", parte)
        conn.execute(f"DELETE FROM movimientos WHERE id IN ({marcas})", parte)
    return info


def _revisar_pagos(conn: sqlite3.Connection, pagos: set[int], categorias: dict[int, int | None], motivo: str,
                   usuario_id: int | None) -> dict:
    """SER-12: un pago registrado en Cartera que se quedo sin ninguno de sus creditos se anula (si no, el dinero
    contaria como un ingreso suelto); un ingreso que «Depurar la cartera» habia pasado a Recaudo recupera su categoria.
    Un pago de Cartera que conserva solo parte de sus creditos se avisa."""
    r = {"pagos_anulados": 0, "categorias_devueltas": 0, "avisos": []}
    for pid in sorted(set(pagos) | set(categorias)):
        p = conn.execute("SELECT * FROM movimientos WHERE id = ?", (pid,)).fetchone()
        if p is None or p["anulado"]:
            continue
        n, suma = conn.execute("SELECT COUNT(*), COALESCE(SUM(valor), 0) FROM movimientos WHERE pagado_con_id = ?",
                               (pid,)).fetchone()
        if n == 0 and p["origen"] == "cobro":
            periodos.verificar_mes_abierto(conn, p["fecha"])
            conn.execute("UPDATE movimientos SET anulado = 1, motivo_anulacion = ?, modificado_en = ? WHERE id = ?",
                         (motivo, ahora(), pid))
            bitacora(conn, usuario_id, "anular", "movimiento", pid, motivo)
            r["pagos_anulados"] += 1
        elif n == 0 and categorias.get(pid):
            periodos.verificar_mes_abierto(conn, p["fecha"])
            conn.execute("UPDATE movimientos SET categoria_id = ?, modificado_en = ? WHERE id = ?",
                         (categorias[pid], ahora(), pid))
            r["categorias_devueltas"] += 1
        elif n and p["origen"] == "cobro" and suma != p["valor"]:
            r["avisos"].append(f"El pago de Cartera del {_dma(p['fecha'])} ({pesos(p['valor'])}) quedó con créditos que "
                               f"suman {pesos(suma)}: revíselo en Cartera.")
    return r


def _emparejar(viejos: list[dict], nuevos: list[MovImport]) -> dict[int, dict]:
    """{id(movimiento nuevo): movimiento viejo equivalente}: la misma celda y valor, o la misma guia y valor."""
    por_ref: dict[tuple, list[MovImport]] = defaultdict(list)
    por_guia: dict[tuple, list[MovImport]] = defaultdict(list)
    for m in nuevos:
        por_ref[(m.ref, m.tipo, int(bool(m.es_credito)), m.valor)].append(m)
        if m.guia:
            por_guia[(m.guia, m.tipo, int(bool(m.es_credito)), m.valor)].append(m)
    pareja: dict[int, dict] = {}
    usados: set[int] = set()

    def tomar(lista: list[MovImport]) -> MovImport | None:
        for m in lista:
            if id(m) not in usados:
                return m
        return None

    pendientes = []
    for v in viejos:
        m = tomar(por_ref.get((v["ref_origen"], v["tipo"], int(v["es_credito"]), v["valor"]), []))
        if m is None:
            pendientes.append(v)
            continue
        usados.add(id(m))
        pareja[id(m)] = v
    for v in pendientes:
        m = tomar(por_guia.get((v["guia"], v["tipo"], int(v["es_credito"]), v["valor"]), [])) if v["guia"] else None
        if m is not None:
            usados.add(id(m))
            pareja[id(m)] = v
    return pareja


def _externos(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[tuple[int, str | None]]]:
    """{pago de estos movimientos: [(credito de otro dia que paga, fecha en que se cobro)]}."""
    conjunto = set(ids)
    externos: dict[int, list[tuple[int, str | None]]] = defaultdict(list)
    for parte in _partes(list(ids)):
        marcas = ",".join("?" * len(parte))
        for r in conn.execute(f"SELECT id, pagado_con_id, cobrado_en FROM movimientos WHERE pagado_con_id IN ({marcas})",
                              parte):
            if r["id"] not in conjunto:
                externos[r["pagado_con_id"]].append((r["id"], r["cobrado_en"]))
    return externos


def _fijo(viejo: dict | None, ids_viejos: set[int], externos: dict) -> bool:
    """El movimiento viejo ya quedo resuelto en el programa (anulado, cobrado, dado por pagado o pagando creditos de
    otros dias): su reemplazo hereda eso y no entra en los enlaces automaticos."""
    if not viejo:
        return False
    if viejo["anulado"]:
        return True
    if viejo["es_credito"] and viejo["pagado_con_id"] and viejo["pagado_con_id"] not in ids_viejos:
        return True
    if viejo["es_credito"] and not viejo["pagado_con_id"] and viejo["cobrado_en"]:
        return True
    return bool(externos.get(viejo["id"]))


@dataclass
class Traspaso:
    """Lo hecho en el programa con un dia que se reemplaza, para pasarlo a los movimientos nuevos."""
    viejos: list[dict]
    pareja: dict[int, dict]
    soportes: dict[int, list[int]]
    info: dict
    externos_por_pago: dict[int, list[tuple[int, str | None]]]

    @property
    def ids(self) -> set[int]:
        return {f["id"] for f in self.viejos}


def _pasar_partes_credito(conn: sqlite3.Connection, partes: list[dict] | None, credito_id: int) -> bool:
    """Las partes que pagos de otros dias le daban a un credito borrado pasan a su reemplazo, con su pago y su fecha.
    False si no habia o si ya no caben (el credito nuevo vale menos que lo abonado): entonces queda como antes."""
    if not partes:
        return False
    nuevo = conn.execute("SELECT valor FROM movimientos WHERE id = ?", (credito_id,)).fetchone()
    if nuevo is None or sum(p["valor"] for p in partes) > nuevo[0]:
        return False
    for p in partes:
        conn.execute("INSERT INTO pagos_creditos (pago_id, credito_id, valor, fecha, creado_por) VALUES (?, ?, ?, ?, ?)",
                     (p["pago_id"], credito_id, p["valor"], p["fecha"], p["creado_por"]))
    abonos.recalcular(conn, [credito_id])
    return True


def _traspasar(conn: sqlite3.Connection, viejo: dict, nuevo_id: int, m: MovImport, tr: Traspaso,
               cuenta: dict[str, int], usuario_id: int | None) -> None:
    ids_viejos = {f["id"] for f in tr.viejos}
    if viejo["anulado"]:
        conn.execute("UPDATE movimientos SET anulado = 1, motivo_anulacion = ? WHERE id = ?",
                     (viejo["motivo_anulacion"], nuevo_id))
        cuenta["anulados"] += 1
    else:
        if viejo.get("categoria_revisada"):
            conn.execute("UPDATE movimientos SET categoria_id = ?, categoria_revisada = 1 WHERE id = ?",
                         (viejo["categoria_id"], nuevo_id))
            cuenta["categorias"] += 1
        elif viejo.get("modificado_en") and not viejo["pagos_enlazados"]:
            conn.execute("""UPDATE movimientos SET descripcion = ?, tercero_id = COALESCE(?, tercero_id),
                                   destino = ?, destinatario = ?, comprobante = ?, modificado_en = ? WHERE id = ?""",
                         (viejo["descripcion"], viejo["tercero_id"], viejo["destino"], viejo["destinatario"],
                          viejo["comprobante"], viejo["modificado_en"], nuevo_id))
            cuenta["corregidos"] += 1
        if viejo["es_credito"] and m.es_credito:
            # Los abonos que pagos de otros dias le daban al credito viejo pasan al nuevo (recalcular lo deja pagado
            # o con su saldo, como estaba)
            pasadas = _pasar_partes_credito(conn, tr.info.get("partes_credito", {}).get(viejo["id"]), nuevo_id)
            if viejo["pagado_con_id"] and viejo["pagado_con_id"] not in ids_viejos:
                if not pasadas:
                    conn.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = ? WHERE id = ?",
                                 (viejo["pagado_con_id"], viejo["cobrado_en"], nuevo_id))
                enlace = tr.info["enlaces_credito"].get(viejo["id"])
                if enlace:
                    conn.execute("""INSERT OR REPLACE INTO cartera_enlaces(credito_id, pago_id, categoria_antes, lote,
                                                                         creado_por)
                                    VALUES (?, ?, ?, ?, ?)""",
                                 (nuevo_id, enlace["pago_id"], enlace["categoria_antes"], enlace["lote"],
                                  enlace.get("creado_por") or usuario_id))
                cuenta["cobrados"] += 1
            elif not viejo["pagado_con_id"] and viejo["cobrado_en"]:
                conn.execute("UPDATE movimientos SET cobrado_en = ?, saldado_lote = ? WHERE id = ?",
                             (viejo["cobrado_en"], viejo.get("saldado_lote"), nuevo_id))
                cuenta["saldados"] += 1
    soportes = tr.soportes.get(viejo["id"])
    if soportes:
        marcas = ",".join("?" * len(soportes))
        conn.execute(f"UPDATE adjuntos SET movimiento_id = ? WHERE id IN ({marcas})", [nuevo_id, *soportes])
        cuenta["soportes"] += len(soportes)
    externos = tr.externos_por_pago.get(viejo["id"])
    partes_pago = tr.info.get("partes_pago", {}).get(viejo["id"])
    if partes_pago and not viejo["anulado"] and not m.es_credito:
        # Lo que el pago viejo le daba a guias de otros dias (abonos incluidos) lo da el nuevo. Si ya no cabe, queda
        # como antes: los creditos que pagaba completos se vuelven a unir abajo
        try:
            abonos.aplicar(conn, nuevo_id, partes_pago, usuario_id)
        except ErrorValidacion:
            pass
    if externos and not viejo["anulado"] and not m.es_credito:
        for credito_id, cobrado_en in externos:
            conn.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = ? WHERE id = ? AND pagado_con_id IS NULL",
                         (nuevo_id, cobrado_en, credito_id))
        for enlace in tr.info["enlaces_pago"]:
            if enlace["pago_id"] == viejo["id"]:
                conn.execute("""INSERT OR REPLACE INTO cartera_enlaces(credito_id, pago_id, categoria_antes, lote,
                                                                     creado_por)
                                VALUES (?, ?, ?, ?, ?)""",
                             (enlace["credito_id"], nuevo_id, enlace["categoria_antes"], enlace["lote"],
                              enlace.get("creado_por") or usuario_id))
        cuenta["pagos_unidos"] += len(externos)


def _creditos_con_pago_posterior(conn: sqlite3.Connection, importacion_id: int) -> int:
    """Creditos de esta importacion que siguen pendientes y tienen una venta posterior de la misma guia y el mismo
    valor, de otra importacion o registrada a mano, que no paga ningun credito. Pasa cuando el pago se importo antes
    que su credito (un archivo mas nuevo primero, como en «Importar la lista»): el importador no cambia movimientos de
    otras importaciones; «Depurar la cartera» los propone marcados para unirlos."""
    return conn.execute(
        """SELECT COUNT(*) FROM movimientos c
           WHERE c.importacion_id = :i AND c.es_credito = 1 AND c.anulado = 0 AND c.cobrado_en IS NULL
             AND c.guia IS NOT NULL AND c.guia <> ''
             AND EXISTS (SELECT 1 FROM movimientos p
                         WHERE p.guia = c.guia AND p.valor = c.valor AND p.tipo = 'ingreso' AND p.es_credito = 0
                           AND p.anulado = 0 AND p.fecha > c.fecha
                           AND (p.importacion_id IS NULL OR p.importacion_id <> :i)
                           AND NOT EXISTS (SELECT 1 FROM movimientos x WHERE x.pagado_con_id = p.id))""",
        {"i": importacion_id}).fetchone()[0]


def _crear_cierre(conn: sqlite3.Connection, b: Bloque, importacion_id: int, usuario_id: int | None, archivo: str) -> bool:
    """Cierre del dia segun la planilla. Las entregas de efectivo durante el dia no son el conteo (IMP-05): el cierre
    queda sin conteo, salvo que la hoja diga FALTANTE o SOBRA, que si son la diferencia del cuadre."""
    fecha = b.fecha.isoformat()
    if conn.execute("SELECT 1 FROM cierres WHERE fecha = ?", (fecha,)).fetchone():
        return False
    esperado = sum(d.info.get("efectivo_esperado", 0) for d in b.dias)
    diferencias = [d.info["diferencia_cuadre"] for d in b.dias if "diferencia_cuadre" in d.info]
    diferencia = sum(diferencias) if diferencias else None
    contado = esperado + diferencia if diferencia is not None else None
    notas = [n for d in b.dias for n in d.info.get("notas_cuadre", [])]
    obs = f"Importado de Excel: {archivo} (hoja {b.hoja})"
    if notas:
        obs += ". Según la planilla: " + "; ".join(notas)
    conn.execute(
        """INSERT INTO cierres(fecha, base_inicial, efectivo_contado, efectivo_esperado, diferencia, entrega_cierre,
                               observaciones, cerrado, cerrado_por, cerrado_en, importacion_id)
           VALUES (?, 0, ?, ?, ?, 0, ?, 1, ?, ?, ?)""",
        (fecha, contado, esperado, diferencia, obs[:1000], usuario_id, ahora(), importacion_id))
    return True


def _soportes_de(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[int]]:
    soportes: dict[int, list[int]] = defaultdict(list)
    for parte in _partes(ids):
        marcas = ",".join("?" * len(parte))
        for r in conn.execute(f"""SELECT id, movimiento_id FROM adjuntos
                                  WHERE movimiento_id IN ({marcas}) AND borrado_en IS NULL""", parte):
            soportes[r["movimiento_id"]].append(r["id"])
    return soportes


def _importar_libro(conn: sqlite3.Connection, importacion_id: int, plantilla: str, res: LibroImport, opciones: dict,
                    modo: str, usuario_id: int | None, archivo: str, sha: str) -> dict:
    plan = _planificar(conn, res, opciones, modo, sha)
    cuentas, invalidas = _resolver_cuentas(conn, opciones)
    importables = sorted((b for b in plan.bloques if b.importar), key=lambda b: (b.fecha, b.fuente))
    faltan = _cuentas_faltantes(cuentas, [m for b in importables for m in b.movimientos])
    if faltan or invalidas:
        raise ErrorValidacion(_mensaje_cuentas(faltan, invalidas))
    avisos = list(res.advertencias) + plan.advertencias
    # La cartera al cierre de los meses cerrados despues, para comprobar al final que no cambio (R2-13)
    cartera_antes = _foto_cartera(conn, importables)

    # 1. Dias que se reemplazan: se guarda lo hecho en el programa y se borran
    reemplazados = movs_reemplazados = 0
    pagos_afectados: set[int] = set()
    categorias_antes: dict[int, int | None] = {}
    reservados: set[int] = set()
    traspasos: dict[int, Traspaso] = {}
    cierres_conservados: list[str] = []
    for b in importables:
        if not b.previo:
            continue
        viejos = b.viejos if b.viejos is not None else []
        ids = [f["id"] for f in viejos]
        soportes = _soportes_de(conn, ids)
        info = _borrar_movimientos(conn, ids)
        conn.execute("DELETE FROM dias_importados WHERE fecha = ? AND fuente = ?", (b.previo["fecha"], b.previo["fuente"]))
        if b.previo["fuente"] == caja_diaria.FUENTE:
            # el cierre que se reabrio o se volvio a hacer en Caja se conserva (y entonces no se crea otro)
            cierres_conservados += _quitar_cierres(conn, "fecha = ? AND importacion_id = ?",
                                                   (b.previo["fecha"], b.previo["importacion_id"]))[1]
            if _cierre_rehecho(conn, b.previo["fecha"], b.previo["importacion_id"]):
                cierres_conservados.append(b.previo["fecha"])
        pagos_afectados |= info["pagos"]
        for pid, cat in info["categorias"].items():
            categorias_antes.setdefault(pid, cat)
        externos: dict[int, list] = defaultdict(list)
        for credito_id, (pago_id, cobrado_en) in info["creditos_externos"].items():
            externos[pago_id].append((credito_id, cobrado_en))
            reservados.add(credito_id)
        traspasos[id(b)] = Traspaso(viejos, _emparejar(viejos, b.movimientos), soportes, info, externos)
        movs_reemplazados += len(ids)
        reemplazados += 1

    # 2. Insertar, dia por dia en orden de fecha
    cat = Categorizador(conn)
    id_recaudo = cat.id_por_clave("recaudo")
    id_propietaria = cat.id_por_clave("propietaria")
    cache_terceros: dict = {}
    guias = {m.guia for b in importables for m in b.movimientos if m.tipo == "ingreso" and m.guia}
    control = ControlGuias(conn, guias, set(), _lista(opciones.get("incluir_filas")))
    creditos = ControlCreditos(conn, guias, reservados)
    traspasado = {"anulados": 0, "cobrados": 0, "saldados": 0, "pagos_unidos": 0, "categorias": 0, "corregidos": 0,
                  "soportes": 0, "sin_pareja": 0}
    r = {"dias_importados": 0, "dias_distintos": 0, "movimientos": 0, "ingresos": 0, "egresos": 0, "entregas": 0,
         "creditos": 0, "n_creditos": 0, "duplicados_guia": 0, "creditos_enlazados": 0, "pagos_de_credito": 0,
         "cierres": 0, "dias_reemplazados": reemplazados, "movimientos_reemplazados": movs_reemplazados,
         "movidos_conservados": 0, "desde": None, "hasta": None}
    fechas_importadas: set[str] = set()
    descartadas: list[dict] = []
    avisos_valor: list[str] = []
    for b in importables:
        fecha = b.fecha.isoformat()
        tr = traspasos.get(id(b))
        for d in b.dias:
            for m in d.movimientos:
                if b.previo and b.movidos.get((m.ref, m.valor)):
                    # la persona lo paso a otro dia: se queda alla y no entra otra vez en este
                    b.movidos[(m.ref, m.valor)] -= 1
                    r["movidos_conservados"] += 1
                    continue
                donde = control.donde(b, m)
                if donde:
                    r["duplicados_guia"] += 1
                    if len(descartadas) < MAX_DESCARTADAS:
                        descartadas.append({"guia": m.guia, "valor": m.valor, "ref": m.ref, "hoja": d.hoja,
                                            "fecha": fecha, "credito": m.es_credito, "donde": donde})
                    continue
                control.anotar(b, d, m)
                viejo = tr.pareja.get(id(m)) if tr else None
                # Lo anulado o ya unido en el programa no participa en los enlaces automaticos
                fijo = _fijo(viejo, tr.ids, tr.externos_por_pago) if tr else False
                dec = Decision() if fijo else creditos.decidir(m, fecha)
                if dec.aviso:
                    avisos_valor.append(dec.aviso)
                if dec.reclasificar:
                    categoria_id = id_recaudo
                elif m.categoria:
                    categoria_id = cat.id_por_clave(m.categoria)
                else:
                    categoria_id = cat.categoria_para(m.texto_reglas, m.tipo, m.categoria_defecto)
                tercero_id = (terceros_srv.obtener_o_crear(conn, m.tercero, "cliente", cache_terceros)
                              if m.tercero and not dec.reclasificar else None)
                if dec.credito and dec.credito.get("tercero_id") and (dec.reclasificar or tercero_id is None):
                    tercero_id = dec.credito["tercero_id"]
                mov_id = mv.crear(
                    conn, creado_por=usuario_id, origen="importacion", importacion_id=importacion_id,
                    ref_origen=m.ref, registrar_bitacora=False,
                    fecha=fecha, tipo=m.tipo, valor=m.valor,
                    cuenta_id=None if m.es_credito else cuentas[m.cuenta]["id"],
                    cuenta_destino_id=cuentas[m.cuenta_destino]["id"] if m.cuenta_destino else None,
                    categoria_id=categoria_id, es_credito=m.es_credito, guia=m.guia, orden=m.orden,
                    comprobante=m.comprobante, tercero_id=tercero_id, destino=m.destino,
                    destinatario=m.destinatario, descripcion=m.descripcion,
                )
                if dec.credito:
                    conn.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = ? WHERE id = ?",
                                 (mov_id, fecha, dec.credito["id"]))
                    r["creditos_enlazados"] += 1
                    r["pagos_de_credito"] += int(dec.reclasificar)
                elif dec.pago:
                    conn.execute("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = ? WHERE id = ?",
                                 (dec.pago["id"], dec.pago["fecha"], mov_id))
                    r["creditos_enlazados"] += 1
                if not fijo:
                    creditos.registrar(m, fecha, dec, mov_id, tercero_id)
                if viejo:
                    _traspasar(conn, viejo, mov_id, m, tr, traspasado, usuario_id)
                r["movimientos"] += 1
                if m.es_credito:
                    r["creditos"] += m.valor
                    r["n_creditos"] += 1
                elif m.tipo == "ingreso":
                    r["ingresos"] += m.valor
                elif m.tipo == "egreso":
                    r["egresos"] += m.valor
                    if id_propietaria is not None and categoria_id == id_propietaria:
                        r["entregas"] += m.valor
        conn.execute("INSERT INTO dias_importados(fecha, fuente, huella, hoja, importacion_id) VALUES (?, ?, ?, ?, ?)",
                     (fecha, b.fuente, b.huella, b.hoja[:250], importacion_id))
        if b.fuente == caja_diaria.FUENTE and _crear_cierre(conn, b, importacion_id, usuario_id, archivo):
            r["cierres"] += 1
        r["dias_importados"] += 1
        fechas_importadas.add(fecha)
        r["dias_distintos"] = len(fechas_importadas)
        r["desde"] = min(r["desde"] or fecha, fecha)
        r["hasta"] = max(r["hasta"] or fecha, fecha)
        if tr:
            # Trabajo que no encontro su movimiento igual en el archivo nuevo
            con_trabajo = {v["id"] for v in tr.viejos if _cuenta_trabajo([v]) != _cuenta_trabajo([])}
            emparejados = {v["id"] for v in tr.pareja.values()}
            sueltos = con_trabajo - emparejados
            if sueltos:
                traspasado["sin_pareja"] += len(sueltos)
                avisos.append(f"{b.hoja}: {_n(len(sueltos), 'movimiento', 'movimientos')} con trabajo hecho en el "
                              "programa no tiene un movimiento igual en el archivo nuevo; ese trabajo no se pudo "
                              "pasar.")

    # 3. Pagos de Cartera que se quedaron sin sus creditos (SER-12)
    rev = _revisar_pagos(conn, pagos_afectados, categorias_antes,
                         f"Se reemplazaron días con «{archivo}»: los créditos que pagaba ya no están en el libro nuevo.",
                         usuario_id)
    r["pagos_anulados"] = rev["pagos_anulados"]
    r["categorias_devueltas"] = rev["categorias_devueltas"]
    avisos.extend(rev["avisos"])
    # La red de seguridad: si aun asi cambiara la cartera al cierre de un mes cerrado, no se guarda nada (423)
    _verificar_cartera(conn, cartera_antes)
    if rev["pagos_anulados"]:
        avisos.append(f"{_n(rev['pagos_anulados'], 'pago registrado en Cartera se anuló', 'pagos registrados en Cartera se anularon')}"
                      ": los créditos que pagaba ya no están en el libro nuevo.")
    r["trabajo_traspasado"] = traspasado
    r["cierres_conservados"] = len(cierres_conservados)
    if cierres_conservados:
        avisos.append(_aviso_cierres_conservados(cierres_conservados))
    # IMP-02 entre archivos: el pago que llego antes que su credito (otro archivo, otro orden) no se une solo
    r["creditos_por_unir"] = _creditos_con_pago_posterior(conn, importacion_id)

    # 4. Dias que no se importaron y por que
    omitidos = {"duplicados": 0, "cambiados": 0, "protegidos": 0, "version_vieja": 0, "revisar": 0, "sin_fecha": 0,
                "excluidos": 0, "vacios": 0, "mes_cerrado": 0, "cartera_cerrada": 0}
    meses_omitidos: set[tuple[int, int]] = set()
    fechas_cartera: list[str] = []
    meses_cartera: dict[tuple[int, int], dict] = {}
    cambiados: list[tuple[str, int, int]] = []
    cambiados_mismo = True
    de_version_vieja: list[str] = []
    nuevas: set = set()
    protegidos: list[str] = []
    copias: list[str] = []              # hojas copiadas en Excel (IMP-09)
    posteriores: list[str] = []         # hojas de despues del guardado del libro (IMP-06)
    llevados: list[str] = []            # dias que ya se llevaron en el programa (IMP-08)
    for d in plan.dias:
        b = plan.bloque_de.get(id(d))
        if d.clave in plan.excluidos:
            omitidos["excluidos"] += 1
        elif d.fecha is None:
            omitidos["sin_fecha"] += 1
            avisos.append(f"«{d.hoja}» no tiene fecha; no se importó.")
        elif not d.movimientos:
            omitidos["vacios"] += 1
        elif b is None:
            omitidos["revisar"] += 1
            copias.append(f"«{d.hoja}»")
        elif b.mes_cerrado:
            omitidos["mes_cerrado"] += 1
            meses_omitidos.add((b.fecha.year, b.fecha.month))
        elif b.cartera_cerrada:
            omitidos["cartera_cerrada"] += 1
            fechas_cartera.append(b.fecha.isoformat())
            meses_cartera.update((_par(f), f) for f in b.cartera_cerrada)
        elif b.importar:
            continue
        elif b.estado == "duplicado":
            omitidos["duplicados"] += 1
        elif b.estado == "diferente" and b.version_nueva:
            omitidos["version_vieja"] += 1
            de_version_vieja.append(_dma(b.fecha))
            nuevas.add(b.version_nueva)
        elif b.estado == "diferente" and modo == "reemplazar" and b.protegido:
            omitidos["protegidos"] += 1
            protegidos.append(_dma(b.fecha))
        elif b.estado == "diferente":
            omitidos["cambiados"] += 1
            cambiados.append((_dma(b.fecha), b.antes["n_movimientos"] if b.antes else 0, len(b.movimientos)))
            cambiados_mismo = cambiados_mismo and b.mismo_archivo
        else:
            omitidos["revisar"] += 1
            if "posterior" in b.razones:
                posteriores.append(f"«{d.hoja}»")
            else:
                llevados.append(_dma(b.fecha))
    if omitidos["mes_cerrado"]:
        avisos.append(periodos.aviso_dias_omitidos(omitidos["mes_cerrado"], meses_omitidos))
    if omitidos["cartera_cerrada"]:
        avisos.append(_aviso_cartera_cerrada(fechas_cartera, [meses_cartera[k] for k in sorted(meses_cartera)],
                                             futuro=False))
    if omitidos["duplicados"]:
        avisos.append(f"{_n(omitidos['duplicados'], 'día ya estaba importado igual y se omitió', 'días ya estaban importados iguales y se omitieron')}.")
    if de_version_vieja:
        avisos.append(_aviso_version_vieja(de_version_vieja, nuevas, res.modificado))
    if cambiados:
        avisos.append(_aviso_cambiados(cambiados, cambiados_mismo))
    if protegidos:
        uno = len(protegidos) == 1
        avisos.append(f"{_n(len(protegidos), 'día cambió', 'días cambiaron')} pero no se "
                      f"{'reemplazó porque tiene' if uno else 'reemplazaron porque tienen'} trabajo hecho en el "
                      f"programa ({_enumerar(protegidos)}). Revíse{'lo' if uno else 'los'} en la revisión día por día "
                      f"e inclúya{'lo' if uno else 'los'} si quiere reemplazar{'lo' if uno else 'los'}.")
    if posteriores:
        uno = len(posteriores) == 1
        avisos.append(f"{'La hoja' if uno else 'Las hojas'} {_enumerar(posteriores)} "
                      f"{'es de una fecha posterior' if uno else 'son de fechas posteriores'} a la última vez que se "
                      f"guardó el libro ({_dma(res.modificado)}) y no se {'importó' if uno else 'importaron'}: puede ser "
                      f"una hoja preparada de antemano o una fecha mal escrita. Si está bien, inclúya"
                      f"{'la' if uno else 'las'} en la revisión.")
    if llevados:
        uno = len(llevados) == 1
        avisos.append(f"{'El día' if uno else 'Los días'} {_enumerar(llevados)} ya se "
                      f"{'llevó' if uno else 'llevaron'} en el programa y no se {'importó' if uno else 'importaron'} "
                      f"para no registrar{'lo' if uno else 'los'} dos veces. Si lo del programa es otra cosa, inclúya"
                      f"{'lo' if uno else 'los'} en la revisión.")
    if copias:
        uno = len(copias) == 1
        avisos.append(f"{'La hoja' if uno else 'Las hojas'} {_enumerar(copias)} "
                      f"{'parece una copia' if uno else 'parecen copias'} de otra hoja y no se "
                      f"{'importó' if uno else 'importaron'}. Si es otro día, corrija la fecha e inclúya"
                      f"{'la' if uno else 'las'} en la revisión.")
    if r["duplicados_guia"]:
        avisos.append(f"{_n(r['duplicados_guia'], 'venta no se importó', 'ventas no se importaron')} porque su guía ya "
                      "estaba registrada con el mismo valor.")
    if r["pagos_de_credito"]:
        avisos.append(f"{_n(r['pagos_de_credito'], 'venta se importó', 'ventas se importaron')} como pago de un "
                      "crédito anterior (la misma guía y el mismo valor).")
    if r["creditos_por_unir"]:
        uno = r["creditos_por_unir"] == 1
        avisos.append(f"{_n(r['creditos_por_unir'], 'crédito de este archivo tiene', 'créditos de este archivo tienen')} "
                      f"una venta posterior de la misma guía y el mismo valor que ya estaba en el programa "
                      f"({'puede ser su pago, importado' if uno else 'pueden ser sus pagos, importados'} antes desde "
                      f"otro archivo). Revíse{'lo' if uno else 'los'} y úna{'lo' if uno else 'los'} en Cartera, "
                      "«Depurar la cartera».")
    avisos.extend(avisos_valor)
    avisos.extend(_avisos_rangos([d for b in importables for d in b.dias]))
    for d in plan.dias:
        b = plan.bloque_de.get(id(d))
        if b and b.importar:
            avisos.extend(f"{d.hoja}: {a}" for a in d.advertencias)
    if reemplazados:
        detalle_traspaso = ", ".join(f"{k} {v}" for k, v in traspasado.items() if v)
        # R2-07: con uno, en singular («1 día reemplazado (1 movimiento anterior borrado)»)
        movidos = _n(r["movidos_conservados"], "movimiento cambiado de día que se quedó en su día",
                     "movimientos cambiados de día que se quedaron en su día")
        bitacora(conn, usuario_id, "reemplazar_dias", "importacion", importacion_id,
                 f"{_n(reemplazados, 'día reemplazado', 'días reemplazados')} "
                 f"({_n(movs_reemplazados, 'movimiento anterior borrado', 'movimientos anteriores borrados')})"
                 + (f"; trabajo pasado a los nuevos: {detalle_traspaso}" if detalle_traspaso else "")
                 + (f"; {_n(rev['pagos_anulados'], 'pago de Cartera anulado', 'pagos de Cartera anulados')}"
                    if rev["pagos_anulados"] else "")
                 + (f"; cierres rehechos en Caja que se conservaron: {', '.join(cierres_conservados)}"
                    if cierres_conservados else "")
                 + (f"; {movidos}" if r["movidos_conservados"] else ""))
    r["dias_omitidos"] = sum(omitidos.values())
    r["omitidos"] = omitidos
    r["descartadas"] = descartadas
    r["advertencias"] = avisos
    return r


def commit(conn: sqlite3.Connection, path, opciones: dict | None = None, usuario_id: int | None = None) -> dict:
    """Importa el archivo en una sola transaccion. Devuelve el resumen (con importacion_id)."""
    opciones = dict(opciones or {})
    p = Path(path)
    modo = _modo(opciones)
    plantilla, res = _leer(p, opciones)
    sha = sha256_archivo(p)
    archivo = opciones.get("nombre_archivo") or p.name
    with conn:
        importacion_id = conn.execute(
            "INSERT INTO importaciones(archivo, sha256, plantilla, opciones, creado_por) VALUES (?, ?, ?, ?, ?)",
            (archivo, sha, plantilla, json.dumps(opciones, ensure_ascii=False, default=str), usuario_id),
        ).lastrowid
        if plantilla == "reporte_plataforma":
            g = plataforma.guardar(conn, res.guias, importacion_id)
            fechas = sorted(x["fecha"] for x in res.guias if x.get("fecha"))
            resumen = {"dias_importados": 0, "dias_distintos": 0, "dias_omitidos": 0, "movimientos": 0,
                       "guias_plataforma": len(res.guias),
                       "guias_nuevas": g["nuevas"], "guias_actualizadas": g["actualizadas"],
                       "guias_desde": fechas[0] if fechas else None, "guias_hasta": fechas[-1] if fechas else None,
                       "advertencias": list(res.advertencias)}
        else:
            resumen = _importar_libro(conn, importacion_id, plantilla, res, opciones, modo, usuario_id, archivo, sha)
            resumen["guias_plataforma"] = 0
        resumen.update({"importacion_id": importacion_id, "archivo": archivo, "plantilla": plantilla,
                        "modo_duplicados": modo, "libro_modificado": _iso(res.modificado)})
        guardado = dict(resumen)
        if len(guardado["advertencias"]) > MAX_ADVERTENCIAS_GUARDADAS:
            extra = len(guardado["advertencias"]) - MAX_ADVERTENCIAS_GUARDADAS
            guardado["advertencias"] = guardado["advertencias"][:MAX_ADVERTENCIAS_GUARDADAS] + [f"... y {extra} más."]
        conn.execute("UPDATE importaciones SET resumen = ? WHERE id = ?",
                     (json.dumps(guardado, ensure_ascii=False, default=str), importacion_id))
    return resumen


# ---------------------------------------------------------------------------
# Deshacer
# ---------------------------------------------------------------------------


def _pagos_que_se_anularian(conn: sqlite3.Connection, importacion_id: int) -> list[dict]:
    """Pagos registrados en Cartera cuyos creditos son todos de esta importacion (SER-12)."""
    return [dict(r) for r in conn.execute(
        """SELECT p.id, p.fecha, p.valor FROM movimientos p
           WHERE p.origen = 'cobro' AND p.anulado = 0
             AND EXISTS (SELECT 1 FROM movimientos c WHERE c.pagado_con_id = p.id AND c.importacion_id = :i)
             AND NOT EXISTS (SELECT 1 FROM movimientos c WHERE c.pagado_con_id = p.id
                               AND (c.importacion_id IS NULL OR c.importacion_id <> :i))
           ORDER BY p.fecha, p.id""", {"i": importacion_id})]


def _ventas_que_recuperan_categoria(conn: sqlite3.Connection, importacion_id: int) -> list[dict]:
    """Ventas de otros dias que «Depurar la cartera» paso a Recaudo para pagar solo creditos de esta importacion: al
    deshacerla vuelven a su categoria (SER-12)."""
    if not _tiene_tabla(conn, "cartera_enlaces"):
        return []
    return [dict(r) for r in conn.execute(
        """SELECT DISTINCT p.id, p.fecha, p.valor FROM cartera_enlaces e
           JOIN movimientos c ON c.id = e.credito_id AND c.importacion_id = :i
           JOIN movimientos p ON p.id = e.pago_id
           WHERE COALESCE(p.origen, '') <> 'cobro' AND p.anulado = 0 AND e.categoria_antes IS NOT NULL
             AND (p.importacion_id IS NULL OR p.importacion_id <> :i)
             AND NOT EXISTS (SELECT 1 FROM movimientos x WHERE x.pagado_con_id = p.id
                               AND (x.importacion_id IS NULL OR x.importacion_id <> :i))
           ORDER BY p.fecha, p.id""", {"i": importacion_id})]


def _fechas_propias(conn: sqlite3.Connection, importacion_id: int) -> list[str]:
    return [r[0] for r in conn.execute(
        """SELECT fecha FROM movimientos WHERE importacion_id = :i UNION SELECT fecha FROM cierres WHERE importacion_id = :i
           UNION SELECT fecha FROM dias_importados WHERE importacion_id = :i""", {"i": importacion_id})]


def cierres_de_la_cartera(conn: sqlite3.Connection, importacion_id: int) -> list[dict]:
    """QA1-administradora-02 (pedido PC-3): meses cerrados, DESPUÉS de los días de la importación, cuya cartera al cierre
    cambiaría al deshacerla: un crédito que trajo estaba pendiente al cierre de ese mes (desde su fecha hasta que se
    pagó), o un pago que trajo paga créditos de otros días, que volverían a quedar pendientes desde la fecha del pago.
    Filas de periodos.cerrados, en orden (periodos.cerrados_desde es la regla)."""
    todos = periodos.cerrados(conn)
    if not todos:
        return []
    meses: set[tuple[int, int]] = set()
    for fecha, cobrado in conn.execute("""SELECT fecha, cobrado_en FROM movimientos
                                          WHERE importacion_id = ? AND es_credito = 1 AND anulado = 0""",
                                       (importacion_id,)):
        meses.update((int(f["anio"]), int(f["mes"])) for f in periodos.cerrados_desde(None, fecha, cobrado, todos))
    for (fecha,) in conn.execute("""SELECT DISTINCT p.fecha FROM movimientos p
                                    JOIN movimientos c ON c.pagado_con_id = p.id
                                    WHERE p.importacion_id = :i AND p.anulado = 0
                                      AND (c.importacion_id IS NULL OR c.importacion_id <> :i)""",
                                 {"i": importacion_id}):
        meses.update((int(f["anio"]), int(f["mes"])) for f in periodos.cerrados_desde(None, fecha, None, todos))
    return [todos[k] for k in sorted(meses)]


def fechas_que_toca(conn: sqlite3.Connection, importacion_id: int) -> list[str]:
    """Fechas que «Deshacer» cambiaria: las de lo que trajo la importacion y las de los pagos de otros dias que se
    anularian o recuperarian su categoria. Si alguna es de un mes cerrado, no se puede deshacer (423)."""
    otros = _pagos_que_se_anularian(conn, importacion_id) + _ventas_que_recuperan_categoria(conn, importacion_id)
    return sorted(set(_fechas_propias(conn, importacion_id)) | {str(p["fecha"])[:10] for p in otros})


def _por_que_mes_cerrado(anular: list[dict], categoria: list[dict], mes: tuple[int, int]) -> str:
    """«Deshacerla anularía 1 pago registrado en Cartera el 15/11/2024. » cuando el mes cerrado no es de los dias que
    trajo la importacion sino de un pago de otro dia. Va en el dialogo de «Deshacer», junto a fechas de la pantalla:
    dd/mm/aaaa (los avisos del libro usan dd-mm-aaaa, como los nombres de las hojas)."""
    def fechas(lista):
        dias = [_dma(f).replace("-", "/") for f in sorted({str(p["fecha"])[:10] for p in lista})]
        return ("el " if len(dias) == 1 else "los días ") + _enumerar(dias)
    anular = [p for p in anular if periodos.anio_mes(p["fecha"]) == mes]
    categoria = [p for p in categoria if periodos.anio_mes(p["fecha"]) == mes]
    partes = []
    if anular:
        partes.append(f"anularía {_n(len(anular), 'pago registrado', 'pagos registrados')} en Cartera {fechas(anular)}")
    if categoria:
        partes.append(f"le devolvería su categoría a {_n(len(categoria), 'venta', 'ventas')} {fechas(categoria)} "
                      "que se unieron con sus créditos en «Depurar la cartera»")
    return "Deshacerla " + " y ".join(partes) + ". " if partes else ""


def detalle(conn: sqlite3.Connection, importacion_id: int) -> dict:
    """Lo que trajo una importacion y lo que quitaria «Deshacer», para mostrarlo antes de confirmar."""
    imp = conn.execute("SELECT i.*, u.nombre AS usuario FROM importaciones i LEFT JOIN usuarios u ON u.id = i.creado_por "
                       "WHERE i.id = ?", (importacion_id,)).fetchone()
    if imp is None:
        raise ErrorValidacion("La importación no existe.")
    try:
        resumen = json.loads(imp["resumen"] or "{}")
    except ValueError:
        resumen = {}
    m = conn.execute(
        """SELECT COUNT(*) AS n, MIN(fecha) AS desde, MAX(fecha) AS hasta,
                  COALESCE(SUM(CASE WHEN tipo = 'ingreso' AND es_credito = 0 THEN valor END), 0) AS ingresos,
                  COALESCE(SUM(CASE WHEN tipo = 'egreso' THEN valor END), 0) AS egresos,
                  COALESCE(SUM(CASE WHEN es_credito = 1 THEN valor END), 0) AS creditos,
                  COALESCE(SUM(CASE WHEN es_credito = 1 THEN 1 END), 0) AS n_creditos,
                  COALESCE(SUM(anulado), 0) AS anulados,
                  COALESCE(SUM(CASE WHEN es_credito = 1 AND cobrado_en IS NOT NULL THEN 1 END), 0) AS cobrados
           FROM movimientos WHERE importacion_id = ?""", (importacion_id,)).fetchone()
    dias = conn.execute("SELECT COUNT(*) AS n, COUNT(DISTINCT fecha) AS distintos, MIN(fecha) AS desde, "
                        "MAX(fecha) AS hasta FROM dias_importados WHERE importacion_id = ?", (importacion_id,)).fetchone()
    cierres, conservados = conn.execute(
        f"""SELECT COALESCE(SUM(CASE WHEN {_CIERRE_TOCADO} THEN 0 ELSE 1 END), 0),
                   COALESCE(SUM(CASE WHEN {_CIERRE_TOCADO} THEN 1 ELSE 0 END), 0)
            FROM cierres WHERE importacion_id = ?""", (importacion_id,)).fetchone()
    conservados += len(_cierres_rehechos(conn, importacion_id))
    soportes = conn.execute("""SELECT COUNT(*) FROM adjuntos a JOIN movimientos x ON x.id = a.movimiento_id
                               WHERE x.importacion_id = ? AND a.borrado_en IS NULL""", (importacion_id,)).fetchone()[0]
    guias = conn.execute("SELECT COUNT(*) FROM guias_plataforma WHERE importacion_id = ?", (importacion_id,)).fetchone()[0]
    pagos = _pagos_que_se_anularian(conn, importacion_id)
    ventas = _ventas_que_recuperan_categoria(conn, importacion_id)
    propias = {periodos.anio_mes(f) for f in _fechas_propias(conn, importacion_id)}
    cerrados = periodos.cerrados(conn)
    de_otros = {periodos.anio_mes(p["fecha"]) for p in pagos + ventas}
    meses = sorted({am for am in propias | de_otros if am in cerrados})
    mes_cerrado = None
    if meses:
        mes_cerrado = ("" if meses[0] in propias else _por_que_mes_cerrado(pagos, ventas, meses[0])) + periodos.mensaje(
            cerrados[meses[0]])
    else:
        # PC-3: ningún día suyo es de un mes cerrado, pero la cartera al cierre de uno posterior cambiaría
        cartera = cierres_de_la_cartera(conn, importacion_id)
        if cartera:
            meses = [(int(f["anio"]), int(f["mes"])) for f in cartera]
            mes_cerrado = periodos.frase_cartera_al_cierre(cartera, "Para deshacerla")
    desde = min(x for x in (m["desde"], dias["desde"]) if x) if (m["desde"] or dias["desde"]) else None
    hasta = max(x for x in (m["hasta"], dias["hasta"]) if x) if (m["hasta"] or dias["hasta"]) else None
    return {
        "importacion_id": imp["id"], "archivo": imp["archivo"], "plantilla": imp["plantilla"],
        "creado_en": imp["creado_en"], "usuario": imp["usuario"], "deshecha": bool(imp["deshecha"]),
        "libro_modificado": resumen.get("libro_modificado"),
        "desde": desde, "hasta": hasta, "dias": dias["n"], "dias_distintos": dias["distintos"],
        "movimientos": m["n"], "ingresos": m["ingresos"],
        "egresos": m["egresos"], "creditos": m["creditos"], "n_creditos": m["n_creditos"], "anulados": m["anulados"],
        "creditos_cobrados": m["cobrados"], "cierres": cierres, "cierres_conservados": conservados,
        "soportes": soportes, "guias_plataforma": guias,
        "guias_desde": resumen.get("guias_desde"), "guias_hasta": resumen.get("guias_hasta"),
        "pagos_que_se_anulan": len(pagos), "valor_pagos_que_se_anulan": sum(p["valor"] for p in pagos),
        "ventas_que_recuperan_categoria": len(ventas),
        "meses_cerrados": [periodos.nombre_mes(a, mes) for a, mes in meses],
        "mes_cerrado": mes_cerrado,
        "puede_deshacer": not imp["deshecha"] and not meses,
    }


def deshacer(conn: sqlite3.Connection, importacion_id: int, usuario_id: int | None = None) -> dict:
    """Borra lo que trajo una importacion (movimientos, cierres, dias). Las guias del catalogo se conservan; los pagos
    registrados en Cartera que se quedan sin ninguno de sus creditos se anulan (SER-12)."""
    imp = conn.execute("SELECT * FROM importaciones WHERE id = ?", (importacion_id,)).fetchone()
    if imp is None:
        raise ErrorValidacion("La importación no existe.")
    resultado = {"importacion_id": importacion_id, "movimientos": 0, "cierres": 0, "cierres_conservados": 0, "dias": 0,
                 "guias_plataforma": 0, "pagos_anulados": 0, "categorias_devueltas": 0, "advertencias": [],
                 "ya_deshecha": bool(imp["deshecha"])}
    if imp["deshecha"]:
        return resultado
    motivo = f"Se deshizo la importación de «{imp['archivo']}»: los créditos que pagaba ya no están en el programa."
    with conn:
        # F14: nada de un mes cerrado, ni lo que trajo ni los pagos de Cartera que se anularian (423, sin tocar nada)
        periodos.verificar_meses_abiertos(conn, fechas_que_toca(conn, importacion_id))
        # ni la cartera al cierre de un mes cerrado después (QA1-administradora-02, PC-3)
        cartera = cierres_de_la_cartera(conn, importacion_id)
        if cartera:
            raise periodos.CierrePosterior(cartera, periodos.frase_cartera_al_cierre(
                cartera, "Para deshacer esta importación"))
        ids = [r[0] for r in conn.execute("SELECT id FROM movimientos WHERE importacion_id = ?", (importacion_id,))]
        info = _borrar_movimientos(conn, ids)
        rev = _revisar_pagos(conn, info["pagos"], info["categorias"], motivo, usuario_id)
        resultado["movimientos"] = len(ids)
        resultado["pagos_anulados"] = rev["pagos_anulados"]
        resultado["categorias_devueltas"] = rev["categorias_devueltas"]
        resultado["advertencias"] = rev["avisos"]
        rehechos = _cierres_rehechos(conn, importacion_id)           # antes de borrar sus dias_importados
        resultado["cierres"], conservados = _quitar_cierres(conn, "importacion_id = ?", (importacion_id,))
        conservados = sorted(conservados + rehechos)
        resultado["cierres_conservados"] = len(conservados)
        if conservados:
            resultado["advertencias"].append(_aviso_cierres_conservados(conservados))
        resultado["dias"] = conn.execute("DELETE FROM dias_importados WHERE importacion_id = ?",
                                         (importacion_id,)).rowcount
        resultado["guias_plataforma"] = conn.execute(
            "UPDATE guias_plataforma SET importacion_id = NULL WHERE importacion_id = ?", (importacion_id,)).rowcount
        conn.execute("UPDATE importaciones SET deshecha = 1 WHERE id = ?", (importacion_id,))
    return resultado
