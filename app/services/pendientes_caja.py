"""Pendientes de la caja (F03) del área Caja · mes. Se cargan solos (pendientes.MODULOS).

    caja_cambio_tras_cierre     media  admin            de los últimos 60 días, las cajas cerradas en el programa que
                                                        cambiaron después del cierre (SER-04; la vista Mes y la caja del
                                                        día lo dicen igual: calendario.cambios_tras_cierre) o cuya base
                                                        cambió después (QA1-cifras-02: caja.bases_tras_cierre). Se va
                                                        sola con «Reabrir y cerrar de nuevo». No los de meses cerrados
                                                        (ya no se pueden reabrir). El cajero no la ve: no puede reabrir.
    caja_sin_comparar           baja   admin y cajero   de los últimos 7 días con la caja cerrada, los que tienen ventas
                                                        con guía y no se han comparado con el reporte de Certipostal.
                                                        Solo si la oficina ya usó la comparación alguna vez (a quien no
                                                        la usa no se le pide) y no los de meses cerrados. El cajero sin
                                                        «Movimientos de otros días» no la ve: no puede abrir esos días.
Miran desde ctx.desde_uso, como las demás revisiones de la operación diaria. Los cuadres con diferencia los avisa la
revisión «diferencias_caja» de pendientes_base.py (una sola línea para todos).
"""
from __future__ import annotations

import sqlite3

from ..util import MESES, pesos
from . import calendario, conciliacion, pendientes, pendientes_base, periodos
from .pendientes import Contexto, cantidad, enumerar, texto_dia

DIAS_PARA_COMPARAR = 7            # últimos días con la caja cerrada que se revisan
DIAS_CAMBIOS = 60                 # cierres que se revisan, como los cuadres con diferencia (diferencias_caja)


def _lista_de_dias(fechas: list[str]) -> str:
    """«4, 5 y 6 de diciembre»; «29 de noviembre, 1 y 2 de diciembre»."""
    grupos: list[tuple[str, list[str]]] = []
    for f in fechas:
        mes = MESES[int(f[5:7]) - 1]
        if grupos and grupos[-1][0] == mes:
            grupos[-1][1].append(str(int(f[8:10])))
        else:
            grupos.append((mes, [str(int(f[8:10]))]))
    return ", ".join(f"{enumerar(dias, len(dias))} de {mes}" for mes, dias in grupos)


# ---------------------------------------------------------------------------------------------------------------------
# Cajas que cambiaron después del cierre
# ---------------------------------------------------------------------------------------------------------------------
def cajas_cambiadas(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    """[{fecha, cambios, base}] del más antiguo al más reciente (ver el comentario del módulo): `cambios` de
    calendario.cambios_tras_cierre (el día cambió) y `base` de caja.bases_tras_cierre (su base cambió, QA1-cifras-02),
    cualquiera de los dos o ambos; el otro, None."""
    if not ctx.desde_uso:
        return []
    desde = max(ctx.dias_antes(DIAS_CAMBIOS), ctx.desde_uso)
    if desde > ctx.hoy:
        return []
    cerrados = periodos.cerrados(conn)
    cambios = calendario.cambios_tras_cierre(conn, desde, ctx.hoy)
    bases = pendientes_base.bases_tras_cierre(conn, ctx, desde)       # la misma cuenta de diferencias_caja, una vez
    return [{"fecha": f, "cambios": cambios.get(f), "base": bases.get(f)} for f in sorted(set(cambios) | set(bases))
            if periodos.anio_mes(f) not in cerrados]


def _frase(dia: dict) -> str:
    """«Cambió después del cierre: al cerrar debía haber …» y, si lo que cambió es la base, «La base cambió después
    del cierre: se cerró con $ X y ahora es $ Y; con ella, cuadra» (las palabras de la caja del día)."""
    partes = []
    if dia["cambios"]:
        partes.append(f"Cambió después del cierre: {calendario.frase_cambio(dia['cambios'])}.")
    if dia["base"]:
        frase = calendario.frase_base(dia["base"]).replace("la base se cerró", "se cerró", 1)
        partes.append(f"La base cambió después del cierre: {frase}.")
    return " ".join(partes)


@pendientes.revision("caja_cambio_tras_cierre", roles=("admin",), orden=31)
def caja_cambio_tras_cierre(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    dias = cajas_cambiadas(conn, ctx)
    if not dias:
        return []
    primero = dias[0]
    if len(dias) == 1:
        titulo = f"Revisar la caja del {texto_dia(primero['fecha'], ctx.hoy)}"
        detalle = _frase(primero)
    else:
        titulo = f"Revisar {cantidad(len(dias), 'caja', 'cajas')} que cambiaron después del cierre"
        detalle = (f"Cambiaron: {_lista_de_dias([d['fecha'] for d in dias])}. Empiece por la del "
                   f"{texto_dia(primero['fecha'], ctx.hoy)}.")
    return [{"nivel": "media", "titulo": titulo, "detalle": detalle, "cantidad": len(dias),
             "enlace": f"/caja/{primero['fecha']}", "texto_enlace": "Revisar"}]


# ---------------------------------------------------------------------------------------------------------------------
# Cajas cerradas sin comparar con el reporte de Certipostal
# ---------------------------------------------------------------------------------------------------------------------
def cajas_sin_comparar(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    """[{fecha, guias, vendido}] de los últimos días cerrados sin comparar, del más antiguo al más reciente."""
    if not ctx.desde_uso or not conciliacion.oficina_usa_la_comparacion(conn):
        return []
    ultimos = [r[0] for r in conn.execute(
        "SELECT fecha FROM cierres WHERE cerrado = 1 AND fecha BETWEEN ? AND ? ORDER BY fecha DESC LIMIT ?",
        (ctx.desde_uso, ctx.hoy, DIAS_PARA_COMPARAR))]
    if not ultimos:
        return []
    cerrados = periodos.cerrados(conn)
    return [d for d in conciliacion.dias_sin_comparar(conn, min(ultimos), ctx.hoy)
            if d["fecha"] in ultimos and periodos.anio_mes(d["fecha"]) not in cerrados]


@pendientes.revision("caja_sin_comparar", roles=("admin", "cajero"), orden=35, permiso="movimientos")
def caja_sin_comparar(conn: sqlite3.Connection, ctx: Contexto) -> list[dict]:
    dias = cajas_sin_comparar(conn, ctx)
    if not dias:
        return []
    primero = dias[0]
    guias = sum(d["guias"] for d in dias)
    vendido = sum(d["vendido"] for d in dias)
    if len(dias) == 1:
        titulo = f"Comparar la caja del {texto_dia(primero['fecha'], ctx.hoy)} con el reporte de Certipostal"
        detalle = (f"Se cerró con {cantidad(guias, 'guía', 'guías')} por {pesos(vendido)} y todavía no se ha "
                   "comparado.")
    else:
        titulo = f"Comparar {cantidad(len(dias), 'caja', 'cajas')} con el reporte de Certipostal"
        detalle = (f"Cerradas y sin comparar: {_lista_de_dias([d['fecha'] for d in dias])}. Empiece por la del "
                   f"{texto_dia(primero['fecha'], ctx.hoy)}.")
    return [{"nivel": "baja", "titulo": titulo, "detalle": detalle, "cantidad": len(dias), "valor": vendido,
             "enlace": f"/caja/mes/{primero['fecha'][:7]}?comparar={primero['fecha']}", "texto_enlace": "Comparar"}]

