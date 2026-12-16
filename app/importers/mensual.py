"""Importador del libro mensual INGRESOS Y EGRESOS (p. ej. 'INGRESOS Y EGRESOS JULIO - 2026.xlsm').

Hojas:
  * Una por dia ('1', '2', '3-4'...): CONTADOS (guia | Destino | Total | reseiver_name) y
    GASTOS (DETALLE | TOTAL). Los contados son ventas en efectivo.
  * 'control bancos': entradas (transferencias por guia/remitente) y salidas del banco.
  * 'CUENTAS POR COBRAR': ventas a credito por mes (dia, guia, destino, total, remitente).
  * 'ingresos y egresos': resumen por dia (VENTAS / GASTOS) mas conceptos sueltos
    (impuestos, retiros...). VENTAS y GASTOS solo se comparan con las hojas del dia; los
    demas conceptos con valor se importan.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from ..util import a_pesos, limpiar_texto, texto_busqueda
from .common import (
    NOMBRES_MES, DiaImport, Hoja, LibroImport, LibroXlsx, MovImport, anio_plausible, clave_texto,
    dias_de_etiqueta, es_recaudo, extraer_comprobante, fecha_segura, interpretar_referencias, mes_anio_de_nombre,
    mes_de_palabra, nombre_tercero, parsear_nombre_fecha, pesos, quitar_copia,
)

FUENTE_DIA = "mensual_dia"
FUENTE_BANCOS = "mensual_bancos"
FUENTE_CARTERA = "mensual_cartera"
FUENTE_RESUMEN = "mensual_resumen"
FUENTE_POR_TIPO = {"resumen": FUENTE_RESUMEN, "bancos": FUENTE_BANCOS, "cartera": FUENTE_CARTERA}

CLAVES_GUIA = {"guia", "guias", "no guia", "numero guia", "numero de guia"}
CLAVES_DESTINO = {"destino", "ciudad destino", "ciudad"}
CLAVES_TOTAL = {"total", "valor", "valor total", "contado", "contados", "efectivo"}
CLAVES_RECEPTOR = {"reseiver name", "receiver name", "destinatario", "nombre destinatario"}
_ETIQUETA_DIA = re.compile(r"^\s*\d{1,2}(\s*(?:-|y|al|a|,|&)\s*\d{1,2})*\s*$", re.IGNORECASE)
_EPOCA_EXCEL = date(1899, 12, 30)


def clasificar_hoja(nombre: str) -> str:
    """'resumen' | 'bancos' | 'cartera' | 'menu' | 'dia' segun el nombre de la hoja."""
    k = clave_texto(nombre)
    if "ingresos y egresos" in k or k.startswith("ingresos"):
        return "resumen"
    if "banco" in k:
        return "bancos"
    if "por cobrar" in k or "cartera" in k or k.startswith("credito"):
        return "cartera"
    if k in ("menu", "inicio", "indice", "portada"):
        return "menu"
    return "dia"


def fuente_de_hoja(nombre_hoja: str) -> str:
    return FUENTE_POR_TIPO.get(clasificar_hoja(nombre_hoja), FUENTE_DIA)


def es_libro_mensual(libro: LibroXlsx) -> bool:
    tipos = {clasificar_hoja(n) for n in libro.nombres}
    return len(tipos & {"resumen", "bancos", "cartera"}) >= 2


def _numero(v) -> int | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(round(v))
    return a_pesos(v)


def _valor(v):
    """(pesos, texto) como en la caja diaria."""
    if v is None or isinstance(v, bool):
        return None, None
    n = _numero(v)
    if n is not None:
        return n, None
    t = limpiar_texto(v)
    if not t or not re.search(r"[A-Za-z0-9]", t):
        return None, None
    return None, t


def _fecha_excel(v) -> date | None:
    """Fecha de un numero de serie de Excel (p. ej. 44470 = 01-10-2021)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 30000 < v < 80000:
        d = _EPOCA_EXCEL + timedelta(days=int(v))
        return d if anio_plausible(d.year) else None
    return None


