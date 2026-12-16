"""Rendimiento con el cajero trabajando (punto 8a; hallazgos REN-02 y REN-03).

- REN-03: create_app baja el intervalo de relevo entre hilos a menos de 1 ms (en Windows, con 1 ms o mas, una
  exportacion larga frena cada lectura de la pistola hasta 1,5 s).
- REN-02: las rutas sincronas que devuelven mucho (extracto, caja del dia, cartera de un cliente, lista de movimientos)
  arman el JSON en el hilo de trabajo con comun.json_en_hilo: FastAPI ya no lo convierte en el bucle de eventos, que
  atiende a todos (el extracto de todo el rango lo frenaba ~0,4 s).
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app import main
from app.config import Settings
from app.web import comun

RUTAS_PESADAS = (
    "/api/cuentas/{efectivo}/extracto?desde=2026-03-01&hasta=2026-03-31",
    "/api/caja/2026-03-10",
    "/api/cartera/cliente/{cliente}",
    "/api/movimientos?desde=2026-03-01&hasta=2026-03-31",
)


def test_create_app_baja_el_intervalo_de_relevo(tmp_path):
    antes = sys.getswitchinterval()
    try:
        sys.setswitchinterval(0.005)
        main.create_app(Settings(data_dir=tmp_path / "datos", abrir_navegador=False))
        assert sys.getswitchinterval() == pytest.approx(main.INTERVALO_DE_RELEVO)
        assert main.INTERVALO_DE_RELEVO < 0.001     # con 1 ms Windows ya redondea la espera hacia arriba
    finally:
        sys.setswitchinterval(antes)


@pytest.fixture
def rutas_pesadas(admin, cuentas, venta):
    assert venta(admin, guia="700000000001").status_code == 200
    r = venta(admin, guia="700000000002", es_credito=True, tercero_nombre="Cliente Uno")
    assert r.status_code == 200, r.text
    return [ruta.format(efectivo=cuentas["efectivo"], cliente=r.json()["tercero_id"]) for ruta in RUTAS_PESADAS]


@pytest.fixture
def espia(monkeypatch):
    """Anota si FastAPI convirtio la respuesta (serialize_response corre en el bucle de eventos) y, cada vez que
    comun.json_en_hilo arma un JSON, si lo hizo dentro del bucle de eventos."""
    import fastapi.routing

    registro: dict[str, list] = {"fastapi": [], "en_el_bucle": []}
    convertir = fastapi.routing.serialize_response

    async def serialize_response(**datos):
        registro["fastapi"].append(True)
        return await convertir(**datos)

    monkeypatch.setattr(fastapi.routing, "serialize_response", serialize_response)
    armar = comun.RespuestaJSON.render

    def render(self, contenido):
        try:
            asyncio.get_running_loop()
            registro["en_el_bucle"].append(True)
        except RuntimeError:            # en un hilo de trabajo no hay bucle de eventos
            registro["en_el_bucle"].append(False)
        return armar(self, contenido)

    monkeypatch.setattr(comun.RespuestaJSON, "render", render)
    return registro


def test_rutas_pesadas_arman_el_json_en_el_hilo_de_trabajo(admin, rutas_pesadas, espia):
    for ruta in rutas_pesadas:
        espia["fastapi"].clear()
        espia["en_el_bucle"].clear()
        r = admin.get(ruta)
        assert r.status_code == 200, (ruta, r.text)
        assert r.headers["content-type"] == "application/json"
        assert espia["fastapi"] == [], ruta              # FastAPI no lo volvio a convertir
        assert espia["en_el_bucle"] == [False], ruta     # se armo una sola vez, fuera del bucle de eventos
    espia["fastapi"].clear()
    assert admin.get("/api/pendientes/conteo").status_code == 200
    assert espia["fastapi"] == [True]                    # la espia si ve las rutas que devuelven un dict


def test_rutas_pesadas_responden_lo_mismo_que_antes(admin, rutas_pesadas, monkeypatch):
    nuevas = [admin.get(ruta) for ruta in rutas_pesadas]
    monkeypatch.setattr(comun, "json_en_hilo", lambda datos: datos)     # como antes: FastAPI convierte el dict
    for ruta, nueva in zip(rutas_pesadas, nuevas):
        antes = admin.get(ruta)
        assert nueva.status_code == antes.status_code == 200, ruta
        assert json.loads(nueva.content) == json.loads(antes.content), ruta
    assert json.loads(nuevas[2].content)["tercero"]["nombre"] == "Cliente Uno"


def test_rutas_pesadas_con_el_cajero(cajero, admin, rutas_pesadas, permisos, espia):
    """Lo restringido (F15) tambien sale por el camino rapido: movimientos de hoy y propios, detalle de un cliente."""
    permisos(movimientos=False, cartera=False)
    for ruta in rutas_pesadas[1:]:
        espia["fastapi"].clear()
        r = cajero.get(ruta)
        assert r.status_code == 200, (ruta, r.text)
        assert espia["fastapi"] == [], ruta
    assert cajero.get(rutas_pesadas[3]).json()["solo_hoy_y_propios"] is True


def test_json_en_hilo_convierte_como_fastapi():
    """Lo que json.dumps no conoce (fechas, Decimal, conjuntos, rutas, bytes) sale igual que con FastAPI."""
    datos = {"fecha": dt.date(2026, 3, 10), "marca": dt.datetime(2026, 3, 10, 14, 5, 9), "valor": Decimal("15000"),
             "tasa": Decimal("0.5"), "conjunto": {3}, "tupla": (1, "a"), "ruta": Path("C:/datos/x.txt"),
             "bytes": "Pasto".encode(), "nulo": None, "texto": "Señora Muñoz «ñ» −$ 1.234", "lista": [{"a": 1.5}],
             7: "clave numerica", "si": True}
    respuesta = comun.json_en_hilo(datos)
    assert isinstance(respuesta, JSONResponse) and respuesta.status_code == 200
    assert respuesta.body == JSONResponse(jsonable_encoder(datos)).body


def test_json_en_hilo_con_otro_codigo():
    assert comun.json_en_hilo({"ok": True}, status_code=201).status_code == 201
