"""Registro, edicion y anulacion de movimientos de dinero.

Meses cerrados (F14): crear, actualizar (fecha anterior y nueva), anular y restaurar lanzan periodos.MesCerrado
(respuesta 423) si la fecha es de un mes cerrado, antes de escribir nada. Y periodos.CierrePosterior (también 423) si
hay meses cerrados DESPUÉS de la fecha y la operación cambia si un crédito estaba pendiente al cierre de esos meses
(QA1-administradora-02): crear, anular, restaurar un crédito o cambiarle «a crédito», el valor o la fecha; anular un
pago de créditos (los suelta) o cambiarle la fecha (mueve cobrado_en). Lo importado lo revisa el importador.

Lo que no se cambia por aqui (el editor lo muestra deshabilitado con la razon: `limites()`, MV9):
- La entrega del cierre de caja (origen «cierre», SER-04): solo descripcion y comprobante. El valor, la cuenta o la
  fecha se cambian reabriendo la caja de ese dia y cerrandola de nuevo; tampoco se anula aparte (al reabrir la caja
  se anula sola: `caja.reabrir` llama a anular(); el candado de la anulacion esta en la ruta, con razon_no_anulable).
- El pago de creditos (SER-13, PE-30): todo movimiento que tiene creditos pagados con el (`tiene_creditos`), venga de
  Cartera (origen «cobro»), de «Depurar la cartera», de la importacion o de la Cartera anterior. Ni tipo ni credito, y
  su categoria es siempre «Recaudo» (con otra contaria como venta el mismo dinero). Si cambia su fecha, los creditos
  que paga quedan pagados en esa fecha (no puede quedar antes de ellos). El valor del pago registrado en Cartera es la
  suma de sus creditos y no se cambia; el del ingreso que ya estaba y se unio a su credito si (puede ser distinto).
  Al anularlo sus creditos vuelven a quedar pendientes y quedan anotados en `creditos_soltados` (PE-31): ya no se
  restaura, se registra de nuevo desde Cartera.
- Un credito ya cobrado: ni valor ni forma de pago.
- La categoria es del mismo tipo del movimiento (SER-13): un ingreso no queda en una categoria de gastos.
"""
from __future__ import annotations

import json
import sqlite3

from ..db import bitacora, escalar, fila, filas
# ErrorValidacion vive en util; se re-exporta aqui porque el resto del programa la importa desde este modulo.
# normalizar_fecha tambien queda disponible como mv.normalizar_fecha.
from ..util import ErrorValidacion, ahora, fecha_corta, limpiar_texto, normalizar_fecha, normalizar_guia  # noqa: F401
from ..util import formato_pesos
from . import abonos, periodos

TIPOS = ("ingreso", "egreso", "transferencia")
CAMPOS_EDITABLES = (
    "fecha", "tipo", "cuenta_id", "cuenta_destino_id", "categoria_id", "valor", "es_credito",
    "guia", "orden", "comprobante", "tercero_id", "destino", "destinatario", "descripcion",
)
CAMPOS_LIBRES_DEL_CIERRE = ("descripcion", "comprobante")
# Lo que no cambia en ningun pago de creditos (en el de Cartera, ademas, el valor)
CAMPOS_FIJOS_DEL_PAGO = ("tipo", "es_credito", "categoria_id")
_NOMBRE_TIPO = {"ingreso": "ingresos", "egreso": "gastos"}


def cuentas_por_clave(conn: sqlite3.Connection) -> dict[str, int]:
    return {r["clave"]: r["id"] for r in conn.execute("SELECT id, clave FROM cuentas WHERE clave IS NOT NULL")}


