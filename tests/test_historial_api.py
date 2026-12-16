"""Historial de cambios por la API (F13, CF8): /api/historial con sus filtros, «Ver más», Excel y la historia de un
movimiento (/api/movimientos/{id}/historia)."""
from __future__ import annotations

import io

from openpyxl import load_workbook

from app.services.historial import dia
from app.util import hoy_local

DIA = "2026-03-10"
D = dia(DIA)        # «10 de marzo» (con el año si ya es otro año)


def _crear(cliente, cuentas, **extra):
    datos = {"fecha": DIA, "tipo": "ingreso", "valor": 12000, "cuenta_id": cuentas["efectivo"], **extra}
    r = cliente.post("/api/movimientos", json=datos)
    assert r.status_code == 200, r.text
    return r.json()


def test_solo_la_administradora_ve_el_historial(cajero):
    assert cajero.get("/api/historial").status_code == 403
    assert cajero.get("/api/historial/excel").status_code == 403


def test_frases_filtros_y_enlaces(admin, cajero, cuentas, sql):
    m = _crear(admin, cuentas, guia="700012345678")
    datos = {"fecha": DIA, "tipo": "ingreso", "valor": 15000, "cuenta_id": cuentas["efectivo"],
             "guia": "700012345678", "categoria_id": m["categoria_id"]}
    assert admin.put(f"/api/movimientos/{m['id']}", json=datos).status_code == 200
    datos["descripcion"] = "Envío a Ipiales"
    assert admin.put(f"/api/movimientos/{m['id']}", json=datos).status_code == 200
    otro = _crear(admin, cuentas, valor=8000)
    assert admin.post(f"/api/movimientos/{otro['id']}/anular", json={"motivo": "repetido"}).status_code == 200

    h = admin.get("/api/historial").json()
    assert h["pagina"] == 1 and h["hay_mas"] is False and h["por_pagina"] == 100
    assert {t["clave"] for t in h["temas"]} >= {"caja", "movimientos", "copias", "ingresos"}
    assert {p["nombre"] for p in h["personas"]} == {"Administradora", "Cajero"}
    frases = [i["frase"] for i in h["items"]]
    assert f"Anuló la venta de $ 8.000 del {D}. Motivo: «repetido»." in frases
    assert (f"Corrigió la venta de $ 15.000 (guía 700012345678) del {D}: valor de $ 12.000 a "
            "$ 15.000.") in frases
    assert (f"Corrigió la venta de $ 15.000 (guía 700012345678) del {D}: agregó la descripción "
            "«Envío a Ipiales».") in frases
    assert f"Registró una venta de $ 12.000 (guía 700012345678) del {D}." in frases
    assert all("_" not in f for f in frases)
    primero = h["items"][0]
    assert primero["usuario"] == "Administradora" and primero["delicado"] is True and primero["tema"] == "movimientos"
    assert primero["enlace"] == {"url": f"/caja/{DIA}?movimiento={otro['id']}", "texto": "Ver en la caja"}
    assert primero["fecha"] == hoy_local() and primero["hora"]

    # solo lo delicado: la anulación, el cambio de valor y el usuario nuevo (no la descripción ni los registros)
    delicados = admin.get("/api/historial", params={"delicados": "true"}).json()["items"]
    assert [(i["accion"], i["entidad"]) for i in delicados] == [("anular", "movimiento"), ("editar", "movimiento"),
                                                                ("crear", "usuario")]
    assert all(i["delicado"] for i in delicados)
    # por tema y por persona
    ingresos = admin.get("/api/historial", params={"tema": "ingresos"}).json()["items"]
    assert ingresos and {i["accion"] for i in ingresos} <= {"iniciar_sesion", "primer_uso"}
    cajero_id = sql("SELECT id FROM usuarios WHERE usuario = 'cajero'")[0]["id"]
    del_cajero = admin.get("/api/historial", params={"usuario_id": cajero_id}).json()["items"]
    assert [i["frase"] for i in del_cajero] == ["Entró al programa."]
    # usuario_id=0: lo que hizo el programa solo o alguien sin entrar
    sql("INSERT INTO bitacora(usuario_id, accion, entidad, detalle) VALUES (NULL, 'copia_fallida', 'copia', ?)",
        ("copia automática: el disco está lleno",))
    solos = admin.get("/api/historial", params={"usuario_id": 0}).json()["items"]
    assert [(i["usuario"], i["frase"]) for i in solos] == [
        ("El programa", "Falló la copia automática: el disco está lleno.")]
    # por fechas
    hoy = hoy_local()
    assert len(admin.get("/api/historial", params={"desde": hoy, "hasta": hoy}).json()["items"]) == len(h["items"]) + 1
    assert admin.get("/api/historial", params={"hasta": "2020-01-01"}).json()["items"] == []
    assert admin.get("/api/historial", params={"desde": "2099-01-01"}).json()["items"] == []


def test_filtros_que_no_sirven(admin):
    r = admin.get("/api/historial", params={"desde": "2026-12-06", "hasta": "2026-12-01"})
    assert r.status_code == 400 and r.json()["detail"] == "La fecha «desde» es posterior a la fecha «hasta»."
    r = admin.get("/api/historial", params={"tema": "fiestas"})
    assert r.status_code == 400 and r.json()["detail"] == "Ese tema no existe en el historial."
    assert admin.get("/api/historial", params={"desde": "ayer por la tarde"}).status_code == 400
    assert admin.get("/api/historial", params={"pagina": 0}).status_code in (400, 422)


