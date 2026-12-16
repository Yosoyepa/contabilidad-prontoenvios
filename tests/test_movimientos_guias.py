"""Buscar guía (GU1–GU6): el estado de la guía en una frase (registrada, crédito pendiente o pagado, anulada, solo en el
reporte, no existe), la búsqueda de guías parecidas por número o por texto (remitente, destinatario y clientes, con
lo registrado) y las últimas guías registradas de la pantalla vacía (con lo que ve el cajero, F15)."""
from __future__ import annotations

import pytest

DIA = "2026-03-10"


@pytest.fixture
def reporte(sql):
    """reporte(guia, **datos): una guía del reporte de la plataforma (Certipostal)."""
    def _reporte(guia, fecha="2026-03-09", valor=15000, remitente=None, destinatario=None, destino="IPIALES",
                 codigo_impresion=None):
        sql("""INSERT INTO guias_plataforma(guia, fecha, valor, remitente, destinatario, destino, codigo_impresion)
               VALUES (?, ?, ?, ?, ?, ?, ?)""", (guia, fecha, valor, remitente, destinatario, destino, codigo_impresion))
    return _reporte


def _estado(admin, guia):
    r = admin.get(f"/api/guias/{guia}")
    assert r.status_code == 200, r.text
    return r.json()["estado"]


def test_estado_de_cada_guia(admin, venta, reporte, cuentas, sql):
    assert venta(admin, guia="2936950000101").status_code == 200
    e = _estado(admin, "2936950000101")
    assert (e["clave"], e["fecha"], e["clase"]) == ("registrada", DIA, "estado estado-bien")

    credito = venta(admin, guia="2936950000102", es_credito=True, tercero_nombre="Notaría Segunda").json()["id"]
    e = _estado(admin, "2936950000102")
    assert (e["clave"], e["cliente"], e["texto"]) == ("credito_pendiente", "Notaría Segunda", "A crédito, sin pagar")
    assert e["cliente_id"]
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [credito], "fecha": "2026-03-15",
                                                "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text
    e = _estado(admin, "2936950000102")
    assert (e["clave"], e["texto"]) == ("credito_pagado", "A crédito, pagada el 15/03/2026")

    # un crédito importado sin cliente: Cartera lo abre con ?cliente=0
    sql("""INSERT INTO movimientos(fecha, tipo, valor, es_credito, guia, origen, categoria_id)
           VALUES (?, 'ingreso', 9000, 1, '2936950000103', 'importacion',
                   (SELECT id FROM categorias WHERE clave = 'envios'))""", (DIA,))
    e = _estado(admin, "2936950000103")
    assert (e["clave"], e["cliente_id"], e["cliente"]) == ("credito_pendiente", 0, None)

    anulada = venta(admin, guia="2936950000104").json()["id"]
    assert admin.post(f"/api/movimientos/{anulada}/anular", json={"motivo": "repetida"}).status_code == 200
    assert _estado(admin, "2936950000104")["clave"] == "anulada"

    reporte("2936950000105", codigo_impresion="PX77")
    e = _estado(admin, "2936950000105")
    assert (e["clave"], e["fecha"]) == ("solo_reporte", "2026-03-09")
    assert admin.get("/api/guias/px77").json()["guia"] == "2936950000105"          # código de impresión
    assert _estado(admin, "2936950009999")["clave"] == "no_existe"
    assert admin.get("/api/guias/%20").status_code in (400, 404)


def test_guias_parecidas_por_numero_y_por_texto(admin, venta, reporte):
    reporte("2936950000201", remitente="Juzgado Tercero Civil", destinatario="José Pérez")
    reporte("2936950000202", remitente="Alcaldía de Pasto", destinatario="Juzgado de Túquerres")
    assert venta(admin, guia="2936950000202").status_code == 200
    assert venta(admin, guia="2936950000203", es_credito=True, tercero_nombre="Notaría Segunda",
                 destinatario="Banco Agrario").status_code == 200

    por_numero = admin.get("/api/guias", params={"q": "00020"}).json()
    assert [g["guia"] for g in por_numero] == ["2936950000203", "2936950000202", "2936950000201"]
    registradas = {g["guia"]: (g["registrada"], g["en_reporte"]) for g in por_numero}
    assert registradas == {"2936950000201": (False, True), "2936950000202": (True, True),
                           "2936950000203": (True, False)}

    juzgado = admin.get("/api/guias", params={"q": "juzgado"}).json()           # remitente y destinatario
    assert {g["guia"] for g in juzgado} == {"2936950000201", "2936950000202"}
    assert [g["guia"] for g in admin.get("/api/guias", params={"q": "jose perez"}).json()] == ["2936950000201"]
    cliente = admin.get("/api/guias", params={"q": "notaria segunda"}).json()   # clientes de la caja
    assert [(g["guia"], g["cliente"]) for g in cliente] == [("2936950000203", "Notaría Segunda")]
    assert [g["guia"] for g in admin.get("/api/guias", params={"q": "banco agrario"}).json()] == ["2936950000203"]
    assert admin.get("/api/guias", params={"q": "ab"}).json() == []


