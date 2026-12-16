"""Arma la carpeta «Instalador de Contabilidad» que se lleva a cada computador (docs/INSTALADOR.md).

Uso:
    runtime\\python\\python.exe -I instalador\\construir.py "<carpeta de salida>"
La carpeta de salida se borra y se vuelve a hacer (solo si es nueva, está vacía o es un paquete anterior). Queda así:
    <salida>\\Instalar Contabilidad.cmd     la única puerta: abre el instalador sin consola y se cierra
    <salida>\\programa\\                    app, runtime, lanzador (el ícono), instalador (con version.json), run.py,
                                          config.ini de fábrica y docs\\Manual de uso.pdf
No lleva: datos, pruebas, documentos de desarrollo, __pycache__, Contabilidad.exe ni su compilador, requirements,
conftest.py, pytest.ini, README.md, la carpeta Scripts del runtime, ni las librerías que solo usan las pruebas (pytest y
las suyas: se calcula con importlib.metadata a partir de requirements.txt). Al final se prueba el paquete con su propio
Python: carga el programa y comprueba que pytest no está (sin escribir __pycache__).
"""
from __future__ import annotations

import base64
import datetime as dt
import importlib.metadata as metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from app import __version__  # noqa: E402
from app.config import CONFIG_POR_DEFECTO  # noqa: E402

SITIO = Path("runtime") / "python" / "Lib" / "site-packages"
NO_COPIAR = {"__pycache__", ".pytest_cache"}
INSTALADOR = ("__init__.py", "instalar.py", "motor.py", "sistema.py", "interfaz")
CMD_NOMBRE = "Instalar Contabilidad.cmd"

# Carpeta muy honda (H2): sin las rutas largas de Windows (casi nunca activadas), un programa no arranca ni abre un
# archivo cuya ruta pase de 259 caracteres. El instalador abre, desde «programa\», hasta unos 45 caracteres de ruta
# (el logo de la marca, la página, pythonw.exe): con la carpeta del paquete de más de LARGO_MAXIMO caracteres (con su
# barra final), el doble clic no haría nada. Entonces el .cmd lo dice en un cuadro de Windows y no sigue.
LARGO_MAXIMO = 200
AVISO_MUY_ADENTRO = ("El instalador está en una carpeta muy adentro y Windows no alcanza a abrirlo desde allí.\n\n"
                     "Copie la carpeta «Instalador de Contabilidad» al Escritorio o a la raíz de la memoria USB y ábrala "
                     "desde allí.")


def _codificado(script: str) -> str:
    """Un script de PowerShell para -EncodedCommand: así el .cmd queda en ASCII aunque el texto lleve tildes."""
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


_CUADRO = ("Add-Type -AssemblyName System.Windows.Forms\n"
           "[void][System.Windows.Forms.MessageBox]::Show('{texto}', 'Instalar Contabilidad', 'OK', 'Warning')\n")

# -B: el instalador no escribe nada en el paquete (puede estar en una memoria USB o en una carpeta compartida).
CMD = (
    "@echo off\r\n"
    "rem Instalador de Contabilidad: abre la ventana del instalador (sin consola) y se cierra.\r\n"
    "setlocal\r\n"
    'set "CARPETA=%~dp0"\r\n'
    "rem Desde una carpeta muy honda Windows no alcanza a abrir el programa: se dice en un cuadro.\r\n"
    f'if not "%CARPETA:~{LARGO_MAXIMO},1%"=="" goto muy_adentro\r\n'
    'start "" "%~dp0programa\\runtime\\python\\pythonw.exe" -I -B "%~dp0programa\\instalador\\instalar.py"\r\n'
    "exit /b 0\r\n"
    ":muy_adentro\r\n"
    'start "" "%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -NoProfile -NonInteractive '
    f"-WindowStyle Hidden -EncodedCommand {_codificado(_CUADRO.format(texto=AVISO_MUY_ADENTRO.replace(chr(39), chr(39) * 2)))}\r\n"
    "exit /b 1\r\n"
)


