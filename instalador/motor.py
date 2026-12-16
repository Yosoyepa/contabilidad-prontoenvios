"""Instalar, actualizar, cambiar opciones y desinstalar Contabilidad (docs/INSTALADOR.md).

Sin interfaz: lo usan la ventana del instalador (instalar.py) y las pruebas. Cada operación avisa su avance con
`avance(etapa, texto, hecho=0, total=0)`; la etapa «permiso» quiere decir que Windows está por pedir su permiso.

Instalar, actualizar y reparar son la misma operación:
  1. Copia el programa del paquete a una carpeta nueva junto a la de destino («Contabilidad.nuevo»), con avance real.
     Lee y escribe con rutas largas de Windows (\\\\?\\): el paquete puede estar en una carpeta muy adentro.
  2. Cambia las piezas del programa (ELEMENTOS) por las nuevas; las de antes pasan a «Contabilidad.anterior» hasta el
     final y, si algo falla, vuelven a su lugar. `datos\\` y `config.ini` nunca se tocan (en una instalación nueva,
     config.ini es el de fábrica con las opciones elegidas).
  3. Accesos directos, entrada de Windows y, en el computador principal con cajas, el permiso de Windows. Solo con el
     permiso listo el programa atiende a la red (config.ini: host = 0.0.0.0); sin él sigue en 127.0.0.1, así Windows
     no muestra su aviso del Firewall al abrir el programa.
Desinstalar conserva siempre `datos\\`.

Si algo falla, ErrorDeInstalacion trae el mensaje para la persona (qué pasó y qué hacer; el detalle técnico va al
registro) y `estado`: cómo quedó el computador («nada», «como_estaba» o «parcial»).
"""
from __future__ import annotations

import errno
import json
import logging
import os
import shutil
import stat
import time
from pathlib import Path
from typing import Callable

from app.config import ErrorDeConfiguracion, Settings, cargar_settings, escribir_valores, normalizar_principal

from . import sistema

log = logging.getLogger("contabilidad.instalador")

# Lo que trae el paquete y se reemplaza al actualizar. Lo demás de la carpeta instalada (datos, config.ini y lo que la
# persona haya puesto) no se toca.
ELEMENTOS = ("app", "runtime", "lanzador", "instalador", "docs", "run.py")
CONFIG = "config.ini"
NO_COPIAR = {"__pycache__", ".pytest_cache"}

TEXTO_PERMISO = "Windows le pedirá permiso para dejar entrar a las cajas de la oficina. Haga clic en Sí."
TEXTO_QUITAR_PERMISO = "Windows le pedirá permiso para quitar la entrada de las cajas. Haga clic en Sí."

Avance = Callable[..., None]

# Cómo quedó el computador cuando algo falla
NADA = "nada"                   # no se cambió nada (o lo poco que se hizo ya se quitó)
COMO_ESTABA = "como_estaba"     # se alcanzó a cambiar algo, pero se deshizo: el programa quedó como estaba
PARCIAL = "parcial"             # algo quedó hecho: hay que volver a intentarlo para terminar


class ErrorDeInstalacion(Exception):
    """No se pudo terminar. El mensaje ya está redactado para la persona; `estado` dice cómo quedó el computador
    (NADA, COMO_ESTABA o PARCIAL)."""

    def __init__(self, mensaje: str, estado: str = NADA):
        super().__init__(mensaje)
        self.estado = estado


def _sin_avance(*_args, **_kwargs) -> None:
    pass


# ---------------------------------------------------------------------------------------------------------------------
# Rutas largas y fallas al copiar
# ---------------------------------------------------------------------------------------------------------------------
largo = sistema.largo
sin_prefijo = sistema.sin_prefijo

# Códigos de Windows (winerror) y del sistema (errno) de lo que puede fallar al copiar el programa
_PERMISO = {5, 1224}                                # acceso denegado; archivo abierto como sección (antivirus)
_EN_USO = {32, 33}                                  # archivo en uso; parte del archivo bloqueada
_ESPACIO = {39, 112}                                # disco lleno
_RUTA_LARGA = {206}                                 # nombre o ruta demasiado largos
_NO_ESTA = {2, 3}                                   # no se encuentra el archivo o la carpeta
_SIN_MEDIO = {15, 21, 23, 55, 59, 64, 483, 1006, 1117, 1167}   # unidad retirada o no lista, red caída, error de E/S