class Periodo:
    """Mes y ano del libro: de las opciones, del nombre del archivo o de la fecha en que se guardo."""

    def __init__(self, libro: LibroXlsx, opciones: dict, nombre_archivo: str):
        self.aviso = None
        mes, anio = opciones.get("mes"), opciones.get("anio")
        try:
            mes = int(mes) if mes else None
            anio = int(anio) if anio else None
        except (TypeError, ValueError):
            mes = anio = None
        m2, a2 = mes_anio_de_nombre(nombre_archivo)
        mes, anio = mes or m2, anio or a2
        self.confianza = "exacta"
        if not (mes and anio):
            mod = libro.modificado()
            if mod:
                faltan = "el mes y el año" if not (mes or anio) else ("el mes" if not mes else "el año")
                mes, anio = mes or mod.month, anio or mod.year
                self.confianza = "inferida"
                self.aviso = (f"El nombre del archivo no indica {faltan}; se usó {NOMBRES_MES[mes]} de {anio} "
                              "(fecha en que se guardó el libro). Indique el mes y el año si no es correcto.")
            else:
                self.confianza = "desconocida"
                self.aviso = ("No se encontró el mes y el año del libro (ni en el nombre del archivo ni en el "
                              "libro). Indíquelos para poder importar.")
        if mes and not 1 <= mes <= 12:
            mes = None
        self.mes, self.anio = mes, anio

    def fecha(self, dia: int, mes: int | None = None, anio: int | None = None) -> date | None:
        mes = mes or self.mes
        anio = anio or self.anio
        if not (mes and anio and dia):
            return None
        return fecha_segura(anio, mes, dia)


def _fecha_de_etiqueta(etiqueta, periodo: Periodo, mes: int | None = None, anio: int | None = None):
    """(fecha, confianza, dias) para etiquetas de dia como 3, '3-4', '4 y 6' o una fecha de Excel."""
    d = _fecha_excel(etiqueta)
    if d:
        return d, "exacta", [d.day]
    dias = dias_de_etiqueta(etiqueta)
    if not dias:
        return None, "desconocida", []
    fecha = periodo.fecha(dias[0], mes, anio)
    conf = periodo.confianza if fecha else "desconocida"
    return fecha, conf, dias


def _texto_etiqueta(etiqueta) -> str:
    d = _fecha_excel(etiqueta)
    if d:
        return d.strftime("%d-%m-%Y")
    return limpiar_texto(etiqueta) or ""


def _suma_numerica(h: Hoja, f1: int, f2: int, c: int) -> int:
    return int(round(sum(h.numero(f, c) or 0 for f in h.filas(f1, f2))))


def _aviso_total(h: Hoja, etiqueta: str, f: int, c: int, recalculado: int) -> str | None:
    v = h.v(f, c)
    if not isinstance(v, (int, float)) or isinstance(v, bool) or int(round(v)) == recalculado:
        return None
    formula = h.formula(f, c)
    extra = f" (fórmula {h.ref(f, c).split('!')[-1]} = {formula})" if formula else ""
    return (f"El total de {etiqueta} en Excel es {pesos(int(round(v)))}, pero las filas suman "
            f"{pesos(recalculado)}{extra}. Se importan las filas.")


# ---------------------------------------------------------------------------
# Hojas por dia
# ---------------------------------------------------------------------------


def _encabezado_dia(h: Hoja):
    """Columnas de CONTADOS y GASTOS de una hoja diaria, o None si no tiene ese formato."""
    for f in range(1, min(h.max_fila, 10) + 1):
        fila = h.fila(f)
        claves = {c: clave_texto(v) for c, v in fila.items()}
        c_guia = next((c for c in sorted(claves) if claves[c] in CLAVES_GUIA), None)
        c_det = next((c for c in sorted(claves) if claves[c] == "detalle"), None)
        if c_guia is None and c_det is None:
            continue
        res = {"fila": f, "guia": c_guia, "destino": None, "total": None, "receptor": None,
               "detalle": c_det, "valor_gasto": None}
        limite = c_det if (c_det and c_guia and c_det > c_guia) else 10 ** 6
        for c in sorted(claves):
            k = claves[c]
            if c_guia and c_guia < c < limite:
                if k in CLAVES_DESTINO and res["destino"] is None:
                    res["destino"] = c
                elif k in CLAVES_TOTAL and res["total"] is None:
                    res["total"] = c
                elif k in CLAVES_RECEPTOR and res["receptor"] is None:
                    res["receptor"] = c
            elif c_det and c > c_det and res["valor_gasto"] is None and k in CLAVES_TOTAL:
                res["valor_gasto"] = c
        if (res["guia"] and res["total"]) or (res["detalle"] and res["valor_gasto"]):
            return res
    return None


def _es_fin(h: Hoja, f: int, c_valor: int, c_texto: int | None) -> bool:
    """Fila TOTAL, o la fila que suma la columna aunque no diga TOTAL."""
    if c_texto and h.clave(f, c_texto).startswith("total"):
        return True
    return h.es_suma(f, c_valor)