def _validar(m: dict) -> dict:
    # Solo AAAA-MM-DD (con o sin hora detras): otra forma de escribir el mismo dia no debe colarse (SER-09, SER-16).
    m["fecha"] = normalizar_fecha(m.get("fecha"))
    if m.get("tipo") not in TIPOS:
        raise ErrorValidacion("Tipo de movimiento no válido.")
    try:
        m["valor"] = int(m.get("valor") or 0)
    except (TypeError, ValueError):
        raise ErrorValidacion("El valor debe ser un número.")
    if m["valor"] < 0:
        raise ErrorValidacion("El valor no puede ser negativo.")
    m["es_credito"] = 1 if m.get("es_credito") else 0
    for campo in ("cuenta_id", "cuenta_destino_id", "categoria_id", "tercero_id"):
        v = m.get(campo)
        m[campo] = int(v) if v not in (None, "", 0, "0") else None
    if m["es_credito"]:
        if m["tipo"] != "ingreso":
            raise ErrorValidacion("Solo una venta (ingreso) puede ser a crédito.")
        m["cuenta_id"] = None
        m["cuenta_destino_id"] = None
    elif m["tipo"] == "transferencia":
        if not m["cuenta_id"] or not m["cuenta_destino_id"]:
            raise ErrorValidacion("Un traslado necesita la cuenta de donde sale el dinero y la cuenta a la que "
                                  "entra.")
        if m["cuenta_id"] == m["cuenta_destino_id"]:
            raise ErrorValidacion("La cuenta de origen y destino deben ser diferentes.")
        m["categoria_id"] = None
    else:
        if not m["cuenta_id"]:
            raise ErrorValidacion("Seleccione la cuenta o forma de pago.")
        m["cuenta_destino_id"] = None
    m["guia"] = normalizar_guia(m.get("guia"))
    for campo in ("orden", "comprobante", "destino", "destinatario", "descripcion"):
        m[campo] = limpiar_texto(m.get(campo))
    return m


def _revisar_categoria(conn: sqlite3.Connection, m: dict) -> None:
    """La categoria existe y es del tipo del movimiento (SER-13: un ingreso con «Arriendo» no se acepta)."""
    if not m.get("categoria_id"):
        return
    cat = fila(conn, "SELECT tipo FROM categorias WHERE id = ?", (m["categoria_id"],))
    if not cat:
        raise ErrorValidacion("La categoría elegida no existe. Actualice la página.")
    if m["tipo"] in _NOMBRE_TIPO and cat["tipo"] != m["tipo"]:
        raise ErrorValidacion(f"La categoría elegida es de {_NOMBRE_TIPO[cat['tipo']]}: elija una de "
                              f"{_NOMBRE_TIPO[m['tipo']]}.")


# ---------------------------------------------------------------------------------------------------------------------
# La cartera al cierre de los meses cerrados (QA1-administradora-02, PC-2 de la ronda 1)
# ---------------------------------------------------------------------------------------------------------------------
def _dia(valor) -> str | None:
    return str(valor)[:10] if valor else None


def _cartera_al_cierre(conn: sqlite3.Connection, desde, hasta, para: str) -> None:
    """CierrePosterior (423) si hay meses cerrados desde el mes de `desde` y antes del de `hasta` (sin tope si es
    None): un crédito que pasa a estar o a no estar pendiente en esas fechas cambia su cartera al cierre (la regla de
    periodos.cerrados_desde). Se llama después de verificar_mes_abierto, que da la frase de siempre si el cerrado es el
    mes de la fecha."""
    cierres = periodos.cerrados_desde(conn, desde, hasta)
    if cierres:
        raise periodos.CierrePosterior(cierres, periodos.frase_cartera_al_cierre(cierres, para))


def _razon_cartera_al_cierre(conn: sqlite3.Connection, actual: dict, es_pago: bool, para: str) -> str | None:
    """Para el editor (limites, MV9): la misma frase del 423 de anular o restaurar (anular, restaurar), antes de
    intentarlo. None si no hay un mes cerrado después cuya cartera al cierre cambie."""
    if es_pago:
        cierres, que = periodos.cerrados_desde(conn, actual["fecha"]), "este pago"
    elif actual["es_credito"]:
        cierres, que = periodos.cerrados_desde(conn, actual["fecha"], actual.get("cobrado_en")), "este crédito"
    else:
        return None
    return periodos.frase_cartera_al_cierre(cierres, f"{para} {que}") if cierres else None


