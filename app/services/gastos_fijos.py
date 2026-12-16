"""Gastos fijos (F10): pagos que se repiten cada mes o cada pocos meses (energía, agua, internet, arriendo...).

Un gasto fijo dice cuándo se paga (`dia`; 31 = último día del mes), cuánto más o menos (`valor_aprox`), cada cuántos
meses (`cada_meses`, contando desde `mes_inicio` 'AAAA-MM': los meses anteriores no se revisan) y cómo reconocer su
pago entre los gastos registrados:

- por palabras: `patron` (mismo formato que las palabras clave de las categorías, separadas por coma; «*» al final =
  palabras que empiezan así) salvo que el gasto tenga alguna de `excluir`, y con un valor entre 30 % y 300 % del
  aproximado (si hay aproximado). Si dos gastos fijos reconocen el mismo pago, se lo lleva el de valor más parecido.
- a mano: movimientos.gasto_fijo_id (gana sobre las palabras; ese pago no lo toma otro gasto fijo).

Uso: crear / editar / borrar / enlazar / soltar se llaman dentro de db.transaccion(conn) y dejan la bitácora.
del_mes() da exactamente el contrato que pide Informes; listar() lo mismo con más detalle para Configuración;
sugerencias() busca en la historia pagos que se repiten todos los meses; por_pagar() y valores_distintos() son para
Pendientes (services/pendientes_config.py).
"""
from __future__ import annotations

import calendar
import re
import sqlite3
from collections import Counter
from datetime import date, timedelta
from statistics import median

from .. import db
from ..util import ErrorValidacion, a_pesos, formato_pesos, hoy_local, limpiar_texto, normalizar_fecha, texto_busqueda
from . import periodos
from .categorizar import compilar_patron

LARGO_NOMBRE = 60
LARGO_PALABRAS = 200
VALOR_MAXIMO = 10 ** 10
MARGEN_AVISO = 20              # %: un pago que se aparta más que esto del valor aproximado se avisa
RANGO_VALOR = (0.3, 3.0)       # por palabras solo se reconocen pagos entre 30 % y 300 % del valor aproximado
DIAS_AVISO = 5                 # Pendientes: «vence en 3 días» desde 5 días antes
DIAS_AVISO_VALOR = 7           # Pendientes: un pago muy distinto de lo habitual se avisa durante 7 días
CAMPOS = ("nombre", "dia", "valor_aprox", "cada_meses", "mes_inicio", "categoria_id", "cuenta_id", "patron",
          "excluir", "activo")


class NoExiste(LookupError):
    """El gasto fijo no existe (la capa web responde 404)."""


# ---------------------------------------------------------------------------------------------------------------------
# Validación
# ---------------------------------------------------------------------------------------------------------------------
_MES = re.compile(r"([0-9]{4})-([0-9]{2})")


def _entero(valor, minimo: int, maximo: int, mensaje: str) -> int:
    if isinstance(valor, bool):
        raise ErrorValidacion(mensaje)
    if isinstance(valor, str):
        valor = valor.strip()
    try:
        numero = int(valor)
    except (TypeError, ValueError, OverflowError):
        raise ErrorValidacion(mensaje) from None
    if not minimo <= numero <= maximo:
        raise ErrorValidacion(mensaje)
    return numero


def _mes_inicio(valor, hoy: str) -> str:
    texto = str(valor or "").strip()
    if not texto:
        return hoy[:7]
    if len(texto) == 10:
        texto = normalizar_fecha(texto, "fecha del primer mes")[:7]
    m = _MES.fullmatch(texto)
    if not m or not 1 <= int(m.group(2)) <= 12 or not 2000 <= int(m.group(1)) <= 2099:
        raise ErrorValidacion("El primer mes no es válido. Elíjalo en el calendario.")
    return texto


def _palabras(valor, etiqueta: str, para: str) -> str:
    """'energía*, luz' limpio: minúsculas, sin repetidas; cada palabra debe servir para buscar."""
    texto = limpiar_texto(valor) or ""
    if len(texto) > LARGO_PALABRAS:
        raise ErrorValidacion(f"El texto de «{etiqueta}» es muy largo (máximo {LARGO_PALABRAS} caracteres).")
    salida: list[str] = []
    vistas: set[str] = set()
    for parte in texto.split(","):
        palabra = parte.strip().lower()
        if not palabra:
            continue
        if compilar_patron(palabra) is None:
            raise ErrorValidacion(f"La palabra «{palabra}» no sirve para {para}: escriba al menos una letra o un número.")
        if texto_busqueda(palabra) not in vistas:
            vistas.add(texto_busqueda(palabra))
            salida.append(palabra)
    return ", ".join(salida)


def _referencia(conn: sqlite3.Connection, valor, sql: str, mensaje: str) -> int | None:
    if valor in (None, "", 0, "0"):
        return None
    numero = _entero(valor, 1, 2 ** 62, mensaje)
    if not db.escalar(conn, sql, (numero,)):
        raise ErrorValidacion(mensaje)
    return numero


def _si_no(valor) -> int:
    if isinstance(valor, str):
        return 0 if valor.strip().lower() in ("no", "0", "false", "") else 1
    return 1 if valor is None or valor else 0


