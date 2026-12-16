"""Bancos y Nequi: saldos, extractos, saldos iniciales, cuadre de la caja y verificación de las cuentas.

Reglas del saldo
- El saldo inicial (saldo_inicial) es lo que tenía la cuenta al EMPEZAR el día fecha_saldo_inicial. El saldo es el
  inicial más lo que entra y sale desde ese día; lo de antes no cuenta.
- Antes de esa fecha el saldo no se conoce: al terminar el día anterior ya es el saldo inicial; antes de eso, None.
  Una cuenta sin fecha de saldo inicial («sin partida» en el código) cuenta todo desde cero.
- Los movimientos anulados y las ventas a crédito no mueven ninguna cuenta.
- Verificar un día que ya terminó y tomarlo como punto de partida pone el saldo inicial el día siguiente. Hoy todavía
  no termina: el saldo es el de ahora, y el saldo inicial queda hoy (el de ahora menos lo ya registrado hoy), para que
  lo que se registre después, también con la fecha de hoy, cuente (QA1-administradora-01).

Funciones (las que escriben van dentro de db.transaccion(conn); las fechas llegan ya normalizadas):
    saldo(conn, cuenta_id, hasta, antes_de)        saldo de una cuenta (None si no se conoce)
    saldos(conn, hasta)                            la lista de Inicio y de Bancos y Nequi (forma más abajo)
    cuenta_saldo(conn, cuenta_id, hasta)           un renglón de esa lista (también si la cuenta está desactivada)
    extracto(conn, cuenta_id, desde, hasta, limite) extracto con saldo corrido (REN-02: solo las últimas filas)
    propuestas_partida(conn, fecha)                lo que propone el diálogo «Saldos iniciales» (F06)
    fijar_saldos_iniciales(conn, fecha, saldos, usuario_id)
    ajustar_al_cuadre(conn, cuenta_id, fecha_cuadre, usuario_id)      SER-05
    verificaciones(conn, cuenta_id) / verificar(conn, cuenta_id, ...)  F11
    guardar_cuenta(conn, cuenta_id, datos, usuario_id, confirmar_saldo) crear o cambiar una cuenta (CF3, SER-14)

saldos(): las columnas de la cuenta, `saldo` y además
    sin_partida           True si la cuenta no tiene fecha de partida (su saldo se cuenta desde cero)
    inactiva              True si está desactivada (REN-05: sigue en la lista mientras su saldo no sea cero)
    es_caja               True en la cuenta de efectivo que se cuadra en la caja
    segun_ultimo_cuadre   solo la caja: {fecha, valor (lo que quedó), saldo_programa, diferencia, coincide} o None
    ultima_verificacion   {id, fecha, saldo_real, saldo_programa, diferencia, coincide, punto_partida, observaciones,
                           usuario, creado_en, dias} o None
    fuente                contra qué se verifica: «Nequi», «Daviplata», «el banco», «el conteo» o «la aplicación»
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from typing import Iterable

from ..db import bitacora, escalar, fila, filas
from ..util import (ErrorValidacion, fecha_corta, formato_pesos, hoy_local, limpiar_texto, normalizar_fecha,
                    texto_comparable)
from . import periodos
from .caja import cuenta_caja

SALDO_MAXIMO = 10 ** 12      # como deps.VALOR_MAXIMO: mas que eso es un error de digitacion
CUENTAS_POR_ENVIO = 500      # muy por encima de las cuentas reales (hoy son 4 o 5)
LIMITE_FILAS = 1500          # REN-02: renglones del extracto que van a la pantalla (el Excel lleva todos)
VERIFICACIONES_EN_LISTA = 12
LARGO_NOMBRE = 60
LARGO_OBSERVACIONES = 500
TIPOS = ("efectivo", "digital", "banco")
TECLAS = tuple(f"F{i}" for i in range(1, 9))
TECLA_CREDITO = "F4"         # la caja usa F4 para la venta a credito (static/js/caja.js)

# Efecto de un movimiento sobre la cuenta :c (positivo = entra dinero)
_EFECTO = """
CASE
  WHEN m.tipo = 'ingreso' AND m.cuenta_id = :c THEN m.valor
  WHEN m.tipo = 'egreso' AND m.cuenta_id = :c THEN -m.valor
  WHEN m.tipo = 'transferencia' AND m.cuenta_destino_id = :c THEN m.valor
  WHEN m.tipo = 'transferencia' AND m.cuenta_id = :c THEN -m.valor
  ELSE 0 END
"""
_TOCA = "(m.cuenta_id = :c OR m.cuenta_destino_id = :c) AND m.anulado = 0 AND m.es_credito = 0"
_ULTIMO_CUADRE = """SELECT fecha, queda_en_caja FROM cierres
                    WHERE cerrado = 1 AND queda_en_caja IS NOT NULL {condicion}
                    ORDER BY fecha DESC LIMIT 1"""
_SQL_VERIFICACION = """
SELECT v.id, v.fecha, v.saldo_programa, v.saldo_real, v.diferencia, v.punto_partida, v.observaciones, v.creado_en,
       u.nombre AS usuario
