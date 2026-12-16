"""Arranque sin consola (punto 5c, API-14 e y g): app/servidor.py avisa «listo» solo cuando de verdad atiende, sus
errores llegan en espanol (nunca «NombreDeExcepcion: texto en ingles») y run.py funciona con pythonw.exe."""
from __future__ import annotations

import http.client
import json
import socket
import sqlite3
import threading
import time
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI

import run
from app import db, main, servidor
from app.config import ErrorDeConfiguracion, Settings


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def estados(monkeypatch):
    """Lo que servidor.ejecutar escribe para el lanzador (cada escritura, en orden)."""
    escritos: list[dict] = []
    monkeypatch.setattr(servidor, "escribir_estado", lambda ruta, datos: escritos.append(dict(datos)))
    return escritos


@pytest.fixture
def datos(tmp_path, monkeypatch):
    """servidor.ejecutar con una carpeta de datos temporal y sin tocar el registro de las pruebas."""
    s = Settings(data_dir=tmp_path / "datos", puerto=_puerto_libre(), abrir_navegador=False)
    monkeypatch.setattr(servidor, "cargar_settings", lambda: s)
    monkeypatch.setattr(servidor, "configurar_registro", lambda settings: settings.data_dir / "registro.log")
    return s


def _ejecutar() -> int:
    return servidor.ejecutar(["--servidor", "--estado", "estado.txt"])


# ---------------------------------------------------------------------------------------------------------------------
# Mensajes de arranque
# ---------------------------------------------------------------------------------------------------------------------
def test_error_de_configuracion_tal_cual(monkeypatch, estados):
    def falla():
        raise ErrorDeConfiguracion("En el archivo de configuración, el puerto «x» no sirve.")

    monkeypatch.setattr(servidor, "cargar_settings", falla)
    assert _ejecutar() == 1
    assert estados == [{"ok": 0, "error": "En el archivo de configuración, el puerto «x» no sirve.", "registro": ""}]


@pytest.mark.parametrize("error, esperado", [
    (db.ErrorDeMigracion("No se pudo actualizar la base de datos. Sus datos están intactos."),
     "No se pudo actualizar la base de datos. Sus datos están intactos."),
    (db.BaseOcupada(db.MENSAJE_OCUPADA), db.MENSAJE_OCUPADA),
    (ErrorDeConfiguracion("La carpeta de datos no sirve."), "La carpeta de datos no sirve."),
])
def test_errores_ya_redactados_llegan_tal_cual(monkeypatch, datos, estados, error, esperado):
    def falla(settings):
        raise error

    monkeypatch.setattr(main, "create_app", falla)
    assert _ejecutar() == 1
    assert len(estados) == 1 and estados[0]["ok"] == 0 and estados[0]["error"] == esperado


def test_base_danada_en_espanol(monkeypatch, datos, estados):
    def falla(settings):
        raise sqlite3.DatabaseError("file is not a database")

    monkeypatch.setattr(main, "create_app", falla)
    assert _ejecutar() == 1
    mensaje = estados[0]["error"]
    assert mensaje.startswith("No se pudo abrir la base de datos: el archivo de la base de datos no es una base de datos")
    assert "file is not" not in mensaje and str(datos.respaldos_dir) in mensaje


def test_error_inesperado_sin_nombres_en_ingles(monkeypatch, datos, estados):
    def falla(settings):
        raise RuntimeError("something broke in english")

    monkeypatch.setattr(main, "create_app", falla)
    assert _ejecutar() == 1
    mensaje = estados[0]["error"]
    assert "RuntimeError" not in mensaje and "english" not in mensaje
    assert mensaje.startswith("No se pudo iniciar el programa por un error inesperado.")
    assert "registro.log" in mensaje


def test_si_uvicorn_no_arranca_nunca_dice_listo(monkeypatch, datos, estados):
    @asynccontextmanager
    async def ciclo(app):
        raise RuntimeError("fallo al empezar")
        yield

    monkeypatch.setattr(main, "create_app", lambda settings: FastAPI(lifespan=ciclo))
    assert _ejecutar() == 1
    assert [e["ok"] for e in estados] == [0]
    assert estados[0]["error"].startswith("No se pudo iniciar el programa por un error inesperado.")


def test_dice_listo_cuando_ya_atiende(monkeypatch, datos, estados):
    detener = {}
    monkeypatch.setattr(servidor, "_vigilar_salida", lambda f, evento, padre: detener.setdefault("f", f))
    resultado = {}
    hilo = threading.Thread(target=lambda: resultado.setdefault("codigo", _ejecutar()), daemon=True)
    hilo.start()
    fin = time.monotonic() + 30
    while not estados and time.monotonic() < fin and hilo.is_alive():
        time.sleep(0.05)
    try:
        assert estados and estados[0]["ok"] == 1, estados
        puerto = estados[0]["puerto"]
        assert puerto == datos.puerto and estados[0]["url"] == f"http://127.0.0.1:{puerto}/"
        conexion = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
        conexion.request("GET", "/salud")
        respuesta = conexion.getresponse()
        assert respuesta.status == 200 and json.loads(respuesta.read())["app"] == "contabilidad"
        conexion.close()
    finally:
        if "f" in detener:
            detener["f"]()
        hilo.join(15)
    assert resultado.get("codigo") == 0 and len(estados) == 1


# ---------------------------------------------------------------------------------------------------------------------
# run.py sin consola (pythonw.exe)
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def sin_consola(monkeypatch):
    """Como con pythonw.exe. (sys.stdout = None se pone dentro de cada prueba: pytest lo cambia entre la preparacion
    y la prueba para capturar la salida.)"""
    avisos: list[str] = []
    monkeypatch.setattr(run, "hay_consola", lambda: False)
    monkeypatch.setattr(run, "_aviso_de_windows", avisos.append)
    return avisos


def test_sin_consola_es_sys_stdout_none(monkeypatch):
    assert run.hay_consola() is True
    monkeypatch.setattr(run.sys, "stdout", None)
    assert run.hay_consola() is False


def test_run_sin_consola_muestra_el_error_en_un_cuadro(monkeypatch, sin_consola):
    def falla():
        raise ErrorDeConfiguracion("En el archivo de configuración, el puerto «x» no sirve.")

    monkeypatch.setattr(run, "cargar_settings", falla)
    assert run.consola() == 1
    assert sin_consola == ["En el archivo de configuración, el puerto «x» no sirve."]


def test_run_restablecer_clave_sin_consola_indica_la_pantalla_de_ingreso(tmp_path, monkeypatch, sin_consola):
    monkeypatch.setattr(run, "cargar_settings", lambda: Settings(data_dir=tmp_path))
    assert run.restablecer_clave("admin") == 1
    assert len(sin_consola) == 1 and "¿Olvidó su contraseña?" in sin_consola[0]


def test_run_sin_consola_arranca_sin_la_configuracion_de_registro_de_uvicorn(tmp_path, monkeypatch, sin_consola):
    s = Settings(data_dir=tmp_path / "datos", puerto=_puerto_libre(), abrir_navegador=False)
    monkeypatch.setattr(run, "cargar_settings", lambda: s)
    monkeypatch.setattr(servidor, "configurar_registro", lambda settings: None)
    configuraciones = []
    monkeypatch.setattr("uvicorn.Server.run", lambda self, sockets=None: configuraciones.append(self.config))
    monkeypatch.setattr(run.sys, "stdout", None)                 # print() sin consola no falla
    monkeypatch.setattr(run.sys, "stderr", None)
    assert run.consola() == 0
    assert configuraciones and configuraciones[0].log_config is None and sin_consola == []
