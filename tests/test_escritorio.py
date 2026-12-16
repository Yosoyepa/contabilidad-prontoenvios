"""Escritorio de Windows (punto 6): /api/escritorio/* y services/escritorio.py.

Las pruebas automaticas no abren ventanas: reemplazan el cuadro y el Explorador. La prueba con el cuadro de verdad
(se abre y se cierra solo) corre solo si se pide: set CONTABILIDAD_PROBAR_CUADROS=1 antes de pytest.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.services import escritorio

LOCAL = ("127.0.0.1", 50124)


@pytest.fixture
def aqui(app, admin):
    """La administradora, desde este mismo computador."""
    return TestClient(app, client=LOCAL, cookies=admin.cookies)


@pytest.fixture
def explorador(monkeypatch):
    abiertas = []
    monkeypatch.setattr(escritorio, "abrir_carpeta", lambda ruta: abiertas.append(Path(ruta)))
    return abiertas


@pytest.fixture
def cuadro(monkeypatch):
    """Cuadro de mentira: anota lo que se pidio y devuelve lo que diga `respuesta`."""
    pedidos = []
    estado = {"respuesta": r"C:\Datos\Copias"}

    def carpeta(titulo=None, inicial=None, al_mostrar=None):
        pedidos.append(("carpeta", titulo, inicial))
        return estado["respuesta"]

    def archivo(titulo=None, tipos=(), inicial=None, al_mostrar=None):
        pedidos.append(("archivo", titulo, list(tipos), inicial))
        return estado["respuesta"]

    monkeypatch.setattr(escritorio, "elegir_carpeta", carpeta)
    monkeypatch.setattr(escritorio, "elegir_archivo", archivo)
    return pedidos, estado


RUTAS = ["/api/escritorio/elegir-carpeta", "/api/escritorio/elegir-archivo", "/api/escritorio/abrir-carpeta"]


@pytest.mark.parametrize("ruta", RUTAS)
def test_solo_la_administradora(app, cajero, ruta, cuadro, explorador):
    c = TestClient(app, client=LOCAL, cookies=cajero.cookies)
    r = c.post(ruta, json={"titulo": "x", "cual": "datos"})
    assert r.status_code == 403 and "administrador" in r.json()["detail"]
    assert cuadro[0] == [] and explorador == []


@pytest.mark.parametrize("ruta", RUTAS)
def test_solo_desde_este_computador(admin, ruta, cuadro, explorador):
    r = admin.post(ruta, json={"titulo": "x", "cual": "datos"})        # el TestClient normal es otro equipo
    assert r.status_code == 403 and r.json()["motivo"] == "otro_equipo" and "computador" in r.json()["detail"]
    assert cuadro[0] == [] and explorador == []


def test_desde_una_caja_dice_a_que_computador_ir(admin, cuadro, explorador):
    """Defectos del manual (17:00): decía «…solo se puede usar en el computador donde está instalado el programa…»; en
    una caja el programa también está instalado (como caja) y el cajero no sabía a cuál ir. Lo mismo en Copias de
    seguridad, que en una caja decía «Esto se elige en el computador donde está instalado el programa»."""
    from app.config import APP_DIR
    from app.web import deps

    frase = ("Esta opción solo se puede usar en el computador principal, porque abre una ventana de Windows en esa "
             "pantalla.")
    assert deps.MENSAJE_SOLO_ESTE_COMPUTADOR == frase
    assert admin.post(RUTAS[0], json={"titulo": "x"}).json()["detail"] == frase
    copias = (APP_DIR / "templates" / "config" / "_copias.html").read_text(encoding="utf-8")
    assert "donde está instalado el programa" not in copias
    assert copias.count("computador principal.") == 4


@pytest.mark.parametrize("ruta", RUTAS)
def test_pide_sesion(app, ruta):
    assert TestClient(app, client=LOCAL).post(ruta, json={}).status_code == 401


def test_elegir_carpeta(aqui, cuadro):
    pedidos, estado = cuadro
    r = aqui.post("/api/escritorio/elegir-carpeta", json={"titulo": "Carpeta de la segunda copia",
                                                          "inicial": r"D:\\"})
    assert r.status_code == 200 and r.json() == {"ruta": r"C:\Datos\Copias"}
    assert pedidos == [("carpeta", "Carpeta de la segunda copia", r"D:\\")]
    estado["respuesta"] = None                                          # la persona cancelo
    assert aqui.post("/api/escritorio/elegir-carpeta", json={}).json() == {"ruta": None}


def test_elegir_archivo_con_tipos(aqui, cuadro):
    pedidos, _ = cuadro
    r = aqui.post("/api/escritorio/elegir-archivo",
                  json={"titulo": "Libro de Excel", "tipos": [{"nombre": "Excel", "patron": "*.xlsx; *.xls"},
                                                             {"nombre": "Todos", "patron": "*.*"}]})
    assert r.status_code == 200 and r.json() == {"ruta": r"C:\Datos\Copias"}
    assert pedidos[-1] == ("archivo", "Libro de Excel", [("Excel", "*.xlsx;*.xls"), ("Todos", "*.*")], None)


@pytest.mark.parametrize("patron", ["C:\\Windows\\*.exe", "*.xlsx|*.exe", "", "xlsx", "*.x" + "y" * 20, "*.xl sx/"])
def test_elegir_archivo_rechaza_tipos_raros(aqui, cuadro, patron):
    r = aqui.post("/api/escritorio/elegir-archivo", json={"titulo": "x", "tipos": [{"nombre": "X", "patron": patron}]})
    assert r.status_code == 400 and "Tipo de archivo no válido" in r.json()["detail"]
    assert cuadro[0] == []


def test_un_cuadro_a_la_vez(aqui, monkeypatch):
    def ocupado(*a, **k):
        raise escritorio.CuadroOcupado()

    monkeypatch.setattr(escritorio, "elegir_carpeta", ocupado)
    r = aqui.post("/api/escritorio/elegir-carpeta", json={})
    assert r.status_code == 409 and r.json()["motivo"] == "cuadro_abierto"


def test_abrir_carpetas_del_programa(app, aqui, explorador):
    s = app.state.settings
    for cual, esperada in (("datos", s.data_dir), ("respaldos", s.respaldos_dir),
                           ("importaciones", s.importaciones_dir)):
        r = aqui.post("/api/escritorio/abrir-carpeta", json={"cual": cual})
        assert r.status_code == 200 and r.json() == {"ok": True, "ruta": str(esperada)}, cual
    assert explorador == [s.data_dir, s.respaldos_dir, s.importaciones_dir]


def test_abrir_carpetas_elegidas_en_configuracion(app, aqui, explorador, tmp_path):
    for cual in ("externa", "escaneos"):
        r = aqui.post("/api/escritorio/abrir-carpeta", json={"cual": cual})
        assert r.status_code == 400 and "Todavía no ha elegido" in r.json()["detail"], cual
    conn = db.conectar(app.state.settings.db_path)
    try:
        db.set_config(conn, "carpeta_respaldo_externo", str(tmp_path / "usb"))
        db.set_config(conn, "carpeta_escaneos", str(tmp_path))
        conn.commit()
    finally:
        conn.close()
    r = aqui.post("/api/escritorio/abrir-carpeta", json={"cual": "externa"})
    assert r.status_code == 400 and "No se encuentra" in r.json()["detail"]      # memoria desconectada
    r = aqui.post("/api/escritorio/abrir-carpeta", json={"cual": "escaneos"})
    assert r.status_code == 200 and explorador == [tmp_path]


@pytest.mark.parametrize("cual", ["", "C:\\Windows", "..", "DATOS", "temp"])
def test_abrir_carpeta_solo_las_conocidas(aqui, explorador, cual):
    r = aqui.post("/api/escritorio/abrir-carpeta", json={"cual": cual})
    assert r.status_code == 400 and "Carpeta no válida" in r.json()["detail"]
    assert explorador == []


def test_validaciones_del_servicio(tmp_path):
    assert escritorio.limpiar_titulo("  Copias\x00\n ", "x") == "Copias" and escritorio.limpiar_titulo("", "x") == "x"
    assert len(escritorio.limpiar_titulo("a" * 500, "x")) == escritorio.TITULO_MAXIMO
    assert escritorio._inicial(str(tmp_path)) == tmp_path
    assert escritorio._inicial("relativa") is None and escritorio._inicial(str(tmp_path / "no-existe")) is None
    with pytest.raises(escritorio.ErrorValidacion):
        escritorio.validar_tipos([{"nombre": f"T{i}", "patron": "*.txt"} for i in range(11)])


# ---------------------------------------------------------------------------------------------------------------------
# El cuadro de verdad (abre una ventana un momento): solo con CONTABILIDAD_PROBAR_CUADROS=1
# ---------------------------------------------------------------------------------------------------------------------
de_verdad = pytest.mark.skipif(os.name != "nt" or not os.environ.get("CONTABILIDAD_PROBAR_CUADROS"),
                               reason="abre el cuadro de Windows; pida la prueba con CONTABILIDAD_PROBAR_CUADROS=1")


def _postear(h: int, mensaje: int, wparam: int = 0) -> None:
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32")
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u32.PostMessageW(h, mensaje, wparam, 0)


@de_verdad
def test_cuadro_de_verdad_se_abre_y_se_cancela(tmp_path):
    vistos = []

    def cerrar(h):
        vistos.append(h)
        time.sleep(0.3)
        _postear(h, 0x0010)                     # WM_CLOSE: como cerrar el cuadro con la X

    assert escritorio.elegir_carpeta("Prueba automática", str(tmp_path), al_mostrar=cerrar) is None
    assert escritorio.elegir_archivo("Prueba automática", [("Excel", "*.xlsx")], str(tmp_path),
                                     al_mostrar=cerrar) is None
    assert len(vistos) == 2


@de_verdad
def test_cuadro_de_verdad_elige_una_carpeta(tmp_path):
    import ctypes
    from ctypes import wintypes

    destino = tmp_path / "elegida"
    destino.mkdir()
    u32 = ctypes.WinDLL("user32")
    u32.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.GetDlgItem.restype = wintypes.HWND
    u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_wchar_p]

    def escribir_y_aceptar(h):
        time.sleep(0.5)
        u32.SendMessageW(u32.GetDlgItem(h, 1152), 0x000C, 0, str(destino))     # WM_SETTEXT en «Carpeta:»
        _postear(h, 0x0111, 1)                  # Aceptar: entra en la carpeta escrita
        time.sleep(1.0)
        _postear(h, 0x0111, 1)                  # «Seleccionar carpeta»
        threading.Timer(3.0, _postear, (h, 0x0010)).start()                  # por si no eligio, no se queda abierto

    assert escritorio.elegir_carpeta("Prueba automática", str(tmp_path), al_mostrar=escribir_y_aceptar) == str(destino)