def validar(conn: sqlite3.Connection, datos: dict, *, gid: int | None = None, hoy: str | None = None) -> dict:
    """Los datos listos para guardar ({CAMPOS}) o ErrorValidacion con una frase para la persona."""
    hoy = hoy or hoy_local()
    nombre = limpiar_texto(datos.get("nombre"))
    if not nombre:
        raise ErrorValidacion("Escriba el nombre del gasto fijo, por ejemplo «Energía».")
    if len(nombre) > LARGO_NOMBRE:
        raise ErrorValidacion(f"El nombre es muy largo (máximo {LARGO_NOMBRE} caracteres).")
    for otro_id, otro in conn.execute("SELECT id, nombre FROM gastos_fijos"):
        if otro_id != gid and texto_busqueda(otro) == texto_busqueda(nombre):
            raise ErrorValidacion(f"Ya hay un gasto fijo que se llama «{otro}».")
    dia = _entero(datos.get("dia"), 1, 31, "El día de pago debe ser un número entre 1 y 31 (31 = último día del mes).")
    bruto = datos.get("valor_aprox")
    valor = 0 if bruto in (None, "") else a_pesos(bruto)
    if valor is None:
        raise ErrorValidacion("Escriba el valor aproximado en pesos (puede ser 0 si cambia mucho).")
    if valor < 0:
        raise ErrorValidacion("El valor aproximado no puede ser negativo.")
    if valor > VALOR_MAXIMO:
        raise ErrorValidacion("El valor aproximado es demasiado grande. Revise que esté bien escrito.")
    cada = datos.get("cada_meses")
    cada = 1 if cada in (None, "") else _entero(cada, 1, 12, "«Cada cuántos meses» debe ser un número entre 1 y 12.")
    categoria = datos.get("categoria_id")
    if categoria not in (None, "", 0, "0"):
        tipo = db.escalar(conn, "SELECT tipo FROM categorias WHERE id = ?",
                          (_entero(categoria, 1, 2 ** 62, "La categoría elegida no existe. Actualice la página."),))
        if tipo is None:
            raise ErrorValidacion("La categoría elegida no existe. Actualice la página.")
        if tipo != "egreso":
            raise ErrorValidacion("Elija una categoría de gastos.")
    return {
        "nombre": nombre,
        "dia": dia,
        "valor_aprox": valor,
        "cada_meses": cada,
        "mes_inicio": _mes_inicio(datos.get("mes_inicio"), hoy),
        "categoria_id": _referencia(conn, categoria, "SELECT id FROM categorias WHERE id = ?",
                                    "La categoría elegida no existe. Actualice la página."),
        "cuenta_id": _referencia(conn, datos.get("cuenta_id"), "SELECT id FROM cuentas WHERE id = ?",
                                 "La cuenta elegida no existe. Actualice la página."),
        "patron": _palabras(datos.get("patron"), "Palabras para reconocerlo", "reconocer el pago"),
        "excluir": _palabras(datos.get("excluir"), "Palabras que lo descartan", "descartar un pago"),
        "activo": _si_no(datos.get("activo", True)),
    }


# ---------------------------------------------------------------------------------------------------------------------
# Crear, cambiar, quitar, enlazar
# ---------------------------------------------------------------------------------------------------------------------
def _cada(n: int) -> str:
    return "cada mes" if n == 1 else f"cada {n} meses"


def _resumen(v: dict) -> str:
    partes = [v["nombre"], f"día {v['dia']}", formato_pesos(v["valor_aprox"]), _cada(v["cada_meses"])]
    if not v["activo"]:
        partes.append("pausado")
    return " · ".join(partes)


def _uno(conn: sqlite3.Connection, gid: int) -> dict:
    g = db.fila(conn, "SELECT * FROM gastos_fijos WHERE id = ?", (gid,))
    if g is None:
        raise NoExiste("El gasto fijo no existe. Actualice la página.")
    return g


def crear(conn: sqlite3.Connection, datos: dict, usuario_id: int | None, *, hoy: str | None = None) -> int:
    v = validar(conn, datos, hoy=hoy)
    gid = conn.execute(f"INSERT INTO gastos_fijos({', '.join(CAMPOS)}) VALUES ({', '.join(':' + c for c in CAMPOS)})",
                       v).lastrowid
    db.bitacora(conn, usuario_id, "crear", "gasto_fijo", gid, _resumen(v))
    return gid


_ETIQUETAS = {"nombre": "nombre", "dia": "día", "valor_aprox": "valor", "cada_meses": "frecuencia",
              "mes_inicio": "primer mes", "categoria_id": "categoría", "cuenta_id": "cuenta",
              "patron": "palabras", "excluir": "palabras que lo descartan", "activo": "estado"}


def _mostrar(campo: str, valor) -> str:
    if campo == "valor_aprox":
        return formato_pesos(valor)
    if campo == "cada_meses":
        return _cada(valor)
    if campo == "activo":
        return "activo" if valor else "pausado"
    return "—" if valor in (None, "") else str(valor)


