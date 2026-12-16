"""Modo caja del programa (docs/INSTALADOR.md): [puesto] de config.ini, escribir_valores, /salud y cómo abren la caja
run.py, app/ventana.py y app/servidor.py.

Nada sale de este computador: la búsqueda se limita con CONTABILIDAD_RED_PRUEBA a puertos de 127.0.0.1 con servidores
de mentira, y la ventana de Edge se reemplaza por una de mentira.
"""
from __future__ import annotations

import contextlib
import http.server
import json
import socket
import threading
import uuid

import pytest
from fastapi.testclient import TestClient

import run
from app import __version__, red, servidor, ventana
from app.config import (CONFIG_POR_DEFECTO, ErrorDeConfiguracion, Settings, cargar_settings, escribir_valores,
                        normalizar_principal)
from app.main import create_app


# ---------------------------------------------------------------------------------------------------------------------
# Computador principal de mentira
# ---------------------------------------------------------------------------------------------------------------------
class _Salud(http.server.BaseHTTPRequestHandler):
    respuesta: dict = {}

    def do_GET(self):  # noqa: N802
        cuerpo = json.dumps(self.respuesta).encode()
        self.send_response(200 if self.path == "/salud" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


class _Servidor(http.server.ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


@contextlib.contextmanager
def principal_falso(instancia: str = "aaa", equipo: str = "PRINCIPAL-1"):
    respuesta = {"app": "contabilidad", "version": __version__, "instancia": instancia, "equipo": equipo, "red": True}
    srv = _Servidor(("127.0.0.1", 0), type("Manejador", (_Salud,), {"respuesta": respuesta}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


def puerto_cerrado() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(autouse=True)
def sin_red_de_verdad(monkeypatch):
    monkeypatch.setenv(red.VARIABLE_PRUEBA, f"127.0.0.1:{puerto_cerrado()}")


def config_de_caja(tmp_path, principal: str, instancia: str = "aaa", equipo: str = "PRINCIPAL-1"):
    archivo = tmp_path / "config.ini"
    archivo.write_text(CONFIG_POR_DEFECTO, encoding="utf-8")
    escribir_valores({"puesto": {"principal": principal, "instancia": instancia, "equipo": equipo}}, archivo)
    return cargar_settings(archivo, base_dir=tmp_path)


# ---------------------------------------------------------------------------------------------------------------------
# config.ini
# ---------------------------------------------------------------------------------------------------------------------
def test_de_fabrica_no_es_caja(tmp_path):
    archivo = tmp_path / "config.ini"
    s = cargar_settings(archivo, base_dir=tmp_path)            # lo crea con el de fábrica
    assert "[puesto]" in archivo.read_text(encoding="utf-8")
    assert not s.es_puesto and s.principal == "" and s.instancia_principal == "" and s.equipo_principal == ""
    assert s.archivo_config == archivo and not s.acepta_red


def test_config_sin_la_seccion_puesto(tmp_path):
    archivo = tmp_path / "config.ini"
    archivo.write_text("[servidor]\nhost = 0.0.0.0\npuerto = 8765\n", encoding="utf-8")
    s = cargar_settings(archivo, base_dir=tmp_path)
    assert not s.es_puesto and s.acepta_red


def test_config_de_una_caja(tmp_path):
    archivo = tmp_path / "config.ini"
    archivo.write_text("[puesto]\nPrincipal = \"192.168.40.87\" ; el de la oficina\ninstancia = abc123  # huella\n"
                       "equipo = PRINCIPAL-1\n", encoding="utf-8")
    s = cargar_settings(archivo, base_dir=tmp_path)
    assert s.es_puesto
    assert s.principal == "http://192.168.40.87:8765/"
    assert s.instancia_principal == "abc123" and s.equipo_principal == "PRINCIPAL-1"


@pytest.mark.parametrize("texto, esperado", [
    ("http://192.168.40.87:8765/", "http://192.168.40.87:8765/"),
    ("192.168.40.87:8770", "http://192.168.40.87:8770/"),
    ("192.168.40.87", "http://192.168.40.87:8765/"),
    ("  PRINCIPAL-1  ", "http://PRINCIPAL-1:8765/"),
    ("HTTP://principal.local:9000/caja", "http://principal.local:9000/"),
    ("", ""),
])
def test_normalizar_principal(texto, esperado):
    assert normalizar_principal(texto) == esperado


@pytest.mark.parametrize("texto", ["https://192.168.1.2/", "dos palabras", "192.168.1.2:99999", "192.168.1.2:abc",
                                   "-malo-", "192.168.1.2:80"])
def test_principal_que_no_sirve(texto, tmp_path):
    with pytest.raises(ValueError):
        normalizar_principal(texto)
    archivo = tmp_path / "config.ini"
    archivo.write_text(f"[puesto]\nprincipal = {texto}\n", encoding="utf-8")
    with pytest.raises(ErrorDeConfiguracion, match="Cambiar opciones"):
        cargar_settings(archivo, base_dir=tmp_path)


def test_escribir_valores_no_pierde_nada(tmp_path):
    archivo = tmp_path / "config.ini"
    original = ("; Configuración de la oficina\r\n[servidor]\r\nhost = 127.0.0.1 ; solo este\r\npuerto = 8790\r\n\r\n"
                "[datos]\r\ncarpeta = D:\\Datos;2026\\#uno\r\n\r\n[puesto]\r\n; Solo en las cajas\r\nprincipal =\r\n")
    archivo.write_bytes(original.encode("utf-8"))
    escribir_valores({"servidor": {"host": "0.0.0.0"}, "puesto": {"principal": "http://10.0.0.5:8765/",
                                                                  "instancia": "abc", "equipo": "PC-1"},
                      "datos": {"carpeta": "D:\\Otra;carpeta"}, "nueva": {"clave": "valor"}}, archivo)
    texto = archivo.read_bytes().decode("utf-8")
    assert "\n" not in texto.replace("\r\n", "")              # todos los renglones siguen con CRLF (Bloc de notas)
    lineas = texto.split("\r\n")
    assert lineas[0] == "; Configuración de la oficina"
    assert "host = 0.0.0.0 ; solo este" in lineas            # el comentario del renglón se conserva
    assert "puerto = 8790" in lineas
    assert "carpeta = D:\\Otra;carpeta" in lineas             # en la carpeta, ; es parte de la ruta
    i = lineas.index("[puesto]")
    assert lineas[i + 1:i + 5] == ["; Solo en las cajas", "principal = http://10.0.0.5:8765/", "instancia = abc",
                                   "equipo = PC-1"]
    assert lineas[-3:] == ["[nueva]", "clave = valor", ""]
    s = cargar_settings(archivo, base_dir=tmp_path)
    assert s.host == "0.0.0.0" and s.puerto == 8790 and s.principal == "http://10.0.0.5:8765/"
    # Vaciar la sección deja «clave =» (sin espacio al final)
    escribir_valores({"puesto": {"principal": "", "instancia": "", "equipo": ""}}, archivo)
    lineas = archivo.read_bytes().decode("utf-8").split("\r\n")
    assert "principal =" in lineas and "instancia =" in lineas and "equipo =" in lineas
    assert not cargar_settings(archivo, base_dir=tmp_path).es_puesto


def test_escribir_valores_sin_archivo_parte_del_de_fabrica(tmp_path):
    archivo = tmp_path / "config.ini"
    escribir_valores({"servidor": {"host": "0.0.0.0"}}, archivo)
    texto = archivo.read_text(encoding="utf-8")
    assert texto == CONFIG_POR_DEFECTO.replace("host = 127.0.0.1", "host = 0.0.0.0")


# ---------------------------------------------------------------------------------------------------------------------
# /salud
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("host, en_red", [("127.0.0.1", False), ("0.0.0.0", True)])
def test_salud_dice_el_equipo_y_si_atiende_a_la_red(tmp_path, host, en_red):
    app = create_app(Settings(data_dir=tmp_path / "datos", host=host, abrir_navegador=False))
    d = TestClient(app).get("/salud").json()
    assert set(d) == {"app", "version", "instancia", "equipo", "red"}       # nada del negocio
    assert d["app"] == "contabilidad" and d["version"] == __version__
    assert d["instancia"] == app.state.settings.identificador
    assert d["equipo"] == socket.gethostname() and d["red"] is en_red


# ---------------------------------------------------------------------------------------------------------------------
# run.py (modo consola) en una caja
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def sin_servidor_propio(monkeypatch):
    def no(*a, **k):
        raise AssertionError("una caja no abre servidor propio")

    monkeypatch.setattr("uvicorn.Server.run", no)
    monkeypatch.setattr(servidor, "abrir_socket", no)


def test_run_en_una_caja_abre_el_navegador_en_el_principal(tmp_path, monkeypatch, sin_servidor_propio):
    with principal_falso("aaa") as p:
        monkeypatch.setenv(red.VARIABLE_PRUEBA, f"127.0.0.1:{p}")
        s = config_de_caja(tmp_path, f"http://127.0.0.1:{p}/")
        abiertos = []
        monkeypatch.setattr(run, "cargar_settings", lambda: s)
        monkeypatch.setattr(run.webbrowser, "open", abiertos.append)
        assert run.consola() == 0
    assert abiertos == [f"http://127.0.0.1:{p}/"]
    assert not (tmp_path / "datos").exists()                  # la caja no crea datos propios


def test_run_en_una_caja_sigue_al_principal_que_cambio_de_puerto(tmp_path, monkeypatch, sin_servidor_propio):
    viejo = puerto_cerrado()
    with principal_falso("aaa") as nuevo, principal_falso("bbb") as otro:
        monkeypatch.setenv(red.VARIABLE_PRUEBA, f"127.0.0.1:{viejo},127.0.0.1:{otro},127.0.0.1:{nuevo}")
        s = config_de_caja(tmp_path, f"http://127.0.0.1:{viejo}/", "aaa")
        abiertos = []
        monkeypatch.setattr(run, "cargar_settings", lambda: s)
        monkeypatch.setattr(run.webbrowser, "open", abiertos.append)
        assert run.consola() == 0
    assert abiertos == [f"http://127.0.0.1:{nuevo}/"]
    assert cargar_settings(tmp_path / "config.ini", base_dir=tmp_path).principal == f"http://127.0.0.1:{nuevo}/"


def test_run_en_una_caja_sin_principal_dice_que_revisar(tmp_path, monkeypatch, sin_servidor_propio):
    cerrado = puerto_cerrado()
    monkeypatch.setenv(red.VARIABLE_PRUEBA, f"127.0.0.1:{cerrado}")
    s = config_de_caja(tmp_path, f"http://127.0.0.1:{cerrado}/")
    dicho = []
    monkeypatch.setattr(run, "cargar_settings", lambda: s)
    monkeypatch.setattr(run, "decir", dicho.append)
    monkeypatch.setattr(run.webbrowser, "open", lambda url: pytest.fail("no debía abrir nada"))
    assert run.consola() == 1
    assert dicho == [red.SIN_PRINCIPAL]


def test_el_modo_servidor_no_arranca_en_una_caja(tmp_path, monkeypatch, sin_servidor_propio):
    s = config_de_caja(tmp_path, "http://127.0.0.1:8950/")
    monkeypatch.setattr(servidor, "cargar_settings", lambda: s)
    estado = tmp_path / "estado.txt"
    assert servidor.ejecutar(["--estado", str(estado)]) == 1
    assert servidor.MENSAJE_CAJA in estado.read_text(encoding="utf-8")
    assert not (tmp_path / "datos").exists()


# ---------------------------------------------------------------------------------------------------------------------
# app/ventana.py (forma normal de abrir) en una caja
# ---------------------------------------------------------------------------------------------------------------------
class VentanaFalsa:
    abiertas: list[str] = []

    def __init__(self, local, ident):
        self.local, self.ident = local, ident

    def abrir(self, url):
        VentanaFalsa.abiertas.append(url)
        return True

    def esperar(self, segundos):
        return []

    def abierta(self):
        return False          # la persona la cierra enseguida

    def ventanas(self):
        return []

    def guardar_pid(self, h):
        pass

    def borrar_pid(self):
        pass


@pytest.fixture
def caja_sin_ventana(monkeypatch, tmp_path):
    VentanaFalsa.abiertas = []
    monkeypatch.setenv(ventana.VARIABLE_PRUEBA, str(tmp_path / "pc"))
    monkeypatch.setattr(ventana, "Ventana", VentanaFalsa)
    monkeypatch.setattr(ventana, "configurar_registro", lambda settings: None)
    monkeypatch.setattr(ventana, "asegurar_accesos_directos", lambda ident, local: None)
    monkeypatch.setattr(ventana.threading, "excepthook", ventana.threading.excepthook)   # se restablece al final
    return VentanaFalsa


def test_la_caja_abre_su_ventana_en_el_principal(tmp_path, monkeypatch, caja_sin_ventana, sin_servidor_propio):
    with principal_falso("aaa") as p:
        monkeypatch.setenv(red.VARIABLE_PRUEBA, f"127.0.0.1:{p}")
        s = config_de_caja(tmp_path, f"http://127.0.0.1:{p}/")
        monkeypatch.setattr(ventana, "preguntar_reintentar", lambda texto: pytest.fail("no debía preguntar"))
        assert ventana._ejecutar_puesto(s, "prueba", ventana.carpeta_local(), None) == 0
    assert caja_sin_ventana.abiertas == [f"http://127.0.0.1:{p}/"]


def test_la_caja_sin_principal_pregunta_reintentar(tmp_path, monkeypatch, caja_sin_ventana):
    cerrado = puerto_cerrado()
    monkeypatch.setenv(red.VARIABLE_PRUEBA, f"127.0.0.1:{cerrado}")
    s = config_de_caja(tmp_path, f"http://127.0.0.1:{cerrado}/")
    preguntas = []
    respuestas = iter([True, False])                     # Reintentar y después Cancelar
    monkeypatch.setattr(ventana, "preguntar_reintentar", lambda texto: preguntas.append(texto) or next(respuestas))
    assert ventana._ejecutar_puesto(s, "prueba", ventana.carpeta_local(), None) == 1
    assert len(preguntas) == 2
    assert preguntas[0] == f"{red.SIN_PRINCIPAL}\n\nHaga clic en Reintentar para buscarlo otra vez."
    assert caja_sin_ventana.abiertas == []


def test_los_cuadros_de_windows_dicen_haga_clic():
    """Defectos del manual (17:00): los cuadros de Windows del programa y del instalador decían «Pulse Reintentar…» y
    «pulse Aceptar…»; la voz del programa es «haga clic en» (docs/manual/GUIA-DE-REDACCION.md, apartado 4)."""
    import re
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent
    for archivo in ("app/ventana.py", "instalador/instalar.py", "instalador/interfaz/index.html"):
        texto = (raiz / archivo).read_text(encoding="utf-8")
        assert not re.search(r"\b[Pp]ulse\b", texto), archivo
    assert "Cuando termine de trabajar, haga clic en Aceptar para cerrar el programa." in (
        raiz / "app" / "ventana.py").read_text(encoding="utf-8")


def test_abrir_una_caja_usa_el_modo_caja_y_suelta_el_candado(tmp_path, monkeypatch, caja_sin_ventana):
    ident = "prueba-" + uuid.uuid4().hex[:8]
    s = config_de_caja(tmp_path, "http://127.0.0.1:8950/")
    vistos = []

    def puesto(settings, ident_, local, activar):
        vistos.append((settings.principal, ident_, ventana.programa_abierto(ident_)))
        return 0

    monkeypatch.setattr(ventana, "id_copia", lambda base=None: ident)
    monkeypatch.setattr(ventana, "cargar_settings", lambda: s)
    monkeypatch.setattr(ventana, "_ejecutar_puesto", puesto)
    assert ventana.ejecutar(["--ventana"]) == 0
    assert vistos == [("http://127.0.0.1:8950/", ident, True)]   # con el candado tomado mientras trabaja
    assert ventana.programa_abierto(ident) is False               # y suelto al terminar
