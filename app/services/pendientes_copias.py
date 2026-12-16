"""Pendientes de las copias de seguridad (F02, F03). Solo los ve la administradora.

    clave           nivel  cuándo sale
    copia_fallida   alta   la última copia de seguridad falló y no hay una buena después
    copia_vieja     media  hay cambios de hace más de 2 días que no están en ninguna copia. Lo normal es que no
                           salga: el programa copia al abrir y al cerrar la caja
    copia_externa   media  hace aviso_respaldo_dias días o más que no se guarda una copia fuera de este computador
                           («Hace 9 días no se guarda una copia fuera de este computador», con «Copiar ahora», como
                           dice la decisión 14 del glosario); si nunca se eligió dónde guardarla, cuando ya hay copias
                           de hace esos días: «Elegir dónde guardar la segunda copia». aviso_respaldo_dias = 0 apaga
                           esta línea.

Los enlaces llevan a Configuración > Copias de seguridad; ?copiar=1 hace la copia al abrir y ?copiar=externa guarda la
segunda copia al abrir (lo hace js/config_copias.js).
"""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from .. import db
from ..config import carpeta_de_copias
from . import pendientes, respaldo

HORAS_SIN_COPIA = 48
ENLACE = "/configuracion/copias"


def _carpeta_de_copias(conn: sqlite3.Connection) -> Path | None:
    """La carpeta de las copias, a partir de la base abierta (está junto a ella: config.carpeta_de_copias)."""
    for fila in conn.execute("PRAGMA database_list"):
        if fila[1] == "main":
            return carpeta_de_copias(Path(fila[2]).parent) if fila[2] else None
    return None


def _copias_buenas(conn: sqlite3.Connection) -> list[dict]:
    """Las copias que sirven, la más reciente primero."""
    carpeta = _carpeta_de_copias(conn)
    if carpeta is None or not carpeta.is_dir():
        return []
    return [i for i in respaldo._infos(carpeta) if i["valida"]]


def _fallo_sin_arreglar(conn: sqlite3.Connection, copias: list[dict]) -> dict | None:
    """La última copia_fallida de la copia de este computador (no de la segunda copia), si no hay una buena después."""
    f = db.fila(conn, """SELECT fecha_hora, detalle FROM bitacora WHERE accion = 'copia_fallida'
                         AND COALESCE(detalle, '') NOT LIKE 'segunda copia%' ORDER BY id DESC LIMIT 1""")
    if not f or (copias and copias[0]["fecha_hora"] >= f["fecha_hora"]):
        return None
    return f


def _de(texto_cuando: str) -> str:
    """«de hace 3 días», «de hoy, 8:02 a. m.», «del 4 de noviembre»."""
    return "del " + texto_cuando[3:] if texto_cuando.startswith("el ") else "de " + texto_cuando


@pendientes.revision("copia_fallida", roles=("admin",), orden=80)
def copia_fallida(conn: sqlite3.Connection, ctx: pendientes.Contexto) -> list[dict]:
    f = _fallo_sin_arreglar(conn, _copias_buenas(conn))
    if not f:
        return []
    que, _, porque = (f["detalle"] or "").partition(": ")
    que = (que or "copia de seguridad").strip()
    cuando = respaldo.cuando(respaldo._momento_de(f["fecha_hora"]))
    detalle = f"{que[:1].upper()}{que[1:]} ({cuando})" + (f": {porque.rstrip('.')}." if porque else ".")
    return [{"nivel": "alta", "titulo": "Revisar la copia de seguridad: la última no se pudo hacer",
             "detalle": detalle, "enlace": ENLACE, "texto_enlace": "Revisar"}]


