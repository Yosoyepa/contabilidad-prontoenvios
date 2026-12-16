"""Importador de la plantilla CONTROL CAJA DIARIA (una hoja por dia).

Cada hoja tiene tres bloques:
  1. Guias vendidas: No. | GUIA | ORDEN | EFECTIVO | NEQUI (o NEQUI 1 / NEQUI 2) | CREDITOS
  2. Gastos: DETALLE | EFECTIVO | NEQUI
  3. Cuadre: EFECTIVO - GASTOS - ENTREGAS = TOTAL (y a veces POR COBRAR, NEQUI, total dia, FALTANTE, SOBRA)

El formato cambio varias veces; las columnas se ubican por sus encabezados y todos los
totales se recalculan desde las filas (los totales de Excel solo se usan para avisar
diferencias).

Reglas de lectura (revision del 6 dic 2026):
  * El bloque de guias termina en la fila TOTAL o en la primera fila que suma las columnas de dinero aunque no diga
    TOTAL (IMP-01). Una celda con una formula que usa otras celdas (=D2) no es una venta: se avisa y no se importa.
  * Solo se recorren las filas que tienen algo (IMP-11): una celda suelta en la fila 1.048.576 no hace lenta la hoja.
  * El texto de una celda combinada vale para todas sus filas (IMP-12).
  * Las entregas de efectivo del cuadre ('entrega efectivo mañana Camila') no son el conteo del cierre; FALTANTE y
    SOBRA/SOBRANTE si son la diferencia del cierre (IMP-05).
  * Una hoja copiada ('12-08-2025 (2)', 'Copia de 14-08-2025') conserva la fecha de su original; si el original
    esta en el mismo libro queda para revisar (IMP-09).
"""
from __future__ import annotations

import re

from ..util import a_pesos, limpiar_texto, texto_busqueda
from .common import (
    DiaImport, Hoja, LibroImport, LibroXlsx, MovImport, clave_texto, col_a_num, es_recaudo, es_texto_servicio,
    extraer_comprobante, interpretar_referencias, nombre_tercero, num_a_col, parsear_nombre_fecha, pesos,
    quitar_copia, ref_celda, refs_en_formula, resolver_fechas,
)

FUENTE = "caja_diaria"

CLAVES_GUIA = {"guia", "guias", "no guia", "n guia", "numero guia", "numero de guia", "guia no", "nro guia"}
CLAVES_ORDEN = {"orden", "ordenes", "no orden", "n orden", "orden no", "cliente", "observacion", "observaciones"}
CLAVES_NUMERO = {"no", "n", "nro", "numero", "item", "#"}
ETIQUETAS_CUADRE = {"total gastos", "total efectivo", "total", "efectivo", "gastos", "entregas", "nequi",
                    "total dia", "por cobrar", "total nequi"}
NOMBRE_COLUMNA = {"efectivo": "EFECTIVO", "nequi1": "NEQUI 1", "nequi2": "NEQUI 2", "nequi_gastos": "NEQUI",
                  "bancos": "BANCOS", "credito": "CRÉDITOS"}
_MARCA_ANULADA = re.compile(r"anula|elimin|enviada mal|se elimino")
_SOLO_SIGNOS = re.compile(r"[\W_]*")
_SUMA_SIMPLE = re.compile(r"\s*=?\s*SUM\(\s*\$?([A-Z]{1,3})\$?(\d+)\s*:\s*\$?([A-Z]{1,3})\$?(\d+)\s*\)\s*")


def cuenta_de_columna(clave: str, gastos: bool = False) -> str | None:
    """Cuenta logica para un encabezado de columna de dinero ('credito' = venta a credito)."""
    if clave in ("efectivo", "contado", "contados", "caja", "valor efectivo"):
        return "efectivo"
    if clave.startswith("nequi"):
        resto = clave[5:].strip()
        if resto == "":
            return "nequi_gastos" if gastos else "nequi1"
        if resto == "1":
            return "nequi1"
        if resto == "2":
            return "nequi2"
        return None
    if clave in ("banco", "bancos", "transferencia", "transferencias", "consignacion", "consignaciones"):
        return "bancos"
    if not gastos and clave in ("credito", "creditos", "por cobrar", "fiado", "credito s"):
        return "credito"
    return None


