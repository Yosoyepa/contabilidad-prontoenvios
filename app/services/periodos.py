"""Meses cerrados (F14): lo de un mes cerrado ya no se cambia.

LA REGLA (vive en los servicios, no en las rutas, para que ninguna pantalla ni el importador la salten)
Con fecha de un mes cerrado nadie, ni la administradora, puede: crear, editar, anular ni restaurar movimientos (al
editar cuentan la fecha anterior y la nueva); cerrar o reabrir la caja de un dia ni cambiar su base; cobrar creditos
con fecha de pago en ese mes; dar por pagados creditos hasta un dia de ese mes; borrar soportes de sus movimientos o de
sus dias; importar dias de ese mes (el importador los omite y lo avisa) ni deshacer una importacion que los tenga.
Si se puede: cobrar en un mes abierto un credito vendido en un mes cerrado, y agregar soportes que faltaban.
Para cambiar algo, la administradora reabre el mes (con un motivo, que queda en la bitacora) y lo vuelve a cerrar.

LA CARTERA AL CIERRE (QA1-administradora-02)
Lo que cambia si un credito estaba pendiente el ultimo dia de un mes (cobrarlo, darlo por pagado, unirlo con su pago o
soltarlo, crearlo, anularlo o restaurarlo, cambiar la fecha de su pago, su fecha o su valor) cambia la cartera al
cierre de TODOS los meses cerrados desde esa fecha en adelante (informes.cartera_al), no solo la del mes de la fecha.
Cartera y Movimientos lo rechazan con CierrePosterior (una MesCerrado: 423 con el primero de esos meses y una frase
que dice que hacer); cerrados_desde(conn, fecha, hasta=None) da esos meses.

PROTEGER UNA ENTRADA NUEVA
    fecha = normalizar_fecha(fecha)                 # lo que se revisa debe ser lo mismo que se guarda
    periodos.verificar_mes_abierto(conn, fecha)     # ANTES de escribir, dentro de la misma db.transaccion
Si la operacion cambia una fecha, verifique la anterior y la nueva. La capa web convierte MesCerrado en 423 con
{"detail": frase, "mensaje": frase, "cerrado": "mes", "anio", "mes", "cerrado_en"} (app/web/errores.py).

FUNCIONES
    mes_cerrado(conn, fecha) -> dict | None         fila del mes de esa fecha (None: abierto o fecha no valida)
    verificar_mes_abierto(conn, fecha)              lanza MesCerrado si el mes esta cerrado
    verificar_meses_abiertos(conn, fechas)          lo mismo para varias fechas (la primera cerrada, en orden)
    cerrados(conn) -> {(anio, mes): fila}           todos, para revisar muchas fechas con una sola consulta
    cerrados_desde(conn, fecha, hasta=None, todos=None) -> [fila]   los cerrados desde el mes de fecha (y antes del de
                                                    hasta), en orden: la regla de la cartera al cierre
    frase_cartera_al_cierre(cierres, para)          la frase de CierrePosterior (fuera de Cartera)
    estado(conn, fecha) / estado_mes(conn, a, m)    {anio, mes, nombre, desde, hasta, cerrado_en, mensaje} o None
    listar(conn) -> list[dict]                      meses cerrados, el mas reciente primero
    cerrar_mes(conn, anio, mes, usuario_id, observaciones) -> dict
    reabrir_mes(conn, anio, mes, usuario_id, motivo) -> bool
    mensaje(fila) / nombre_mes(anio, mes) / aviso_dias_omitidos(n, meses, futuro=False)
"""
from __future__ import annotations

import calendar
import json
import re
import sqlite3
from datetime import date, datetime
from typing import Iterable

from ..db import bitacora, escalar, fila, filas
from ..util import ANIO_MAXIMO, ANIO_MINIMO, MESES, ErrorValidacion, ahora, limpiar_texto
from . import informes

LARGO_TEXTO = 500        # observaciones al cerrar y motivo al reabrir

_SQL = """SELECT mc.anio, mc.mes, mc.cerrado_en, mc.cerrado_por, mc.totales, mc.observaciones,
                 u.nombre AS cerrado_por_nombre
          FROM meses_cerrados mc LEFT JOIN usuarios u ON u.id = mc.cerrado_por"""
_ANIO_MES = re.compile(r"\s*([0-9]{4})-([0-9]{2})")


