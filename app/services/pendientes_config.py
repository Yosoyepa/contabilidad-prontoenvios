"""Revisiones de Pendientes del área Configuración (F10, gastos fijos). Solo para la administradora.

- gastos_fijos: lo que vence en los próximos días («Energía: vence en 3 días») o ya está atrasado («Internet: atrasado
  4 días»), de este mes y del anterior, desde el inicio de uso.
- gastos_fijos_valor: un pago de los últimos 7 días que se aparta más de 20 % de lo habitual («Energía: se pagó 40 %
  más de lo habitual»).
Sin gastos fijos configurados no aparece nada. El enlace abre Gastos fijos en el mes del aviso con ese gasto fijo
señalado (?mes=AAAA-MM&gasto=id): un atraso del mes anterior se ve en su mes, no en el de hoy.
"""
from __future__ import annotations

from ..util import pesos
from . import gastos_fijos, pendientes

ENLACE = "/configuracion/gastos-fijos"


def _enlace(gid: int, fecha: str) -> str:
    return f"{ENLACE}?mes={fecha[:7]}&gasto={gid}"


def _cuando(estado: str, dias: int) -> str:
    if estado == "vencido":
        return f"atrasado {pendientes.cantidad(dias, 'día', 'días')}"
    if dias == 0:
        return "vence hoy"
    if dias == 1:
        return "vence mañana"
    return f"vence en {pendientes.cantidad(dias, 'día', 'días')}"


@pendientes.revision("gastos_fijos", roles=("admin",), orden=45)
def gastos_fijos_por_pagar(conn, ctx) -> list[dict]:
    salida = []
    for g in gastos_fijos.por_pagar(conn, ctx.hoy, desde=ctx.desde_uso):
        cuanto = f"; más o menos {pesos(g['valor_aprox'])}" if g["valor_aprox"] else ""
        if g["estado"] == "vencido":
            detalle = (f"Vencía el {pendientes.texto_dia(g['vence'], ctx.hoy)}{cuanto}. Si ya lo pagó, regístrelo como "
                       "gasto con su nombre o enlace el pago en Gastos fijos.")
        else:
            detalle = f"Vence el {pendientes.texto_dia(g['vence'], ctx.hoy)}{cuanto}."
        salida.append({"titulo": f"{g['nombre']}: {_cuando(g['estado'], g['dias'])}", "detalle": detalle,
                       "valor": g["valor_aprox"] or None, "enlace": _enlace(g["id"], g["vence"]),
                       "texto_enlace": "Ver gastos fijos",
                       "nivel": "alta" if g["estado"] == "vencido" else "media"})
    return salida


@pendientes.revision("gastos_fijos_valor", roles=("admin",), orden=95)
def gastos_fijos_valor_distinto(conn, ctx) -> list[dict]:
    salida = []
    for g in gastos_fijos.valores_distintos(conn, ctx.hoy):
        cuanto = "más" if g["distinto"] > 0 else "menos"
        p = g["pagado"]
        salida.append({
            "titulo": f"{g['nombre']}: se pagó {abs(g['distinto'])} % {cuanto} de lo habitual",
            "detalle": (f"Se pagaron {pesos(p['valor'])} el {pendientes.texto_dia(p['fecha'], ctx.hoy)}; lo habitual "
                        f"es {pesos(g['valor_aprox'])}. Revise el recibo."),
            "valor": p["valor"], "enlace": _enlace(g["id"], p["fecha"]), "texto_enlace": "Ver gastos fijos",
            "nivel": "baja"})
    return salida
