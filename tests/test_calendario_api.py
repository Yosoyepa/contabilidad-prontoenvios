"""Vista Mes de la caja por la web (F07): página /caja/mes/{AAAA-MM} y las API del calendario."""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from app.web import comun

DIA = "2026-03-10"


def test_pagina_del_mes(admin):
    r = admin.get("/caja/mes/2026-03?dia=2026-03-10&comparar=2026-03-11")
    assert r.status_code == 200 and r.template.name == "caja_mes.html"
    ctx = r.context
    assert ctx["pagina"] == "caja" and ctx["titulo"] == comun.titulo_de("caja") == "Caja del día"
    assert (ctx["mes_inicial"], ctx["dia_inicial"], ctx["comparar_inicial"]) == ("2026-03", "2026-03-10", "2026-03-11")
    ctx = admin.get("/caja/mes/2026-03?dia=2026-04-01&comparar=nada").context     # de otro mes o mal escrito: nada
    assert ctx["dia_inicial"] is None and ctx["comparar_inicial"] is None
    for malo in ("2026-13", "marzo", "1999-12"):
        r = admin.get(f"/caja/mes/{malo}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == f"/caja/mes/{date.today().isoformat()[:7]}", malo


def test_pagina_del_mes_para_el_cajero_y_sin_sesion(app, cajero):
    assert cajero.get("/caja/mes/2026-03").status_code == 200
    r = TestClient(app).get("/caja/mes/2026-03", follow_redirects=False)
    assert r.status_code in (303, 401)


def test_api_del_calendario(admin, venta, sql):
    assert venta(admin, guia="700100", valor=12000).status_code == 200
    sql("INSERT INTO cierres(fecha, cerrado, efectivo_contado, efectivo_esperado, diferencia, cerrado_por) "
        "VALUES ('2026-03-09', 1, 9000, 10000, -1000, 1)")
    r = admin.get("/api/calendario?anio=2026&mes=3")
    assert r.status_code == 200
    j = r.json()
    assert j["clave"] == "2026-03" and j["nombre"] == "Marzo de 2026" and len(j["dias"]) == 31
    d10 = j["dias"][9]
    assert d10["fecha"] == DIA and d10["estado"] == "abierta" and d10["vendido"] == 12000 and d10["n_guias"] == 1
    assert d10["comparacion"] == "sin_comparar"
    d9 = j["dias"][8]
    assert d9["estado"] == "cerrada" and d9["diferencia"] == -1000 and d9["cerrado_por"] == "Administradora"
    assert j["totales"]["vendido"] == 12000 and j["totales"]["gastos"] == 0 and j["ve_informes"] is True
    assert j["ve_otros_dias"] is True and j["aviso_diferencia"] == 5000          # el aviso de Configuración
    hoy = date.today().isoformat()
    assert admin.get("/api/calendario").json()["clave"] == hoy[:7]                  # sin mes: el de hoy
    assert admin.get("/api/calendario?anio=2026").status_code == 400
    assert admin.get("/api/calendario?anio=2026&mes=13").status_code == 400
    assert admin.get("/api/calendario?anio=2026&mes=marzo").status_code == 422


def test_api_de_diferencias(admin, sql):
    sql("INSERT INTO cierres(fecha, cerrado, efectivo_contado, efectivo_esperado, diferencia, cerrado_por, "
        "observaciones) VALUES ('2026-03-09', 1, 9000, 10000, -1000, 1, 'Faltó un billete')")
    sql("INSERT INTO cierres(fecha, cerrado, efectivo_contado, efectivo_esperado, diferencia, cerrado_por) "
        "VALUES ('2026-03-10', 1, 10000, 10000, 0, 1)")
    j = admin.get("/api/calendario/diferencias?desde=2026-03-01&hasta=2026-03-31").json()
    assert [(f["fecha"], f["diferencia"], f["acumulado"], f["cerrado_por"], f["observaciones"]) for f in j["filas"]] == [
        ("2026-03-09", -1000, -1000, "Administradora", "Faltó un billete")]
    assert j["totales"] == {"cuadres": 2, "con_diferencia": 1, "faltantes": 1000, "sobrantes": 0, "neto": -1000}
    assert j["por_cajero"][0]["nombre"] == "Administradora" and j["por_cajero"][0]["cuadres"] == 2
    r = admin.get("/api/calendario/diferencias?desde=2026-03-31&hasta=2026-03-01")
    assert r.status_code == 400 and r.json()["detail"] == "La fecha inicial es posterior a la final."
    assert admin.get("/api/calendario/diferencias").status_code == 200                # sin fechas: este mes


def test_cajero_sin_permiso_de_informes(cajero, permisos):
    permisos(informes=False)
    j = cajero.get("/api/calendario?anio=2026&mes=3").json()
    assert j["ve_informes"] is False
    assert j["totales"]["gastos"] is None and j["totales"]["entregas"] is None and j["totales"]["pagos_credito"] is None
    assert j["totales"]["vendido"] == 0                                              # lo de la caja sí lo ve
    # tampoco día por día (antes iban en cada día y salían en el título de la celda)
    assert all(d["gastos"] is None and d["entregas"] is None and d["pagos_credito"] is None for d in j["dias"])
    assert all(d["vendido"] == 0 for d in j["dias"])
    assert cajero.get("/api/calendario/diferencias").json()["por_cajero"] == []
    permisos(informes=True)
    j = cajero.get("/api/calendario?anio=2026&mes=3").json()
    assert j["totales"]["gastos"] == 0 and j["dias"][9]["gastos"] == 0 and j["dias"][9]["entregas"] == 0


def test_cajero_sin_movimientos_de_otros_dias(admin, cajero, venta, permisos, sql):
    """F15, como la caja del día: ve hoy y los días anteriores abiertos; los cerrados y los futuros, no."""
    assert venta(cajero, guia="700100", valor=12000).status_code == 200        # 2026-03-10, abierto
    sql("INSERT INTO cierres(fecha, cerrado, efectivo_contado, efectivo_esperado, diferencia, cerrado_por) "
        "VALUES ('2026-03-09', 1, 9000, 10000, -1000, 1)")
    permisos(movimientos=False)
    j = cajero.get("/api/calendario?anio=2026&mes=3").json()
    assert j["ve_otros_dias"] is False and j["dias"][8]["estado"] == "cerrada"   # el calendario sí lo ve
    r = cajero.get("/api/calendario/diferencias")
    assert r.status_code == 403 and "movimientos de otros días" in r.json()["detail"]
    assert cajero.get("/api/conciliacion/2026-03-09").status_code == 403       # cerrado
    assert cajero.get("/api/conciliacion/2026-03-10").status_code == 200       # abierto
    futuro = date.fromordinal(date.today().toordinal() + 3).isoformat()
    assert cajero.get(f"/api/conciliacion/{futuro}").status_code == 403
    assert cajero.post("/api/conciliacion/2026-03-09/observacion", json={"observaciones": "x"}).status_code == 403
    assert admin.get("/api/conciliacion/2026-03-09").status_code == 200         # la administradora, todo
    assert admin.get("/api/calendario/diferencias").status_code == 200
    permisos(movimientos=True)
    assert cajero.get("/api/conciliacion/2026-03-09").status_code == 200


def test_cajero_sin_movimientos_de_otros_dias_ve_lo_mismo_que_en_la_caja(cajero, permisos, sql):
    """La misma regla que puede_ver_dia de la caja del día: hoy siempre, aunque ya se haya cerrado; un día abierto
    de un mes cerrado, no (antes la comparación los trataba al revés)."""
    hoy = date.today().isoformat()
    sql("INSERT INTO cierres(fecha, cerrado, efectivo_contado, efectivo_esperado, diferencia, cerrado_por) "
        "VALUES (?, 1, 0, 0, 0, 1)", (hoy,))
    sql("INSERT INTO meses_cerrados(anio, mes, cerrado_en, cerrado_por, totales) "
        "VALUES (2026, 2, '2026-03-01 08:00:00', 1, '{}')")
    permisos(movimientos=False)
    assert cajero.get(f"/api/conciliacion/{hoy}").status_code == 200
    assert cajero.get("/api/conciliacion/2026-02-10").status_code == 403
    assert cajero.get("/api/conciliacion/2026-03-11").status_code == 200       # abierto, mes abierto
    permisos(movimientos=True)
    assert cajero.get("/api/conciliacion/2026-02-10").status_code == 200