def _aviso_formula(h: Hoja, f: int, c: int, n: int | None, que: str) -> str | None:
    """Una celda con una formula que usa otras celdas (=C5) no es un valor escrito: no se importa."""
    if not n:
        return None
    return (f"{h.ref(f, c)}: {que} tiene la fórmula ={(h.formula(f, c) or '').strip().lstrip('=')} ({pesos(n)}) y "
            "no un valor escrito; no se importó.")


def leer_hoja_dia(h: Hoja) -> DiaImport | None:
    enc = _encabezado_dia(h)
    if enc is None:
        return None
    dia = DiaImport(fuente=FUENTE_DIA, hoja=h.nombre, hoja_real=h.nombre, fecha_texto=h.nombre)
    avisos = dia.advertencias
    f0 = enc["fila"]
    totales = {"contados": 0, "gastos": 0}

    # CONTADOS: ventas en efectivo
    if enc["guia"] and enc["total"]:
        cg, ct, cd, cr = enc["guia"], enc["total"], enc["destino"], enc["receptor"]
        f_fin = None
        for f in h.filas(f0 + 1):
            if _es_fin(h, f, ct, cg) or (cd and h.clave(f, cd).startswith("total")):
                f_fin = f
                break
            n, t = _valor(h.v(f, ct))
            if h.es_calculada(f, ct):
                aviso = _aviso_formula(h, f, ct, n, "la venta")
                if aviso:
                    avisos.append(aviso)
                continue
            if t:
                avisos.append(f"{h.ref(f, ct)}: texto «{t}» en la columna Total; no se importó.")
            if not n:
                continue
            if n < 0:
                avisos.append(f"{h.ref(f, ct)}: valor negativo {pesos(n)}; no se importó.")
                continue
            refs = interpretar_referencias(h.v(f, cg))
            descripcion = refs["descripcion"]
            receptor = h.texto(f, cr) if cr else None
            recaudo = es_recaudo(descripcion)
            tercero = None
            if recaudo:
                tercero = nombre_tercero(receptor) or nombre_tercero(descripcion)
                if receptor:
                    descripcion = " · ".join(x for x in (descripcion, receptor) if x)
                receptor = None
            totales["contados"] += n
            dia.movimientos.append(MovImport(
                tipo="ingreso", valor=n, cuenta="efectivo", categoria="recaudo" if recaudo else None,
                categoria_defecto="envios" if (refs["guia"] or refs["orden"]) else "otros_ingresos",
                texto_reglas=refs["descripcion"], guia=refs["guia"], orden=refs["orden"],
                comprobante=refs["comprobante"], tercero=tercero, destino=h.texto(f, cd) if cd else None,
                destinatario=receptor, descripcion=descripcion, ref=h.ref(f, ct),
            ))
        if f_fin and h.es_calculada(f_fin, ct):
            aviso = _aviso_total(h, "CONTADOS", f_fin, ct, _suma_numerica(h, f0 + 1, f_fin - 1, ct))
            if aviso:
                avisos.append(aviso)

    # GASTOS
    if enc["detalle"] and enc["valor_gasto"]:
        cdet, cv = enc["detalle"], enc["valor_gasto"]
        f_fin = None
        for f in h.filas(f0 + 1):
            if _es_fin(h, f, cv, cdet):
                f_fin = f
                break
            n, t = _valor(h.v(f, cv))
            if h.es_calculada(f, cv):
                aviso = _aviso_formula(h, f, cv, n, "el gasto")
                if aviso:
                    avisos.append(aviso)
                continue
            if t:
                avisos.append(f"{h.ref(f, cv)}: texto «{t}» en la columna de gastos; no se importó.")
            if not n:
                continue
            if n < 0:
                avisos.append(f"{h.ref(f, cv)}: gasto negativo {pesos(n)}; no se importó.")
                continue
            det_v = h.v(f, cdet)
            if isinstance(det_v, (int, float)) and not isinstance(det_v, bool):
                comprobante, detalle = str(int(det_v)), None
            else:
                detalle = limpiar_texto(det_v)
                comprobante = extraer_comprobante(detalle)
            totales["gastos"] += n
            dia.movimientos.append(MovImport(
                tipo="egreso", valor=n, cuenta="efectivo", categoria_defecto="otros_gastos", texto_reglas=detalle,
                comprobante=comprobante,
                descripcion=detalle or (f"Comprobante {comprobante}" if comprobante else None), ref=h.ref(f, cv),
            ))
        if f_fin and h.es_calculada(f_fin, cv):
            aviso = _aviso_total(h, "GASTOS", f_fin, cv, _suma_numerica(h, f0 + 1, f_fin - 1, cv))
            if aviso:
                avisos.append(aviso)
    dia.info.update(totales)
    return dia