RUTA_LARGA = ("El instalador está en una carpeta muy adentro y Windows no alcanza a leer todos sus archivos. Copie la "
              "carpeta «Instalador de Contabilidad» al Escritorio o a la raíz de la memoria y ábrala desde allí.")
EN_USO = ("Un archivo estaba en uso; puede ser el antivirus revisándolo. Espere un momento y vuelva a intentarlo; si "
          "sigue igual, reinicie el computador.")
EN_USO_PROGRAMA = ("Un archivo del programa estaba en uso; puede ser el antivirus revisándolo. Espere un momento y "
                   "vuelva a intentarlo; si sigue igual, reinicie el computador.")
PROPIO_PRINCIPAL = ("Ese computador principal es este mismo computador: una caja trabaja con la contabilidad de otro. "
                    "Elija el computador principal de la oficina.")


def explicar_error(e: OSError, carpeta_origen: Path, destino: Path) -> str:
    """Qué pasó al copiar o poner el programa en su carpeta, y qué hacer (para la persona; el detalle técnico queda
    en el registro del instalador)."""
    codigo = getattr(e, "winerror", None)
    archivo = sin_prefijo(e.filename)
    origen_txt = sin_prefijo(largo(carpeta_origen)).lower().rstrip("\\") + "\\"
    del_paquete = archivo.lower().startswith(origen_txt)
    carpeta = Path(destino).parent
    if codigo in _ESPACIO or e.errno == errno.ENOSPC:
        return f"No hay espacio suficiente en el disco para instalar en «{carpeta}». Libere espacio y vuelva a intentarlo."
    if codigo in _RUTA_LARGA or ((codigo in _NO_ESTA or isinstance(e, FileNotFoundError)) and len(archivo) >= 260):
        return RUTA_LARGA
    if codigo in _EN_USO:
        return EN_USO
    if codigo in _SIN_MEDIO:
        return (f"No se pudo leer el instalador en «{Path(carpeta_origen).parent}»: puede que se haya retirado la "
                "memoria o que se haya cortado la red. Conéctela y vuelva a intentarlo.")
    if codigo in _PERMISO or isinstance(e, PermissionError):
        if del_paquete:
            return ("Windows no dejó leer los archivos del instalador. Copie la carpeta «Instalador de Contabilidad» "
                    "al Escritorio y ábrala desde allí.")
        return (f"Windows no dejó escribir en «{carpeta}». Puede ser un permiso de esa carpeta o el antivirus: pida "
                "ayuda a quien administra este computador.")
    if del_paquete and (codigo in _NO_ESTA or isinstance(e, FileNotFoundError)):
        relativo = archivo[len(origen_txt):]
        return (f"Al instalador le falta el archivo «{relativo}». Vuelva a copiar la carpeta «Instalador de "
                "Contabilidad» completa y ábrala otra vez.")
    return (f"No se pudieron copiar los archivos del programa a «{carpeta}». Vuelva a intentarlo; si sigue igual, el "
            f"detalle quedó en «{sistema.ventana.carpeta_local() / 'instalador.log'}».")


# ---------------------------------------------------------------------------------------------------------------------
# El paquete y lo instalado
# ---------------------------------------------------------------------------------------------------------------------
def origen() -> Path:
    """La carpeta «programa» del paquete (la que tiene app, runtime, run.py...): la de este instalador."""
    return Path(__file__).resolve().parent.parent


