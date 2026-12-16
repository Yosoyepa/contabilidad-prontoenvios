"""Escáner (API-13, API-14): mensajes que se leen bien y en frases propias, ruta completa de PowerShell, un escaneo a
la vez, escaneo directo solo desde este computador y el bloque «Usar desde otro equipo o el celular»."""
from __future__ import annotations

import subprocess

import pytest
from fastapi.testclient import TestClient

from app.services import escaner
from app.util import ErrorValidacion

LOCAL = ("127.0.0.1", 50124)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def test_ruta_completa_de_powershell(monkeypatch, tmp_path):
    exe = tmp_path / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    assert escaner.powershell() == str(exe)
    exe.unlink()
    assert escaner.powershell() == "powershell.exe"           # si no está donde siempre, el del PATH


@pytest.mark.parametrize("salida, frase", [
    ("ERROR 0x80210006 El dispositivo está ocupado.", "El escáner está ocupado. Espere a que termine e intente de nuevo."),
    ("ERROR 0x80210003 Excepción de HRESULT", "El escáner no tiene papel"),
    ("ERROR 0x80210002 x", "Hay papel atascado"),
    ("ERROR 0x80210005 x", "apagado"),
    ("ERROR 0x8021000a x", "Se perdió la comunicación con el escáner"),
    ("ERROR 0x80210016 x", "La tapa del escáner está abierta"),
    ("ERROR_SIN_ESCANER", "No se encontró un escáner conectado a este computador"),
    ("ERROR 0x80210015 No WIA device", "No se encontró un escáner conectado a este computador"),
    ("ERROR_SIN_WIA", "Windows no tiene disponible el servicio de escaneo"),
    ("CANCELADO", "Escaneo cancelado"),
    ("ERROR 0x8000FFFF algo raro", "No se pudo escanear (código 0x8000FFFF)"),
    ("", "No se pudo escanear"),
])
def test_mensajes_en_frases_propias(salida, frase):
    assert frase in escaner.mensaje(salida)


def test_lo_que_escribe_powershell_se_lee_bien():
    assert escaner._texto("Excepción ñandú".encode("utf-8")) == "Excepción ñandú"
    assert escaner._texto("Excepción ñandú".encode("cp850")) == "Excepción ñandú"       # consola de Windows
    assert escaner._texto(None) == ""


def test_escanear_usa_powershell_completo_y_bytes(monkeypatch):
    llamadas = []

    def falso(args, **kwargs):
        llamadas.append((args, kwargs))
        return subprocess.CompletedProcess(args, 5, stdout="ERROR 0x80210006 ocupado\r\n".encode("utf-8"),
                                           stderr=b"")

    monkeypatch.setattr(escaner, "disponible", lambda: True)
    monkeypatch.setattr(escaner.subprocess, "run", falso)
    with pytest.raises(ErrorValidacion, match="El escáner está ocupado"):
        escaner.escanear()
    args, kwargs = llamadas[0]
    assert args[0] == escaner.powershell() and "-STA" in args
    assert "text" not in kwargs and "encoding" not in kwargs and kwargs["capture_output"] is True
    assert not escaner._escaneando.locked()                          # el turno se suelta aunque falle


def test_un_escaneo_a_la_vez_con_su_frase(monkeypatch):
    monkeypatch.setattr(escaner, "disponible", lambda: True)
    assert escaner._escaneando.acquire(blocking=False)
    try:
        with pytest.raises(ErrorValidacion, match="Ya hay un escaneo en curso"):
            escaner.escanear()
    finally:
        escaner._escaneando.release()


def test_escanear_solo_desde_este_computador(app, admin, monkeypatch):
    llamadas = []
    monkeypatch.setattr(escaner, "escanear", lambda: llamadas.append(1) or (JPEG, "escaneo_1.jpg"))
    r = admin.post("/api/escaner/escanear", json={"fecha": "2026-03-10"})
    assert r.status_code == 403 and r.json()["motivo"] == "otro_equipo" and llamadas == []
    assert "foto" in r.json()["detail"] and "computador principal" in r.json()["detail"]
    # el destino se revisa antes que el equipo
    assert admin.post("/api/escaner/escanear", json={}).status_code == 400
    aqui = TestClient(app, client=LOCAL, cookies=admin.cookies)
    r = aqui.post("/api/escaner/escanear", json={"fecha": "2026-03-10", "token_envio": "prueba-token-123"})
    assert r.status_code == 200, r.text
    assert llamadas == [1] and r.json()["nombre"] == "escaneo_1.jpg"


