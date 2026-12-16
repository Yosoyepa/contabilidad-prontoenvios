"""Comparación con el reporte de Certipostal por la API (F05): rutas /api/conciliacion de app/web/calendario.py."""
from __future__ import annotations

DIA = "2026-03-10"
ENCABEZADO = "Guía;Destino;Total;sender_name;reseiver_name;Fecha creación"


def reporte(*filas, fecha=True) -> bytes:
    """CSV como el de Certipostal: filas (guía, valor) o (guía, valor, fecha)."""
    lineas = [ENCABEZADO if fecha else ENCABEZADO.rsplit(";", 1)[0]]
    for f in filas:
        guia, valor = f[0], f[1]
        dia = f[2] if len(f) > 2 else DIA
        linea = f"{guia};PASTO; {valor:,} ;Remitente {guia};Destinatario {guia}".replace(",", ".")
        lineas.append(linea + (f";{dia} 10:00:00" if fecha else ""))
    return ("\n".join(lineas) + "\n").encode("utf-8")


def subir(cliente, contenido: bytes, fecha=DIA, nombre="report_1.csv"):
    return cliente.post(f"/api/conciliacion/{fecha}/reporte", files={"archivo": (nombre, contenido, "text/csv")})


def ids(sql, guia):
    return [r["id"] for r in sql("SELECT id FROM movimientos WHERE guia = ? AND anulado = 0 ORDER BY id", (guia,))]


def test_cargar_y_comparar(admin, venta, sql):
    venta(admin, guia="700100", valor=10000)
    venta(admin, guia="700999", valor=5000)
    r = subir(admin, reporte(("700100", 10000), ("700200", 12000), ("700300", 8000, "2026-03-09")))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["estado"] == "diferencias" and j["n_diferencias"] == 2
    assert j["totales"] == {"reporte": {"guias": 2, "valor": 22000}, "caja": {"guias": 2, "valor": 15000},
                            "encima": {"guias": 0, "valor": 0}, "diferencia": {"guias": 0, "valor": 7000}}
    assert j["por_encima"] == []
    assert [(f["guia"], f["valor"], f["destino"], f["remitente"]) for f in j["faltan"]] == [
        ("700200", 12000, "PASTO", "Remitente 700200")]
    assert [s["guia"] for s in j["solo_en_caja"]] == ["700999"]
    assert j["puede_cargar"] and j["puede_corregir"] and not j["dia_cerrado"] and j["mes_cerrado"] is None
    assert j["estado_caja"] == "abierta"             # la palabra del calendario: cerrada, abierta o importada
    assert "efectivo" in {c["clave"] for c in j["cuentas"]}
    c = j["carga"]
    assert (c["archivo"], c["guias_archivo"], c["guias_dia"], c["nuevas"], c["ya_estaban"], c["sin_fecha"]) == (
        "report_1.csv", 3, 2, 2, 0, 0)
    assert c["otros_dias"] == [{"fecha": "2026-03-09", "guias": 1, "valor": 8000, "comparado": False,
                                "mes_cerrado": False, "sin_permiso": False}]
    assert c["catalogo"]["nuevas"] == 3 and c["pista"] is None
    # el catálogo de guías se guarda como siempre (la pistola llena destino y valor)
    assert sql("SELECT destino FROM guias_plataforma WHERE guia = '700300'")[0]["destino"] == "PASTO"
    assert sql("SELECT archivo, guias_reporte FROM conciliaciones WHERE fecha = ?", (DIA,)) == [
        {"archivo": "report_1.csv", "guias_reporte": 2}]

    # la comparación se recalcula al pedirla
    assert admin.get(f"/api/conciliacion/{DIA}").json()["n_diferencias"] == 2
    # las guías del otro día, en la comparación de su día
    r = admin.post("/api/conciliacion/otros-dias", json={"token": c["token"], "excluir": DIA})
    assert r.status_code == 200, r.text
    assert r.json() == {"guardados": [{"fecha": "2026-03-09", "guias": 1, "nuevas": 1}], "mes_cerrado": [],
                        "sin_permiso": []}
    assert admin.get("/api/conciliacion/2026-03-09").json()["estado"] == "diferencias"

    # el mismo reporte otra vez: se suma, nada nuevo
    c = subir(admin, reporte(("700100", 10000), ("700200", 12000))).json()["carga"]
    assert (c["nuevas"], c["ya_estaban"]) == (0, 2)