# ---------------------------------------------------------------------------
# Deteccion
# ---------------------------------------------------------------------------


def encontrar_encabezado(h: Hoja, filas_max: int = 15):
    """(fila, col_guia, col_orden, [(col, cuenta)]) del bloque de guias, o None."""
    for f in h.filas(1, filas_max):
        fila = h.fila(f)
        for cg in sorted(c for c, v in fila.items() if clave_texto(v) in CLAVES_GUIA):
            col_orden = None
            dinero: list[tuple[int, str]] = []
            c = cg + 1
            while c <= h.max_col:
                k = h.clave(f, c)
                if not k:
                    break
                if k in CLAVES_ORDEN and col_orden is None and not dinero:
                    col_orden = c
                else:
                    cuenta = cuenta_de_columna(k)
                    if cuenta is None:
                        break
                    dinero.append((c, cuenta))
                c += 1
            if dinero:
                return f, cg, col_orden, dinero
    return None


def es_hoja_caja(h: Hoja) -> bool:
    return encontrar_encabezado(h) is not None


def es_libro_caja(libro: LibroXlsx, max_hojas: int = 6) -> bool:
    revisadas = 0
    for nombre in libro.nombres:
        if clave_texto(nombre).startswith("formato"):
            continue
        if es_hoja_caja(libro.hoja(nombre)):
            return True
        revisadas += 1
        if revisadas >= max_hojas:
            break
    return False


# ---------------------------------------------------------------------------
# Lectura de una hoja
# ---------------------------------------------------------------------------


def _valor(v):
    """(pesos, texto): numero de la celda o el texto que tiene (texto en columna de dinero)."""
    if v is None or isinstance(v, bool):
        return None, None
    if isinstance(v, (int, float)):
        return a_pesos(v), None
    n = a_pesos(v)
    if n is not None:
        return n, None
    t = limpiar_texto(v)
    if not t or _SOLO_SIGNOS.fullmatch(t):
        return None, None
    return None, t


def cuenta_nombrada(valor) -> str | None:
    """'nequi 1' / 'NEQUI 2' escrito en una celda: la cuenta Nequi a la que entro el pago."""
    if not isinstance(valor, str):
        return None
    k = clave_texto(valor).replace(" ", "")
    return {"nequi1": "nequi1", "nequi2": "nequi2"}.get(k)


def nombre_en_textos(valores) -> str | None:
    """Primer nombre de cliente entre varios textos (se ignoran servicios, numeros y marcas de anulacion)."""
    for v in valores:
        if not isinstance(v, str):
            continue
        t = limpiar_texto(v)
        if not t or es_texto_servicio(t) or _MARCA_ANULADA.search(texto_busqueda(t)):
            continue
        nombre = nombre_tercero(t)
        if nombre:
            return nombre
    return None


def _total_cacheado(h: Hoja, f: int, c: int):
    return h.numero(f, c)


def _suma_filas(h: Hoja, filas: list[int], c: int) -> int:
    """Suma como la haria Excel: solo celdas numericas (el texto se ignora)."""
    return int(round(sum(h.numero(f, c) or 0 for f in filas)))


def _suma_numerica(h: Hoja, f1: int, f2: int, c: int) -> int:
    return _suma_filas(h, h.filas(f1, f2), c)


def _aviso_total(h: Hoja, etiqueta: str, cacheado, recalculado: int, f: int, c: int) -> str | None:
    if cacheado is None or int(round(cacheado)) == recalculado:
        return None
    formula = h.formula(f, c)
    extra = f" (fórmula {ref_celda(f, c)} = {formula.strip().lstrip('=')})" if formula else ""
    return (f"El total de {etiqueta} en Excel es {pesos(int(round(cacheado)))}, pero las filas suman "
            f"{pesos(recalculado)}{extra}. Se importan las filas.")