FROM verificaciones_saldo v LEFT JOIN usuarios u ON u.id = v.usuario_id
"""


class CuadreMasReciente(Exception):
    """Se pidió ajustar a un cuadre que ya no es el último (la web responde 409 con la fecha y el valor del último)."""

    def __init__(self, fecha: str, valor: int):
        self.fecha, self.valor = fecha, valor
        super().__init__(f"Hay un cuadre más reciente, del {fecha_corta(fecha)}, en el que quedaron "
                         f"{formato_pesos(valor)}. Revise el saldo otra vez antes de ajustarlo.")


class SaldoSinConfirmar(Exception):
    """Se pidió desactivar una cuenta que tiene saldo sin confirmar_saldo (la web responde 409 con el saldo)."""

    def __init__(self, cuenta: dict, saldo: int):
        self.cuenta, self.saldo = cuenta, saldo
        super().__init__(f"Según el programa, «{cuenta['nombre']}» tiene {formato_pesos(saldo)}. Si la desactiva, deja "
                         "de aparecer en la caja, pero sigue en los saldos hasta que quede en cero.")


# ---------------------------------------------------------------------------------------------------------------------
# Saldo
# ---------------------------------------------------------------------------------------------------------------------
def _dia(fecha: str, dias: int) -> str:
    return (date.fromisoformat(fecha) + timedelta(days=dias)).isoformat()


def _partida(cuenta: dict) -> str | None:
    """Fecha del saldo inicial ('AAAA-MM-DD') o None si la cuenta no tiene (o lo guardado no es una fecha)."""
    texto = str(cuenta.get("fecha_saldo_inicial") or "").strip()
    if not texto:
        return None
    try:
        return normalizar_fecha(texto)
    except ErrorValidacion:
        return None


def _suma(conn: sqlite3.Connection, cuenta_id: int, desde: str | None, hasta: str | None = None,
          antes_de: str | None = None) -> int:
    sql = f"SELECT COALESCE(SUM({_EFECTO}), 0) FROM movimientos m WHERE {_TOCA}"
    params: dict = {"c": cuenta_id}
    if desde:
        sql += " AND m.fecha >= :desde"
        params["desde"] = desde
    if hasta:
        sql += " AND m.fecha <= :hasta"
        params["hasta"] = hasta
    if antes_de:
        sql += " AND m.fecha < :antes"
        params["antes"] = antes_de
    return conn.execute(sql, params).fetchone()[0]


def _saldo(conn: sqlite3.Connection, cuenta: dict, hasta: str | None = None, antes_de: str | None = None) -> int | None:
    """Saldo al terminar el día `hasta` (o antes de empezar el día `antes_de`); sin fechas, con todo lo registrado.
    None si ese momento es anterior a la partida."""
    ini = _partida(cuenta)
    if ini:
        if hasta and hasta < _dia(ini, -1):
            return None
        if antes_de and antes_de < ini:
            return None
    return (cuenta.get("saldo_inicial") or 0) + _suma(conn, cuenta["id"], ini, hasta, antes_de)


def saldo(conn: sqlite3.Connection, cuenta_id: int, hasta: str | None = None, antes_de: str | None = None) -> int | None:
    """Saldo de la cuenta al final del día `hasta` (o antes del día `antes_de`). 0 si la cuenta no existe; None si ese
    momento es anterior a su saldo inicial."""
    cuenta = fila(conn, "SELECT * FROM cuentas WHERE id = ?", (cuenta_id,))
    if not cuenta:
        return 0
    return _saldo(conn, cuenta, hasta=hasta, antes_de=antes_de)


def _dias_desde(fecha: str, hoy: str) -> int:
    return (date.fromisoformat(hoy) - date.fromisoformat(fecha)).days


def _verificacion(v: dict, hoy: str) -> dict:
    return {**v, "punto_partida": bool(v["punto_partida"]), "coincide": v["diferencia"] == 0,
            "dias": _dias_desde(v["fecha"], hoy)}


def _ultima_verificacion(conn: sqlite3.Connection, cuenta_id: int, hasta: str | None, hoy: str) -> dict | None:
    sql = _SQL_VERIFICACION + " WHERE v.cuenta_id = :c" + (" AND v.fecha <= :hasta" if hasta else "")
    v = fila(conn, sql + " ORDER BY v.fecha DESC, v.id DESC LIMIT 1", {"c": cuenta_id, "hasta": hasta})
    return _verificacion(v, hoy) if v else None


def _segun_ultimo_cuadre(conn: sqlite3.Connection, cuenta: dict, hasta: str | None) -> dict | None:
    """SER-05: lo que quedó en la caja en el último cuadre (hasta ese día) comparado con el saldo del programa."""
    cierre = fila(conn, _ULTIMO_CUADRE.format(condicion="AND fecha <= :hasta" if hasta else ""), {"hasta": hasta})
    if not cierre:
        return None
    programa = _saldo(conn, cuenta, hasta=cierre["fecha"])
    diferencia = None if programa is None else cierre["queda_en_caja"] - programa
    return {"fecha": cierre["fecha"], "valor": cierre["queda_en_caja"], "saldo_programa": programa,
            "diferencia": diferencia, "coincide": diferencia == 0}


def _renglon(conn: sqlite3.Connection, cuenta: dict, valor: int | None, hasta: str | None, caja_id: int | None,
             hoy: str) -> dict:
    es_caja = cuenta["id"] == caja_id
    return {**cuenta, "saldo": valor, "sin_partida": _partida(cuenta) is None, "inactiva": not cuenta["activa"],
            "es_caja": es_caja, "segun_ultimo_cuadre": _segun_ultimo_cuadre(conn, cuenta, hasta) if es_caja else None,
            "ultima_verificacion": _ultima_verificacion(conn, cuenta["id"], hasta, hoy), "fuente": fuente(cuenta)}


def saldos(conn: sqlite3.Connection, hasta: str | None = None) -> list[dict]:
    """Las cuentas activas (en su orden) y después las desactivadas cuyo saldo no es cero (REN-05)."""
    hoy = hoy_local()
    caja = cuenta_caja(conn)
    caja_id = caja["id"] if caja else None
    activas, inactivas = [], []
    for c in filas(conn, "SELECT * FROM cuentas ORDER BY orden, id"):
        valor = _saldo(conn, c, hasta=hasta)
        if not c["activa"] and not valor:
            continue
        (activas if c["activa"] else inactivas).append(_renglon(conn, c, valor, hasta, caja_id, hoy))
    return activas + inactivas


def cuenta_saldo(conn: sqlite3.Connection, cuenta_id: int, hasta: str | None = None) -> dict | None:
    """El renglón de saldos() de una cuenta (también si está desactivada). None si no existe."""
    cuenta = fila(conn, "SELECT * FROM cuentas WHERE id = ?", (cuenta_id,))
    if not cuenta:
        return None
    caja = cuenta_caja(conn)
    return _renglon(conn, cuenta, _saldo(conn, cuenta, hasta=hasta), hasta, caja["id"] if caja else None, hoy_local())


# ---------------------------------------------------------------------------------------------------------------------
# Extracto
# ---------------------------------------------------------------------------------------------------------------------
_SQL_EXTRACTO = f"""
SELECT m.id, m.fecha, m.tipo, m.valor, m.cuenta_id, m.cuenta_destino_id, m.guia, m.descripcion,
       c.nombre AS categoria, c.clave AS categoria_clave, t.nombre AS tercero,
       cu.nombre AS cuenta, cd.nombre AS cuenta_destino, ({_EFECTO}) AS efecto