def editar(conn: sqlite3.Connection, gid: int, datos: dict, usuario_id: int | None, *, hoy: str | None = None) -> None:
    antes = _uno(conn, gid)
    v = validar(conn, datos, gid=gid, hoy=hoy)
    conn.execute(f"UPDATE gastos_fijos SET {', '.join(f'{c} = :{c}' for c in CAMPOS)} WHERE id = :id", {**v, "id": gid})
    cambios = [f"{_ETIQUETAS[c]}: {_mostrar(c, antes[c])} → {_mostrar(c, v[c])}" for c in CAMPOS if antes[c] != v[c]]
    if cambios:         # guardar sin cambiar nada no deja renglón en el Historial
        db.bitacora(conn, usuario_id, "editar", "gasto_fijo", gid, f"{v['nombre']}: " + "; ".join(cambios))


def borrar(conn: sqlite3.Connection, gid: int, usuario_id: int | None) -> None:
    """Quita el gasto fijo. Los pagos registrados no se tocan: solo dejan de estar enlazados con él."""
    g = _uno(conn, gid)
    sueltos = conn.execute("UPDATE movimientos SET gasto_fijo_id = NULL WHERE gasto_fijo_id = ?", (gid,)).rowcount
    conn.execute("DELETE FROM gastos_fijos WHERE id = ?", (gid,))
    detalle = g["nombre"] + (f" (se soltaron {sueltos} pagos enlazados)" if sueltos > 1 else
                             " (se soltó 1 pago enlazado)" if sueltos == 1 else "")
    db.bitacora(conn, usuario_id, "borrar", "gasto_fijo", gid, detalle)


def enlazar(conn: sqlite3.Connection, gid: int, movimiento_id: int, usuario_id: int | None) -> None:
    """Dice a mano que ese gasto es el pago del gasto fijo (gana sobre las palabras). 423 si su mes está cerrado."""
    g = _uno(conn, gid)
    m = db.fila(conn, "SELECT id, tipo, anulado, fecha, gasto_fijo_id FROM movimientos WHERE id = ?", (movimiento_id,))
    if m is None:
        raise ErrorValidacion("El movimiento no existe. Actualice la página.")
    if m["tipo"] != "egreso":
        raise ErrorValidacion("Solo un gasto puede ser el pago de un gasto fijo.")
    if m["anulado"]:
        raise ErrorValidacion("Ese gasto está anulado: no puede ser el pago.")
    periodos.verificar_mes_abierto(conn, m["fecha"])
    if m["gasto_fijo_id"] == gid:
        return
    antes = db.escalar(conn, "SELECT nombre FROM gastos_fijos WHERE id = ?", (m["gasto_fijo_id"],)) \
        if m["gasto_fijo_id"] else None
    conn.execute("UPDATE movimientos SET gasto_fijo_id = ? WHERE id = ?", (gid, movimiento_id))
    db.bitacora(conn, usuario_id, "enlazar_gasto_fijo", "movimiento", movimiento_id,
                f"Pago de «{g['nombre']}»" + (f" (antes, de «{antes}»)" if antes else ""))


def soltar(conn: sqlite3.Connection, gid: int, movimiento_id: int, usuario_id: int | None) -> None:
    g = _uno(conn, gid)
    m = db.fila(conn, "SELECT id, fecha FROM movimientos WHERE id = ? AND gasto_fijo_id = ?", (movimiento_id, gid))
    if m is None:
        raise ErrorValidacion(f"Ese pago no está enlazado con «{g['nombre']}». Actualice la página.")
    periodos.verificar_mes_abierto(conn, m["fecha"])
    conn.execute("UPDATE movimientos SET gasto_fijo_id = NULL WHERE id = ?", (movimiento_id,))
    db.bitacora(conn, usuario_id, "soltar_gasto_fijo", "movimiento", movimiento_id, f"Ya no es el pago de «{g['nombre']}»")


# ---------------------------------------------------------------------------------------------------------------------
# El mes: qué toca, cuándo vence y con qué se pagó
# ---------------------------------------------------------------------------------------------------------------------
def _indice(anio: int, mes: int) -> int:
    return anio * 12 + mes - 1


def _rango(anio: int, mes: int) -> tuple[str, str]:
    return f"{anio:04d}-{mes:02d}-01", f"{anio:04d}-{mes:02d}-{calendar.monthrange(anio, mes)[1]:02d}"


def toca(g: dict, anio: int, mes: int) -> bool:
    """True si el gasto fijo se paga en ese mes (desde su primer mes, cada `cada_meses`)."""
    inicio = _MES.fullmatch(str(g.get("mes_inicio") or "")) or _MES.match(str(g.get("creado_en") or ""))
    if not inicio:
        return True
    diferencia = _indice(anio, mes) - _indice(int(inicio.group(1)), int(inicio.group(2)))
    return diferencia >= 0 and diferencia % max(1, int(g.get("cada_meses") or 1)) == 0


def vence(g: dict, anio: int, mes: int) -> date:
    return date(anio, mes, min(int(g["dia"]), calendar.monthrange(anio, mes)[1]))


class _Palabras:
    def __init__(self, texto: str | None):
        self.rx = [r for r in (compilar_patron(p) for p in (texto or "").split(",")) if r is not None]

    def alguna(self, texto: str) -> bool:
        return any(r.search(texto) for r in self.rx)


