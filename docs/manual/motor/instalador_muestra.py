"""El instalador de Contabilidad en las figuras del manual (instalar el computador principal y las cajas; LEEME, 4.7).

Una figura con `programa = "instalador"` abre su propio instalador (_correr_instalador.py) con las variables de prueba
de docs\\INSTALADOR.md: todo lo que instala, sus accesos directos, su registro y su permiso simulado quedan en
TRABAJO\\instalador (se borra al terminar cada figura); nada toca el Escritorio, el menú Inicio ni el Firewall de este
computador, y la entrada de prueba que deja en HKCU\\Software\\ContabilidadEU-pruebas se borra al cerrarlo.

El computador de muestra (`equipo`): CONTABILIDAD-1 (192.168.1.20), el principal, o CONTABILIDAD-2 (192.168.1.21),
una caja. La red (`red`): con «con-principal», el principal de muestra responde en 192.168.1.20:8765 (es el programa
de la corrida, que en /salud dice CONTABILIDAD-1); con «sin-principal», no responde nadie. Nada sale a la red de
verdad. El permiso de Windows (`permiso`): lo que contesta la persona (si, no, error). Las carpetas se ven como en el
computador de Marta Ruiz (C:\\Users\\marta\\AppData\\Local\\Programs\\Contabilidad).

La ventana del instalador mide 760 x 600 con su barra de título: la captura usa 760 x 560 (lo de adentro), salvo que
la figura diga otra `ventana`.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
import winreg
from pathlib import Path

from . import procesos
from .rutas import PROGRAMA, ErrorDelManual, python

VENTANA = (760, 560)
EQUIPOS = {"principal": ("CONTABILIDAD-1", "192.168.1.20"), "caja": ("CONTABILIDAD-2", "192.168.1.21")}
PRINCIPAL = ("192.168.1.20", 8765)          # donde las cajas encuentran al principal de muestra
RED_DE_MUESTRA = {"nombre": "Prontoenvios", "categoria": "Public", "interfaz": "Wi-Fi"}
PERFIL_DE_MUESTRA = r"C:\Users\marta"
RAIZ_PRUEBAS = r"Software\ContabilidadEU-pruebas"
SCRIPT = Path(__file__).resolve().parent / "_correr_instalador.py"


def reemplazos(prueba: Path) -> list[tuple[str, str]]:
    """Las carpetas de la prueba y cómo se ven en un computador de verdad (de la más larga a la más corta)."""
    local = PERFIL_DE_MUESTRA + r"\AppData\Local"
    pares = [(prueba / "Escritorio", PERFIL_DE_MUESTRA + r"\Desktop"),
             (prueba / "Menu Inicio", PERFIL_DE_MUESTRA + r"\AppData\Roaming\Microsoft\Windows\Start Menu\Programs"),
             (prueba / "Local", local), (prueba, local)]
    return [(str(a), b) for a, b in pares]


class InstaladorDeMuestra:
    """Abre y cierra el instalador de una figura. Uso: url = inst.abrir(fig); …; inst.cerrar()."""

    def __init__(self, trabajo: Path, puerto: int, puerto_programa: int):
        self.trabajo = Path(trabajo)
        self.puerto = puerto
        self.puerto_programa = puerto_programa
        self.proc: subprocess.Popen | None = None
        self.carpeta: Path | None = None
        self.senales: Path | None = None
        self.huellas: list[str] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.puerto}/"

    def abrir(self, fig) -> str:
        self.cerrar()
        if _ocupado(self.puerto):
            raise ErrorDelManual(f"El puerto {self.puerto} del instalador ya está en uso: lo tiene "
                                 f"{procesos.quien_usa(self.puerto)}. Use otro (variable MANUAL_PUERTO_INSTALADOR).")
        equipo, ip = EQUIPOS[fig.equipo]
        carpeta = self.trabajo / "instalador"          # una figura a la vez (lo copiado pasa de 260 letras: _borrar)
        _borrar(carpeta)
        prueba = carpeta / "computador"
        senales = carpeta / "senales"
        senales.mkdir(parents=True, exist_ok=True)
        prueba.mkdir(parents=True, exist_ok=True)
        # La red de la oficina como la ve Windows: pública hasta que el permiso la vuelve privada
        (prueba / "permiso.json").write_text(json.dumps(
            {"regla": False, "activa": False, "programa": "", "redes": [dict(RED_DE_MUESTRA)]}, ensure_ascii=False),
            encoding="utf-8")
        principales = ([{"ip": PRINCIPAL[0], "puerto": PRINCIPAL[1], "hacia": self.puerto_programa}]
                       if fig.red == "con-principal" else [])
        control = carpeta / "control.json"
        control.write_text(json.dumps({
            "equipo": equipo, "ip": ip, "senales": str(senales), "principales": principales, "pausar": fig.pausar,
            "fraccion": 0.4, "reemplazos": reemplazos(prueba)}, ensure_ascii=False, indent=1), encoding="utf-8")
        entorno = {k: v for k, v in os.environ.items() if not k.upper().startswith("CONTABILIDAD_")}
        entorno.update({
            "CONTABILIDAD_PRUEBA": str(prueba), "CONTABILIDAD_PRUEBA_PERMISO": fig.permiso,
            "CONTABILIDAD_RED_PRUEBA": f"{PRINCIPAL[0]}:{PRINCIPAL[1]}",
            "CONTABILIDAD_INSTALADOR_PUERTO": str(self.puerto), "CONTABILIDAD_INSTALADOR_OCULTO": "1",
            "PYTHONIOENCODING": "utf-8",
        })
        registro = open(carpeta / "salida.txt", "wb")
        try:
            self.proc = subprocess.Popen([python(), "-I", "-B", str(SCRIPT), str(PROGRAMA), str(control)],
                                         cwd=str(carpeta), env=entorno, stdout=registro, stderr=subprocess.STDOUT,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        finally:
            registro.close()
        procesos.anotar(self.proc, "Instalador", self.puerto, self.trabajo)
        self.carpeta, self.senales = carpeta, senales
        fin = time.time() + 40
        while time.time() < fin:
            if self.proc.poll() is not None:
                try:
                    dijo = (carpeta / "salida.txt").read_text(encoding="utf-8", errors="replace").strip()[-600:]
                except OSError:
                    dijo = ""
                raise ErrorDelManual(f"El instalador se cerró al abrir (figura «{fig.id}»). " +
                                     (f"Dijo: {dijo}" if dijo else "No dijo nada."))
            try:
                with urllib.request.urlopen(self.url, timeout=2) as r:
                    if r.status == 200:
                        huella = senales / "huella.txt"
                        if huella.is_file():
                            self.huellas.append(huella.read_text(encoding="ascii").strip())
                        return self.url
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.2)
        raise ErrorDelManual(f"El instalador no abrió su puerto {self.puerto} a tiempo (figura «{fig.id}»).")

    def en_pausa(self, nombre: str, espera: float = 90) -> None:
        """Espera a que el instalador llegue a la pausa («copia» o «permiso»)."""
        fin = time.time() + espera
        while not (self.senales / f"{nombre}.en-pausa").exists():
            if self.proc is None or self.proc.poll() is not None or time.time() > fin:
                raise ErrorDelManual(f"El instalador no llegó a la pausa «{nombre}». Revise las acciones de la figura "
                                     "(deben llevarlo hasta «Instalar»).")
            time.sleep(0.1)

    def cerrar(self) -> None:
        """Lo deja seguir si estaba en pausa, le pide salir como lo hace la ventana y, si no sale, lo cierra."""
        proc, self.proc = self.proc, None
        if proc is None:
            return
        if self.senales:
            for nombre in ("copia", "permiso"):
                (self.senales / f"{nombre}.seguir").write_text("1", encoding="ascii")
        if proc.poll() is None:
            try:
                with urllib.request.urlopen(self.url, timeout=3) as r:
                    m = re.search(r'name="clave" content="([^"]+)"', r.read().decode("utf-8", "replace"))
                if m:
                    pedido = urllib.request.Request(self.url + "api/salir", data=b"{}", method="POST", headers={
                        "X-Clave": m.group(1), "Content-Type": "application/json"})
                    urllib.request.urlopen(pedido, timeout=3).close()
            except (urllib.error.URLError, OSError):
                pass
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                procesos.cerrar_arbol(proc.pid)
        self._borrar_registro()
        if self.carpeta:
            _borrar(self.carpeta)
            self.carpeta = None

    def _borrar_registro(self) -> None:
        """La entrada de prueba que dejó el instalador (HKCU\\Software\\ContabilidadEU-pruebas\\<huella>)."""
        for huella in self.huellas:
            _borrar_clave(winreg.HKEY_CURRENT_USER, rf"{RAIZ_PRUEBAS}\{huella}")
        self.huellas = []


def _borrar(carpeta: Path) -> None:
    """Borra lo que instaló una figura: la copia del programa tiene rutas de más de 260 letras (\\\\?\\ las admite)."""
    ruta = str(Path(carpeta).resolve())
    if not ruta.startswith("\\\\?\\"):
        ruta = "\\\\?\\" + ruta
    for _ in range(3):
        if not os.path.exists(ruta):
            return
        shutil.rmtree(ruta, ignore_errors=True)
        time.sleep(0.3)


def _borrar_clave(raiz, ruta: str) -> None:
    try:
        with winreg.OpenKey(raiz, ruta, 0, winreg.KEY_READ | winreg.KEY_WRITE) as clave:
            while True:
                try:
                    hija = winreg.EnumKey(clave, 0)
                except OSError:
                    break
                _borrar_clave(raiz, rf"{ruta}\{hija}")
        winreg.DeleteKey(raiz, ruta)
    except OSError:
        pass


def _ocupado(puerto: int) -> bool:
    s = socket.socket()
    try:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", puerto)) == 0
    finally:
        s.close()


def nombres_de_este_computador() -> list[str]:
    """Lo que no puede aparecer en una figura del instalador: el nombre y las direcciones de este computador."""
    salida = [socket.gethostname()]
    try:
        salida += sorted({i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                          if not i[4][0].startswith("127.")})
    except OSError:
        pass
    return [s for s in salida if s]
