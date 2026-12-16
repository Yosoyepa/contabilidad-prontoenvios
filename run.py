"""Inicia el programa de contabilidad y abre el navegador.

Uso: runtime\\python\\python.exe run.py   (o doble clic en "Iniciar Contabilidad.bat")

Modo consola (este archivo, sin argumentos), con el mismo criterio de puertos que el modo servidor (app/servidor.py):
  - si ESTE programa (la misma carpeta de datos) ya esta abierto en el puerto configurado o en alguno de los siguientes,
    se abre el navegador en el y se termina; para saberlo se pregunta a /salud (no basta con que el puerto este ocupado:
    puede ser otro programa);
  - si no, se escucha en el puerto configurado o, si esta ocupado, en el siguiente libre (servidor.abrir_socket).

Todos los modos funcionan tambien con pythonw.exe (sin consola, API-14 e): uvicorn va sin su configuracion de registro
(log_config=None) y, si no hay consola, los mensajes para la persona salen en un cuadro de Windows en vez de perderse.

En una caja (config.ini con [puesto], docs/INSTALADOR.md) no se abre servidor propio: se busca el computador principal
(app/red.py) y se abre el navegador en el; si no aparece, se dice que revisar.
"""
from __future__ import annotations

import http.client
import json
import logging
import os
import socket
import sys
import threading
import time
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.config import ErrorDeConfiguracion, Settings, cargar_settings  # noqa: E402


def hay_consola() -> bool:
    """False con pythonw.exe (sys.stdout es None): lo que se imprima no lo veria nadie."""
    return sys.stdout is not None


def _aviso_de_windows(texto: str) -> None:
    """Cuadro de mensaje de Windows (sirve sin consola)."""
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, texto, "Contabilidad", 0x10 | 0x10000 | 0x40000)  # error, al frente
    except Exception:
        pass


def decir(texto: str) -> None:
    """Mensaje para la persona: en la consola si la hay; si no (pythonw.exe), en un cuadro de Windows."""
    if hay_consola():
        print(texto)
    else:
        _aviso_de_windows(str(texto))


def _direccion_local(host: str) -> str:
    """Direccion para conectarse desde este mismo PC al programa que escucha en `host`."""
    return "127.0.0.1" if host in ("0.0.0.0", "", "localhost") else host


