"""Comprobante de egreso (F19): el número siguiente, dónde se usó un número y el comprobante para imprimir.

FUNCIONES
    siguiente(conn) -> str | None
        El número que sigue en la serie de comprobantes de egreso, o None si no hay historia o si la clave
        `comprobante_automatico` dice «no». Toma los últimos números registrados (también los de gastos anulados: el
        papel ya se usó), descarta los que se alejan mucho de la serie (un 13667 entre 2990 y 2993 es un error de
        digitación) y suma uno al mayor. Conserva los ceros a la izquierda («008» -> «009»).
    usos(conn, numero, fecha=None) -> {numero, usos: [{fecha, n, valor}], aviso, mismo_dia}
        Dónde se usó ese número en gastos vigentes. `aviso`: «El comprobante 2997 ya se usó el 16 de julio» (con el
        año si no es el de `fecha`; «y otro día más» / «y N días más» si hay varios), solo por OTROS días: en el mismo
        día varios gastos con un número son un solo comprobante (`mismo_dia` = {n, valor}). No impide nada.
    para_imprimir(conn, numero, fecha=None) -> dict | None
        Los gastos vigentes con ese número ese día (sin fecha: el día más reciente en que se usó), con el total, el
        valor en letras, a quién se pagó y quién lo elaboró. None si no hay ninguno.

Un número se compara como texto y, si es solo de cifras, también como número: «0042» y «42» son el mismo.
"""
from __future__ import annotations

import sqlite3
from statistics import median

from .. import claves_config
from ..db import escalar, filas
from ..util import MESES, fecha_corta, limpiar_texto, valor_en_letras
from .caja import SQL_MOVS

MUESTRA = 20            # últimos números con que se calcula la serie
DISTANCIA = 500         # más lejos que esto de la mediana: no es de la serie


def _es_numero(texto: str) -> bool:
    return bool(texto) and texto.isascii() and texto.isdigit()


def _limpio(numero) -> str:
    return (limpiar_texto(str(numero)) or "") if numero is not None else ""


def siguiente(conn: sqlite3.Connection) -> str | None:
    if not claves_config.leer_si_no(conn, "comprobante_automatico"):
        return None
    numeros: list[tuple[str, int]] = []
    for (texto,) in conn.execute("""SELECT TRIM(comprobante) FROM movimientos
                                    WHERE tipo = 'egreso' AND comprobante IS NOT NULL AND TRIM(comprobante) <> ''
                                    ORDER BY id DESC LIMIT 200"""):
        if _es_numero(texto) and len(texto) <= 12:
            numeros.append((texto, int(texto)))
            if len(numeros) >= MUESTRA:
                break
    if not numeros:
        return None
    centro = median(n for _, n in numeros)
    serie = [x for x in numeros if abs(x[1] - centro) <= DISTANCIA] or numeros
    texto, mayor = max(serie, key=lambda x: x[1])
    ancho = len(texto) if texto.startswith("0") else 0
    return str(mayor + 1).zfill(ancho)


def _condicion(numero: str) -> tuple[str, dict]:
    """WHERE para «este comprobante» (texto igual o, si es de cifras, el mismo número)."""
    if _es_numero(numero):
        return ("(TRIM(m.comprobante) = :t OR (TRIM(m.comprobante) <> '' AND TRIM(m.comprobante) NOT GLOB '*[^0-9]*' "
                "AND LENGTH(TRIM(m.comprobante)) <= 18 AND CAST(TRIM(m.comprobante) AS INTEGER) = :n))",
                {"t": numero, "n": int(numero)})
    return "TRIM(m.comprobante) = :t", {"t": numero}


def _dia_y_mes(fecha: str, referencia: str | None) -> str:
    anio, mes, dia = int(fecha[:4]), int(fecha[5:7]), int(fecha[8:10])
    texto = f"{dia} de {MESES[mes - 1]}"
    if not referencia or referencia[:4] != fecha[:4]:
        texto += f" de {anio}"
    return texto


def usos(conn: sqlite3.Connection, numero, fecha: str | None = None) -> dict:
    numero = _limpio(numero)
    vacio = {"numero": numero, "usos": [], "aviso": None, "mismo_dia": None}
    if not numero:
        return vacio
    condicion, params = _condicion(numero)
    lista = filas(conn, f"""SELECT m.fecha, COUNT(*) AS n, SUM(m.valor) AS valor FROM movimientos m
                            WHERE m.tipo = 'egreso' AND m.anulado = 0 AND {condicion}
                            GROUP BY m.fecha ORDER BY m.fecha DESC""", params)
    otros = [u for u in lista if u["fecha"] != fecha]
    mismo = next(({"n": u["n"], "valor": u["valor"]} for u in lista if u["fecha"] == fecha), None)
    aviso = None
    if otros:
        aviso = f"El comprobante {numero} ya se usó el {_dia_y_mes(otros[0]['fecha'], fecha)}"
        if len(otros) == 2:
            aviso += " y otro día más"
        elif len(otros) > 2:
            aviso += f" y {len(otros) - 1} días más"
    return {"numero": numero, "usos": lista, "aviso": aviso, "mismo_dia": mismo}


def para_imprimir(conn: sqlite3.Connection, numero, fecha: str | None = None) -> dict | None:
    numero = _limpio(numero)
    if not numero:
        return None
    condicion, params = _condicion(numero)
    base = f"m.tipo = 'egreso' AND m.anulado = 0 AND {condicion}"
    if fecha is None:
        fecha = escalar(conn, f"SELECT MAX(m.fecha) FROM movimientos m WHERE {base}", params)
        if not fecha:
            return None
    movs = filas(conn, f"""SELECT q.*, u.nombre AS creado_por_nombre
                           FROM ({SQL_MOVS} WHERE m.fecha = :fecha AND {base}) q
                           LEFT JOIN usuarios u ON u.id = q.creado_por ORDER BY q.id""", {**params, "fecha": fecha})
    if not movs:
        return None
    total = sum(m["valor"] for m in movs)
    pagado_a = []
    for m in movs:
        if m.get("tercero") and m["tercero"] not in pagado_a:
            pagado_a.append(m["tercero"])
    cuentas = []
    for m in movs:
        if m.get("cuenta") and m["cuenta"] not in cuentas:
            cuentas.append(m["cuenta"])
    return {
        "numero": numero, "fecha": fecha, "fecha_corta": fecha_corta(fecha), "movimientos": movs, "total": total,
        "en_letras": valor_en_letras(total), "pagado_a": pagado_a, "cuentas": cuentas,
        "elaboro": next((m["creado_por_nombre"] for m in movs if m.get("creado_por_nombre")), None),
    }