def _cartera_del_credito(conn: sqlite3.Connection, actual: dict, nuevo: dict, diferencias: dict) -> None:
    """Editar un crédito: cambiar «a crédito» o el valor cambia la cartera al cierre mientras estaba pendiente (hasta
    que se pagó); cambiar la fecha, la de los meses entre la fecha anterior y la nueva."""
    if not (actual["es_credito"] or nuevo["es_credito"]):
        return
    antes, despues = sorted((_dia(actual["fecha"]), _dia(nuevo["fecha"])))
    pagado = _dia(actual.get("cobrado_en"))
    if {"es_credito", "valor"} & set(diferencias):
        _cartera_al_cierre(conn, antes, pagado, "Para cambiar este crédito")
    elif "fecha" in diferencias:
        _cartera_al_cierre(conn, antes, min(despues, pagado) if pagado else despues, "Para cambiar la fecha de este crédito")


def crear(conn: sqlite3.Connection, *, creado_por: int | None = None, origen: str = "manual",
          importacion_id: int | None = None, ref_origen: str | None = None,
          registrar_bitacora: bool = True, **campos) -> int:
    m = _validar({k: campos.get(k) for k in CAMPOS_EDITABLES})
    _revisar_categoria(conn, m)
    periodos.verificar_mes_abierto(conn, m["fecha"])
    if m["es_credito"] and importacion_id is None:
        # un crédito nuevo queda pendiente: la cartera al cierre de los meses cerrados después de su fecha cambiaría
        # (lo importado lo revisa el importador: pedido PC-3)
        _cartera_al_cierre(conn, m["fecha"], None, "Para registrar este crédito")
    cur = conn.execute(
        """INSERT INTO movimientos(fecha, tipo, cuenta_id, cuenta_destino_id, categoria_id, valor, es_credito,
                                   guia, orden, comprobante, tercero_id, destino, destinatario, descripcion,
                                   origen, importacion_id, ref_origen, creado_por)
           VALUES (:fecha, :tipo, :cuenta_id, :cuenta_destino_id, :categoria_id, :valor, :es_credito,
                   :guia, :orden, :comprobante, :tercero_id, :destino, :destinatario, :descripcion,
                   :origen, :importacion_id, :ref_origen, :creado_por)""",
        {**m, "origen": origen, "importacion_id": importacion_id, "ref_origen": ref_origen, "creado_por": creado_por},
    )
    mov_id = cur.lastrowid
    if registrar_bitacora:
        bitacora(conn, creado_por, "crear", "movimiento", mov_id,
                 f"{m['tipo']} {m['valor']} {m['fecha']}" + (f" guía {m['guia']}" if m["guia"] else ""))
    return mov_id


def obtener(conn: sqlite3.Connection, mov_id: int) -> dict | None:
    return fila(conn, "SELECT * FROM movimientos WHERE id = ?", (mov_id,))


# ---------------------------------------------------------------------------------------------------------------------
# Razones (las mismas frases para el rechazo del servidor y para el editor, que las muestra antes)
# ---------------------------------------------------------------------------------------------------------------------
def _razon_cierre(actual: dict) -> str:
    return (f"Esta entrega se registró al cerrar la caja del {fecha_corta(actual['fecha'])}. Para cambiar el valor, "
            "la cuenta o la fecha, reabra la caja de ese día y ciérrela de nuevo.")


def _razon_cobro(n: int) -> str:
    que = "un crédito" if n == 1 else f"{n} créditos"
    return (f"Es el pago de {que}: su valor es la suma de lo que se cobró. Si está mal, anúlelo y regístrelo de "
            "nuevo desde Cartera.")


