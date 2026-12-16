"""Meses cerrados (F14): ver cuales estan cerrados, cerrar un mes, reabrirlo y guardar la carpeta del mes para el
contador. La pantalla es Informes.

- GET  /api/meses-cerrados                 cualquier sesion: [{anio, mes, nombre, desde, hasta, cerrado_en,
                                           cerrado_por_nombre, mensaje, banda}], el mas reciente primero; con `totales`
                                           y `observaciones` solo para quien puede ver los informes (F15). `banda`:
                                           «Marzo de 2026 está cerrado desde el 3 de abril».
- POST /api/meses/{anio}/{mes}/cerrar      administradora; {observaciones?}. Solo meses que ya terminaron (400). Guarda
                                           los totales del informe. Si ya estaba cerrado, no cambia nada.
- POST /api/meses/{anio}/{mes}/reabrir     administradora; {motivo} obligatorio (400 si falta). Queda en la bitacora.
                                           Respuesta {anio, mes, nombre, cerrado: false, reabierto: bool}.
- GET  /api/meses/{anio}/{mes}/paquete     administradora: ZIP «carpeta_<mes>_<año>.zip» con una carpeta «Marzo de
                                           2026/» que tiene el informe del mes y los movimientos en Excel, la cartera al
                                           ultimo dia, Léame.txt y Soportes/ (fotos y PDF del mes). Se arma en memoria
                                           (o en un archivo temporal del sistema que se borra solo si es muy grande):
                                           nada queda en datos\\temp.
La regla de que nada cambia en un mes cerrado esta en app/services/periodos.py.
"""
from __future__ import annotations

import re
import sqlite3
import zipfile
from pathlib import PurePath
from tempfile import SpooledTemporaryFile

from fastapi import APIRouter, Depends, Path
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .. import db
from ..config import Settings
from ..exporters import excel, excel_informes
from ..services import adjuntos as adj_srv
from ..services import informes as inf_srv
from ..services import periodos
from ..util import ANIO_MAXIMO, ANIO_MINIMO, MESES, ErrorValidacion, ahora, formato_pesos, marca_tiempo
from . import comun
from .deps import get_conn, requiere_admin, settings, usuario_actual
from .informes import estado_del_mes, excel_del_mes

router = APIRouter(dependencies=[Depends(usuario_actual)])


def _anio():
    return Path(ge=ANIO_MINIMO, le=ANIO_MAXIMO)


def _mes():
    return Path(ge=1, le=12)


