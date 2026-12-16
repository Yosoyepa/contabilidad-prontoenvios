"""Prueba del Taller (no del contenido). En una copia de esta carpeta:

1. genera cada capítulo solo (--capitulo), también los de un solo tema;
2. genera el manual completo con la forma del PLAN de la ronda 2 (3 partes, 18 capítulos, unas 91 secciones): a los
   capítulos que tienen menos secciones que esa forma les agrega secciones de relleno al final (en la copia), y crea
   los que falten. El contenido ocupa 4 o 5 páginas y la portadilla de la parte 2 lista 8 capítulos. Lo hace tres
   veces, con más o menos secciones de relleno, para que el final del contenido (los capítulos de un solo tema de la
   parte 3) caiga en distintos lugares de la página.

Usa las capturas guardadas (--sin-capturas): genere antes la muestra. Desde la carpeta del programa:

    runtime\\python\\python.exe docs\\manual\\probar_taller.py [--carpeta CARPETA] [--dejar]

La copia va en una carpeta temporal (o en CARPETA, que no debe existir) y se borra al terminar, salvo con --dejar.
Usa los puertos de generar.py (variables MANUAL_…: ver LEEME.md). Termina con «Prueba superada» o con lo que falló.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
sys.dont_write_bytecode = True

from motor.rutas import PROGRAMA  # noqa: E402

# La forma del PLAN (3.2) en la ronda 2: capítulo -> (parte, secciones). Los capítulos 3, 5 y 11 tienen secciones
# nuevas por escribir (PLAN, 6.3): 12 + 5, 6 + 2 y 3 + 3.
FORMA = {1: ("dia-a-dia", 6), 2: ("dia-a-dia", 4), 3: ("dia-a-dia", 17), 4: ("dia-a-dia", 4), 5: ("dia-a-dia", 8),
         6: ("dia-a-dia", 6), 7: ("administracion", 3), 8: ("administracion", 5), 9: ("administracion", 5),
         10: ("administracion", 4), 11: ("administracion", 6), 12: ("administracion", 5),
         13: ("administracion", 8), 14: ("administracion", 4), 15: ("consulta", 2), 16: ("consulta", 1),
         17: ("consulta", 1), 18: ("consulta", 1)}
VARIANTES = (0, 5, 9)          # secciones de más en el primer capítulo que recibe relleno


def capitulos(contenido: Path) -> dict[int, tuple[str, Path, int]]:
    """orden -> (clave, archivo, cuántas secciones tiene) de los capítulos que ya existen."""
    hay = {}
    for archivo in sorted(contenido.glob("*.toml")):
        if archivo.name != "manual.toml" and "-relleno-" not in archivo.name:
            with open(archivo, "rb") as f:
                datos = tomllib.load(f)
            hay[datos["orden"]] = (datos["clave"], archivo, len(datos.get("tema", [])))
    return hay


def _secciones(orden: int, desde: int, hasta: int, titulo_unico: str | None, admin: bool) -> list[str]:
    texto = []
    for i in range(desde, hasta + 1):
        texto += ["", "[[tema]]", f'id = "relleno-{orden}-{i}"',
                  f'titulo = "{titulo_unico or f"Sección de relleno {orden}.{i}"}"', 'para_que = "Texto de relleno."']
        if admin:
            texto.append("solo_administradora = true")
        texto += ["", "[[tema.bloque]]", 'texto = "Texto de relleno para la prueba del Taller."']
    return texto


def rellenar(contenido: Path, hay: dict[int, tuple[str, Path, int]], originales: dict[Path, str], extra: int) -> None:
    """Deja la copia con la forma de FORMA: secciones de relleno al final de los capítulos que tienen menos (desde su
    texto original) y capítulos de relleno para los que faltan. `extra` va al primero que recibe relleno."""
    for viejo in contenido.glob("9*-relleno-*.toml"):
        viejo.unlink()
    for archivo, texto in originales.items():
        archivo.write_text(texto, encoding="utf-8", newline="\n")
    primero = True
    for orden, (parte, secciones) in FORMA.items():
        admin = parte == "administracion"
        tiene = hay[orden][2] if orden in hay else 0
        if secciones <= tiene or secciones < 2:
            if orden not in hay and secciones == 1:      # un capítulo de un solo tema que falta
                titulo = f"Capítulo de relleno {orden}, con un título de largo normal"
                (contenido / f"9{orden:02d}-relleno-{orden}.toml").write_text("\n".join(
                    [f'clave = "relleno-{orden}"', f'parte = "{parte}"', f'titulo = "{titulo}"', f"orden = {orden}",
                     'quien = "El cajero y la administradora"', f'resumen = "Qué se aprende en el capítulo {orden}."']
                    + _secciones(orden, 1, 1, titulo, admin)) + "\n", encoding="utf-8", newline="\n")
            continue
        if primero:
            secciones += extra
            primero = False
        if orden in hay:
            archivo = hay[orden][1]
            archivo.write_text(originales[archivo].rstrip("\n") + "\n"
                               + "\n".join(_secciones(orden, tiene + 1, secciones, None, admin)) + "\n",
                               encoding="utf-8", newline="\n")
        else:
            titulo = f"Capítulo de relleno {orden}, con un título de largo normal"
            texto = [f'clave = "relleno-{orden}"', f'parte = "{parte}"', f'titulo = "{titulo}"', f"orden = {orden}",
                     f'quien = "{"La administradora" if admin else "El cajero y la administradora"}"',
                     f'resumen = "Qué se aprende en el capítulo {orden}, en un renglón."']
            (contenido / f"9{orden:02d}-relleno-{orden}.toml").write_text(
                "\n".join(texto + _secciones(orden, 1, secciones, None, admin)) + "\n", encoding="utf-8", newline="\n")


def generar(copia: Path, entorno: dict, *opciones: str) -> tuple[bool, str]:
    r = subprocess.run([sys.executable, "-I", "-B", str(copia / "generar.py"), "--sin-capturas", *opciones],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=entorno, timeout=900)
    salida = r.stdout + r.stderr
    bien = r.returncode == 0 and "marcadores del PDF" not in salida and "faltan marcadores" not in salida
    return bien, salida


def resumen(salida: str) -> str:
    m = re.search(r"\((\d+) páginas", salida)
    contenido = len(re.findall(r"^\s+página\s+\d+\s+contenido\s", salida, re.M))
    falla = salida.split("No se pudo generar el manual.", 1)
    if len(falla) > 1:
        return "falló: " + " ".join(falla[1].split())[:400]
    return f"{m.group(1) if m else '?'} páginas" + (f", contenido de {contenido}" if contenido else "")


def main() -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="Prueba del Taller del manual en una copia de esta carpeta.")
    p.add_argument("--carpeta", type=Path, help="dónde hacer la copia (no debe existir)")
    p.add_argument("--dejar", action="store_true", help="no borrar la copia al terminar")
    a = p.parse_args()
    if not any((AQUI / "capturas").glob("*.png")):
        print("No hay capturas en capturas\\: genere antes la muestra (generar.py --muestra).")
        return 1
    if a.carpeta:
        base = a.carpeta.resolve()
        if base.exists() or AQUI in base.parents:
            print("La carpeta de la prueba no debe existir ni estar dentro de docs\\manual.")
            return 1
    else:
        base = Path(tempfile.mkdtemp(prefix="prueba-taller-"))
    copia = base / "manual"
    shutil.copytree(AQUI, copia, ignore=shutil.ignore_patterns("salida", "__pycache__"))
    entorno = dict(os.environ, MANUAL_PROGRAMA=str(PROGRAMA))
    fallas = 0
    try:
        hay = capitulos(copia / "contenido")
        originales = {archivo: archivo.read_text(encoding="utf-8") for _, archivo, _ in hay.values()}
        for clave in [c for o, (c, _, _) in sorted(hay.items())]:
            bien, salida = generar(copia, entorno, "--capitulo", clave, "--salida",
                                   str(copia / "salida" / f"capitulo-{clave}.pdf"))
            fallas += not bien
            print(f"{'bien ' if bien else 'FALLA'}  --capitulo {clave}: {resumen(salida)}")
        for extra in VARIANTES:
            rellenar(copia / "contenido", hay, originales, extra)
            bien, salida = generar(copia, entorno, "--salida", str(copia / "salida" / "completo.pdf"))
            fallas += not bien
            print(f"{'bien ' if bien else 'FALLA'}  manual con la forma del PLAN (+{extra} secciones): {resumen(salida)}")
    finally:
        if a.dejar:
            print(f"La copia quedó en {copia}")
        else:
            shutil.rmtree(base, ignore_errors=True)
    print("Prueba superada." if not fallas else f"Fallaron {fallas} pruebas.")
    return 0 if not fallas else 1


if __name__ == "__main__":
    raise SystemExit(main())
