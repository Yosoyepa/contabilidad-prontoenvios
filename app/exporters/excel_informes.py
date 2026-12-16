"""Excel de Informes: el del mes (IF1, IF2, F17, REN-04, REN-07) y el del año (IF9).

Usa las piezas seguras de app/exporters/excel.py (todo texto queda como texto, nunca formula; sin caracteres de
control).

Hojas del mes: «Ingresos y egresos» (estado del mes frente al mes anterior, lo vendido a credito y el dia por dia con
«Acumulado del mes»), «Por categoría» (ventas, gastos y por cuenta, con la nota del saldo inicial), «Comparativo»,
«Cartera al cierre» y «Movimientos» (las columnas de siempre). Nada dice «por cobrar» de lo vendido a credito: son
ventas a credito; lo que seguia sin pagar al ultimo dia va aparte, con su fecha (REN-07).

Hojas del año: «Resumen del año» (un renglon por mes; los meses sin datos quedan en blanco, no en cero) y «Gastos por
categoría» (categorias por mes).
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from ..util import MESES, MESES_CORTOS
from .excel import FMT_PESOS, _BORDE, _TITULO, _anchos, _encabezado, _fecha, _guardar, _hoja_movimientos, celda

_NEGRITA = Font(bold=True)
_GRIS = Font(color="5B6B78")
_SUBTITULO = Font(bold=True, size=12, color="1F3A5F")
FMT_PORCENTAJE = "0.0%"
FMT_NUMERO = "#,##0"
_FORMATOS = {"pesos": FMT_PESOS, "numero": FMT_NUMERO, "porcentaje": FMT_PORCENTAJE}


def _fila(ws, fila: int, valores: list, formatos: list | None = None, negrita: bool = False, borde: bool = True):
    for col, valor in enumerate(valores, start=1):
        c = celda(ws, fila, col, valor)
        if formatos and col - 1 < len(formatos) and formatos[col - 1]:
            c.number_format = formatos[col - 1]
        if negrita:
            c.font = _NEGRITA
        if borde:
            c.border = _BORDE


def _titulo(ws, fila: int, texto: str, fuente=_SUBTITULO) -> None:
    celda(ws, fila, 1, texto).font = fuente


def _dia_mes(fecha: str) -> str:
    return f"{int(fecha[8:10])} de {MESES[int(fecha[5:7]) - 1]}"


def _cuantos(n: int, uno: str, varios: str) -> str:
    """«1 crédito», «1.071 créditos»: en un texto el formato de número de Excel no aplica, el punto de mil va aquí
    (R2-12)."""
    return f"{n:,}".replace(",", ".") + " " + (uno if n == 1 else varios)


# ---------------------------------------------------------------------------------------------------------------------
# Excel del mes
# ---------------------------------------------------------------------------------------------------------------------
def _hoja_estado(ws, inf: dict, negocio: str) -> None:
    mes, anio = inf["nombre_mes"], inf["anio"]
    # Frente al mes anterior; si el mes esta en curso, frente a sus mismos dias (services.informes._comparacion)
    t, p = inf["totales"], inf["comparacion"]["totales"]
    anterior = inf["comparacion"]["titulo"]
    celda(ws, 1, 1, f"{negocio} — Ingresos y egresos de {mes} de {anio}").font = _TITULO
    nota = f"Del 1 al {int(inf['hasta'][8:10])} de {mes} de {anio}"
    if inf["cobertura"]["nota"]:
        nota += f" · {inf['cobertura']['nota']}"
    celda(ws, 2, 1, nota).font = _GRIS
    comp = inf["comparacion"]
    if comp["incompleto"]:      # el mismo aviso que la pantalla (informes.js, notaComparacion)
        que = str(comp["nota"]).removeprefix("mes incompleto: ")
        celda(ws, 3, 1, f"{comp['rotulo']} tiene datos incompletos ({que}): la variación puede engañar.").font = _GRIS

    _titulo(ws, 4, "Estado del mes")
    _encabezado(ws, 5, ["CONCEPTO", inf["titulo"].upper(), anterior.upper(), "VARIACIÓN"])
    renglones = [("Ventas de contado", "ventas"), ("+ Pagos de créditos", "recaudos"), ("= Total ingresos", "ingresos"),
                 ("− Gastos del negocio", "gastos"), ("= Utilidad", "neto"), ("− Entregas a la propietaria", "retiros"),
                 ("= Queda en el negocio", "flujo")]
    fila = 6
    for texto, clave in renglones:
        base = p[clave]
        variacion = (t[clave] - base) / abs(base) if base else None
        _fila(ws, fila, [texto, t[clave], base, variacion], [None, FMT_PESOS, FMT_PESOS, FMT_PORCENTAJE],
              negrita=texto.startswith("="))
        fila += 1
    fila += 1
    _titulo(ws, fila, "Vendido a crédito")
    fila += 1
    sin_pagar = inf["creditos_sin_pagar"]
    cartera = inf["cartera_al_cierre"]          # al último día; con el mes en curso, a hoy
    for texto, valor in (("Ventas a crédito del mes", t["creditos"]),
                         (f"De ellas, sin pagar al {_dia_mes(cartera['fecha'])}", sin_pagar["valor"]),
                         (f"Cartera al {_dia_mes(cartera['fecha'])} (todos los créditos sin pagar)", cartera["valor"])):
        _fila(ws, fila, [texto, valor], [None, FMT_PESOS])
        fila += 1

    fila += 1
    _titulo(ws, fila, "Día por día")
    fila += 1
    columnas = ["FECHA", "DÍA", "VENTAS DE CONTADO", "PAGOS DE CRÉDITOS", "VENDIDO A CRÉDITO", "GASTOS", "ENTREGAS",
                "QUEDA DEL DÍA", "ACUMULADO DEL MES"]
    _encabezado(ws, fila, columnas)
    fila += 1
    formatos = ["DD/MM/YYYY", None] + [FMT_PESOS] * 7
    for d in inf["dias"]:
        _fila(ws, fila, [_fecha(d["fecha"]), d["dia_semana"], d["ventas"] or None, d["recaudos"] or None,
                         d["creditos"] or None, d["gastos"] or None, d["retiros"] or None, d["flujo"], d["acumulado"]],
              formatos)
        fila += 1
    _fila(ws, fila, ["Total", None, t["ventas"], t["recaudos"], t["creditos"], t["gastos"], t["retiros"], t["flujo"],
                     None], formatos, negrita=True)
    _anchos(ws, [44, 18, 20, 20, 20, 16, 16, 16, 18])


def _hoja_categorias(ws, inf: dict) -> None:
    _titulo(ws, 1, f"Ventas por categoría · {inf['titulo']}")
    _encabezado(ws, 2, ["CATEGORÍA", "DE CONTADO", "A CRÉDITO", "TOTAL"])
    fila = 3
    for c in inf["categorias_venta"]:
        _fila(ws, fila, [c["categoria"], c["contado"], c["credito"], c["valor"]], [None] + [FMT_PESOS] * 3)
        fila += 1
    t = inf["totales"]
    _fila(ws, fila, ["Total vendido", t["ventas"], t["creditos"], inf["vendido"]], [None] + [FMT_PESOS] * 3,
          negrita=True)
    fila += 2
    _titulo(ws, fila, "Gastos por categoría")
    fila += 1
    _encabezado(ws, fila, ["CATEGORÍA", "VALOR", "PARTE"])
    fila += 1
    for c in inf["categorias_egreso"]:
        _fila(ws, fila, [c["categoria"], c["valor"], c["valor"] / t["gastos"] if t["gastos"] else None],
              [None, FMT_PESOS, FMT_PORCENTAJE])
        fila += 1
    _fila(ws, fila, ["Total gastos", t["gastos"], None], [None, FMT_PESOS], negrita=True)
    fila += 2
    _titulo(ws, fila, "Por cuenta")
    fila += 1
    _encabezado(ws, fila, ["CUENTA", "ENTRÓ", "SALIÓ", "NETO", "NOTA"])
    fila += 1
    for c in inf["cuentas"]:
        _fila(ws, fila, [c["nombre"], c["entro"], c["salio"], c["neto"], c["nota"] or ""], [None] + [FMT_PESOS] * 3)
        ws.cell(row=fila, column=5).alignment = Alignment(wrap_text=True, vertical="top")
        fila += 1
    celda(ws, fila + 1, 1, "Entró y salió: ventas, pagos de créditos, gastos, entregas y traslados de cada cuenta en el "
                           "mes. Lo vendido a crédito no pasa por ninguna cuenta hasta que se cobra.").font = _GRIS
    _anchos(ws, [44, 16, 16, 16, 60])


def _hoja_comparativo(ws, comp: dict) -> None:
    _titulo(ws, 1, f"Comparativo · {comp['titulo']}", _TITULO)
    if comp["nota"]:
        celda(ws, 2, 1, f"Todos los meses del {comp['nota'][4:]}: el mes está en curso.").font = _GRIS
    cols = comp["columnas"]
    _encabezado(ws, 4, ["CONCEPTO"] + [c["rotulo"].upper() for c in cols])
    _fila(ws, 5, [""] + [c["titulo"] for c in cols], borde=False)
    _fila(ws, 6, ["Notas"] + [c["nota"] for c in cols], borde=False)
    for col in range(1, len(cols) + 2):
        ws.cell(row=5, column=col).font = _NEGRITA
        ws.cell(row=6, column=col).font = _GRIS
        ws.cell(row=6, column=col).alignment = Alignment(wrap_text=True, vertical="top")
    fila = 7
    for f in comp["filas"]:
        formato = _FORMATOS[f["formato"]]
        _fila(ws, fila, [f["concepto"]] + [f["valores"][c["clave"]] for c in cols], [None] + [formato] * len(cols))
        fila += 1

    fila += 1
    _titulo(ws, fila, f"Por día de la semana · venta promedio por día trabajado")
    fila += 1
    _encabezado(ws, fila, ["DÍA", "DÍAS TRABAJADOS", "VENDIDO", "PROMEDIO POR DÍA",
                           f"PROMEDIO EN {comp['referencia_semana'].upper()}"])
    fila += 1
    for d in comp["por_dia_semana"]:
        e, r = d["este"] or {}, d["referencia"] or {}
        _fila(ws, fila, [d["dia"].capitalize(), e.get("dias"), e.get("vendido"), e.get("promedio"), r.get("promedio")],
              [None, FMT_NUMERO, FMT_PESOS, FMT_PESOS, FMT_PESOS])
        fila += 1

    fila += 1
    _titulo(ws, fila, "Por forma de pago · lo vendido")
    fila += 1
    _encabezado(ws, fila, ["FORMA DE PAGO", cols[0]["titulo"].upper(), "PARTE", cols[1]["titulo"].upper(), "PARTE"])
    fila += 1
    for p in comp["por_forma_pago"]:
        _fila(ws, fila, [p["nombre"], p["este"], p["parte_este"], p["anterior"], p["parte_anterior"]],
              [None, FMT_PESOS, FMT_PORCENTAJE, FMT_PESOS, FMT_PORCENTAJE])
        fila += 1

    fila += 1
    acu = comp["acumulado_anio"]
    _titulo(ws, fila, f"Acumulado del año · {acu['nota']}")
    fila += 1
    _encabezado(ws, fila, ["CONCEPTO", str(comp["anio"]), str(acu["anio_anterior"]), "VARIACIÓN"])
    fila += 1
    for f in acu["filas"]:
        base = f["anterior"]
        _fila(ws, fila, [f["concepto"], f["este"], base, (f["este"] - base) / abs(base) if base else None],
              [None, FMT_PESOS, FMT_PESOS, FMT_PORCENTAJE])
        fila += 1
    _anchos(ws, [34, 22, 22, 26, 30])


def _hoja_cartera(ws, inf: dict, creditos: list[dict]) -> None:
    hasta = inf["cartera_al_cierre"]["fecha"]          # al último día; con el mes en curso, a hoy
    _titulo(ws, 1, f"Cartera al {_dia_mes(hasta)} de {hasta[:4]}", _TITULO)
    celda(ws, 2, 1, "Créditos vendidos hasta ese día que seguían sin pagar ese día. Saldo: lo que debían ese día, "
                    "descontados los abonos hechos hasta esa fecha.").font = _GRIS
    _encabezado(ws, 4, ["CLIENTE", "FECHA", "GUÍA", "DETALLE", "VALOR DE LA GUÍA", "SALDO"])
    fila = 5
    for c in creditos:
        _fila(ws, fila, [c["cliente"] or "Sin cliente", _fecha(c["fecha"]), c["guia"],
                         c["descripcion"] or c["destino"] or "", c.get("valor_guia", c["valor"]), c["valor"]],
              [None, "DD/MM/YYYY", None, None, FMT_PESOS, FMT_PESOS])
        fila += 1
    _fila(ws, fila, [f"Total · {_cuantos(len(creditos), 'crédito', 'créditos')}", None, None, None,
                     sum(c.get("valor_guia", c["valor"]) for c in creditos), sum(c["valor"] for c in creditos)],
          [None, None, None, None, FMT_PESOS, FMT_PESOS], negrita=True)
    _anchos(ws, [36, 12, 18, 40, 18, 16])
    ws.freeze_panes = "A5"


def informe_mensual(inf: dict, negocio: str, movimientos: list[dict], comp: dict, cartera: list[dict] | None) -> bytes:
    """inf = services.informes.mensual; comp = services.informes.comparativo; cartera = cartera_al_lista(hasta), o None
    sin la hoja «Cartera al cierre» (el cajero sin «Cartera completa», F15: el total sigue en la primera hoja)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Ingresos y egresos"
    _hoja_estado(ws, inf, negocio)
    _hoja_categorias(wb.create_sheet("Por categoría"), inf)
    _hoja_comparativo(wb.create_sheet("Comparativo"), comp)
    if cartera is not None:
        _hoja_cartera(wb.create_sheet("Cartera al cierre"), inf, cartera)
    _hoja_movimientos(wb.create_sheet("Movimientos"), movimientos)
    return _guardar(wb)


