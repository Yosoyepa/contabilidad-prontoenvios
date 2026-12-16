"""Gastos fijos (F10), rutas: /api/gastos-fijos (lista, crear, cambiar, quitar), /mes (contrato del area Informes),
/sugerencias, candidatos y enlace a mano de un pago, permisos y bitacora."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

ENERGIA = {"nombre": "Energía", "dia": 15, "valor_aprox": 100000, "patron": "energia*, luz", "mes_inicio": "2026-01"}


def _gasto(admin, cuentas, fecha: str, valor: int, descripcion: str) -> int:
    r = admin.post("/api/movimientos", json={"fecha": fecha, "tipo": "egreso", "valor": valor,
                                             "cuenta_id": cuentas["efectivo"], "descripcion": descripcion})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _bitacora(sql, entidad: str) -> list[tuple]:
    return [(f["accion"], f["entidad_id"]) for f in sql("SELECT accion, entidad_id FROM bitacora WHERE entidad = ? "
                                                        "ORDER BY id", (entidad,))]


def test_crear_listar_cambiar_y_quitar(admin, sql):
    r = admin.post("/api/gastos-fijos", json=ENERGIA)
    assert r.status_code == 200, r.text
    creado = r.json()
    gid = creado["id"]
    assert creado["nombre"] == "Energía" and creado["patron"] == "energia*, luz" and creado["activo"] == 1
    assert set(creado["mes"]) >= {"estado", "vence", "dias_atraso", "pagado", "distinto"}

    lista = admin.get("/api/gastos-fijos").json()
    assert [g["id"] for g in lista] == [gid]

    r = admin.put(f"/api/gastos-fijos/{gid}", json={**ENERGIA, "valor_aprox": "110.000", "activo": False})
    assert r.status_code == 200 and r.json()["valor_aprox"] == 110000 and r.json()["activo"] == 0
    assert admin.post("/api/gastos-fijos", json={**ENERGIA, "nombre": "energía"}).status_code == 400
    assert admin.put("/api/gastos-fijos/999999", json=ENERGIA).status_code == 404

    assert admin.delete(f"/api/gastos-fijos/{gid}").json() == {"ok": True}
    assert admin.delete(f"/api/gastos-fijos/{gid}").status_code == 404
    assert admin.get("/api/gastos-fijos").json() == []
    assert _bitacora(sql, "gasto_fijo") == [("crear", gid), ("editar", gid), ("borrar", gid)]


def test_lista_de_un_mes_pedido(admin, cuentas):
    gid = admin.post("/api/gastos-fijos", json=ENERGIA).json()["id"]
    mid = _gasto(admin, cuentas, "2026-03-14", 98000, "Pago luz marzo")
    marzo = admin.get("/api/gastos-fijos?anio=2026&mes=3").json()[0]
    assert marzo["id"] == gid and marzo["mes"]["estado"] == "pagado"
    assert marzo["mes"]["pagado"]["movimiento_id"] == mid and marzo["mes"]["pagado"]["por"] == "palabras"
    assert admin.get("/api/gastos-fijos?anio=2026&mes=13").status_code == 400


def _datos_pagina(admin, url: str) -> dict:
    r = admin.get(url)
    assert r.status_code == 200, r.text
    return r.context["datos"]


def test_la_pagina_abre_en_el_mes_pedido(admin, cuentas):
    """El enlace de Pendientes (?mes=AAAA-MM&gasto=id) abre la página en ese mes, sin otro pedido."""
    admin.post("/api/gastos-fijos", json=ENERGIA)
    _gasto(admin, cuentas, "2026-03-14", 98000, "Pago luz marzo")
    d = _datos_pagina(admin, "/configuracion/gastos-fijos?mes=2026-03&gasto=1")
    assert (d["anio"], d["mes"]) == (2026, 3) and d["gastos"][0]["mes"]["estado"] == "pagado"
    hoy = d["hoy"]
    for raro in ("2026-13", "marzo", "1999-01", ""):          # un mes que no sirve: el de hoy, sin error
        d = _datos_pagina(admin, f"/configuracion/gastos-fijos?mes={raro}")
        assert (d["anio"], d["mes"]) == (int(hoy[:4]), int(hoy[5:7])), raro


def test_contrato_del_mes_para_informes(admin, cajero, cuentas, permisos):
    admin.post("/api/gastos-fijos", json=ENERGIA)
    admin.post("/api/gastos-fijos", json={"nombre": "Internet", "dia": 10, "valor_aprox": 90000, "patron": "internet*",
                                          "mes_inicio": "2026-01"})
    mid = _gasto(admin, cuentas, "2026-03-14", 98000, "Pago luz marzo")
    r = admin.get("/api/gastos-fijos/mes?anio=2026&mes=3")
    assert r.status_code == 200
    datos = r.json()
    assert set(datos) == {"items", "total_aprox", "total_pagado"}
    assert [i["nombre"] for i in datos["items"]] == ["Internet", "Energía"]
    internet, energia = datos["items"]
    assert set(energia) == {"id", "nombre", "dia", "valor_aprox", "estado", "pagado", "vence", "dias_atraso"}
    assert energia["pagado"] == {"fecha": "2026-03-14", "valor": 98000, "movimiento_id": mid}
    assert energia["estado"] == "pagado" and energia["vence"] == "2026-03-15"
    assert internet["estado"] == "vencido" and internet["pagado"] is None and internet["vence"] == "2026-03-10"
    assert internet["dias_atraso"] == (date.today() - date(2026, 3, 10)).days
    assert datos["total_aprox"] == 190000 and datos["total_pagado"] == 98000
    # sin anio y mes: el mes de hoy
    hoy = date.today()
    assert admin.get("/api/gastos-fijos/mes").json()["items"][0]["vence"].startswith(hoy.strftime("%Y-%m"))
    assert admin.get("/api/gastos-fijos/mes?anio=1999&mes=3").status_code == 400
    # el cajero lo ve si puede ver los informes
    assert cajero.get("/api/gastos-fijos/mes?anio=2026&mes=3").json() == datos
    permisos(informes=False)
    assert cajero.get("/api/gastos-fijos/mes?anio=2026&mes=3").status_code == 403


def test_el_cajero_no_administra_los_gastos_fijos(admin, cajero):
    gid = admin.post("/api/gastos-fijos", json=ENERGIA).json()["id"]
    for metodo, ruta, cuerpo in (("GET", "/api/gastos-fijos", None), ("POST", "/api/gastos-fijos", ENERGIA),
                                 ("PUT", f"/api/gastos-fijos/{gid}", ENERGIA),
                                 ("DELETE", f"/api/gastos-fijos/{gid}", None),
                                 ("GET", "/api/gastos-fijos/sugerencias", None),
                                 ("POST", "/api/gastos-fijos/sugerencias", {"items": [ENERGIA]}),
                                 ("GET", f"/api/gastos-fijos/{gid}/candidatos", None),
                                 ("POST", f"/api/gastos-fijos/{gid}/pagos", {"movimiento_id": 1}),
                                 ("DELETE", f"/api/gastos-fijos/{gid}/pagos/1", None)):
        assert cajero.request(metodo, ruta, json=cuerpo).status_code == 403, ruta


def test_enlazar_y_soltar_un_pago_a_mano(admin, cuentas, sql):
    gid = admin.post("/api/gastos-fijos", json=ENERGIA).json()["id"]
    mid = _gasto(admin, cuentas, "2026-03-02", 99000, "Pago Cedenar")
    candidatos = admin.get(f"/api/gastos-fijos/{gid}/candidatos?anio=2026&mes=3").json()
    assert [c["id"] for c in candidatos] == [mid]
    assert set(candidatos[0]) >= {"id", "fecha", "valor", "descripcion", "cuenta", "categoria"}

    r = admin.post(f"/api/gastos-fijos/{gid}/pagos", json={"movimiento_id": mid})
    assert r.status_code == 200 and r.json()["mes"]["pagado"]["por"] == "enlace"
    assert sql("SELECT gasto_fijo_id FROM movimientos WHERE id = ?", (mid,))[0]["gasto_fijo_id"] == gid
    assert admin.post(f"/api/gastos-fijos/{gid}/pagos", json={"movimiento_id": 999999}).status_code == 400
    assert admin.post("/api/gastos-fijos/999999/pagos", json={"movimiento_id": mid}).status_code == 404

    r = admin.delete(f"/api/gastos-fijos/{gid}/pagos/{mid}")
    assert r.status_code == 200 and r.json()["mes"]["pagado"] is None
    assert sql("SELECT gasto_fijo_id FROM movimientos WHERE id = ?", (mid,))[0]["gasto_fijo_id"] is None
    assert _bitacora(sql, "movimiento")[-2:] == [("enlazar_gasto_fijo", mid), ("soltar_gasto_fijo", mid)]


def test_no_se_enlaza_un_pago_de_un_mes_cerrado(admin, cuentas, sql):
    gid = admin.post("/api/gastos-fijos", json=ENERGIA).json()["id"]
    mid = _gasto(admin, cuentas, "2026-01-15", 99000, "Pago Cedenar")
    sql("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 1)")
    r = admin.post(f"/api/gastos-fijos/{gid}/pagos", json={"movimiento_id": mid})
    assert r.status_code == 423 and "Enero de 2026" in r.json()["detail"]


def test_sugerencias_y_agregarlas(admin, cuentas, sql):
    hoy = date.today().replace(day=1)
    for n in range(1, 5):                                  # los cuatro meses anteriores
        mes = (hoy - timedelta(days=28 * n)).replace(day=12)
        _gasto(admin, cuentas, mes.isoformat(), 94000, "pago internet oficina")
    sugerencias = admin.get("/api/gastos-fijos/sugerencias").json()
    assert [s["nombre"] for s in sugerencias] == ["Internet"]
    elegida = sugerencias[0]
    assert elegida["dia"] == 12 and elegida["valor_aprox"] == 94000 and elegida["cada_meses"] == 1
    assert elegida["patron"] == "internet*, intenet*, wifi"            # también el «intenet» mal escrito

    r = admin.post("/api/gastos-fijos/sugerencias", json={"items": [elegida]})
    assert r.status_code == 200 and [g["nombre"] for g in r.json()] == ["Internet"]
    assert admin.get("/api/gastos-fijos/sugerencias").json() == []
    # si una no sirve, no se agrega ninguna
    r = admin.post("/api/gastos-fijos/sugerencias", json={"items": [{"nombre": "Agua", "dia": 5},
                                                                     {"nombre": "Internet", "dia": 5}]})
    assert r.status_code == 400 and "Internet" in r.json()["detail"]
    assert [g["nombre"] for g in admin.get("/api/gastos-fijos").json()] == ["Internet"]
    assert admin.post("/api/gastos-fijos/sugerencias", json={"items": []}).status_code == 400


@pytest.mark.parametrize("dias, titulo", [(3, "Energía: vence en 3 días"), (-4, "Energía: atrasado 4 días")])
def test_pendientes_por_la_api(admin, sql, dias, titulo):
    vence = date.today() + timedelta(days=dias)
    if vence.month != date.today().month or vence.day > 28:
        pytest.skip("la prueba usa un dia del mismo mes")
    r = admin.post("/api/gastos-fijos", json={**ENERGIA, "dia": vence.day, "mes_inicio": None})
    assert r.status_code == 200 and r.json()["mes_inicio"] == date.today().strftime("%Y-%m")
    sql("UPDATE config SET valor = '2020-01-01' WHERE clave = 'fecha_inicio_uso'")
    titulos = [i["titulo"] for i in admin.get("/api/pendientes").json()["items"]]
    assert titulo in titulos
