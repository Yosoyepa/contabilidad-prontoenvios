"""Informes: estado del mes con su dia por dia, categorias, cuentas y cartera al cierre; resumen del año; comparativo
(F17); pagos por persona (F09); consecutivo de comprobantes (F19) y revision antes de cerrar el mes (F14).

REGLAS (las mismas de Movimientos, Pendientes y la Caja)
- Venta de contado: ingreso que no es credito ni pago de credito (categoria `recaudo`).
- Pago de credito: ingreso con categoria `recaudo`. Vendido a credito: es_credito = 1; no es dinero hasta que se cobra.
- Vendido = ventas de contado + vendido a credito. Recibido (total ingresos) = ventas de contado + pagos de creditos.
- Entrega a la propietaria: egreso con categoria `propietaria` o que viene de un cierre de caja (origen `cierre`).
  Gasto: todo otro egreso. Un traslado (transferencia) no es venta ni gasto.
- Utilidad (neto) = ingresos − gastos. Queda (flujo) = utilidad − entregas.

LO QUE USAN OTROS (no cambie el significado de estas claves)
    mensual()  {anio, mes, nombre_mes, desde, hasta, dias[{fecha, ventas, recaudos, creditos, gastos, retiros,
               ingresos, neto, flujo, saldo}], totales{ventas, recaudos, creditos, gastos, retiros, ingresos, neto,
               flujo}, mes_anterior, categorias_ingreso[{categoria, valor}], categorias_egreso[{categoria, valor}],
               cuentas[{id, nombre, ingresos, egresos, entradas, salidas, neto}]}
               periodos.cerrar_mes guarda `totales` al cerrar; Inicio usa totales, mes_anterior, nombre_mes y
               categorias_egreso. Lo nuevo va en claves nuevas (ver mensual()).
    anual(), anios_con_datos(). Inicio hace sus propias sumas (services/tablero.py) con estas mismas reglas.
"""
from __future__ import annotations

import calendar
import re
import sqlite3
from datetime import date, timedelta

from .. import claves_config
from ..db import fila, filas
from ..util import DIAS_SEMANA, MESES, hoy_local, pesos
from . import abonos, periodos

NB = " "
MENOS = "−"
# Gastos «sin clasificar»: sin categoria o en las dos categorias comodin (contrato con Movimientos, Clasificar gastos)
CATEGORIAS_COMODIN = ("personal", "otros_gastos")
# Un mes que ya paso esta «incompleto» si entre el comienzo y el final le faltan mas de estos dias sin movimientos
# (p. ej. julio de 2026, importado hasta el 15)
DIAS_DE_MARGEN = 7
# Un mes con datos que son solo creditos (p. ej. los de la hoja de cartera de otro libro) no tiene su libro: no tiene
# ventas de contado, pagos ni gastos. Esta incompleto; no se compara ni entra en el promedio ni en el año.
NOTA_SIN_LIBRO = "con solo créditos, sin el libro del mes"
# Consecutivo de comprobantes: un salto de mas numeros que estos no son comprobantes perdidos sino otra libreta o un
# numero mal escrito (13667 en vez de 1367); va aparte y no se suma a «Faltan»
SALTO_GRANDE = 50
SIN_CATEGORIA = "Sin categoría"
FILAS_COMPARATIVO = (
    # clave, concepto, formato, nota
    ("vendido", "Vendido", "pesos", "de contado y a crédito"),
    ("recibido", "Recibido", "pesos", "ventas de contado y pagos de créditos"),
    ("gastos", "Gastos", "pesos", ""),
    ("entregas", "Entregas a la propietaria", "pesos", ""),
    ("utilidad", "Utilidad", "pesos", "recibido menos gastos"),
    ("guias", "Guías", "numero", ""),
    ("promedio_guia", "Valor promedio por guía", "pesos", ""),
    ("dias_trabajados", "Días trabajados", "numero", "días con ventas"),
    ("venta_por_dia", "Venta por día trabajado", "pesos", ""),
    ("parte_credito", "Parte vendida a crédito", "porcentaje", ""),
    ("cartera", "Cartera al cierre", "pesos", "créditos sin pagar al último día"),
)


# ---------------------------------------------------------------------------------------------------------------------
# Piezas
# ---------------------------------------------------------------------------------------------------------------------
def _rango_mes(anio: int, mes: int) -> tuple[str, str]:
    ultimo = calendar.monthrange(anio, mes)[1]
    return f"{anio:04d}-{mes:02d}-01", f"{anio:04d}-{mes:02d}-{ultimo:02d}"


def _mes_antes(anio: int, mes: int, n: int = 1) -> tuple[int, int]:
    total = anio * 12 + (mes - 1) - n
    return total // 12, total % 12 + 1


def _hoy(hoy: date | None) -> date:
    return hoy or date.fromisoformat(hoy_local())


def nombre_mes(anio: int, mes: int) -> str:
    """«Marzo de 2026»."""
    return f"{MESES[mes - 1].capitalize()} de {anio}"


def dia_largo(fecha: str | date, con_anio: bool = True) -> str:
    """«15 de marzo de 2026» («15 de marzo» sin el año)."""
    d = fecha if isinstance(fecha, date) else date.fromisoformat(str(fecha)[:10])
    return f"{d.day} de {MESES[d.month - 1]}" + (f" de {d.year}" if con_anio else "")


def cantidad(n: int, uno: str, varios: str) -> str:
    """«1 crédito», «71 créditos», «1.071 créditos»: toda cantidad con punto de mil, como el dinero (R2-12). La usan
    también la carpeta del mes (app/web/meses.py, el Léame)."""
    return f"{n:,}".replace(",", ".") + " " + (uno if n == 1 else varios)


def unir_con_o(partes: list[str]) -> str:
    """«a, b o c»; «u» antes de una palabra que empieza por «o» u «ho» («siete u ocho», «Nequi u Hoteles»)."""
    if len(partes) < 2:
        return "".join(partes)
    ultima = partes[-1].lstrip("«\"' ").lower()
    conjuncion = " u " if ultima.startswith(("o", "ó", "ho", "hó")) else " o "
    return ", ".join(partes[:-1]) + conjuncion + partes[-1]


def periodo_texto(desde: str, hasta: str) -> str:
    """«Del 1 al 31 de marzo de 2026», «Del 28 de febrero al 3 de marzo de 2026», «Del 2 de diciembre de 2025 al 5 de
    enero de 2026», «El 3 de marzo de 2026»."""
    d0, d1 = date.fromisoformat(desde), date.fromisoformat(hasta)
    if d0 == d1:
        return f"El {dia_largo(d0)}"
    if (d0.year, d0.month) == (d1.year, d1.month):
        return f"Del {d0.day} al {dia_largo(d1)}"
    if d0.year == d1.year:
        return f"Del {dia_largo(d0, False)} al {dia_largo(d1)}"
    return f"Del {dia_largo(d0)} al {dia_largo(d1)}"


def _movs(conn: sqlite3.Connection, desde: str, hasta: str) -> list[dict]:
    return filas(conn, """
        SELECT m.fecha, m.tipo, m.es_credito, m.valor, m.cuenta_id, m.cuenta_destino_id, m.origen, m.guia,
               m.categoria_id, c.clave AS categoria_clave, COALESCE(c.nombre, 'Sin categoría') AS categoria
        FROM movimientos m LEFT JOIN categorias c ON c.id = m.categoria_id
        WHERE m.anulado = 0 AND m.fecha BETWEEN ? AND ?
        ORDER BY m.fecha, m.id""", (desde, hasta))


def es_entrega(m: dict) -> bool:
    """Egreso que es entrega a la propietaria (no es gasto del negocio): categoria propietaria u origen cierre."""
    return m["tipo"] == "egreso" and (m.get("categoria_clave") == "propietaria" or m.get("origen") == "cierre")


def _es_venta(m: dict) -> bool:
    """Venta de contado o a credito (no los pagos de creditos)."""
    return m["tipo"] == "ingreso" and (m["es_credito"] or m.get("categoria_clave") != "recaudo")


def _acumular(dst: dict, m: dict) -> None:
    if m["tipo"] == "ingreso":
        if m["es_credito"]:
            dst["creditos"] += m["valor"]
        elif m["categoria_clave"] == "recaudo":
            dst["recaudos"] += m["valor"]
        else:
            dst["ventas"] += m["valor"]
    elif m["tipo"] == "egreso":
        if es_entrega(m):
            dst["retiros"] += m["valor"]
        else:
            dst["gastos"] += m["valor"]