def _texto(m: dict) -> str:
    return texto_busqueda(" ".join(x for x in (m.get("descripcion"), m.get("tercero")) if x))


_SQL_GASTOS = """SELECT m.id, m.fecha, m.valor, m.descripcion, m.gasto_fijo_id, m.categoria_id, m.cuenta_id,
                        t.nombre AS tercero, cu.nombre AS cuenta, ca.nombre AS categoria
                 FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
                 LEFT JOIN cuentas cu ON cu.id = m.cuenta_id LEFT JOIN categorias ca ON ca.id = m.categoria_id
                 WHERE m.tipo = 'egreso' AND m.anulado = 0 AND m.fecha BETWEEN ? AND ?
                 ORDER BY m.fecha, m.id"""


def _pagos(conn: sqlite3.Connection, gastos: list[dict], anio: int, mes: int) -> dict[int, list[dict]]:
    """{gasto_fijo_id: [pagos del mes]}: primero los enlazados a mano; después, por palabras y valor."""
    movimientos = db.filas(conn, _SQL_GASTOS, _rango(anio, mes))
    pagos: dict[int, list[dict]] = {g["id"]: [] for g in gastos}
    usados: set[int] = set()
    for m in movimientos:
        if m["gasto_fijo_id"] is not None:
            usados.add(m["id"])
            if m["gasto_fijo_id"] in pagos:
                pagos[m["gasto_fijo_id"]].append({**m, "por": "enlace"})
    pares = []
    for g in gastos:
        si, no = _Palabras(g["patron"]), _Palabras(g["excluir"])
        if pagos[g["id"]] or not si.rx:
            continue
        aprox = g["valor_aprox"] or 0
        for m in movimientos:
            if m["id"] in usados:
                continue
            texto = m.setdefault("_texto", _texto(m))
            if not si.alguna(texto) or no.alguna(texto):
                continue
            if aprox and not aprox * RANGO_VALOR[0] <= m["valor"] <= aprox * RANGO_VALOR[1]:
                continue
            distancia = abs(m["valor"] - aprox) / aprox if aprox else 0.0
            dias = abs(int(m["fecha"][8:10]) - vence(g, anio, mes).day)
            pares.append((distancia, dias, m["id"], g["id"], m))
    pares.sort(key=lambda p: p[:4])
    for _, _, mid, gid, m in pares:
        if mid in usados or pagos[gid]:
            continue
        usados.add(mid)
        pagos[gid].append({**m, "por": "palabras"})
    return pagos


def _distinto(aprox: int, pagado: int | None) -> int | None:
    """Porcentaje (con signo) en que el pago se aparta del valor aproximado, si pasa del margen; si no, None."""
    if not aprox or pagado is None or abs(pagado - aprox) * 100 <= MARGEN_AVISO * aprox:
        return None
    return round((pagado - aprox) * 100 / aprox)


def _estado(g: dict, anio: int, mes: int, hoy: date, pagos: list[dict]) -> dict:
    tocado = toca(g, anio, mes)
    fecha = vence(g, anio, mes) if tocado else None
    if pagos:
        estado = "pagado"
    elif not tocado:
        estado = "no_aplica"
    elif hoy > fecha:
        estado = "vencido"
    else:
        estado = "pendiente"
    pagado = None
    if pagos:
        ultimo = max(pagos, key=lambda p: (p["fecha"], p["id"]))
        pagado = {"fecha": ultimo["fecha"], "valor": sum(p["valor"] for p in pagos), "movimiento_id": ultimo["id"]}
    return {"estado": estado, "vence": fecha.isoformat() if fecha else None,
            "dias_atraso": (hoy - fecha).days if estado == "vencido" else 0, "pagado": pagado,
            "_pagos": pagos}


def _validar_mes(anio, mes) -> tuple[int, int]:
    try:
        anio, mes = int(anio), int(mes)
    except (TypeError, ValueError, OverflowError):
        raise ErrorValidacion("El mes no es válido.") from None
    if not (2000 <= anio <= 2099 and 1 <= mes <= 12):
        raise ErrorValidacion("El mes no es válido.")
    return anio, mes


def _activos(conn: sqlite3.Connection) -> list[dict]:
    return db.filas(conn, "SELECT * FROM gastos_fijos WHERE activo = 1 ORDER BY dia, nombre, id")


def del_mes(conn: sqlite3.Connection, anio: int, mes: int, hoy: str | None = None) -> dict:
    """Contrato de Informes (GET /api/gastos-fijos/mes): {items: [{id, nombre, dia, valor_aprox, estado, pagado, vence,
    dias_atraso}], total_aprox, total_pagado}. estado: pagado | pendiente | vencido | no_aplica; pagado: {fecha, valor,
    movimiento_id} o None. Sin los gastos pausados; primero los que tocan ese mes, por día de pago."""
    anio, mes = _validar_mes(anio, mes)
    hoy_d = date.fromisoformat(hoy or hoy_local())
    gastos = _activos(conn)
    pagos = _pagos(conn, gastos, anio, mes)
    items = []
    for g in gastos:
        e = _estado(g, anio, mes, hoy_d, pagos[g["id"]])
        items.append({"id": g["id"], "nombre": g["nombre"], "dia": g["dia"], "valor_aprox": g["valor_aprox"],
                      "estado": e["estado"], "pagado": e["pagado"], "vence": e["vence"],
                      "dias_atraso": e["dias_atraso"]})
    items.sort(key=lambda i: (i["estado"] == "no_aplica", i["dia"], texto_busqueda(i["nombre"])))
    return {"items": items,
            "total_aprox": sum(i["valor_aprox"] for i in items if i["estado"] != "no_aplica"),
            "total_pagado": sum(i["pagado"]["valor"] for i in items if i["pagado"])}