def _revisar_total(h: Hoja, dia: DiaImport, etiqueta: str, f_total: int, c: int, filas: list[int]) -> None:
    """Compara el total de Excel con las filas.

    Si la suma de la plantilla no abarca todas las filas (SUM(F3:F20) con datos desde la fila 2) y su valor es justo
    la suma de su propio rango, no es un error de los datos: se anota en dia.rangos y el runner da un solo aviso para
    todas las hojas con esa plantilla.
    """
    cacheado = _total_cacheado(h, f_total, c)
    if cacheado is None:
        return
    recalculado = _suma_filas(h, filas, c)
    if int(round(cacheado)) == recalculado:
        return
    formula = (h.formula(f_total, c) or "").upper()
    m = _SUMA_SIMPLE.fullmatch(formula)
    if m and col_a_num(m.group(1)) == c == col_a_num(m.group(3)):
        a, b = sorted((int(m.group(2)), int(m.group(4))))
        en_rango = _suma_filas(h, [f for f in filas if a <= f <= b], c)
        fuera = [f for f in filas if not a <= f <= b and h.numero(f, c)]
        if fuera and en_rango == int(round(cacheado)):
            dia.rangos.append((etiqueta, ref_celda(f_total, c), formula.strip().lstrip("=")))
            return
    dia.advertencias.append(_aviso_total(h, etiqueta, cacheado, recalculado, f_total, c))


def _fila_de_sumas(h: Hoja, f: int, c_guia: int, cols_dinero: list[int]) -> bool:
    """Fila de totales sin la palabra TOTAL (IMP-01): alguna columna de dinero suma su columna, ninguna trae un valor
    escrito a mano y la fila no tiene guia."""
    sumas = 0
    for c in cols_dinero:
        if h.es_suma(f, c):
            sumas += 1
        elif h.formula(f, c) is None and h.numero(f, c):
            return False
    if not sumas:
        return False
    g = h.v(f, c_guia)
    return not (g is not None and interpretar_referencias(g)["guia"])


def _celdas_por_cobrar(h: Hoja) -> tuple[set[tuple[int, int]], list[str]]:
    """Celdas marcadas como credito por una formula 'POR COBRAR' (formato de octubre 2024)."""
    celdas: set[tuple[int, int]] = set()
    notas = []
    for f, c in h.buscar(lambda k: k.startswith("por cobrar")):
        for cc in range(c + 1, c + 3):
            formula = h.formula(f, cc)
            if formula:
                refs = refs_en_formula(formula)
                if refs:
                    celdas |= refs
                    valor = _total_cacheado(h, f, cc)
                    notas.append(f"'POR COBRAR' ({ref_celda(f, cc)} = {pesos(valor or 0)}): "
                                 f"{len(refs)} ventas de esa fórmula se importan como crédito.")
                break
    return celdas, notas


def _texto_celda(h: Hoja, f: int, c: int | None):
    """Valor de la celda o, si esta vacia y dentro de un rango combinado, el texto del rango (IMP-12)."""
    if not c:
        return None
    v = h.v(f, c)
    return v if v is not None else h.texto_combinado(f, c)


