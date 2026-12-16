"""Excel del extracto de una cuenta (Bancos y Nequi, REN-04).

Lleva los mismos renglones que la pantalla, pero todos (la pantalla muestra solo los últimos LIMITE_FILAS):
saldo al empezar, un renglón por movimiento con su saldo y el saldo al final. Una cuenta sin saldo inicial no
lleva columna de saldo (no se conoce): solo lo que entró y salió, con su total. Arriba van la cuenta, el rango y las
notas que da la pantalla (lo anterior a la partida no cuenta para el saldo).
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Font

from ..util import fecha_corta, fecha_larga, hoy_local, sin_tildes
from .excel import (FMT_PESOS, _BORDE, _TITULO, _TOTAL, _anchos, _encabezado, _fecha, _guardar, celda,
                    titulo_de_hoja)

_NOTA = Font(color="4A6978")


def nombre_archivo(e: dict) -> str:
    """extracto_nequi_1_2026-12-01_2026-12-07.xlsx (solo letras sin tilde, números y guiones bajos)."""
    base = "".join(ch if ch.isalnum() else "_" for ch in sin_tildes(e["cuenta"]["nombre"] or "cuenta").lower())
    base = "_".join(p for p in base.split("_") if p)[:40] or "cuenta"
    return f"extracto_{base}_{e['desde']}_{e['hasta']}.xlsx"


def _texto(m: dict) -> str:
    """«Venta · Guía 2936955101165 · Ana Ruiz». Si el detalle ya empieza con el tipo («Entrega de efectivo al cierre
    de caja»), va solo el detalle, como en la pantalla (etiquetaFila de cuentas.js)."""
    tipo, detalle = m["etiqueta"] or "", m.get("detalle") or ""
    if not detalle:
        return tipo
    if not tipo or detalle.casefold() == tipo.casefold() or detalle.casefold().startswith(tipo.casefold() + " "):
        return detalle
    return f"{tipo} · {detalle}"


def extracto(e: dict, negocio: str) -> bytes:
    """e: lo que da services.cuentas.extracto(..., limite=0)."""
    cuenta = e["cuenta"]
    con_saldo = not e["sin_partida"]
    columnas = ["FECHA", "DETALLE", "ENTRADA", "SALIDA"] + (["SALDO"] if con_saldo else [])
    wb = Workbook()
    ws = wb.active
    ws.title = titulo_de_hoja(f"Extracto {cuenta['nombre']}", "Extracto")

    celda(ws, 1, 1, f"{cuenta['nombre']} · extracto del {fecha_corta(e['desde'])} al {fecha_corta(e['hasta'])}"
          ).font = _TITULO
    celda(ws, 2, 1, f"{negocio} · exportado el {fecha_corta(hoy_local())}").font = _NOTA
    fila = 3
    notas = []
    if e["sin_partida"]:
        notas.append("Cuenta sin saldo inicial: el saldo no se conoce; aquí va solo lo que entró y salió.")
    if e["antes_de_partida"]:
        n = e["n_antes_de_partida"]
        cuantos = "1 movimiento" if n == 1 else f"{n} movimientos"
        notas.append(f"Los movimientos anteriores al {fecha_larga(e['partida'])} no cuentan para el saldo "
                     f"({cuantos} en estas fechas no aparecen aquí).")
    for texto in notas:
        celda(ws, fila, 1, texto).font = _NOTA
        fila += 1
    fila += 1
    _encabezado(ws, fila, columnas)
    ws.freeze_panes = ws.cell(row=fila + 1, column=1)
    fila += 1

    def renglon(valores: list, negrita: bool = False) -> None:
        nonlocal fila
        for col, valor in enumerate(valores, start=1):
            c = celda(ws, fila, col, valor)
            c.border = _BORDE
            if col == 1 and valor is not None and not isinstance(valor, str):
                c.number_format = "DD/MM/YYYY"
            elif col >= 3:
                c.number_format = FMT_PESOS
            if negrita:
                c.font = _TOTAL
        fila += 1

    hay_saldo = e["saldo_inicial"] is not None
    if con_saldo and hay_saldo:
        rotulo = ("Saldo inicial" if e["partida"] and e["inicio"] == e["partida"] else "Saldo al empezar")
        renglon([_fecha(e["inicio"]), f"{rotulo} el {fecha_corta(e['inicio'])}", None, None, e["saldo_inicial"]],
                negrita=True)
    for m in e["filas"]:
        entra = m["efecto"] if m["efecto"] > 0 else None
        sale = -m["efecto"] if m["efecto"] < 0 else None
        renglon([_fecha(m["fecha"]), _texto(m), entra, sale] + ([m["saldo"]] if con_saldo else []))
    if con_saldo and hay_saldo:
        renglon([_fecha(e["hasta"]), f"Saldo al final del {fecha_corta(e['hasta'])}", e["entradas"], e["salidas"],
                 e["saldo_final"]], negrita=True)
    elif not con_saldo:
        renglon([None, "Total", e["entradas"], e["salidas"]], negrita=True)
    _anchos(ws, [13, 60, 16, 16, 16][:len(columnas)])
    return _guardar(wb)
