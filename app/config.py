"""Rutas y configuracion del programa: config.ini y la clave que firma las sesiones (.clave_sesion).

config.ini lo puede editar una persona con el Bloc de notas, asi que se lee con tolerancia (API-05):
- acepta el archivo guardado como UTF-8 (con o sin BOM), ANSI (Windows-1252) o "Unicode" (UTF-16);
- acepta claves sin seccion, secciones o claves repetidas, mayusculas, espacios al inicio, comillas y comentarios
  al final de la linea (; o #) en host, puerto, abrir_navegador y [puesto];
- una carpeta de datos relativa se toma desde la carpeta del programa (no desde donde se abrio).
Si un valor no se puede usar (puerto o host invalidos, archivo ilegible) se lanza ErrorDeConfiguracion con un mensaje
para la persona; quien inicia el programa debe mostrarlo tal cual.

Modo caja (docs/INSTALADOR.md): con la seccion [puesto] llena (principal = http://<ip>:<puerto>/, instancia, equipo)
este computador es una caja que trabaja con los datos del computador principal y no abre servidor propio. Vacia (o
sin la seccion) = este computador guarda la contabilidad. escribir_valores() cambia valores de config.ini sin perder
los comentarios ni lo demas que tenga (la usan el instalador y la caja cuando el principal cambio de direccion).

.clave_sesion (API-09): si falta, esta danada o no se puede leer, se crea una nueva (las sesiones abiertas se
cierran); si no se puede guardar, el programa funciona con una clave en memoria.
"""
from __future__ import annotations

import configparser
import hashlib
import ipaddress
import logging
import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / "app"
CONFIG_FILE = BASE_DIR / "config.ini"

PUERTO_POR_DEFECTO = 8765
PUERTO_MINIMO = 1024
PUERTO_MAXIMO = 65000   # si el puerto esta ocupado se prueban los siguientes (app/servidor.py): debe quedar margen

log = logging.getLogger("contabilidad")

CONFIG_POR_DEFECTO = """\
[servidor]
; 127.0.0.1 = solo este computador.
; 0.0.0.0   = tambien otros PCs y celulares de la oficina (red local).
host = 127.0.0.1
puerto = 8765
; Abrir el navegador automaticamente al iniciar
abrir_navegador = si

[datos]
; Carpeta donde se guardan la base de datos, los soportes y las copias de seguridad.
; Vacio = carpeta "datos" junto al programa.
carpeta =

[puesto]
; Solo en las cajas: el computador principal, que guarda la contabilidad (lo escribe el instalador).
; Vacio = este computador guarda la contabilidad.
principal =
instancia =
equipo =
"""


class ErrorDeConfiguracion(Exception):
    """config.ini no se puede usar. El mensaje ya esta redactado para la persona: muestrelo tal cual."""


# La carpeta de las copias de seguridad dentro de los datos. Se ve en Configuración > Copias de seguridad («Carpeta:
# ...») y en Windows con «Abrir la carpeta»: se llama «copias» (decisión 9: nunca «respaldo» en lo que ve la persona).
# Unos datos de una versión anterior, que ya tienen la carpeta «respaldos», la siguen usando: no se mueve nada.
CARPETA_COPIAS = "copias"
CARPETA_COPIAS_ANTERIOR = "respaldos"


def carpeta_de_copias(data_dir: Path) -> Path:
    """<datos>/copias, o <datos>/respaldos si esa ya existe y la nueva no (datos de una versión anterior)."""
    nueva = Path(data_dir) / CARPETA_COPIAS
    anterior = Path(data_dir) / CARPETA_COPIAS_ANTERIOR
    if not nueva.exists() and anterior.is_dir():
        return anterior
    return nueva


