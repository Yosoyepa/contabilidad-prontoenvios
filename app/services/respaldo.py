"""Copias de seguridad de los datos (F02; SER-08, API-10, API-11, CF9).

Donde quedan
- <datos>/copias/contabilidad_AAAAMMDD_HHMMSS_<motivo>[_n].db (settings.respaldos_dir; en datos de una version
  anterior, <datos>/respaldos: config.carpeta_de_copias): copias completas de la base, en modo DELETE (un solo
  archivo, sin -wal al lado). Motivos (MOTIVOS): automatico (al abrir el programa), cierre (al cerrar la caja), manual
  («Copiar ahora»), antes-de-restaurar (el estado de antes de recuperar otra copia: con ella se deshace) y
  antes-de-actualizar (la hace db.inicializar antes de cambiar la base). Las viejas pueden decir «paquete».
- Segunda copia, fuera de este computador (memoria USB, disco externo o carpeta sincronizada): en la carpeta elegida
  (config carpeta_respaldo_externo), dentro de «Copias de contabilidad»: las mismas copias y soportes/ con los soportes
  (solo se copian los nuevos o cambiados; alli nunca se borra un soporte). Al terminar se anota respaldo_externo_ultimo.

Reglas
- Una copia solo cuenta si quedo completa: se escribe en <nombre>.db.tmp (no tiene la forma de una copia), se revisa
  (PRAGMA quick_check y la tabla movimientos) y solo entonces toma su nombre. Si algo falla, la bitacora dice
  copia_fallida y Pendientes lo avisa (pendientes_copias.py).
- Rotacion (_podar): todas las de los ultimos 2 dias; la mas reciente de cada dia hasta 14 dias; de cada semana hasta
  6 meses; de cada mes despues. Nunca borra las «antes-de-…», la mas antigua (la referencia) ni archivos que no tengan
  la forma de una copia del programa.
- Recuperar (recuperar): revisa la copia (PRAGMA integrity_check, tabla movimientos, version: una copia de una version
  mas nueva no se recupera), copia con la API de copia de SQLite sobre la base abierta (los demas ven los datos nuevos
  en su siguiente consulta) y, con la base ya tomada para escribir, guarda antes el estado actual (antes-de-restaurar):
  lo que alguien confirme mientras tanto queda en esa copia o en los datos recuperados, nunca en ninguna de las dos
  (_sobrescribir, revision RCO-01). Despues pone la base al dia (db.inicializar) y deja recuperar_copia en la
  bitacora. Una a la vez (candado). Conserva lo que es de este computador (carpeta de la segunda copia y de escaneos).
  Las sesiones abiertas se anulan (quien recupero sigue si su usuario existe en la copia: lo decide web/copias.py con
  las marcas que devuelve).
- La segunda copia y los soportes se copian en segundo plano (iniciar_segunda_copia): la primera vez pueden ser miles
  de archivos. estado_trabajo() dice como va.
- copia_tras_cierre(settings) la llama la caja despues de cerrar el dia; nunca lanza error.
- datos/temp: paquete_completo deja ahi el ZIP de «Descargar todo» (la ruta lo borra al enviarlo) y nada mas;
  limpiar_temp() borra lo que quede (al arrancar y antes de cada paquete).
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from .. import claves_config, db
from ..config import Settings
from ..util import MESES, ErrorValidacion, marca_tiempo

log = logging.getLogger("contabilidad")

PATRON = "contabilidad_*.db"
NOMBRE = re.compile(r"contabilidad_(\d{8})_(\d{6})_([a-z][a-z-]*?)(?:_(\d+))?\.db")
MOTIVOS = {
    "automatico": "Al abrir el programa",
    "cierre": "Al cerrar la caja",
    "manual": "Hecha a mano",
    "antes-de-restaurar": "Antes de recuperar otra copia",
    "antes-de-actualizar": "Antes de actualizar el programa",
    "paquete": "Para descargar",
}
PROTEGIDOS = ("antes-de-restaurar", "antes-de-actualizar")
CARPETA_EXTERNA = "Copias de contabilidad"
CARPETA_SOPORTES = "soportes"
CABECERA_SQLITE = b"SQLite format 3\x00"
# Claves de config que son de este computador: se conservan al recuperar una copia (quizas de otro computador)
CLAVES_DE_ESTE_COMPUTADOR = ("carpeta_respaldo_externo", "respaldo_externo_ultimo", "carpeta_escaneos")
# Archivos de datos/temp que son de este modulo
_TEMPORALES = ("respaldo_completo_", "paquete_", "revisar_")
# Extensiones que ya vienen comprimidas: en el ZIP van sin volver a comprimir
_YA_COMPRIMIDOS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".pdf", ".zip", ".xlsx", ".docx", ".mp4"}
MINUTOS_PARA_DESHACER = 30

LEAME = """Copia completa de la contabilidad de la oficina
================================================

Este archivo trae:
- contabilidad.db: todos los datos del programa (movimientos, caja, cartera, configuración, usuarios).
- adjuntos/: los soportes (fotos y PDF de facturas y comprobantes).