def leer_hoja(h: Hoja) -> DiaImport | None:
    """Movimientos de una hoja de caja; None si la hoja no tiene el formato."""
    enc = encontrar_encabezado(h)
    if enc is None:
        return None
    f_enc, c_guia, c_orden, dinero = enc
    dia = DiaImport(fuente=FUENTE, hoja=h.nombre, hoja_real=h.nombre, fecha_texto=h.nombre)
    avisos = dia.advertencias
    cols_dinero = [c for c, _ in dinero]
    ultima_col_ventas = max(cols_dinero + [c_guia, c_orden or 0])

    # Fin del bloque de guias: fila TOTAL en la columna No./GUIA, o la fila que suma las columnas (IMP-01)
    filas = h.filas(f_enc + 1)
    f_total = None
    for f in filas:
        if any(h.clave(f, c).startswith("total") for c in (c_guia - 1, c_guia) if c >= 1) \
                or _fila_de_sumas(h, f, c_guia, cols_dinero):
            f_total = f
            break
    filas_ventas = [f for f in filas if f_total is None or f < f_total]

    por_cobrar, notas_pc = _celdas_por_cobrar(h)
    avisos.extend(notas_pc)

    # --- Bloque de guias vendidas
    for f in filas_ventas:
        pagos: list[tuple[int, str, int]] = []
        textos_dinero: list[tuple[int, str]] = []
        valor_guia, valor_orden = _texto_celda(h, f, c_guia), _texto_celda(h, f, c_orden)
        # 'nequi 2' escrito en la fila indica a cual Nequi entro el pago
        nequi_nombrado = cuenta_nombrada(valor_orden)
        if nequi_nombrado:
            valor_orden = None
        for c, cuenta in dinero:
            n, t = _valor(h.v(f, c))
            if h.es_calculada(f, c):
                if n:
                    avisos.append(f"{h.ref(f, c)}: la celda tiene la fórmula ={h.formula(f, c).strip().lstrip('=')} "
                                  f"({pesos(n)}) y no un valor escrito; no se importó como venta.")
                continue
            if t:
                if cuenta_nombrada(t):
                    nequi_nombrado = cuenta_nombrada(t)
                else:
                    textos_dinero.append((c, t))
            if n is None or n == 0:
                continue
            if n < 0:
                avisos.append(f"{h.ref(f, c)}: valor negativo {pesos(n)} en {NOMBRE_COLUMNA.get(cuenta, cuenta)}; "
                              "no se importó.")
                continue
            if (f, c) in por_cobrar and cuenta != "credito":
                cuenta = "credito"
            pagos.append((c, cuenta, n))
        if nequi_nombrado:
            pagos = [(c, nequi_nombrado if cuenta in ("nequi1", "nequi2") else cuenta, n) for c, cuenta, n in pagos]
        if not pagos:
            if textos_dinero and (valor_guia is not None or valor_orden is not None):
                c, t = textos_dinero[0]
                avisos.append(f"{h.ref(f, c)}: la fila tiene texto «{t}» en una columna de dinero y ningún valor; "
                              "no se importó.")
            continue
        refs = interpretar_referencias(valor_guia, valor_orden)
        partes_texto = [refs["descripcion"]] if refs["descripcion"] else []
        for c, t in textos_dinero:
            partes_texto.append(t)
            avisos.append(f"{h.ref(f, c)}: texto «{t}» en la columna "
                          f"{NOMBRE_COLUMNA.get(dict(dinero)[c], 'de dinero')}; se agregó a la descripción.")
        descripcion = " · ".join(partes_texto) or None
        texto_busq = texto_busqueda(descripcion or "")
        recaudo = es_recaudo(descripcion)
        if descripcion and _MARCA_ANULADA.search(texto_busq):
            total_fila = sum(n for _, _, n in pagos)
            avisos.append(f"{h.ref(f, c_guia)}: la fila dice «{descripcion}» pero tiene {pesos(total_fila)}; "
                          "se importó (anúlela en el programa si corresponde).")
        # Cliente: solo para creditos y pagos de credito
        nombre = nombre_en_textos([valor_orden, valor_guia] + [t for _, t in textos_dinero])
        defecto = "envios" if (refs["guia"] or refs["orden"]) else "otros_ingresos"
        for c, cuenta, n in pagos:
            credito = cuenta == "credito"
            dia.movimientos.append(MovImport(
                tipo="ingreso", valor=n, cuenta=None if credito else cuenta, es_credito=credito,
                categoria="recaudo" if (recaudo and not credito) else None,
                categoria_defecto=defecto, texto_reglas=descripcion,
                guia=refs["guia"], orden=refs["orden"], comprobante=refs["comprobante"],
                tercero=nombre if (credito or recaudo) else None,
                descripcion=descripcion, ref=h.ref(f, c),
            ))

    # Totales de la fila TOTAL frente a las filas
    if f_total:
        for c, cuenta in dinero:
            _revisar_total(h, dia, NOMBRE_COLUMNA.get(cuenta, num_a_col(c)), f_total, c, filas_ventas)

    # --- Bloque de gastos
    _leer_gastos(h, dia, ultima_col_ventas, f_enc)

    # Datos para el cierre del dia
    ing_ef = sum(m.valor for m in dia.movimientos if m.tipo == "ingreso" and m.cuenta == "efectivo")
    egr_ef = sum(m.valor for m in dia.movimientos if m.tipo == "egreso" and m.cuenta == "efectivo")
    dia.info["efectivo_esperado"] = ing_ef - egr_ef
    return dia