def _vacio() -> dict:
    return {"ventas": 0, "recaudos": 0, "creditos": 0, "gastos": 0, "retiros": 0}


def _cerrar(d: dict) -> dict:
    d["ingresos"] = d["ventas"] + d["recaudos"]
    d["neto"] = d["ingresos"] - d["gastos"]            # utilidad
    d["flujo"] = d["neto"] - d["retiros"]              # dinero que queda despues de las entregas
    return d


def variacion(actual, base) -> float | None:
    """(actual − base) / base, o None si no hay base con que comparar."""
    if actual is None or not base:
        return None
    return (actual - base) / abs(base)


def texto_variacion(actual, base) -> str:
    """«+12,3 %», «−15,5 %», «0,0 %»; «—» si no hay con que comparar. Con el menos tipografico y espacio duro."""
    v = variacion(actual, base)
    if v is None:
        return "—"
    p = round(v * 100, 1)
    if p == 0:
        return f"0,0{NB}%"
    cifra = f"{abs(p):,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{'+' if p > 0 else MENOS}{cifra}{NB}%"


def texto_porcentaje(parte: float | None) -> str:
    """0.0646 -> «6,5 %»."""
    if parte is None:
        return "—"
    return f"{parte * 100:.1f}".replace(".", ",") + f"{NB}%"


# Crédito sin pagar al final del día :corte (vendido hasta ese día y no pagado del todo hasta ese día). Lo que debía
# ese día es su saldo a la fecha de corte (abonos.saldo_al): un abono posterior al corte no cuenta en ese corte.
_SIN_PAGAR_AL = "m.es_credito = 1 AND m.anulado = 0 AND m.fecha <= :corte AND (m.cobrado_en IS NULL OR m.cobrado_en > :corte)"
_SALDO_AL = abonos.saldo_al(":corte")


def cartera_al(conn: sqlite3.Connection, fecha: str) -> dict:
    """Creditos sin pagar al final del dia `fecha` y lo que debian ese dia (su saldo a esa fecha)."""
    r = fila(conn, f"""SELECT COUNT(*) AS n, COALESCE(SUM({_SALDO_AL}), 0) AS v FROM movimientos m
                       WHERE {_SIN_PAGAR_AL}""", {"corte": fecha})
    return {"fecha": fecha, "creditos": r["n"], "valor": r["v"]}


def cartera_al_detalle(conn: sqlite3.Connection, fecha: str) -> list[dict]:
    """Por cliente, los creditos sin pagar al final del dia `fecha`: [{tercero_id, cliente, creditos, valor, desde}];
    valor es lo que debian ese dia (su saldo a esa fecha)."""
    return filas(conn, f"""
        SELECT m.tercero_id, COALESCE(t.nombre, 'Sin cliente') AS cliente, COUNT(*) AS creditos,
               SUM({_SALDO_AL}) AS valor, MIN(m.fecha) AS desde
        FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
        WHERE {_SIN_PAGAR_AL}
        GROUP BY m.tercero_id ORDER BY (m.tercero_id IS NULL), valor DESC, cliente""", {"corte": fecha})


def cartera_resumida(detalle: list[dict], maximo: int = 7) -> dict:
    """La lista corta de la pantalla del mes, a partir de cartera_al_detalle(): los `maximo` clientes con mas por
    cobrar, el resto junto («otros»: {n, creditos, valor, desde}) y lo que no tiene cliente aparte (sin_cliente: {creditos,
    valor, desde}). Con un solo cliente de mas no hay «otros»: ese cliente cabe en la lista. n_clientes no cuenta
    «Sin cliente»."""
    con = [c for c in detalle if c["tercero_id"] is not None]
    sin = next((c for c in detalle if c["tercero_id"] is None), None)
    tope = maximo if len(con) > maximo + 1 else len(con)
    resto = con[tope:]
    otros = None
    if resto:
        otros = {"n": len(resto), "creditos": sum(c["creditos"] for c in resto),
                 "valor": sum(c["valor"] for c in resto), "desde": min(c["desde"] for c in resto)}
    return {"clientes": con[:tope], "otros": otros,
            "sin_cliente": {k: sin[k] for k in ("creditos", "valor", "desde")} if sin else None,
            "n_clientes": len(con)}


def cartera_al_lista(conn: sqlite3.Connection, fecha: str) -> list[dict]:
    """Cada credito sin pagar al final del dia `fecha` (para el Excel de la carpeta del mes). valor es lo que debia ese
    dia (su saldo a esa fecha); valor_guia, lo que vale la guia."""
    return filas(conn, f"""
        SELECT m.id, m.fecha, m.guia, {_SALDO_AL} AS valor, m.valor AS valor_guia, m.descripcion, m.destino,
               COALESCE(t.nombre, '') AS cliente
        FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
        WHERE {_SIN_PAGAR_AL}
        ORDER BY (t.nombre IS NULL), t.nombre, m.fecha, m.id""", {"corte": fecha})


def _meses_con_libro(conn: sqlite3.Connection, desde: str, hasta: str) -> set[tuple[int, int]]:
    """Los meses (año, mes) entre dos fechas que tienen su libro: algun movimiento que no es credito (venta de contado,
    pago, gasto, entrega o traslado)."""
    return {(int(r["m"][:4]), int(r["m"][5:7])) for r in filas(conn, """
        SELECT DISTINCT substr(fecha, 1, 7) AS m FROM movimientos
        WHERE anulado = 0 AND COALESCE(es_credito, 0) = 0 AND fecha BETWEEN ? AND ?""", (desde, hasta))}


def _meses_texto(meses: list[int]) -> str:
    """[1, ..., 6] -> «enero a junio»; [3] -> «marzo»; [1, 2] -> «enero y febrero»; [1, 3, 4] -> «enero, marzo y abril»;
    [1, ..., 6, 8, ..., 11] -> «enero a junio y agosto a noviembre» (cada tramo seguido de 3 o más meses, «x a y»)."""
    tramos: list[list[int]] = []
    for m in sorted(meses):
        if tramos and m == tramos[-1][-1] + 1:
            tramos[-1].append(m)
        else:
            tramos.append([m])
    partes: list[str] = []
    for t in tramos:
        if len(t) > 2:
            partes.append(f"{MESES[t[0] - 1]} a {MESES[t[-1] - 1]}")
        else:
            partes.extend(MESES[m - 1] for m in t)
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]


def _cobertura(conn: sqlite3.Connection, desde: str, hasta: str, hoy: date) -> dict:
    """Si el periodo tiene datos, esta en curso o esta incompleto: le faltan dias al comienzo o al final, o solo tiene
    creditos (solo_creditos: sin el libro del mes; se mira en los meses enteros, aunque el periodo sea del 1 a hoy)."""
    r = fila(conn, """SELECT MIN(fecha) AS primero, MAX(fecha) AS ultimo, COUNT(DISTINCT fecha) AS dias
                      FROM movimientos WHERE anulado = 0 AND fecha BETWEEN ? AND ?""", (desde, hasta))
    d0, d1 = date.fromisoformat(desde), date.fromisoformat(hasta)
    fin_mes = f"{hasta[:8]}{calendar.monthrange(d1.year, d1.month)[1]:02d}"
    con_libro = bool(r["dias"]) and bool(_meses_con_libro(conn, desde[:8] + "01", fin_mes))
    salida = {"dias_con_datos": r["dias"], "primero": r["primero"], "ultimo": r["ultimo"], "con_datos": r["dias"] > 0,
              "solo_creditos": r["dias"] > 0 and not con_libro,
              "en_curso": d0 <= hoy <= d1, "futuro": hoy < d0, "incompleto": False, "nota": ""}
    if salida["en_curso"]:
        salida["nota"] = f"en curso, hasta el {hoy.day}"
    elif salida["futuro"]:
        salida["nota"] = "todavía no empieza"
    elif not salida["con_datos"]:
        salida["nota"] = "sin datos"
    elif salida["solo_creditos"]:
        # Sigue con datos: el informe del mes muestra sus créditos y su cartera, con el aviso
        salida["incompleto"] = True
        salida["nota"] = NOTA_SIN_LIBRO
    else:
        p, u = date.fromisoformat(r["primero"]), date.fromisoformat(r["ultimo"])
        if (p - d0).days + (d1 - u).days > DIAS_DE_MARGEN:
            salida["incompleto"] = True
            salida["nota"] = f"con datos solo del {p.day}" if p == u else f"con datos del {p.day} al {u.day}"
    return salida


