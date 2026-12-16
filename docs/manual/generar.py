"""Genera el Manual de uso en PDF, con capturas reales del programa y datos inventados.

Desde la carpeta del programa (la que tiene runtime\\ y app\\):

    runtime\\python\\python.exe docs\\manual\\generar.py                      todo el manual -> docs\\Manual de uso.pdf
    runtime\\python\\python.exe docs\\manual\\generar.py --muestra            la muestra -> docs\\manual\\salida\\muestra.pdf
    runtime\\python\\python.exe docs\\manual\\generar.py --capitulo abrir-y-entrar   solo ese capítulo (o tema; se repite)
    runtime\\python\\python.exe docs\\manual\\generar.py --sin-capturas       usa las capturas ya hechas (capturas\\)
    runtime\\python\\python.exe docs\\manual\\generar.py --png                además, una imagen por página (salida\\paginas-…\\)
    runtime\\python\\python.exe docs\\manual\\generar.py --salida RUTA.pdf    otro nombre o lugar para el PDF

Las capturas se hacen con Edge sin ventana y con el programa corriendo en una carpeta de datos propia de la corrida
(salida\\_trabajo\\corrida-<n>), que se borra al terminar: nunca se usan los datos reales. Una sola corrida a la vez por
carpeta del manual (candado salida\\.corriendo); para trabajar en paralelo, ver LEEME.md, «Trabajar en paralelo».
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
import traceback
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
sys.dont_write_bytecode = True    # sin cachés .pyc en motor\ (el programa también corre con -B: ver motor/programa.py)

from motor import contenido as ct  # noqa: E402
from motor import imprimir, procesos  # noqa: E402
from motor.capturas import Capturador, capturas_viejas, revisar_guardadas  # noqa: E402
from motor.cdp import Navegador  # noqa: E402
from motor.componer import Compositor, paginar_e_imprimir  # noqa: E402
from motor.rutas import (DEVTOOLS_IMPRESION, PDF_MANUAL, PDF_MUESTRA, SALIDA, TRABAJO, TRABAJO_BASE,  # noqa: E402
                         ErrorDelManual, revisar_programa)

AUTOR = "EU Logística del Sur"


def main(argv: list[str] | None = None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="Genera el Manual de uso (PDF).")
    p.add_argument("--muestra", action="store_true", help="solo la muestra de manual.toml (salida/muestra.pdf)")
    p.add_argument("--capitulo", action="append", default=[], metavar="CLAVE",
                   help="solo ese capítulo o tema (se puede repetir); sin la página de contenido")
    p.add_argument("--sin-capturas", action="store_true", help="no captura: usa las de capturas/")
    p.add_argument("--png", action="store_true", help="además, una imagen PNG por página")
    p.add_argument("--salida", type=Path, help="ruta del PDF")
    a = p.parse_args(argv)

    inicio = time.time()
    avisos: list[str] = []
    candado = False
    try:
        revisar_programa()
        manual = ct.cargar()
        completo = manual
        if a.muestra:
            manual = manual.de_muestra()
        if a.capitulo:
            manual = manual.filtrar(a.capitulo)
        destino = a.salida or (PDF_MUESTRA if a.muestra else PDF_MANUAL)
        if a.salida is None and a.capitulo and not a.muestra:
            destino = SALIDA / ("manual-" + "-".join(a.capitulo) + ".pdf")
        temas = manual.temas()
        print(f"Manual: {len(temas)} temas, {len(manual.figuras)} figuras.")

        # Desde aquí se tocan carpetas y procesos: una corrida a la vez
        limpiado = procesos.tomar_candado()
        candado = True
        for x in limpiado:
            print(f"Se cerró {x}, que dejó abierto una corrida anterior interrumpida.")
        TRABAJO.mkdir(parents=True, exist_ok=True)

        if a.sin_capturas:
            faltan = revisar_guardadas(manual)
            if faltan:
                raise ErrorDelManual("Faltan capturas de: " + ", ".join(faltan) + ". Genere sin --sin-capturas.")
            viejas = capturas_viejas(manual)
            if viejas:
                avisos.append("Estas capturas son de otra versión de las pantallas del programa (cambiaron sus plantillas, "
                              "su hoja de estilo o su JavaScript): " + ", ".join(viejas) + ". Genere sin "
                              "--sin-capturas para hacerlas otra vez.")
        else:
            print("Capturas del programa (con datos inventados):")
            todas = {f.id for f in completo.figuras.values() if f.capturable}
            Capturador(manual, avisos).correr(list(manual.figuras.values()), todas=todas)

        print("Armando las páginas…")
        nombre = destino.stem.replace(" ", "-").lower()
        compositor = Compositor(manual)
        html = compositor.armar(nombre, indice=not a.capitulo)
        avisos.extend(compositor.avisos)
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_name(destino.stem + ".tmp.pdf")    # el PDF anterior solo se cambia si este sale bien
        try:
            nav = Navegador(DEVTOOLS_IMPRESION, TRABAJO / "perfil-impresion", 1100, 900, 1, trabajo=TRABAJO)
            try:
                revision = paginar_e_imprimir(nav, html, temporal)
            finally:
                nav.cerrar()
            imprimir.corregir_marcadores(temporal, revision.get("encabezados", []))   # el espacio del corte de un título
            imprimir.poner_metadatos(temporal, {
                "Title": f"{manual.titulo} · {manual.producto}", "Author": AUTOR,
                "Subject": f"{manual.producto} · {manual.negocio}" if manual.negocio else manual.producto,
                "Creator": f"{manual.titulo} · Contabilidad"})
            informe = imprimir.revisar_pdf(temporal, manual.titulo, revision["paginas"], con_indice=not a.capitulo)
            falla = imprimir.revisar_marcadores(revision.get("encabezados", []), imprimir.leer_marcadores(temporal))
            if falla:                  # el PDF sirve igual, pero su panel de marcadores no queda como el índice
                avisos.append(falla[0].upper() + falla[1:] + ".")
            datos = imprimir.leer_metadatos(temporal)
            if datos.get("Author") != AUTOR:
                informe["problemas"].append(f"el autor del PDF quedó «{datos.get('Author', '')}»")
            if informe["problemas"]:
                raise ErrorDelManual("El PDF no quedó bien: " + "; ".join(informe["problemas"]) + ".")
            temporal.replace(destino)
        finally:
            temporal.unlink(missing_ok=True)
        print(f"Listo: {destino} ({revision['paginas']} páginas, {informe['bytes'] / 1e6:.1f} MB, "
              f"{informe['enlaces_internos']} enlaces internos, {informe['marcadores']} marcadores).")
        for d in revision["detalle"]:
            if d["libre"] is not None:
                print(f"  página {d['n']:>2}  {d['flujo']:<28} libre abajo: {d['libre']:5.1f} mm")
        if a.png:
            carpeta = SALIDA / ("paginas-" + destino.stem.replace(" ", "-").lower())   # siempre en salida\\
            pngs = imprimir.a_png(destino, carpeta)
            print(f"Imágenes de las páginas: {carpeta} ({len(pngs)})")
        for aviso in avisos:
            print("Aviso:", aviso)
        print(f"Tiempo: {time.time() - inicio:.0f} s")
        return 0
    except ErrorDelManual as e:
        print("\nNo se pudo generar el manual.\n" + str(e), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nSe interrumpió la corrida. El programa y Edge de esta corrida se cerraron.", file=sys.stderr)
        return 130
    except Exception:  # noqa: BLE001 — cualquier otra falla es del Taller, no del contenido
        error = SALIDA / "error.txt"
        try:
            SALIDA.mkdir(parents=True, exist_ok=True)
            error.write_text(traceback.format_exc(), encoding="utf-8")
            donde = f" El detalle quedó en {error}."
        except OSError:
            donde = ""
        print("\nNo se pudo generar el manual: error interno del Taller (no es un error del contenido)." + donde
              + " Avise a quien mantiene el Taller.", file=sys.stderr)
        return 2
    finally:
        if candado:
            shutil.rmtree(TRABAJO, ignore_errors=True)        # solo la carpeta de esta corrida
            try:
                TRABAJO_BASE.rmdir()                          # y _trabajo, si quedó vacía
            except OSError:
                pass
            procesos.soltar_candado()


if __name__ == "__main__":
    raise SystemExit(main())