FROM movimientos m
LEFT JOIN categorias c ON c.id = m.categoria_id
LEFT JOIN terceros t ON t.id = m.tercero_id
LEFT JOIN cuentas cu ON cu.id = m.cuenta_id
LEFT JOIN cuentas cd ON cd.id = m.cuenta_destino_id
WHERE {_TOCA} AND m.fecha >= :desde AND m.fecha <= :hasta
ORDER BY m.fecha, m.id
"""


def etiqueta(m: dict) -> str:
    """El nombre del tipo, como etiquetaTipo() de app.js (en el extracto no hay créditos: no mueven cuentas)."""
    clave = m.get("categoria_clave") or ""
    if m["tipo"] == "ingreso":
        return "Pago de crédito" if clave == "recaudo" else "Ingreso" if clave == "otros_ingresos" else "Venta"
    if m["tipo"] == "egreso":
        return "Entrega" if clave == "propietaria" else "Gasto"
    return "Traslado" if m["tipo"] == "transferencia" else (m["tipo"] or "")


def detalle(m: dict, cuenta_id: int) -> str:
    """«Desde Efectivo (caja) · Consignación», «Guía 2936955101165 · Ana Ruiz», o la categoría."""
    if m["tipo"] == "transferencia":
        if m["cuenta_destino_id"] == cuenta_id:
            partes = [f"Desde {m.get('cuenta') or 'otra cuenta'}"]
        else:
            partes = [f"Hacia {m.get('cuenta_destino') or 'otra cuenta'}"]
        partes.append(m.get("descripcion"))
    else:
        partes = [f"Guía {m['guia']}" if m.get("guia") else None, m.get("tercero"), m.get("descripcion")]
    texto = " · ".join(p for p in partes if p)
    return texto or (m.get("categoria") or "")


def extracto(conn: sqlite3.Connection, cuenta_id: int, desde: str | None = None, hasta: str | None = None,
             limite: int | None = None) -> dict | None:
    """Extracto de la cuenta entre `desde` y `hasta` (ya normalizadas). None si la cuenta no existe.

    Sin `hasta`: hoy. Sin `desde`: la fecha de partida (sin partida, el primer movimiento de la cuenta; sin nada, hoy).
    `primera_fecha` es esa misma fecha (None si la cuenta no tiene partida ni movimientos), aunque se pida otro rango:
    con ella la pantalla sabe desde dónde va «Todo». Nunca pasa de hoy: con un saldo inicial que empieza mañana (la
    caja ajustada al cuadre de hoy), «Todo» es hoy (QA1-administradora-04).
    Lo anterior a la partida no se muestra ni suma (antes_de_partida, n_antes_de_partida). Los totales y el saldo de
    cada renglón salen de todo el rango; si hay más de `limite` renglones (por defecto LIMITE_FILAS; 0 = todos) solo
    van los últimos y `omitidas` resume los demás: {n, entradas, salidas, saldo (el saldo después de ellos)}."""
    cuenta = fila(conn, "SELECT * FROM cuentas WHERE id = ?", (cuenta_id,))
    if not cuenta:
        return None
    hoy = hoy_local()
    hasta = hasta or hoy
    ini = _partida(cuenta)
    primera = ini or escalar(conn, f"SELECT MIN(m.fecha) FROM movimientos m WHERE {_TOCA}", {"c": cuenta_id})
    if primera and primera > hoy:
        primera = hoy
    if not desde:
        desde = min(primera or hasta, hasta)
    if desde > hasta:
        raise ErrorValidacion(f"La fecha inicial ({fecha_corta(desde)}) debe ser anterior a la final "
                              f"({fecha_corta(hasta)}). Revise las fechas.")
    inicio = max(desde, ini) if ini else desde
    antes_de_partida = bool(ini and desde < ini)
    n_antes = 0
    if antes_de_partida:
        n_antes = escalar(conn, f"SELECT COUNT(*) FROM movimientos m WHERE {_TOCA} AND m.fecha >= :d AND m.fecha < :i "
                                "AND m.fecha <= :h", {"c": cuenta_id, "d": desde, "i": ini, "h": hasta}, 0)
    salida = {"cuenta": cuenta, "desde": desde, "hasta": hasta, "inicio": inicio, "partida": ini,
              "primera_fecha": primera, "sin_partida": ini is None, "antes_de_partida": antes_de_partida,
              "n_antes_de_partida": n_antes,
              "saldo_inicial": None, "saldo_final": None, "entradas": 0, "salidas": 0, "n_entradas": 0,
              "n_salidas": 0, "total_filas": 0, "omitidas": None, "filas": []}
    if ini and hasta < _dia(ini, -1):
        return salida                                   # todo el rango es anterior a la partida: no hay saldo
    inicial = _saldo(conn, cuenta, antes_de=inicio)
    movs = filas(conn, _SQL_EXTRACTO, {"c": cuenta_id, "desde": inicio, "hasta": hasta}) if inicio <= hasta else []
    corriente = inicial
    entradas = salidas = n_entradas = n_salidas = 0
    for m in movs:
        corriente += m["efecto"]
        m["saldo"] = corriente
        if m["efecto"] > 0:
            entradas += m["efecto"]
            n_entradas += 1
        elif m["efecto"] < 0:
            salidas -= m["efecto"]
            n_salidas += 1
    tope = LIMITE_FILAS if limite is None else limite
    omitidas = None
    if tope and len(movs) > tope:
        fuera, movs = movs[:-tope], movs[-tope:]
        omitidas = {"n": len(fuera), "entradas": sum(m["efecto"] for m in fuera if m["efecto"] > 0),
                    "salidas": -sum(m["efecto"] for m in fuera if m["efecto"] < 0), "saldo": fuera[-1]["saldo"]}
    adjuntos = {}
    if movs:
        adjuntos = dict(conn.execute(
            "SELECT movimiento_id, COUNT(*) FROM adjuntos WHERE borrado_en IS NULL "
            "AND movimiento_id IN (SELECT value FROM json_each(?)) GROUP BY movimiento_id",
            (json.dumps([m["id"] for m in movs]),)).fetchall())
    renglones = []
    for m in movs:
        renglones.append({"id": m["id"], "fecha": m["fecha"], "tipo": m["tipo"], "valor": m["valor"],
                          "efecto": m["efecto"], "saldo": m["saldo"], "etiqueta": etiqueta(m),
                          "detalle": detalle(m, cuenta_id), "categoria": m["categoria"],
                          "categoria_clave": m["categoria_clave"], "cuenta_id": m["cuenta_id"],
                          "cuenta_destino_id": m["cuenta_destino_id"], "n_adjuntos": adjuntos.get(m["id"], 0),
                          "guia": m["guia"], "tercero": m["tercero"], "descripcion": m["descripcion"]})
    salida.update({"saldo_inicial": inicial, "saldo_final": corriente, "entradas": entradas, "salidas": salidas,
                   "n_entradas": n_entradas, "n_salidas": n_salidas,
                   "total_filas": len(renglones) + (omitidas["n"] if omitidas else 0),
                   "omitidas": omitidas, "filas": renglones})
    return salida


# ---------------------------------------------------------------------------------------------------------------------
# Saldos iniciales (F06) y ajuste al cuadre (SER-05)
# ---------------------------------------------------------------------------------------------------------------------
def _ultimo_cuadre_antes(conn: sqlite3.Connection, fecha: str) -> dict | None:
    return fila(conn, _ULTIMO_CUADRE.format(condicion="AND fecha < :fecha"), {"fecha": fecha})


def propuestas_partida(conn: sqlite3.Connection, fecha: str | None = None) -> dict:
    """Lo que propone el diálogo «¿Con cuánto empezó el día cada cuenta?» para `fecha` (por defecto hoy).

    -> {fecha, cuentas: [{id, nombre, tipo, clave, atajo, saldo_inicial, fecha_saldo_inicial, sin_partida, es_caja,
       propuesta, origen ("cuadre" | "programa" | None), cuadre ({fecha, valor} o None)}]}
    La caja propone lo que quedó en el último cuadre antes de ese día; las demás cuentas con partida, el saldo que
    calcula el programa al empezar ese día; sin partida, nada."""
    hoy = hoy_local()
    fecha = normalizar_fecha(fecha, "fecha de los saldos") if fecha else hoy
    if fecha > hoy:
        raise ErrorValidacion(f"La fecha de los saldos ({fecha_corta(fecha)}) no puede ser posterior a hoy.")
    caja = cuenta_caja(conn)
    cuadre = _ultimo_cuadre_antes(conn, fecha) if caja else None
    lista = []
    for c in filas(conn, "SELECT * FROM cuentas WHERE activa = 1 ORDER BY orden, id"):
        es_caja = bool(caja) and c["id"] == caja["id"]
        item = {k: c[k] for k in ("id", "nombre", "tipo", "clave", "atajo", "saldo_inicial", "fecha_saldo_inicial")}
        item.update({"sin_partida": _partida(c) is None, "es_caja": es_caja, "propuesta": None, "origen": None,
                     "cuadre": None})
        if es_caja and cuadre:
            item["cuadre"] = {"fecha": cuadre["fecha"], "valor": cuadre["queda_en_caja"]}
            item.update(propuesta=cuadre["queda_en_caja"], origen="cuadre")
        elif not item["sin_partida"]:
            valor = _saldo(conn, c, antes_de=fecha)
            if valor is not None:
                item.update(propuesta=valor, origen="programa")
        lista.append(item)
    return {"fecha": fecha, "cuentas": lista}


def fijar_saldos_iniciales(conn: sqlite3.Connection, fecha, saldos: Iterable[tuple[int, int | None]],
                           usuario_id: int | None) -> int:
    """Pone saldo_inicial = valor y fecha_saldo_inicial = fecha a cada (cuenta_id, valor). Devuelve cuantas cambiaron
    (las que ya tenian ese saldo y esa fecha no se tocan ni van a la bitacora).

    Revisa todo antes de escribir: fecha valida, no posterior a hoy y de un mes abierto (F14, 423); cada cuenta existe y
    aparece una sola vez; cada valor es un entero escrito, no negativo y razonable. Si algo falla, ErrorValidacion
    (400) y no se guarda nada. Llamela dentro de db.transaccion(conn)."""
    fecha = normalizar_fecha(fecha, "fecha de los saldos")
    if fecha > hoy_local():
        raise ErrorValidacion(f"La fecha de los saldos ({fecha_corta(fecha)}) no puede ser posterior a hoy.")
    saldos = list(saldos)
    if not saldos:
        raise ErrorValidacion("No llegó ningún saldo para guardar.")
    if len(saldos) > CUENTAS_POR_ENVIO:
        raise ErrorValidacion(f"Demasiadas cuentas en un solo envío (máximo {CUENTAS_POR_ENVIO}).")
    actuales = {c["id"]: c for c in filas(conn, "SELECT id, nombre, saldo_inicial, fecha_saldo_inicial FROM cuentas")}
    vistas: set[int] = set()
    cambios = []
    for cuenta_id, valor in saldos:
        cuenta = actuales.get(cuenta_id)
        if cuenta is None:
            raise ErrorValidacion("Una de las cuentas no existe. Recargue la página e intente de nuevo.")
        nombre = cuenta["nombre"]
        if cuenta_id in vistas:
            raise ErrorValidacion(f"La cuenta «{nombre}» aparece dos veces.")
        vistas.add(cuenta_id)
        if valor is None:
            raise ErrorValidacion(f"Escriba el saldo de «{nombre}» (si no tiene dinero, escriba 0).")
        if isinstance(valor, bool) or not isinstance(valor, int):
            raise ErrorValidacion(f"El saldo de «{nombre}» debe ser un número entero de pesos.")
        if valor < 0:
            raise ErrorValidacion(f"El saldo de «{nombre}» no puede ser negativo.")
        if valor > SALDO_MAXIMO:
            raise ErrorValidacion(f"El saldo de «{nombre}» es demasiado grande. Revise que esté bien escrito.")
        if cuenta["saldo_inicial"] != valor or (cuenta["fecha_saldo_inicial"] or "") != fecha:
            cambios.append((cuenta, valor))
    if cambios:
        periodos.verificar_mes_abierto(conn, fecha)
    for cuenta, valor in cambios:
        conn.execute("UPDATE cuentas SET saldo_inicial = ?, fecha_saldo_inicial = ? WHERE id = ?",
                     (valor, fecha, cuenta["id"]))
        bitacora(conn, usuario_id, "saldo_inicial", "cuenta", cuenta["id"],
                 f"{cuenta['nombre']}: {formato_pesos(valor)} desde el {fecha_corta(fecha)} (antes {_antes(cuenta)})")
    return len(cambios)


def _antes(cuenta: dict) -> str:
    """«$ 0, sin fecha» o «$ 100.000 desde el 01/03/2026»: la partida que tenía la cuenta (para la bitácora)."""
    texto = formato_pesos(cuenta.get("saldo_inicial") or 0)
    desde = cuenta.get("fecha_saldo_inicial")
    return texto + (f" desde el {fecha_corta(desde)}" if desde else ", sin fecha")


def ajustar_al_cuadre(conn: sqlite3.Connection, cuenta_id: int, fecha_cuadre: str | None,
                      usuario_id: int | None) -> dict | None:
    """SER-05: el saldo inicial de la caja pasa a ser lo que quedó en el último cuadre, desde el día siguiente. No
    crea movimientos. None si la cuenta no existe; ErrorValidacion si no es la caja o no hay cuadre;
    CuadreMasReciente si `fecha_cuadre` ya no es el último; MesCerrado si el día siguiente es de un mes cerrado.
    Llamela dentro de db.transaccion(conn). Devuelve el renglón de saldos() de la cuenta."""
    cuenta = fila(conn, "SELECT * FROM cuentas WHERE id = ?", (cuenta_id,))
    if not cuenta:
        return None
    caja = cuenta_caja(conn)
    if not caja or caja["id"] != cuenta_id:
        raise ErrorValidacion(f"«{cuenta['nombre']}» no es la cuenta de la caja: solo el efectivo de la caja se ajusta "
                              "a lo que quedó en un cuadre.")
    cierre = fila(conn, _ULTIMO_CUADRE.format(condicion=""))
    if not cierre:
        raise ErrorValidacion("No hay un cuadre con lo que quedó en la caja para ajustar el saldo. Cierre la caja "
                              "primero.")
    if fecha_cuadre and fecha_cuadre != cierre["fecha"]:
        raise CuadreMasReciente(cierre["fecha"], cierre["queda_en_caja"])
    nueva = _dia(cierre["fecha"], 1)
    periodos.verificar_mes_abierto(conn, nueva)
    valor = cierre["queda_en_caja"]
    conn.execute("UPDATE cuentas SET saldo_inicial = ?, fecha_saldo_inicial = ? WHERE id = ?", (valor, nueva, cuenta_id))
    bitacora(conn, usuario_id, "ajustar_saldo_cuadre", "cuenta", cuenta_id,
             f"{cuenta['nombre']}: saldo inicial {formato_pesos(valor)} desde el {fecha_corta(nueva)}, lo que quedó "
             f"en el cuadre del {fecha_corta(cierre['fecha'])} (antes {_antes(cuenta)})")
    return cuenta_saldo(conn, cuenta_id)


# ---------------------------------------------------------------------------------------------------------------------
# Verificar el saldo (F11)
# ---------------------------------------------------------------------------------------------------------------------
def fuente(cuenta: dict) -> str:
    """Contra qué se compara el saldo: «Nequi», «Daviplata», «el banco», «la aplicación» o «el conteo»."""
    nombre = texto_comparable(cuenta.get("nombre") or "") or ""
    if "nequi" in nombre:
        return "Nequi"
    if "daviplata" in nombre:
        return "Daviplata"
    return {"banco": "el banco", "efectivo": "el conteo"}.get(cuenta.get("tipo"), "la aplicación")


def verificaciones(conn: sqlite3.Connection, cuenta_id: int, limite: int = VERIFICACIONES_EN_LISTA) -> dict | None:
    """{cuenta (renglón de saldos() con `fuente`), verificaciones (las últimas, la más reciente primero),
    desde_sugerido (el día siguiente a la última verificación; si no hay, la fecha de partida; nunca después de hoy:
    si la última fue hoy, el día sigue)}. None si no existe."""
    cuenta = cuenta_saldo(conn, cuenta_id)
    if cuenta is None:
        return None
    hoy = hoy_local()
    lista = [_verificacion(v, hoy) for v in filas(
        conn, _SQL_VERIFICACION + " WHERE v.cuenta_id = ? ORDER BY v.fecha DESC, v.id DESC LIMIT ?", (cuenta_id, limite))]
    desde = _dia(lista[0]["fecha"], 1) if lista else _partida(cuenta)
    if desde and desde > hoy:
        desde = hoy
    return {"cuenta": {**cuenta, "fuente": fuente(cuenta)}, "verificaciones": lista, "desde_sugerido": desde}


def verificar(conn: sqlite3.Connection, cuenta_id: int, fecha: str | None, saldo_real, observaciones=None,
              punto_partida: bool = False, usuario_id: int | None = None) -> dict | None:
    """Guarda el saldo que muestra Nequi o el banco al terminar el día `fecha` (si es hoy, el de ahora) junto al del
    programa. Con punto_partida, ese saldo pasa a ser el saldo inicial desde el día siguiente (no crea movimientos; el
    día siguiente no puede ser de un mes cerrado). Si `fecha` es hoy, el día no ha terminado: el saldo inicial queda
    hoy, el de ahora menos lo ya registrado hoy, y lo que se registre después cuenta (con el día siguiente quedaba por
    fuera sin aviso, QA1-administradora-01); si eso diera negativo, a lo de hoy le falta una salida o le sobra una
    entrada (ErrorValidacion). Verificar un día de un mes cerrado sí se puede: no cambia nada del mes. Una cuenta
    sin saldo inicial solo se verifica tomando el saldo como punto de partida, y sin diferencia (no hay con qué
    comparar). -> {verificacion, cuenta}. None si la cuenta no existe. Llamela dentro de db.transaccion(conn)."""
    cuenta = fila(conn, "SELECT * FROM cuentas WHERE id = ?", (cuenta_id,))
    if not cuenta:
        return None
    nombre = cuenta["nombre"]
    if not str(fecha or "").strip():
        raise ErrorValidacion("Escriba la fecha del saldo que va a comparar.")
    fecha = normalizar_fecha(fecha, "fecha del saldo")
    hoy = hoy_local()
    if fecha > hoy:
        raise ErrorValidacion(f"La fecha del saldo ({fecha_corta(fecha)}) no puede ser posterior a hoy.")
    if saldo_real is None:
        raise ErrorValidacion(f"Escriba el saldo que muestra {fuente(cuenta)} "
                              f"{'ahora' if fecha == hoy else 'al terminar ese día'}.")
    if isinstance(saldo_real, bool) or not isinstance(saldo_real, int):
        raise ErrorValidacion("El saldo debe ser un número entero de pesos.")
    if saldo_real < 0:
        raise ErrorValidacion("El saldo no puede ser negativo.")
    if saldo_real > SALDO_MAXIMO:
        raise ErrorValidacion("El saldo es demasiado grande. Revise que esté bien escrito.")
    obs = limpiar_texto(observaciones)
    if obs and len(obs) > LARGO_OBSERVACIONES:
        raise ErrorValidacion(f"Las observaciones son muy largas (máximo {LARGO_OBSERVACIONES} caracteres).")
    ini = _partida(cuenta)
    if ini is None and not punto_partida:
        raise ErrorValidacion(f"«{nombre}» no tiene saldo inicial: marque «Tomar este saldo como nuevo punto de "
                              "partida» para empezar a contar desde ese día.")
    if ini and fecha < _dia(ini, -1):
        raise ErrorValidacion(f"El saldo de «{nombre}» se cuenta desde su saldo inicial del {fecha_corta(ini)}: "
                              f"verifique un día desde el {fecha_corta(_dia(ini, -1))}.")
    real = f"{nombre} al {fecha_corta(fecha)}: según {fuente(cuenta)} {formato_pesos(saldo_real)}"
    if ini is None:
        # Sin saldo inicial el programa no conoce el saldo (lo registrado contado desde cero no es un saldo): no hay
        # con qué comparar. Se guarda el real como el del programa, para que nadie vea un descuadre que no hubo.
        programa, diferencia = saldo_real, 0
        resumen = f"{real}; sin saldo inicial, no había con qué comparar"
    else:
        programa = _saldo(conn, cuenta, hasta=fecha)
        diferencia = saldo_real - programa
        resultado = "coincide" if diferencia == 0 else f"diferencia de {formato_pesos(diferencia)}"
        resumen = f"{real}, según el programa {formato_pesos(programa)}; {resultado}"
    nueva, inicial, de_hoy = _dia(fecha, 1), saldo_real, 0
    if punto_partida and fecha == hoy:
        # Hoy no ha terminado: lo que se registre después, también con la fecha de hoy, debe contar. El saldo inicial
        # queda hoy, con lo que la cuenta tenía al empezar el día según lo ya registrado.
        nueva, de_hoy = hoy, _suma(conn, cuenta_id, hoy, hoy)
        inicial = saldo_real - de_hoy
        if inicial < 0:
            raise ErrorValidacion(f"Con lo registrado hoy, {nombre} habría empezado el día en {formato_pesos(inicial)}: "
                                  "falta registrar una salida de hoy o sobra una entrada. Revise los movimientos de hoy "
                                  "o quite la marca de «Tomar este saldo como nuevo punto de partida».")
    if punto_partida:
        periodos.verificar_mes_abierto(conn, nueva)
    vid = conn.execute("""INSERT INTO verificaciones_saldo(cuenta_id, fecha, saldo_programa, saldo_real, diferencia,
                                                           punto_partida, observaciones, usuario_id)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                       (cuenta_id, fecha, programa, saldo_real, diferencia, 1 if punto_partida else 0, obs,
                        usuario_id)).lastrowid
    bitacora(conn, usuario_id, "verificar_saldo", "cuenta", cuenta_id, resumen + (f". {obs}" if obs else ""))
    if punto_partida:
        conn.execute("UPDATE cuentas SET saldo_inicial = ?, fecha_saldo_inicial = ? WHERE id = ?",
                     (inicial, nueva, cuenta_id))
        cuenta_hoy = (f": según {fuente(cuenta)} {formato_pesos(saldo_real)}, {'menos' if de_hoy > 0 else 'más'} "
                      f"{formato_pesos(abs(de_hoy))} de lo registrado ese día") if de_hoy else ""
        bitacora(conn, usuario_id, "saldo_punto_partida", "cuenta", cuenta_id,
                 f"{nombre}: saldo inicial {formato_pesos(inicial)} desde el {fecha_corta(nueva)}, tomado de la "
                 f"verificación del {fecha_corta(fecha)}{cuenta_hoy} (antes {_antes(cuenta)})")
    v = fila(conn, _SQL_VERIFICACION + " WHERE v.id = ?", (vid,))
    return {"verificacion": _verificacion(v, hoy), "cuenta": cuenta_saldo(conn, cuenta_id)}