def banda_mes_cerrado(estado: dict | None) -> str:
    """«Marzo de 2026 está cerrado desde el 3 de abril» (con el año si se cerró en otro año)."""
    if not estado:
        return ""
    texto = f"{nombre_mes(int(estado['anio']), int(estado['mes']))} está cerrado"
    try:
        cerrado = date.fromisoformat(str(estado.get("cerrado_en") or "")[:10])
    except ValueError:
        return texto
    return texto + f" desde el {dia_largo(cerrado, cerrado.year != int(estado['anio']))}"


# ---------------------------------------------------------------------------------------------------------------------
# Informe del mes
# ---------------------------------------------------------------------------------------------------------------------
def _cuentas_del_mes(conn: sqlite3.Connection, desde: str, hasta: str) -> list[dict]:
    cuentas = filas(conn, """
        SELECT cu.id, cu.nombre, cu.tipo, cu.activa, cu.fecha_saldo_inicial,
          COALESCE(SUM(CASE WHEN m.tipo='ingreso' AND m.cuenta_id=cu.id THEN m.valor END), 0) AS ingresos,
          COALESCE(SUM(CASE WHEN m.tipo='egreso' AND m.cuenta_id=cu.id THEN m.valor END), 0) AS egresos,
          COALESCE(SUM(CASE WHEN m.tipo='transferencia' AND m.cuenta_destino_id=cu.id THEN m.valor END), 0) AS entradas,
          COALESCE(SUM(CASE WHEN m.tipo='transferencia' AND m.cuenta_id=cu.id THEN m.valor END), 0) AS salidas,
          COUNT(m.id) AS movimientos
        FROM cuentas cu LEFT JOIN movimientos m
          ON (m.cuenta_id = cu.id OR m.cuenta_destino_id = cu.id) AND m.anulado = 0 AND m.es_credito = 0
             AND m.fecha BETWEEN ? AND ?
        GROUP BY cu.id ORDER BY cu.orden, cu.id""", (desde, hasta))
    salida = []
    for c in cuentas:
        if not c["activa"] and not c["movimientos"]:
            continue
        c["neto"] = c["ingresos"] - c["egresos"] + c["entradas"] - c["salidas"]
        c["entro"] = c["ingresos"] + c["entradas"]
        c["salio"] = c["egresos"] + c["salidas"]
        partida = c.pop("fecha_saldo_inicial") or None
        c["saldo_desde"] = partida
        # REN-04: Bancos y Nequi no cuenta lo anterior al saldo inicial; si esa fecha cae en el mes o despues, el
        # «entro» y el «salio» de aqui no coinciden con los de esa pantalla, y se dice por que
        c["nota"] = (f"Bancos y Nequi cuenta los movimientos desde el {dia_largo(partida)}, cuando se fijó el saldo "
                     "inicial; lo de antes de esa fecha cuenta aquí, pero no en el saldo de esa pantalla."
                     ) if partida and partida > desde else None
        salida.append(c)
    return salida


def _comparacion(conn: sqlite3.Connection, anio: int, mes: int, mes_anterior: dict, hoy: date) -> dict:
    """Con que se compara el estado del mes: el mes anterior entero o, si el mes esta en curso, los mismos dias del
    anterior (del 1 a hoy). {anio, mes, desde, hasta, titulo, rotulo, texto, mismos_dias, incompleto, nota, totales}."""
    a, m = _mes_antes(anio, mes)
    desde, hasta = _rango_mes(a, m)
    ultimo = calendar.monthrange(a, m)[1]
    mismos_dias = (anio, mes) == (hoy.year, hoy.month) and hoy.day < ultimo
    nombre = MESES[m - 1]
    con_anio = f"{nombre} de {a}"
    if mismos_dias:
        hasta = f"{a:04d}-{m:02d}-{hoy.day:02d}"
        totales = _vacio()
        for x in _movs(conn, desde, hasta):
            _acumular(totales, x)
        _cerrar(totales)
        dias = "el día 1" if hoy.day == 1 else f"del 1 al {hoy.day}"
        de = con_anio if a != anio else nombre
        texto = (f"el día 1, frente al mismo día de {de}" if hoy.day == 1
                 else f"{dias}, frente a los mismos días de {de}")
        titulo = f"{con_anio.capitalize()}, {dias}"
    else:
        totales, texto, titulo = mes_anterior, f"frente a {con_anio}", con_anio.capitalize()
    cob = _cobertura(conn, desde, hasta, hoy)
    return {"anio": a, "mes": m, "desde": desde, "hasta": hasta, "titulo": titulo,
            "rotulo": nombre.capitalize() + (f" de {a}" if a != anio else ""), "texto": texto,
            "mismos_dias": mismos_dias, "incompleto": cob["incompleto"], "solo_creditos": cob["solo_creditos"],
            "nota": f"mes incompleto: {cob['nota']}" if cob["incompleto"] else cob["nota"], "totales": totales}


def mensual(conn: sqlite3.Connection, anio: int, mes: int, hoy: date | None = None) -> dict:
    """Informe del mes. Ademas de las claves de siempre (ver el comienzo del modulo):
        comparacion: con que se compara el estado del mes (el anterior, o sus mismos dias si el mes esta en curso)
        dias[]: acumulado (= saldo: lo que queda en el mes hasta ese dia), dia_semana, vendido
        categorias_egreso[] y categorias_venta[]: {id, clave, categoria, valor} (venta: con contado y credito)
        cuentas[]: entro, salio, saldo_desde y nota (REN-04)
        vendido, guias, registros_venta, vendido_guias, dias_trabajados
        cartera_al_cierre {fecha, creditos, valor}: creditos sin pagar al ultimo dia del mes (de cualquier mes); con el
            mes en curso, a hoy (fecha = hoy)
        creditos_sin_pagar {creditos, valor}: de lo vendido a credito en el mes, lo que seguia sin pagar ese mismo dia
        cobertura {con_datos, en_curso, incompleto, nota, ...}; anterior {anio, mes, nombre}
    """
    hoy = _hoy(hoy)
    desde, hasta = _rango_mes(anio, mes)
    movs = _movs(conn, desde, hasta)
    dias: dict[str, dict] = {}
    cat_ing: dict[str, int] = {}
    cat_egr: dict[tuple, int] = {}
    cat_venta: dict[tuple, dict] = {}
    tot = _vacio()
    guias = registros = vendido_guias = 0
    dias_venta: set[str] = set()
    for m in movs:
        d = dias.setdefault(m["fecha"], {"fecha": m["fecha"], **_vacio()})
        _acumular(d, m)
        _acumular(tot, m)
        llave = (m["categoria_id"], m["categoria_clave"], m["categoria"])
        if m["tipo"] == "ingreso" and not m["es_credito"]:
            cat_ing[m["categoria"]] = cat_ing.get(m["categoria"], 0) + m["valor"]
        elif m["tipo"] == "egreso" and not es_entrega(m):
            cat_egr[llave] = cat_egr.get(llave, 0) + m["valor"]
        if _es_venta(m):
            registros += 1
            dias_venta.add(m["fecha"])
            if (m["guia"] or "").strip():
                guias += 1
                vendido_guias += m["valor"]
            cv = cat_venta.setdefault(llave, {"contado": 0, "credito": 0})
            cv["credito" if m["es_credito"] else "contado"] += m["valor"]
    acumulado = 0
    lista = []
    for f in sorted(dias):
        d = _cerrar(dias[f])
        acumulado += d["flujo"]
        d["saldo"] = d["acumulado"] = acumulado
        d["vendido"] = d["ventas"] + d["creditos"]
        d["dia_semana"] = DIAS_SEMANA[date.fromisoformat(f).weekday()]
        lista.append(d)
    a_ant, m_ant = _mes_antes(anio, mes)
    prev = _vacio()
    for m in _movs(conn, *_rango_mes(a_ant, m_ant)):
        _acumular(prev, m)
    # La cartera y lo que falta por pagar se miden al último día; con el mes en curso, hoy (ese día no ha llegado)
    corte = hoy.isoformat() if desde <= hoy.isoformat() < hasta else hasta
    sin_pagar = fila(conn, f"""SELECT COUNT(*) AS n, COALESCE(SUM({_SALDO_AL}), 0) AS v FROM movimientos m
                               WHERE {_SIN_PAGAR_AL} AND m.fecha >= :desde""", {"corte": corte, "desde": desde})

    def _orden(item):
        return (-item["valor"], item["categoria"] == SIN_CATEGORIA, item["categoria"])

    _cerrar(prev)
    return {
        "anio": anio, "mes": mes, "nombre_mes": MESES[mes - 1], "titulo": nombre_mes(anio, mes),
        "desde": desde, "hasta": hasta,
        "dias": lista, "totales": _cerrar(tot), "mes_anterior": prev,
        "anterior": {"anio": a_ant, "mes": m_ant, "nombre": MESES[m_ant - 1], "titulo": nombre_mes(a_ant, m_ant)},
        "comparacion": _comparacion(conn, anio, mes, prev, hoy),
        "categorias_ingreso": sorted(({"categoria": k, "valor": v} for k, v in cat_ing.items()), key=lambda x: -x["valor"]),
        "categorias_egreso": sorted(({"id": k[0], "clave": k[1], "categoria": k[2], "valor": v}
                                     for k, v in cat_egr.items()), key=_orden),
        "categorias_venta": sorted(({"id": k[0], "clave": k[1], "categoria": k[2], "valor": v["contado"] + v["credito"],
                                     **v} for k, v in cat_venta.items()), key=_orden),
        "cuentas": _cuentas_del_mes(conn, desde, hasta),
        "vendido": tot["ventas"] + tot["creditos"], "guias": guias, "registros_venta": registros,
        "vendido_guias": vendido_guias, "dias_trabajados": len(dias_venta),
        "cartera_al_cierre": cartera_al(conn, corte),
        "creditos_sin_pagar": {"creditos": sin_pagar["n"], "valor": sin_pagar["v"]},
        "cobertura": _cobertura(conn, desde, hasta, hoy),
    }