# ---------------------------------------------------------------------------
# Control bancos
# ---------------------------------------------------------------------------


def _tablas_bancos(h: Hoja):
    """Tablas de la hoja (puede haber varias lado a lado): fila de encabezado y columnas."""
    for f in range(1, min(h.max_fila, 20) + 1):
        claves = {c: clave_texto(v) for c, v in h.fila(f).items()}
        entradas = sorted(c for c, k in claves.items() if k.startswith("entrada"))
        if not entradas:
            continue
        tablas = []
        inicio = 1
        for ce in entradas:
            cs = next((c for c in range(ce + 1, ce + 3) if claves.get(c, "").startswith("salida")), None)
            t = {"fila": f, "entradas": ce, "salidas": cs, "dia": None, "guia": None, "nombre": None, "concepto": None}
            for c in range(inicio, ce):
                k = claves.get(c, "")
                if k.startswith("fecha") or k == "dia":
                    t["dia"] = t["dia"] or c
                elif k in CLAVES_GUIA:
                    t["guia"] = t["guia"] or c
                elif k.startswith("remitente") or k in ("cliente", "nombre", "tercero"):
                    t["nombre"] = t["nombre"] or c
                elif k.startswith("concepto") or k.startswith("detalle") or k.startswith("descripcion"):
                    t["concepto"] = t["concepto"] or c
            if t["dia"] is None and inicio < ce:
                t["dia"] = inicio  # primera columna de la tabla ('Columna1') con el dia
            tablas.append(t)
            inicio = (cs or ce) + 2  # despues de SALDO
        return tablas
    return []


def leer_bancos(h: Hoja, periodo: Periodo) -> tuple[list[DiaImport], list[str]]:
    avisos_libro: list[str] = []
    dias: dict[str, DiaImport] = {}
    nombre = h.nombre.strip()
    for t in _tablas_bancos(h):
        etiqueta = None
        for f in h.filas(t["fila"] + 1):
            v_dia = h.v(f, t["dia"]) if t["dia"] else None
            if v_dia is not None and not (isinstance(v_dia, str) and not limpiar_texto(v_dia)):
                etiqueta = v_dia
            ent, t_ent = _valor(h.v(f, t["entradas"]))
            sal, t_sal = _valor(h.v(f, t["salidas"])) if t["salidas"] else (None, None)
            concepto = h.texto(f, t["concepto"]) if t["concepto"] else None
            if concepto and "saldo inicial" in texto_busqueda(concepto):
                if ent or sal:
                    avisos_libro.append(f"{h.ref(f, t['entradas'])}: «{concepto}» no se importa como movimiento; "
                                        "registre el saldo inicial en la cuenta del banco.")
                continue
            for c, tx in ((t["entradas"], t_ent), (t["salidas"], t_sal)):
                if tx:
                    avisos_libro.append(f"{h.ref(f, c)}: texto «{tx}» en una columna de dinero; no se importó.")
            if not ent and not sal:
                continue
            if etiqueta is None:
                avisos_libro.append(f"{h.ref(f, t['entradas'])}: movimiento del banco sin día; no se importó.")
                continue
            texto_dia = _texto_etiqueta(etiqueta)
            clave_dia = f"{nombre} · día {texto_dia}"
            dia = dias.get(clave_dia)
            if dia is None:
                fecha, conf, lista = _fecha_de_etiqueta(etiqueta, periodo)
                dia = DiaImport(fuente=FUENTE_BANCOS, hoja=clave_dia, hoja_real=h.nombre, fecha_texto=texto_dia,
                                fecha=fecha, confianza=conf)
                if fecha is None:
                    dia.advertencias.append(f"No se pudo saber la fecha del día «{texto_dia}» de «{nombre}».")
                elif len(lista) > 1:
                    dia.advertencias.append(f"El día «{texto_dia}» incluye varios días; todo se registra el "
                                            f"{fecha.strftime('%d-%m-%Y')}.")
                dias[clave_dia] = dia
            v_guia = h.v(f, t["guia"]) if t["guia"] else None
            v_nombre = h.v(f, t["nombre"]) if t["nombre"] else None
            nombre_txt = limpiar_texto(v_nombre) if isinstance(v_nombre, str) else None
            numero_nombre = v_nombre if (v_nombre is not None and nombre_txt is None) else None
            refs = interpretar_referencias(v_guia, numero_nombre)
            texto_mov = " · ".join(x for x in (refs["descripcion"], concepto) if x) or None
            for valor, tipo, c in ((ent, "ingreso", t["entradas"]), (sal, "egreso", t["salidas"])):
                if not valor:
                    continue
                if valor < 0:
                    dia.advertencias.append(f"{h.ref(f, c)}: valor negativo {pesos(valor)}; no se importó.")
                    continue
                if tipo == "ingreso":
                    recaudo = es_recaudo(texto_mov)
                    descripcion = " · ".join(x for x in (texto_mov, nombre_txt) if x) or None
                    dia.movimientos.append(MovImport(
                        tipo="ingreso", valor=valor, cuenta="bancos", categoria="recaudo" if recaudo else None,
                        categoria_defecto="envios" if (refs["guia"] or refs["orden"]) else "otros_ingresos",
                        texto_reglas=texto_mov, guia=refs["guia"], orden=refs["orden"],
                        comprobante=refs["comprobante"],
                        tercero=(nombre_tercero(nombre_txt) or nombre_tercero(texto_mov)) if recaudo else None,
                        descripcion=descripcion, ref=h.ref(f, c),
                    ))
                else:
                    descripcion = " · ".join(x for x in (nombre_txt, texto_mov) if x) or None
                    comprobante = refs["comprobante"] or refs["orden"] or extraer_comprobante(descripcion)
                    dia.movimientos.append(MovImport(
                        tipo="egreso", valor=valor, cuenta="bancos", categoria_defecto="otros_gastos",
                        texto_reglas=descripcion, guia=refs["guia"], comprobante=comprobante,
                        descripcion=descripcion or (f"Comprobante {comprobante}" if comprobante else None),
                        ref=h.ref(f, c),
                    ))
    return list(dias.values()), avisos_libro