# ---------------------------------------------------------------------------------------------------------------------
# Crear y cambiar cuentas (CF3, SER-14)
# ---------------------------------------------------------------------------------------------------------------------
CAMPOS_CUENTA = ("nombre", "tipo", "atajo", "activa", "orden", "saldo_inicial", "fecha_saldo_inicial")


def _comparable(nombre: str | None) -> str:
    return " ".join((texto_comparable(nombre or "") or "").split())


def _cambios(antes: dict, despues: dict) -> list[str]:
    """Lo que cambió, en palabras, para la bitácora."""
    cambios = []
    if antes["nombre"] != despues["nombre"]:
        cambios.append(f"nombre «{despues['nombre']}» (antes «{antes['nombre']}»)")
    if antes["tipo"] != despues["tipo"]:
        cambios.append(f"tipo {despues['tipo']} (antes {antes['tipo']})")
    if (antes["atajo"] or None) != despues["atajo"]:
        cambios.append(f"tecla {despues['atajo'] or 'ninguna'} (antes {antes['atajo'] or 'ninguna'})")
    if bool(antes["activa"]) != bool(despues["activa"]):
        cambios.append("activada" if despues["activa"] else "desactivada")
    if antes["orden"] != despues["orden"]:
        cambios.append(f"orden {despues['orden']} (antes {antes['orden']})")
    if (antes["saldo_inicial"] or 0) != despues["saldo_inicial"] or \
            (antes["fecha_saldo_inicial"] or None) != despues["fecha_saldo_inicial"]:
        cambios.append(f"saldo inicial {_antes(despues)} (antes {_antes(antes)})")
    return cambios


