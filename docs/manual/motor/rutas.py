"""Rutas del taller del manual, todas relativas a la carpeta del manual (docs/manual).

En la entrega esta carpeta pasa a <raíz>/programa/docs/manual: nada aquí depende de dónde esté el programa. Si la
carpeta del manual es una copia que no está dentro del programa, la variable MANUAL_PROGRAMA dice dónde está el
programa (la carpeta que tiene app\\ y runtime\\).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

MANUAL = Path(__file__).resolve().parent.parent          # docs/manual
# Carpeta del programa (la que tiene app/ y runtime/): la de MANUAL_PROGRAMA o dos carpetas arriba del manual
PROGRAMA = (Path(os.environ["MANUAL_PROGRAMA"]).resolve() if os.environ.get("MANUAL_PROGRAMA")
            else MANUAL.parent.parent)
MOTOR = MANUAL / "motor"
ESTILO = MANUAL / "estilo"
PLANTILLAS = ESTILO / "plantillas"
RECURSOS = ESTILO / "recursos"
CONTENIDO = MANUAL / "contenido"
CAPTURAS = MANUAL / "capturas"
SALIDA = MANUAL / "salida"
# Datos de muestra, capturas nuevas y perfiles de Edge de una corrida: cada corrida usa su propia carpeta
# (corrida-<PID>) dentro de TRABAJO_BASE y la borra al terminar. MANUAL_TRABAJO pone TRABAJO_BASE en otro lugar (por
# ejemplo, una carpeta temporal fuera de la carpeta del programa).
TRABAJO_BASE = Path(os.environ["MANUAL_TRABAJO"]) if os.environ.get("MANUAL_TRABAJO") else SALIDA / "_trabajo"
TRABAJO = TRABAJO_BASE / f"corrida-{os.getpid()}"
PDF_MANUAL = MANUAL.parent / "Manual de uso.pdf"         # docs/Manual de uso.pdf
PDF_MUESTRA = SALIDA / "muestra.pdf"

EDGE_CANDIDATOS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)

# Puertos del taller (fijos para no chocar con otros servidores de la oficina o de las pruebas). El HTML del manual se
# abre como archivo y lleva las letras adentro, así que no hace falta otro servidor.
PUERTO_PROGRAMA = int(os.environ.get("MANUAL_PUERTO_PROGRAMA", "8811"))
DEVTOOLS_CAPTURAS = int(os.environ.get("MANUAL_DEVTOOLS_CAPTURAS", "9511"))
DEVTOOLS_IMPRESION = int(os.environ.get("MANUAL_DEVTOOLS_IMPRESION", "9512"))
# El instalador de las figuras del instalador (LEEME, 4.7): por defecto, el del programa más 100 (8911)
PUERTO_INSTALADOR = int(os.environ.get("MANUAL_PUERTO_INSTALADOR", str(PUERTO_PROGRAMA + 100)))


class ErrorDelManual(Exception):
    """Error con un mensaje para la persona que genera el manual (sin rastro de Python)."""


def edge() -> str:
    for ruta in EDGE_CANDIDATOS:
        if os.path.isfile(ruta):
            return ruta
    raise ErrorDelManual("No se encontró Microsoft Edge en este computador; hace falta para las capturas y el PDF.")


def revisar_programa() -> None:
    if not (PROGRAMA / "app" / "main.py").is_file():
        raise ErrorDelManual(f"No se encontró el programa en «{PROGRAMA}» (falta app\\main.py). La carpeta del manual "
                             "debe estar en <programa>\\docs\\manual, o la variable MANUAL_PROGRAMA debe decir dónde "
                             "está el programa.")


def python() -> str:
    """El Python con que se corre generar.py (el portátil del programa)."""
    return sys.executable