def _puerto_libre(host: str, puerto: int) -> bool:
    """True si nadie escucha en el puerto (se prueba igual que servidor.abrir_socket, sin conectarse)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind((host, puerto))
        return True
    except OSError:
        return False
    finally:
        s.close()


def consultar_salud(direccion: str, puerto: int, espera: float = 2.0) -> dict | None:
    """Respuesta de GET /salud en ese puerto, o None si alli no responde este programa."""
    conexion = http.client.HTTPConnection(direccion, puerto, timeout=0.5)
    try:
        conexion.connect()
        conexion.sock.settimeout(espera)
        conexion.request("GET", "/salud", headers={"Accept": "application/json"})
        respuesta = conexion.getresponse()
        if respuesta.status != 200:
            return None
        datos = json.loads(respuesta.read(4096).decode("utf-8"))
        return datos if isinstance(datos, dict) else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conexion.close()


def buscar_instancia(settings: Settings) -> int | None:
    """Puerto donde ya corre este mismo programa (misma carpeta de datos), revisando los mismos puertos que
    servidor.abrir_socket; None si no esta abierto."""
    from app.servidor import PUERTOS_ALTERNOS

    direccion = _direccion_local(settings.host)
    for puerto in range(settings.puerto, settings.puerto + PUERTOS_ALTERNOS):
        if _puerto_libre(settings.host, puerto):
            continue
        datos = consultar_salud(direccion, puerto)
        if datos and datos.get("app") == "contabilidad" and datos.get("instancia") == settings.identificador:
            return puerto
    return None


def _abrir_navegador_cuando_responda(direccion: str, puerto: int, url: str, limite: float = 30.0) -> None:
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if consultar_salud(direccion, puerto):
            webbrowser.open(url)
            return
        time.sleep(0.3)


def _ips_locales() -> list[str]:
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


def restablecer_clave(usuario: str) -> int:
    """Pone una contrasena nueva a un usuario (por si la administradora la olvida). Se ejecuta en este PC."""
    import getpass

    from app import db
    from app.services import auth
    from app.services.movimientos import ErrorValidacion

    try:
        settings = cargar_settings()
    except ErrorDeConfiguracion as e:
        decir(str(e))
        return 1
    if not hay_consola():   # sin consola no se puede escribir la contrasena: el camino es la pantalla Entrar
        decir("Para poner una contraseña nueva sin consola, abra Contabilidad en este computador y, en la pantalla "
              "Entrar, haga clic en «¿Olvidó su contraseña?».")
        return 1
    if not settings.db_path.exists():
        print(f"No se encontró la base de datos en {settings.db_path}")
        return 1
    import sqlite3

    try:   # la base queda al dia, como al abrir el programa (si no, una base sin actualizar fallaba al anular sesiones)
        db.inicializar(settings.db_path, settings.respaldos_dir)
    except (db.ErrorDeMigracion, db.BaseOcupada) as e:
        print(e)
        return 1
    except sqlite3.DatabaseError as e:
        print(f"No se pudo abrir la base de datos: {db.explicar_error(e)}. Si el problema sigue, restaure la última "
              f"copia de seguridad de la carpeta «{settings.respaldos_dir}».")
        return 1
    conn = db.conectar(settings.db_path)
    try:
        u = db.fila(conn, "SELECT id, nombre FROM usuarios WHERE usuario = ?", (usuario.strip().lower(),))
        if not u:
            print("Ese usuario no existe. Usuarios:", ", ".join(r[0] for r in conn.execute("SELECT usuario FROM usuarios")))
            return 1
        clave = getpass.getpass(f"Nueva contraseña para {u['nombre']}: ")
        if clave != getpass.getpass("Repítala: "):
            print("Las contraseñas no coinciden.")
            return 1
        with conn:
            auth.cambiar_clave(conn, u["id"], clave)
            conn.execute("UPDATE usuarios SET activo = 1 WHERE id = ?", (u["id"],))
            db.bitacora(conn, None, "restablecer_clave", "usuario", u["id"], "desde la consola del PC")
    except ErrorValidacion as e:
        print(e)
        return 1
    finally:
        conn.close()
    print("Listo. Ya puede entrar con la contraseña nueva.")
    return 0


def main() -> None:
    if "--ventana" in sys.argv:  # forma normal de abrirlo (accesos directos y Contabilidad.exe): ver app/ventana.py
        from app.ventana import ejecutar as abrir_ventana

        sys.exit(abrir_ventana(sys.argv[1:]))
    if "--servidor" in sys.argv:  # solo el servidor, sin consola ni navegador (ver app/servidor.py)
        from app.servidor import ejecutar

        sys.exit(ejecutar(sys.argv[1:]))
    if len(sys.argv) == 3 and sys.argv[1] == "--restablecer-clave":
        sys.exit(restablecer_clave(sys.argv[2]))
    sys.exit(consola())


def abrir_en_el_principal(settings: Settings) -> int:
    """Caja: abre el navegador en el computador principal (guarda su direccion nueva si cambio)."""
    from app import red

    if hay_consola():
        print("Buscando el computador principal de Contabilidad...")
    hallado = red.localizar(settings.principal, settings.instancia_principal, settings.equipo_principal)
    if hallado is None:
        decir(red.SIN_PRINCIPAL)
        return 1
    red.recordar(settings, hallado)
    if hay_consola():
        print(f"Abriendo Contabilidad en el computador principal ({hallado['equipo'] or hallado['ip']}): "
              f"{hallado['url']}")
    webbrowser.open(hallado["url"])
    return 0


def consola() -> int:
    """Modo consola: abre el programa en esta ventana (o el navegador, si ya estaba abierto)."""
    try:
        settings = cargar_settings()
    except ErrorDeConfiguracion as e:
        decir(str(e))
        return 1
    if settings.es_puesto:
        return abrir_en_el_principal(settings)
    direccion = _direccion_local(settings.host)
    abierto = buscar_instancia(settings)
    if abierto is not None:
        print("El programa ya está abierto. Abriendo el navegador...")
        webbrowser.open(f"http://{direccion}:{abierto}/")
        time.sleep(2)
        return 0

    import uvicorn

    from app import servidor

    try:
        settings.ensure_dirs()
        registro = servidor.configurar_registro(settings)
    except OSError:
        decir(f"No se puede usar la carpeta de datos «{settings.data_dir}»: no existe o no se puede escribir en ella.")
        return 1
    if sys.stderr is not None:           # con pythonw.exe no hay consola: lo importante queda en el registro
        en_consola = logging.StreamHandler()
        en_consola.setLevel(logging.WARNING)
        en_consola.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        logging.getLogger().addHandler(en_consola)
    try:
        app = servidor.crear_app_o_explicar(settings)
    except servidor.ErrorDeArranque as e:
        decir(str(e))
        return 1
    try:
        sock = servidor.abrir_socket(settings.host, settings.puerto)
    except OSError as e:
        decir(str(e))
        return 1
    puerto = sock.getsockname()[1]
    url = f"http://{direccion}:{puerto}/"
    print("=" * 64)
    print("  CONTABILIDAD PRONTOENVÍOS")
    if puerto != settings.puerto:
        print(f"  El puerto {settings.puerto} estaba ocupado; se usa el {puerto}.")
    print(f"  Abra en el navegador: {url}")
    if settings.host == "0.0.0.0":
        for ip in _ips_locales():
            print(f"  Desde otros equipos de la oficina: http://{ip}:{puerto}/")
    print(f"  Datos en: {settings.data_dir}")
    print("  NO CIERRE ESTA VENTANA mientras use el programa.")
    print("=" * 64)
    if settings.abrir_navegador:
        threading.Thread(target=_abrir_navegador_cuando_responda, args=(direccion, puerto, url),
                         name="abrir-navegador", daemon=True).start()
    # log_config=None: la configuracion de registro de uvicorn falla sin consola (pythonw.exe, API-14 e)
    config = uvicorn.Config(app, log_config=None, log_level="warning", access_log=False, timeout_graceful_shutdown=3)
    atendiendo = uvicorn.Server(config)
    try:
        atendiendo.run(sockets=[sock])
    except SystemExit:               # uvicorn sale asi si no pudo arrancar; el motivo quedo en el registro
        if atendiendo.started:
            raise
        decir(servidor.mensaje_inesperado(registro))
        return 1
    return 0


if __name__ == "__main__":
    main()