class MesCerrado(Exception):
    """Se intento cambiar algo de un mes cerrado. str(e) es la frase para la persona; la capa web responde 423."""

    def __init__(self, fila_mes: dict):
        self.anio = int(fila_mes["anio"])
        self.mes = int(fila_mes["mes"])
        self.cerrado_en = fila_mes.get("cerrado_en")
        self.mensaje = mensaje(fila_mes)
        super().__init__(self.mensaje)

    def datos(self) -> dict:
        """Lo que acompana a la frase en la respuesta 423."""
        return {"mensaje": self.mensaje, "cerrado": "mes", "anio": self.anio, "mes": self.mes,
                "cerrado_en": self.cerrado_en}


class CierrePosterior(MesCerrado):
    """Un mes cerrado DESPUES de la fecha de la operacion: su cartera al cierre cambiaria (QA1-administradora-02). Para
    la capa web es una MesCerrado mas (423 con el primero de esos meses); `meses` trae todos, en orden, y la frase dice
    que hacer. La usan Cartera (cartera.CierrePosterior es esta) y Movimientos."""

    def __init__(self, cierres: list[dict], frase: str):
        super().__init__(cierres[0])
        self.meses = [(int(f["anio"]), int(f["mes"])) for f in cierres]
        self.mensaje = frase
        self.args = (frase,)


# ---------------------------------------------------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------------------------------------------------
def nombre_mes(anio: int, mes: int) -> str:
    """«Febrero de 2026»."""
    return f"{MESES[mes - 1].capitalize()} de {anio}"


def _dia_de(valor) -> date | None:
    try:
        return date.fromisoformat(str(valor or "")[:10])
    except ValueError:
        return None


def mensaje(fila_mes: dict) -> str:
    """«Octubre de 2026 está cerrado desde el 3 de noviembre. Para cambiarlo, la administradora debe reabrir el mes en
    Informes.» (si se cerro en otro año, «desde el 5 de enero de 2027»)."""
    anio, mes = int(fila_mes["anio"]), int(fila_mes["mes"])
    cerrado = _dia_de(fila_mes.get("cerrado_en"))
    desde = ""
    if cerrado:
        desde = f" desde el {cerrado.day} de {MESES[cerrado.month - 1]}"
        if cerrado.year != anio:
            desde += f" de {cerrado.year}"
    return (f"{nombre_mes(anio, mes)} está cerrado{desde}. Para cambiarlo, la administradora debe reabrir el mes "
            "en Informes.")


def _lista_meses(meses: Iterable[tuple[int, int]]) -> str:
    """«enero y febrero de 2026», «diciembre de 2025 y enero de 2026»."""
    orden = sorted(set(meses))
    anios = {a for a, _ in orden}
    if len(anios) == 1:
        partes = [MESES[m - 1] for _, m in orden]
        cola = f" de {orden[0][0]}"
    else:
        partes = [f"{MESES[m - 1]} de {a}" for a, m in orden]
        cola = ""
    texto = partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]
    return texto + cola


def aviso_dias_omitidos(n: int, meses: Iterable[tuple[int, int]], futuro: bool = False) -> str:
    """Aviso del importador para los dias que no se importan porque su mes esta cerrado."""
    meses = sorted(set(meses))
    verbo = ("no se importará" if futuro else "no se importó") if n == 1 else (
        "no se importarán" if futuro else "no se importaron")
    dias = "1 día" if n == 1 else f"{n} días"
    lo = "importarlo" if n == 1 else "importarlos"
    if len(meses) == 1:
        return (f"{dias} de {_lista_meses(meses)} {verbo} porque el mes está cerrado. Para {lo}, la administradora "
                "debe reabrir el mes en Informes.")
    return (f"{dias} {verbo} porque son de meses cerrados ({_lista_meses(meses)}). Para {lo}, la administradora "
            "debe reabrir esos meses en Informes.")


# ---------------------------------------------------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------------------------------------------------
def anio_mes(fecha) -> tuple[int, int] | None:
    """(anio, mes) de una fecha (date, datetime o 'AAAA-MM-DD...'), o None si no se puede leer."""
    if isinstance(fecha, datetime):
        return fecha.year, fecha.month
    if isinstance(fecha, date):
        return fecha.year, fecha.month
    if isinstance(fecha, tuple) and len(fecha) == 2:
        anio, mes = fecha
    else:
        m = _ANIO_MES.match(str(fecha or ""))
        if not m:
            return None
        anio, mes = int(m.group(1)), int(m.group(2))
    return (int(anio), int(mes)) if 1 <= int(mes) <= 12 else None