def _leer_gastos(h: Hoja, dia: DiaImport, ultima_col_ventas: int, f_enc_ventas: int) -> None:
    avisos = dia.advertencias
    fila_max_enc = max(15, f_enc_ventas + 15)
    c_det = f_det = None
    columnas: list[tuple[int, str]] = []
    for f, c in h.buscar(lambda k: k == "detalle", fila_max=fila_max_enc):
        if c > ultima_col_ventas:
            f_det, c_det = f, c
            cc = c + 1
            while cc <= h.max_col:
                cuenta = cuenta_de_columna(h.clave(f, cc), gastos=True)
                if cuenta is None:
                    break
                columnas.append((cc, cuenta))
                cc += 1
            break
    if c_det is None:
        titulos = [(f, c) for f, c in h.buscar(lambda k: k == "gastos", fila_max=fila_max_enc) if c > ultima_col_ventas]
        if not titulos:
            return
        f_det, c_det = titulos[0]
        columnas = [(c_det + 1, "efectivo"), (c_det + 2, "nequi_gastos")]
        avisos.append(f"Los gastos de la hoja no tienen encabezados (DETALLE | EFECTIVO | NEQUI); se asumió "
                      f"EFECTIVO en la columna {num_a_col(c_det + 1)} y NEQUI en la {num_a_col(c_det + 2)}.")
    if not columnas:
        return

    filas = h.filas(f_det + 1)
    f_fin = None
    for f in filas:
        k = h.clave(f, c_det)
        if k in ETIQUETAS_CUADRE or k.startswith("total"):
            f_fin = f
            break
    filas_gastos = [f for f in filas if f_fin is None or f < f_fin]
    f_total_gastos = f_fin if (f_fin and h.clave(f_fin, c_det) == "total gastos") else None

    for f in filas_gastos:
        detalle_v = _texto_celda(h, f, c_det)
        detalle = limpiar_texto(detalle_v)
        comprobante = None
        if isinstance(detalle_v, (int, float)) and not isinstance(detalle_v, bool):
            comprobante, detalle = str(int(detalle_v)), None
        elif detalle:
            comprobante = extraer_comprobante(detalle)
        for c, cuenta in columnas:
            n, t = _valor(h.v(f, c))
            if h.es_calculada(f, c):
                if n:
                    avisos.append(f"{h.ref(f, c)}: el gasto tiene la fórmula ={h.formula(f, c).strip().lstrip('=')} "
                                  f"({pesos(n)}) y no un valor escrito; no se importó.")
                continue
            if t:
                avisos.append(f"{h.ref(f, c)}: texto «{t}» en la columna de gastos "
                              f"{NOMBRE_COLUMNA.get(cuenta, '')}; no se importó.")
                continue
            if n is None or n == 0:
                continue
            if n < 0:
                avisos.append(f"{h.ref(f, c)}: gasto negativo {pesos(n)}; no se importó.")
                continue
            dia.movimientos.append(MovImport(
                tipo="egreso", valor=n, cuenta=cuenta, categoria_defecto="otros_gastos", texto_reglas=detalle,
                comprobante=comprobante, descripcion=detalle or (f"Comprobante {comprobante}" if comprobante else None),
                ref=h.ref(f, c),
            ))
    if f_total_gastos:
        for c, cuenta in columnas:
            _revisar_total(h, dia, f"GASTOS {NOMBRE_COLUMNA.get(cuenta, '')}".strip(), f_total_gastos, c, filas_gastos)
    if f_fin is None:
        return

    # --- Cuadre: ENTREGAS (dinero entregado a la propietaria), entregas de turno, FALTANTE / SOBRA
    entregado = []
    for f in h.filas(f_fin):
        k = h.clave(f, c_det)
        if not k:
            continue
        valor = None
        c_valor = None
        for cc in (c_det + 1, c_det + 2):
            v = h.numero(f, cc)
            if v is not None:
                valor, c_valor = int(round(v)), cc
                break
        if k == "entregas" or k == "entrega":
            if valor and valor > 0:
                dia.movimientos.append(MovImport(
                    tipo="egreso", valor=valor, cuenta="efectivo", categoria="propietaria",
                    descripcion="Entregas (cuadre de caja)", ref=h.ref(f, c_valor),
                ))
            elif valor and valor < 0:
                avisos.append(f"{h.ref(f, c_valor)}: ENTREGAS negativo {pesos(valor)}; no se importó.")
        elif k == "gastos" and not f_total_gastos and valor is not None and h.es_calculada(f, c_valor):
            # Sin fila TOTAL GASTOS: comparar el GASTOS del cuadre con los gastos en efectivo
            gastos_ef = sum(m.valor for m in dia.movimientos if m.tipo == "egreso" and m.cuenta == "efectivo"
                            and m.categoria != "propietaria")
            aviso = _aviso_total(h, "GASTOS del cuadre", valor, gastos_ef, f, c_valor)
            if aviso:
                avisos.append(aviso)
        elif "entreg" in k and valor:
            # Entregas de turno ('entrega efectivo mañana Camila'): dinero que paso de una persona a otra durante el
            # dia. No es el conteo del cierre; queda como nota del cierre (IMP-05).
            entregado.append(valor)
            dia.info.setdefault("notas_cuadre", []).append(f"{limpiar_texto(h.v(f, c_det))} {pesos(valor)}")
        elif (k.startswith("faltante") or k.startswith("falto") or k.startswith("sobra")) and valor:
            signo = -1 if k.startswith(("faltante", "falto")) else 1
            dia.info["diferencia_cuadre"] = dia.info.get("diferencia_cuadre", 0) + signo * abs(valor)
            dia.info.setdefault("notas_cuadre", []).append(f"{limpiar_texto(h.v(f, c_det))} {pesos(abs(valor))}")
    if entregado:
        dia.info["efectivo_entregado"] = sum(entregado)