def _razon_pago_unido(n: int) -> str:
    que = "un crédito" if n == 1 else f"{n} créditos"
    vuelve = "el crédito vuelve a quedar pendiente" if n == 1 else "los créditos vuelven a quedar pendientes"
    return (f"Es el pago de {que}: sigue como pago de crédito, ni venta ni gasto, para no contar dos veces el mismo "
            f"dinero. Si no corresponde, anúlelo y {vuelve}.")


def _razon_pago(actual: dict, n: int) -> str:
    return _razon_cobro(n) if actual["origen"] == "cobro" else _razon_pago_unido(n)


def _razon_cobrado(actual: dict) -> str:
    cuando = f" el {fecha_corta(actual['cobrado_en'])}" if actual.get("cobrado_en") else ""
    return f"Este crédito ya se pagó{cuando}: para cambiar su valor o su forma de pago, anule primero el pago."


def razon_no_anulable(actual: dict) -> str | None:
    """Por que no se puede anular (None si se puede). La entrega del cierre se anula sola al reabrir la caja."""
    if actual["origen"] == "cierre" and not actual["anulado"]:
        return (f"Esta entrega se registró al cerrar la caja del {fecha_corta(actual['fecha'])}. Para anularla, "
                "reabra la caja de ese día: al reabrirla se anula sola.")
    if actual["es_credito"] and actual["pagado_con_id"]:
        return "Este crédito ya se pagó; anule primero el pago."
    return None


def razon_no_restaurable(actual: dict) -> str | None:
    if actual.get("creditos_soltados") or actual["origen"] == "cobro":
        # PE-31: restaurarlo lo dejaria como pago de credito con sus creditos pendientes (el dinero entraria dos veces).
        # Con las palabras de la ayuda «Corregir o anular» y de Cartera
        return ("Un pago de créditos anulado no se restaura: sus guías ya volvieron a deber lo que ese pago les dio. "
                "Regístrelo de nuevo desde Cartera.")
    if actual["origen"] == "cierre":
        return ("Esta entrega del cierre quedó anulada al reabrir la caja. Se registra de nuevo al cerrar la caja de "
                "ese día.")
    return None


_DEL_PAGO = "(m.pagado_con_id = :pago OR m.id IN (SELECT pc.credito_id FROM pagos_creditos pc WHERE pc.pago_id = :pago))"


def creditos_pagados(conn: sqlite3.Connection, pago_id: int) -> list[dict]:
    """Las guías que toca el pago: las que pagó y las que abonó (sus partes en pagos_creditos)."""
    return filas(conn, f"""SELECT m.id, m.fecha, m.valor, m.guia, t.nombre AS tercero
                           FROM movimientos m LEFT JOIN terceros t ON t.id = m.tercero_id
                           WHERE {_DEL_PAGO} ORDER BY m.fecha, m.id""", {"pago": pago_id})


def tiene_creditos(conn: sqlite3.Connection, pago_id: int) -> bool:
    """Si es un pago de creditos (PE-30): pagó o abonó alguna guía, sea cual sea su origen."""
    return bool(escalar(conn, f"SELECT EXISTS (SELECT 1 FROM movimientos m WHERE {_DEL_PAGO})", {"pago": pago_id}))


def abonado(conn: sqlite3.Connection, credito_id: int) -> int:
    """Lo que tiene abonado la guía (la suma de sus partes)."""
    return escalar(conn, "SELECT COALESCE(SUM(valor), 0) FROM pagos_creditos WHERE credito_id = ?", (credito_id,), 0)


