"""Pruebas de config.ini, de la clave de las sesiones, de /salud y del modo consola de run.py
(API-05, API-06, API-09). Nunca usan el config.ini real del programa: cada prueba escribe el suyo en una carpeta
temporal."""
from __future__ import annotations

import http.server
import json
import logging
import socket
import threading

import pytest
from fastapi.testclient import TestClient

import run
from app import __version__, config, servidor
from app.config import ErrorDeConfiguracion, Settings, cargar_settings, clave_de_sesion
from app.main import create_app


@pytest.fixture(autouse=True)
def sin_variable_de_datos(monkeypatch):
    monkeypatch.delenv("CONTABILIDAD_DATOS", raising=False)


def escribir(tmp_path, texto: str, codificacion: str = "utf-8"):
    ruta = tmp_path / "config.ini"
    ruta.write_bytes(texto.encode(codificacion))
    return ruta


# ---------------------------------------------------------------- API-05: config.ini tolerante
def test_config_por_defecto_si_no_existe(tmp_path):
    ruta = tmp_path / "config.ini"
    s = cargar_settings(ruta)
    assert ruta.is_file() and "[servidor]" in ruta.read_text(encoding="utf-8")
    assert (s.host, s.puerto, s.abrir_navegador) == ("127.0.0.1", 8765, True)
    assert s.data_dir == config.BASE_DIR / "datos"
    assert not s.data_dir.exists() or s.data_dir.is_dir()     # cargar no crea la carpeta de datos