@router.get("/api/meses-cerrados")
def listar_meses_cerrados(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    con_totales = comun.permisos_para(conn, usuario)["informes"]
    return [{**periodos.para_pantalla(f, con_totales), "banda": inf_srv.banda_mes_cerrado(f)}
            for f in periodos.listar(conn)]


class CerrarMesIn(BaseModel):
    observaciones: str | None = None


@router.post("/api/meses/{anio}/{mes}/cerrar")
def cerrar_mes(anio: int = _anio(), mes: int = _mes(), data: CerrarMesIn | None = None,
               conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        fila = periodos.cerrar_mes(conn, anio, mes, usuario["id"], data.observaciones if data else None)
    return periodos.para_pantalla(fila, con_totales=True)


class ReabrirMesIn(BaseModel):
    motivo: str | None = None


@router.post("/api/meses/{anio}/{mes}/reabrir")
def reabrir_mes(anio: int = _anio(), mes: int = _mes(), data: ReabrirMesIn | None = None,
                conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        reabierto = periodos.reabrir_mes(conn, anio, mes, usuario["id"], data.motivo if data else None)
    return {"anio": anio, "mes": mes, "nombre": periodos.nombre_mes(anio, mes), "cerrado": False,
            "reabierto": reabierto}


# ---------------------------------------------------------------------------------------------------------------------
# Carpeta del mes (F14): lista para el contador
# ---------------------------------------------------------------------------------------------------------------------
EN_MEMORIA_HASTA = 64 * 1024 * 1024       # mas que esto (muchas fotos) se arma en un temporal del sistema
TROZO = 1024 * 1024
_NO_VALE_EN_NOMBRE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def nombre_de_archivo(texto: str, largo: int = 80) -> str:
    """Texto que sirve como nombre de archivo en Windows: sin < > : " / \\ | ? * ni caracteres de control, sin
    espacios repetidos ni punto o espacio al final, de largo razonable."""
    limpio = " ".join(_NO_VALE_EN_NOMBRE.sub(" ", str(texto or "")).split())
    return limpio[:largo].strip(" .")


def soportes_del_mes(conn: sqlite3.Connection, desde: str, hasta: str) -> list[dict]:
    """Soportes vigentes de los movimientos del mes (no anulados) y de los dias del mes, en orden de fecha."""
    return db.filas(conn, """
        SELECT a.id, a.nombre, a.ruta, a.movimiento_id, COALESCE(m.fecha, a.fecha) AS fecha,
               TRIM(COALESCE(m.comprobante, '')) AS comprobante, m.descripcion, m.tipo, t.nombre AS tercero,
               k.nombre AS categoria
        FROM adjuntos a
        LEFT JOIN movimientos m ON m.id = a.movimiento_id
        LEFT JOIN terceros t ON t.id = m.tercero_id
        LEFT JOIN categorias k ON k.id = m.categoria_id
        WHERE a.borrado_en IS NULL
          AND ((a.movimiento_id IS NOT NULL AND m.anulado = 0 AND m.fecha BETWEEN ? AND ?)
               OR (a.movimiento_id IS NULL AND a.fecha BETWEEN ? AND ?))
        ORDER BY COALESCE(m.fecha, a.fecha), a.movimiento_id IS NULL, m.id, a.id""", (desde, hasta, desde, hasta))


def nombre_del_soporte(s: dict) -> str:
    """«2026-03-02 Comprobante 101 Resma de papel - recibo.jpg»; un soporte del dia: «2026-03-20 Soporte del día -
    planilla.pdf». La fecha primero, para que el Explorador los ordene por dia."""
    original = PurePath(adj_srv.nombre_limpio(s["nombre"]))
    extension = original.suffix.lower()[:10]
    if s["movimiento_id"]:
        partes = [f"Comprobante {s['comprobante']}"] if s["comprobante"] else []
        partes.append(s["descripcion"] or s["tercero"] or s["categoria"] or {"ingreso": "Venta", "egreso": "Gasto"}.get(
            s["tipo"], "Movimiento"))
    else:
        partes = ["Soporte del día"]
    base = nombre_de_archivo(f"{s['fecha']} " + " ".join(partes), 90)
    return f"{base} - {nombre_de_archivo(original.stem, 60) or 'soporte'}{extension}"


def _leame(inf: dict, estado: dict | None, negocio: str, usuario: dict, n_movs: int, cartera: list[dict],
           soportes: int, faltan: list[str]) -> str:
    t = inf["totales"]
    corte = inf["cartera_al_cierre"]["fecha"]          # último día del mes; con el mes en curso, hoy
    dia_cierre = inf_srv.dia_largo(corte)
    titulo = inf["titulo"]
    lineas = [f"Carpeta del mes · {titulo}", negocio,
              f"Armada el {marca_tiempo(ahora())} por {usuario['nombre']}.", ""]
    if estado:
        cerrado = f"{inf_srv.banda_mes_cerrado(estado)}"
        if estado.get("cerrado_por_nombre"):
            cerrado += f" (lo cerró {estado['cerrado_por_nombre']})"
        lineas.append(cerrado + ". Las cifras ya no cambian mientras siga cerrado.")
        if estado.get("observaciones"):
            lineas.append(f"Observaciones del cierre: {estado['observaciones']}")
    else:
        lineas.append(f"El mes no está cerrado: las cifras pueden cambiar si alguien registra, corrige o anula algo de "
                      f"{inf['nombre_mes']}. Para entregarla al contador, cierre el mes en Informes y vuelva a guardar "
                      "la carpeta.")
    if inf["cobertura"]["nota"]:
        lineas.append(f"Ojo: {titulo} está {inf['cobertura']['nota']}.")
    filas = [("Ventas de contado", t["ventas"]), ("+ Pagos de créditos", t["recaudos"]),
             ("= Total ingresos", t["ingresos"]), ("− Gastos del negocio", t["gastos"]), ("= Utilidad", t["neto"]),
             ("− Entregas a la propietaria", t["retiros"]), ("= Queda en el negocio", t["flujo"]), ("", None),
             ("Vendido a crédito", t["creditos"]),
             (f"Cartera al {inf_srv.dia_largo(corte, False)}", sum(c["valor"] for c in cartera))]
    lineas += ["", "Cifras del mes"]
    for texto, valor in filas:
        lineas.append(f"  {texto.ljust(30)}{formato_pesos(valor).rjust(16)}" if texto else "")
    # Las cantidades con punto de mil, como en el resto del programa: «1.125 movimientos» (R2-12)
    cantidad = inf_srv.cantidad
    contenido = [
        (f"Informe de {inf['nombre_mes']} de {inf['anio']}.xlsx",
         "estado del mes, día por día, categorías, comparativo, cartera al cierre y los movimientos."),
        (f"Movimientos de {inf['nombre_mes']} de {inf['anio']}.xlsx",
         f"{cantidad(n_movs, 'movimiento', 'movimientos')} del mes, uno por renglón; los anulados dicen «Anulado»."),
        (f"Cartera al {dia_cierre}.xlsx",
         f"{cantidad(len(cartera), 'crédito que seguía', 'créditos que seguían')} sin pagar ese día."),
        ("Soportes", (f"{cantidad(soportes, 'archivo', 'archivos')} (fotos y PDF). Cada nombre empieza con la fecha "
                      "y, si lo tiene, el número del comprobante.") if soportes
         else "no hay soportes guardados para este mes."),
    ]
    lineas += ["", "Qué hay en la carpeta"]
    for nombre, texto in contenido:
        lineas.append(f"  {nombre}: {texto}")
    if faltan:
        lineas += ["", "Soportes que no se encontraron en la carpeta de soportes del programa"]
        lineas += [f"  {f}" for f in faltan]
    return "\r\n".join(lineas) + "\r\n"


@router.get("/api/meses/{anio}/{mes}/paquete")
def paquete_mes(anio: int = _anio(), mes: int = _mes(), conn: sqlite3.Connection = Depends(get_conn),
                usuario: dict = Depends(requiere_admin), ajustes: Settings = Depends(settings)):
    contenido_informe, inf, movs, cartera = excel_del_mes(conn, anio, mes)
    estado = estado_del_mes(conn, anio, mes)
    negocio = str(comun.leer_negocio(conn))
    carpeta = inf["titulo"]
    dia_cierre = inf_srv.dia_largo(inf["cartera_al_cierre"]["fecha"])     # con el mes en curso, hoy
    archivo = SpooledTemporaryFile(max_size=EN_MEMORIA_HASTA)
    try:
        with zipfile.ZipFile(archivo, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr(f"{carpeta}/Informe de {inf['nombre_mes']} de {anio}.xlsx", contenido_informe,
                       compress_type=zipfile.ZIP_STORED)
            z.writestr(f"{carpeta}/Movimientos de {inf['nombre_mes']} de {anio}.xlsx",
                       excel.movimientos(movs, "Movimientos"), compress_type=zipfile.ZIP_STORED)
            z.writestr(f"{carpeta}/Cartera al {dia_cierre}.xlsx",
                       excel_informes.cartera_al_cierre(inf, negocio, cartera), compress_type=zipfile.ZIP_STORED)
            usados: set[str] = set()
            puestos, faltan = 0, []
            for s in soportes_del_mes(conn, inf["desde"], inf["hasta"]):
                nombre = nombre_del_soporte(s)
                base, punto, ext = nombre.rpartition(".")
                n = 2
                while nombre.lower() in usados:
                    nombre = f"{base} ({n}).{ext}" if punto else f"{nombre} ({n})"
                    n += 1
                try:
                    ruta = adj_srv.ruta(ajustes.adjuntos_dir, s)
                    datos = ruta.read_bytes() if ruta.is_file() else None
                except (ErrorValidacion, OSError):
                    datos = None
                if datos is None:
                    faltan.append(f"{s['nombre']} (del {inf_srv.dia_largo(s['fecha'], False)})")
                    continue
                usados.add(nombre.lower())
                z.writestr(f"{carpeta}/Soportes/{nombre}", datos, compress_type=zipfile.ZIP_STORED)
                puestos += 1
            leame = _leame(inf, estado, negocio, usuario, len(movs), cartera, puestos, faltan)
            z.writestr(f"{carpeta}/Léame.txt", leame.encode("utf-8-sig"))
        tamano = archivo.tell()
        archivo.seek(0)
    except BaseException:
        archivo.close()
        raise

    def trozos():
        try:
            while bloque := archivo.read(TROZO):
                yield bloque
        finally:
            archivo.close()

    nombre_zip = f"carpeta_{MESES[mes - 1]}_{anio}.zip"
    return StreamingResponse(trozos(), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{nombre_zip}"',
                                      "Content-Length": str(tamano)})