def _normalizar(nombre: str) -> str:
    return re.sub(r"[-_.]+", "-", nombre).lower()


def _necesaria(requisito: str) -> str | None:
    """El nombre de una dependencia que se instala siempre (no las de «extra») o None."""
    try:
        from packaging.requirements import Requirement   # está en el runtime de desarrollo (viene con pytest)

        r = Requirement(requisito)
        if r.marker is not None and not r.marker.evaluate({"extra": ""}):
            return None
        return _normalizar(r.name)
    except ImportError:
        nombre, _, marcador = requisito.partition(";")
        if "extra" in marcador:
            return None
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", nombre)
        return _normalizar(m.group(1)) if m else None


def distribuciones_de_pruebas(raiz: Path = RAIZ) -> dict[str, metadata.Distribution]:
    """Las librerías del runtime que el programa no necesita (las de pytest y pip): {nombre: distribución}."""
    sitio = raiz / SITIO
    todas = {_normalizar(d.metadata["Name"]): d for d in metadata.distributions(path=[str(sitio)])}
    pedidas = [linea.split("#", 1)[0].strip() for linea in (raiz / "requirements.txt").read_text(encoding="utf-8")
               .splitlines()]
    pila = [n for n in (_necesaria(p) for p in pedidas if p) if n]
    vistas: set[str] = set()
    while pila:
        nombre = pila.pop()
        if nombre in vistas:
            continue
        vistas.add(nombre)
        d = todas.get(nombre)
        if d is None:
            raise SystemExit(f"Falta en el runtime la librería «{nombre}» que pide requirements.txt.")
        pila += [n for n in (_necesaria(r) for r in (d.requires or [])) if n]
    return {n: d for n, d in todas.items() if n not in vistas}


def archivos_excluidos(raiz: Path = RAIZ) -> set[Path]:
    """Rutas (relativas a la raíz) de los archivos y carpetas de las librerías de pruebas."""
    sitio = raiz / SITIO
    fuera: set[Path] = set()
    for d in distribuciones_de_pruebas(raiz).values():
        for f in d.files or []:
            ruta = (sitio / str(f)).resolve()
            try:
                fuera.add(ruta.relative_to(raiz.resolve()))
            except ValueError:
                pass
        info = Path(str(d._path))  # la carpeta .dist-info
        fuera.add(info.resolve().relative_to(raiz.resolve()))
    return fuera


def _copiar_arbol(origen: Path, destino: Path, raiz: Path, excluidos: set[Path], saltar_carpetas=()) -> None:
    for carpeta, carpetas, archivos in os.walk(origen):
        actual = Path(carpeta)
        relativa_carpeta = actual.resolve().relative_to(raiz.resolve())
        carpetas[:] = sorted(c for c in carpetas if c not in NO_COPIAR
                             and (relativa_carpeta / c) not in excluidos
                             and (relativa_carpeta / c) not in saltar_carpetas)
        for a in sorted(archivos):
            if a.endswith((".pyc", ".pyo")) or (relativa_carpeta / a) in excluidos:
                continue
            final = destino / actual.relative_to(origen) / a
            final.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(actual / a, final)


def revisar_salida(salida: Path, raiz: Path = RAIZ) -> None:
    """La carpeta de salida se borra y se vuelve a hacer: solo se acepta una nueva, una vacía o un paquete anterior
    (nunca la del programa, una que la contenga ni una de sus carpetas). SystemExit si no sirve."""
    raiz, salida = Path(raiz).resolve(), Path(salida).resolve()
    if salida == raiz or salida in raiz.parents or (raiz in salida.parents and salida.relative_to(raiz).parts[0].lower()
                                                     in ("app", "runtime", "datos", "instalador", "lanzador", "docs",
                                                         "tests")):
        raise SystemExit("La carpeta de salida no puede ser la del programa, una que la contenga ni una de sus carpetas.")
    if salida.exists():
        if not salida.is_dir():
            raise SystemExit(f"«{salida}» es un archivo: elija una carpeta.")
        sobra = sorted({p.name for p in salida.iterdir()} - {CMD_NOMBRE, "programa"})
        if sobra:
            raise SystemExit(f"La carpeta «{salida}» ya tiene otras cosas ({', '.join(sobra[:3])}): elija una carpeta "
                             "nueva o vacía.")