def test_red_solo_este_computador():
    assert escaner.acceso_en_red("127.0.0.1", 8765) == {"en_red": False, "direcciones": []}


def test_red_con_otros_equipos(monkeypatch):
    monkeypatch.setattr(escaner, "direcciones_de_red", lambda: ["192.168.1.20", "10.0.0.5"])
    assert escaner.acceso_en_red("0.0.0.0", 8765) == {
        "en_red": True, "direcciones": ["http://192.168.1.20:8765/", "http://10.0.0.5:8765/"]}
    assert escaner.acceso_en_red("192.168.1.20", 8800) == {"en_red": True,
                                                           "direcciones": ["http://192.168.1.20:8800/"]}


def test_direcciones_de_red_sin_las_de_este_equipo(monkeypatch):
    monkeypatch.setattr(escaner.socket, "gethostname", lambda: "oficina")
    monkeypatch.setattr(escaner.socket, "getaddrinfo", lambda *a, **k: [
        (2, 1, 6, "", ("192.168.1.20", 0)), (2, 1, 6, "", ("127.0.0.1", 0)), (2, 1, 6, "", ("192.168.1.20", 0)),
        (2, 1, 6, "", ("169.254.3.4", 0))])
    assert escaner.direcciones_de_red() == ["192.168.1.20"]


def test_la_pagina_del_escaner_dice_quien_ve_los_escaneos_y_como_entrar(app, admin):
    texto = admin.get("/configuracion/escaner").text
    assert "lo pueden ver todas las personas del programa" in texto                  # API-13
    assert "solo se usa en este computador" in texto                                 # API-14 c (host 127.0.0.1)


def _carpeta_con_foto(admin, tmp_path, nombre="recibo_luz.jpg"):
    carpeta = tmp_path / "escaneos"
    carpeta.mkdir()
    (carpeta / nombre).write_bytes(JPEG)
    assert admin.put("/api/config", json={"carpeta_escaneos": str(carpeta)}).status_code == 200
    return carpeta


def test_adjuntar_de_la_carpeta_dos_veces_con_el_mismo_envio_deja_uno(admin, tmp_path):
    """IS-4: el reintento del mismo envío (mismo token_envio) devuelve el soporte que ya guardó; otro envío, otro."""
    _carpeta_con_foto(admin, tmp_path)
    cuerpo = {"nombre": "recibo_luz.jpg", "fecha": "2026-03-10", "token_envio": "prueba-token-carpeta-1"}
    r1 = admin.post("/api/escaner/carpeta/adjuntar", json=cuerpo)
    r2 = admin.post("/api/escaner/carpeta/adjuntar", json=cuerpo)
    assert r1.status_code == 200 and r2.status_code == 200, r2.text
    assert r1.json()["id"] == r2.json()["id"]
    assert len(admin.get("/api/adjuntos", params={"fecha": "2026-03-10"}).json()) == 1
    otro = admin.post("/api/escaner/carpeta/adjuntar", json={**cuerpo, "token_envio": "prueba-token-carpeta-2"})
    assert otro.status_code == 200 and otro.json()["id"] != r1.json()["id"]
    assert admin.post("/api/escaner/carpeta/adjuntar",
                      json={**cuerpo, "token_envio": "mal token con espacios"}).status_code == 400


def test_escanear_otra_vez_el_mismo_envio_no_vuelve_a_escanear(app, admin, monkeypatch):
    """IS-4 en el escáner: si el primer envío ya quedó guardado (la respuesta se perdió), el reintento no pasa otra
    hoja por el escáner: devuelve la que ya está."""
    llamadas = []
    monkeypatch.setattr(escaner, "escanear", lambda: llamadas.append(1) or (JPEG, f"escaneo_{len(llamadas)}.jpg"))
    aqui = TestClient(app, client=LOCAL, cookies=admin.cookies)
    cuerpo = {"fecha": "2026-03-10", "token_envio": "prueba-token-escaneo-1"}
    r1 = aqui.post("/api/escaner/escanear", json=cuerpo)
    r2 = aqui.post("/api/escaner/escanear", json=cuerpo)
    assert r1.status_code == 200 and r2.status_code == 200, r2.text
    assert r1.json()["id"] == r2.json()["id"] and llamadas == [1]
    r3 = aqui.post("/api/escaner/escanear", json={**cuerpo, "token_envio": "prueba-token-escaneo-2"})
    assert r3.status_code == 200 and r3.json()["id"] != r1.json()["id"] and llamadas == [1, 1]