# ---------------------------------------------------------------------------
# Cuentas por cobrar
# ---------------------------------------------------------------------------


def _mes_de_seccion(h: Hoja, f: int, c: int) -> int | None:
    """Mes si la fila es un titulo de seccion ('ENERO', 'abril ')."""
    v = h.v(f, c)
    if not isinstance(v, str):
        return None
    palabras = re.findall(r"[a-z]+", texto_busqueda(v))
    if len(palabras) != 1:
        return None
    return mes_de_palabra(palabras[0])


def leer_cartera(h: Hoja, periodo: Periodo) -> tuple[list[DiaImport], list[str]]:
    avisos_libro: list[str] = []
    enc = None
    for f in range(1, min(h.max_fila, 10) + 1):
        claves = {c: clave_texto(v) for c, v in h.fila(f).items()}
        c_guia = next((c for c in sorted(claves) if claves[c] in CLAVES_GUIA), None)
        c_total = next((c for c in sorted(claves) if claves[c] in ("total", "valor", "valor credito")), None)
        if c_guia and c_total:
            enc = {
                "fila": f, "guia": c_guia, "total": c_total,
                "dia": next((c for c in sorted(claves) if claves[c].startswith("fecha") or claves[c] == "dia"), None),
                "destino": next((c for c in sorted(claves) if claves[c] in CLAVES_DESTINO), None),
                "remitente": next((c for c in sorted(claves)
                                   if claves[c].startswith("remitente") or claves[c] in ("cliente", "nombre")), None),
            }
            enc["nota"] = (max(c for c in (enc["guia"], enc["total"], enc["destino"] or 0, enc["remitente"] or 0)) + 1)
            break
    if enc is None:
        if any(isinstance(v, (int, float)) for v in h.valores.values()):
            avisos_libro.append(f"La hoja «{h.nombre.strip()}» no tiene el formato esperado (FECHA | GUIA | DESTINO | "
                                "TOTAL | REMITENTE); no se importó.")
        return [], avisos_libro
    c_dia = enc["dia"] or 1
    nombre = h.nombre.strip()
    mes_seccion = periodo.mes
    dia_actual = None
    sin_dia = 0
    dias: dict[str, DiaImport] = {}
    for f in h.filas(enc["fila"] + 1):
        mes = _mes_de_seccion(h, f, c_dia)
        if mes:
            mes_seccion, dia_actual = mes, None
            continue
        n, t = _valor(h.v(f, enc["total"]))
        v_guia = h.v(f, enc["guia"])
        if t:
            avisos_libro.append(f"{h.ref(f, enc['total'])}: texto «{t}» en la columna TOTAL; ese crédito no se importó.")
            continue
        if not n:
            continue
        v_dia = h.v(f, c_dia)
        if v_dia is not None and dias_de_etiqueta(v_dia):
            dia_actual = v_dia
        elif dia_actual is not None:
            sin_dia += 1
        else:
            avisos_libro.append(f"{h.ref(f, enc['total'])}: crédito sin día; no se importó.")
            continue
        if n < 0:
            avisos_libro.append(f"{h.ref(f, enc['total'])}: valor negativo {pesos(n)}; no se importó.")
            continue
        anio = periodo.anio
        conf_extra = None
        if anio and periodo.mes and mes_seccion and mes_seccion > periodo.mes:
            anio -= 1  # meses posteriores al del libro son del ano anterior (p. ej. OCTUBRE en un libro de julio)
            conf_extra = "inferida"
        texto_dia = _texto_etiqueta(dia_actual)
        mes_txt = NOMBRES_MES[mes_seccion].upper() if mes_seccion else "?"
        clave_dia = f"{nombre} · {mes_txt} · día {texto_dia}"
        dia = dias.get(clave_dia)
        if dia is None:
            fecha, conf, lista = _fecha_de_etiqueta(dia_actual, periodo, mes_seccion, anio)
            if fecha and conf_extra and conf == "exacta":
                conf = conf_extra
            dia = DiaImport(fuente=FUENTE_CARTERA, hoja=clave_dia, hoja_real=h.nombre,
                            fecha_texto=f"{texto_dia} {mes_txt.lower()}", fecha=fecha, confianza=conf)
            if fecha is None:
                dia.advertencias.append(f"No se pudo saber la fecha de los créditos del día «{texto_dia}» "
                                        f"({mes_txt.lower()}).")
            elif len(lista) > 1:
                dia.advertencias.append(f"El día «{texto_dia}» incluye varios días; todo se registra el "
                                        f"{fecha.strftime('%d-%m-%Y')}.")
            dias[clave_dia] = dia
        refs = interpretar_referencias(v_guia)
        remitente = h.texto(f, enc["remitente"]) if enc["remitente"] else None
        nota = h.texto(f, enc["nota"])
        tercero = nombre_tercero(remitente) or nombre_tercero(nota) or remitente
        descripcion = " · ".join(x for x in (refs["descripcion"], nota) if x) or None
        dia.movimientos.append(MovImport(
            tipo="ingreso", valor=n, cuenta=None, es_credito=True, categoria_defecto="envios",
            texto_reglas=refs["descripcion"], guia=refs["guia"], orden=refs["orden"], comprobante=refs["comprobante"],
            tercero=tercero, destino=h.texto(f, enc["destino"]) if enc["destino"] else None,
            descripcion=descripcion, ref=h.ref(f, enc["total"]),
        ))
    if sin_dia:
        creditos = "crédito no tiene" if sin_dia == 1 else "créditos no tienen"       # R2-07: en singular con uno
        avisos_libro.append(f"«{nombre}»: {sin_dia} {creditos} día; se tomó el día de la fila anterior.")
    return list(dias.values()), avisos_libro