def cartera_al_cierre(inf: dict, negocio: str, creditos: list[dict]) -> bytes:
    """Solo la cartera al ultimo dia del mes (carpeta del mes)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Cartera al cierre"
    _hoja_cartera(ws, inf, creditos)
    celda(ws, 3, 1, negocio).font = _GRIS
    return _guardar(wb)


# ---------------------------------------------------------------------------------------------------------------------
# Excel del año
# ---------------------------------------------------------------------------------------------------------------------
def informe_anual(anual: dict, negocio: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen del año"
    celda(ws, 1, 1, f"{negocio} — Resumen del año {anual['anio']}").font = _TITULO
    celda(ws, 2, 1, "Los meses sin movimientos quedan en blanco.").font = _GRIS
    if anual.get("nota_sin_libro"):
        # Como en la pantalla: de un mes sin su libro (solo créditos) solo va lo vendido a crédito
        celda(ws, 3, 1, anual["nota_sin_libro"].replace("van con «—»", "quedan en blanco")).font = _GRIS
    claves = ["ventas", "recaudos", "ingresos", "gastos", "neto", "retiros", "flujo", "creditos"]
    _encabezado(ws, 4, ["MES", "VENTAS DE CONTADO", "PAGOS DE CRÉDITOS", "TOTAL INGRESOS", "GASTOS", "UTILIDAD",
                        "ENTREGAS", "QUEDA", "VENDIDO A CRÉDITO"])
    formatos = [None] + [FMT_PESOS] * len(claves)
    fila = 5
    for m in anual["meses"]:
        con_libro = m.get("con_libro", True)
        valores = ([(m[k] if con_libro or k == "creditos" else None) for k in claves] if m["con_datos"]
                   else [None] * len(claves))
        _fila(ws, fila, [m["nombre"].capitalize()] + valores, formatos)
        fila += 1
    t = anual["totales"]
    _fila(ws, fila, ["Total del año"] + [t[k] for k in claves], formatos, negrita=True)
    _anchos(ws, [16, 20, 20, 18, 16, 16, 16, 16, 20])
    ws.freeze_panes = "B5"

    wc = wb.create_sheet("Gastos por categoría")
    celda(wc, 1, 1, f"Gastos por categoría · {anual['anio']}").font = _TITULO
    _encabezado(wc, 3, ["CATEGORÍA"] + [m.upper() for m in MESES_CORTOS] + ["TOTAL"])
    fila = 4
    formatos = [None] + [FMT_PESOS] * 13
    for c in anual["categorias_gasto"]:
        _fila(wc, fila, [c["categoria"]] + [v or None for v in c["meses"]] + [c["total"]], formatos)
        fila += 1
    _fila(wc, fila, ["Total gastos"] + [(m["gastos"] if m["con_datos"] and m.get("con_libro", True) else None)
                                        for m in anual["meses"]] +
          [t["gastos"]], formatos, negrita=True)
    _anchos(wc, [36] + [13] * 12 + [15])
    wc.freeze_panes = "B4"
    return _guardar(wb)