def _razon_abonos(conn: sqlite3.Connection, actual: dict, para: str) -> str | None:
    """R9: una guía pendiente con abonos no se anula ni cambia su valor o su forma de pago."""
    if not actual["es_credito"] or actual["cobrado_en"]:
        return None
    total = abonado(conn, actual["id"])
    if not total:
        return None
    if para == "anular":
        return f"Esta guía tiene abonos por {formato_pesos(total)}. Para anularla, anule primero esos pagos."
    return (f"Esta guía tiene abonos por {formato_pesos(total)}: para cambiar su valor o su forma de pago, anule "
            "primero esos pagos.")


def campos_fijos(conn: sqlite3.Connection, actual: dict, creditos: list[dict] | None = None) -> dict[str, str]:
    """{campo: razon} de lo que no se puede cambiar en este movimiento (el editor los deshabilita). `creditos`: los
    que paga, si ya se consultaron."""
    if actual["origen"] == "cierre":
        razon = _razon_cierre(actual)
        return {c: razon for c in CAMPOS_EDITABLES if c not in CAMPOS_LIBRES_DEL_CIERRE}
    if creditos is None:
        creditos = creditos_pagados(conn, actual["id"])
    if creditos:
        razon = _razon_pago(actual, len(creditos))
        fijos = CAMPOS_FIJOS_DEL_PAGO + (("valor",) if actual["origen"] == "cobro" else ())
        return {c: razon for c in fijos}
    if actual["es_credito"] and actual["cobrado_en"]:
        razon = _razon_cobrado(actual)
        return {c: razon for c in ("tipo", "valor", "es_credito")}
    razon = _razon_abonos(conn, actual, "cambiar")
    if razon:
        return {c: razon for c in ("tipo", "valor", "es_credito")}
    return {}


def limites(conn: sqlite3.Connection, actual: dict) -> dict:
    """Lo que el editor debe saber antes de que la persona intente algo que el servidor rechazaria (MV9). La capa web
    agrega lo del dia cerrado para el cajero. `creditos`: los que paga este movimiento (todo pago de creditos)."""
    mes = periodos.mes_cerrado(conn, actual["fecha"])
    creditos = creditos_pagados(conn, actual["id"])
    salida = {"editable": True, "motivo": None, "campos_fijos": campos_fijos(conn, actual, creditos),
              "anulable": not actual["anulado"], "motivo_anular": None,
              "restaurable": bool(actual["anulado"]), "motivo_restaurar": None,
              "creditos": creditos, "pagado_con": None, "mes_cerrado": bool(mes)}
    if actual["es_credito"] and actual["pagado_con_id"]:
        salida["pagado_con"] = fila(conn, "SELECT id, fecha, valor, anulado FROM movimientos WHERE id = ?",
                                    (actual["pagado_con_id"],))
    if not actual["anulado"]:
        razon = (razon_no_anulable(actual) or _razon_abonos(conn, actual, "anular")
                 or _razon_cartera_al_cierre(conn, actual, bool(creditos), "Para anular"))
        if razon:
            salida["anulable"], salida["motivo_anular"] = False, razon
    else:
        salida["editable"], salida["motivo"] = False, "Está anulado: para cambiarlo, restáurelo primero."
        razon = razon_no_restaurable(actual) or _razon_cartera_al_cierre(conn, actual, False, "Para restaurar")
        if razon:
            salida["restaurable"], salida["motivo_restaurar"] = False, razon
    if mes:
        frase = periodos.mensaje(mes)
        salida.update(editable=False, motivo=frase, anulable=False, motivo_anular=frase,
                      restaurable=False, motivo_restaurar=frase if actual["anulado"] else None)
    return salida