def _completar(f: dict | None) -> dict | None:
    if f is None:
        return None
    try:
        f["totales"] = json.loads(f["totales"]) if f.get("totales") else {}
    except ValueError:
        f["totales"] = {}
    return f


def mes_cerrado(conn: sqlite3.Connection, fecha) -> dict | None:
    """Fila del mes cerrado de esa fecha ({anio, mes, cerrado_en, cerrado_por, cerrado_por_nombre, totales (dict),
    observaciones}) o None si el mes esta abierto o la fecha no se puede leer."""
    am = anio_mes(fecha)
    if am is None:
        return None
    return _completar(fila(conn, _SQL + " WHERE mc.anio = ? AND mc.mes = ?", am))


def verificar_mes_abierto(conn: sqlite3.Connection, fecha) -> None:
    """MesCerrado (respuesta 423) si la fecha es de un mes cerrado. Llamela antes de escribir, en la misma transaccion."""
    f = mes_cerrado(conn, fecha)
    if f is not None:
        raise MesCerrado(f)


def cerrados(conn: sqlite3.Connection) -> dict[tuple[int, int], dict]:
    """{(anio, mes): fila} de todos los meses cerrados (una sola consulta)."""
    return {(f["anio"], f["mes"]): f for f in (_completar(x) for x in filas(conn, _SQL))}


def verificar_meses_abiertos(conn: sqlite3.Connection, fechas: Iterable) -> None:
    """MesCerrado por el primer mes cerrado (en orden) entre esas fechas."""
    todos = cerrados(conn)
    if not todos:
        return
    for am in sorted({am for am in (anio_mes(f) for f in fechas) if am}):
        if am in todos:
            raise MesCerrado(todos[am])


def cerrados_desde(conn: sqlite3.Connection | None, fecha, hasta=None,
                   todos: dict[tuple[int, int], dict] | None = None) -> list[dict]:
    """Meses cerrados desde el mes de `fecha` en adelante, en orden (filas de cerrados()); con `hasta`, solo los
    anteriores al mes de `hasta`. `todos`: cerrados(conn), si ya se tiene. Es la regla de la cartera al cierre: lo que
    cambia si un credito estaba pendiente el ultimo dia de un mes la cambia en todos esos meses."""
    am = anio_mes(fecha)
    if am is None:
        return []
    tope = anio_mes(hasta) if hasta else None
    todos = cerrados(conn) if todos is None else todos
    return [todos[k] for k in sorted(todos) if k >= am and (tope is None or k < tope)]


def frase_cartera_al_cierre(cierres: list[dict], para: str) -> str:
    """La frase de CierrePosterior fuera de Cartera: «Noviembre de 2025 está cerrado y su cartera al cierre cambiaría.
    Para anular este pago, la administradora debe reabrir el mes en Informes.» `para`: «Para anular este pago»."""
    pares = [(int(f["anio"]), int(f["mes"])) for f in cierres]
    if len(pares) == 1:
        sujeto = f"{nombre_mes(*pares[0])} está cerrado"
        cartera, reabrir = "su cartera al cierre", "reabrir el mes"
    else:
        if len(pares) <= 3:
            texto = _lista_meses(pares)
            sujeto = f"{texto[:1].upper()}{texto[1:]} están cerrados"
        else:
            sujeto = f"Hay {len(pares)} meses cerrados entre {_lista_meses([pares[0], pares[-1]])}"
        cartera, reabrir = "la cartera al cierre de esos meses", "reabrir esos meses"
    return f"{sujeto} y {cartera} cambiaría. {para}, la administradora debe {reabrir} en Informes."


def _rango(anio: int, mes: int) -> tuple[str, str]:
    return f"{anio:04d}-{mes:02d}-01", f"{anio:04d}-{mes:02d}-{calendar.monthrange(anio, mes)[1]:02d}"