def test_ver_mas(admin, sql):
    for i in range(130):
        sql("INSERT INTO bitacora(usuario_id, accion, entidad, entidad_id, detalle) VALUES (1, 'configurar', 'config', "
            "NULL, ?)", ("nit",))
    p1 = admin.get("/api/historial").json()
    assert len(p1["items"]) == 100 and p1["hay_mas"] is True
    p2 = admin.get("/api/historial", params={"pagina": 2}).json()
    total = sql("SELECT COUNT(*) AS n FROM bitacora")[0]["n"]          # las 130 y el primer uso
    assert p2["hay_mas"] is False and len(p2["items"]) == total - 100 == 31
    assert not {i["id"] for i in p1["items"]} & {i["id"] for i in p2["items"]}
    assert p1["items"][0]["frase"] == "Cambió la configuración: NIT."
    assert p1["items"][0]["enlace"] == {"url": "/configuracion/negocio", "texto": "Ver la configuración"}


def test_excel(admin, cuentas):
    _crear(admin, cuentas, guia="700012345678")
    r = admin.get("/api/historial/excel", params={"tema": "movimientos"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert f"historial-de-cambios-{hoy_local()}.xlsx" in r.headers["content-disposition"]
    hoja = load_workbook(io.BytesIO(r.content)).active
    filas = list(hoja.iter_rows(values_only=True))
    assert filas[0] == ("Fecha", "Hora", "Persona", "Tema", "Qué pasó", "Delicado")
    assert len(filas) == 2
    assert filas[1][2:5] == ("Administradora", "Movimientos y soportes",
                             f"Registró una venta de $ 12.000 (guía 700012345678) del {D}.")
    assert admin.get("/api/historial/excel", params={"tema": "fiestas"}).status_code == 400


def test_excel_con_textos_raros_no_falla_ni_deja_formulas(admin, cuentas, sql):
    """Revisión RCO-02: un carácter de control en una descripción tumbaba la exportación (500) para siempre (la
    bitácora no se borra), y un texto que empieza por = + - @ quedaba como fórmula de Excel."""
    m = _crear(admin, cuentas, descripcion="=1+2\x01 pago\x0b luz\x1f")
    datos = {"fecha": DIA, "tipo": "ingreso", "valor": 12000, "cuenta_id": cuentas["efectivo"],
             "categoria_id": m["categoria_id"], "descripcion": "@SUMA(A1:A9)\x02"}
    assert admin.put(f"/api/movimientos/{m['id']}", json=datos).status_code == 200
    sql("UPDATE usuarios SET nombre = ? WHERE usuario = 'admin'", ('=HIPERVINCULO("http://x";"clic")',))
    sql("INSERT INTO bitacora(usuario_id, accion, entidad, detalle) VALUES (NULL, 'accion_nueva', 'otra', ?)",
        ("-5+5 \x07 detalle",))
    r = admin.get("/api/historial/excel")
    assert r.status_code == 200, r.text
    hoja = load_workbook(io.BytesIO(r.content)).active
    celdas = [c for fila in hoja.iter_rows(min_row=2) for c in fila if isinstance(c.value, str)]
    assert celdas and all(c.data_type == "s" for c in celdas)                  # ninguna fórmula
    assert not [c.value for c in celdas if any(ord(ch) < 32 and ch not in "\t\n\r" for ch in c.value)]
    personas = {c.value for c in celdas if c.column == 3}
    assert '=HIPERVINCULO("http://x";"clic")' in personas
    assert all(c.quotePrefix for c in celdas if c.value.lstrip().startswith(("=", "+", "-", "@")))
    assert any("@SUMA(A1:A9)" in c.value for c in celdas if c.column == 5)


def test_historia_de_un_movimiento(admin, cajero, cuentas, permisos, sql):
    m = _crear(admin, cuentas)
    datos = {"fecha": DIA, "tipo": "ingreso", "valor": 20000, "cuenta_id": cuentas["efectivo"],
             "categoria_id": m["categoria_id"]}
    admin.put(f"/api/movimientos/{m['id']}", json=datos)
    admin.post(f"/api/movimientos/{m['id']}/anular", json={"motivo": "se registró dos veces"})
    admin.post(f"/api/movimientos/{m['id']}/restaurar", json={})
    r = admin.get(f"/api/movimientos/{m['id']}/historia")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert [i["frase"] for i in items] == [
        "Lo registró por $ 12.000.",
        "Lo corrigió: valor de $ 12.000 a $ 20.000.",
        "Lo anuló. Motivo: «se registró dos veces».",
        "Lo restauró: volvió a contar.",
    ]
    assert {i["usuario"] for i in items} == {"Administradora"}
    assert [i["delicado"] for i in items] == [False, True, True, True]
    assert all(i["cuando"] and i["fecha_hora"] for i in items)
    assert admin.get("/api/movimientos/999999/historia").status_code == 404
    # el cajero: lo que puede abrir
    permisos(movimientos=False)
    r = cajero.get(f"/api/movimientos/{m['id']}/historia")
    assert r.status_code == 403 and r.json()["permiso"] == "movimientos"
    con_guia = _crear(admin, cuentas, guia="700099999999", valor=9000)
    assert cajero.get(f"/api/movimientos/{con_guia['id']}/historia").status_code == 200
    de_hoy = _crear(admin, cuentas, fecha=hoy_local(), valor=7000)
    assert cajero.get(f"/api/movimientos/{de_hoy['id']}/historia").status_code == 200
    permisos(movimientos=True)
    assert cajero.get(f"/api/movimientos/{m['id']}/historia").status_code == 200