@dataclass
class Settings:
    data_dir: Path
    host: str = "127.0.0.1"
    puerto: int = PUERTO_POR_DEFECTO
    abrir_navegador: bool = True
    secret_key: str = ""
    # Modo caja ([puesto] de config.ini): la direccion del computador principal ("" = este guarda la contabilidad),
    # su instancia (/salud) para reconocerlo si cambia de direccion y su nombre de equipo
    principal: str = ""
    instancia_principal: str = ""
    equipo_principal: str = ""
    archivo_config: Path | None = None      # el config.ini del que salio (para guardar una direccion nueva)

    @property
    def es_puesto(self) -> bool:
        """True si este computador es una caja: trabaja con los datos del computador principal."""
        return bool(self.principal)

    @property
    def acepta_red(self) -> bool:
        """True si el programa atiende tambien a otros computadores de la red (host distinto de 127.0.0.1)."""
        try:
            return not ipaddress.ip_address(self.host).is_loopback
        except ValueError:
            return False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "contabilidad.db"

    @property
    def adjuntos_dir(self) -> Path:
        return self.data_dir / "adjuntos"

    @property
    def importaciones_dir(self) -> Path:
        return self.data_dir / "importaciones"

    @property
    def respaldos_dir(self) -> Path:
        """La carpeta de las copias de seguridad (ver carpeta_de_copias)."""
        return carpeta_de_copias(self.data_dir)

    @property
    def temp_dir(self) -> Path:
        return self.data_dir / "temp"

    @property
    def papelera_dir(self) -> Path:
        """Archivos de soportes borrados (no se pierden: se mueven aqui)."""
        return self.data_dir / "papelera"

    @property
    def identificador(self) -> str:
        """Huella corta de la carpeta de datos: distingue dos copias del programa abiertas (/salud) sin mostrar
        la ruta."""
        try:
            ruta = str(self.data_dir.resolve())
        except OSError:
            ruta = str(self.data_dir)
        return hashlib.sha256(ruta.lower().encode("utf-8")).hexdigest()[:12]

    def ensure_dirs(self) -> None:
        """Crea las carpetas de datos (OSError si no se puede) y carga o crea la clave de las sesiones."""
        for d in (self.data_dir, self.adjuntos_dir, self.importaciones_dir, self.respaldos_dir, self.temp_dir):
            d.mkdir(parents=True, exist_ok=True)
        if not self.secret_key:
            self.secret_key = clave_de_sesion(self.data_dir / ".clave_sesion")


# ---------------------------------------------------------------------------------------------------------------------
# Clave de las sesiones
# ---------------------------------------------------------------------------------------------------------------------
_CLAVE_VALIDA = re.compile(r"[0-9A-Za-z_\-]{32,512}")


def clave_de_sesion(ruta: Path) -> str:
    """Lee la clave guardada; si falta o no sirve, crea una nueva y la guarda de una sola vez (archivo temporal)."""
    try:
        texto = ruta.read_bytes().decode("ascii").strip()
        if _CLAVE_VALIDA.fullmatch(texto):
            return texto
        log.warning("La clave de las sesiones (%s) está dañada; se crea una nueva.", ruta)
    except FileNotFoundError:
        pass
    except (OSError, UnicodeDecodeError) as e:
        log.warning("No se pudo leer la clave de las sesiones (%s): %s. Se crea una nueva.", ruta, e)
    clave = secrets.token_hex(32)
    temporal = ruta.with_name(f"{ruta.name}.{os.getpid()}.tmp")
    try:
        temporal.write_text(clave, encoding="ascii")
        os.replace(temporal, ruta)
    except OSError as e:
        log.warning("No se pudo guardar la clave de las sesiones en %s (%s): al reiniciar el programa habrá que "
                    "volver a entrar.", ruta, e)
        try:
            temporal.unlink(missing_ok=True)
        except OSError:
            pass
    return clave


# ---------------------------------------------------------------------------------------------------------------------
# config.ini
# ---------------------------------------------------------------------------------------------------------------------
_SI = {"si", "sí", "true", "1", "yes", "s"}


