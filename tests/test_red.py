"""Buscar el computador principal en la red (app/red.py, docs/INSTALADOR.md).

Nada sale de este computador: cada prueba limita la búsqueda con CONTABILIDAD_RED_PRUEBA a puertos de 127.0.0.1 donde
escuchan servidores de mentira que contestan /salud (en puertos que elige Windows, así no chocan con nada).
"""
from __future__ import annotations

import contextlib
import http.server
import json
import socket
import threading
import time

import pytest

from app import red
from app.config import PUERTO_POR_DEFECTO, Settings, cargar_settings


# ---------------------------------------------------------------------------------------------------------------------
# Servidores de mentira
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
def servidor_falso(respuesta: dict):
    """Un «programa» en 127.0.0.1 que contesta /salud con `respuesta`. Da su puerto."""
    srv = _Servidor(("127.0.0.1", 0), type("Manejador", (_Salud,), {"respuesta": respuesta}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


def contabilidad(instancia: str, equipo: str = "PRINCIPAL-1") -> dict:
    return {"app": "contabilidad", "version": "1.1.0", "instancia": instancia, "equipo": equipo, "red": True}


def puerto_cerrado() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def solo(monkeypatch, *puertos: int) -> None:
    """La búsqueda solo toca esos puertos de 127.0.0.1."""
    monkeypatch.setenv(red.VARIABLE_PRUEBA, ",".join(f"127.0.0.1:{p}" for p in puertos))


@pytest.fixture(autouse=True)
def sin_red_de_verdad(monkeypatch):
    """Por si alguna prueba olvida decir dónde buscar: nunca la red de la oficina."""
    monkeypatch.setenv(red.VARIABLE_PRUEBA, f"127.0.0.1:{puerto_cerrado()}")


# ---------------------------------------------------------------------------------------------------------------------
def test_los_puertos_son_los_del_programa():
    from app import servidor

    assert red.puertos() == list(range(PUERTO_POR_DEFECTO, PUERTO_POR_DEFECTO + servidor.PUERTOS_ALTERNOS))
    assert red.puertos()[0] == 8765 and len(red.puertos()) == 30


def test_direcciones_de_prueba(monkeypatch):
    monkeypatch.setenv(red.VARIABLE_PRUEBA, "127.0.0.1:8950-8952, 127.0.0.1:9001;no-es-ip:80 127.0.0.2")
    assert red.destinos_de_prueba() == [("127.0.0.1", [8950, 8951, 8952]), ("127.0.0.1", [9001]),
                                        ("127.0.0.2", red.puertos())]
    monkeypatch.delenv(red.VARIABLE_PRUEBA)
    assert red.destinos_de_prueba() is None


def test_partes_y_encontrado():
    assert red.partes("http://192.168.1.20:8770/") == ("192.168.1.20", 8770)
    assert red.partes("http://CAJA-1:8765/") == ("CAJA-1", 8765)
    uno = red.encontrado("192.168.1.20", 8770, contabilidad("abc"))
    assert uno == {"url": "http://192.168.1.20:8770/", "ip": "192.168.1.20", "puerto": 8770, "equipo": "PRINCIPAL-1",
                   "instancia": "abc", "version": "1.1.0", "red": True}


def test_redes_de_este_computador():
    for ip, mascara in red.direcciones_locales():
        assert not ip.startswith(("127.", "169.254."))
    for r in red.redes_locales():
        assert r.prefixlen >= 24 and not r.is_loopback
    assert isinstance(red.equipo_local()["equipo"], str) and red.equipo_local()["equipo"]


def test_sondear_ve_los_puertos_abiertos(monkeypatch):
    with servidor_falso(contabilidad("a")) as p1, servidor_falso({"app": "otro"}) as p2:
        cerrado = puerto_cerrado()
        inicio = time.monotonic()
        abiertos, vivos = red.sondear([("127.0.0.1", p1), ("127.0.0.1", cerrado), ("127.0.0.1", p2)], espera=0.8)
        assert time.monotonic() - inicio < 3
    assert abiertos == [("127.0.0.1", p1), ("127.0.0.1", p2)]
    assert "127.0.0.1" in vivos


def test_buscar_se_queda_con_contabilidad_una_vez_por_instancia(monkeypatch):
    with servidor_falso(contabilidad("aaa", "PC-A")) as a, servidor_falso({"app": "otro programa"}) as otro, \
            servidor_falso(contabilidad("bbb", "PC-B")) as b, servidor_falso(contabilidad("aaa", "PC-A")) as a2:
        solo(monkeypatch, a, otro, b, a2, puerto_cerrado())
        hallados = red.buscar()
        assert [(h["puerto"], h["instancia"], h["equipo"]) for h in hallados] == [(a, "aaa", "PC-A"), (b, "bbb", "PC-B")]
        assert hallados[0]["url"] == f"http://127.0.0.1:{a}/" and hallados[0]["version"] == "1.1.0"
        assert [h["puerto"] for h in red.buscar("bbb")] == [b]
        assert red.buscar("ccc") == []


def test_probar_lo_que_escribio_la_persona(monkeypatch):
    with servidor_falso(contabilidad("aaa")) as p:
        cerrado = puerto_cerrado()
        solo(monkeypatch, p, cerrado)
        assert [h["puerto"] for h in red.probar(f"127.0.0.1:{p}")] == [p]
        assert [h["puerto"] for h in red.probar(f"http://localhost:{p}/")] == [p]
        assert red.probar(f"127.0.0.1:{cerrado}") == []
        # Con la variable de prueba no se le preguntan nombres a la red ni se tocan otras direcciones
        assert red.probar("EQUIPO-QUE-NO-EXISTE") == []
        assert red.probar(f"10.1.2.3:{p}") == []
        with pytest.raises(ValueError):
            red.probar("dos palabras")
        with pytest.raises(ValueError):
            red.probar("")


def test_con_la_variable_de_prueba_probar_solo_toca_sus_puertos(monkeypatch):
    """H5: «127.0.0.1» o «localhost» sin puerto iban a los puertos de verdad (8765-8794), donde puede estar abierto el
    programa de la oficina. Con CONTABILIDAD_RED_PRUEBA solo se tocan sus puertos, también al abrir una caja."""
    with servidor_falso(contabilidad("aaa")) as p:
        cerrado = puerto_cerrado()
        solo(monkeypatch, p, cerrado)
        tocados = []
        original = red.sondear
        monkeypatch.setattr(red, "sondear", lambda destinos, *a, **k: tocados.extend(destinos) or original(destinos, *a, **k))
        assert [h["puerto"] for h in red.probar("127.0.0.1")] == [p]
        assert [h["puerto"] for h in red.probar("localhost")] == [p]
        assert [h["puerto"] for h in red.probar(f"127.0.0.1:{p}")] == [p]
        assert red.probar(f"127.0.0.1:{PUERTO_POR_DEFECTO}") == []
        assert tocados and set(tocados) <= {("127.0.0.1", p), ("127.0.0.1", cerrado)}
        consultas = []
        monkeypatch.setattr(red, "consultar_salud", lambda h, puerto, *a, **k: consultas.append((h, puerto)))
        red.localizar(f"http://127.0.0.1:{PUERTO_POR_DEFECTO}/", "aaa", "")
        assert consultas and all(puerto in (p, cerrado) for _, puerto in consultas)


def test_localizar_en_la_direccion_guardada(monkeypatch):
    with servidor_falso(contabilidad("aaa")) as p:
        solo(monkeypatch, p)
        llamadas = []
        monkeypatch.setattr(red, "buscar", lambda *a, **k: llamadas.append(a) or [])
        uno = red.localizar(f"http://127.0.0.1:{p}/", "aaa", "PRINCIPAL-1")
    assert uno["url"] == f"http://127.0.0.1:{p}/" and uno["instancia"] == "aaa"
    assert llamadas == []          # respondió donde estaba: no se buscó en la red


def test_localizar_cuando_el_principal_cambio_de_puerto(monkeypatch):
    with servidor_falso(contabilidad("aaa")) as viejo:
        pass                                                   # se cerró: el principal ya no está ahí
    with servidor_falso(contabilidad("bbb")) as otro, servidor_falso(contabilidad("aaa")) as nuevo:
        solo(monkeypatch, viejo, otro, nuevo)
        uno = red.localizar(f"http://127.0.0.1:{viejo}/", "aaa", "")
        assert uno["url"] == f"http://127.0.0.1:{nuevo}/"
        # En la dirección guardada responde OTRO Contabilidad: no sirve, se busca el de la instancia
        uno = red.localizar(f"http://127.0.0.1:{otro}/", "aaa", "")
        assert uno["url"] == f"http://127.0.0.1:{nuevo}/"


def test_localizar_sin_instancia_solo_si_no_hay_duda(monkeypatch):
    cerrado = puerto_cerrado()
    with servidor_falso(contabilidad("aaa")) as a:
        solo(monkeypatch, cerrado, a)
        assert red.localizar(f"http://127.0.0.1:{cerrado}/")["url"] == f"http://127.0.0.1:{a}/"
        with servidor_falso(contabilidad("bbb")) as b:
            solo(monkeypatch, cerrado, a, b)
            assert red.localizar(f"http://127.0.0.1:{cerrado}/") is None
    solo(monkeypatch, cerrado)
    assert red.localizar(f"http://127.0.0.1:{cerrado}/", "aaa", "PRINCIPAL-1") is None


def test_recordar_guarda_la_direccion_nueva_sin_perder_comentarios(tmp_path):
    archivo = tmp_path / "config.ini"
    archivo.write_text("[servidor]\nhost = 127.0.0.1 ; solo aqui\n\n[puesto]\n; la caja\nprincipal = http://127.0.0.1:8950/\n"
                       "instancia = aaa\nequipo = PC-A\n", encoding="utf-8")
    s = cargar_settings(archivo, base_dir=tmp_path)
    assert s.es_puesto and s.archivo_config == archivo
    hallado = red.encontrado("127.0.0.1", 8953, contabilidad("aaa", "PC-A"))
    assert red.recordar(s, hallado) is True
    texto = archivo.read_text(encoding="utf-8")
    assert "principal = http://127.0.0.1:8953/" in texto
    assert "; la caja" in texto and "host = 127.0.0.1 ; solo aqui" in texto
    assert s.principal == "http://127.0.0.1:8953/"
    assert cargar_settings(archivo, base_dir=tmp_path).principal == "http://127.0.0.1:8953/"
    antes = archivo.read_bytes()
    assert red.recordar(s, hallado) is False                     # nada cambió: no se escribe
    assert archivo.read_bytes() == antes


def test_recordar_sin_archivo_no_escribe(tmp_path):
    s = Settings(data_dir=tmp_path, principal="http://127.0.0.1:8950/")
    assert red.recordar(s, red.encontrado("127.0.0.1", 8951, contabilidad("aaa"))) is False
    assert s.principal == "http://127.0.0.1:8950/"
