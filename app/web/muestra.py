"""Paginas de muestra para Base visual: todos los componentes en una pagina (/muestra) y un documento impreso de
ejemplo (/imprimir/muestra), con las plantillas muestra.html e imprimir_muestra.html (docs/INTERFAZ.md, seccion 26).

- /muestra: solo la administradora (el cajero va a la caja). Recibe el contrato de render().
- /imprimir/muestra: cualquier sesion. Recibe el contrato, con `negocio` completo (nombre, nit, direccion, telefono,
  ciudad, correo, responsable, pie_documentos; texto vacio si falta).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import comun
from .deps import usuario_actual

router = APIRouter(dependencies=[Depends(usuario_actual)])


@router.get("/muestra", response_class=HTMLResponse)
def pagina_muestra(request: Request, usuario: dict = Depends(usuario_actual)):
    if usuario.get("rol") != "admin":
        return RedirectResponse("/caja", status_code=303)
    return comun.render(request, "muestra.html", "muestra", comun.titulo_de("muestra"))


@router.get("/imprimir/muestra", response_class=HTMLResponse)
def imprimir_muestra(request: Request):
    return comun.render(request, "imprimir_muestra.html", "imprimir_muestra", comun.titulo_de("imprimir_muestra"))