def _decodificar(datos: bytes) -> str:
    if datos.startswith((b"\xff\xfe", b"\xfe\xff")):
        return datos.decode("utf-16")
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return datos.decode("cp1252")
        except UnicodeDecodeError:
            return datos.decode("latin-1")


def _leer_texto(ruta: Path) -> str:
    try:
        datos = ruta.read_bytes()
    except FileNotFoundError:
        try:
            ruta.write_text(CONFIG_POR_DEFECTO, encoding="utf-8")
        except OSError as e:
            log.warning("No se pudo crear %s (%s); se usan los valores por defecto.", ruta, e)
        return CONFIG_POR_DEFECTO
    except OSError as e:
        raise ErrorDeConfiguracion(
            f"No se pudo leer el archivo de configuración «{ruta}». Ciérrelo si está abierto en otro programa y "
            "vuelva a abrir Contabilidad.") from e
    try:
        return _decodificar(datos)
    except UnicodeDecodeError as e:
        raise ErrorDeConfiguracion(
            f"El archivo de configuración «{ruta}» está dañado. Bórrelo: el programa crea uno nuevo al abrir.") from e


def _interpretar(texto: str, ruta: Path) -> configparser.ConfigParser:
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    # Sin espacios al inicio de cada linea (para el lector serian la continuacion de la linea anterior) y con una
    # seccion inicial para aceptar claves escritas antes de cualquier [seccion].
    limpio = "\n".join(linea.strip() for linea in texto.splitlines())
    try:
        cp.read_string("[__inicio__]\n" + limpio, source=str(ruta))
    except configparser.ParsingError as e:   # lineas sin "=": se ignoran, el resto del archivo si se usa
        log.warning("config.ini tiene líneas que no se entienden y se ignoraron: %s", e)
    except configparser.Error as e:
        raise ErrorDeConfiguracion(
            f"El archivo de configuración «{ruta}» está dañado. Bórrelo: el programa crea uno nuevo al abrir.") from e
    return cp


def _valor(cp: configparser.ConfigParser, seccion: str, clave: str) -> str | None:
    """Valor de la clave en su seccion (sin distinguir mayusculas); si no esta, el que se escribio sin seccion."""
    for nombre in cp.sections():
        if nombre.strip().lower() == seccion and cp.has_option(nombre, clave):
            return cp.get(nombre, clave)
    if cp.has_section("__inicio__") and cp.has_option("__inicio__", clave):
        return cp.get("__inicio__", clave)
    return None


def _sin_comillas(texto: str) -> str:
    texto = texto.strip()
    if len(texto) >= 2 and texto[0] == texto[-1] and texto[0] in "\"'":
        texto = texto[1:-1].strip()
    return texto


def _sin_comentario(texto: str | None) -> str:
    """Quita un comentario al final ("8765 ; puerto") y las comillas. No se usa en rutas (pueden tener ; o #)."""
    texto = texto or ""
    texto = re.split(r"\s[;#]", " " + texto, maxsplit=1)[0]
    return _sin_comillas(texto)


def _puerto(valor: str | None, ruta: Path) -> int:
    texto = _sin_comentario(valor)
    if not texto:
        return PUERTO_POR_DEFECTO
    if texto.isdigit() and PUERTO_MINIMO <= int(texto) <= PUERTO_MAXIMO:
        return int(texto)
    raise ErrorDeConfiguracion(
        f"En el archivo de configuración «{ruta}», el puerto «{texto[:20]}» no sirve: debe ser un número entre "
        f"{PUERTO_MINIMO} y {PUERTO_MAXIMO}, por ejemplo {PUERTO_POR_DEFECTO}. Corríjalo, o borre el archivo y el "
        "programa crea uno nuevo al abrir.")