# ---------------------------------------------------------------------------
# Resumen 'ingresos y egresos'
# ---------------------------------------------------------------------------


def leer_resumen(h: Hoja, periodo: Periodo):
    """(dias con conceptos sueltos, {etiqueta: {'ventas','gastos','fila'}}, avisos)."""
    avisos: list[str] = []
    comparar: dict[str, dict] = {}
    dias: dict[str, DiaImport] = {}
    enc = None
    for f in range(1, min(h.max_fila, 15) + 1):
        claves = {c: clave_texto(v) for c, v in h.fila(f).items()}
        c_con = next((c for c in sorted(claves) if claves[c].startswith("concepto")), None)
        c_ing = next((c for c in sorted(claves) if claves[c].startswith("ingreso")), None)
        c_egr = next((c for c in sorted(claves) if claves[c].startswith("egreso")), None)
        if c_con and (c_ing or c_egr):
            enc = {"fila": f, "concepto": c_con, "ingresos": c_ing, "egresos": c_egr,
                   "fecha": next((c for c in sorted(claves) if claves[c].startswith("fecha")), None),
                   "bancos": next((c for c in sorted(claves) if "banco" in claves[c]), None)}
            break
    if enc is None:
        return [], comparar, avisos
    nombre = h.nombre.strip()
    c_fecha = enc["fecha"] or max(1, enc["concepto"] - 1)
    etiqueta = None
    for f in h.filas(enc["fila"] + 1):
        if any(h.clave(f, c).startswith("contador") for c in (c_fecha, enc["concepto"])):
            break
        if any(c and h.es_calculada(f, c) and "subtotal" in (h.formula(f, c) or "").lower()
               for c in (enc["ingresos"], enc["egresos"])):
            break
        v_fecha = h.v(f, c_fecha)
        if v_fecha is not None and (dias_de_etiqueta(v_fecha) or _fecha_excel(v_fecha)):
            etiqueta = v_fecha
        concepto = h.texto(f, enc["concepto"])
        k = clave_texto(concepto)
        ing = _numero(h.v(f, enc["ingresos"])) if enc["ingresos"] and not h.es_calculada(f, enc["ingresos"]) else None
        egr = _numero(h.v(f, enc["egresos"])) if enc["egresos"] and not h.es_calculada(f, enc["egresos"]) else None
        banco = _numero(h.v(f, enc["bancos"])) if enc["bancos"] and not h.es_calculada(f, enc["bancos"]) else None
        texto_dia = _texto_etiqueta(etiqueta) if etiqueta is not None else "?"
        if banco:
            avisos.append(f"{h.ref(f, enc['bancos'])}: {pesos(banco)} en BANCOS CAJA SOCIAL (día {texto_dia}) no se "
                          "importa; los movimientos del banco se toman de la hoja «control bancos».")
        if k in ("ventas", "venta", "gastos", "gasto"):
            datos = comparar.setdefault(texto_dia, {"ventas": 0, "gastos": 0, "etiqueta": etiqueta, "fila": f})
            datos["ventas" if k.startswith("venta") else "gastos"] += (ing or 0) + (egr or 0)
            continue
        if not ing and not egr:
            continue
        if "saldo inicial" in k:
            avisos.append(f"{h.ref(f, enc['concepto'])}: «{concepto}» no se importa como movimiento; registre el saldo "
                          "inicial en la cuenta.")
            continue
        if etiqueta is None:
            avisos.append(f"{h.ref(f, enc['concepto'])}: «{concepto or 'sin concepto'}» no tiene día; no se importó.")
            continue
        clave_dia = f"{nombre} · día {texto_dia}"
        dia = dias.get(clave_dia)
        if dia is None:
            fecha, conf, _ = _fecha_de_etiqueta(etiqueta, periodo)
            dia = DiaImport(fuente=FUENTE_RESUMEN, hoja=clave_dia, hoja_real=h.nombre, fecha_texto=texto_dia,
                            fecha=fecha, confianza=conf)
            if fecha is None:
                dia.advertencias.append(f"No se pudo saber la fecha del día «{texto_dia}» del resumen.")
            dias[clave_dia] = dia
        for valor, tipo, c in ((ing, "ingreso", enc["ingresos"]), (egr, "egreso", enc["egresos"])):
            if not valor:
                continue
            if valor < 0:
                dia.advertencias.append(f"{h.ref(f, c)}: valor negativo {pesos(valor)}; no se importó.")
                continue
            dia.movimientos.append(MovImport(
                tipo=tipo, valor=valor, cuenta="efectivo",
                categoria_defecto="otros_ingresos" if tipo == "ingreso" else "otros_gastos",
                texto_reglas=concepto, comprobante=extraer_comprobante(concepto),
                descripcion=concepto or "Sin concepto (resumen del mes)", ref=h.ref(f, c),
            ))
    return list(dias.values()), comparar, avisos


