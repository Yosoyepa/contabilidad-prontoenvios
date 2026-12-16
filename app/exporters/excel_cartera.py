"""Excel de la cartera (F04).

estado_cuenta(e, negocio): la relación de guías pendientes que el cliente pide para pagar. Arriba el cliente, la fecha
de corte y el período; luego, mes por mes, las guías (fecha, guía, destino, destinatario, días, valor) con el subtotal
del mes, y el total a pagar. Si se pidió, los pagos recibidos en el período.
cartera(r, guias, negocio): la cartera completa, por cliente con su antigüedad y una hoja con cada guía pendiente.
Todo texto queda como texto (celda() de excel.py: nada que empiece por «=» se vuelve fórmula).
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Font

from ..util import fecha_corta, sin_tildes
from .excel import FMT_PESOS, _BORDE, _TITULO, _TOTAL, _anchos, _encabezado, _fecha, _guardar, celda, titulo_de_hoja

_NOTA = Font(color="4A6978")
_MES = Font(bold=True, color="032E43")
COLUMNAS = ["FECHA", "GUÍA", "DESTINO", "DESTINATARIO", "DÍAS", "VALOR"]
ANCHOS = [12, 18, 24, 34, 10, 15]          # la quinta también es «CANTIDAD» en los pagos


def _cuantos(n: int, uno: str, varios: str) -> str:
    """«1 cliente», «83 clientes», «1.068 guías» (miles con punto)."""
    return f"{n:,}".replace(",", ".") + " " + (uno if n == 1 else varios)


def nombre_archivo(e: dict) -> str:
    """estado_de_cuenta_acme_service_2026-12-07.xlsx (solo letras sin tilde, números y guiones bajos)."""
    base = "".join(ch if ch.isalnum() else "_" for ch in sin_tildes(e["tercero"]["nombre"] or "cliente").lower())
    base = "_".join(p for p in base.split("_") if p)[:40] or "cliente"
    return f"estado_de_cuenta_{base}_{e['corte']}.xlsx"


def estado_cuenta(e: dict, negocio: str) -> bytes:
    """e: lo que da services.cartera.estado_cuenta()."""
    t = e["tercero"]
    wb = Workbook()
    ws = wb.active
    ws.title = titulo_de_hoja(f"Estado de cuenta {t['nombre']}", "Estado de cuenta")
    celda(ws, 1, 1, f"Estado de cuenta · {t['nombre']}").font = _TITULO
    datos = [x for x in (f"Documento {t['documento']}" if t.get("documento") else None,
                         f"Teléfono {t['telefono']}" if t.get("telefono") else None) if x]
    celda(ws, 2, 1, f"{negocio} · corte al {fecha_corta(e['corte'])}" + (f" · {' · '.join(datos)}" if datos else "")
          ).font = _NOTA
    fila = 3
    if e["desde"] or e["hasta"]:
        periodo = (f"Guías vendidas del {fecha_corta(e['desde'])} al {fecha_corta(e['hasta'] or e['corte'])}"
                   if e["desde"] else f"Guías vendidas hasta el {fecha_corta(e['hasta'])}")
        celda(ws, fila, 1, periodo).font = _NOTA
        fila += 1
    fila += 1
    _encabezado(ws, fila, COLUMNAS)
    ws.freeze_panes = ws.cell(row=fila + 1, column=1)
    fila += 1

    def renglon(valores: list, fuente=None) -> None:
        nonlocal fila
        for col, valor in enumerate(valores, start=1):
            c = celda(ws, fila, col, valor)
            c.border = _BORDE
            if col == 1 and valor is not None and not isinstance(valor, str):
                c.number_format = "DD/MM/YYYY"
            elif col == 6:
                c.number_format = FMT_PESOS
            if fuente is not None:
                c.font = fuente
        fila += 1

    if not e["guias"]:
        renglon([None, "Sin guías pendientes", None, None, None, 0])
    for mes in e["meses"]:
        for g in mes["guias"]:
            renglon([_fecha(g["fecha"]), g["guia"] or "", g["destino"] or "", g["destinatario"] or "", g["dias"],
                     g.get("saldo", g["valor"])])
        n = mes["n"]
        renglon([None, f"Subtotal {mes['nombre'].lower()}", None, _cuantos(n, "guía", "guías"), None,
                 mes["valor"]], _MES)
    renglon([None, "Total a pagar", None, _cuantos(e["n"], "guía", "guías"), None, e["total"]], _TOTAL)
    if e["incluir_pagos"]:
        fila += 1
        celda(ws, fila, 1, f"Pagos recibidos del {fecha_corta(e['pagos_desde'])} al {fecha_corta(e['pagos_hasta'])}"
              ).font = _MES
        fila += 1
        _encabezado(ws, fila, ["FECHA", "GUÍAS", "FORMA DE PAGO", "", "CANTIDAD", "VALOR"])
        fila += 1
        if not e["pagos"]:
            renglon([None, "Sin pagos en el período", None, None, None, 0])
        for p in e["pagos"]:
            renglon([_fecha(p["fecha"]), p["guias"] or "", p["cuenta"] or "", "", p["creditos"], p["valor"]])
        renglon([None, "Total pagado", None, None, None, e["total_pagos"]], _TOTAL)
    _anchos(ws, ANCHOS)
    return _guardar(wb)


# ---------------------------------------------------------------------------------------------------------------------
# La cartera completa
# ---------------------------------------------------------------------------------------------------------------------
COLUMNAS_CARTERA = ["CLIENTE", "DOCUMENTO", "TELÉFONO", "GUÍAS", "MÁS ANTIGUA", "DÍAS", "0 A 30", "31 A 60", "61 A 90",
                    "MÁS DE 90", "TOTAL"]
ANCHOS_CARTERA = [40, 16, 16, 8, 13, 8, 14, 14, 14, 14, 15]
COLUMNAS_GUIAS = ["CLIENTE", "FECHA", "GUÍA", "DESTINO", "DESTINATARIO", "DÍAS", "VALOR"]
ANCHOS_GUIAS = [40, 12, 18, 24, 34, 8, 15]


def nombre_archivo_cartera(r: dict) -> str:
    return f"cartera_{r['hoy']}.xlsx"


def cartera(r: dict, guias: list[dict], negocio: str) -> bytes:
    """r: services.cartera.resumen(); guias: services.cartera.guias_pendientes(). Dos hojas: «Cartera» (por cliente,
    con la antigüedad, y los créditos sin cliente aparte) y «Guías pendientes» (una fila por guía)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Cartera"
    celda(ws, 1, 1, "Cartera por cliente").font = _TITULO
    celda(ws, 2, 1, f"{negocio} · corte al {fecha_corta(r['hoy'])} · vencido: más de {r['plazo']} días").font = _NOTA
    fila = 4
    _encabezado(ws, fila, COLUMNAS_CARTERA)
    ws.freeze_panes = ws.cell(row=fila + 1, column=2)
    fila += 1

    def renglon(valores: list, fuente=None) -> None:
        nonlocal fila
        for col, valor in enumerate(valores, start=1):
            c = celda(ws, fila, col, valor)
            c.border = _BORDE
            if col == 5 and valor is not None and not isinstance(valor, str):
                c.number_format = "DD/MM/YYYY"
            elif col >= 7:
                c.number_format = FMT_PESOS
            if fuente is not None:
                c.font = fuente
        fila += 1

    for c in r["clientes"]:
        renglon([c["nombre"], c["documento"] or "", c["telefono"] or "", c["pendientes"], _fecha(c["desde"]),
                 c["dias_mas_antiguo"], *c["tramos"], c["valor"]])
    con = r["con_cliente"]
    renglon([f"Total con cliente ({_cuantos(r['n_clientes'], 'cliente', 'clientes')})", None, None, con["creditos"],
             None, None, *con["tramos"], con["valor"]], _TOTAL)
    sin = r["sin_cliente"]
    if sin:
        fila += 1
        renglon(["Créditos sin cliente", None, None, sin["pendientes"], _fecha(sin["desde"]), sin["dias_mas_antiguo"],
                 *sin["tramos"], sin["valor"]], _MES)
    fila += 1
    renglon(["Total por cobrar", None, None, r["n_creditos"], None, None, *r["tramos"], r["total"]], _TOTAL)
    _anchos(ws, ANCHOS_CARTERA)

    hg = wb.create_sheet("Guías pendientes")
    celda(hg, 1, 1, "Guías pendientes por cobrar").font = _TITULO
    celda(hg, 2, 1, f"{negocio} · corte al {fecha_corta(r['hoy'])} · {_cuantos(len(guias), 'guía', 'guías')}"
          ).font = _NOTA
    _encabezado(hg, 4, COLUMNAS_GUIAS)
    hg.freeze_panes = hg.cell(row=5, column=1)
    f = 5
    for g in guias:
        for col, valor in enumerate([g["nombre"] or "Sin cliente", _fecha(g["fecha"]), g["guia"] or "",
                                     g["destino"] or "", g["destinatario"] or "", g["dias"], g.get("saldo", g["valor"])],
                                    start=1):
            c = celda(hg, f, col, valor)
            c.border = _BORDE
            if col == 2 and not isinstance(valor, str):
                c.number_format = "DD/MM/YYYY"
            elif col == 7:
                c.number_format = FMT_PESOS
        f += 1
    for col, valor in enumerate(["Total", None, None, None, None, None, sum(g.get("saldo", g["valor"]) for g in guias)],
                                start=1):
        c = celda(hg, f, col, valor)
        c.border = _BORDE
        c.font = _TOTAL
        if col == 7:
            c.number_format = FMT_PESOS
    _anchos(hg, ANCHOS_GUIAS)
    return _guardar(wb)