def test_ultimas_guias_registradas(admin, cajero, venta, permisos):
    for i in range(10):
        assert venta(admin, guia=f"29369500003{i:02d}").status_code == 200
    html = admin.get("/guias").text
    assert "2936950000309" in html and "2936950000302" in html and "2936950000301" not in html   # las 8 últimas
    permisos(movimientos=False)
    assert "2936950000309" not in cajero.get("/guias").text     # el cajero sin la casilla: solo hoy y lo suyo


def test_registrar_el_pago_manda_la_guia_a_cartera():
    """R2-04: «Registrar el pago» abre Cartera en el cliente con esta guía ya marcada. La dirección lleva ?guia=, que
    Cartera lee una sola vez y trata como la pistola (cartera.js, _abrirConGuia); antes iba solo con ?cliente= y había
    que buscar la guía en la lista."""
    import re
    from pathlib import Path

    app = Path(__file__).resolve().parent.parent / "app"
    js = (app / "static" / "js" / "guias.js").read_text(encoding="utf-8")
    m = re.search(r"\n    urlCobrar\(\) \{(.*?)\n    \},", js, re.S)
    assert m, "guias.js ya no tiene urlCobrar()"
    cuerpo = m.group(1)
    assert "'/cartera?cliente=' + encodeURIComponent((r && r.estado.cliente_id) || 0)" in cuerpo
    assert "+ '&guia=' + encodeURIComponent(r ? r.guia : '')" in cuerpo
    html = (app / "templates" / "guias.html").read_text(encoding="utf-8")
    assert ':href="urlCobrar()">{{ icono(\'cartera\') }}Registrar el pago</a>' in html
    assert "if (guia) this._abrirConGuia(guia, u.cliente);" in (app / "static" / "js" / "cartera.js").read_text(
        encoding="utf-8")


def test_el_credito_con_abonos_y_el_pago_anulado_con_las_palabras_de_la_oficina(admin, venta, cuentas):
    """Defectos del manual (17:00). Con abonos, el resumen decía «Lleva N días sin pagar.» y «En la caja», «Crédito de …,
    sin pagar»: ahora dicen lo que falta («Le faltan $ 5.800 por pagar.», «…, debe $ 5.800 de $ 22.000»). El pago de
    créditos anulado ofrecía «Ver o restaurar» y no se restaura: /api/guias trae motivo_restaurar y el botón dice «Ver»;
    el motivo ya no dice «soltó sus créditos»."""
    import re
    from pathlib import Path

    credito = venta(admin, guia="900012426328", valor=22000, fecha="2026-03-01", es_credito=True,
                    tercero_nombre="Julián Montenegro", cuenta_id=None).json()
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [credito["id"]], "fecha": "2026-03-05", "valor": 16200,
                                                "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text
    pago = r.json()["id"]
    assert admin.post(f"/api/cartera/pago/{pago}/anular").status_code == 200
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [credito["id"]], "fecha": "2026-03-06", "valor": 16200,
                                                "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 200, r.text
    g = admin.get("/api/guias/900012426328").json()
    movs = {m["id"]: m for m in g["movimientos"]}
    assert movs[credito["id"]]["abonado"] == 16200 and movs[credito["id"]]["motivo_restaurar"] is None
    assert movs[pago]["motivo_restaurar"] == ("Un pago de créditos anulado no se restaura: sus guías ya volvieron a "
                                              "deber lo que ese pago les dio. Regístrelo de nuevo desde Cartera.")
    assert (g["estado"]["abonado"], g["estado"]["saldo"]) == (16200, 5800)

    app = Path(__file__).resolve().parent.parent / "app"
    js = (app / "static" / "js" / "guias.js").read_text(encoding="utf-8")
    resumen = re.search(r"\n    resumen\(\) \{(.*?)\n    \},", js, re.S).group(1)
    assert "const espera = r.estado.abonado ? ` Le faltan ${pesos(r.estado.saldo)} por pagar.`" in resumen
    detalle = re.search(r"\n    detalle\(m\) \{(.*?)\n    \},", js, re.S).group(1)
    assert "m.abonado > 0 && !m.anulado ? `, debe ${pesos(m.valor - m.abonado)} de ${pesos(m.valor)}` : ', sin pagar'" \
        in detalle
    html = (app / "templates" / "guias.html").read_text(encoding="utf-8")
    assert "x-text=\"m.anulado ? (m.motivo_restaurar ? 'Ver' : 'Ver o restaurar') : 'Editar'\"" in html
