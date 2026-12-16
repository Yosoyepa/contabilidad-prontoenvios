"""Instalador de Contabilidad: la ventana (docs/INSTALADOR.md).

Uso:
    programa\\runtime\\python\\pythonw.exe -I programa\\instalador\\instalar.py              («Instalar Contabilidad.cmd»)
    <instalado>\\runtime\\python\\pythonw.exe -I <instalado>\\instalador\\instalar.py --desinstalar
                                                                    («Aplicaciones instaladas» de Windows)

Abre una ventana propia de Edge (o Chrome) en modo aplicación, de 760 x 600 y centrada, con un perfil temporal, sobre
un servidor mínimo en 127.0.0.1 (http.server) con una API JSON que solo atiende a esa ventana (una clave en cada
pedido y el nombre 127.0.0.1 en Host; la página no se deja enmarcar en otra). Al cerrar la ventana, el instalador
termina (si estaba trabajando, termina primero lo que hacía). Sin Edge ni Chrome: el navegador predeterminado y un
cuadro de Windows que hace de «Cerrar»; «Abrir Contabilidad» y «Cancelar» de la página también cierran ese cuadro.
Si la página se vuelve a cargar a mitad de un trabajo, retoma el avance (/api/avance trae la operación y sus opciones).
El registro de lo que hizo queda en %LOCALAPPDATA%\\ContabilidadEU\\instalador.log.

Pruebas (además de las variables de sistema.py y de app/red.py), solo con CONTABILIDAD_PRUEBA:
CONTABILIDAD_INSTALADOR_PUERTO (puerto del servidor), CONTABILIDAD_INSTALADOR_DEVTOOLS (puerto de DevTools de la
ventana) y CONTABILIDAD_INSTALADOR_OCULTO=1 (ventana sin pantalla).
"""
from __future__ import annotations

import ctypes
import http.server
import json
import logging
import mimetypes
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

PROGRAMA = Path(__file__).resolve().parent.parent
if str(PROGRAMA) not in sys.path:
    sys.path.insert(0, str(PROGRAMA))

from app import red, ventana  # noqa: E402
from app.config import normalizar_principal  # noqa: E402
from instalador import motor, sistema  # noqa: E402

log = logging.getLogger("contabilidad.instalador")

ANCHO, ALTO = 760, 600
TITULO = "Instalar Contabilidad"
INTERFAZ = Path(__file__).resolve().parent / "interfaz"
ESTATICOS = PROGRAMA / "app" / "static"
CARPETAS_ESTATICAS = ("css", "fonts", "img", "vendor")
TIPOS = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".ttf": "font/ttf",
         ".ico": "image/x-icon", ".png": "image/png", ".json": "application/json"}

# Avance de cada operación, de 0 a 100 (la copia ocupa casi todo)
PORCENTAJES = {
    "instalar": {"preparar": 1, "archivos": 90, "configuracion": 92, "accesos": 94, "registro": 96, "permiso": 97,
                 "listo": 100},
    "cambiar": {"configuracion": 30, "permiso": 60, "listo": 100},
    "desinstalar": {"accesos": 20, "permiso": 40, "registro": 60, "archivos": 80, "listo": 100},
}


def _prueba() -> bool:
    return sistema.prueba() is not None


def _entero(variable: str) -> int:
    texto = os.environ.get(variable, "").strip()
    return int(texto) if _prueba() and texto.isdigit() else 0