@pendientes.revision("copia_vieja", roles=("admin",), orden=81)
def copia_vieja(conn: sqlite3.Connection, ctx: pendientes.Contexto) -> list[dict]:
    copias = _copias_buenas(conn)
    if _fallo_sin_arreglar(conn, copias):
        return []           # ya lo dice copia_fallida
    desde = copias[0]["fecha_hora"] if copias else ""
    marcas = ",".join("?" * len(respaldo.SIN_CAMBIOS))
    fila = db.fila(conn, f"""SELECT COUNT(*) AS n, MIN(fecha_hora) AS primera FROM bitacora
                             WHERE fecha_hora > ? AND accion NOT IN ({marcas})""", (desde, *respaldo.SIN_CAMBIOS))
    primera = respaldo._momento_de(fila["primera"]) if fila else None
    ahora = respaldo._reloj()
    if primera is None or (ahora - primera).total_seconds() < HORAS_SIN_COPIA * 3600:
        return []           # lo de las últimas horas entra en la próxima copia automática
    cambios = fila["n"]
    if copias:
        texto = (f"La última es {_de(respaldo.cuando(copias[0]['_momento'], ahora))} y desde entonces hubo "
                 f"{pendientes.cantidad(cambios, 'cambio', 'cambios')}.")
    else:
        texto = "Todavía no hay ninguna copia de la contabilidad."
    if (db.get_config(conn, "respaldo_automatico", "si") or "si") == "no":
        texto += " La copia automática está apagada."
    return [{"nivel": "media", "titulo": "Hacer una copia de seguridad", "detalle": texto, "cantidad": cambios,
             "enlace": f"{ENLACE}?copiar=1", "texto_enlace": "Copiar ahora"}]


@pendientes.revision("copia_externa", roles=("admin",), orden=82)
def copia_externa(conn: sqlite3.Connection, ctx: pendientes.Contexto) -> list[dict]:
    aviso = ctx.config.entero("aviso_respaldo_dias")
    if aviso <= 0 or not db.escalar(conn, "SELECT 1 FROM movimientos LIMIT 1"):
        return []
    hoy = date.fromisoformat(ctx.hoy)
    carpeta = respaldo.carpeta_externa(conn)
    if not carpeta:
        copias = _copias_buenas(conn)
        if not copias:
            return []
        dias = (hoy - copias[-1]["_momento"].date()).days
        if dias < aviso:
            return []
        return [{"nivel": "media", "titulo": "Elegir dónde guardar la segunda copia",
                 "detalle": f"Hace {pendientes.cantidad(dias, 'día', 'días')} que todas las copias están solo en este "
                            "computador. En una memoria USB o un disco externo, la contabilidad se salva aunque el "
                            "computador se dañe.",
                 "cantidad": dias, "enlace": ENLACE, "texto_enlace": "Elegir"}]
    ultimo = respaldo._momento_de(ctx.config.texto("respaldo_externo_ultimo"))
    dias = (hoy - ultimo.date()).days if ultimo else None
    if dias is not None and dias < aviso:
        return []
    if dias is None:
        titulo = "Todavía no se guarda ninguna copia fuera de este computador"
    else:
        titulo = f"Hace {pendientes.cantidad(dias, 'día', 'días')} no se guarda una copia fuera de este computador"
    if Path(carpeta).is_dir():
        detalle = f"La segunda copia va a {carpeta}."
    else:
        detalle = f"La segunda copia va a {carpeta}: conecte la memoria o el disco y haga clic en «Copiar ahora»."
    fallo = db.fila(conn, """SELECT fecha_hora, detalle FROM bitacora WHERE accion = 'copia_fallida'
                             AND detalle LIKE 'segunda copia%' ORDER BY id DESC LIMIT 1""")
    if fallo and (ultimo is None or fallo["fecha_hora"] > ultimo.strftime("%Y-%m-%d %H:%M:%S")):
        porque = (fallo["detalle"] or "").partition(": ")[2].rstrip(".")
        if porque:
            detalle += f" La última vez no se pudo: {porque}."
    return [{"nivel": "media", "titulo": titulo, "detalle": detalle, "cantidad": dias or 1,
             "enlace": f"{ENLACE}?copiar=externa", "texto_enlace": "Copiar ahora"}]
