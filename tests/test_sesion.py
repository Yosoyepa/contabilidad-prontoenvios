"""Sesion (puntos 5 y 5b, pedidos IS-2, BS-2, BS-4 y BS-5): POST /api/sesion/ingresar, /login?volver=, sesion
vencida, restablecer la contrasena desde este computador, primer uso en 3 pasos y `ahora` en el contrato."""
from __future__ import annotations

import re
import time

import pytest
from fastapi.testclient import TestClient

from app.services import escritorio, recuperar_clave

CLAVE_ADMIN = "prueba-admin-123"
CLAVE_CAJERO = "prueba-cajero-123"
LOCAL = ("127.0.0.1", 50123)          # peticion hecha en este mismo computador


def bitacora(sql, accion: str) -> list[dict]:
    return sql("SELECT * FROM bitacora WHERE accion = ? ORDER BY id", (accion,))


def ingresar(cliente, usuario: str, clave: str):
    return cliente.post("/api/sesion/ingresar", json={"usuario": usuario, "clave": clave})


# ---------------------------------------------------------------------------------------------------------------------
# POST /api/sesion/ingresar
# ---------------------------------------------------------------------------------------------------------------------
def test_ingresar_deja_la_sesion_y_lo_anota(app, admin, sql):
    c = TestClient(app)
    assert c.get("/api/pendientes/conteo").status_code == 401
    r = ingresar(c, " Admin ", CLAVE_ADMIN)
    assert r.status_code == 200, r.text
    assert r.json() == {"usuario": {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}}
    assert c.get("/api/pendientes/conteo").status_code == 200            # la cookie vino en la respuesta
    b = bitacora(sql, "iniciar_sesion")[-1]
    assert b["usuario_id"] == 1 and b["detalle"].startswith("desde ")
    assert bitacora(sql, "cambio_de_persona") == []


def test_ingresar_con_clave_mala_conserva_la_sesion_que_habia(app, admin, sql):
    r = ingresar(admin, "admin", "otra-cosa")
    assert r.status_code == 401 and r.json()["detail"] == "Usuario o contraseña incorrectos."
    assert admin.get("/api/pendientes/conteo").status_code == 200
    f = bitacora(sql, "inicio_fallido")[-1]
    assert f["entidad_id"] == 1 and "«admin»" in f["detalle"]
    assert ingresar(TestClient(app), "nadie", "x").status_code == 401
    assert bitacora(sql, "inicio_fallido")[-1]["entidad_id"] is None
    assert ingresar(TestClient(app), "", "").status_code == 401


def test_cambio_de_persona(app, admin, cajero, sql):
    r = ingresar(admin, "cajero", CLAVE_CAJERO)
    assert r.status_code == 200 and r.json()["usuario"]["rol"] == "cajero"
    assert admin.get("/api/historial").status_code == 403                # ahora es el cajero
    cambio = bitacora(sql, "cambio_de_persona")
    assert len(cambio) == 1 and cambio[0]["usuario_id"] == r.json()["usuario"]["id"]
    assert "Administradora" in cambio[0]["detalle"]
    # la misma persona otra vez no es un cambio de persona
    assert ingresar(admin, "cajero", CLAVE_CAJERO).status_code == 200
    assert len(bitacora(sql, "cambio_de_persona")) == 1


def test_ingresar_comparte_el_freno_del_ingreso(app, admin):
    c = TestClient(app)
    for _ in range(3):
        assert c.post("/login", data={"usuario": "admin", "clave": "mala"}).status_code == 401
    for _ in range(2):
        assert ingresar(c, "admin", "mala").status_code == 401
    r = ingresar(c, "admin", CLAVE_ADMIN)                                # bien escrita, pero hay que esperar
    assert r.status_code == 429 and "Espere" in r.json()["detail"] and int(r.headers["retry-after"]) > 0
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN})
    assert r.status_code == 429


def test_ingresar_usuario_desactivado(app, cajero, sql):
    sql("UPDATE usuarios SET activo = 0 WHERE usuario = 'cajero'")
    assert ingresar(TestClient(app), "cajero", CLAVE_CAJERO).status_code == 401


# ---------------------------------------------------------------------------------------------------------------------
# /login?volver= (IS-2), campo oculto volver y sesion vencida (BS-4)
# ---------------------------------------------------------------------------------------------------------------------
def test_login_vuelve_a_la_ruta_pedida(app, admin):
    c = TestClient(app)
    r = c.get("/login", params={"volver": "/movimientos?q=taxi&todas=1"})
    assert r.status_code == 200 and r.context["volver"] == "/movimientos?q=taxi&todas=1"
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/movimientos?q=taxi&todas=1"


def test_login_con_el_campo_oculto_volver(app, admin):
    c = TestClient(app)
    c.get("/login", params={"volver": "/caja"})
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN, "volver": "/cartera"},
               follow_redirects=False)
    assert r.headers["location"] == "/cartera"                           # el campo gana sobre lo guardado