# ---------------------------------------------------------------------------------------------------------------------
# Lo que comparten el servidor, el trabajo y la ventana
# ---------------------------------------------------------------------------------------------------------------------
class Instalador:
    def __init__(self, desinstalar: bool):
        self.desinstalar = desinstalar
        self.clave = secrets.token_urlsafe(24)
        self.candado = threading.Lock()
        self.salir = threading.Event()
        self.trabajo: dict | None = None
        self.hilo: threading.Thread | None = None
        self.permiso: dict | None = None
        self.proceso: subprocess.Popen | None = None
        self.puerto = 0
        self.abrir_al_salir = False

    # ------------------------------------------------------------------ estado
    def instalada(self) -> dict | None:
        return motor.instalada()

    def destino(self) -> Path:
        info = self.instalada()
        return Path(info["carpeta"]) if info else sistema.carpeta_destino()

    def estado(self) -> dict:
        info = self.instalada()
        version = motor.version_del_paquete()
        destino = Path(info["carpeta"]) if info else sistema.carpeta_destino()
        try:
            otras = [] if self.desinstalar else sistema.otras_copias(destino)
        except Exception:
            log.exception("No se pudieron revisar los accesos directos")
            otras = []
        return {
            "version": version,
            "desinstalar": self.desinstalar,
            "instalada": info,
            "comparacion": sistema.comparar_versiones(info["version"], version) if info and info["version"] else -1,
            "desde_la_instalacion": bool(info) and motor.corre_desde(destino),
            "destino": str(destino),
            "datos_en_destino": (destino / "datos" / "contabilidad.db").exists(),
            "otras_copias": otras,
            "abierto": bool(info) and sistema.programa_abierto(destino),
            "equipo": red.equipo_local(),
            "prueba": _prueba(),
        }

    def consultar_permiso(self) -> None:
        try:
            datos = sistema.estado_permiso(self.destino())
        except Exception:
            log.exception("No se pudo consultar el permiso para las cajas")
            datos = {"consultado": False, "regla": False, "de_esta_copia": False, "redes": [], "publicas": [],
                     "listo": False}
        with self.candado:
            self.permiso = datos

    # ------------------------------------------------------------------ trabajo
    def ventana_padre(self) -> int:
        if self.proceso is not None and self.proceso.poll() is None:
            hs = ventana.ventanas_de(self.proceso.pid)
            if hs:
                return hs[0]
        return 0

    def iniciar(self, operacion: str, opciones: dict | None) -> dict:
        if operacion not in ("instalar", "actualizar", "cambiar", "desinstalar"):
            return {"error": "Operación desconocida."}
        reparar = False
        if operacion == "actualizar":       # misma versión: «Reparar» (la pantalla lo dice aunque se vuelva a cargar)
            info = self.instalada()
            reparar = bool(info) and sistema.comparar_versiones(info["version"], motor.version_del_paquete()) == 0
        with self.candado:
            if self.trabajo is not None and not self.trabajo["terminado"]:
                return {"error": "El instalador ya está trabajando."}
            self.trabajo = {"operacion": operacion, "opciones": opciones if isinstance(opciones, dict) else None,
                            "reparar": reparar, "etapa": "preparar", "texto": "Preparando…", "hecho": 0,
                            "total": 0, "porcentaje": 0, "etapas": [], "terminado": False, "error": "",
                            "estado_error": "", "resultado": None}
        self.hilo = threading.Thread(target=self._correr, args=(operacion, opciones), name="trabajo")
        self.hilo.start()
        return {"ok": True}

    def _avance(self, operacion: str, etapa: str, texto: str, hecho: int = 0, total: int = 0) -> None:
        tabla = PORCENTAJES["instalar" if operacion == "actualizar" else operacion]
        if etapa == "copiar":
            porcentaje = 1 + int(88 * hecho / total) if total else 1
        else:
            porcentaje = tabla.get(etapa)
        with self.candado:
            t = self.trabajo
            if porcentaje is not None:
                t["porcentaje"] = max(t["porcentaje"], porcentaje)
            t.update({"etapa": etapa, "texto": texto, "hecho": hecho, "total": total})
            if etapa not in t["etapas"]:
                t["etapas"].append(etapa)

    def _correr(self, operacion: str, opciones: dict | None) -> None:
        def avance(etapa, texto, hecho=0, total=0):
            self._avance(operacion, etapa, texto, hecho, total)

        resultado, error, estado_error = None, "", ""
        try:
            padre = self.ventana_padre()
            log.info("Empieza: %s %s", operacion, json.dumps(opciones or {}, ensure_ascii=False))
            if operacion == "instalar":
                resultado = motor.instalar(opciones, avance, ventana_padre=padre)
            elif operacion == "actualizar":
                info = self.instalada()
                if info is None:
                    raise motor.ErrorDeInstalacion("Contabilidad no está instalada en este computador.")
                resultado = motor.instalar(None, avance, destino=Path(info["carpeta"]), ventana_padre=padre)
            elif operacion == "cambiar":
                resultado = motor.cambiar(opciones or {}, avance, ventana_padre=padre)
            else:
                resultado = motor.desinstalar(avance, ventana_padre=padre)
            log.info("Terminó: %s %s", operacion, json.dumps(resultado, ensure_ascii=False))
        except motor.ErrorDeInstalacion as e:
            error, estado_error = str(e), e.estado
            log.warning("No se pudo %s (%s): %s", operacion, estado_error, error)
        except Exception:
            log.exception("Error inesperado al %s", operacion)
            error = ("No se pudo terminar por un error inesperado. El detalle quedó en "
                     f"«{ventana.carpeta_local() / 'instalador.log'}». Vuelva a intentarlo.")
            estado_error = motor.PARCIAL           # no se sabe hasta dónde llegó
        with self.candado:
            self.trabajo.update({"terminado": True, "error": error, "estado_error": estado_error,
                                 "resultado": resultado})
            if not error:
                self.trabajo["porcentaje"] = 100
        if not error and operacion != "desinstalar":
            self.consultar_permiso()

    def avance(self) -> dict:
        with self.candado:
            return json.loads(json.dumps(self.trabajo)) if self.trabajo else {}

    # ------------------------------------------------------------------ red
    def marcar(self, hallados: list[dict]) -> list[dict]:
        """«este»: Contabilidad abierta en este mismo computador (otra copia); «propia»: es la copia instalada aquí,
        que no puede ser el computador principal de sí misma (H4). Con la red de prueba (CONTABILIDAD_RED_PRUEBA),
        127.0.0.1 hace de los otros computadores de la oficina."""
        propias = set(red.equipo_local()["ips"])
        if red.destinos_de_prueba() is None:
            propias.add("127.0.0.1")
        info = self.instalada()
        mia = motor.instancia_de(Path(info["datos"])) if info else ""
        for h in hallados:
            h["propia"] = bool(mia) and h.get("instancia") == mia
            h["este"] = h["propia"] or h.get("ip") in propias
        return hallados

    def buscar(self) -> dict:
        return {"hallados": self.marcar(red.buscar())}

    def probar(self, texto: str) -> dict:
        texto = (texto or "").strip()
        try:
            url = normalizar_principal(texto)
            if not url:
                raise ValueError("vacio")
            hallados = red.probar(texto)
        except ValueError:
            return {"error": "Escriba el nombre del computador principal (por ejemplo, CONTABILIDAD-1) o su dirección "
                             "(por ejemplo, 192.168.1.20)."}
        return {"hallados": self.marcar(hallados), "url": url}

    # ------------------------------------------------------------------ copias abiertas
    def abiertos(self) -> dict:
        """{abierto: la copia instalada está abierta, otras: carpetas de las otras copias con datos que abre hoy el
        acceso directo «Contabilidad» y que están abiertas}. Antes de instalar hay que cerrarlas (R2-03): su base de
        datos está en uso y su acceso directo pasa a la copia instalada."""
        destino = self.destino()
        otras: list[str] = []
        if not self.desinstalar:
            try:
                otras = [o["carpeta"] for o in sistema.otras_copias(destino)
                         if sistema.programa_abierto(Path(o["carpeta"]))]
            except Exception:
                log.exception("No se pudo revisar si la otra copia está abierta")
        return {"abierto": sistema.programa_abierto(destino), "otras": otras}

    def cerrar_abiertos(self) -> bool:
        """Cierra la copia instalada y las otras copias abiertas (como si la persona cerrara su ventana)."""
        a = self.abiertos()
        hecho = False
        for carpeta in ([self.destino()] if a["abierto"] else []) + [Path(c) for c in a["otras"]]:
            hecho = sistema.cerrar_programa(carpeta) or hecho
        return hecho


