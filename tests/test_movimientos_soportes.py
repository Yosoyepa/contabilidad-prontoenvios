"""Soportes de movimientos: el mismo envío repetido no duplica (IS-4, `token_envio`), cada soporte guardado queda en la
bitácora («subir» «adjunto») y un identificador de envío mal formado se rechaza."""
from __future__ import annotations

import pytest

DIA = "2026-03-10"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.4\n%prueba\n"


def _subir(cliente, archivos, **campos):
    return cliente.post("/api/adjuntos", files=[("archivos", a) for a in archivos],
                        data={k: str(v) for k, v in campos.items()})


@pytest.fixture
def gasto(admin, cuentas):
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 3000,
                                             "cuenta_id": cuentas["efectivo"], "descripcion": "tintos"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_el_mismo_envio_repetido_no_duplica(admin, gasto, sql):
    archivos = [("factura.jpg", JPEG, "image/jpeg"), ("recibo.pdf", PDF, "application/pdf")]
    primero = _subir(admin, archivos, movimiento_id=gasto, token_envio="envio-prueba-0001")
    assert primero.status_code == 200, primero.text
    otra_vez = _subir(admin, archivos, movimiento_id=gasto, token_envio="envio-prueba-0001")
    assert otra_vez.status_code == 200, otra_vez.text
    assert [a["id"] for a in otra_vez.json()] == [a["id"] for a in primero.json()]
    assert sql("SELECT token_envio FROM adjuntos ORDER BY id") == [{"token_envio": "envio-prueba-0001"},
                                                                     {"token_envio": "envio-prueba-0001#2"}]
    assert len(admin.get("/api/adjuntos", params={"movimiento_id": gasto}).json()) == 2

    assert _subir(admin, archivos[:1], movimiento_id=gasto, token_envio="envio-prueba-0002").status_code == 200
    assert _subir(admin, archivos[:1], movimiento_id=gasto).status_code == 200        # sin token: cada envío guarda
    assert len(admin.get("/api/adjuntos", params={"movimiento_id": gasto}).json()) == 4
    r = _subir(admin, archivos[:1], movimiento_id=gasto, token_envio="mal token!")
    assert r.status_code == 400 and "identificador del envío" in r.json()["detail"]
    lista = admin.get("/api/movimientos", params={"desde": DIA, "hasta": DIA}).json()["filas"]
    assert [f["n_adjuntos"] for f in lista if f["id"] == gasto] == [4]


def test_cada_soporte_queda_en_la_bitacora(admin, gasto, sql):
    r = _subir(admin, [("factura.jpg", JPEG, "image/jpeg")], movimiento_id=gasto, token_envio="envio-prueba-0003")
    assert r.status_code == 200, r.text
    aid = r.json()[0]["id"]
    filas = sql("SELECT accion, entidad, entidad_id, detalle FROM bitacora WHERE entidad = 'adjunto'")
    assert [(f["accion"], f["entidad_id"]) for f in filas] == [("subir", aid)]
    assert filas[0]["detalle"].startswith(f"factura.jpg (movimiento {gasto}, día {DIA}, huella ")
    r = _subir(admin, [("caja.pdf", PDF, "application/pdf")], fecha=DIA)
    assert r.status_code == 200, r.text
    detalle = sql("SELECT detalle FROM bitacora WHERE entidad = 'adjunto' ORDER BY id DESC LIMIT 1")[0]["detalle"]
    assert detalle.startswith(f"caja.pdf (movimiento -, día {DIA}, huella ")


def test_archivo_que_no_es_foto_ni_pdf(admin, gasto, sql):
    r = _subir(admin, [("nota.txt", b"hola", "text/plain")], movimiento_id=gasto, token_envio="envio-prueba-0004")
    assert r.status_code == 400 and "solo se permiten fotos" in r.json()["detail"]
    assert not sql("SELECT id FROM adjuntos") and not sql("SELECT id FROM bitacora WHERE entidad = 'adjunto'")


def test_el_cuadro_vacio_de_un_cliente_habla_de_sus_papeles():
    """R2-05: el cuadro de soportes es común (movimientos, días y clientes). Vacío, para un cliente decía «Agregue la foto
    del recibo, la factura o el comprobante…», y la ficha del cliente habla de «RUT, cédula, contratos o cualquier papel
    del cliente». Ahora el texto vacío depende del destino: el de un cliente nombra sus papeles; el de un movimiento o
    de un día sigue igual."""
    import re
    from pathlib import Path

    app = Path(__file__).resolve().parent.parent / "app"
    js = (app / "static" / "js" / "modales.js").read_text(encoding="utf-8")
    m = re.search(r"\n    textoSinSoportes\(\) \{(.*?)\n    \},", js, re.S)
    assert m, "soportes() ya no tiene textoSinSoportes()"
    assert re.search(r"return this\.destino\.tercero_id\s*\?\s*'Agregue el RUT, la cédula, los contratos o cualquier "
                     r"papel del cliente\.'\s*:\s*'Agregue la foto del recibo, la factura o el comprobante para tenerlo "
                     r"a la mano\.';", m.group(1))
    html = (app / "templates" / "_modales.html").read_text(encoding="utf-8")
    assert '<p x-text="textoSinSoportes()">' in html
    # el texto de respaldo (antes de que Alpine arranque) es el de un movimiento, que es el caso más común
    assert html.count("Agregue la foto del recibo, la factura o el comprobante para tenerlo a la mano.") == 1