def test_agregar_y_corregir_desde_la_comparacion(admin, venta, cuentas, sql):
    venta(admin, guia="700300", valor=6000)                     # el reporte dice 7.000
    venta(admin, guia="700401", valor=9000)                     # en el reporte es 700400: error de digitación
    subir(admin, reporte(("700200", 12000), ("700300", 7000), ("700400", 9000)))
    cuerpo = {"guias": [{"guia": "700200", "valor": 12000, "cuenta_id": cuentas["efectivo"]}],
              "token_envio": "3f2a1b4c-0000-4000-8000-000000000001"}
    r = admin.post(f"/api/conciliacion/{DIA}/agregar", json=cuerpo)
    assert r.status_code == 200, r.text
    assert r.json()["resultado"]["creados"] == 1
    assert [(f["guia"], f["parecida"]) for f in r.json()["faltan"]] == [("700400", "700401")]
    assert admin.post(f"/api/conciliacion/{DIA}/agregar", json=cuerpo).status_code == 200   # el mismo envío otra vez
    assert len(ids(sql, "700200")) == 1
    venta_nueva = sql("SELECT origen, destino FROM movimientos WHERE guia = '700200'")[0]
    assert venta_nueva == {"origen": "reporte", "destino": "PASTO"}

    r = admin.post(f"/api/conciliacion/{DIA}/usar-valor", json={"movimiento_id": ids(sql, "700300")[0]})
    assert r.status_code == 200 and r.json()["valor_distinto"] == [] and r.json()["movimiento"]["valor"] == 7000
    r = admin.post(f"/api/conciliacion/{DIA}/usar-guia", json={"movimiento_id": ids(sql, "700401")[0],
                                                              "guia": "700400"})
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "coincide" and r.json()["movimiento"]["guia"] == "700400"

    r = admin.post(f"/api/conciliacion/{DIA}/agregar", json={**cuerpo, "token_envio": "x"})
    assert r.status_code == 400
    r = admin.post(f"/api/conciliacion/{DIA}/agregar", json={"guias": []})
    assert r.status_code == 400 and r.json()["detail"] == "Marque al menos una guía."


def test_archivos_que_no_sirven(admin):
    r = subir(admin, b"a;b;c\n1;2;3\n")
    assert r.status_code == 400 and "no parece un reporte de guías" in r.json()["detail"]
    r = subir(admin, reporte(("700100", 10000)), nombre="reporte.txt")
    assert r.status_code == 400
    r = subir(admin, (ENCABEZADO + "\n").encode("utf-8"))
    assert r.status_code == 400 and r.json()["detail"] == "El reporte no tiene guías."
    # un reporte solo de otro día: no cambia este día y dice de qué día es
    j = subir(admin, reporte(("700100", 10000, "2026-03-09"))).json()
    assert j["estado"] == "sin_comparar" and j["carga"]["guias_dia"] == 0
    assert [d["fecha"] for d in j["carga"]["otros_dias"]] == ["2026-03-09"]
    r = admin.post(f"/api/conciliacion/{DIA}/observacion", json={"observaciones": "Revisado"})
    assert r.status_code == 400 and r.json()["detail"] == "Primero cargue el reporte de Certipostal de este día."
    assert admin.get("/api/conciliacion/2026-02-30").status_code == 400
    from datetime import date

    futuro = date.fromordinal(date.today().toordinal() + 2).isoformat()
    r = subir(admin, reporte(("700100", 10000)), fecha=futuro)
    assert r.status_code == 400 and "todavía no llega" in r.json()["detail"]


def test_reporte_sin_fecha_avisa_de_que_dia_parece(admin, venta):
    for g in ("700100", "700200", "700300"):
        venta(admin, guia=g, valor=10000, fecha="2026-03-09")
    j = subir(admin, reporte(("700100", 10000), ("700200", 10000), ("700300", 10000), fecha=False)).json()
    assert j["carga"]["sin_fecha"] == 3 and j["carga"]["guias_dia"] == 3
    assert j["carga"]["pista"] == {"fecha": "2026-03-09", "guias": 3, "total": 3, "sin_permiso": False}


def test_la_pista_no_ofrece_un_dia_que_el_cajero_no_ve(admin, cajero, venta, permisos, sql):
    """F15: un reporte sin fechas que parece de un día cerrado. El cajero sin «Movimientos de otros días» no puede
    cargarlo en ese día (403): la pista lo dice (sin_permiso) para que la pantalla no ofrezca «Pasarlo al …»."""
    for g in ("700100", "700200", "700300"):
        venta(admin, guia=g, valor=10000, fecha="2026-03-09")
    sql("INSERT INTO cierres(fecha, cerrado) VALUES ('2026-03-09', 1)")
    permisos(movimientos=False)
    contenido = reporte(("700100", 10000), ("700200", 10000), ("700300", 10000), fecha=False)
    j = subir(cajero, contenido).json()
    assert j["carga"]["pista"] == {"fecha": "2026-03-09", "guias": 3, "total": 3, "sin_permiso": True}
    assert subir(cajero, contenido, fecha="2026-03-09").status_code == 403