def version_del_paquete(carpeta: Path | None = None) -> str:
    carpeta = carpeta or origen()
    try:
        return str(json.loads((carpeta / "instalador" / "version.json").read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return sistema.version_en(carpeta)


def describir(carpeta: Path, registrada: bool = False) -> dict:
    """Lo que hay instalado en esa carpeta: versión, modo (principal o caja), cajas, datos."""
    carpeta = Path(carpeta)
    info = {"carpeta": str(carpeta), "version": sistema.version_en(carpeta), "modo": "principal", "cajas": False,
            "principal": "", "equipo": "", "instancia": "", "datos": str(carpeta / "datos"), "tiene_datos": False,
            "registrada": registrada, "completa": (carpeta / "run.py").exists(), "error_config": ""}
    archivo = carpeta / CONFIG
    if archivo.exists():
        try:
            s = cargar_settings(archivo, base_dir=carpeta)
            info.update({"modo": "caja" if s.es_puesto else "principal",
                         "cajas": s.acepta_red and not s.es_puesto, "principal": s.principal,
                         "equipo": s.equipo_principal, "instancia": s.instancia_principal, "datos": str(s.data_dir)})
        except ErrorDeConfiguracion as e:
            info["error_config"] = str(e)
    info["tiene_datos"] = (Path(info["datos"]) / "contabilidad.db").exists()
    return info


def instalada() -> dict | None:
    """La instalación de este usuario (entrada de Windows o carpeta de siempre), o None si no hay."""
    registro = sistema.leer_registro()
    carpeta = Path(registro["InstallLocation"]) if registro and registro.get("InstallLocation") else None
    if carpeta is None or not (carpeta / "run.py").exists():
        defecto = sistema.carpeta_destino()
        if (defecto / "run.py").exists() and (defecto / "app").is_dir():
            carpeta = defecto
        elif registro is None:
            return None
        elif carpeta is None:
            carpeta = defecto
    return describir(carpeta, registrada=registro is not None)


def corre_desde(carpeta: Path) -> bool:
    """True si este instalador es el de la copia instalada en `carpeta` (no se puede reemplazar a sí mismo)."""
    return str(sistema.real(origen())).lower() == str(sistema.real(carpeta)).lower()


# ---------------------------------------------------------------------------------------------------------------------
# Copiar y reemplazar
# ---------------------------------------------------------------------------------------------------------------------
def archivos_del_paquete(carpeta: Path, con_config: bool) -> list[tuple[Path, Path, int]]:
    """[(archivo con ruta larga, ruta relativa, tamaño)] de lo que se instala. OSError si no se puede leer."""
    raiz = largo(carpeta)
    lista: list[tuple[Path, Path, int]] = []
    for nombre in ELEMENTOS + ((CONFIG,) if con_config else ()):
        ruta = os.path.join(raiz, nombre)
        if os.path.isfile(ruta):
            lista.append((Path(ruta), Path(nombre), os.path.getsize(ruta)))
        elif os.path.isdir(ruta):
            def fallo(e: OSError):            # una carpeta que no se puede leer no se salta en silencio
                raise e

            for actual, carpetas, archivos in os.walk(ruta, onerror=fallo):
                carpetas[:] = sorted(c for c in carpetas if c not in NO_COPIAR)
                for a in sorted(archivos):
                    if a.endswith((".pyc", ".pyo")):
                        continue
                    p = os.path.join(actual, a)
                    lista.append((Path(p), Path(p[len(raiz):].lstrip("\\")), os.path.getsize(p)))
    return lista


def _quitar_solo_lectura(funcion, ruta, _error):
    try:
        os.chmod(ruta, stat.S_IWRITE)
        funcion(ruta)
    except OSError:
        pass


def borrar(ruta: Path) -> bool:
    """Borra un archivo o una carpeta entera (también con rutas de más de 260 caracteres). True si ya no está."""
    texto = largo(ruta)
    for intento in range(5):
        try:
            if os.path.isdir(texto) and not os.path.islink(texto):
                shutil.rmtree(texto, onexc=_quitar_solo_lectura)
            elif os.path.lexists(texto):
                try:
                    os.unlink(texto)
                except PermissionError:
                    os.chmod(texto, stat.S_IWRITE)
                    os.unlink(texto)
        except OSError:
            pass
        if not os.path.lexists(texto):
            return True
        time.sleep(0.2 * (intento + 1))
    return not os.path.lexists(texto)


def _mover(de: Path, a: Path) -> None:
    """Renombra (misma unidad). Reintenta un momento: un antivirus puede tener un archivo abierto."""
    ultimo: OSError | None = None
    for intento in range(10):
        try:
            os.rename(de, a)
            return
        except OSError as e:
            ultimo = e
            time.sleep(0.3)
    raise ultimo  # type: ignore[misc]


def copiar(lista: list[tuple[Path, Path, int]], destino: Path, avance: Avance) -> None:
    total = max(1, sum(t for *_, t in lista))
    hecho = 0
    marca = 0.0
    raiz = largo(destino)
    for archivo, relativa, _ in lista:
        final = os.path.join(raiz, str(relativa))
        os.makedirs(os.path.dirname(final), exist_ok=True)
        with open(archivo, "rb") as de, open(final, "wb") as a:
            while True:
                bloque = de.read(1 << 20)
                if not bloque:
                    break
                a.write(bloque)
                hecho += len(bloque)
                if time.monotonic() - marca > 0.05:
                    marca = time.monotonic()
                    avance("copiar", "Copiando los archivos del programa…", hecho, total)
        shutil.copystat(archivo, final)
    avance("copiar", "Copiando los archivos del programa…", total, total)


def reemplazar(nuevo: Path, destino: Path, nombres: list[str]) -> None:
    """Pone en `destino` las piezas de `nuevo`. Si algo falla, deja todo como estaba (ErrorDeInstalacion con
    COMO_ESTABA; PARCIAL si alguna pieza no pudo volver a su lugar)."""
    anterior = destino.with_name(destino.name + ".anterior")
    borrar(anterior)
    sacados: list[str] = []
    puestos: list[str] = []
    try:
        for nombre in nombres:
            pieza = nuevo / nombre
            if not pieza.exists():
                continue
            actual = destino / nombre
            if actual.exists():
                anterior.mkdir(parents=True, exist_ok=True)
                _mover(actual, anterior / nombre)
                sacados.append(nombre)
            _mover(pieza, actual)
            puestos.append(nombre)
    except OSError as e:
        log.exception("No se pudieron reemplazar los archivos")
        quedaron: list[str] = []
        for nombre in reversed(puestos):
            try:
                _mover(destino / nombre, nuevo / nombre)
            except OSError:
                quedaron.append(nombre)
        for nombre in reversed(sacados):
            try:
                _mover(anterior / nombre, destino / nombre)
            except OSError:
                quedaron.append(nombre)
        try:   # vacía si todo volvió a su lugar; si no, ahí queda lo que no volvió (no se borra)
            if anterior.is_dir() and not any(anterior.iterdir()):
                borrar(anterior)
        except OSError:
            pass
        if quedaron:
            log.warning("No volvieron a su lugar: %s", ", ".join(quedaron))
        codigo = getattr(e, "winerror", None)
        if codigo in _PERMISO or codigo in _EN_USO or isinstance(e, PermissionError):
            # Contabilidad ya está cerrada (se revisó antes de empezar): lo más probable es el antivirus.
            texto = EN_USO_PROGRAMA
        elif codigo in _ESPACIO or e.errno == errno.ENOSPC:
            texto = (f"No hay espacio suficiente en el disco para actualizar en «{destino.parent}». Libere espacio y "
                     "vuelva a intentarlo.")
        else:
            texto = ("No se pudieron reemplazar los archivos del programa. Vuelva a intentarlo; si sigue igual, "
                     "reinicie el computador.")
        raise ErrorDeInstalacion(texto, PARCIAL if quedaron else COMO_ESTABA) from e
    if not borrar(anterior):
        sistema.borrar_al_terminar([anterior])


# ---------------------------------------------------------------------------------------------------------------------
# Opciones (config.ini) y permiso para las cajas
# ---------------------------------------------------------------------------------------------------------------------
def validar_opciones(opciones: dict) -> dict:
    """{modo: principal|caja, cajas: bool, principal: {url, instancia, equipo}} revisado (ErrorDeInstalacion)."""
    modo = str((opciones or {}).get("modo") or "")
    if modo not in ("principal", "caja"):
        raise ErrorDeInstalacion("Elija si este computador es el principal o una caja.")
    salida = {"modo": modo, "cajas": bool(opciones.get("cajas")) and modo == "principal", "principal": None}
    if modo == "caja":
        p = opciones.get("principal") or {}
        try:
            url = normalizar_principal(str(p.get("url") or ""))
        except ValueError:
            url = ""
        if not url:
            raise ErrorDeInstalacion("Falta el computador principal: búsquelo o escriba su nombre o su dirección.")
        salida["principal"] = {"url": url, "instancia": str(p.get("instancia") or "")[:64],
                               "equipo": str(p.get("equipo") or "")[:255]}
    return salida


def instancia_de(datos: Path) -> str:
    """La «instancia» que anuncia en /salud el programa que trabaja con esa carpeta de datos (app/config.py)."""
    return Settings(data_dir=Path(datos)).identificador


def revisar_principal(opciones: dict, datos: Path) -> None:
    """Una caja no puede tener como computador principal la contabilidad de su misma carpeta (H4: al abrirla no
    encontraría a nadie). ErrorDeInstalacion si es así."""
    p = opciones.get("principal") or {}
    if opciones["modo"] == "caja" and p.get("instancia") and p["instancia"] == instancia_de(datos):
        raise ErrorDeInstalacion(PROPIO_PRINCIPAL)


def atiende_red(destino: Path) -> bool:
    """True si el programa instalado en `destino` atiende hoy a otros computadores (config.ini: host)."""
    try:
        return cargar_settings(Path(destino) / CONFIG, base_dir=Path(destino)).acepta_red
    except ErrorDeConfiguracion:
        return False


def escribir_opciones(destino: Path, opciones: dict, red: bool = False, estado: str = NADA) -> None:
    """Pone el modo en config.ini sin perder lo demás (comentarios, carpeta de datos, puerto). El programa atiende a
    la red (host = 0.0.0.0) solo con `red`: el computador principal con cajas y el permiso de Windows listo. Sin el
    permiso sigue en 127.0.0.1, así Windows no muestra su aviso del Firewall al abrirlo. Si no se puede guardar:
    ErrorDeInstalacion con `estado`."""
    archivo = Path(destino) / CONFIG
    acepta_red = atiende_red(destino)
    valores: dict[str, dict[str, str]] = {}
    if opciones["modo"] == "caja":
        p = opciones["principal"]
        valores["puesto"] = {"principal": p["url"], "instancia": p["instancia"], "equipo": p["equipo"]}
    else:
        valores["puesto"] = {"principal": "", "instancia": "", "equipo": ""}
    quiere_red = opciones["modo"] == "principal" and bool(opciones["cajas"]) and red
    if quiere_red and not acepta_red:
        valores["servidor"] = {"host": "0.0.0.0"}
    elif not quiere_red and acepta_red:
        valores["servidor"] = {"host": "127.0.0.1"}
    try:
        escribir_valores(valores, archivo)
    except (OSError, ErrorDeConfiguracion) as e:
        log.exception("No se pudo guardar config.ini")
        raise ErrorDeInstalacion(f"No se pudo guardar la configuración en «{archivo}»: ciérrela si está abierta en "
                                 "otro programa y vuelva a intentarlo.", estado) from e


def ajustar_permiso(destino: Path, cajas: bool, avance: Avance, ventana_padre: int = 0,
                    quitar_si_sobra: bool = True) -> dict:
    """Con cajas: pide el permiso de Windows si falta. Sin cajas: quita el que haya. {permiso, listo, publicas}."""
    estado = sistema.estado_permiso(destino)
    if cajas:
        if estado["listo"]:
            return {"permiso": "ya", "listo": True, "publicas": []}
        avance("permiso", TEXTO_PERMISO)
        respuesta = sistema.dar_permiso(destino, ventana_padre)
        despues = sistema.estado_permiso(destino) if respuesta == "si" else estado
        return {"permiso": respuesta, "listo": bool(despues["listo"]) if despues["consultado"] else respuesta == "si",
                "publicas": despues["publicas"]}
    if quitar_si_sobra and estado["regla"]:
        avance("permiso", TEXTO_QUITAR_PERMISO)
        respuesta = sistema.quitar_permiso(ventana_padre)
        return {"permiso": "quitado" if respuesta == "si" else respuesta, "listo": False, "publicas": []}
    return {"permiso": "no hacía falta", "listo": False, "publicas": []}


# ---------------------------------------------------------------------------------------------------------------------
# Operaciones
# ---------------------------------------------------------------------------------------------------------------------
def _resultado(operacion: str, destino: Path, info: dict, version: str, pidio_cajas: bool, accesos: list[Path],
               otras: list[dict]) -> dict:
    """Lo que ve la pantalla final. `cajas` es lo que quedó (el programa atiende a la red); `pidio_cajas`, lo que se
    eligió (sin el permiso de Windows no se atiende a la red)."""
    return {"operacion": operacion, "carpeta": str(destino), "version": version, "modo": info["modo"],
            "cajas": info["cajas"], "pidio_cajas": bool(pidio_cajas) and info["modo"] == "principal",
            "equipo_principal": info["equipo"], "principal": info["principal"], "datos": info["datos"],
            "tiene_datos": info["tiene_datos"], "accesos": [str(a) for a in accesos],
            "accesos_lugares": sistema.lugares_de(accesos), "otras_copias": otras,
            "permiso": "no hacía falta", "listo": False, "publicas": []}


def instalar(opciones: dict | None, avance: Avance = _sin_avance, destino: Path | None = None,
             carpeta_origen: Path | None = None, ventana_padre: int = 0) -> dict:
    """Instala, actualiza o repara. Con `opciones` (instalación nueva) escribe el modo en config.ini; sin ellas
    (actualizar o reparar) deja la configuración como está. Devuelve lo que pasó (para la pantalla final)."""
    carpeta_origen = Path(carpeta_origen or origen())
    destino = Path(destino or sistema.carpeta_destino())
    if opciones is not None:
        opciones = validar_opciones(opciones)
        revisar_principal(opciones, Path(describir(destino)["datos"]))
    if corre_desde(destino) and carpeta_origen == origen():
        raise ErrorDeInstalacion("Este instalador es el de la copia ya instalada: para actualizar, abra el instalador "
                                 "nuevo («Instalar Contabilidad»).")
    if sistema.programa_abierto(destino):
        raise ErrorDeInstalacion("Contabilidad está abierta en este computador. Ciérrela y vuelva a intentarlo.")
    version = version_del_paquete(carpeta_origen)
    existia = (destino / "run.py").exists()
    con_config = not (destino / CONFIG).exists()
    nuevo = destino.with_name(destino.name + ".nuevo")
    avance("preparar", "Preparando la instalación…")
    borrar(nuevo)
    try:
        lista = archivos_del_paquete(carpeta_origen, con_config)
        os.makedirs(largo(destino.parent), exist_ok=True)
        copiar(lista, nuevo, avance)
    except OSError as e:
        log.exception("No se pudo copiar el programa")
        if not borrar(nuevo):
            sistema.borrar_al_terminar([nuevo])
        raise ErrorDeInstalacion(explicar_error(e, carpeta_origen, destino)) from e
    avance("archivos", "Poniendo el programa en su carpeta…")
    if not destino.exists():
        try:
            _mover(nuevo, destino)
        except OSError as e:
            log.exception("No se pudo poner el programa en su carpeta")
            if not borrar(nuevo):
                sistema.borrar_al_terminar([nuevo])
            raise ErrorDeInstalacion(explicar_error(e, carpeta_origen, destino)) from e
    else:
        try:
            reemplazar(nuevo, destino, list(ELEMENTOS) + ([CONFIG] if con_config else []))
        finally:
            if not borrar(nuevo):
                sistema.borrar_al_terminar([nuevo])
    # Desde aquí el programa ya está en su carpeta: si algo falla, quedó a medias (PARCIAL).
    otras = sistema.otras_copias(destino)          # antes de que el acceso directo «Contabilidad» cambie de copia
    cajas = opciones is not None and opciones["modo"] == "principal" and opciones["cajas"]
    if opciones is not None:
        avance("configuracion", "Guardando las opciones…")
        escribir_opciones(destino, opciones, red=False, estado=PARCIAL)    # la red, solo con el permiso (abajo)
    avance("accesos", "Creando los accesos directos…")
    accesos = sistema.crear_accesos(destino)
    avance("registro", "Registrando el programa en Windows…")
    try:
        sistema.registrar(destino, version)
    except OSError as e:
        log.warning("No se pudo registrar en Windows: %s", e)
    permiso = {"permiso": "no hacía falta", "listo": False, "publicas": []}
    if cajas:
        permiso = ajustar_permiso(destino, True, avance, ventana_padre)
        if permiso["listo"]:
            escribir_opciones(destino, opciones, red=True, estado=PARCIAL)
    info = describir(destino, registrada=True)
    if opciones is None and info["modo"] == "principal" and info["cajas"]:
        estado = sistema.estado_permiso(destino)       # al actualizar no se pide nada: solo se dice cómo está
        permiso = {"permiso": "ya" if estado["listo"] else "falta", "listo": estado["listo"],
                   "publicas": estado["publicas"]}
    resultado = _resultado("actualizar" if existia else "instalar", destino, info, version,
                           cajas or (opciones is None and info["cajas"]), accesos, otras)
    resultado.update(permiso)
    avance("listo", "Listo.")
    return resultado


def cambiar(opciones: dict, avance: Avance = _sin_avance, destino: Path | None = None, ventana_padre: int = 0) -> dict:
    """Cambiar opciones: pasar de principal a caja o al revés, y dar o quitar el permiso para las cajas."""
    opciones = validar_opciones(opciones)
    info = instalada() if destino is None else describir(Path(destino))
    if info is None:
        raise ErrorDeInstalacion("Contabilidad no está instalada en este computador.")
    destino = Path(info["carpeta"])
    revisar_principal(opciones, Path(info["datos"]))
    if sistema.programa_abierto(destino):
        raise ErrorDeInstalacion("Contabilidad está abierta en este computador. Ciérrela y vuelva a intentarlo.")
    cajas = opciones["modo"] == "principal" and opciones["cajas"]
    avance("configuracion", "Guardando las opciones…")
    # Si ya atendía a la red, sigue así mientras se revisa el permiso; si no, empieza en 127.0.0.1 (se escribe de una
    # vez: si falla, no se cambió nada).
    red = cajas and info["cajas"]
    escribir_opciones(destino, opciones, red=red)
    permiso = ajustar_permiso(destino, cajas, avance, ventana_padre)
    if cajas and permiso["listo"] != red:
        escribir_opciones(destino, opciones, red=permiso["listo"], estado=PARCIAL)
    despues = describir(destino, registrada=info["registrada"])
    resultado = _resultado("cambiar", destino, despues, despues["version"], cajas, sistema.accesos_de(destino), [])
    resultado.update(permiso)
    avance("listo", "Listo.")
    return resultado


def desinstalar(avance: Avance = _sin_avance, destino: Path | None = None, ventana_padre: int = 0) -> dict:
    """Quita accesos directos, permiso para las cajas, entrada de Windows y archivos del programa. Conserva datos\\.
    Lo que está en uso (el runtime de este mismo instalador) se borra cuando el instalador termina."""
    info = instalada() if destino is None else describir(Path(destino), registrada=True)
    if info is None:
        raise ErrorDeInstalacion("Contabilidad no está instalada en este computador.")
    destino = Path(info["carpeta"])
    if sistema.programa_abierto(destino):
        raise ErrorDeInstalacion("Contabilidad está abierta en este computador. Ciérrela y vuelva a intentarlo.")
    avance("accesos", "Quitando los accesos directos…")
    quitados = sistema.quitar_accesos(destino)
    estado = sistema.estado_permiso(destino)
    permiso = "no hacía falta"
    if estado["regla"]:
        avance("permiso", TEXTO_QUITAR_PERMISO)
        respuesta = sistema.quitar_permiso(ventana_padre)
        permiso = "quitado" if respuesta == "si" else respuesta
    avance("registro", "Quitando el programa de la lista de Windows…")
    sistema.borrar_registro()
    avance("archivos", "Quitando los archivos del programa…")
    rutas = [destino / n for n in (*ELEMENTOS, CONFIG)] + \
        [destino.with_name(destino.name + s) for s in (".nuevo", ".anterior")]
    rutas = [r for r in rutas if r.exists()]
    pendientes = rutas if corre_desde(destino) else [r for r in rutas if not borrar(r)]
    if pendientes:
        sistema.borrar_al_terminar(pendientes, destino)
    try:   # el perfil de la ventana de esa copia y sus marcas (no son datos del negocio)
        from app import ventana

        local = ventana.carpeta_local()
        huella = sistema.ident(destino)
        for r in (local / f"ventana-{huella}", local / f"ventana-{huella}.pid", local / f"accesos-{huella}.txt"):
            if r.exists() and not borrar(r):
                sistema.borrar_al_terminar([r])
    except OSError:
        pass
    if not pendientes and destino.exists() and not any(destino.iterdir()):
        borrar(destino)
    datos = Path(info["datos"])
    avance("listo", "Listo.")
    return {"operacion": "desinstalar", "carpeta": str(destino), "accesos": [str(q) for q in quitados],
            "permiso": permiso, "datos": str(datos), "quedan_datos": datos.exists(),
            "tiene_datos": (datos / "contabilidad.db").exists(), "pendientes": [str(p) for p in pendientes]}