def actualizar(conn: sqlite3.Connection, mov_id: int, cambios: dict, usuario_id: int | None = None) -> dict:
    actual = obtener(conn, mov_id)
    if not actual:
        raise ErrorValidacion("El movimiento no existe.")
    periodos.verificar_mes_abierto(conn, actual["fecha"])
    if actual["anulado"]:
        raise ErrorValidacion("No se puede editar un movimiento anulado.")
    nuevo = {k: actual[k] for k in CAMPOS_EDITABLES}
    nuevo.update({k: v for k, v in cambios.items() if k in CAMPOS_EDITABLES})
    if actual["es_credito"] and actual["cobrado_en"]:
        if not nuevo.get("es_credito") or int(nuevo.get("valor") or 0) != actual["valor"]:
            raise ErrorValidacion("Este crédito ya se pagó; anule primero el pago para cambiar su valor o forma de pago.")
    razon = _razon_abonos(conn, actual, "cambiar")
    if razon and (not nuevo.get("es_credito") or nuevo.get("tipo") != "ingreso"
                  or int(nuevo.get("valor") or 0) != actual["valor"]):
        raise ErrorValidacion(razon)
    # SER-13 (PE-30): el pago de creditos se reconoce por sus creditos, no por su origen
    pago = tiene_creditos(conn, mov_id)
    if pago:
        if (nuevo.get("tipo") != "ingreso" or nuevo.get("es_credito")
                or (actual["origen"] == "cobro" and int(nuevo.get("valor") or 0) != actual["valor"])):
            raise ErrorValidacion(_razon_pago(actual, len(creditos_pagados(conn, mov_id))))
        # R7: el pago unido en Depurar puede cambiar de valor, pero si baja no queda por debajo de lo que reparte
        reparte = escalar(conn, "SELECT COALESCE(SUM(valor), 0) FROM pagos_creditos WHERE pago_id = ?", (mov_id,), 0)
        valor_nuevo = int(nuevo.get("valor") or 0)
        if reparte and valor_nuevo < actual["valor"] and valor_nuevo < reparte:
            raise ErrorValidacion(f"Este pago reparte {formato_pesos(reparte)} entre sus guías: su valor no puede "
                                  "quedar por debajo de eso. Si está mal, anúlelo.")
        # siempre «Recaudo»: con otra categoria contaria como venta el mismo dinero
        nuevo["categoria_id"] = escalar(conn, "SELECT id FROM categorias WHERE clave = 'recaudo'") or actual["categoria_id"]
    nuevo = _validar(nuevo)
    _revisar_categoria(conn, nuevo)
    diferencias = {k: [actual[k], nuevo[k]] for k in CAMPOS_EDITABLES if actual[k] != nuevo[k]}
    if actual["origen"] == "cierre" and set(diferencias) - set(CAMPOS_LIBRES_DEL_CIERRE):
        raise ErrorValidacion(_razon_cierre(actual))
    if actual["es_credito"] and "fecha" in diferencias:
        primero = escalar(conn, "SELECT MIN(fecha) FROM pagos_creditos WHERE credito_id = ?", (mov_id,))
        if primero and _dia(nuevo["fecha"]) > primero[:10]:
            raise ErrorValidacion(f"La guía no puede quedar con fecha posterior a su primer pago "
                                  f"({fecha_corta(primero)}).")
    if pago and "fecha" in diferencias:
        ultimo = escalar(conn, f"SELECT MAX(substr(m.fecha, 1, 10)) FROM movimientos m WHERE {_DEL_PAGO}",
                         {"pago": mov_id})
        if ultimo and nuevo["fecha"] < ultimo:
            raise ErrorValidacion(f"El pago no puede quedar antes del crédito que paga ({fecha_corta(ultimo)}).")
    periodos.verificar_mes_abierto(conn, nuevo["fecha"])
    if pago and "fecha" in diferencias:
        # sus créditos quedan pagados en la fecha nueva: cambia la cartera al cierre de los meses entre las dos
        _cartera_al_cierre(conn, *sorted((_dia(actual["fecha"]), _dia(nuevo["fecha"]))),
                           "Para cambiar la fecha de este pago")
    _cartera_del_credito(conn, actual, nuevo, diferencias)
    if pago and "fecha" in diferencias:
        # R8: sus partes se mueven con él y sus guías se recalculan (Cartera y el Excel dicen la fecha en que de verdad
        # entró el dinero); antes de guardar, porque rechaza si deja un abono después de una guía dada por pagada
        abonos.mover_fecha(conn, mov_id, nuevo["fecha"])
    sets = ", ".join(f"{k} = :{k}" for k in CAMPOS_EDITABLES)
    conn.execute(f"UPDATE movimientos SET {sets}, modificado_en = :mod WHERE id = :id",
                 {**nuevo, "mod": ahora(), "id": mov_id})
    if diferencias:
        bitacora(conn, usuario_id, "editar", "movimiento", mov_id, json.dumps(diferencias, ensure_ascii=False))
    return obtener(conn, mov_id)