# ---------------------------------------------------------------------------
# Libro completo
# ---------------------------------------------------------------------------


def parsear(libro: LibroXlsx, opciones: dict | None = None, nombre_archivo: str = "") -> LibroImport:
    opciones = opciones or {}
    resultado = LibroImport(plantilla="mensual", modificado=libro.modificado())
    periodo = Periodo(libro, opciones, nombre_archivo or libro.ruta.name)
    if periodo.aviso:
        resultado.advertencias.append(periodo.aviso)
    diarios: list[DiaImport] = []
    otros: list[DiaImport] = []
    comparar: dict = {}
    hoja_resumen = None
    for nombre in libro.nombres:
        tipo = clasificar_hoja(nombre)
        h = libro.hoja(nombre)
        if tipo == "menu":
            continue
        if tipo == "bancos":
            dias, avisos = leer_bancos(h, periodo)
        elif tipo == "cartera":
            dias, avisos = leer_cartera(h, periodo)
        elif tipo == "resumen":
            dias, comparar, avisos = leer_resumen(h, periodo)
            hoja_resumen = nombre.strip()
        else:
            dia = leer_hoja_dia(h)
            if dia is None:
                if any(isinstance(v, (int, float)) for v in h.valores.values()):
                    resultado.advertencias.append(f"La hoja «{nombre}» no tiene el formato de un día "
                                                  "(CONTADOS / GASTOS); se omitió.")
                continue
            if not dia.movimientos:
                continue  # hoja del dia aun vacia (plantilla)
            _fechar_dia(dia, periodo)
            diarios.append(dia)
            continue
        otros.extend(dias)
        resultado.advertencias.extend(avisos)

    # Hojas copiadas ('3 (2)', 'Copia de 4'): si la original esta en el libro, la copia queda para revisar
    originales = {clave_texto(d.hoja_real): d.hoja_real.strip() for d in diarios if not quitar_copia(d.hoja_real)[1]}
    for d in diarios:
        base, copia = quitar_copia(d.hoja_real)
        if not copia:
            continue
        original = originales.get(clave_texto(base))
        if original is not None:
            d.revisar = (f"La hoja «{d.hoja_real.strip()}» parece una copia de la hoja «{original}» (Excel les pone "
                         "«(2)» o «Copia de» a las hojas copiadas). Si es otro día, corrija la fecha y inclúyala; si "
                         "es una copia, déjela por fuera.")
        elif d.fecha:
            d.advertencias.append(f"El nombre de la hoja indica que es una copia; se tomó la fecha "
                                  f"{d.fecha.strftime('%d-%m-%Y')} de su nombre.")

    # Comparar VENTAS / GASTOS del resumen con las hojas de cada dia
    if comparar:
        por_dia = {}
        for d in diarios:
            dias_hoja = dias_de_etiqueta(d.hoja_real) if _ETIQUETA_DIA.match(d.hoja_real) else []
            if dias_hoja:
                por_dia.setdefault(dias_hoja[0], d)
        for texto_dia, datos in comparar.items():
            if not (datos["ventas"] or datos["gastos"]):
                continue
            etiqueta = datos["etiqueta"]
            lista = [_fecha_excel(etiqueta).day] if _fecha_excel(etiqueta) else dias_de_etiqueta(etiqueta)
            d = por_dia.get(lista[0]) if lista else None
            if d is None:
                resultado.advertencias.append(
                    f"El resumen «{hoja_resumen}» tiene VENTAS {pesos(datos['ventas'])} y GASTOS "
                    f"{pesos(datos['gastos'])} el día {texto_dia}, pero no hay una hoja con los datos de ese día.")
                continue
            for clave, nombre_dato in (("ventas", "VENTAS"), ("gastos", "GASTOS")):
                hoja_val = d.info.get("contados" if clave == "ventas" else "gastos", 0)
                if datos[clave] != hoja_val:
                    d.advertencias.append(f"El resumen «{hoja_resumen}» dice {nombre_dato} {pesos(datos[clave])} para el "
                                          f"día {texto_dia}, pero la hoja «{d.hoja_real}» suma {pesos(hoja_val)}.")
    resultado.dias = diarios + sorted(otros, key=lambda d: (d.fuente, d.fecha or date.max, d.hoja))
    return resultado


def _fechar_dia(dia: DiaImport, periodo: Periodo) -> None:
    nombre = quitar_copia(dia.hoja_real.strip())[0]
    if _ETIQUETA_DIA.match(nombre):
        fecha, conf, lista = _fecha_de_etiqueta(nombre, periodo)
        dia.fecha, dia.confianza = fecha, conf
        if fecha and len(lista) > 1:
            dia.advertencias.append(f"La hoja incluye varios días ({nombre}); todo se registra el "
                                    f"{fecha.strftime('%d-%m-%Y')}.")
        elif fecha is None and lista and periodo.mes and periodo.anio:
            dia.advertencias.append(f"El día {lista[0]} no existe en {NOMBRES_MES[periodo.mes]} de {periodo.anio}.")
    else:
        it = parsear_nombre_fecha(nombre)
        if it.dia and it.mes:
            anio = it.anio or periodo.anio
            dia.fecha = fecha_segura(anio, it.mes, it.dia) if anio else None
            dia.confianza = "exacta" if it.anio else (periodo.confianza if dia.fecha else "desconocida")
    if dia.fecha is None and not dia.advertencias:
        dia.advertencias.append(f"No se pudo saber la fecha de la hoja «{nombre}». Indíquela para importarla.")