def construir(salida: Path, raiz: Path = RAIZ, verificar: bool = True) -> Path:
    salida = Path(salida).resolve()
    revisar_salida(salida, raiz)
    if salida.exists():
        shutil.rmtree(salida)
    programa = salida / "programa"
    programa.mkdir(parents=True)
    excluidos = archivos_excluidos(raiz)
    print(f"Librerías que no van (solo pruebas): {', '.join(sorted(distribuciones_de_pruebas(raiz)))}")

    _copiar_arbol(raiz / "app", programa / "app", raiz, excluidos)
    _copiar_arbol(raiz / "runtime", programa / "runtime", raiz, excluidos,
                  saltar_carpetas={Path("runtime") / "python" / "Scripts"})
    (programa / "lanzador").mkdir()
    shutil.copy2(raiz / "lanzador" / "contabilidad.ico", programa / "lanzador" / "contabilidad.ico")
    for nombre in INSTALADOR:
        origen = raiz / "instalador" / nombre
        if origen.is_dir():
            _copiar_arbol(origen, programa / "instalador" / nombre, raiz, excluidos)
        else:
            (programa / "instalador").mkdir(exist_ok=True)
            shutil.copy2(origen, programa / "instalador" / nombre)
    shutil.copy2(raiz / "run.py", programa / "run.py")
    (programa / "config.ini").write_text(CONFIG_POR_DEFECTO, encoding="utf-8")
    (programa / "docs").mkdir()
    shutil.copy2(raiz / "docs" / "Manual de uso.pdf", programa / "docs" / "Manual de uso.pdf")
    ahora = dt.datetime.now()
    (programa / "instalador" / "version.json").write_text(json.dumps(
        {"version": __version__, "fecha": ahora.strftime("%Y-%m-%d"), "construido": ahora.isoformat(timespec="seconds")},
        ensure_ascii=False, indent=2), encoding="utf-8")
    (salida / CMD_NOMBRE).write_bytes(CMD.encode("ascii"))
    if verificar:
        verificar_paquete(salida)
    total = sum(f.stat().st_size for f in salida.rglob("*") if f.is_file())
    cuantos = sum(1 for f in salida.rglob("*") if f.is_file())
    print(f"Paquete listo: {salida} ({cuantos} archivos, {total / 1048576:.1f} MB, versión {__version__})")
    return salida


def verificar_paquete(salida: Path) -> None:
    """Con el Python del paquete (sin escribir __pycache__): carga el programa con una carpeta de datos temporal,
    carga el instalador y comprueba que pytest no está."""
    programa = salida / "programa"
    python = programa / "runtime" / "python" / "python.exe"
    with tempfile.TemporaryDirectory() as tmp:
        codigo = (
            "import sys, importlib.util; sys.path.insert(0, sys.argv[1]);"
            "from app.config import Settings; from app.main import create_app; import uvicorn;"
            "import instalador.instalar, instalador.motor;"
            "create_app(Settings(data_dir=__import__('pathlib').Path(sys.argv[2])));"
            "assert importlib.util.find_spec('pytest') is None, 'pytest quedó en el paquete';"
            "assert importlib.util.find_spec('httpx') is None, 'httpx quedó en el paquete';"
            "print('ok')"
        )
        r = subprocess.run([str(python), "-I", "-B", "-c", codigo, str(programa), tmp], capture_output=True,
                           text=True, timeout=180, cwd=tmp)
    if r.returncode != 0 or "ok" not in r.stdout:
        raise SystemExit(f"El paquete no quedó bien:\n{r.stdout}\n{r.stderr}")
    restos = [p for p in salida.rglob("__pycache__")]
    if restos:
        raise SystemExit(f"Quedaron carpetas __pycache__ en el paquete: {restos[:3]}")


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    construir(Path(argv[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