def anual(conn: sqlite3.Connection, anio: int, hoy: date | None = None) -> dict:
    """Los doce meses (con_datos: si el mes tiene algun movimiento) y los gastos por categoria de cada mes.
    con_libro: si el mes tiene algo que no es credito. Un mes que ya paso con datos y sin libro (solo creditos) lleva
    nota (NOTA_SIN_LIBRO): de el solo cuenta lo vendido a credito; lo demas va con «—». nota_sin_libro: el aviso."""
    hoy = _hoy(hoy)
    meses = [{"mes": i + 1, "nombre": MESES[i], **_vacio(), "con_datos": False, "con_libro": False, "nota": ""}
             for i in range(12)]
    tot = _vacio()
    cats: dict[tuple, dict] = {}
    for m in _movs(conn, f"{anio}-01-01", f"{anio}-12-31"):
        i = int(m["fecha"][5:7]) - 1
        meses[i]["con_datos"] = True
        if not m["es_credito"]:
            meses[i]["con_libro"] = True
        _acumular(meses[i], m)
        _acumular(tot, m)
        if m["tipo"] == "egreso" and not es_entrega(m):
            c = cats.setdefault((m["categoria_id"], m["categoria"]), {"id": m["categoria_id"], "clave": m["categoria_clave"],
                                                                    "categoria": m["categoria"], "meses": [0] * 12,
                                                                    "total": 0})
            c["meses"][i] += m["valor"]
            c["total"] += m["valor"]
    sin_libro = []
    for x in meses:
        _cerrar(x)
        x["vendido"] = x["ventas"] + x["creditos"]
        # El mes en curso todavía se está registrando: no se marca
        if x["con_datos"] and not x["con_libro"] and (anio, x["mes"]) < (hoy.year, hoy.month):
            x["nota"] = NOTA_SIN_LIBRO
            sin_libro.append(x["mes"])
        else:
            x["con_libro"] = x["con_datos"]
    nota = ""
    if sin_libro:
        texto = _meses_texto(sin_libro).capitalize()
        nota = (f"{texto} tiene solo créditos, sin el libro del mes: sus demás cifras van con «—»." if len(sin_libro) == 1
                else f"{texto} tienen solo créditos, sin el libro de esos meses: sus demás cifras van con «—».")
    return {"anio": anio, "meses": meses, "totales": _cerrar(tot), "nota_sin_libro": nota,
            "categorias_gasto": sorted(cats.values(), key=lambda c: (-c["total"], c["categoria"]))}


def anios_con_datos(conn: sqlite3.Connection) -> list[int]:
    return [int(r[0]) for r in conn.execute(
        "SELECT DISTINCT substr(fecha, 1, 4) FROM movimientos WHERE anulado = 0 ORDER BY 1 DESC").fetchall()]


# ---------------------------------------------------------------------------------------------------------------------
# Comparativo (F17)
# ---------------------------------------------------------------------------------------------------------------------
def _cifras(conn: sqlite3.Connection, desde: str, hasta: str) -> dict:
    t = _vacio()
    guias = vendido_guias = 0
    dias: set[str] = set()
    por_cuenta: dict = {}
    por_dia: dict[int, dict] = {}
    for m in _movs(conn, desde, hasta):
        _acumular(t, m)
        if not _es_venta(m):
            continue
        dias.add(m["fecha"])
        if (m["guia"] or "").strip():
            guias += 1
            vendido_guias += m["valor"]
        clave = "credito" if m["es_credito"] else m["cuenta_id"]
        por_cuenta[clave] = por_cuenta.get(clave, 0) + m["valor"]
        x = por_dia.setdefault(date.fromisoformat(m["fecha"]).weekday(), {"dias": set(), "vendido": 0})
        x["dias"].add(m["fecha"])
        x["vendido"] += m["valor"]
    _cerrar(t)
    vendido = t["ventas"] + t["creditos"]
    return {
        "vendido": vendido, "recibido": t["ingresos"], "gastos": t["gastos"], "entregas": t["retiros"],
        "utilidad": t["neto"], "guias": guias,
        "promedio_guia": round(vendido_guias / guias) if guias else None,
        "dias_trabajados": len(dias),
        "venta_por_dia": round(vendido / len(dias)) if dias else None,
        "parte_credito": t["creditos"] / vendido if vendido else None,
        "cartera": cartera_al(conn, hasta)["valor"],
        "_creditos": t["creditos"], "_vendido_guias": vendido_guias, "_por_cuenta": por_cuenta, "_por_dia": por_dia,
    }


def _promedio(lista: list[dict]) -> dict:
    """Promedio de varios meses: lo que es suma, el promedio; lo que es razon, la razon de las sumas."""
    n = len(lista)
    if not n:
        return {clave: None for clave, *_ in FILAS_COMPARATIVO}
    suma = {k: sum(x[k] for x in lista) for k in ("vendido", "recibido", "gastos", "entregas", "utilidad", "guias",
                                                  "dias_trabajados", "cartera", "_creditos", "_vendido_guias")}
    return {
        "vendido": round(suma["vendido"] / n), "recibido": round(suma["recibido"] / n),
        "gastos": round(suma["gastos"] / n), "entregas": round(suma["entregas"] / n),
        "utilidad": round(suma["utilidad"] / n), "guias": round(suma["guias"] / n),
        "promedio_guia": round(suma["_vendido_guias"] / suma["guias"]) if suma["guias"] else None,
        "dias_trabajados": round(suma["dias_trabajados"] / n),
        "venta_por_dia": round(suma["vendido"] / suma["dias_trabajados"]) if suma["dias_trabajados"] else None,
        "parte_credito": suma["_creditos"] / suma["vendido"] if suma["vendido"] else None,
        "cartera": round(suma["cartera"] / n),
    }