def guardar_cuenta(conn: sqlite3.Connection, cuenta_id: int | None, datos: dict, usuario_id: int | None,
                   confirmar_saldo: bool = False) -> dict | None:
    """Crea una cuenta (cuenta_id None) o cambia una (solo los campos de `datos`: lo que no llega queda como estaba).
    None si la cuenta no existe. Revisa (400): nombre obligatorio, de LARGO_NOMBRE caracteres como mucho y único sin
    importar mayúsculas, tildes ni espacios; tipo; tecla de F1 a F8, nunca F4 (Crédito en la caja) ni la de otra cuenta
    activa; saldo inicial entero, no negativo y razonable, con fecha no posterior a hoy y de un mes abierto (423)
    cuando cambia; la cuenta de la caja no se desactiva ni deja de ser de efectivo. Desactivar una cuenta con saldo
    sin confirmar_saldo lanza SaldoSinConfirmar (409). Llamela dentro de db.transaccion(conn)."""
    actual = None
    if cuenta_id is not None:
        actual = fila(conn, "SELECT * FROM cuentas WHERE id = ?", (cuenta_id,))
        if not actual:
            return None
    base = actual or {"nombre": None, "tipo": None, "atajo": None, "activa": 1,
                      "orden": (escalar(conn, "SELECT MAX(orden) FROM cuentas", (), 0) or 0) + 1,
                      "saldo_inicial": 0, "fecha_saldo_inicial": None}
    v = {k: datos[k] if k in datos else base[k] for k in CAMPOS_CUENTA}
    for k in ("activa", "orden", "saldo_inicial"):            # un null en estos es «no lo cambie»
        if v[k] is None:
            v[k] = base[k] if base[k] is not None else 0

    nombre = limpiar_texto(v["nombre"])
    if not nombre:
        raise ErrorValidacion("Escriba el nombre de la cuenta.")
    if len(nombre) > LARGO_NOMBRE:
        raise ErrorValidacion(f"El nombre de la cuenta es muy largo (máximo {LARGO_NOMBRE} caracteres).")
    clave = _comparable(nombre)
    for otra in filas(conn, "SELECT id, nombre FROM cuentas"):
        if otra["id"] != cuenta_id and _comparable(otra["nombre"]) == clave:
            raise ErrorValidacion(f"Ya hay una cuenta llamada «{otra['nombre']}». Use otro nombre.")
    tipo = v["tipo"]
    if tipo not in TIPOS:
        raise ErrorValidacion("Elija el tipo de la cuenta: efectivo, digital (Nequi y otras) o banco.")
    atajo = str(v["atajo"] or "").strip().upper() or None
    if atajo == TECLA_CREDITO:
        raise ErrorValidacion("La tecla F4 es la de Crédito en la caja. Elija otra.")
    if atajo and atajo not in TECLAS:
        raise ErrorValidacion("La tecla de la cuenta debe ser una de F1 a F8 (menos F4, que es la de Crédito).")
    activa = 1 if v["activa"] else 0
    if activa and atajo:
        otra = fila(conn, "SELECT nombre FROM cuentas WHERE activa = 1 AND UPPER(TRIM(COALESCE(atajo, ''))) = ? "
                          "AND id IS NOT ? ORDER BY orden, id LIMIT 1", (atajo, cuenta_id))
        if otra:
            raise ErrorValidacion(f"La tecla {atajo} ya es de «{otra['nombre']}». Elija otra o quítesela a esa cuenta.")
    orden = v["orden"]
    if isinstance(orden, bool) or not isinstance(orden, int) or abs(orden) > 1_000_000:
        raise ErrorValidacion("El orden debe ser un número entero pequeño.")
    saldo_inicial = v["saldo_inicial"]
    if isinstance(saldo_inicial, bool) or not isinstance(saldo_inicial, int):
        raise ErrorValidacion("El saldo inicial debe ser un número entero de pesos.")
    if saldo_inicial < 0:
        raise ErrorValidacion("El saldo inicial no puede ser negativo.")
    if saldo_inicial > SALDO_MAXIMO:
        raise ErrorValidacion("El saldo inicial es demasiado grande. Revise que esté bien escrito.")
    texto_fecha = str(v["fecha_saldo_inicial"] or "").strip()
    fecha = normalizar_fecha(texto_fecha, "fecha del saldo inicial") if texto_fecha else None
    cambia_partida = (actual is None and fecha is not None) or (actual is not None and (
        (actual["saldo_inicial"] or 0) != saldo_inicial or _partida(actual) != fecha))
    if cambia_partida and fecha:
        if fecha > hoy_local():
            raise ErrorValidacion(f"La fecha del saldo inicial ({fecha_corta(fecha)}) no puede ser posterior a hoy.")
        periodos.verificar_mes_abierto(conn, fecha)
    if actual:
        caja = cuenta_caja(conn)
        if caja and caja["id"] == cuenta_id:
            if not activa:
                raise ErrorValidacion(f"«{actual['nombre']}» es la cuenta de la caja: no se puede desactivar.")
            if tipo != "efectivo":
                raise ErrorValidacion(f"«{actual['nombre']}» es la cuenta de la caja: debe seguir siendo de efectivo.")
        if actual["activa"] and not activa and not confirmar_saldo:
            valor = _saldo(conn, actual)
            if valor:
                raise SaldoSinConfirmar(actual, valor)

    valores = {"nombre": nombre, "tipo": tipo, "atajo": atajo, "activa": activa, "orden": orden,
               "saldo_inicial": saldo_inicial, "fecha_saldo_inicial": fecha}
    if actual is None:
        nuevo = conn.execute("""INSERT INTO cuentas(nombre, tipo, atajo, activa, orden, saldo_inicial, fecha_saldo_inicial)
                                VALUES (:nombre, :tipo, :atajo, :activa, :orden, :saldo_inicial,
                                        :fecha_saldo_inicial)""", valores).lastrowid
        bitacora(conn, usuario_id, "crear", "cuenta", nuevo,
                 f"{nombre} ({tipo}{', tecla ' + atajo if atajo else ''}"
                 f"{', saldo inicial ' + _antes(valores) if fecha else ''})")
        return fila(conn, "SELECT * FROM cuentas WHERE id = ?", (nuevo,))
    cambios = _cambios(actual, valores)
    if cambios:
        conn.execute("""UPDATE cuentas SET nombre = :nombre, tipo = :tipo, atajo = :atajo, activa = :activa,
                        orden = :orden, saldo_inicial = :saldo_inicial, fecha_saldo_inicial = :fecha_saldo_inicial
                        WHERE id = :id""", {**valores, "id": cuenta_id})
        accion = ("desactivar" if actual["activa"] and not activa else
                  "activar" if not actual["activa"] and activa else "editar")
        bitacora(conn, usuario_id, accion, "cuenta", cuenta_id, f"{actual['nombre']}: " + "; ".join(cambios))
    return fila(conn, "SELECT * FROM cuentas WHERE id = ?", (cuenta_id,))