def test_observacion_y_quitar(admin):
    subir(admin, reporte(("700100", 10000)))
    r = admin.post(f"/api/conciliacion/{DIA}/observacion", json={"observaciones": "Guía anulada en Certipostal"})
    assert r.status_code == 200
    c = r.json()["conciliacion"]
    assert c["observaciones"] == "Guía anulada en Certipostal" and c["revisada_por_nombre"] == "Administradora"
    r = admin.post(f"/api/conciliacion/{DIA}/quitar")
    assert r.status_code == 200 and r.json()["estado"] == "sin_comparar" and r.json()["conciliacion"] is None


def test_cajero_en_un_dia_cerrado(admin, cajero, venta, cuentas, sql):
    venta(cajero, guia="700100", valor=10000)
    sql("INSERT INTO cierres(fecha, cerrado) VALUES (?, 1)", (DIA,))
    r = subir(cajero, reporte(("700100", 10000), ("700200", 12000)))
    assert r.status_code == 200, r.text                          # comparar no cambia la caja
    assert r.json()["puede_cargar"] and not r.json()["puede_corregir"] and r.json()["dia_cerrado"]
    assert cajero.post(f"/api/conciliacion/{DIA}/observacion", json={"observaciones": "Falta una"}).status_code == 200
    cuerpo = {"guias": [{"guia": "700200", "valor": 12000, "cuenta_id": cuentas["efectivo"]}]}
    r = cajero.post(f"/api/conciliacion/{DIA}/agregar", json=cuerpo)
    assert r.status_code == 423 and "ya está cerrada" in r.json()["detail"]
    assert cajero.post(f"/api/conciliacion/{DIA}/quitar").status_code == 423
    assert admin.get(f"/api/conciliacion/{DIA}").json()["puede_corregir"]
    assert admin.post(f"/api/conciliacion/{DIA}/agregar", json=cuerpo).status_code == 200


def test_cajero_sin_movimientos_no_guarda_guias_en_dias_que_no_ve(cajero, permisos, sql):
    """F15: el cajero sin «Movimientos de otros días» no abre la comparación de un día cerrado (403); tampoco puede
    escribir en ella con «Guardarlas en su día» desde el reporte de otro día."""
    sql("INSERT INTO cierres(fecha, cerrado) VALUES ('2026-03-09', 1)")
    permisos(movimientos=False)
    j = subir(cajero, reporte(("700100", 10000), ("700300", 8000, "2026-03-09"), ("700400", 9000, "2026-03-11")))
    assert j.status_code == 200, j.text
    c = j.json()["carga"]
    assert {d["fecha"]: d["sin_permiso"] for d in c["otros_dias"]} == {"2026-03-09": True, "2026-03-11": False}
    r = cajero.post("/api/conciliacion/otros-dias", json={"token": c["token"], "excluir": DIA})
    assert r.status_code == 200, r.text
    assert r.json() == {"guardados": [{"fecha": "2026-03-11", "guias": 1, "nuevas": 1}], "mes_cerrado": [],
                        "sin_permiso": ["2026-03-09"]}
    assert sql("SELECT fecha FROM conciliaciones ORDER BY fecha") == [{"fecha": DIA}, {"fecha": "2026-03-11"}]


def test_mes_cerrado(admin, sql):
    subir(admin, reporte(("700100", 10000)))
    sql("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 3)")
    r = subir(admin, reporte(("700200", 10000)))
    assert r.status_code == 423 and "Marzo de 2026 está cerrado" in r.json()["detail"]
    j = admin.get(f"/api/conciliacion/{DIA}").json()
    assert j["mes_cerrado"]["nombre"] == "Marzo de 2026" and not j["puede_cargar"] and not j["puede_corregir"]
    assert admin.post(f"/api/conciliacion/{DIA}/observacion", json={"observaciones": "x"}).status_code == 423
    assert admin.post(f"/api/conciliacion/{DIA}/quitar").status_code == 423


def test_pide_sesion(app):
    from fastapi.testclient import TestClient

    c = TestClient(app)
    assert c.get(f"/api/conciliacion/{DIA}").status_code == 401
    assert c.post(f"/api/conciliacion/{DIA}/quitar").status_code == 401