def comparativo(conn: sqlite3.Connection, anio: int, mes: int, hoy: date | None = None) -> dict:
    """Este mes frente al mes anterior, al mismo mes del año pasado y al promedio de los seis meses anteriores.
    Si el mes esta en curso, todos se cortan en el mismo dia (del 1 a hoy): asi no se ve una caida que no es.
    El promedio usa los meses completos; si ninguno lo esta, los que tengan datos (y lo dice)."""
    hoy = _hoy(hoy)
    en_curso = (anio, mes) == (hoy.year, hoy.month)
    corte = hoy.day if en_curso else None

    def rango(a: int, m: int) -> tuple[str, str]:
        ultimo = calendar.monthrange(a, m)[1]
        fin = min(corte, ultimo) if corte else ultimo
        return f"{a:04d}-{m:02d}-01", f"{a:04d}-{m:02d}-{fin:02d}"

    def columna(clave: str, rotulo: str, a: int, m: int) -> tuple[dict, dict]:
        desde, hasta = rango(a, m)
        cob = _cobertura(conn, desde, hasta, hoy)
        nota = cob["nota"]
        if cob["incompleto"]:
            nota = f"mes incompleto: {nota}"
        # Un mes con solo créditos (sin el libro del mes) no se compara: va con «—» y su nota, y no entra en el promedio
        con_datos = cob["con_datos"] and (clave == "este" or not cob["solo_creditos"])
        col = {"clave": clave, "rotulo": rotulo, "titulo": nombre_mes(a, m), "anio": a, "mes": m, "desde": desde,
               "hasta": hasta, "con_datos": con_datos, "solo_creditos": cob["solo_creditos"],
               "incompleto": cob["incompleto"], "en_curso": cob["en_curso"], "nota": nota}
        return col, _cifras(conn, desde, hasta)

    columnas, cifras = [], {}
    for clave, rotulo, (a, m) in (("este", "Este mes", (anio, mes)),
                                  ("anterior", "Mes anterior", _mes_antes(anio, mes)),
                                  ("anio_pasado", "Mismo mes del año pasado", (anio - 1, mes))):
        col, cif = columna(clave, rotulo, a, m)
        columnas.append(col)
        cifras[clave] = cif

    # Promedio de los seis meses anteriores
    seis = []
    for n in range(1, 7):
        a, m = _mes_antes(anio, mes, n)
        col, cif = columna("", "", a, m)
        seis.append((col, cif))
    con_datos = [(c, x) for c, x in seis if c["con_datos"]]
    completos = [(c, x) for c, x in con_datos if not c["incompleto"]]
    usados = completos or con_datos
    # Los meses con solo créditos (sin el libro) quedan fuera, como si no tuvieran datos, y se dice
    sin_libro = [c for c, _ in seis if c["solo_creditos"]]
    k_libro = len(sin_libro)
    if not usados:
        nota = (f"{k_libro} {'mes' if k_libro == 1 else 'meses'} con solo créditos, sin el libro" if k_libro
                else "sin datos")
    elif completos:
        nota = f"{len(usados)} {'mes completo' if len(usados) == 1 else 'meses completos'}"
        fuera = []
        if len(con_datos) > len(completos):
            k = len(con_datos) - len(completos)
            fuera.append(f"{k} {'incompleto' if k == 1 else 'incompletos'}")
        if k_libro:
            fuera.append(f"{k_libro} con solo créditos")
        if fuera:
            nota += "; sin contar " + " ni ".join(fuera)
    else:
        nota = (f"{len(usados)} {'mes' if len(usados) == 1 else 'meses'} con datos, "
                f"{'incompleto' if len(usados) == 1 else 'incompletos'}")
        if k_libro:
            nota += f"; sin contar {k_libro} con solo créditos"
    primero, ultimo = seis[-1][0], seis[0][0]
    columnas.append({"clave": "promedio", "rotulo": "Promedio de los últimos seis meses",
                     "titulo": f"{MESES[primero['mes'] - 1].capitalize()} de {primero['anio']} a "
                               f"{MESES[ultimo['mes'] - 1]} de {ultimo['anio']}",
                     "desde": primero["desde"], "hasta": ultimo["hasta"], "con_datos": bool(usados),
                     "solo_creditos": False, "incompleto": bool(usados) and not completos, "en_curso": False,
                     "nota": nota, "meses_con_datos": len(con_datos), "meses_usados": [c["titulo"] for c, _ in usados],
                     "meses_sin_libro": [c["titulo"] for c in sin_libro]})
    cifras["promedio"] = _promedio([x for _, x in usados])

    filas_ = []
    for clave, concepto, formato, nota_fila in FILAS_COMPARATIVO:
        valores = {}
        for col in columnas:
            c = col["clave"]
            valores[c] = cifras[c][clave] if (col["con_datos"] or c == "este") else None
        filas_.append({"clave": clave, "concepto": concepto, "formato": formato, "nota": nota_fila, "valores": valores})

    # Por dia de la semana: este mes frente a los meses que usa el promedio (nunca uno con solo créditos)
    ref_dia: dict[int, dict] = {}
    for _, x in usados:
        for wd, v in x["_por_dia"].items():
            r = ref_dia.setdefault(wd, {"dias": set(), "vendido": 0})
            r["dias"] |= v["dias"]
            r["vendido"] += v["vendido"]

    def resumen_dia(v: dict | None) -> dict | None:
        if not v or not v["dias"]:
            return None
        n = len(v["dias"])
        return {"dias": n, "vendido": v["vendido"], "promedio": round(v["vendido"] / n)}

    por_dia = []
    for wd in range(7):
        este, ref = resumen_dia(cifras["este"]["_por_dia"].get(wd)), resumen_dia(ref_dia.get(wd))
        if este or ref:
            por_dia.append({"dia": DIAS_SEMANA[wd], "este": este, "referencia": ref})

    # Por forma de pago: lo vendido en cada cuenta y a credito, este mes y el anterior
    pago = []
    vend_este, vend_ant = cifras["este"]["vendido"], cifras["anterior"]["vendido"]
    for c in filas(conn, "SELECT id, nombre, clave, activa FROM cuentas ORDER BY orden, id"):
        este = cifras["este"]["_por_cuenta"].get(c["id"], 0)
        ant = cifras["anterior"]["_por_cuenta"].get(c["id"], 0)
        if c["activa"] or este or ant:
            pago.append({"clave": c["clave"] or f"cuenta{c['id']}", "nombre": c["nombre"], "este": este, "anterior": ant})
    pago.append({"clave": "credito", "nombre": "A crédito", "este": cifras["este"]["_por_cuenta"].get("credito", 0),
                 "anterior": cifras["anterior"]["_por_cuenta"].get("credito", 0)})
    # El mes anterior con solo créditos (sin el libro) no se compara: va con «—», como en la tabla
    ant_sin_libro = columnas[1]["solo_creditos"]
    for p in pago:
        p["parte_este"] = p["este"] / vend_este if vend_este else None
        p["parte_anterior"] = p["anterior"] / vend_ant if vend_ant and not ant_sin_libro else None
        if ant_sin_libro:
            p["anterior"] = None

    # Acumulado del año frente al mismo periodo del año anterior
    desde_a, hasta_a = f"{anio:04d}-01-01", columnas[0]["hasta"]
    h = date.fromisoformat(hasta_a)
    hasta_ant = date(h.year - 1, h.month, min(h.day, calendar.monthrange(h.year - 1, h.month)[1])).isoformat()
    acu_este, acu_ant = _cifras(conn, desde_a, hasta_a), _cifras(conn, f"{anio - 1:04d}-01-01", hasta_ant)
    # Sin movimientos el año anterior en ese periodo, la columna va vacía («—»), no en $ 0
    con_ant = _cobertura(conn, f"{anio - 1:04d}-01-01", hasta_ant, hoy)["con_datos"]
    nota_acu = f"del 1 de enero al {dia_largo(hasta_a, False)}, frente al mismo período de {anio - 1}"
    if not con_ant:
        nota_acu += " (sin datos)"
    # Los meses ya terminados sin su libro (solo créditos o nada): las cifras de ese año se quedan cortas, y se dice
    sin_libro_acu = {}
    for a_, hasta_x, hay in ((anio, hasta_a, True), (anio - 1, hasta_ant, con_ant)):
        ultimo_mes = int(hasta_x[5:7])
        fin = f"{hasta_x[:8]}{calendar.monthrange(a_, ultimo_mes)[1]:02d}"
        con_libro = _meses_con_libro(conn, f"{a_:04d}-01-01", fin)
        faltan = [x for x in range(1, ultimo_mes + 1)
                  if (a_, x) not in con_libro and (a_, x) < (hoy.year, hoy.month)] if hay else []
        sin_libro_acu[a_] = faltan
        if faltan:
            nota_acu += f"; {a_} no tiene el libro de {_meses_texto(faltan)}"
    acumulado = {
        "desde": desde_a, "hasta": hasta_a, "desde_anterior": f"{anio - 1:04d}-01-01", "hasta_anterior": hasta_ant,
        "anio_anterior": anio - 1, "con_datos_anterior": con_ant, "meses_sin_libro": sin_libro_acu,
        "nota": nota_acu,
        "filas": [{"clave": k, "concepto": c, "este": acu_este[k], "anterior": acu_ant[k] if con_ant else None}
                  for k, c, *_ in FILAS_COMPARATIVO[:5]],
    }
    return {
        "anio": anio, "mes": mes, "nombre_mes": MESES[mes - 1], "titulo": nombre_mes(anio, mes),
        "en_curso": en_curso, "corte": corte, "nota": f"del 1 al {corte} de cada mes" if en_curso else "",
        "columnas": columnas, "filas": filas_,
        "por_dia_semana": por_dia, "referencia_semana": columnas[3]["titulo"],
        "por_forma_pago": pago, "acumulado_anio": acumulado,
    }


