"""Arranca y detiene el programa de contabilidad para las capturas (proceso aparte, puerto propio).

El proceso entra al grupo de la corrida (motor/procesos.py): si generar.py se interrumpe, Windows lo cierra.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

from . import procesos
from .datos_demo import carpeta_perfil
from .rutas import MOTOR, PROGRAMA, ErrorDelManual, python


class Programa:
    def __init__(self, datos: Path, puerto: int, trabajo: Path | None = None):
        self.datos = Path(datos)
        self.puerto = puerto
        self.trabajo = Path(trabajo) if trabajo else self.datos.parent
        self.url = f"http://127.0.0.1:{puerto}"
        self.proc: subprocess.Popen | None = None
        self.registro = self.trabajo / f"programa-{puerto}.log"

    def iniciar(self, limpio: bool = True) -> None:
        if _ocupado(self.puerto):
            raise ErrorDelManual(f"El puerto {self.puerto} ya está en uso: lo tiene {procesos.quien_usa(self.puerto)}. "
                                 "Ciérrelo o use otro puerto con la variable MANUAL_PUERTO_PROGRAMA.")
        if limpio:
            shutil.rmtree(self.datos, ignore_errors=True)
            if self.datos.exists():
                raise ErrorDelManual(f"No se pudo borrar la carpeta de datos de muestra «{self.datos}».")
        self.datos.mkdir(parents=True, exist_ok=True)
        self.trabajo.mkdir(parents=True, exist_ok=True)
        # La carpeta de la persona es una de muestra (Descargas, Documentos, Escritorio en la carpeta de la corrida):
        # las sugerencias de carpetas de Importar Excel y del escáner nunca muestran las de este computador.
        perfil = carpeta_perfil(self.trabajo)
        for sub in ("Descargas", "Documentos", "Escritorio"):
            (perfil / sub).mkdir(parents=True, exist_ok=True)
        entorno = dict(os.environ, CONTABILIDAD_DATOS=str(self.datos), PYTHONIOENCODING="utf-8",
                       USERPROFILE=str(perfil), HOMEDRIVE=perfil.drive, HOMEPATH=str(perfil)[len(perfil.drive):])
        salida = open(self.registro, "w", encoding="utf-8")
        # -B: el programa corre sin escribir cachés (.pyc) en app\; el manual no deja nada fuera de docs\manual
        self.proc = subprocess.Popen([python(), "-I", "-B", str(MOTOR / "servidor_programa.py"), str(self.datos),
                                      str(self.puerto), str(PROGRAMA)], stdout=salida, stderr=subprocess.STDOUT,
                                     env=entorno, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        salida.close()
        procesos.anotar(self.proc, "programa", self.puerto, self.trabajo)
        for _ in range(240):
            if self.proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(self.url + "/salud", timeout=2) as r:
                    if json.load(r).get("app") == "contabilidad":
                        return
            except Exception:
                time.sleep(0.25)
        detalle = self.registro.read_text(encoding="utf-8", errors="replace")[-2500:] if self.registro.exists() else ""
        self.detener()
        raise ErrorDelManual("El programa no arrancó para las capturas. Si otra persona está cambiando el programa, "
                             "espere unos minutos e intente de nuevo.\n" + detalle)

    def detener(self) -> None:
        if self.proc is None:
            return
        try:
            procesos.cerrar_arbol(self.proc.pid)
        except Exception:
            pass
        for _ in range(50):
            if self.proc.poll() is not None:
                break
            time.sleep(0.1)
        self.proc = None
        for _ in range(30):
            if not _ocupado(self.puerto):
                break
            time.sleep(0.1)


def _ocupado(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", puerto)) == 0