def listar(conn: sqlite3.Connection, anio: int | None = None, mes: int | None = None,
           hoy: str | None = None) -> list[dict]:
    """Todos los gastos fijos (también los pausados) con su categoría, su cuenta y `mes`: el estado del mes pedido
    ({estado, vence, dias_atraso, pagado: {fecha, valor, movimiento_id, descripcion, por: enlace|palabras} o None,
    distinto: % o None}); None si está pausado."""
    hoy = hoy or hoy_local()
    if anio is None or mes is None:
        anio, mes = int(hoy[:4]), int(hoy[5:7])
    anio, mes = _validar_mes(anio, mes)
    hoy_d = date.fromisoformat(hoy)
    gastos = db.filas(conn, """SELECT g.*, ca.nombre AS categoria, cu.nombre AS cuenta
                               FROM gastos_fijos g LEFT JOIN categorias ca ON ca.id = g.categoria_id
                               LEFT JOIN cuentas cu ON cu.id = g.cuenta_id""")
    gastos.sort(key=lambda g: (not g["activo"], g["dia"], texto_busqueda(g["nombre"])))
    pagos = _pagos(conn, [g for g in gastos if g["activo"]], anio, mes)
    for g in gastos:
        if not g["activo"]:
            g["mes"] = None
            continue
        e = _estado(g, anio, mes, hoy_d, pagos[g["id"]])
        lista = e.pop("_pagos")
        if e["pagado"]:
            ultimo = max(lista, key=lambda p: (p["fecha"], p["id"]))
            e["pagado"].update(descripcion=ultimo.get("descripcion") or "", cuenta=ultimo.get("cuenta") or "",
                               por=ultimo["por"], pagos=len(lista))
        e["distinto"] = _distinto(g["valor_aprox"], e["pagado"]["valor"] if e["pagado"] else None)
        g["mes"] = e
    return gastos


def uno(conn: sqlite3.Connection, gid: int, anio: int | None = None, mes: int | None = None,
        hoy: str | None = None) -> dict:
    for g in listar(conn, anio, mes, hoy):
        if g["id"] == gid:
            return g
    raise NoExiste("El gasto fijo no existe. Actualice la página.")


def candidatos(conn: sqlite3.Connection, gid: int, anio: int, mes: int, texto: str = "",
               limite: int = 40) -> list[dict]:
    """Gastos de ese mes que pueden ser el pago (sin los enlazados a otro gasto fijo), el valor más parecido primero."""
    g = _uno(conn, gid)
    anio, mes = _validar_mes(anio, mes)
    buscado = texto_busqueda(texto)
    salida = []
    for m in db.filas(conn, _SQL_GASTOS, _rango(anio, mes)):
        if m["gasto_fijo_id"] not in (None, gid):
            continue
        if buscado and buscado not in _texto(m) and buscado not in str(m["valor"]):
            continue
        salida.append({"id": m["id"], "fecha": m["fecha"], "valor": m["valor"], "descripcion": m["descripcion"] or "",
                       "tercero": m["tercero"] or "", "cuenta": m["cuenta"] or "", "categoria": m["categoria"] or "",
                       "enlazado": m["gasto_fijo_id"] == gid})
    aprox = g["valor_aprox"] or 0
    salida.sort(key=lambda c: (not c["enlazado"], abs(c["valor"] - aprox) if aprox else 0, c["fecha"], c["id"]))
    return salida[:limite]


# ---------------------------------------------------------------------------------------------------------------------
# Pendientes
# ---------------------------------------------------------------------------------------------------------------------
def _meses_a_revisar(hoy: str) -> list[tuple[int, int]]:
    d = date.fromisoformat(hoy)
    anterior = d.replace(day=1) - timedelta(days=1)
    return [(anterior.year, anterior.month), (d.year, d.month)]


def por_pagar(conn: sqlite3.Connection, hoy: str, *, desde: str | None = None, dias: int = DIAS_AVISO) -> list[dict]:
    """Lo que hay que pagar pronto o ya está atrasado (este mes y el anterior), desde `desde` (inicio de uso):
    [{id, nombre, valor_aprox, vence, estado: vencido|pendiente, dias: de atraso o para que venza}]."""
    hoy_d = date.fromisoformat(hoy)
    salida = []
    for anio, mes in _meses_a_revisar(hoy):
        for i in del_mes(conn, anio, mes, hoy)["items"]:
            if i["estado"] not in ("vencido", "pendiente") or (desde and i["vence"] < desde):
                continue
            faltan = (date.fromisoformat(i["vence"]) - hoy_d).days
            if i["estado"] == "pendiente" and faltan > dias:
                continue
            salida.append({"id": i["id"], "nombre": i["nombre"], "valor_aprox": i["valor_aprox"], "vence": i["vence"],
                           "estado": i["estado"], "dias": i["dias_atraso"] if i["estado"] == "vencido" else faltan})
    salida.sort(key=lambda s: (s["estado"] != "vencido", -s["dias"] if s["estado"] == "vencido" else s["dias"]))
    return salida