# ---------------------------------------------------------------------------------------------------------------------
# Pagos por persona (F09)
# ---------------------------------------------------------------------------------------------------------------------
def beneficiarios(conn: sqlite3.Connection, anio: int, mes: int | None = None) -> dict:
    """Gastos con «Pagado a» (tercero) del mes o del año, por persona, con su detalle. Las entregas a la propietaria
    no son pagos a personas. Lo que no tiene a quien se le pago, aparte (sin_beneficiario)."""
    desde, hasta = _rango_mes(anio, mes) if mes else (f"{anio:04d}-01-01", f"{anio:04d}-12-31")
    movs = filas(conn, """
        SELECT m.id, m.fecha, m.valor, m.descripcion, m.comprobante, m.origen, m.tercero_id, m.tipo,
               t.nombre AS tercero, t.tipo AS tercero_tipo, k.clave AS categoria_clave,
               COALESCE(k.nombre, 'Sin categoría') AS categoria, cu.nombre AS cuenta
        FROM movimientos m
        LEFT JOIN terceros t ON t.id = m.tercero_id
        LEFT JOIN categorias k ON k.id = m.categoria_id
        LEFT JOIN cuentas cu ON cu.id = m.cuenta_id
        WHERE m.tipo = 'egreso' AND m.anulado = 0 AND m.fecha BETWEEN ? AND ?
        ORDER BY m.fecha, m.id""", (desde, hasta))
    personas: dict[int, dict] = {}
    sin = {"n": 0, "total": 0}
    sin_por_cat: dict[str, dict] = {}
    total = 0
    for m in movs:
        if es_entrega(m):
            continue
        total += m["valor"]
        if not m["tercero_id"]:
            sin["n"] += 1
            sin["total"] += m["valor"]
            c = sin_por_cat.setdefault(m["categoria"], {"categoria": m["categoria"], "n": 0, "total": 0})
            c["n"] += 1
            c["total"] += m["valor"]
            continue
        p = personas.setdefault(m["tercero_id"], {"tercero_id": m["tercero_id"], "nombre": m["tercero"],
                                                  "tipo": m["tercero_tipo"], "total": 0, "n": 0, "primera": m["fecha"],
                                                  "ultima": m["fecha"], "_cats": {}, "detalle": []})
        p["total"] += m["valor"]
        p["n"] += 1
        p["ultima"] = m["fecha"]
        p["_cats"][m["categoria"]] = p["_cats"].get(m["categoria"], 0) + m["valor"]
        p["detalle"].append({"id": m["id"], "fecha": m["fecha"], "descripcion": m["descripcion"],
                             "categoria": m["categoria"], "cuenta": m["cuenta"], "comprobante": m["comprobante"],
                             "valor": m["valor"]})
    lista = sorted(personas.values(), key=lambda p: (-p["total"], p["nombre"] or ""))
    for p in lista:
        p["categorias"] = [c for c, _ in sorted(p.pop("_cats").items(), key=lambda x: -x[1])]
    return {"anio": anio, "mes": mes, "desde": desde, "hasta": hasta,
            "titulo": nombre_mes(anio, mes) if mes else str(anio),
            "total_gastos": total, "total_con_beneficiario": total - sin["total"], "personas": lista,
            "sin_beneficiario": sin,
            "sin_beneficiario_por_categoria": sorted(sin_por_cat.values(), key=lambda c: -c["total"])}


# ---------------------------------------------------------------------------------------------------------------------
# Consecutivo de comprobantes del mes (F19)
# ---------------------------------------------------------------------------------------------------------------------
_NUMERO = re.compile(r"[0-9]{1,9}")


def _clase(m: dict) -> str:
    if m["tipo"] == "transferencia":
        return "traslado"
    if m["tipo"] == "egreso":
        return "entrega" if es_entrega(m) else "gasto"
    return "pago de crédito" if m["categoria_clave"] == "recaudo" and not m["es_credito"] else "venta"


def _clave_numero(texto: str) -> str:
    """«0042» y «42» son el mismo comprobante (como en la caja, services/comprobantes.py)."""
    return str(int(texto)) if _NUMERO.fullmatch(texto) else texto


def _serie(conn: sqlite3.Connection, tipo: str, desde: str, hasta: str) -> dict:
    """Una serie de numeros en el mes: la de los comprobantes de egreso (tipo egreso) o la de los recibos de caja (tipo
    ingreso). Cada una es un talonario distinto y sus numeros se cruzan: no se mezclan."""
    movs = filas(conn, """
        SELECT m.id, m.fecha, m.tipo, m.es_credito, m.valor, m.anulado, TRIM(m.comprobante) AS numero, m.descripcion,
               m.origen, k.clave AS categoria_clave, COALESCE(k.nombre, 'Sin categoría') AS categoria,
               t.nombre AS tercero
        FROM movimientos m
        LEFT JOIN categorias k ON k.id = m.categoria_id
        LEFT JOIN terceros t ON t.id = m.tercero_id
        WHERE m.tipo = ? AND m.fecha BETWEEN ? AND ? AND TRIM(COALESCE(m.comprobante, '')) <> ''
        ORDER BY m.anulado, m.fecha, m.id""", (tipo, desde, hasta))
    grupos: dict[str, dict] = {}
    for m in movs:
        clave = _clave_numero(m["numero"])
        if m["anulado"] and clave in grupos and not grupos[clave]["anulado"]:
            continue            # anulado y vuelto a registrar: cuenta el vigente
        g = grupos.setdefault(clave, {"numero": m["numero"], "fechas": [], "renglones": 0, "valor": 0, "detalle": [],
                                      "clases": [], "movimientos": [], "otras_fechas": [], "anulado": bool(m["anulado"])})
        if m["fecha"] not in g["fechas"]:
            g["fechas"].append(m["fecha"])
        g["renglones"] += 1
        g["valor"] += m["valor"]
        g["movimientos"].append(m["id"])
        texto = m["descripcion"] or m["tercero"] or m["categoria"]
        if texto and texto not in g["detalle"]:
            g["detalle"].append(texto)
        clase = _clase(m)
        if clase not in g["clases"]:
            g["clases"].append(clase)
    vigentes = {c for c, g in grupos.items() if not g["anulado"]}
    if vigentes:
        # El mismo numero en otro mes, en la misma serie y vigente (con o sin ceros a la izquierda)
        for r in filas(conn, """SELECT DISTINCT TRIM(comprobante) AS numero, fecha FROM movimientos
                                WHERE tipo = ? AND anulado = 0 AND comprobante IS NOT NULL
                                  AND TRIM(comprobante) <> '' AND fecha NOT BETWEEN ? AND ?
                                ORDER BY fecha""", (tipo, desde, hasta)):
            clave = _clave_numero(r["numero"])
            if clave in vigentes and r["fecha"] not in grupos[clave]["otras_fechas"]:
                grupos[clave]["otras_fechas"].append(r["fecha"])
    numericos, otros = [], []
    for clave, g in grupos.items():
        g["otras_fechas"] = g["otras_fechas"][:5]
        if g.pop("anulado"):
            g["estado"] = "anulado"
        elif len(g["fechas"]) > 1 or g["otras_fechas"]:
            g["estado"] = "repetido"
        elif g["renglones"] > 1:
            g["estado"] = "varios"
        else:
            g["estado"] = "normal"
        g["fecha"] = g["fechas"][0]
        (numericos if _NUMERO.fullmatch(clave) else otros).append(g)
    numericos.sort(key=lambda g: int(g["numero"]))
    otros.sort(key=lambda g: (g["fecha"], g["numero"]))
    saltos = []
    unicos = [int(g["numero"]) for g in numericos]
    for a, b in zip(unicos, unicos[1:]):
        if b - a > 1:
            saltos.append({"desde": a + 1, "hasta": b - 1, "cantidad": b - a - 1, "grande": b - a - 1 > SALTO_GRANDE})
    corrientes = [s for s in saltos if not s["grande"]]
    # La serie del talonario: el tramo con mas numeros entre saltos grandes (lo demas, «aparte»: otra libreta o un
    # numero mal escrito). primero/ultimo siguen siendo el menor y el mayor.
    tramos: list[list[int]] = []
    for n in unicos:
        if tramos and n - tramos[-1][-1] - 1 <= SALTO_GRANDE:
            tramos[-1].append(n)
        else:
            tramos.append([n])
    serie = max(tramos, key=len) if tramos else []

    def cuantos(estado: str) -> int:
        return sum(1 for g in numericos if g["estado"] == estado)

    return {"items": numericos, "otros": otros, "saltos": saltos,
            "resumen": {"primero": unicos[0] if unicos else None, "ultimo": unicos[-1] if unicos else None,
                        "serie_desde": serie[0] if serie else None, "serie_hasta": serie[-1] if serie else None,
                        "aparte": len(unicos) - len(serie),
                        "usados": len(unicos), "faltan": sum(s["cantidad"] for s in corrientes),
                        "repetidos": cuantos("repetido"), "varios": cuantos("varios"), "anulados": cuantos("anulado"),
                        "saltos": len(corrientes), "saltos_grandes": len(saltos) - len(corrientes)}}