# ---------------------------------------------------------------------------------------------------------------------
# Servidor
# ---------------------------------------------------------------------------------------------------------------------
class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    # La página pide varios archivos a la vez. Con la cola de 5 de http.server, los que llegaban mientras el servidor
    # estaba ocupado se rechazaban y la ventana quedaba en blanco (H1).
    request_queue_size = 64

    def __init__(self, direccion, instalador: Instalador):
        self.instalador = instalador
        super().__init__(direccion, Manejador)


class Manejador(http.server.BaseHTTPRequestHandler):
    server_version = "Contabilidad"
    sys_version = ""

    def log_message(self, formato, *args):
        log.debug("%s %s", self.address_string(), formato % args)

    @property
    def inst(self) -> Instalador:
        return self.server.instalador  # type: ignore[attr-defined]

    # ------------------------------------------------------------------ respuestas
    def _enviar(self, codigo: int, cuerpo: bytes, tipo: str) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")                        # ninguna página la puede enmarcar
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def _json(self, datos, codigo: int = 200) -> None:
        self._enviar(codigo, json.dumps(datos, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _archivo(self, ruta: Path) -> None:
        try:
            cuerpo = ruta.read_bytes()
        except OSError:
            self._enviar(404, b"", "text/plain")
            return
        tipo = TIPOS.get(ruta.suffix.lower()) or mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        self._enviar(200, cuerpo, tipo)

    def _host_valido(self) -> bool:
        return self.headers.get("Host", "") in (f"127.0.0.1:{self.inst.puerto}", f"localhost:{self.inst.puerto}")

    def _clave_valida(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-Clave", ""), self.inst.clave)

    @staticmethod
    def _dentro(base: Path, relativa: str) -> Path | None:
        try:
            ruta = (base / relativa).resolve()
            ruta.relative_to(base.resolve())
        except (OSError, ValueError):
            return None
        return ruta if ruta.is_file() else None

    # ------------------------------------------------------------------ GET
    def do_GET(self):
        if not self._host_valido():
            self._enviar(400, b"", "text/plain")
            return
        camino = self.path.split("?", 1)[0].split("#", 1)[0]
        if camino in ("/", "/index.html"):
            html = (INTERFAZ / "index.html").read_text(encoding="utf-8").replace("{{CLAVE}}", self.inst.clave)
            self._enviar(200, html.encode("utf-8"), TIPOS[".html"])
        elif camino == "/favicon.ico":
            self._archivo(ESTATICOS / "favicon.ico")
        elif camino.startswith("/static/"):
            relativa = camino[len("/static/"):]
            ruta = self._dentro(ESTATICOS, relativa) if relativa.split("/", 1)[0] in CARPETAS_ESTATICAS else None
            self._archivo(ruta) if ruta else self._enviar(404, b"", "text/plain")
        elif camino.startswith("/interfaz/"):
            ruta = self._dentro(INTERFAZ, camino[len("/interfaz/"):])
            self._archivo(ruta) if ruta else self._enviar(404, b"", "text/plain")
        elif camino.startswith("/api/"):
            if not self._clave_valida():
                self._json({"error": "Sin permiso."}, 403)
                return
            self._api_get(camino[len("/api/"):])
        else:
            self._enviar(404, b"", "text/plain")

    def _api_get(self, nombre: str) -> None:
        inst = self.inst
        if nombre == "estado":
            self._json(inst.estado())
        elif nombre == "permiso":
            with inst.candado:
                permiso = inst.permiso
            self._json({**(permiso or {}), "cargado": permiso is not None})
        elif nombre == "avance":
            self._json(inst.avance())
        elif nombre == "abierto":
            self._json(inst.abiertos())
        else:
            self._json({"error": "No existe."}, 404)

    # ------------------------------------------------------------------ POST
    def do_POST(self):
        if not self._host_valido() or not self._clave_valida():
            self._json({"error": "Sin permiso."}, 403)
            return
        try:
            largo = min(int(self.headers.get("Content-Length") or 0), 64 * 1024)
            datos = json.loads(self.rfile.read(largo).decode("utf-8") or "{}") if largo else {}
            if not isinstance(datos, dict):
                raise ValueError
        except ValueError:
            self._json({"error": "Pedido mal formado."}, 400)
            return
        inst = self.inst
        nombre = self.path.split("?", 1)[0][len("/api/"):] if self.path.startswith("/api/") else ""
        if nombre == "buscar":
            self._json(inst.buscar())
        elif nombre == "probar":
            self._json(inst.probar(str(datos.get("texto") or "")))
        elif nombre == "iniciar":
            self._json(inst.iniciar(str(datos.get("operacion") or ""), datos.get("opciones")))
        elif nombre == "permiso":
            inst.consultar_permiso()
            with inst.candado:
                permiso = inst.permiso
            self._json({**(permiso or {}), "cargado": True})
        elif nombre == "cerrar-programa":
            self._json({"ok": inst.cerrar_abiertos()})
        elif nombre == "abrir":
            inst.abrir_al_salir = True
            self._json({"ok": True})
            inst.salir.set()
        elif nombre == "salir":
            self._json({"ok": True})
            inst.salir.set()
        else:
            self._json({"error": "No existe."}, 404)


# ---------------------------------------------------------------------------------------------------------------------
# La ventana
# ---------------------------------------------------------------------------------------------------------------------
def _posicion(ancho: int, alto: int) -> tuple[int, int]:
    """Esquina para centrar la ventana en el área de trabajo (sin la barra de tareas), en píxeles de diseño."""
    try:
        u32 = ctypes.windll.user32
        area = wintypes.RECT()
        u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)          # SPI_GETWORKAREA
        try:
            escala = (u32.GetDpiForSystem() or 96) / 96
        except AttributeError:
            escala = 1.0
        izq, arriba = area.left / escala, area.top / escala
        an, al = (area.right - area.left) / escala, (area.bottom - area.top) / escala
        return max(0, int(izq + (an - ancho) / 2)), max(0, int(arriba + (al - alto) / 2))
    except Exception:
        return 80, 60


def abrir_ventana(url: str, perfil: Path) -> subprocess.Popen | None:
    navegador = ventana.buscar_navegador()
    if not navegador:
        return None
    ventana.preparar_perfil(perfil)
    x, y = _posicion(ANCHO, ALTO)
    argumentos = [
        navegador, f"--app={url}", f"--user-data-dir={perfil}", "--no-first-run", "--no-default-browser-check",
        "--disable-background-mode", "--disable-component-update", "--disable-sync", "--hide-crash-restore-bubble",
        "--lang=es", "--disable-features=Translate,msEdgeTranslate,msHubApps,AutofillServerCommunication",
        f"--window-size={ANCHO},{ALTO}", f"--window-position={x},{y}",
    ]
    devtools = _entero("CONTABILIDAD_INSTALADOR_DEVTOOLS")
    if devtools:
        argumentos.append(f"--remote-debugging-port={devtools}")
    if _prueba() and os.environ.get("CONTABILIDAD_INSTALADOR_OCULTO", "").strip() == "1":
        argumentos.append("--headless=new")
    try:
        return subprocess.Popen(argumentos, close_fds=True)
    except OSError:
        log.exception("No se pudo abrir la ventana del instalador")
        return None


def _marcar_ventana(proceso: subprocess.Popen) -> None:
    """Ícono y nombre propios en la barra de tareas (no los de Edge)."""
    fin = time.monotonic() + 15
    while time.monotonic() < fin and proceso.poll() is None:
        hs = ventana.ventanas_de(proceso.pid)
        if hs:
            ventana.CoInitializeEx(None, 2)
            for h in hs:
                tienda = ctypes.c_void_p()
                if ventana.SHGetPropertyStoreForWindow(h, ctypes.byref(ventana._guid(ventana.IID_PROPERTY_STORE)),
                                                       ctypes.byref(tienda)) == 0 and tienda.value:
                    try:
                        ventana._poner_propiedades(tienda, {5: f"{ventana.ID_APP}.Instalador"})
                    finally:
                        ventana._soltar(tienda)
            return
        time.sleep(0.15)


_user32 = ctypes.WinDLL("user32", use_last_error=True)
EnumThreadWindows = _user32.EnumThreadWindows
EnumThreadWindows.restype = wintypes.BOOL
EnumThreadWindows.argtypes = (wintypes.DWORD, ventana.WNDENUMPROC, wintypes.LPARAM)


def cuadros_del_hilo(hilo_id: int) -> list[int]:
    """Los cuadros de Windows (clase #32770) que tiene abiertos ese hilo."""
    hallados: list[int] = []

    def cada(h, _):
        clase = ctypes.create_unicode_buffer(16)
        ventana.GetClassNameW(h, clase, 16)
        if clase.value == "#32770":
            hallados.append(h)
        return True

    if hilo_id:
        EnumThreadWindows(hilo_id, ventana.WNDENUMPROC(cada), 0)
    return hallados


class Cuadro:
    """Sin Edge ni Chrome, el cuadro de Windows que hace de «Cerrar». Va en su propio hilo para que la página también
    pueda terminar el instalador («Abrir Contabilidad», «Cancelar»): entonces el cuadro se cierra solo."""

    def __init__(self, texto: str):
        self.texto = texto
        self.hilo_id = 0
        self.hilo = threading.Thread(target=self._mostrar, name="cuadro", daemon=True)

    def _mostrar(self) -> None:
        self.hilo_id = threading.get_native_id()
        ventana.aviso(self.texto, ventana.MB_ICONINFORMATION)

    def abrir(self) -> None:
        self.hilo.start()

    def abierto(self) -> bool:
        return self.hilo.is_alive()

    def cerrar(self, espera: float = 5.0) -> bool:
        fin = time.monotonic() + espera
        while self.hilo.is_alive() and time.monotonic() < fin:
            for h in cuadros_del_hilo(self.hilo_id):
                ventana.PostMessageW(h, ventana.WM_CLOSE, 0, 0)
            self.hilo.join(0.2)
        return not self.hilo.is_alive()


def cerrar_ventana(proceso: subprocess.Popen | None) -> None:
    if proceso is None or proceso.poll() is not None:
        return
    for h in ventana.ventanas_de(proceso.pid):
        ventana.PostMessageW(h, ventana.WM_CLOSE, 0, 0)
    try:
        proceso.wait(5)
    except subprocess.TimeoutExpired:
        proceso.kill()


def configurar_registro() -> Path | None:
    try:
        ruta = ventana.carpeta_local() / "instalador.log"
        manejador = logging.FileHandler(ruta, encoding="utf-8")
    except OSError:
        return None
    manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    raiz = logging.getLogger()
    raiz.addHandler(manejador)
    raiz.setLevel(logging.WARNING)
    for nombre in ("contabilidad", "contabilidad.instalador"):
        logging.getLogger(nombre).setLevel(logging.INFO)
    return ruta


def main(argv: list[str]) -> int:
    desinstalar = "--desinstalar" in argv
    configurar_registro()
    huella = sistema._huella(str(sistema.prueba())) if _prueba() else "real"
    unica = ventana.CreateMutexW(None, False, f"Local\\ContabilidadEU-instalador-{huella}")
    if ctypes.get_last_error() == ventana.ERROR_ALREADY_EXISTS:
        ventana.aviso("El instalador de Contabilidad ya está abierto.", ventana.MB_ICONINFORMATION)
        return 0
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # nitidez de los cuadros
    except Exception:
        pass
    inst = Instalador(desinstalar)
    log.info("Instalador %s (%s), paquete en %s", motor.version_del_paquete(),
             "desinstalar" if desinstalar else "instalar", PROGRAMA)
    try:
        servidor = Servidor(("127.0.0.1", _entero("CONTABILIDAD_INSTALADOR_PUERTO")), inst)
    except OSError:
        log.exception("Sin puerto para el instalador")
        ventana.aviso("No se pudo abrir el instalador de Contabilidad. Vuelva a intentarlo.")
        return 1
    inst.puerto = servidor.server_address[1]
    threading.Thread(target=servidor.serve_forever, name="servidor", daemon=True).start()
    threading.Thread(target=inst.consultar_permiso, name="permiso", daemon=True).start()
    url = f"http://127.0.0.1:{inst.puerto}/"
    perfil = (ventana.carpeta_local() if _prueba() else Path(tempfile.gettempdir())) / \
        f"ContabilidadEU-instalador-{os.getpid()}"
    inst.proceso = abrir_ventana(url, perfil)
    if inst.proceso is None:
        try:
            os.startfile(url)
            cuadro = Cuadro("El instalador de Contabilidad está abierto en su navegador.\n\nCuando termine, haga clic en "
                            "Aceptar para cerrarlo.")
        except OSError:
            log.exception("No se pudo abrir el navegador")
            cuadro = Cuadro("No se pudo abrir el instalador de Contabilidad en el navegador.\n\nAbra esta dirección "
                            f"en su navegador: {url}\n\nCuando termine, haga clic en Aceptar para cerrarlo.")
        cuadro.abrir()
        while not inst.salir.is_set() and cuadro.abierto():
            inst.salir.wait(0.3)
        if cuadro.abierto():                 # la página pidió salir («Abrir Contabilidad» o «Cancelar»)
            cuadro.cerrar()
    else:
        threading.Thread(target=_marcar_ventana, args=(inst.proceso,), name="marcar", daemon=True).start()
        while not inst.salir.is_set() and inst.proceso.poll() is None:
            inst.salir.wait(0.3)
    if inst.hilo is not None and inst.hilo.is_alive():   # cerraron la ventana mientras trabajaba: se termina igual
        log.info("Se cerró la ventana con un trabajo en curso; se espera a que termine.")
        inst.hilo.join()
    cerrar_ventana(inst.proceso)
    if inst.abrir_al_salir:
        info = inst.instalada()
        if info:
            sistema.abrir_programa(Path(info["carpeta"]))
    servidor.shutdown()
    servidor.server_close()
    time.sleep(0.3)
    if not motor.borrar(perfil):
        sistema.borrar_al_terminar([perfil])
    log.info("Instalador cerrado.")
    ventana.CloseHandle(unica)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