@pytest.mark.parametrize("malo", ["//otro.sitio/x", "https://otro.sitio/", "/api/movimientos", "/login",
                                  "\\\\otro\\x", "caja", "/salir"])
def test_login_nunca_vuelve_a_otro_sitio(app, admin, malo):
    c = TestClient(app)
    assert c.get("/login", params={"volver": malo}).context["volver"] is None
    r = c.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN, "volver": malo}, follow_redirects=False)
    assert r.headers["location"] == "/"


def test_pagina_con_la_sesion_vencida_lleva_al_ingreso_con_aviso(app, admin, entrar):
    entrar("admin", CLAVE_ADMIN).post("/salir")          # salir anula todas las sesiones de esa persona
    r = admin.get("/caja", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?vencida=1"
    assert admin.get("/login?vencida=1").context["sesion_vencida"] is True
    r = admin.post("/login", data={"usuario": "admin", "clave": CLAVE_ADMIN}, follow_redirects=False)
    assert r.headers["location"] == "/caja"                              # vuelve a donde estaba
    # primera visita, sin sesion: sin aviso
    assert TestClient(app).get("/caja", follow_redirects=False).headers["location"] == "/login"
    assert TestClient(app).get("/login").context["sesion_vencida"] is False
    # la API sigue respondiendo 401 (app.js abre su dialogo)
    entrar("admin", CLAVE_ADMIN).post("/salir")
    assert admin.get("/api/pendientes/conteo").status_code == 401


# ---------------------------------------------------------------------------------------------------------------------
# Restablecer la contrasena desde este computador (5b)
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def explorador(monkeypatch):
    """No abre el Explorador de verdad: anota que archivo se habria mostrado."""
    mostrados = []
    monkeypatch.setattr(escritorio, "mostrar_archivo", lambda ruta: mostrados.append(ruta))
    return mostrados


def archivo(app):
    return app.state.settings.data_dir / recuperar_clave.ARCHIVO


def codigo_del_archivo(app) -> str:
    return re.search(r"\b(\d{6})\b", archivo(app).read_text(encoding="utf-8-sig")).group(1)


def iniciar(cliente, usuario="admin"):
    return cliente.post("/api/sesion/restablecer/iniciar", json={"usuario": usuario})


def confirmar(cliente, codigo, nueva="otra-clave-larga", usuario="admin"):
    return cliente.post("/api/sesion/restablecer/confirmar", json={"usuario": usuario, "codigo": codigo,
                                                                   "nueva": nueva})


def otro_codigo(codigo: str) -> str:
    return "000000" if codigo != "000000" else "111111"


def test_restablecer_solo_desde_este_computador(app, admin, explorador):
    r = iniciar(TestClient(app))                    # el TestClient normal no es 127.0.0.1
    assert r.status_code == 403 and "computador" in r.json()["detail"]
    assert not archivo(app).exists() and explorador == []
    assert confirmar(TestClient(app), "123456").status_code == 403


def test_en_una_caja_no_ofrece_restablecer_desde_este_computador(app, cajero):
    """Una caja abre el programa del computador principal por la red: «¿Olvidó su contraseña?» le ofrecía «Restablecer
    desde este computador», que ahí responde 403. Ahora no sale y el texto dice qué hacer (lo mismo la ayuda del cajero
    y Configuración › Mi contraseña); en este computador sigue igual."""
    h = TestClient(app).get("/login").text                     # el TestClient normal es otro equipo de la red
    assert "¿Olvidó su contraseña?" in h
    assert "Restablecer desde este computador" not in h and "/api/sesion/restablecer/" not in h
    assert "La administradora le pone una nueva en <strong>Configuración › Usuarios y permisos</strong>." in h
    assert "restablézcala en el computador principal" in h
    # el pie tampoco dice que los datos están en ese equipo
    assert "Los datos se guardan en el computador principal." in h and "solo en este computador" not in h
    h = TestClient(app, client=LOCAL).get("/login").text
    assert "Restablecer desde este computador" in h and "/api/sesion/restablecer/iniciar" in h
    assert "computador principal" not in h and "Los datos se guardan solo en este computador." in h
    for cliente, quien in ((cajero, "otro equipo"), (TestClient(app, client=LOCAL), "este computador")):
        if quien == "este computador":
            r = cliente.post("/login", data={"usuario": "cajero", "clave": CLAVE_CAJERO}, follow_redirects=False)
            assert r.status_code == 303
        ayuda = cliente.get("/ayuda/configuracion?panel=1").text
        mi_clave = cliente.get("/configuracion/mi-clave").text
        for texto in (ayuda, mi_clave):
            texto = re.sub(r"\s+", " ", texto)
            assert ("¿Olvidó su contraseña?" in texto) == (quien == "este computador"), quien
            assert ("la administradora le pone una nueva en Configuración › Usuarios y permisos." in texto) == (
                quien == "otro equipo"), quien


def test_restablecer_la_contrasena(app, admin, explorador, sql):
    c = TestClient(app, client=LOCAL)
    r = iniciar(c, " Admin ")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert explorador == [archivo(app)]
    texto = archivo(app).read_text(encoding="utf-8-sig")
    assert "Administradora" in texto and "10 minutos" in texto
    assert archivo(app).read_bytes().startswith(b"\xef\xbb\xbf") and b"\r\n" in archivo(app).read_bytes()  # Bloc de notas
    codigo = codigo_del_archivo(app)

    r = confirmar(c, otro_codigo(codigo))
    assert r.status_code == 400 and "código" in r.json()["detail"]
    r = confirmar(c, codigo, nueva="corta")                       # no gasta el codigo
    assert r.status_code == 400 and "8 caracteres" in r.json()["detail"]
    r = confirmar(c, f" {codigo[:3]} {codigo[3:]} ")              # con espacios tambien sirve
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert not archivo(app).exists()

    assert admin.get("/api/pendientes/conteo").status_code == 401       # las sesiones de antes quedaron anuladas
    assert ingresar(TestClient(app), "admin", CLAVE_ADMIN).status_code == 401
    assert ingresar(TestClient(app), "admin", "otra-clave-larga").status_code == 200
    assert confirmar(c, codigo, nueva="tercera-clave-larga").status_code == 400     # sirve una sola vez

    acciones = {b["accion"] for b in sql("SELECT accion FROM bitacora")}
    assert {"restablecer_clave_pedido", "restablecer_clave_fallido", "restablecer_clave"} <= acciones


def test_restablecer_usuario_que_no_existe_responde_igual(app, admin, explorador):
    c = TestClient(app, client=LOCAL)
    r = iniciar(c, "nadie")
    assert r.status_code == 200 and r.json() == {"ok": True} and explorador == [archivo(app)]
    texto = archivo(app).read_text(encoding="utf-8-sig")
    assert "«nadie»" in texto and "admin" in texto and not re.search(r"\b\d{6}\b", texto)
    assert confirmar(c, "123456", usuario="nadie").status_code == 400


def test_restablecer_codigo_vencido(app, admin, explorador, monkeypatch):
    c = TestClient(app, client=LOCAL)
    iniciar(c)
    codigo = codigo_del_archivo(app)
    codigos = app.state.codigos_clave
    monkeypatch.setattr(codigos, "reloj", lambda: time.monotonic() + recuperar_clave.VIGENCIA_SEGUNDOS + 1)
    r = confirmar(c, codigo)
    assert r.status_code == 400 and "venció" in r.json()["detail"]


def test_restablecer_un_codigo_nuevo_anula_el_anterior(app, admin, explorador):
    c = TestClient(app, client=LOCAL)
    iniciar(c)
    primero = codigo_del_archivo(app)
    iniciar(c)
    segundo = codigo_del_archivo(app)
    if primero != segundo:
        assert confirmar(c, primero).status_code == 400
    assert confirmar(c, segundo).status_code == 200


def test_restablecer_con_freno_de_intentos(app, admin, explorador):
    c = TestClient(app, client=LOCAL)
    iniciar(c)
    codigo = codigo_del_archivo(app)
    for _ in range(5):
        assert confirmar(c, otro_codigo(codigo)).status_code == 400
    r = confirmar(c, codigo)
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_restablecer_un_cajero(app, cajero, explorador):
    c = TestClient(app, client=LOCAL)
    iniciar(c, "cajero")
    assert "Cajero" in archivo(app).read_text(encoding="utf-8-sig")
    r = confirmar(c, codigo_del_archivo(app), nueva="seis66", usuario="cajero")      # 6 caracteres le bastan
    assert r.status_code == 200
    assert ingresar(TestClient(app), "cajero", "seis66").status_code == 200


# ---------------------------------------------------------------------------------------------------------------------
# Primer uso en 3 pasos (BS-2) y `ahora` en el contrato (BS-5)
# ---------------------------------------------------------------------------------------------------------------------
def test_primer_uso_en_tres_pasos(app):
    c = TestClient(app)
    r = c.post("/primer-uso", data={"nombre": "Administradora", "usuario": "admin", "clave": CLAVE_ADMIN,
                                    "clave2": CLAVE_ADMIN}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/primer-uso?paso=2"
    for paso in (2, 3):
        r = c.get(f"/primer-uso?paso={paso}")
        assert r.status_code == 200 and r.template.name == "primer_uso.html"
        assert r.context["paso"] == paso and r.context["usuario"]["usuario"] == "admin"
    for ruta in ("/primer-uso", "/primer-uso?paso=1", "/primer-uso?paso=9", "/primer-uso?paso=x"):
        assert c.get(ruta, follow_redirects=False).headers["location"] == "/", ruta
    sin_sesion = TestClient(app).get("/primer-uso?paso=2", follow_redirects=False)
    assert sin_sesion.status_code == 303 and sin_sesion.headers["location"] == "/login"


def test_primer_uso_pasos_2_y_3_solo_la_administradora(cajero, permisos):
    permisos(informes=False)
    r = cajero.get("/primer-uso?paso=2", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/caja"


def test_ahora_en_el_contrato_de_render(admin):
    ahora = admin.get("/ayuda").context["ahora"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", ahora)
