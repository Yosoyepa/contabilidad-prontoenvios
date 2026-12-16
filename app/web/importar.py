"""Importar libros de Excel (solo la administradora): pantalla, subir o tomar el archivo de una ruta, vista previa,
confirmar, historial de importaciones, detalle y deshacer.

Los archivos subidos quedan en <datos>/importaciones con un nombre-token (app/web/subidas.py); la vista previa y la
confirmacion reciben solo ese token, nunca una ruta. El importador (app/importers/runner.py) maneja su transaccion y
omite los dias de meses cerrados (F14): la vista previa ya los marca (`mes_cerrado`, `totales.dias_mes_cerrado` y la
primera advertencia) y el resumen lo avisa. Tambien omite los dias de antes que cambiarian la cartera al cierre de un
mes cerrado despues (R2-13: traen creditos sin pagar a ese cierre o el pago de uno, o al reemplazarlos cambian los
creditos sin pagar a ese cierre): la vista previa los marca en `cartera_cerrada`, `totales.dias_cartera_cerrada` y
`aviso_cartera_cerrada`, y la confirmacion los cuenta en `omitidos.cartera_cerrada`. Si aun asi la cartera al cierre
de un mes cerrado cambiara, la confirmacion responde 423 (periodos.CierrePosterior) y no guarda nada.

Contratos de esta pantalla:
  POST /api/importar/subir (archivo)            -> {token, nombre, tamano, plantilla, sha256, ya_importado,
                                                    importacion_previa, libro_modificado, error}
  POST /api/importar/desde-ruta {ruta}          -> lo mismo, tomado de una ruta de este PC
  POST /api/importar/carpeta {ruta, subcarpetas} -> [{ruta, nombre, carpeta, tamano, modificado, fecha, plantilla,
                                                    ya_importado, importacion_previa, libro_modificado, error}]
                                                    en el orden en que conviene importarlos (libros del mas nuevo al
                                                    mas viejo, reportes del mas viejo al mas nuevo, lo demas al final)
  POST /api/importar/vista-previa {token, opciones} -> lo que traeria (dias, totales, avisos; aviso_mes_cerrado y
                                                    aviso_cartera_cerrada aparte; en un reporte, `muestra` con sus
                                                    primeras guias)
  POST /api/importar/confirmar {token, opciones}  -> resumen de la importacion (omitidos por motivo; 423 si cambiaria
                                                    un mes cerrado)
  GET  /api/importaciones                       -> historial liviano (n_advertencias; desde/hasta tomados de los
                                                    movimientos si la importacion es de una version anterior)
  GET  /api/importaciones/{id}                  -> detalle (lo que trajo y lo que quitaria «Deshacer»)
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from .. import db
from ..config import Settings
from ..services import adjuntos as adj_srv
from ..services import periodos
from ..util import ErrorValidacion
from . import comun
from .deps import get_conn, requiere_admin, settings, usuario_actual
from .subidas import (EXT_IMPORTABLES, POR_ARCHIVO, demasiado_grande, guardar_para_importar, leer_subida,
                      revisar_importable, ruta_token, runner)

router = APIRouter(dependencies=[Depends(usuario_actual)])

MAX_ARCHIVOS_CARPETA = 600
NIVELES_SUBCARPETAS = 3
LIBROS = ("caja_diaria", "mensual")
# Campos pesados del resumen que no viajan en la lista del historial (estan en el detalle)
_PESADOS = ("advertencias", "descartadas", "trabajo_traspasado")


# ---------------------------------------------------------------- pagina
@router.get("/importar", response_class=HTMLResponse)
def pagina_importar(request: Request, usuario: dict = Depends(usuario_actual)):
    if not comun.puede_ver(usuario, "importar"):
        return RedirectResponse("/", status_code=303)
    return comun.pagina(request, "importar")


# ---------------------------------------------------------------- archivos
def _revisar_extension(nombre: str) -> None:
    """Un .xls antiguo tiene su propia frase (como guardarlo en .xlsx); lo demas, la regla general."""
    if Path(nombre).suffix.lower() == ".xls":
        raise ErrorValidacion(f"«{nombre}»: " + runner().MSJ_XLS)
    revisar_importable(nombre)


def _no_se_pudo_abrir(nombre: str) -> ErrorValidacion:
    return ErrorValidacion(f"No se pudo abrir «{nombre}»: puede que Excel u otro programa lo tenga ocupado o que no haya "
                           "permiso para leerlo. Ciérrelo y vuelva a intentarlo.")


def _ficha(conn: sqlite3.Connection, s: Settings, token: str, nombre: str, contenido: bytes) -> dict:
    """Lo que la pantalla muestra de un archivo recien agregado: tipo, si ya se importo y cuando se guardo."""
    sha = hashlib.sha256(contenido).hexdigest()
    datos = runner().reconocer(conn, ruta_token(s, token), sha)
    return {"token": token, "nombre": nombre, "tamano": len(contenido), **datos}


@router.post("/api/importar/subir")
def importar_subir(archivo: UploadFile = File(...), conn: sqlite3.Connection = Depends(get_conn),
                   s: Settings = Depends(settings), usuario: dict = Depends(requiere_admin)):
    _revisar_extension(Path(str(archivo.filename or "").replace("\\", "/")).name or "archivo")
    nombre, contenido = leer_subida(archivo, POR_ARCHIVO["importar"], "archivo.xlsx")
    token, _ = guardar_para_importar(s, contenido, nombre)
    return _ficha(conn, s, token, Path(token).name, contenido)


class RutaIn(BaseModel):
    ruta: str


@router.post("/api/importar/desde-ruta")
def importar_desde_ruta(data: RutaIn, conn: sqlite3.Connection = Depends(get_conn), s: Settings = Depends(settings),
                        usuario: dict = Depends(requiere_admin)):
    p = Path(data.ruta.strip().strip('"'))
    try:
        existe = p.is_file()
    except OSError:
        existe = False
    if not existe:
        raise ErrorValidacion(f"No se encontró el archivo «{p.name or data.ruta}». Puede que lo hayan movido o "
                              "borrado; vuelva a buscarlo.")
    _revisar_extension(p.name)
    try:
        tamano = p.stat().st_size
        if tamano > POR_ARCHIVO["importar"]:
            raise demasiado_grande(p.name, tamano, POR_ARCHIVO["importar"])
        contenido = p.read_bytes()
    except PermissionError as e:
        raise _no_se_pudo_abrir(p.name) from e
    except OSError as e:
        raise ErrorValidacion(f"No se pudo leer «{p.name}». Vuelva a copiarlo e inténtelo de nuevo.") from e
    token, _ = guardar_para_importar(s, contenido, p.name)
    return _ficha(conn, s, token, p.name, contenido)


@router.get("/api/importar/carpetas-sugeridas")
def importar_carpetas_sugeridas(usuario: dict = Depends(requiere_admin)):
    inicio = Path(os.environ.get("USERPROFILE", str(Path.home())))
    candidatas = [inicio / "Downloads", inicio / "Descargas", inicio / "Documents", inicio / "Documentos", inicio / "Desktop",
                  inicio / "Escritorio", inicio / "OneDrive" / "Documents", inicio / "OneDrive" / "Documentos",
                  inicio / "OneDrive" / "Desktop", inicio / "OneDrive" / "Escritorio"]
    salida = []
    for p in candidatas:
        try:
            if p.is_dir() and str(p) not in salida:
                salida.append(str(p))
        except OSError:
            continue
    return salida


class CarpetaIn(BaseModel):
    ruta: str
    subcarpetas: bool = True


def _archivos_importables(carpeta: Path, subcarpetas: bool, nivel: int = 0) -> list[Path]:
    salida: list[Path] = []
    try:
        hijos = sorted(carpeta.iterdir(), key=lambda x: x.name.lower())
    except OSError:
        return salida
    for p in hijos:
        try:
            es_carpeta = p.is_dir()
        except OSError:
            continue
        if es_carpeta:
            if subcarpetas and nivel < NIVELES_SUBCARPETAS and not p.name.startswith((".", "$")):
                salida += _archivos_importables(p, subcarpetas, nivel + 1)
        elif (p.suffix.lower() in EXT_IMPORTABLES or p.suffix.lower() == ".xls") and not p.name.startswith("~$"):
            salida.append(p)
    return salida


def ordenar_lote(fichas: list[dict]) -> list[dict]:
    """Orden en que conviene importar: libros del mas nuevo al mas viejo (la version mas nueva de un dia entra primero
    y las copias viejas quedan como repetidas), reportes del mas viejo al mas nuevo (el dato mas reciente de cada guia
    queda de ultimo) y al final lo que no se reconoce o no se puede leer."""
    def clave(f: dict) -> tuple:
        return (f.get("fecha") or "", f["nombre"].lower())
    libros = sorted((f for f in fichas if f.get("plantilla") in LIBROS), key=clave, reverse=True)
    reportes = sorted((f for f in fichas if f.get("plantilla") == "reporte_plataforma"), key=clave)
    otros = sorted((f for f in fichas if f.get("plantilla") not in (*LIBROS, "reporte_plataforma")),
                   key=lambda f: f["nombre"].lower())
    return libros + reportes + otros


@router.post("/api/importar/carpeta")
def importar_listar_carpeta(data: CarpetaIn, conn: sqlite3.Connection = Depends(get_conn),
                            usuario: dict = Depends(requiere_admin)):
    """Lista los archivos importables de una carpeta (y sus subcarpetas), con su tipo y si ya se importaron."""
    carpeta = Path(data.ruta.strip().strip('"'))
    try:
        existe = carpeta.is_dir()
    except OSError:
        existe = False
    if not existe:
        raise ErrorValidacion("No se encontró esa carpeta. Elíjala de nuevo con «Elegir carpeta…».")
    importador = runner()
    archivos = _archivos_importables(carpeta, data.subcarpetas)
    if len(archivos) > MAX_ARCHIVOS_CARPETA:
        raise ErrorValidacion(f"La carpeta tiene {len(archivos)} archivos de Excel y CSV; elija una carpeta más "
                              "específica.")
    salida = []
    for p in archivos:
        try:
            st = p.stat()
        except OSError:
            continue
        ficha = {"ruta": str(p), "nombre": p.name, "carpeta": str(p.parent), "tamano": st.st_size,
                 "modificado": time.strftime("%Y-%m-%dT%H:%M", time.localtime(st.st_mtime))}
        if st.st_size > POR_ARCHIVO["importar"]:
            datos = {"plantilla": None, "sha256": None, "ya_importado": False, "importacion_previa": None,
                     "libro_modificado": None,
                     "error": str(demasiado_grande(p.name, st.st_size, POR_ARCHIVO["importar"]))}
        else:
            datos = importador.reconocer(conn, p)
        ficha.update(datos)
        ficha.pop("sha256", None)
        # Fecha interna: cuando se guardo el libro segun el propio libro; si no la dice, la del archivo
        ficha["fecha"] = ficha.get("libro_modificado") or ficha["modificado"]
        salida.append(ficha)
    return ordenar_lote(salida)


# ---------------------------------------------------------------- vista previa y confirmacion
class ImportarIn(BaseModel):
    token: str
    opciones: dict = {}


@router.post("/api/importar/vista-previa")
def importar_vista_previa(data: ImportarIn, conn: sqlite3.Connection = Depends(get_conn),
                          s: Settings = Depends(settings), usuario: dict = Depends(requiere_admin)):
    # El importador explica por que no puede leer un archivo (contrasena, danado, formato que no reconoce) y marca los
    # dias de meses cerrados y los que cambiarian la cartera al cierre de uno (R2-13).
    return runner().preview(conn, ruta_token(s, data.token), data.opciones or {})


@router.post("/api/importar/confirmar")
def importar_confirmar(data: ImportarIn, conn: sqlite3.Connection = Depends(get_conn),
                       s: Settings = Depends(settings), usuario: dict = Depends(requiere_admin)):
    importador = runner()
    p = ruta_token(s, data.token)
    resumen = importador.commit(conn, p, data.opciones or {}, usuario["id"])   # el importador maneja su transaccion
    with db.transaccion(conn):
        db.bitacora(conn, usuario["id"], "importar", "importacion", resumen.get("importacion_id"), p.name)
    return resumen


# ---------------------------------------------------------------- historial de importaciones
@router.get("/api/importaciones")
def listar_importaciones(limite: int = 300, conn: sqlite3.Connection = Depends(get_conn),
                         usuario: dict = Depends(requiere_admin)):
    """Importaciones, de la mas reciente a la mas vieja. El resumen viaja sin las listas largas (avisos y descartadas:
    `n_advertencias` dice cuantos avisos tuvo; el detalle los trae)."""
    limite = max(1, min(int(limite or 300), 2000))
    filas = db.filas(conn, """SELECT i.id, i.archivo, i.sha256, i.plantilla, i.resumen, i.creado_en, i.creado_por,
                                     i.deshecha, u.nombre AS usuario, COALESCE(m.n, 0) AS movimientos,
                                     m.desde AS mov_desde, m.hasta AS mov_hasta
                              FROM importaciones i LEFT JOIN usuarios u ON u.id = i.creado_por
                              LEFT JOIN (SELECT importacion_id, COUNT(*) AS n, MIN(fecha) AS desde, MAX(fecha) AS hasta
                                         FROM movimientos WHERE importacion_id IS NOT NULL GROUP BY importacion_id) m
                                     ON m.importacion_id = i.id
                              ORDER BY i.id DESC LIMIT ?""", (limite,))
    for f in filas:
        try:
            resumen = json.loads(f["resumen"] or "{}")
        except ValueError:
            resumen = {}
        if not isinstance(resumen, dict):
            resumen = {}
        f["n_advertencias"] = len(resumen.get("advertencias") or [])
        for clave in _PESADOS:
            resumen.pop(clave, None)
        # Las importaciones de versiones anteriores no guardaron sus fechas: se toman de sus movimientos (para «Qué
        # trajo» y «Ver movimientos»)
        desde, hasta = f.pop("mov_desde"), f.pop("mov_hasta")
        if not resumen.get("desde") and desde:
            resumen["desde"], resumen["hasta"] = desde, hasta
        f["resumen"] = resumen
    return filas


@router.get("/api/importaciones/{importacion_id}")
def detalle_importacion(importacion_id: int, conn: sqlite3.Connection = Depends(get_conn),
                        usuario: dict = Depends(requiere_admin)):
    """Lo que trajo una importacion y lo que quitaria «Deshacer» (para la confirmacion y «Ver movimientos»), con sus
    avisos guardados."""
    if not db.escalar(conn, "SELECT id FROM importaciones WHERE id = ?", (importacion_id,)):
        raise HTTPException(status_code=404, detail="La importación no existe.")
    datos = runner().detalle(conn, importacion_id)
    try:
        resumen = json.loads(db.escalar(conn, "SELECT resumen FROM importaciones WHERE id = ?", (importacion_id,)) or "{}")
    except ValueError:
        resumen = {}
    datos["advertencias"] = list(resumen.get("advertencias") or []) if isinstance(resumen, dict) else []
    return datos


@router.post("/api/importaciones/{importacion_id}/deshacer")
def deshacer_importacion(importacion_id: int, conn: sqlite3.Connection = Depends(get_conn),
                         s: Settings = Depends(settings), usuario: dict = Depends(requiere_admin)):
    importador = runner()
    if not db.escalar(conn, "SELECT id FROM importaciones WHERE id = ?", (importacion_id,)):
        raise HTTPException(status_code=404, detail="La importación no existe.")
    with db.transaccion(conn):
        # F14: no se deshace si toca un mes cerrado (423): los dias que trajo o un pago de Cartera de otro dia que se
        # anularia (runner.fechas_que_toca). Se revisa en la misma transaccion en que se borra: importador.deshacer
        # usa `with conn:`, que confirma esta misma transaccion al terminar.
        periodos.verificar_meses_abiertos(conn, importador.fechas_que_toca(conn, importacion_id))
        resultado = importador.deshacer(conn, importacion_id, usuario["id"])
    with db.transaccion(conn):
        db.bitacora(conn, usuario["id"], "deshacer_importacion", "importacion", importacion_id, json.dumps(resultado))
    adj_srv.limpiar_huerfanos(conn, s.adjuntos_dir, s.papelera_dir)
    return resultado