def anular(conn: sqlite3.Connection, mov_id: int, motivo: str | None, usuario_id: int | None = None) -> None:
    actual = obtener(conn, mov_id)
    if not actual:
        raise ErrorValidacion("El movimiento no existe.")
    periodos.verificar_mes_abierto(conn, actual["fecha"])
    if actual["anulado"]:
        return
    if actual["es_credito"] and actual["pagado_con_id"]:
        raise ErrorValidacion("Este crédito ya se pagó; anule primero el pago.")
    razon = _razon_abonos(conn, actual, "anular")
    if razon:
        raise ErrorValidacion(razon)
    # las guías que pagó o abonó (R6): vuelven a deber lo que este pago les dio
    soltados = [r[0] for r in conn.execute(f"SELECT m.id FROM movimientos m WHERE {_DEL_PAGO} ORDER BY m.id",
                                           {"pago": mov_id})]
    # QA1-administradora-02: sus créditos vuelven a quedar pendientes desde la fecha del pago; un crédito anulado deja
    # de estar pendiente mientras no se pagó. Las dos cosas cambian la cartera al cierre de los meses cerrados
    if soltados:
        _cartera_al_cierre(conn, actual["fecha"], None, "Para anular este pago")
    elif actual["es_credito"]:
        _cartera_al_cierre(conn, actual["fecha"], actual.get("cobrado_en"), "Para anular este crédito")
    conn.execute("UPDATE movimientos SET anulado = 1, motivo_anulacion = ?, modificado_en = ? WHERE id = ?",
                 (limpiar_texto(motivo), ahora(), mov_id))
    # Si era un pago de creditos, esos creditos vuelven a quedar pendientes y el pago anota cuales solto: ya no se
    # restaura (PE-31, razon_no_restaurable)
    if soltados:
        conn.execute("UPDATE movimientos SET creditos_soltados = ? WHERE id = ?", (json.dumps(soltados), mov_id))
    abonos.quitar_pago(conn, mov_id)
    bitacora(conn, usuario_id, "anular", "movimiento", mov_id, limpiar_texto(motivo))


def restaurar(conn: sqlite3.Connection, mov_id: int, usuario_id: int | None = None) -> None:
    actual = obtener(conn, mov_id)
    if not actual:
        raise ErrorValidacion("El movimiento no existe.")
    periodos.verificar_mes_abierto(conn, actual["fecha"])
    if not actual["anulado"]:
        return
    # Al anular un pago de creditos esos creditos volvieron a quedar pendientes, y al reabrir una caja su
    # entrega se anulo: restaurarlos duplicaria el dinero. Se registran de nuevo (Cartera / cerrar caja).
    razon = razon_no_restaurable(actual)
    if razon:
        raise ErrorValidacion(razon)
    if actual["es_credito"]:
        # vuelve a estar pendiente mientras no se pagó (QA1-administradora-02)
        _cartera_al_cierre(conn, actual["fecha"], actual.get("cobrado_en"), "Para restaurar este crédito")
    conn.execute("UPDATE movimientos SET anulado = 0, motivo_anulacion = NULL, modificado_en = ? WHERE id = ?",
                 (ahora(), mov_id))
    bitacora(conn, usuario_id, "restaurar", "movimiento", mov_id, None)