@pytest.mark.parametrize("codificacion", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_config_guardado_con_el_bloc_de_notas(tmp_path, codificacion):
    carpeta = tmp_path / "Contabilidad Señora Ñandú"
    ruta = escribir(tmp_path, f"[servidor]\nhost = 0.0.0.0\npuerto = 8899\n\n[datos]\ncarpeta = {carpeta}\n",
                    codificacion)
    s = cargar_settings(ruta)
    assert (s.host, s.puerto, s.data_dir) == ("0.0.0.0", 8899, carpeta)


def test_config_escrito_a_mano(tmp_path):
    texto = ("puerto = 9001 ; puerto sin seccion\n"
             "  [Servidor]\n"
             "   HOST = \"127.0.0.1\"   # comillas y comentario\n"
             "abrir_navegador = no ; que no abra\n"
             "linea sin igual que no se entiende\n"
             "[datos]\n"
             "carpeta = \"datos de prueba\"\n"
             "[datos]\n")
    s = cargar_settings(escribir(tmp_path, texto))
    assert (s.host, s.puerto, s.abrir_navegador) == ("127.0.0.1", 9001, False)
    assert s.data_dir == config.BASE_DIR / "datos de prueba"      # relativa: desde la carpeta del programa


@pytest.mark.parametrize("valor", ["abc", "80", "70000", "-1", "8765x"])
def test_puerto_que_no_sirve(tmp_path, valor):
    with pytest.raises(ErrorDeConfiguracion) as e:
        cargar_settings(escribir(tmp_path, f"[servidor]\npuerto = {valor}\n"))
    assert "puerto" in str(e.value) and "1024" in str(e.value)


@pytest.mark.parametrize("valor,esperado", [("localhost", "127.0.0.1"), ("", "127.0.0.1"), ("*", "0.0.0.0"),
                                            ("todos", "0.0.0.0"), ("192.168.1.20", "192.168.1.20")])
def test_host(tmp_path, valor, esperado):
    assert cargar_settings(escribir(tmp_path, f"[servidor]\nhost = {valor}\n")).host == esperado


def test_host_que_no_sirve(tmp_path):
    with pytest.raises(ErrorDeConfiguracion, match="host"):
        cargar_settings(escribir(tmp_path, "[servidor]\nhost = mi-servidor\n"))


def test_config_que_no_se_puede_leer(tmp_path):
    ruta = tmp_path / "config.ini"
    ruta.mkdir()                       # una carpeta con ese nombre: no se puede leer como archivo
    with pytest.raises(ErrorDeConfiguracion, match="No se pudo leer"):
        cargar_settings(ruta)


def test_carpeta_de_datos_por_variable(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTABILIDAD_DATOS", str(tmp_path / "otra"))
    s = cargar_settings(escribir(tmp_path, "[datos]\ncarpeta = C:\\no-se-usa\n"))
    assert s.data_dir == tmp_path / "otra"


# ---------------------------------------------------------------- API-09: clave de las sesiones
def test_clave_de_las_sesiones(tmp_path):
    ruta = tmp_path / ".clave_sesion"
    clave = clave_de_sesion(ruta)
    assert len(clave) == 64 and ruta.read_text(encoding="ascii") == clave
    assert clave_de_sesion(ruta) == clave                   # se conserva
    ruta.write_text("dañada", encoding="utf-8")
    nueva = clave_de_sesion(ruta)
    assert nueva != clave and len(nueva) == 64 and ruta.read_text(encoding="ascii") == nueva
    ruta.write_bytes(b"\xff\xfe\x00")                        # ilegible
    assert len(clave_de_sesion(ruta)) == 64
    assert not list(tmp_path.glob("*.tmp"))                  # sin temporales sueltos


def test_clave_en_memoria_si_no_se_puede_guardar(tmp_path):
    ruta = tmp_path / "no-existe" / ".clave_sesion"          # carpeta que no existe: no se puede escribir
    assert len(clave_de_sesion(ruta)) == 64


def test_ensure_dirs_y_clave(tmp_path):
    s = Settings(data_dir=tmp_path / "datos")
    s.ensure_dirs()
    assert s.secret_key and (s.data_dir / ".clave_sesion").read_text(encoding="ascii") == s.secret_key
    for d in (s.adjuntos_dir, s.importaciones_dir, s.respaldos_dir, s.temp_dir):
        assert d.is_dir()
    otra = Settings(data_dir=tmp_path / "datos")
    otra.ensure_dirs()
    assert otra.secret_key == s.secret_key                   # la misma al reiniciar: las sesiones siguen
    fija = Settings(data_dir=tmp_path / "datos", secret_key="prueba")
    fija.ensure_dirs()
    assert fija.secret_key == "prueba"


def test_identificador_de_la_carpeta(tmp_path):
    a = Settings(data_dir=tmp_path / "Datos").identificador
    assert a == Settings(data_dir=tmp_path / "datos").identificador          # Windows no distingue mayusculas
    assert a != Settings(data_dir=tmp_path / "otros").identificador
    assert len(a) == 12 and str(tmp_path) not in a


# ---------------------------------------------------------------- API-06: /salud y modo consola
def test_salud_es_publica_y_no_dice_nada_del_negocio(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "datos", abrir_navegador=False))
    r = TestClient(app).get("/salud")
    assert r.status_code == 200
    d = r.json()
    # Solo estas cinco claves: el nombre del computador y si atiende a la red (las cajas y el instalador encuentran
    # asi al computador principal), nunca datos del negocio.
    assert set(d) == {"app", "version", "instancia", "equipo", "red"}
    assert {k: d[k] for k in ("app", "version", "instancia")} == {
        "app": "contabilidad", "version": __version__, "instancia": app.state.settings.identificador}
    assert isinstance(d["equipo"], str) and d["equipo"]
    assert d["red"] is False                     # por defecto solo atiende a este computador (127.0.0.1)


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


def _puertos_seguidos(n: int) -> int:
    """Primer puerto de n puertos libres seguidos."""
    for _ in range(50):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            inicio = s.getsockname()[1]
        if inicio + n < 65000 and all(run._puerto_libre("127.0.0.1", inicio + i) for i in range(n)):
            return inicio
    pytest.skip("no hay puertos libres seguidos")


def _servidor_falso(puerto: int, respuesta: dict):
    manejador = type("Manejador", (_Salud,), {"respuesta": respuesta})
    srv = _Servidor(("127.0.0.1", puerto), manejador)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_run_encuentra_el_programa_ya_abierto_aunque_cambie_de_puerto(tmp_path, monkeypatch):
    monkeypatch.setattr(servidor, "PUERTOS_ALTERNOS", 3)
    inicio = _puertos_seguidos(3)
    s = Settings(data_dir=tmp_path / "datos", puerto=inicio)
    otro = _servidor_falso(inicio, {"app": "otro programa"})                       # puerto ocupado por otro
    copia = _servidor_falso(inicio + 1, {"app": "contabilidad", "instancia": "otra-carpeta"})
    try:
        assert run.buscar_instancia(s) is None
        este = _servidor_falso(inicio + 2, {"app": "contabilidad", "instancia": s.identificador})
        try:
            assert run.buscar_instancia(s) == inicio + 2
            abiertos = []
            monkeypatch.setattr(run, "cargar_settings", lambda: s)
            monkeypatch.setattr(run.webbrowser, "open", abiertos.append)
            monkeypatch.setattr(run.time, "sleep", lambda x: None)
            assert run.consola() == 0
            assert abiertos == [f"http://127.0.0.1:{inicio + 2}/"]
        finally:
            este.shutdown()
            este.server_close()
    finally:
        for srv in (otro, copia):
            srv.shutdown()
            srv.server_close()


def test_run_en_consola_usa_el_siguiente_puerto_libre(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(servidor, "PUERTOS_ALTERNOS", 3)
    inicio = _puertos_seguidos(3)
    s = Settings(data_dir=tmp_path / "datos", puerto=inicio, abrir_navegador=False)
    otro = _servidor_falso(inicio, {"app": "otro programa"})
    escuchando = []
    monkeypatch.setattr(run, "cargar_settings", lambda: s)
    monkeypatch.setattr(servidor, "configurar_registro", lambda settings: None)
    monkeypatch.setattr("uvicorn.Server.run", lambda self, sockets=None: escuchando.append(sockets[0].getsockname()[1]))
    raiz = logging.getLogger()
    antes = list(raiz.handlers)
    try:
        assert run.consola() == 0
    finally:
        for h in raiz.handlers[:]:
            if h not in antes:
                raiz.removeHandler(h)
        otro.shutdown()
        otro.server_close()
    assert escuchando == [inicio + 1]
    salida = capsys.readouterr().out
    assert f"El puerto {inicio} estaba ocupado; se usa el {inicio + 1}." in salida
    assert f"http://127.0.0.1:{inicio + 1}/" in salida


def test_run_muestra_el_error_de_configuracion(monkeypatch, capsys):
    def falla():
        raise ErrorDeConfiguracion("En el archivo de configuración, el puerto «x» no sirve.")

    monkeypatch.setattr(run, "cargar_settings", falla)
    assert run.consola() == 1
    assert run.restablecer_clave("admin") == 1
    assert capsys.readouterr().out.count("el puerto «x» no sirve") == 2