Para recuperarla: en el programa, Configuración > Copias de seguridad > «Recuperar desde un archivo», y elija este
archivo .zip. En un computador nuevo, al abrir el programa por primera vez: «Ya tengo una copia de seguridad».
No abra ni cambie contabilidad.db con otros programas.
"""


class ErrorCopia(ErrorValidacion):
    """Una copia no se pudo hacer, revisar o recuperar; el mensaje es para la persona."""


def _reloj() -> datetime:
    """Momento actual (las pruebas lo cambian)."""
    return datetime.now()


# ---------------------------------------------------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------------------------------------------------
def _borrar(*rutas: Path | None) -> None:
    for ruta in rutas:
        if ruta is None:
            continue
        for p in (Path(ruta), Path(f"{ruta}-wal"), Path(f"{ruta}-shm"), Path(f"{ruta}-journal")):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


def _texto_error(error: BaseException) -> str:
    """Frase corta del error para la persona (sin el ingles de SQLite ni de Windows cuando se puede)."""
    if isinstance(error, ErrorValidacion):
        return str(error).rstrip(".")
    if isinstance(error, sqlite3.Error):
        return db.explicar_error(error)
    if isinstance(error, PermissionError):
        return "Windows no deja escribir ahí (permiso negado o archivo abierto por otro programa)"
    if isinstance(error, FileNotFoundError):
        return "no se encontró la carpeta o el archivo"
    if isinstance(error, OSError):
        if getattr(error, "winerror", None) in (39, 112) or getattr(error, "errno", None) == 28:
            return "no hay espacio suficiente en el disco"
        if getattr(error, "winerror", None) in (21, 1117, 1167, 53, 67):
            return "la memoria o el disco no responde (¿se desconectó?)"
        return (error.strerror or str(error)).strip().rstrip(".")
    return str(error) or type(error).__name__


def _parece_sqlite(ruta: Path, tamano: int | None = None) -> bool:
    try:
        if (tamano if tamano is not None else ruta.stat().st_size) < 512:
            return False
        with open(ruta, "rb") as f:
            return f.read(16) == CABECERA_SQLITE
    except OSError:
        return False


def hora_texto(momento: datetime) -> str:
    """«8:02 a. m.» (como marca_tiempo)."""
    return marca_tiempo(momento).split(", ", 1)[1]


def cuando(momento: datetime | None, ahora: datetime | None = None) -> str:
    """«hoy, 8:02 a. m.», «ayer, 6:15 p. m.», «hace 3 días» o «el 4 de noviembre» (con el año si es otro)."""
    if momento is None:
        return ""
    ahora = ahora or _reloj()
    dias = (ahora.date() - momento.date()).days
    if dias <= 0:
        return f"hoy, {hora_texto(momento)}"
    if dias == 1:
        return f"ayer, {hora_texto(momento)}"
    if dias < 30:
        return f"hace {dias} días"
    texto = f"el {momento.day} de {MESES[momento.month - 1]}"
    return texto if momento.year == ahora.year else f"{texto} de {momento.year}"


def dia_texto(fecha: str | None, referencia: str | None = None, ahora: datetime | None = None) -> str:
    """«5 de diciembre» (con el año si no es el de este año). Con `referencia` del mismo mes: solo «6»."""
    if not fecha:
        return ""
    try:
        d = datetime.strptime(fecha[:10], "%Y-%m-%d")
    except ValueError:
        return fecha
    if referencia:
        try:
            r = datetime.strptime(referencia[:10], "%Y-%m-%d")
            if (r.year, r.month) == (d.year, d.month):
                return str(d.day)
        except ValueError:
            pass
    anio = (ahora or _reloj()).year
    texto = f"{d.day} de {MESES[d.month - 1]}"
    return texto if d.year == anio else f"{texto} de {d.year}"


def _miles(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


def _momento_de(texto: str | None) -> datetime | None:
    if not texto:
        return None
    try:
        return datetime.strptime(texto[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


# ---------------------------------------------------------------------------------------------------------------------
# Lista de copias
# ---------------------------------------------------------------------------------------------------------------------
def _info(ruta: Path) -> dict | None:
    try:
        st = ruta.stat()
    except OSError:
        return None
    momento, motivo = None, "otra"
    m = NOMBRE.fullmatch(ruta.name)
    if m:
        try:
            momento = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
        except ValueError:
            momento = None
        motivo = m.group(3)
    conocido = momento is not None and motivo in MOTIVOS
    if momento is None:
        momento = datetime.fromtimestamp(st.st_mtime)
    return {"nombre": ruta.name, "tamano": st.st_size, "fecha": momento.strftime("%Y-%m-%d %H:%M"),
            "fecha_hora": momento.strftime("%Y-%m-%d %H:%M:%S"), "motivo": motivo,
            "motivo_texto": MOTIVOS.get(motivo, "Copia"), "valida": _parece_sqlite(ruta, st.st_size),
            "protegida": motivo in PROTEGIDOS, "_ruta": ruta, "_momento": momento, "_conocido": conocido}


def _infos(carpeta: Path) -> list[dict]:
    try:
        rutas = list(carpeta.glob(PATRON))
    except OSError:
        return []
    salida = [i for i in (_info(p) for p in rutas if p.is_file()) if i]
    salida.sort(key=lambda i: (i["_momento"], i["nombre"]), reverse=True)
    return salida


def _publico(info: dict) -> dict:
    return {k: v for k, v in info.items() if not k.startswith("_")}


def listar(settings: Settings) -> list[dict]:
    """Copias de la carpeta de respaldos, la mas reciente primero: {nombre, tamano, fecha 'AAAA-MM-DD HH:MM',
    fecha_hora, motivo, motivo_texto, valida, protegida}."""
    return [_publico(i) for i in _infos(settings.respaldos_dir)]


def mas_reciente(settings: Settings) -> dict | None:
    """La copia valida mas reciente (con _ruta y _momento), o None."""
    return next((i for i in _infos(settings.respaldos_dir) if i["valida"]), None)


def ruta_de_copia(settings: Settings, nombre: str) -> Path | None:
    """Ruta de una copia de la carpeta de respaldos por su nombre, o None si el nombre no es de una copia o no esta."""
    if not isinstance(nombre, str) or not re.fullmatch(r"contabilidad_[0-9A-Za-z_\-]+\.db", nombre):
        return None
    carpeta = settings.respaldos_dir.resolve()
    ruta = (carpeta / nombre).resolve()
    if ruta.parent != carpeta or not ruta.is_file():
        return None
    return ruta


# carpeta -> (marca de la carpeta, momento de la copia mas reciente o None)
_ultima_vista: dict[str, tuple[int, float | None]] = {}


def ultima(settings: Settings) -> float | None:
    """Momento (segundos, como st_mtime) de la copia de seguridad mas reciente, o None si no hay ninguna.

    La usa cada pantalla (pie de la barra lateral y del ingreso), asi que solo vuelve a recorrer la carpeta cuando esta
    cambia (se agrega o se borra una copia)."""
    carpeta = settings.respaldos_dir
    try:
        marca = carpeta.stat().st_mtime_ns
    except OSError:
        return None
    guardado = _ultima_vista.get(str(carpeta))
    if guardado is not None and guardado[0] == marca:
        return guardado[1]
    momentos = []
    for p in carpeta.glob(PATRON):
        try:
            momentos.append(p.stat().st_mtime)
        except OSError:
            pass
    valor = max(momentos) if momentos else None
    _ultima_vista[str(carpeta)] = (marca, valor)
    return valor


# ---------------------------------------------------------------------------------------------------------------------
# Rotacion
# ---------------------------------------------------------------------------------------------------------------------
def _sobrantes(infos: list[dict], ahora: datetime) -> list[dict]:
    """Copias que la rotacion borraria (ver el comienzo del archivo)."""
    propias = [i for i in infos if i["_conocido"]]
    borrar = [i for i in propias if not i["valida"] and not i["protegida"] and ahora - i["_momento"] > timedelta(days=2)]
    buenas = sorted((i for i in propias if i["valida"]), key=lambda i: (i["_momento"], i["nombre"]), reverse=True)
    if not buenas:
        return borrar
    referencia = buenas[-1]
    vistos: set[tuple] = set()
    for i in buenas:
        if i["protegida"] or i is referencia:
            continue
        momento = i["_momento"]
        edad = ahora - momento
        if edad < timedelta(days=2):
            continue
        if edad < timedelta(days=14):
            grupo: tuple = ("dia", momento.date())
        elif edad < timedelta(days=183):
            grupo = ("semana",) + tuple(momento.isocalendar()[:2])
        else:
            grupo = ("mes", momento.year, momento.month)
        if grupo in vistos:
            borrar.append(i)
        else:
            vistos.add(grupo)
    return borrar


def _podar(carpeta: Path) -> int:
    """Aplica la rotacion en una carpeta de copias. Devuelve cuantas borro. No lanza error."""
    n = 0
    try:
        for i in _sobrantes(_infos(carpeta), _reloj()):
            try:
                i["_ruta"].unlink()
                n += 1
            except OSError:
                pass
    except Exception as e:  # la rotacion nunca debe impedir una copia
        log.warning("No se pudo ordenar la carpeta de copias %s: %s", carpeta, e)
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Hacer una copia
# ---------------------------------------------------------------------------------------------------------------------
def _reservar(carpeta: Path, motivo: str, momento: datetime) -> tuple[Path, Path]:
    """(nombre final, .tmp reservado) para una copia nueva. El .tmp se crea de forma exclusiva: dos copias en el mismo
    segundo no chocan."""
    marca = momento.strftime("%Y%m%d_%H%M%S")
    n = 1
    while True:
        destino = carpeta / f"contabilidad_{marca}_{motivo}{'' if n == 1 else f'_{n}'}.db"
        temporal = destino.with_name(destino.name + ".tmp")
        if not destino.exists():
            try:
                os.close(os.open(temporal, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return destino, temporal
            except FileExistsError:
                pass
        n += 1


def _volcar(origen: Path, destino: Path) -> None:
    """Copia completa de `origen` en `destino` con la API de copia de SQLite, en modo DELETE, revisada."""
    if not origen.is_file():
        raise ErrorCopia("Todavía no hay datos para copiar.")
    fuente = sqlite3.connect(str(origen), timeout=15)
    try:
        copia = sqlite3.connect(str(destino))
        try:
            fuente.backup(copia)
            copia.execute("PRAGMA journal_mode = DELETE")
            revision = copia.execute("PRAGMA quick_check").fetchone()[0]
            tablas = {r[0] for r in copia.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            copia.close()
    finally:
        fuente.close()
    if revision != "ok":
        raise ErrorCopia("La copia salió dañada (no pasó la revisión de la base de datos).")
    if "movimientos" not in tablas:
        raise ErrorCopia("La copia salió incompleta (no tiene la tabla de movimientos).")


def _anotar_fallo(settings: Settings, que: str, error: BaseException) -> None:
    """Deja copia_fallida en la bitacora (si la base responde). No lanza error."""
    if not settings.db_path.is_file():
        return
    try:
        conn = db.conectar(settings.db_path)
        try:
            with db.transaccion(conn):
                db.bitacora(conn, None, "copia_fallida", "copia", None, f"{que}: {_texto_error(error)}"[:500])
        finally:
            conn.close()
    except Exception as e:
        log.warning("No se pudo anotar en la bitácora que falló una copia: %s", e)


QUE_COPIA = {"automatico": "copia automática", "cierre": "copia al cerrar la caja", "manual": "copia hecha a mano",
             "antes-de-restaurar": "copia antes de recuperar otra", "paquete": "copia para descargar"}


def crear(settings: Settings, motivo: str = "manual", *, externa: bool = True) -> Path:
    """Copia completa de la base en la carpeta de respaldos. Devuelve la ruta de la copia.

    Si algo falla no queda ningun archivo con nombre de copia, la bitacora dice copia_fallida y se lanza ErrorCopia
    con la frase. Con `externa`, despues se guarda tambien en la carpeta de la segunda copia (en segundo plano)."""
    if motivo not in MOTIVOS:
        raise ValueError(f"Motivo de copia desconocido: {motivo}")
    carpeta = settings.respaldos_dir
    temporal: Path | None = None
    try:
        if not settings.db_path.is_file():
            raise ErrorCopia("Todavía no hay datos para copiar.")
        carpeta.mkdir(parents=True, exist_ok=True)
        destino, temporal = _reservar(carpeta, motivo, _reloj())
        _volcar(settings.db_path, temporal)
        os.replace(temporal, destino)
    except Exception as e:
        _borrar(temporal)
        _anotar_fallo(settings, QUE_COPIA.get(motivo, "copia"), e)
        if isinstance(e, ErrorCopia):
            raise
        raise ErrorCopia(f"No se pudo guardar la copia de seguridad: {_texto_error(e)}. Revise que haya espacio "
                         f"en el disco y que se pueda escribir en «{carpeta}».") from e
    _podar(carpeta)
    if externa:
        try:
            iniciar_segunda_copia(settings, destino)
        except Exception as e:  # la copia local ya quedo
            log.warning("No se pudo empezar la segunda copia: %s", e)
    return destino


def _automatica_activa(settings: Settings) -> bool:
    try:
        conn = db.conectar(settings.db_path)
        try:
            return (db.get_config(conn, "respaldo_automatico", "si") or "si") != "no"
        finally:
            conn.close()
    except Exception:
        return True


def automatico_si_corresponde(settings: Settings, horas: float = 20) -> Path | None:
    """Copia al abrir el programa si la ultima copia valida tiene mas de `horas` (main.py la llama si la copia
    automatica esta activa). Antes limpia datos/temp. Si la copia local esta al dia pero la segunda copia no, empieza
    la segunda copia. Si la copia falla: copia_fallida en la bitacora y ErrorCopia.
    Una base sin ninguna persona (el primer uso no ha terminado) no se copia: no tiene nada que guardar, y una copia
    vacia haria creer en la barra que ya hay copia de hoy (y la primera de verdad esperaria hasta el dia siguiente)."""
    limpiar_temp(settings, al_arrancar=True)
    if not settings.db_path.exists() or _sin_personas(settings):
        return None
    reciente = mas_reciente(settings)
    if reciente and (_reloj() - reciente["_momento"]).total_seconds() < horas * 3600:
        _segunda_si_atrasada(settings, reciente)
        return None
    return crear(settings, "automatico")


def _sin_personas(settings: Settings) -> bool:
    try:
        c = sqlite3.connect(f"file:{settings.db_path}?mode=ro", uri=True)
        try:
            return c.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone() is None
        finally:
            c.close()
    except sqlite3.Error:            # si no se puede leer, que lo intente la copia (y deje copia_fallida si falla)
        return False


def copia_tras_cierre(settings: Settings) -> Path | None:
    """La llama la caja despues de cerrar el dia: copia local en el momento (pocos cientos de milisegundos) y la segunda
    copia en segundo plano. Respeta la casilla de copia automatica. Nunca lanza error: si falla queda copia_fallida en
    la bitacora y Pendientes lo avisa."""
    try:
        if not _automatica_activa(settings):
            return None
        return crear(settings, "cierre")
    except Exception as e:
        log.warning("No se pudo hacer la copia de seguridad después de cerrar la caja: %s", e)
        return None


# ---------------------------------------------------------------------------------------------------------------------
# Segunda copia (fuera de este computador)
# ---------------------------------------------------------------------------------------------------------------------
_NUBES = ("onedrive", "google drive", "googledrive", "dropbox", "icloud", "mega")


def _es_nube(ruta: Path) -> bool:
    texto = str(ruta).lower()
    return any(n in texto for n in _NUBES)


def mismo_disco(settings: Settings, ruta: Path) -> bool:
    """True si la carpeta esta en el mismo disco que los datos (y no es una carpeta sincronizada con la nube)."""
    try:
        return (Path(ruta).resolve().drive.lower() == settings.data_dir.resolve().drive.lower()
                and not _es_nube(Path(ruta)))
    except OSError:
        return False


def validar_carpeta_externa(settings: Settings, ruta: str) -> Path:
    """Revisa la carpeta de la segunda copia escribiendo, leyendo y borrando un archivo de prueba. Devuelve la ruta
    completa; ErrorCopia con la frase si no sirve."""
    texto = claves_config.normalizar("carpeta_respaldo_externo", ruta or "")
    if not texto:
        raise ErrorCopia("Elija la carpeta donde se guardará la segunda copia.")
    p = Path(texto)
    if not p.is_absolute() or not p.drive:
        raise ErrorCopia("Escriba la ruta completa de la carpeta, por ejemplo E:\\Copias.")
    if not p.is_dir():
        raise ErrorCopia(f"No se encuentra la carpeta «{texto}». Si es una memoria o un disco, conéctelo y vuelva a "
                         "intentarlo.")
    real = p.resolve()
    if real.name.lower() == CARPETA_EXTERNA.lower() and real.parent != real:
        real = real.parent          # eligio la carpeta que crea el programa: se guarda la de afuera
    datos = settings.data_dir.resolve()
    if real == datos or datos in real.parents:
        raise ErrorCopia("Esa carpeta está dentro de los datos del programa: si el computador se daña, se perdería "
                         "con ellos. Elija una memoria USB, un disco externo o una carpeta sincronizada con la nube.")
    prueba = real / f".prueba-contabilidad-{uuid.uuid4().hex[:8]}.tmp"
    contenido = f"Prueba de escritura de la contabilidad {datetime.now():%Y-%m-%d %H:%M:%S}".encode()
    try:
        prueba.write_bytes(contenido)
        if prueba.read_bytes() != contenido:
            raise OSError("lo que se leyó no coincide con lo que se escribió")
    except OSError as e:
        raise ErrorCopia(f"No se pudo guardar un archivo de prueba en «{real}»: {_texto_error(e)}. Elija otra carpeta "
                         "o revise que la memoria no esté protegida contra escritura.") from e
    finally:
        try:
            prueba.unlink(missing_ok=True)
        except OSError:
            pass
    return real


def carpeta_externa(conn: sqlite3.Connection) -> str:
    return claves_config.leer(conn, "carpeta_respaldo_externo").strip()


def _carpeta_externa_de(settings: Settings) -> str:
    conn = db.conectar(settings.db_path)
    try:
        return carpeta_externa(conn)
    finally:
        conn.close()


def guardar_carpeta_externa(settings: Settings, conn: sqlite3.Connection, ruta: str, usuario_id: int | None) -> Path:
    """Valida y guarda la carpeta de la segunda copia (bitacora carpeta_copias)."""
    real = validar_carpeta_externa(settings, ruta)
    with db.transaccion(conn):
        antes = carpeta_externa(conn)
        db.set_config(conn, "carpeta_respaldo_externo", claves_config.normalizar("carpeta_respaldo_externo", str(real)))
        if antes != str(real):
            db.set_config(conn, "respaldo_externo_ultimo", "")
        db.bitacora(conn, usuario_id, "carpeta_copias", "config", None,
                    f"«{real}»" + (f" (antes «{antes}»)" if antes and antes != str(real) else ""))
    return real


def quitar_carpeta_externa(conn: sqlite3.Connection, usuario_id: int | None) -> None:
    with db.transaccion(conn):
        antes = carpeta_externa(conn)
        db.set_config(conn, "carpeta_respaldo_externo", "")
        db.set_config(conn, "respaldo_externo_ultimo", "")
        db.bitacora(conn, usuario_id, "carpeta_copias", "config", None,
                    "sin segunda copia" + (f" (antes «{antes}»)" if antes else ""))


def _copiar_archivo(origen: Path, destino: Path) -> None:
    """Copia por un .tmp que despues toma el nombre: nunca queda un archivo a medias con el nombre final."""
    temporal = destino.with_name(destino.name + ".tmp")
    try:
        shutil.copy2(origen, temporal)
        os.replace(temporal, destino)
    except BaseException:
        try:
            temporal.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _sincronizar_soportes(origen: Path, destino: Path, trabajo: "_Trabajo | None" = None) -> int:
    """Copia a `destino` los soportes que falten o que cambiaron de tamano. Nunca borra nada alla."""
    if not origen.is_dir():
        return 0
    archivos = [p for p in origen.rglob("*") if p.is_file() and not p.name.endswith(".tmp")]
    if trabajo:
        trabajo.total, trabajo.hechos = len(archivos), 0
    copiados = 0
    for i, p in enumerate(archivos, 1):
        q = destino / p.relative_to(origen)
        try:
            tamano = p.stat().st_size
            if not (q.is_file() and q.stat().st_size == tamano):
                q.parent.mkdir(parents=True, exist_ok=True)
                _copiar_archivo(p, q)
                copiados += 1
        except FileNotFoundError:      # se borro mientras tanto (paso a la papelera)
            pass
        if trabajo:
            trabajo.hechos = i
    return copiados


def _revisar_archivo_copia(ruta: Path) -> None:
    if not _parece_sqlite(ruta):
        raise ErrorCopia("La copia no quedó bien escrita en la carpeta externa.")
    conn = sqlite3.connect(str(ruta))
    try:
        revision = conn.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        conn.close()
    if revision != "ok":
        raise ErrorCopia("La copia no quedó bien escrita en la carpeta externa.")


def copiar_a_externo(settings: Settings, copia: Path | None = None, *, trabajo: "_Trabajo | None" = None) -> dict:
    """Guarda `copia` (o la copia valida mas reciente) y los soportes nuevos en la carpeta de la segunda copia.

    Nunca lanza error. Devuelve {"resultado": "ok" | "sin_carpeta" | "no_conectada" | "error", "mensaje", ...}. Un error
    de verdad (no una memoria desconectada) queda en la bitacora como copia_fallida «segunda copia: ...»."""
    try:
        carpeta = _carpeta_externa_de(settings)
        if not carpeta:
            return {"resultado": "sin_carpeta", "mensaje": "Todavía no ha elegido dónde guardar la segunda copia."}
        raiz = Path(carpeta)
        if not raiz.is_dir():
            return {"resultado": "no_conectada", "carpeta": carpeta,
                    "mensaje": f"No se encuentra «{carpeta}». Si es una memoria o un disco, conéctelo y vuelva a "
                               "intentarlo."}
        if copia is None or not Path(copia).is_file():
            reciente = mas_reciente(settings)
            if reciente is None:
                return {"resultado": "error", "mensaje": "Todavía no hay ninguna copia para guardar."}
            copia = reciente["_ruta"]
        copia = Path(copia)
        destino = raiz / CARPETA_EXTERNA
        destino.mkdir(exist_ok=True)
        objetivo = destino / copia.name
        if not (objetivo.is_file() and objetivo.stat().st_size == copia.stat().st_size):
            _copiar_archivo(copia, objetivo)
            try:
                _revisar_archivo_copia(objetivo)
            except BaseException:
                _borrar(objetivo)
                raise
        soportes = _sincronizar_soportes(settings.adjuntos_dir, destino / CARPETA_SOPORTES, trabajo)
        _podar(destino)
        momento = _reloj().strftime("%Y-%m-%d %H:%M:%S")
        conn = db.conectar(settings.db_path)
        try:
            with db.transaccion(conn):
                if carpeta_externa(conn) == carpeta:     # si la cambiaron mientras tanto, no se anota
                    db.set_config(conn, "respaldo_externo_ultimo", momento)
        finally:
            conn.close()
        return {"resultado": "ok", "carpeta": str(destino), "copia": objetivo.name, "soportes": soportes,
                "momento": momento, "mensaje": f"Segunda copia guardada en «{destino}»."}
    except Exception as e:
        log.warning("No se pudo guardar la segunda copia: %s", e)
        _anotar_fallo(settings, "segunda copia", e)
        return {"resultado": "error", "mensaje": f"No se pudo guardar la segunda copia: {_texto_error(e)}."}


class _Trabajo:
    """Segunda copia en curso (en un hilo aparte)."""

    def __init__(self) -> None:
        self.estado = "en_curso"            # en_curso | listo | error
        self.inicio = _reloj()
        self.fin: datetime | None = None
        self.hechos = 0
        self.total = 0
        self.resultado: dict | None = None
        self.otra_vez = False
        self.hilo: threading.Thread | None = None

    def como_dict(self) -> dict:
        r = self.resultado or {}
        return {"estado": self.estado, "inicio": self.inicio.strftime("%Y-%m-%d %H:%M:%S"),
                "fin": self.fin.strftime("%Y-%m-%d %H:%M:%S") if self.fin else None,
                "hechos": self.hechos, "total": self.total, "resultado": r.get("resultado"),
                "mensaje": r.get("mensaje", ""), "soportes": r.get("soportes", 0)}


_trabajos: dict[str, _Trabajo] = {}
_candado_trabajos = threading.Lock()


def _correr_segunda_copia(settings: Settings, trabajo: _Trabajo, copia: Path | None) -> None:
    while True:
        try:
            resultado = copiar_a_externo(settings, copia, trabajo=trabajo)
        except Exception as e:      # copiar_a_externo no lanza; esto es por si acaso
            resultado = {"resultado": "error", "mensaje": f"No se pudo guardar la segunda copia: {_texto_error(e)}."}
        with _candado_trabajos:
            if trabajo.otra_vez:
                trabajo.otra_vez, copia = False, None
                continue
            trabajo.resultado = resultado
            trabajo.estado = "listo" if resultado.get("resultado") == "ok" else "error"
            trabajo.fin = _reloj()
            return


def iniciar_segunda_copia(settings: Settings, copia: Path | None = None) -> bool:
    """Empieza la segunda copia en segundo plano. False si no hay carpeta elegida. Si ya hay una en curso, al terminar
    hace otra con la copia mas reciente."""
    if not _carpeta_externa_de(settings):
        return False
    clave = str(settings.data_dir)
    with _candado_trabajos:
        actual = _trabajos.get(clave)
        if actual and actual.estado == "en_curso":
            actual.otra_vez = True
            return True
        trabajo = _Trabajo()
        _trabajos[clave] = trabajo
        trabajo.hilo = threading.Thread(target=_correr_segunda_copia, args=(settings, trabajo, copia),
                                        name="segunda-copia", daemon=True)
        trabajo.hilo.start()
    return True


def estado_trabajo(settings: Settings) -> dict | None:
    """La segunda copia en curso o la ultima (si termino hace menos de 10 minutos), o None."""
    trabajo = _trabajos.get(str(settings.data_dir))
    if trabajo is None:
        return None
    if trabajo.estado != "en_curso" and trabajo.fin and _reloj() - trabajo.fin > timedelta(minutes=10):
        return None
    return trabajo.como_dict()


def esperar_segunda_copia(settings: Settings, segundos: float = 30) -> dict | None:
    """Espera a que termine la segunda copia en curso (para las pruebas y para cerrar el programa)."""
    trabajo = _trabajos.get(str(settings.data_dir))
    if trabajo and trabajo.hilo:
        trabajo.hilo.join(segundos)
    return estado_trabajo(settings)


def _segunda_si_atrasada(settings: Settings, reciente: dict) -> None:
    """Si la segunda copia es mas vieja que la ultima copia local, la empieza (no lanza error)."""
    try:
        conn = db.conectar(settings.db_path)
        try:
            carpeta = carpeta_externa(conn)
            ultimo = _momento_de(claves_config.leer(conn, "respaldo_externo_ultimo"))
        finally:
            conn.close()
        if carpeta and Path(carpeta).is_dir() and (ultimo is None or ultimo < reciente["_momento"]):
            iniciar_segunda_copia(settings, reciente["_ruta"])
    except Exception as e:
        log.warning("No se pudo revisar la segunda copia: %s", e)


# ---------------------------------------------------------------------------------------------------------------------
# Descargar todo (datos y soportes) y datos/temp
# ---------------------------------------------------------------------------------------------------------------------
def tamano_soportes(settings: Settings) -> tuple[int, int]:
    """(cantidad, bytes) de los soportes."""
    n = total = 0
    carpeta = settings.adjuntos_dir
    if carpeta.is_dir():
        for p in carpeta.rglob("*"):
            try:
                if p.is_file():
                    n += 1
                    total += p.stat().st_size
            except OSError:
                pass
    return n, total


def limpiar_temp(settings: Settings, *, al_arrancar: bool = False) -> int:
    """Borra de datos/temp lo que dejaron las copias (al arrancar, todo; si no, lo de mas de 10 minutos) y cualquier
    archivo de mas de un dia. Un archivo abierto (una descarga en curso) no se puede borrar y se deja. No lanza error."""
    carpeta = settings.temp_dir
    n = 0
    try:
        if not carpeta.is_dir():
            return 0
        ahora = time.time()
        for p in carpeta.iterdir():
            try:
                if not p.is_file():
                    continue
                edad = ahora - p.stat().st_mtime
                propio = p.name.startswith(_TEMPORALES)
                if (propio and (al_arrancar or edad > 600)) or edad > 86400:
                    p.unlink()
                    n += 1
            except OSError:
                pass
    except OSError as e:
        log.warning("No se pudo limpiar la carpeta temporal: %s", e)
    return n


def paquete_completo(settings: Settings) -> Path:
    """ZIP con una copia de la base y todos los soportes, para guardar en una memoria o en la nube. Queda en
    datos/temp (la ruta que lo envia lo borra al terminar); la copia de la base que usa no queda en ninguna parte."""
    limpiar_temp(settings)
    carpeta = settings.temp_dir
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = _reloj().strftime("%Y%m%d_%H%M%S")
    base = carpeta / f"paquete_{marca}_{uuid.uuid4().hex[:8]}.db"
    destino = carpeta / f"respaldo_completo_{marca}.zip"
    n = 2
    while destino.exists():
        destino = carpeta / f"respaldo_completo_{marca}_{n}.zip"
        n += 1
    try:
        _volcar(settings.db_path, base)
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(base, "contabilidad.db")
            z.writestr("LEAME.txt", LEAME)
            adjuntos = settings.adjuntos_dir
            if adjuntos.is_dir():
                for archivo in sorted(adjuntos.rglob("*")):
                    if archivo.is_file() and not archivo.name.endswith(".tmp"):
                        tipo = zipfile.ZIP_STORED if archivo.suffix.lower() in _YA_COMPRIMIDOS else zipfile.ZIP_DEFLATED
                        z.write(archivo, (PurePosixPath("adjuntos") / archivo.relative_to(adjuntos).as_posix()).as_posix(),
                                compress_type=tipo)
    except Exception as e:
        _borrar(destino)
        if isinstance(e, ErrorCopia):
            raise
        raise ErrorCopia(f"No se pudo preparar el archivo para descargar: {_texto_error(e)}.") from e
    finally:
        _borrar(base)
    return destino


# ---------------------------------------------------------------------------------------------------------------------
# Revisar una copia y compararla con los datos de hoy
# ---------------------------------------------------------------------------------------------------------------------
def _resumen_base(conn: sqlite3.Connection) -> dict:
    """Cifras de una base para comparar: movimientos, desde, hasta, ultimo id, huella de la bitacora..."""
    tablas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    r = conn.execute("SELECT COUNT(*), MIN(fecha), MAX(fecha), MAX(id) FROM movimientos").fetchone()
    salida = {"movimientos": r[0] or 0, "desde": r[1], "hasta": r[2], "max_movimiento": r[3] or 0,
              "max_bitacora": 0, "huella": None, "ultimo_cambio": None, "usuarios": [], "negocio": ""}
    marcas = []
    for sql in ("SELECT MAX(creado_en) FROM movimientos", "SELECT MAX(modificado_en) FROM movimientos"):
        try:
            v = conn.execute(sql).fetchone()[0]
            if v:
                marcas.append(str(v)[:19])
        except sqlite3.Error:
            pass
    if "bitacora" in tablas:
        b = conn.execute("SELECT MAX(id), MAX(fecha_hora) FROM bitacora").fetchone()
        salida["max_bitacora"] = b[0] or 0
        if b[1]:
            marcas.append(str(b[1])[:19])
        primera = conn.execute("SELECT id, fecha_hora, accion FROM bitacora ORDER BY id LIMIT 1").fetchone()
        if primera:
            salida["huella"] = f"{primera[0]}|{primera[1]}|{primera[2]}"
    salida["ultimo_cambio"] = max(marcas) if marcas else None
    if "usuarios" in tablas:
        salida["usuarios"] = [f[0] for f in conn.execute(
            "SELECT usuario FROM usuarios WHERE activo = 1 ORDER BY rol, usuario")]
    if "config" in tablas:
        v = conn.execute("SELECT valor FROM config WHERE clave = 'nombre_negocio'").fetchone()
        salida["negocio"] = (v[0] if v and v[0] else "") or ""
    return salida


def _revisar_base(ruta: Path) -> dict:
    """Revisa una base (ya copiada a datos/temp): integridad, tablas, version. ErrorCopia si no sirve."""
    conn = sqlite3.connect(str(ruta))
    try:
        try:
            conn.execute("PRAGMA journal_mode = DELETE")      # incorpora el -wal si la copia lo traia
            revision = conn.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.DatabaseError as e:
            raise ErrorCopia("Ese archivo está dañado o no es una copia de la contabilidad.") from e
        if revision != "ok":
            raise ErrorCopia("La copia está dañada: no pasó la revisión de la base de datos. Elija otra copia.")
        tablas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if not {"movimientos", "usuarios", "config"} <= tablas:
            raise ErrorCopia("Ese archivo no es una copia de la contabilidad de este programa.")
        migraciones = db.revisar_migraciones(conn)
        if migraciones["desconocidas"]:
            raise ErrorCopia("Esta copia es de una versión más nueva del programa. Para recuperarla, primero instale "
                             "esa versión.")
        info = _resumen_base(conn)
        info["version"] = migraciones["version"]
        info["anterior"] = bool(migraciones["pendientes"])
        return info
    finally:
        conn.close()


def _preparar(settings: Settings, ruta: Path) -> tuple[Path, dict]:
    """Copia la copia (o la saca del ZIP) a datos/temp y la revisa. (ruta temporal, resumen). El llamador borra la
    temporal. ErrorCopia si no sirve."""
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorCopia("No se encuentra el archivo de la copia. Si está en una memoria, revise que siga conectada.")
    carpeta = settings.temp_dir
    carpeta.mkdir(parents=True, exist_ok=True)
    temporal = carpeta / f"revisar_{uuid.uuid4().hex[:12]}.db"
    trae_soportes = 0
    try:
        if ruta.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(ruta) as z:
                    try:
                        miembro = z.getinfo("contabilidad.db")
                    except KeyError:
                        raise ErrorCopia("Ese archivo comprimido no trae una copia de la contabilidad (le falta "
                                         "contabilidad.db).") from None
                    with z.open(miembro) as f, open(temporal, "wb") as salida:
                        shutil.copyfileobj(f, salida, 1024 * 1024)
                    trae_soportes = sum(1 for n in z.namelist() if n.startswith("adjuntos/") and not n.endswith("/"))
            except zipfile.BadZipFile as e:
                raise ErrorCopia("El archivo comprimido está dañado. Elija otra copia.") from e
        else:
            if not _parece_sqlite(ruta):
                raise ErrorCopia("Ese archivo no es una copia de seguridad de este programa. Elija un archivo que "
                                 "empiece por «contabilidad_» y termine en .db, o el .zip de «Descargar todo».")
            shutil.copyfile(ruta, temporal)
            wal = Path(f"{ruta}-wal")
            if wal.is_file() and wal.stat().st_size > 0:
                shutil.copyfile(wal, Path(f"{temporal}-wal"))
            soportes = ruta.parent / CARPETA_SOPORTES
            if soportes.is_dir():
                trae_soportes = sum(1 for p in soportes.rglob("*") if p.is_file())
        info = _revisar_base(temporal)
    except ErrorCopia:
        _borrar(temporal)
        raise
    except (OSError, sqlite3.Error) as e:
        _borrar(temporal)
        raise ErrorCopia(f"No se pudo leer la copia: {_texto_error(e)}.") from e
    m = NOMBRE.fullmatch(ruta.name)
    momento = None
    if m:
        try:
            momento = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
        except ValueError:
            momento = None
    if momento is None:
        momento = datetime.fromtimestamp(ruta.stat().st_mtime)
    info.update(nombre=ruta.name, ruta=str(ruta), tamano=ruta.stat().st_size,
                fecha_copia=momento.strftime("%Y-%m-%d %H:%M:%S"), cuando=cuando(momento),
                soportes=trae_soportes, es_zip=ruta.suffix.lower() == ".zip")
    return temporal, info


def revisar(settings: Settings, ruta: Path) -> dict:
    """Revisa una copia (.db, o .zip de «Descargar todo») sin tocar los datos. Resumen o ErrorCopia."""
    temporal, info = _preparar(settings, ruta)
    _borrar(temporal)
    return info


# Acciones de la bitacora que no cambian datos (para contar lo que se perderia)
SIN_CAMBIOS = ("iniciar_sesion", "cerrar_sesion", "inicio_fallido", "cambio_de_persona", "descargar_copia",
               "descargar_paquete", "copia_manual", "copia_fallida", "clave_equivocada", "restablecer_clave_pedido",
               "restablecer_clave_fallido", "exportar", "imprimir")


def comparar(settings: Settings, info: dict) -> dict:
    """Lo que pasaria al recuperar la copia `info` (de revisar): textos y lo que se perderia."""
    conn = db.conectar(settings.db_path)
    try:
        hoy = _resumen_base(conn)
        mismo = bool(info.get("huella")) and info.get("huella") == hoy.get("huella")
        perdidos = cambios = 0
        ejemplos: list[dict] = []
        if mismo:
            perdidos = db.escalar(conn, "SELECT COUNT(*) FROM movimientos WHERE id > ?",
                                  (info.get("max_movimiento") or 0,), 0)
            marcas = ",".join("?" * len(SIN_CAMBIOS))
            filas = db.filas(conn, f"""SELECT b.*, u.nombre AS usuario FROM bitacora b
                                       LEFT JOIN usuarios u ON u.id = b.usuario_id
                                       WHERE b.id > ? AND b.accion NOT IN ({marcas}) ORDER BY b.id DESC""",
                             (info.get("max_bitacora") or 0, *SIN_CAMBIOS))
            nuevos = info.get("max_movimiento") or 0
            cambios = sum(1 for f in filas if not (f["accion"] == "crear" and f["entidad"] == "movimiento"
                                                   and (f["entidad_id"] or 0) > nuevos))
            from . import historial
            try:
                ejemplos = [{"fecha_hora": i["fecha_hora"], "cuando": i["cuando"], "usuario": i["usuario"],
                             "frase": i["frase"]} for i in historial.contar(conn, filas[:5])]
            except Exception as e:   # una frase rara no debe impedir recuperar
                log.warning("No se pudieron contar los cambios que se perderían: %s", e)
    finally:
        conn.close()
    n_copia, n_hoy = info.get("movimientos") or 0, hoy["movimientos"] or 0
    if n_copia:
        texto = f"La copia llega hasta el {dia_texto(info.get('hasta'))} con {_miles(n_copia)} " \
                f"{'movimiento' if n_copia == 1 else 'movimientos'}"
    else:
        texto = "La copia no tiene movimientos"
    if n_hoy:
        texto += f"; hoy hay {_miles(n_hoy)} hasta el {dia_texto(hoy.get('hasta'), info.get('hasta'))}"
    else:
        texto += "; hoy no hay movimientos"
    def se_perderia(n: int) -> str:
        return "se perdería" if n == 1 else "se perderían"

    if mismo:
        texto += f": {se_perderia(perdidos)} {_miles(perdidos)}." if perdidos else "."
    else:
        texto += "."
    if not mismo and n_hoy:
        perdida = ("Esta copia es de otros datos (de otro computador o de antes de empezar de nuevo): todo lo que hay "
                   "hoy se reemplaza por lo de la copia.")
    elif perdidos and cambios:
        perdida = (f"Se perderían {_miles(perdidos)} {'movimiento registrado' if perdidos == 1 else 'movimientos registrados'} "
                   f"después de la copia y {_miles(cambios)} {'cambio más' if cambios == 1 else 'cambios más'}.")
    elif perdidos:
        perdida = (f"{se_perderia(perdidos).capitalize()} {_miles(perdidos)} "
                   f"{'movimiento registrado' if perdidos == 1 else 'movimientos registrados'} después de la copia.")
    elif cambios:
        perdida = (f"{se_perderia(cambios).capitalize()} {_miles(cambios)} "
                   f"{'cambio hecho' if cambios == 1 else 'cambios hechos'} después "
                   "de la copia (correcciones, anulaciones, cierres u otros).")
    else:
        perdida = ""
    return {"texto": texto, "perdida": perdida, "perdidos": perdidos, "cambios": cambios, "mismo_origen": mismo,
            "ejemplos": ejemplos, "hoy": {k: hoy[k] for k in ("movimientos", "desde", "hasta", "ultimo_cambio")},
            "copia": {k: info.get(k) for k in ("movimientos", "desde", "hasta", "ultimo_cambio", "fecha_copia",
                                               "cuando", "nombre", "version", "anterior", "soportes", "es_zip",
                                               "usuarios", "negocio")}}


# ---------------------------------------------------------------------------------------------------------------------
# Recuperar una copia
# ---------------------------------------------------------------------------------------------------------------------
_candado_recuperar = threading.Lock()
# carpeta de datos -> (nombre de la copia de antes, momento, usuario que recupero, nombre de la copia que se puso)
_para_deshacer: dict[str, tuple[str, datetime, str, str]] = {}


def _tiene_algo(db_path: Path) -> bool:
    """True si la base tiene usuarios o movimientos (si no se puede leer, se supone que si)."""
    try:
        conn = sqlite3.connect(str(db_path), timeout=15)
        try:
            usuarios = conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
            movimientos = conn.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0]
            return bool(usuarios or movimientos)
        finally:
            conn.close()
    except sqlite3.Error:
        return True


def _guardar_estado_actual(settings: Settings) -> Path | None:
    """Copia del estado de hoy antes de recuperar otra (antes-de-restaurar). Si la base esta tan danada que la API de
    SQLite no la copia, se copia el archivo tal cual. ErrorCopia si no se pudo guardar de ninguna forma.

    Se llama con la base ya tomada por la recuperacion (ver _sobrescribir): no escribe en la bitacora (esperaria a que
    la base se libere); si falla, recuperar() anota copia_fallida despues."""
    if not settings.db_path.is_file() or not _tiene_algo(settings.db_path):
        return None
    temporal = None
    try:
        settings.respaldos_dir.mkdir(parents=True, exist_ok=True)
        destino, temporal = _reservar(settings.respaldos_dir, "antes-de-restaurar", _reloj())
        _volcar(settings.db_path, temporal)
        os.replace(temporal, destino)
        return destino
    except Exception as e:
        _borrar(temporal)
        log.warning("Copia antes de recuperar con la API de SQLite falló (%s); se copia el archivo tal cual", e)
    temporal = None
    try:
        destino, temporal = _reservar(settings.respaldos_dir, "antes-de-restaurar", _reloj())
        shutil.copyfile(settings.db_path, temporal)
        wal = Path(f"{settings.db_path}-wal")
        if wal.is_file() and wal.stat().st_size:
            shutil.copyfile(wal, Path(f"{destino}-wal"))
        os.replace(temporal, destino)
        return destino
    except OSError as e:
        _borrar(temporal)
        raise ErrorCopia("No se pudo guardar el estado de hoy antes de recuperar la copia, así que no se cambió nada. "
                         f"Detalle: {_texto_error(e)}.") from e


def _config_de_este_computador(settings: Settings) -> dict[str, str]:
    try:
        conn = sqlite3.connect(str(settings.db_path), timeout=15)
        try:
            marcas = ",".join("?" * len(CLAVES_DE_ESTE_COMPUTADOR))
            return {k: v for k, v in conn.execute(f"SELECT clave, valor FROM config WHERE clave IN ({marcas})",
                                                  CLAVES_DE_ESTE_COMPUTADOR) if v is not None}
        finally:
            conn.close()
    except sqlite3.Error:
        return {}


def _sobrescribir(db_path: Path, fuente: Path, antes: Callable[[], object] | None = None) -> object:
    """Pone el contenido de `fuente` en la base abierta con la API de copia de SQLite (las demas conexiones ven los datos
    nuevos en su siguiente consulta). Si el tamano de pagina no coincide (la base esta en WAL), se ajusta la fuente.

    Con `antes` (revision RCO-01): la copia va de a una pagina. Despues del primer paso la base ya esta tomada para
    escribir y todavia no cambio nada que otros vean: ahi se llama antes() (la copia del estado de hoy), que guarda
    exactamente lo que se va a reemplazar. Quien quiera escribir en ese momento espera a que termine la recuperacion y
    su cambio queda en los datos recuperados: nada se confirma en medio. Si antes() lanza un error, la copia se
    abandona y la base queda como estaba. Devuelve lo que devolvio antes()."""
    hecho: list = []
    origen = sqlite3.connect(str(fuente))
    try:
        destino = sqlite3.connect(str(db_path), timeout=30)
        try:
            destino.execute("PRAGMA busy_timeout = 30000")
            pagina = destino.execute("PRAGMA page_size").fetchone()[0]
            if origen.execute("PRAGMA page_size").fetchone()[0] != pagina:
                origen.execute(f"PRAGMA page_size = {int(pagina)}")
                origen.execute("VACUUM")
            if antes is None:
                origen.backup(destino)
            else:
                if origen.execute("PRAGMA page_count").fetchone()[0] < 2:
                    raise ErrorCopia("La copia está vacía: no tiene datos para recuperar.")

                def progreso(estado: int, restantes: int, total: int) -> None:
                    # estado OK: el paso copio una pagina y la base sigue tomada (BUSY/LOCKED: todavia no la tiene)
                    if not hecho and estado == sqlite3.SQLITE_OK:
                        hecho.append(antes())

                origen.backup(destino, pages=1, progress=progreso)
            try:
                destino.execute("PRAGMA wal_checkpoint(PASSIVE)")
            except sqlite3.Error:
                pass
        finally:
            destino.close()
    finally:
        origen.close()
    return hecho[0] if hecho else None


def _traer_soportes(settings: Settings, ruta: Path) -> int:
    """Trae los soportes que falten: del ZIP (adjuntos/...) o de la carpeta soportes/ junto a la copia. Nunca
    reemplaza uno que ya este. No lanza error."""
    destino = settings.adjuntos_dir.resolve()
    n = 0
    try:
        destino.mkdir(parents=True, exist_ok=True)
        if ruta.suffix.lower() == ".zip":
            with zipfile.ZipFile(ruta) as z:
                for nombre in z.namelist():
                    if not nombre.startswith("adjuntos/") or nombre.endswith("/"):
                        continue
                    partes = PurePosixPath(nombre[len("adjuntos/"):]).parts
                    if not partes or any(p in ("", ".", "..") or ":" in p or "\\" in p for p in partes):
                        continue
                    objetivo = destino.joinpath(*partes).resolve()
                    if destino not in objetivo.parents or objetivo.exists():
                        continue
                    objetivo.parent.mkdir(parents=True, exist_ok=True)
                    temporal = objetivo.with_name(objetivo.name + ".tmp")
                    with z.open(nombre) as f, open(temporal, "wb") as salida:
                        shutil.copyfileobj(f, salida, 1024 * 1024)
                    os.replace(temporal, objetivo)
                    n += 1
        else:
            origen = ruta.parent / CARPETA_SOPORTES
            if origen.is_dir():
                for p in origen.rglob("*"):
                    if not p.is_file() or p.name.endswith(".tmp"):
                        continue
                    objetivo = destino / p.relative_to(origen)
                    if objetivo.exists():
                        continue
                    objetivo.parent.mkdir(parents=True, exist_ok=True)
                    _copiar_archivo(p, objetivo)
                    n += 1
    except Exception as e:
        log.warning("No se pudieron traer todos los soportes de la copia: %s", e)
    return n


def _despues_de_recuperar(settings: Settings, info: dict, propios: dict[str, str], usuario: dict | None,
                          seguridad: Path | None, como: str, deshecha: str = "") -> dict[int, str]:
    """Config de este computador, bitacora recuperar_copia y sesiones anuladas. Devuelve {usuario_id: marca}.

    Al deshacer, la anotacion de la recuperacion que se deshace se va con esos datos: la nueva dice cual copia se
    habia puesto (`deshecha`, revision RCO-11)."""
    from . import auth

    conn = db.conectar(settings.db_path)
    try:
        with db.transaccion(conn):
            for clave, valor in propios.items():
                db.set_config(conn, clave, valor)
            uid = None
            if usuario:
                uid = db.escalar(conn, "SELECT id FROM usuarios WHERE id = ? AND usuario = ?",
                                 (usuario.get("id"), usuario.get("usuario")))
            partes = [f"{info.get('nombre')}: {_miles(info.get('movimientos') or 0)} movimientos"
                      + (f" hasta el {info['hasta']}" if info.get("hasta") else "")]
            if seguridad is not None:
                partes.append(f"antes se guardó {seguridad.name}")
            if como == "primer_uso":
                partes.append("desde el primer uso")
            elif como == "deshacer":
                partes.append("para deshacer la anterior")
                if deshecha:
                    partes.append(f"que había puesto {deshecha}")
            elif como == "archivo":
                partes.append(f"desde el archivo «{info.get('ruta')}»")
            if usuario and not uid:
                partes.append(f"por {usuario.get('nombre') or usuario.get('usuario')}")
            db.bitacora(conn, uid, "recuperar_copia", "copia", None, "; ".join(partes)[:900])
            marcas = {f["id"]: auth.anular_sesiones(conn, f["id"]) for f in db.filas(conn, "SELECT id FROM usuarios")}
        return marcas
    finally:
        conn.close()


def recuperar(settings: Settings, ruta: Path, *, usuario: dict | None = None, como: str = "copia",
              deshecha: str = "") -> dict:
    """Pone los datos de la copia `ruta` (.db o .zip) en lugar de los de hoy. Ver el comienzo del archivo.
    `deshecha`: al deshacer, el nombre de la copia que se habia puesto (queda en la bitacora, RCO-11).

    Devuelve {"seguridad": nombre de la copia de antes o None, "copia": resumen, "soportes": cuantos se trajeron,
    "marcas": {usuario_id: marca de anular_sesiones}}. ErrorCopia con la frase si no se pudo (los datos quedan como
    estaban)."""
    if not _candado_recuperar.acquire(blocking=False):
        raise ErrorCopia("Ya se está recuperando una copia. Espere a que termine.")
    temporal = None
    try:
        ruta = Path(ruta)
        temporal, info = _preparar(settings, ruta)
        guardado: dict = {}

        def antes() -> None:
            # Con la base ya tomada por la recuperacion: nadie confirma nada entre esta copia y el cambio (RCO-01)
            guardado["propios"] = _config_de_este_computador(settings)
            guardado["seguridad"] = _guardar_estado_actual(settings)

        try:
            _sobrescribir(settings.db_path, temporal, antes)
        except ErrorCopia as e:
            if "propios" in guardado and "seguridad" not in guardado:
                _anotar_fallo(settings, QUE_COPIA["antes-de-restaurar"], e)     # la base ya se libero
            raise
        except sqlite3.Error as e:
            raise ErrorCopia(f"No se pudo poner la copia en lugar de los datos de hoy: {_texto_error(e)}. Los datos "
                             "quedaron como estaban.") from e
        seguridad, propios = guardado.get("seguridad"), guardado.get("propios") or {}
        try:
            db.inicializar(settings.db_path, settings.respaldos_dir)
        except Exception as e:
            # La copia no se pudo poner al dia con esta version: se vuelve a lo de antes
            log.error("La copia recuperada no se pudo actualizar (%s); se vuelve al estado anterior", e)
            if seguridad is not None:
                vuelta = settings.temp_dir / f"revisar_{uuid.uuid4().hex[:12]}.db"
                try:
                    shutil.copyfile(seguridad, vuelta)
                    _sobrescribir(settings.db_path, vuelta)
                except (OSError, sqlite3.Error) as e2:
                    log.error("No se pudo volver al estado anterior: %s", e2)
                finally:
                    _borrar(vuelta)
            raise ErrorCopia("La copia no se pudo actualizar a esta versión del programa, así que se dejaron los datos "
                             "como estaban.") from e
        marcas = _despues_de_recuperar(settings, info, propios, usuario, seguridad, como, deshecha)
        soportes = _traer_soportes(settings, ruta)
        _ultima_vista.clear()
        if seguridad is not None:
            _para_deshacer[str(settings.data_dir)] = (seguridad.name, _reloj(),
                                                      (usuario or {}).get("usuario") or "", str(info.get("nombre") or ""))
        else:
            _para_deshacer.pop(str(settings.data_dir), None)
        return {"seguridad": seguridad.name if seguridad else None, "copia": info, "soportes": soportes,
                "marcas": marcas}
    finally:
        _borrar(temporal)
        _candado_recuperar.release()


def para_deshacer(settings: Settings, usuario: dict | None = None) -> dict | None:
    """La ultima recuperacion que todavia se puede deshacer sin contrasena (la misma persona, hace menos de
    MINUTOS_PARA_DESHACER minutos): {nombre, hasta}, o None."""
    guardado = _para_deshacer.get(str(settings.data_dir))
    if not guardado:
        return None
    nombre, momento, quien = guardado[:3]
    hasta = momento + timedelta(minutes=MINUTOS_PARA_DESHACER)
    if _reloj() > hasta or ruta_de_copia(settings, nombre) is None:
        return None
    if usuario is not None and quien and usuario.get("usuario") != quien:
        return None
    return {"nombre": nombre, "hasta": hasta.strftime("%Y-%m-%d %H:%M:%S")}


def deshacer(settings: Settings, nombre: str, usuario: dict | None) -> dict:
    """Vuelve al estado de antes de la ultima recuperacion (sin contrasena: ver para_deshacer)."""
    vigente = para_deshacer(settings, usuario)
    if not vigente or vigente["nombre"] != nombre:
        raise ErrorCopia("Ya no se puede deshacer desde aquí. Si hace falta, use «Recuperar…» en la copia "
                         "«Antes de recuperar otra copia».")
    ruta = ruta_de_copia(settings, nombre)
    puesta = (_para_deshacer.get(str(settings.data_dir)) or ("", None, "", ""))[3]
    resultado = recuperar(settings, ruta, usuario=usuario, como="deshacer", deshecha=puesta)
    _para_deshacer.pop(str(settings.data_dir), None)
    return resultado


# ---------------------------------------------------------------------------------------------------------------------
# Estado para la pantalla
# ---------------------------------------------------------------------------------------------------------------------
def estado(settings: Settings, conn: sqlite3.Connection, usuario: dict | None = None) -> dict:
    """Todo lo que muestra Configuracion > Copias de seguridad."""
    ahora = _reloj()
    infos = _infos(settings.respaldos_dir)
    validas = [i for i in infos if i["valida"]]
    ultima_ = validas[0] if validas else None
    carpeta = carpeta_externa(conn)
    ext_ultimo = _momento_de(claves_config.leer(conn, "respaldo_externo_ultimo"))
    fallos = db.filas(conn, """SELECT fecha_hora, detalle FROM bitacora WHERE accion = 'copia_fallida'
                               ORDER BY id DESC LIMIT 20""")
    fallo_local = next((f for f in fallos if not (f["detalle"] or "").startswith("segunda copia")), None)
    fallo_ext = next((f for f in fallos if (f["detalle"] or "").startswith("segunda copia")), None)
    if fallo_local and ultima_ and fallo_local["fecha_hora"] <= ultima_["fecha_hora"]:
        fallo_local = None
    if fallo_ext and (not carpeta or (ext_ultimo and fallo_ext["fecha_hora"] <= ext_ultimo.strftime("%Y-%m-%d %H:%M:%S"))):
        fallo_ext = None
    n_soportes, peso_soportes = tamano_soportes(settings)
    try:
        peso_base = settings.db_path.stat().st_size
    except OSError:
        peso_base = 0

    def _fallo(f):
        if not f:
            return None
        detalle = (f["detalle"] or "").split(": ", 1)
        return {"fecha_hora": f["fecha_hora"], "cuando": cuando(_momento_de(f["fecha_hora"]), ahora),
                "que": detalle[0], "detalle": detalle[1] if len(detalle) > 1 else detalle[0]}

    externa = None
    if carpeta:
        dias = (ahora.date() - ext_ultimo.date()).days if ext_ultimo else None
        externa = {"carpeta": carpeta, "copias": str(Path(carpeta) / CARPETA_EXTERNA),
                   "conectada": Path(carpeta).is_dir(), "mismo_disco": mismo_disco(settings, Path(carpeta)),
                   "ultima": ext_ultimo.strftime("%Y-%m-%d %H:%M:%S") if ext_ultimo else None,
                   "cuando": cuando(ext_ultimo, ahora) if ext_ultimo else "", "dias": dias,
                   "fallo": _fallo(fallo_ext)}
    return {
        "carpeta": str(settings.respaldos_dir),
        "automatica": (db.get_config(conn, "respaldo_automatico", "si") or "si") != "no",
        "aviso_dias": claves_config.leer_entero(conn, "aviso_respaldo_dias"),
        "ultima": ({"nombre": ultima_["nombre"], "fecha_hora": ultima_["fecha_hora"],
                    "cuando": cuando(ultima_["_momento"], ahora), "motivo_texto": ultima_["motivo_texto"]}
                   if ultima_ else None),
        "fallo": _fallo(fallo_local),
        "externa": externa,
        "trabajo": estado_trabajo(settings),
        "copias": [_publico(i) for i in infos],
        "paquete": {"tamano": peso_base + peso_soportes, "soportes": n_soportes},
        "deshacer": para_deshacer(settings, usuario),
    }