def comprobantes(conn: sqlite3.Connection, anio: int, mes: int) -> dict:
    """El consecutivo de los comprobantes de egreso del mes (gastos y entregas: el talonario cuyo numero siguiente
    propone la caja), en orden, con los saltos (numeros que no aparecen), los repetidos en otro dia (del mes o de otro
    mes), los que cubren varios renglones del mismo dia (eso es normal) y los anulados (su papel se uso: no faltan).
    `recibos` trae lo mismo para los recibos de caja (ventas y pagos con numero): son otro talonario.
    saltos[]: {desde, hasta, cantidad, grande}; un salto «grande» (mas de SALTO_GRANDE numeros) no cuenta en
    resumen.faltan ni en resumen.saltos: se cuenta aparte en resumen.saltos_grandes. resumen.serie_desde y
    serie_hasta: el tramo del talonario (el mas largo entre saltos grandes); resumen.aparte: los numeros fuera de el.
    egresos_sin_comprobante: {n, total, gastos{n, total}, entregas{n, total}}: los egresos del mes sin numero, con los
    gastos y las entregas a la propietaria por separado (las entregas no son gastos). La entrega que crea el cierre de
    la caja no cuenta: nace sin numero y no tiene papel."""
    desde, hasta = _rango_mes(anio, mes)
    sin_numero = {r["clase"]: r for r in filas(conn, """
        SELECT CASE WHEN COALESCE(k.clave, '') = 'propietaria' THEN 'entregas' ELSE 'gastos' END AS clase,
               COUNT(*) AS n, COALESCE(SUM(m.valor), 0) AS total
        FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
        WHERE m.tipo = 'egreso' AND m.anulado = 0 AND m.fecha BETWEEN ? AND ? AND TRIM(COALESCE(m.comprobante, '')) = ''
          AND COALESCE(m.origen, '') <> 'cierre'
        GROUP BY clase""", (desde, hasta))}
    partes = {c: {"n": sin_numero[c]["n"] if c in sin_numero else 0,
                  "total": sin_numero[c]["total"] if c in sin_numero else 0} for c in ("gastos", "entregas")}
    return {
        "anio": anio, "mes": mes, "desde": desde, "hasta": hasta, "titulo": nombre_mes(anio, mes),
        **_serie(conn, "egreso", desde, hasta),
        "egresos_sin_comprobante": {"n": partes["gastos"]["n"] + partes["entregas"]["n"],
                                    "total": partes["gastos"]["total"] + partes["entregas"]["total"], **partes},
        "recibos": _serie(conn, "ingreso", desde, hasta),
    }


# ---------------------------------------------------------------------------------------------------------------------
# Relacion de entregas a la propietaria (F12, documento para firmar)
# ---------------------------------------------------------------------------------------------------------------------
def entregas(conn: sqlite3.Connection, desde: str, hasta: str) -> dict:
    """Entregas a la propietaria entre dos fechas (las mismas que el informe resta como «Entregas»): egresos con
    categoria propietaria o que salieron al cerrar la caja. {desde, hasta, periodo, items[{id, fecha, detalle, cuenta,
    comprobante, valor, de_cierre}], n, total, por_cuenta[{cuenta, n, valor}]}."""
    movs = filas(conn, """
        SELECT m.id, m.fecha, m.tipo, m.valor, m.descripcion, m.comprobante, m.origen, k.clave AS categoria_clave,
               COALESCE(cu.nombre, 'Sin cuenta') AS cuenta
        FROM movimientos m
        LEFT JOIN categorias k ON k.id = m.categoria_id
        LEFT JOIN cuentas cu ON cu.id = m.cuenta_id
        WHERE m.tipo = 'egreso' AND m.anulado = 0 AND m.fecha BETWEEN ? AND ?
          AND (k.clave = 'propietaria' OR m.origen = 'cierre')
        ORDER BY m.fecha, m.id""", (desde, hasta))
    items, cuentas = [], {}
    for m in movs:
        de_cierre = m["origen"] == "cierre"
        detalle = (m["descripcion"] or "").strip() or ("Entrega al cerrar la caja" if de_cierre
                                                       else "Entrega a la propietaria")
        items.append({"id": m["id"], "fecha": m["fecha"], "detalle": detalle, "cuenta": m["cuenta"],
                      "comprobante": (m["comprobante"] or "").strip(), "valor": m["valor"], "de_cierre": de_cierre})
        c = cuentas.setdefault(m["cuenta"], {"cuenta": m["cuenta"], "n": 0, "valor": 0})
        c["n"] += 1
        c["valor"] += m["valor"]
    return {"desde": desde, "hasta": hasta, "periodo": periodo_texto(desde, hasta), "items": items, "n": len(items),
            "total": sum(i["valor"] for i in items),
            "por_cuenta": sorted(cuentas.values(), key=lambda c: (-c["valor"], c["cuenta"]))}


# ---------------------------------------------------------------------------------------------------------------------
# Revision antes de cerrar el mes (F14)
# ---------------------------------------------------------------------------------------------------------------------
def _lista_dias(fechas: list[str]) -> str:
    """«3 y 20 de marzo», «2, 3 y 20 de marzo»; si son muchos, los primeros y «…»."""
    dias = [str(date.fromisoformat(f).day) for f in fechas]
    mes = MESES[date.fromisoformat(fechas[0]).month - 1]
    if len(dias) > 8:
        return ", ".join(dias[:8]) + f" y {len(dias) - 8} más, de {mes}"
    texto = dias[0] if len(dias) == 1 else ", ".join(dias[:-1]) + " y " + dias[-1]
    return f"{texto} de {mes}"