def test_la_pagina_del_escaner_con_otros_equipos(tmp_path, monkeypatch):
    from app.config import Settings
    from app.main import create_app

    monkeypatch.setattr(escaner, "direcciones_de_red", lambda: ["192.168.1.20"])
    app = create_app(Settings(data_dir=tmp_path / "datos", host="0.0.0.0", abrir_navegador=False))
    c = TestClient(app)
    c.post("/primer-uso", data={"negocio": "N", "nombre": "Admin", "usuario": "admin", "clave": "prueba-admin-123",
                                "clave2": "prueba-admin-123"})
    texto = c.get("/configuracion/escaner").text
    assert "Usar desde otro equipo o el celular" in texto and "192.168.1.20:8765" in texto


# ---------------------------------------------------------------------------------------------------------------------
# Defectos del manual (17:00): Escanear en una caja y dónde se da el permiso para las cajas
# ---------------------------------------------------------------------------------------------------------------------
FRASE_CAJA = ("El escáner de documentos se usa en el computador principal. Desde este equipo, tome una foto del "
              "documento o elija el archivo.")


def test_escanear_en_una_caja_lo_dice_de_una_vez(app, admin, monkeypatch):
    """En una caja, «Escanear» decía primero «Se abrió la ventana del escáner en el computador principal» y después el
    403 «El escáner se maneja desde el computador donde está conectado…». Ahora la página sabe si se abrió en el
    computador principal (data-escaner-aqui) y en una caja lo dice de una vez, sin pedir nada al servidor; si igual
    llega el pedido, el servidor responde con la misma frase."""
    import re
    from app.config import APP_DIR

    llamadas = []
    monkeypatch.setattr(escaner, "escanear", lambda: llamadas.append(1) or (JPEG, "escaneo_1.jpg"))
    assert 'data-escaner-aqui="no"' in admin.get("/caja").text                  # el TestClient normal es otro equipo
    aqui = TestClient(app, client=LOCAL, cookies=admin.cookies)
    assert 'data-escaner-aqui="si"' in aqui.get("/caja").text
    js = (APP_DIR / "static" / "js" / "modales.js").read_text(encoding="utf-8")
    escanear = re.search(r"\n    async escanear\(\) \{(.*?)\n    \},", js, re.S).group(1)
    assert escanear.index("if (this.$root.dataset.escanerAqui === 'no') {") < escanear.index("this.escaneando = true;")
    assert "avisar('El escáner de documentos se usa en el computador principal', {" in escanear
    assert "detalle: 'Desde este equipo, tome una foto del documento o elija el archivo.'" in escanear
    r = admin.post("/api/escaner/escanear", json={"fecha": "2026-03-10"})
    assert (r.status_code, r.json()["detail"]) == (403, FRASE_CAJA) and llamadas == []


def test_en_este_computador_dice_donde_se_da_el_permiso_para_las_cajas(admin):
    """«En este computador» decía «quien instaló el programa debe permitirlo en su configuración» sin decir dónde: la
    Configuración del programa no tiene esa opción, está en el instalador (docs/INSTALADOR.md, sección 4)."""
    import re
    from pathlib import Path

    texto = re.sub(r"\s+", " ", admin.get("/configuracion/escaner").text)
    assert "quien instaló el programa debe permitirlo" not in texto
    assert ("Para usarlo desde otro equipo de la oficina, abra en este computador «Instalar Contabilidad», elija "
            "«Cambiar opciones» y marque «Las cajas de la oficina se conectarán a este computador».") in texto
    instalador = (Path(__file__).resolve().parent.parent / "instalador" / "interfaz" / "index.html").read_text(
        encoding="utf-8")
    for rotulo in ("<title>Instalar Contabilidad</title>", "<strong>Cambiar opciones</strong>",
                   "<strong>Las cajas de la oficina se conectarán a este computador</strong>"):
        assert rotulo in instalador, rotulo