def _host(valor: str | None, ruta: Path) -> str:
    texto = _sin_comentario(valor).lower()
    if texto in ("", "127.0.0.1", "localhost"):
        return "127.0.0.1"
    if texto in ("0.0.0.0", "*", "todos"):
        return "0.0.0.0"
    try:
        return str(ipaddress.IPv4Address(texto))
    except ValueError:
        pass
    raise ErrorDeConfiguracion(
        f"En el archivo de configuración «{ruta}», el host «{texto[:40]}» no sirve. Escriba 127.0.0.1 (solo este "
        "computador) o 0.0.0.0 (también los otros equipos de la oficina).")


def _abrir_navegador(valor: str | None) -> bool:
    if valor is None:
        return True
    return _sin_comentario(valor).lower() in _SI


def _carpeta_datos(valor: str | None, base: Path = BASE_DIR) -> Path:
    texto = _sin_comillas(valor or "")
    if not texto:
        return base / "datos"
    p = Path(os.path.expandvars(os.path.expanduser(texto)))
    # Relativa: desde la carpeta del programa, no desde la carpeta en que se abrio
    return p if p.is_absolute() else base / p


# Nombre de un computador de la red o una IPv4: letras, numeros, guion y punto (sin espacios ni barras)
_NOMBRE_DE_EQUIPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,251}[A-Za-z0-9])?")


def normalizar_principal(texto: str | None) -> str:
    """La direccion del computador principal como «http://<equipo o ip>:<puerto>/» ("" si no hay).

    Acepta lo que escribiria una persona: «http://192.168.40.87:8765/», «192.168.40.87:8765», «192.168.40.87» o
    el nombre del computador (sin puerto: el de siempre, 8765). ValueError si no sirve."""
    texto = (texto or "").strip()
    if not texto:
        return ""
    minuscula = texto.lower()
    if minuscula.startswith("http://"):
        texto = texto[len("http://"):]
    elif "://" in texto:
        raise ValueError("solo http")
    texto = texto.split("/", 1)[0].strip()
    equipo, _, puerto = texto.partition(":")
    if not _NOMBRE_DE_EQUIPO.fullmatch(equipo):
        raise ValueError("equipo")
    if puerto:
        if not puerto.isdigit() or not PUERTO_MINIMO <= int(puerto) <= 65535:
            raise ValueError("puerto")
        numero = int(puerto)
    else:
        numero = PUERTO_POR_DEFECTO
    return f"http://{equipo}:{numero}/"


def _principal(valor: str | None, ruta: Path) -> str:
    texto = _sin_comentario(valor)
    try:
        return normalizar_principal(texto)
    except ValueError:
        raise ErrorDeConfiguracion(
            f"En el archivo de configuración «{ruta}», la dirección del computador principal «{texto[:60]}» no sirve. "
            "Vuelva a abrir el instalador de Contabilidad y elija «Cambiar opciones».") from None


def cargar_settings(config_file: Path = CONFIG_FILE, base_dir: Path | None = None) -> Settings:
    """Lee config.ini (lo crea si no existe). ErrorDeConfiguracion si un valor no se puede usar.

    `base_dir` es la carpeta del programa al que pertenece ese config.ini (por defecto, este): de ella cuelga la
    carpeta de datos relativa. La carpeta de datos no se crea aqui: Settings.ensure_dirs() lanza OSError si no se
    puede usar.
    """
    config_file = Path(config_file)
    base = Path(base_dir) if base_dir is not None else BASE_DIR
    cp = _interpretar(_leer_texto(config_file), config_file)
    # CONTABILIDAD_DATOS permite probar el programa con otra carpeta de datos sin tocar config.ini
    carpeta = (os.environ.get("CONTABILIDAD_DATOS", "").strip() if base_dir is None else "") or \
        _valor(cp, "datos", "carpeta")
    return Settings(
        data_dir=_carpeta_datos(carpeta, base),
        host=_host(_valor(cp, "servidor", "host"), config_file),
        puerto=_puerto(_valor(cp, "servidor", "puerto"), config_file),
        abrir_navegador=_abrir_navegador(_valor(cp, "servidor", "abrir_navegador")),
        principal=_principal(_valor(cp, "puesto", "principal"), config_file),
        instancia_principal=_sin_comentario(_valor(cp, "puesto", "instancia"))[:64],
        equipo_principal=_sin_comentario(_valor(cp, "puesto", "equipo"))[:255],
        archivo_config=config_file,
    )