def revision(conn: sqlite3.Connection, anio: int, mes: int, hoy: date | None = None) -> dict:
    """Lo que conviene revisar antes de cerrar el mes. Cada punto: {clave, titulo, estado ('bien', 'aviso' o 'info'),
    texto, n, valor, detalle, enlace, enlace_texto}. Ninguno impide cerrar: la administradora decide."""
    hoy = _hoy(hoy)
    desde, hasta = _rango_mes(anio, mes)
    nombre = nombre_mes(anio, mes)
    estado = periodos.estado_mes(conn, anio, mes)
    if estado:
        estado["banda"] = banda_mes_cerrado(estado)
    termino = (anio, mes) < (hoy.year, hoy.month)
    motivo = None
    if estado:
        motivo = f"{estado['banda']}."
    elif not termino:
        a, m = _mes_antes(anio, mes, -1)
        motivo = f"{nombre} se puede cerrar desde el 1 de {MESES[m - 1]} de {a}."
    items = []

    # 1. Dias con movimientos registrados en el programa y la caja sin cerrar (lo importado ya viene cerrado)
    dias = filas(conn, """
        SELECT m.fecha, COUNT(*) AS registros,
               COALESCE(SUM(CASE WHEN m.tipo = 'ingreso' AND (m.es_credito = 1 OR COALESCE(k.clave, '') <> 'recaudo')
                                 THEN m.valor ELSE 0 END), 0) AS vendido
        FROM movimientos m
        LEFT JOIN categorias k ON k.id = m.categoria_id
        LEFT JOIN cierres c ON c.fecha = m.fecha
        WHERE m.fecha BETWEEN ? AND ? AND m.anulado = 0 AND m.importacion_id IS NULL AND COALESCE(c.cerrado, 0) = 0
        GROUP BY m.fecha ORDER BY m.fecha""", (desde, hasta))
    items.append({
        "clave": "dias_sin_cerrar", "titulo": "Cajas sin cerrar",
        "estado": "aviso" if dias else "bien",
        "texto": (f"La caja de {cantidad(len(dias), 'día', 'días')} quedó sin cerrar: "
                  f"{_lista_dias([d['fecha'] for d in dias])}." if dias
                  else "Todos los días con movimientos tienen la caja cerrada."),
        "n": len(dias), "valor": sum(d["vendido"] for d in dias), "detalle": dias,
        "enlace": f"/caja/{dias[0]['fecha']}" if dias else None,
        "enlace_texto": "Ir a la caja" if dias else None,
    })

    # 2. Gastos sin clasificar: sin categoria o en las categorias comodin
    marcas = ", ".join("?" * len(CATEGORIAS_COMODIN))
    sin_clasificar = filas(conn, f"""
        SELECT COALESCE(k.nombre, 'Sin categoría') AS categoria, COUNT(*) AS n, SUM(m.valor) AS valor
        FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
        WHERE m.tipo = 'egreso' AND m.anulado = 0 AND m.fecha BETWEEN ? AND ?
          AND NOT (m.origen = 'cierre' OR COALESCE(k.clave, '') = 'propietaria')
          AND (m.categoria_id IS NULL OR k.clave IN ({marcas}))
        GROUP BY k.id ORDER BY valor DESC""", (desde, hasta, *CATEGORIAS_COMODIN))
    n = sum(c["n"] for c in sin_clasificar)
    valor = sum(c["valor"] for c in sin_clasificar)
    nombres_comodin = [r["nombre"] for r in filas(
        conn, f"SELECT nombre FROM categorias WHERE clave IN ({marcas}) ORDER BY nombre", CATEGORIAS_COMODIN)]
    donde = unir_con_o([f"«{x}»" for x in nombres_comodin])
    items.append({
        "clave": "gastos_sin_clasificar", "titulo": "Gastos sin clasificar",
        "estado": "aviso" if n else "bien",
        "texto": (f"{cantidad(n, 'gasto', 'gastos')} por {pesos(valor)} "
                  f"{'está' if n == 1 else 'están'} sin categoría o en {donde}." if n
                  else "Todos los gastos tienen una categoría propia."),
        "n": n, "valor": valor, "detalle": sin_clasificar,
        # con las fechas del mes: sin ellas, Clasificar gastos abre el mes en curso
        "enlace": f"/movimientos/clasificar?desde={desde}&hasta={hasta}" if n else None,
        "enlace_texto": "Clasificar gastos" if n else None,
    })

    # 3. Gastos altos sin soporte (desde aviso_soporte_desde; 0 = no se revisa)
    umbral = claves_config.leer_entero(conn, "aviso_soporte_desde")
    if umbral > 0:
        sin_soporte = filas(conn, """
            SELECT m.id, m.fecha, m.valor, m.descripcion, COALESCE(k.nombre, 'Sin categoría') AS categoria
            FROM movimientos m LEFT JOIN categorias k ON k.id = m.categoria_id
            WHERE m.tipo = 'egreso' AND m.anulado = 0 AND m.valor >= ? AND m.fecha BETWEEN ? AND ?
              AND NOT (m.origen = 'cierre' OR COALESCE(k.clave, '') = 'propietaria')
              AND NOT EXISTS (SELECT 1 FROM adjuntos a WHERE a.movimiento_id = m.id AND a.borrado_en IS NULL)
            ORDER BY m.valor DESC, m.fecha""", (umbral, desde, hasta))
        n = len(sin_soporte)
        items.append({
            "clave": "gastos_sin_soporte", "titulo": "Gastos altos sin soporte",
            "estado": "aviso" if n else "bien",
            "texto": (f"{cantidad(n, 'gasto', 'gastos')} desde {pesos(umbral)} "
                      f"{'no tiene' if n == 1 else 'no tienen'} soporte: {pesos(sum(x['valor'] for x in sin_soporte))}."
                      if n else f"Los gastos desde {pesos(umbral)} tienen su soporte."),
            "n": n, "valor": sum(x["valor"] for x in sin_soporte), "detalle": sin_soporte[:20],
            "enlace": (f"/movimientos?tipo=gasto&soporte=sin&valor_min={umbral}&desde={desde}&hasta={hasta}"
                       if n else None),
            "enlace_texto": "Ver los gastos" if n else None,
        })
    else:
        items.append({"clave": "gastos_sin_soporte", "titulo": "Gastos altos sin soporte", "estado": "info",
                      "texto": "El aviso de soportes está apagado en Configuración.", "n": 0, "valor": 0,
                      "detalle": [], "enlace": None, "enlace_texto": None})

    # 4. Cuentas sin verificar: Nequi y bancos con saldo inicial, sin una verificacion en los ultimos
    #    aviso_verificacion_dias del mes (el efectivo se cuadra cada dia al cerrar la caja). 0 = no avisar, como en
    #    Pendientes: el punto queda informativo, igual que el de los soportes
    plazo = claves_config.leer_entero(conn, "aviso_verificacion_dias")
    if plazo > 0:
        limite = (date.fromisoformat(hasta) - timedelta(days=plazo)).isoformat()
        cuentas = filas(conn, """
            SELECT cu.id, cu.nombre, cu.fecha_saldo_inicial,
                   (SELECT MAX(v.fecha) FROM verificaciones_saldo v WHERE v.cuenta_id = cu.id AND v.fecha <= ?) AS ultima
            FROM cuentas cu
            WHERE cu.activa = 1 AND cu.tipo <> 'efectivo' AND COALESCE(TRIM(cu.fecha_saldo_inicial), '') <> ''
              AND cu.fecha_saldo_inicial <= ?
            ORDER BY cu.orden, cu.id""", (hasta, hasta))
        sin_verificar = [{"id": c["id"], "nombre": c["nombre"], "ultima": c["ultima"]} for c in cuentas
                         if not c["ultima"] or c["ultima"] < limite]
        periodo = "el último día del mes" if plazo == 1 else f"los últimos {cantidad(plazo, 'día', 'días')} del mes"
        if not cuentas:
            texto, est = ("Ninguna cuenta de Nequi o banco tenía saldo inicial en el mes: no hay saldos que verificar.",
                          "info")
        elif sin_verificar:
            partes = [f"{c['nombre']} ({'nunca se ha verificado' if not c['ultima'] else 'la última verificación es del ' + dia_largo(c['ultima'], False)})"
                      for c in sin_verificar]
            texto, est = f"Sin verificar en {periodo}: " + "; ".join(partes) + ".", "aviso"
        else:
            texto, est = f"Las cuentas con saldo inicial se verificaron en {periodo}.", "bien"
    else:
        sin_verificar, texto, est = [], "El aviso de saldos sin verificar está apagado en Configuración.", "info"
    items.append({
        "clave": "cuentas_sin_verificar", "titulo": "Saldos de Nequi y bancos", "estado": est, "texto": texto,
        "n": len(sin_verificar), "valor": 0, "detalle": sin_verificar,
        "enlace": f"/cuentas?verificar={sin_verificar[0]['id']}" if sin_verificar else None,
        "enlace_texto": "Verificar saldo" if sin_verificar else None,
    })

    # 5. Cartera al ultimo dia (informativo)
    cartera = cartera_al(conn, hasta)
    n = cartera["creditos"]
    items.append({
        "clave": "cartera", "titulo": f"Cartera al {dia_largo(hasta, False)}", "estado": "info",
        "texto": (f"{'Queda' if n == 1 else 'Quedan'} {cantidad(n, 'crédito', 'créditos')} sin pagar por "
                  f"{pesos(cartera['valor'])}."
                  if n else "No quedan créditos sin pagar."),
        "n": n, "valor": cartera["valor"], "detalle": [], "enlace": "/cartera" if n else None,
        "enlace_texto": "Ver la cartera" if n else None,
    })
    return {"anio": anio, "mes": mes, "nombre": nombre, "desde": desde, "hasta": hasta, "cerrado": estado,
            "puede_cerrar": termino and not estado, "motivo": motivo, "items": items,
            "avisos": sum(1 for i in items if i["estado"] == "aviso")}