def valores_distintos(conn: sqlite3.Connection, hoy: str, *, dias: int = DIAS_AVISO_VALOR) -> list[dict]:
    """Pagos de los últimos `dias` días que se apartan más de MARGEN_AVISO % del valor aproximado:
    [{id, nombre, valor_aprox, pagado: {fecha, valor, movimiento_id}, distinto: %}]."""
    desde = (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()
    salida = []
    for anio, mes in _meses_a_revisar(hoy):
        for i in del_mes(conn, anio, mes, hoy)["items"]:
            p = i["pagado"]
            distinto = _distinto(i["valor_aprox"], p["valor"] if p else None)
            if p and distinto is not None and desde <= p["fecha"] <= hoy:
                salida.append({"id": i["id"], "nombre": i["nombre"], "valor_aprox": i["valor_aprox"], "pagado": p,
                               "distinto": distinto})
    return salida


# ---------------------------------------------------------------------------------------------------------------------
# Sugerencias desde la historia
# ---------------------------------------------------------------------------------------------------------------------
_VACIAS = {"pago", "pagos", "pague", "pagado", "abono", "del", "las", "los", "por", "para", "con", "mes", "recibo",
           "factura", "cuota", "valor", "total", "num", "numero", "compra", "servicio", "servicios", "cancelacion",
           "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "setiembre",
           "octubre", "noviembre", "diciembre", "ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep",
           "sept", "oct", "nov", "dic"}

# Gastos fijos conocidos: clave, nombre, palabras que lo reconocen, palabras que lo descartan. Son las mismas con que
# se agrupa la historia y con que después el gasto fijo reconoce el pago: lo que se sugirió por «intenet» (mal escrito)
# también se reconoce. Las cortas van completas: «gastos» no es el gas ni «aguapanela» el agua.
_CONOCIDOS = (
    ("energia", "Energía", "energia*, luz, cedenar*, electricidad", ""),
    ("agua", "Agua", "agua, acueducto*, empopasto*, alcantarillado", "bolsa*, botellon*"),
    ("internet", "Internet", "internet*, intenet*, wifi", ""),
    ("arriendo", "Arriendo", "arriendo*, alquiler*, canon", ""),
    ("gas", "Gas", "gas", ""),
    ("telefono", "Teléfono", "telefono*, movistar, claro, tigo", "recarga*"),
    ("contador", "Contador", "contador*, contabilidad", ""),
    ("vigilancia", "Vigilancia", "vigilancia*, alarma*, monitoreo*", ""),
)
_POR_CLAVE = {c[0]: c for c in _CONOCIDOS}
_RECONOCE = {c[0]: (_Palabras(c[2]), _Palabras(c[3])) for c in _CONOCIDOS}
VENTANA_DIAS = 730              # historia que se revisa: dos años
RECIENTE_DIAS = 62              # si el último pago es de hace más, la sugerencia sale sin marcar
PARECIDO = 1.3                  # un grupo de pagos va de su valor menor a 30 % más
CUBRE = 0.75                    # una palabra cualquiera es gasto fijo si sus grupos mensuales son 3 de cada 4 pagos


def _significativas(texto: str) -> list[str]:
    return [p for p in re.findall(r"[a-z]+", texto_busqueda(texto)) if len(p) >= 3 and p not in _VACIAS]


def _conocido(palabras: list[str]) -> str | None:
    """El servicio conocido de la primera palabra que lo nombra («pago intenet oficina movistar» es el internet)."""
    for p in palabras:
        for clave, (si, _) in _RECONOCE.items():
            if si.alguna(p):
                return clave
    return None


def _mes_de(indice: int) -> str:
    return f"{indice // 12:04d}-{indice % 12 + 1:02d}"


def _grupos(pagos: list[dict], conocido: bool) -> list[list[dict]]:
    """Los pagos de una palabra en grupos de valor parecido. En un servicio conocido, dos grupos que casi nunca se pagan
    en el mismo mes (uno a lo sumo: un gasto que dice «agua» y no es el recibo) son el mismo recibo con otro consumo
    (la energía va de 60.000 a 105.000) y se unen; dos que se pagan en los mismos meses son dos recibos (el internet de
    la oficina y el de la casa)."""
    grupos: list[list[dict]] = []
    for p in sorted(pagos, key=lambda x: x["valor"]):
        if grupos and p["valor"] <= grupos[-1][0]["valor"] * PARECIDO:
            grupos[-1].append(p)
        else:
            grupos.append([p])
    if not conocido:
        return grupos
    unidos: list[list[dict]] = []
    for g in grupos:                    # de menor a mayor valor: el último de cada unido es el más alto
        meses = {p["fecha"][:7] for p in g}
        for u in unidos:
            if g[0]["valor"] <= u[-1]["valor"] * 2 and len(meses & {p["fecha"][:7] for p in u}) <= 1:
                u.extend(g)
                break
        else:
            unidos.append(g)
    return unidos


def _mismo_dia(grupo: list[dict]) -> bool:
    """3 de cada 4 pagos caen en una misma semana del mes (el 30 y el 2 quedan cerca)."""
    dias = [int(p["fecha"][8:10]) for p in grupo]
    juntos = max(sum((d - inicio) % 31 < 7 for d in dias) for inicio in range(1, 32))
    return juntos >= len(dias) * CUBRE


def _cada_cuanto(meses: list[str]) -> tuple[int, str] | None:
    """(cada_meses, mes_inicio) de los meses en que se pagó, o None si son muy pocos para un recordatorio. Pagado en
    más de 60 % de los meses del tramo: cada mes (aunque falte alguno); entre la mitad y 60 %: cada dos meses (el agua),
    empezando en el mes que deja el último pago en un mes que toca."""
    primero, ultimo = (_indice(int(m[:4]), int(m[5:7])) for m in (meses[0], meses[-1]))
    tramo = ultimo - primero + 1
    if len(meses) * 2 < tramo:
        return None
    cada = 2 if len(meses) * 5 <= tramo * 3 else 1
    return cada, _mes_de(primero + (ultimo - primero) % cada)


def _moda(valores) -> int | None:
    valores = [v for v in valores if v is not None]
    return Counter(valores).most_common(1)[0][0] if valores else None


def _redondo(valor: float) -> int:
    return int(round(valor / 100.0)) * 100


def _frase(palabras: list[str]) -> str:
    texto = " ".join(palabras)
    return texto[:1].upper() + texto[1:]


def _distintiva(grupo: list[dict], otros: list[list[dict]], llave: str) -> str | None:
    """Palabra que está en la mitad o más de los pagos del grupo y casi en ninguno de los otros grupos de esa llave."""
    si = _RECONOCE[llave][0] if llave in _RECONOCE else None
    # En el orden en que aparecen (no un set): con empates gana siempre la misma, la que va primero en la descripción
    cuenta = Counter(p for pago in grupo for p in dict.fromkeys(pago["_palabras"])
                     if not (si.alguna(p) if si else p.startswith(llave)))
    for palabra, n in cuenta.most_common():
        if n * 2 < len(grupo):
            break
        if all(sum(palabra in o["_palabras"] for o in otro) * 5 <= len(otro) for otro in otros):
            return palabra
    return None


def _cubierto(grupo: list[dict], existentes: list[tuple[str, _Palabras, _Palabras]], nombre: str) -> bool:
    for nombre_existente, si, no in existentes:
        if texto_busqueda(nombre_existente) == texto_busqueda(nombre):
            return True
        if si.rx and sum(si.alguna(p["_texto"]) and not no.alguna(p["_texto"]) for p in grupo) * 2 >= len(grupo):
            return True
    return False


def sugerencias(conn: sqlite3.Connection, hoy: str | None = None, limite: int = 12) -> list[dict]:
    """Pagos de los últimos dos años que se repiten cada mes o cada dos meses (3 meses o más, casi sin saltos, una o
    dos veces por mes y por un valor parecido) y que todavía no son un gasto fijo. Un servicio conocido (energía, agua,
    internet...) puede cambiar de valor con el consumo; una palabra cualquiera solo cuenta si casi todos sus pagos son
    mensuales (los despachos de todos los días o los trabajos sueltos de una persona no son gastos fijos). Cada
    sugerencia trae lo necesario para crearlo (nombre, dia, valor_aprox, cada_meses, mes_inicio, categoria_id,
    cuenta_id, patron, excluir) y lo que la explica: meses, ultimo {fecha, valor}, ejemplos (descripciones), reciente
    (último pago hace menos de dos meses)."""
    hoy = hoy or hoy_local()
    desde = (date.fromisoformat(hoy) - timedelta(days=VENTANA_DIAS)).isoformat()
    filas = db.filas(conn, """SELECT m.id, m.fecha, m.valor, m.descripcion, m.categoria_id, m.cuenta_id,
                                     t.nombre AS tercero, ca.nombre AS categoria, cu.nombre AS cuenta
                              FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
                              LEFT JOIN categorias ca ON ca.id = m.categoria_id
                              LEFT JOIN cuentas cu ON cu.id = m.cuenta_id
                              WHERE m.tipo = 'egreso' AND m.anulado = 0 AND m.es_credito = 0
                                AND m.gasto_fijo_id IS NULL AND m.fecha BETWEEN ? AND ? AND m.valor > 0
                                AND (ca.clave IS NULL OR ca.clave <> 'propietaria')
                              ORDER BY m.fecha, m.id""", (desde, hoy))
    por_llave: dict[str, list[dict]] = {}
    for f in filas:
        f["_texto"] = _texto(f)
        f["_palabras"] = _significativas(f["_texto"])
        if not f["_palabras"]:
            continue
        llave = _conocido(f["_palabras"]) or f["_palabras"][0]
        if llave in _RECONOCE and _RECONOCE[llave][1].alguna(f["_texto"]):
            continue                    # p. ej. «agua en bolsa» no es el recibo del agua
        por_llave.setdefault(llave, []).append(f)

    existentes = [(g["nombre"], _Palabras(g["patron"]), _Palabras(g["excluir"]))
                  for g in db.filas(conn, "SELECT nombre, patron, excluir FROM gastos_fijos")]
    salida = []
    # Nombres ya usados (gastos fijos y sugerencias): el número solo se pone si el nombre se repetiría
    puestos = {texto_busqueda(nombre) for nombre, _, _ in existentes}
    for llave, pagos in por_llave.items():
        conocido = _POR_CLAVE.get(llave)
        buenos = []
        for g in _grupos(pagos, conocido is not None):
            meses = sorted({p["fecha"][:7] for p in g})
            if len(meses) < 3 or len(g) > len(meses) * 1.5:
                continue
            cada = _cada_cuanto(meses)
            if cada is None:
                continue
            buenos.append((g, meses, cada))
        if buenos and not conocido:
            # Una palabra cualquiera pide más pruebas que un recibo conocido: 4 meses o más, alrededor del mismo día,
            # y que sus grupos mensuales sean casi todos los pagos de esa palabra en el tramo (entre los muchos pagos
            # de despachos o de una persona siempre hay un valor que cae una vez al mes).
            buenos = [b for b in buenos if len(b[1]) >= 4 and _mismo_dia(b[0])]
            if not buenos:
                continue
            desde_mes, hasta_mes = min(b[1][0] for b in buenos), max(b[1][-1] for b in buenos)
            todos = sum(desde_mes <= p["fecha"][:7] <= hasta_mes for p in pagos)
            if sum(len(b[0]) for b in buenos) < todos * CUBRE:
                continue
        buenos.sort(key=lambda b: (-len(b[1]), -median(p["valor"] for p in b[0])))
        distintivas = [_distintiva(g, [o[0] for o in buenos if o[0] is not g], llave) for g, _, _ in buenos]
        for n, ((g, meses, (cada, mes_inicio)), propia) in enumerate(zip(buenos, distintivas)):
            ultimo = max(g, key=lambda p: (p["fecha"], p["id"]))
            base_nombre = conocido[1] if conocido else _frase(ultimo["_palabras"][:2])
            patron = conocido[2] if conocido else llave + ("*" if len(llave) >= 5 else "")
            excluir = conocido[3] if conocido else ""
            if n == 0:
                nombre = base_nombre
                otras = [d for d in distintivas[1:] if d]
                if otras:
                    excluir = ", ".join(x for x in (excluir, ", ".join(otras)) if x)
            else:
                nombre = base_nombre
                if propia:
                    patron = propia
                    if propia not in texto_busqueda(base_nombre).split():     # «Despachos terminal», no «… terminal terminal»
                        nombre = f"{base_nombre} {propia}"
                if texto_busqueda(nombre) in puestos:
                    nombre = f"{base_nombre} {n + 1}"
            if _cubierto(g, existentes, nombre):
                continue
            puestos.add(texto_busqueda(nombre))
            ejemplos: list[str] = []
            for p in sorted(g, key=lambda x: (x["fecha"], x["id"]), reverse=True):
                texto = limpiar_texto(p["descripcion"]) or ""
                if texto and texto not in ejemplos:
                    ejemplos.append(texto)
                if len(ejemplos) == 3:
                    break
            categoria = _moda(p["categoria_id"] for p in g)
            cuenta = _moda(p["cuenta_id"] for p in g)
            salida.append({
                "nombre": nombre[:LARGO_NOMBRE],
                "dia": int(round(median(int(p["fecha"][8:10]) for p in g))),
                "valor_aprox": _redondo(median(p["valor"] for p in g)),
                "cada_meses": cada,
                "mes_inicio": mes_inicio,
                "categoria_id": categoria,
                "categoria": next((p["categoria"] for p in g if p["categoria_id"] == categoria), "") or "",
                "cuenta_id": cuenta,
                "cuenta": next((p["cuenta"] for p in g if p["cuenta_id"] == cuenta), "") or "",
                "patron": patron,
                "excluir": excluir,
                "meses": len(meses),
                "ultimo": {"fecha": ultimo["fecha"], "valor": ultimo["valor"]},
                "ejemplos": ejemplos,
                "reciente": (date.fromisoformat(hoy) - date.fromisoformat(ultimo["fecha"])).days <= RECIENTE_DIAS,
            })
    salida.sort(key=lambda s: (not s["reciente"], -s["meses"], -s["valor_aprox"], s["nombre"]))
    return salida[:limite]


def crear_varios(conn: sqlite3.Connection, lista: list[dict], usuario_id: int | None, *,
                 hoy: str | None = None) -> list[int]:
    """Crea varios gastos fijos (las sugerencias elegidas): todos o ninguno. El error dice cuál no se pudo."""
    if not lista:
        raise ErrorValidacion("Elija al menos un pago para agregar.")
    ids = []
    for datos in lista:
        try:
            ids.append(crear(conn, datos, usuario_id, hoy=hoy))
        except ErrorValidacion as e:
            nombre = limpiar_texto(datos.get("nombre")) or "sin nombre"
            raise ErrorValidacion(f"No se agregó ninguno. «{nombre}»: {e}") from None
    return ids