# ---------------------------------------------------------------------------------------------------------------------
# Escribir en config.ini sin perder lo que la persona escribio
# ---------------------------------------------------------------------------------------------------------------------
_LINEA_SECCION = re.compile(r"^\s*\[\s*([^\]]*?)\s*\]")
_LINEA_CLAVE = re.compile(r"^(\s*)([^\s=:;#\[][^=:]*?)\s*[=:]")


def _igual(valor: str) -> str:
    return f" = {valor}" if valor else " ="


def escribir_valores(valores: dict[str, dict[str, str]], config_file: Path = CONFIG_FILE) -> None:
    """Pone valores en config.ini ({seccion: {clave: valor}}) sin perder comentarios, el orden ni las demas claves.

    Una clave que ya esta en su seccion se cambia en su renglon (conserva un comentario al final del renglon, salvo en
    `carpeta`, donde ; y # pueden ser parte de la ruta); una que falta se agrega al final de su seccion, y una seccion
    que falta, al final del archivo. Si el archivo no existe se parte del de fabrica. Se guarda en UTF-8, de una sola
    vez (archivo temporal). ErrorDeConfiguracion si no se puede leer; OSError si no se puede guardar."""
    ruta = Path(config_file)
    texto = _leer_texto(ruta)
    salto = "\r\n" if "\r\n" in texto else "\n"
    lineas = texto.splitlines()
    pendientes = {s.strip().lower(): {k.strip().lower(): (k.strip(), " ".join(str(v).split()))
                                      for k, v in claves.items()}
                  for s, claves in valores.items()}
    hechas: dict[str, set[str]] = {s: set() for s in pendientes}
    ultima: dict[str, int] = {}               # seccion -> ultimo renglon con clave (o su encabezado), ultima aparicion
    actual = None
    for i, linea in enumerate(lineas):
        m = _LINEA_SECCION.match(linea)
        if m:
            actual = m.group(1).strip().lower()
            ultima[actual] = i
            continue
        if actual not in pendientes or not linea.strip() or linea.strip()[0] in ";#":
            continue
        m = _LINEA_CLAVE.match(linea)
        if not m:
            continue
        ultima[actual] = i
        clave = m.group(2).strip().lower()
        if clave not in pendientes[actual]:
            continue
        _, valor = pendientes[actual][clave]
        resto = linea[m.end():]
        comentario = re.search(r"\s[;#]", resto) if clave != "carpeta" else None
        lineas[i] = f"{m.group(1)}{m.group(2).strip()}{_igual(valor)}" + \
            (resto[comentario.start():] if comentario else "")
        hechas[actual].add(clave)
    agregados: list[tuple[int, list[str]]] = []
    al_final: list[str] = []
    for seccion, claves in pendientes.items():
        faltan = [f"{nombre}{_igual(valor)}" for clave, (nombre, valor) in claves.items() if clave not in hechas[seccion]]
        if not faltan:
            continue
        if seccion in ultima:
            agregados.append((ultima[seccion] + 1, faltan))
        else:
            al_final += ["", f"[{seccion}]", *faltan]
    for posicion, nuevas in sorted(agregados, reverse=True):
        lineas[posicion:posicion] = nuevas
    if al_final:
        while lineas and not lineas[-1].strip():
            lineas.pop()
        lineas += al_final
    temporal = ruta.with_name(f"{ruta.name}.{os.getpid()}.tmp")
    try:
        temporal.write_text(salto.join(lineas) + salto, encoding="utf-8", newline="")
        os.replace(temporal, ruta)
    finally:
        if temporal.exists():
            try:
                temporal.unlink()
            except OSError:
                pass