def para_pantalla(f: dict, con_totales: bool = False) -> dict:
    """Mes cerrado como lo reciben las pantallas. Totales y observaciones solo si `con_totales` (quien puede ver los
    informes)."""
    desde, hasta = _rango(f["anio"], f["mes"])
    salida = {"anio": f["anio"], "mes": f["mes"], "nombre": nombre_mes(f["anio"], f["mes"]), "desde": desde,
              "hasta": hasta, "cerrado_en": f["cerrado_en"], "cerrado_por_nombre": f.get("cerrado_por_nombre"),
              "mensaje": mensaje(f)}
    if con_totales:
        salida["totales"] = f.get("totales") or {}
        salida["observaciones"] = f.get("observaciones")
    return salida


def estado(conn: sqlite3.Connection, fecha) -> dict | None:
    """Para las pantallas de un dia: el mes cerrado de esa fecha (sin totales) o None."""
    f = mes_cerrado(conn, fecha)
    return para_pantalla(f) if f else None


def estado_mes(conn: sqlite3.Connection, anio: int, mes: int) -> dict | None:
    return estado(conn, (anio, mes))


def listar(conn: sqlite3.Connection) -> list[dict]:
    return [_completar(f) for f in filas(conn, _SQL + " ORDER BY mc.anio DESC, mc.mes DESC")]


# ---------------------------------------------------------------------------------------------------------------------
# Cerrar y reabrir (solo la administradora; la ruta lo exige)
# ---------------------------------------------------------------------------------------------------------------------
def _validar_mes(anio: int, mes: int) -> None:
    if not (ANIO_MINIMO <= int(anio) <= ANIO_MAXIMO and 1 <= int(mes) <= 12):
        raise ErrorValidacion("El mes no es válido.")


def _texto(valor, que: str) -> str | None:
    texto = limpiar_texto(valor)
    if texto and len(texto) > LARGO_TEXTO:
        raise ErrorValidacion(f"{que} es muy largo (máximo {LARGO_TEXTO} caracteres).")
    return texto


def cerrar_mes(conn: sqlite3.Connection, anio: int, mes: int, usuario_id: int | None,
               observaciones: str | None = None, hoy: date | None = None) -> dict:
    """Cierra un mes que ya termino y guarda los totales de su informe. Si ya estaba cerrado no cambia nada (un doble
    clic no repite el cierre) y devuelve la fila que habia. Llamela dentro de db.transaccion."""
    _validar_mes(anio, mes)
    obs = _texto(observaciones, "El texto de las observaciones")
    hoy = hoy or date.today()
    if (anio, mes) >= (hoy.year, hoy.month):
        siguiente = date(anio + (mes == 12), mes % 12 + 1, 1)
        raise ErrorValidacion(f"Solo se puede cerrar un mes que ya terminó. {nombre_mes(anio, mes)} se puede cerrar "
                              f"desde el 1 de {MESES[siguiente.month - 1]} de {siguiente.year}.")
    existente = mes_cerrado(conn, (anio, mes))
    if existente:
        return existente
    desde, hasta = _rango(anio, mes)
    totales = dict(informes.mensual(conn, anio, mes)["totales"])
    totales["movimientos"] = escalar(conn, "SELECT COUNT(*) FROM movimientos WHERE anulado = 0 AND fecha BETWEEN ? "
                                           "AND ?", (desde, hasta), 0)
    conn.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_en, cerrado_por, totales, observaciones) "
                 "VALUES (?, ?, ?, ?, ?, ?)", (anio, mes, ahora(), usuario_id, json.dumps(totales), obs))
    bitacora(conn, usuario_id, "cerrar_mes", "mes", anio * 100 + mes,
             nombre_mes(anio, mes) + (f". {obs}" if obs else ""))
    return mes_cerrado(conn, (anio, mes))


def reabrir_mes(conn: sqlite3.Connection, anio: int, mes: int, usuario_id: int | None, motivo: str | None) -> bool:
    """Reabre el mes (borra su fila) y anota el motivo, que es obligatorio. False si el mes no estaba cerrado (no se
    hace nada). Llamela dentro de db.transaccion."""
    _validar_mes(anio, mes)
    motivo = _texto(motivo, "El motivo")
    if not motivo:
        raise ErrorValidacion("Escriba el motivo para reabrir el mes: queda en el historial de cambios.")
    if mes_cerrado(conn, (anio, mes)) is None:
        return False
    conn.execute("DELETE FROM meses_cerrados WHERE anio = ? AND mes = ?", (anio, mes))
    bitacora(conn, usuario_id, "reabrir_mes", "mes", anio * 100 + mes, f"{nombre_mes(anio, mes)}. Motivo: {motivo}")
    return True