# ---------------------------------------------------------------------------
# Libro completo
# ---------------------------------------------------------------------------


def parsear(libro: LibroXlsx, opciones: dict | None = None) -> LibroImport:
    opciones = opciones or {}
    resultado = LibroImport(plantilla="caja_diaria", modificado=libro.modificado())
    dias: list[DiaImport] = []
    for nombre in libro.nombres:
        if clave_texto(nombre).startswith("formato"):
            continue  # formato impreso de cuadre, no tiene datos
        h = libro.hoja(nombre)
        dia = leer_hoja(h)
        if dia is None:
            if h.valores:
                resultado.advertencias.append(f"La hoja «{nombre}» no tiene el formato de caja diaria; se omitió.")
            continue
        dias.append(dia)

    bases = [quitar_copia(d.hoja_real) for d in dias]
    items = [parsear_nombre_fecha(base) for base, _ in bases]
    anio = opciones.get("anio")
    try:
        anio = int(anio) if anio else None
    except (TypeError, ValueError):
        anio = None
    resueltas = resolver_fechas(items, anio_base=anio, ultima_modificacion=resultado.modificado)
    originales = {clave_texto(base): base for base, copia in bases if not copia}
    sin_anio = 0
    for dia, it, r, (base, copia) in zip(dias, items, resueltas, bases):
        dia.fecha, dia.confianza = r.fecha, r.confianza
        if r.nota:
            dia.advertencias.insert(0, r.nota)
        if r.confianza == "inferida":
            sin_anio += 1
        if r.fecha is None:
            dia.advertencias.insert(0, f"No se pudo leer la fecha del nombre de la hoja «{dia.hoja_real}». "
                                       "Indique la fecha para importarla.")
        elif it.dias_extra:
            otros = ", ".join(str(d) for d in it.dias_extra)
            dia.advertencias.append(f"La hoja incluye varios días ({it.dia} y {otros}); todo se registra el "
                                    f"{r.fecha.strftime('%d-%m-%Y')}.")
        if copia:
            original = originales.get(clave_texto(base))
            if original is not None:
                dia.revisar = (f"La hoja «{dia.hoja_real}» parece una copia de la hoja «{original}» (Excel les pone "
                               "«(2)» o «Copia de» a las hojas copiadas). Si es otro día, corrija la fecha y "
                               "inclúyala; si es una copia, déjela por fuera.")
            elif r.fecha:
                dia.advertencias.append(f"El nombre de la hoja indica que es una copia; se tomó la fecha "
                                        f"{r.fecha.strftime('%d-%m-%Y')} de su nombre.")
    if sin_anio:
        anios = sorted({d.fecha.year for d in dias if d.confianza == "inferida" and d.fecha})
        # R2-07: con una sola hoja, en singular («1 hoja no indica el año»)
        hojas, fechas = (("hoja no indica", "la fecha marcada") if sin_anio == 1
                         else ("hojas no indican", "las fechas marcadas"))
        resultado.advertencias.append(
            f"{sin_anio} {hojas} el año; se dedujo por el orden de las hojas "
            f"({', '.join(str(a) for a in anios)}). Revise {fechas} como «deducida».")
    resultado.dias = dias
    return resultado
