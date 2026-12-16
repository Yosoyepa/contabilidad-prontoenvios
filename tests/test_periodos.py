"""Meses cerrados (F14): lo de un mes cerrado ya no se cambia; reabrirlo pide un motivo y queda en la bitacora.

La regla vive en los servicios (app/services/periodos.py). Hay una prueba por cada entrada protegida: por la API, como
la usan las pantallas, y directamente en los servicios. Una peticion rechazada responde 423 con la frase lista para
mostrar y no cambia nada.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app import db
from app.importers import commit
from app.services import adjuntos as adj_srv
from app.services import caja as caja_srv
from app.services import cartera as cartera_srv
from app.services import movimientos as mv
from app.services import periodos
from app.services import terceros as terceros_srv
from app.services.pendientes import texto_dia
from app.util import hoy_local, pesos

FEB = "2026-02-14"              # dia de febrero con movimientos y la caja abierta
FEB_CERRADO = "2026-02-13"      # dia de febrero con la caja cerrada
MARZO = "2026-03-05"
FRASE = ("Febrero de 2026 está cerrado desde el 3 de marzo. Para cambiarlo, la administradora debe reabrir el mes en "
         "Informes.")
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.4\n%prueba\n"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TABLAS = ("movimientos", "cierres", "adjuntos", "dias_importados", "bitacora")


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------------------------------------------------
def subir(cliente, nombre, contenido, tipo="image/jpeg", **campos):
    return cliente.post("/api/adjuntos", files=[("archivos", (nombre, contenido, tipo))],
                        data={k: str(v) for k, v in campos.items()})


def foto(sql) -> dict:
    """Lo que protege un mes cerrado: para comprobar que una peticion rechazada no cambio nada."""
    return {t: sql(f"SELECT * FROM {t} ORDER BY 1") for t in TABLAS}


def cerrar_febrero(admin, sql, observaciones="Entregado al contador") -> dict:
    r = admin.post("/api/meses/2026/2/cerrar", json={"observaciones": observaciones})
    assert r.status_code == 200, r.text
    # fecha fija para que la frase no dependa del dia en que corre la prueba
    sql("UPDATE meses_cerrados SET cerrado_en = '2026-03-03 10:00:00' WHERE anio = 2026 AND mes = 2")
    return r.json()


def rechazado(r, sql, antes) -> None:
    assert r.status_code == 423, r.text
    cuerpo = r.json()
    assert cuerpo["detail"] == FRASE and cuerpo["mensaje"] == FRASE
    assert (cuerpo["cerrado"], cuerpo["anio"], cuerpo["mes"], cuerpo["cerrado_en"]) == (
        "mes", 2026, 2, "2026-03-03 10:00:00")
    assert foto(sql) == antes, "una peticion rechazada no debe cambiar nada"


def libro_caja(ruta: Path, dias: dict[str, list[tuple[int, int]]]) -> Path:
    """Libro de caja con una hoja por dia: {"14-02-2026": [(guia, efectivo), ...]}."""
    wb = Workbook()
    wb.remove(wb.active)
    for nombre, ventas in dias.items():
        ws = wb.create_sheet(nombre)
        ws.append(["No.", "GUIA", "ORDEN", "EFECTIVO", "NEQUI", "CREDITOS"])
        for i, (guia, valor) in enumerate(ventas, 1):
            ws.append([i, guia, None, valor, None, None])
        n = len(ventas) + 1
        ws.append(["TOTAL", None, None, f"=SUM(D2:D{n})", f"=SUM(E2:E{n})", f"=SUM(F2:F{n})"])
    wb.save(ruta)
    return ruta


def subir_libro(admin, ruta: Path) -> str:
    r = admin.post("/api/importar/subir", files={"archivo": (ruta.name, ruta.read_bytes(), XLSX)})
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture
def febrero(admin, cuentas, venta, sql):
    """Febrero de 2026 con ventas, un gasto con soporte, un credito, un anulado y un dia cerrado; despues se cierra el
    mes (el 3 de marzo, para la frase)."""
    d = SimpleNamespace(efectivo=cuentas["efectivo"])
    d.venta = venta(admin, guia="F1", fecha=FEB).json()["id"]
    d.gasto = admin.post("/api/movimientos", json={"fecha": FEB, "tipo": "egreso", "valor": 30000,
                                                   "cuenta_id": d.efectivo, "descripcion": "Papelería"}).json()["id"]
    d.credito = admin.post("/api/movimientos", json={"fecha": FEB, "tipo": "ingreso", "valor": 8000, "es_credito": True,
                                                     "tercero_nombre": "Cliente Febrero"}).json()["id"]
    d.anulado = venta(admin, guia="F2", fecha=FEB).json()["id"]
    assert admin.post(f"/api/movimientos/{d.anulado}/anular", json={"motivo": "repetida"}).status_code == 200
    d.soporte = subir(admin, "recibo.jpg", JPEG, movimiento_id=d.gasto).json()[0]["id"]
    d.soporte_dia = subir(admin, "planilla.pdf", PDF, "application/pdf", fecha=FEB).json()[0]["id"]
    assert venta(admin, guia="F3", fecha=FEB_CERRADO).status_code == 200
    assert admin.post(f"/api/caja/{FEB_CERRADO}/cerrar", json={"conteo": {}, "entrega": 0}).status_code == 200
    d.marzo = venta(admin, guia="M1", fecha=MARZO).json()["id"]
    d.cierre = cerrar_febrero(admin, sql)
    d.antes = foto(sql)
    return d


# ---------------------------------------------------------------------------------------------------------------------
# La frase
# ---------------------------------------------------------------------------------------------------------------------
def test_la_frase_del_mes_cerrado():
    assert periodos.mensaje({"anio": 2026, "mes": 10, "cerrado_en": "2026-11-03 09:15:00"}) == (
        "Octubre de 2026 está cerrado desde el 3 de noviembre. Para cambiarlo, la administradora debe reabrir el mes "
        "en Informes.")
    # cerrado al año siguiente: se dice el año
    assert periodos.mensaje({"anio": 2026, "mes": 12, "cerrado_en": "2027-01-05 08:00:00"}) == (
        "Diciembre de 2026 está cerrado desde el 5 de enero de 2027. Para cambiarlo, la administradora debe reabrir "
        "el mes en Informes.")
    assert periodos.nombre_mes(2026, 2) == "Febrero de 2026"


def test_mes_cerrado_y_verificar(conn):
    with db.transaccion(conn):
        conn.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_en) VALUES (2026, 2, '2026-03-03 10:00:00')")
    for fecha in (FEB, "2026-02-01", "2026-02-28", f"{FEB} 10:00", date(2026, 2, 3)):
        assert periodos.mes_cerrado(conn, fecha)["mes"] == 2, fecha
        with pytest.raises(periodos.MesCerrado) as e:
            periodos.verificar_mes_abierto(conn, fecha)
        assert str(e.value) == FRASE and e.value.mensaje == FRASE
        assert (e.value.anio, e.value.mes, e.value.cerrado_en) == (2026, 2, "2026-03-03 10:00:00")
    for fecha in ("2026-01-31", "2026-03-01", "2025-02-14", None, "", "no es fecha"):
        assert periodos.mes_cerrado(conn, fecha) is None, fecha
        periodos.verificar_mes_abierto(conn, fecha)          # no lanza


# ---------------------------------------------------------------------------------------------------------------------
# Cada entrada protegida, por la API
# ---------------------------------------------------------------------------------------------------------------------
def test_registrar_en_un_mes_cerrado(cajero, febrero, admin, venta, sql):
    # `cajero` va antes de `febrero`: su ingreso queda en la bitacora antes de la foto de lo que no debe cambiar
    rechazado(venta(admin, guia="F9", fecha="2026-02-20"), sql, febrero.antes)
    rechazado(venta(cajero, guia="F9", fecha="2026-02-20"), sql, febrero.antes)
    rechazado(venta(admin, guia="F9", fecha="2026-02-20T10:00"), sql, febrero.antes)
    # una guia repetida en el mes cerrado: primero el mes (423), no la pregunta de la guia (409)
    rechazado(venta(admin, guia="F1", fecha="2026-02-20"), sql, febrero.antes)


def test_editar_un_movimiento_del_mes_cerrado(febrero, admin, sql):
    m = admin.get("/api/movimientos", params={"desde": FEB, "hasta": FEB}).json()["filas"]
    venta_feb = next(x for x in m if x["id"] == febrero.venta)
    rechazado(admin.put(f"/api/movimientos/{febrero.venta}", json={**venta_feb, "valor": 13000}), sql, febrero.antes)
    # sacarlo del mes cerrado tampoco (la fecha anterior esta cerrada)
    rechazado(admin.put(f"/api/movimientos/{febrero.venta}", json={**venta_feb, "fecha": MARZO}), sql, febrero.antes)


def test_mover_un_movimiento_al_mes_cerrado(febrero, admin, sql):
    marzo = admin.get("/api/movimientos", params={"desde": MARZO, "hasta": MARZO}).json()["filas"][0]
    rechazado(admin.put(f"/api/movimientos/{febrero.marzo}", json={**marzo, "fecha": FEB}), sql, febrero.antes)


def test_anular_en_un_mes_cerrado(febrero, admin, sql):
    rechazado(admin.post(f"/api/movimientos/{febrero.gasto}/anular", json={"motivo": "error"}), sql, febrero.antes)


def test_restaurar_en_un_mes_cerrado(febrero, admin, sql):
    rechazado(admin.post(f"/api/movimientos/{febrero.anulado}/restaurar"), sql, febrero.antes)


def test_cerrar_la_caja_de_un_dia_del_mes_cerrado(cajero, febrero, admin, sql):
    for cliente in (admin, cajero):
        rechazado(cliente.post(f"/api/caja/{FEB}/cerrar", json={"conteo": {"10000": 1}, "entrega": 0}), sql,
                  febrero.antes)


def test_reabrir_la_caja_de_un_dia_del_mes_cerrado(febrero, admin, sql):
    rechazado(admin.post(f"/api/caja/{FEB_CERRADO}/reabrir"), sql, febrero.antes)


def test_cambiar_la_base_de_un_dia_del_mes_cerrado(febrero, admin, sql):
    rechazado(admin.post(f"/api/caja/{FEB}/base", json={"base": 50000}), sql, febrero.antes)


def test_agregar_guias_del_reporte_a_un_dia_del_mes_cerrado(febrero, admin, cuentas, sql):
    r = admin.post(f"/api/conciliacion/{FEB}/agregar",
                   json={"guias": [{"guia": "777", "valor": 1000, "cuenta_id": cuentas["efectivo"]}]})
    rechazado(r, sql, febrero.antes)


def test_cobrar_con_fecha_de_pago_en_el_mes_cerrado(febrero, admin, sql):
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [febrero.credito], "fecha": "2026-02-27",
                                                "cuenta_id": febrero.efectivo})
    rechazado(r, sql, febrero.antes)


def test_cobrar_en_un_mes_abierto_un_credito_del_mes_cerrado(febrero, admin, sql):
    r = admin.post("/api/cartera/cobrar", json={"credito_ids": [febrero.credito], "fecha": MARZO,
                                                "cuenta_id": febrero.efectivo})
    assert r.status_code == 200, r.text
    assert r.json()["fecha"] == MARZO and r.json()["valor"] == 8000
    credito = sql("SELECT cobrado_en, pagado_con_id FROM movimientos WHERE id = ?", (febrero.credito,))[0]
    assert credito == {"cobrado_en": MARZO, "pagado_con_id": r.json()["id"]}
    # y anular ese pago (de marzo) devuelve el credito a pendiente
    assert admin.post(f"/api/movimientos/{r.json()['id']}/anular", json={"motivo": "x"}).status_code == 200
    assert sql("SELECT cobrado_en FROM movimientos WHERE id = ?", (febrero.credito,))[0]["cobrado_en"] is None


def test_dar_por_pagados_hasta_un_dia_del_mes_cerrado(febrero, admin, sql):
    rechazado(admin.post("/api/cartera/saldar-historico", json={"hasta_fecha": "2026-02-28"}), sql, febrero.antes)
    # hasta un dia de un mes abierto si (el credito de febrero queda pagado el 31 de marzo)
    r = admin.post("/api/cartera/saldar-historico", json={"hasta_fecha": "2026-03-31"})
    assert r.status_code == 200 and r.json()["saldados"] == 1


def test_borrar_soportes_del_mes_cerrado(cajero, febrero, admin, sql):
    for cliente in (admin, cajero):
        for adjunto in (febrero.soporte, febrero.soporte_dia):
            rechazado(cliente.delete(f"/api/adjuntos/{adjunto}"), sql, febrero.antes)


def test_subir_soportes_al_mes_cerrado_si_se_puede(febrero, admin):
    """Agregar la factura que faltaba no cambia las cuentas del mes (Pendientes avisa de gastos sin soporte)."""
    r = subir(admin, "factura.pdf", PDF, "application/pdf", movimiento_id=febrero.gasto)
    assert r.status_code == 200, r.text


def test_importar_omite_los_dias_del_mes_cerrado(febrero, admin, sql, tmp_path):
    ruta = libro_caja(tmp_path / "caja.xlsx", {"20-02-2026": [(6110846000001, 10000)],
                                               "06-03-2026": [(6110846000002, 7000)]})
    token = subir_libro(admin, ruta)
    pv = admin.post("/api/importar/vista-previa", json={"token": token, "opciones": {}}).json()
    feb, mar = pv["dias"]
    assert (feb["fecha"], feb["mes_cerrado"], feb["importar"], feb["excluido"]) == ("2026-02-20", True, False, False)
    assert (mar["fecha"], mar.get("mes_cerrado", False), mar["importar"]) == ("2026-03-06", False, True)
    tot = pv["totales"]
    assert (tot["dias"], tot["movimientos"], tot["ingresos"]) == (1, 1, 7000)
    assert (tot["dias_mes_cerrado"], tot["dias_excluidos"]) == (1, 0)
    assert pv["advertencias"][0] == ("1 día de febrero de 2026 no se importará porque el mes está cerrado. Para "
                                     "importarlo, la administradora debe reabrir el mes en Informes.")

    r = admin.post("/api/importar/confirmar", json={"token": token, "opciones": {}}).json()
    assert (r["dias_importados"], r["omitidos"]["mes_cerrado"], r["movimientos"]) == (1, 1, 1)
    assert ("1 día de febrero de 2026 no se importó porque el mes está cerrado. Para importarlo, la administradora "
            "debe reabrir el mes en Informes.") in r["advertencias"]
    assert not sql("SELECT id FROM movimientos WHERE fecha = '2026-02-20'")
    assert sql("SELECT valor FROM movimientos WHERE fecha = '2026-03-06'") == [{"valor": 7000}]


def test_deshacer_una_importacion_con_dias_del_mes_cerrado(admin, sql, tmp_path):
    ruta = libro_caja(tmp_path / "caja.xlsx", {"20-02-2026": [(6110846000003, 10000)],
                                               "06-03-2026": [(6110846000004, 7000)]})
    r = admin.post("/api/importar/confirmar", json={"token": subir_libro(admin, ruta), "opciones": {}}).json()
    assert r["dias_importados"] == 2
    cerrar_febrero(admin, sql)
    antes = foto(sql)
    rechazado(admin.post(f"/api/importaciones/{r['importacion_id']}/deshacer"), sql, antes)
    assert admin.get("/api/importaciones").json()[0]["deshecha"] == 0
    # reabierto el mes, si se puede
    assert admin.post("/api/meses/2026/2/reabrir", json={"motivo": "Deshacer la importación"}).status_code == 200
    assert admin.post(f"/api/importaciones/{r['importacion_id']}/deshacer").status_code == 200


# ---------------------------------------------------------------------------------------------------------------------
# Cada entrada protegida, en los servicios (la regla vive aqui: otra pantalla o el importador no la pueden saltar)
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def base(conn):
    cuentas = mv.cuentas_por_clave(conn)
    d = SimpleNamespace(efectivo=cuentas["efectivo"])
    with db.transaccion(conn):
        d.venta = mv.crear(conn, fecha=FEB, tipo="ingreso", valor=10000, cuenta_id=d.efectivo, guia="S1")
        d.anulado = mv.crear(conn, fecha=FEB, tipo="ingreso", valor=5000, cuenta_id=d.efectivo)
        mv.anular(conn, d.anulado, "prueba")
        d.credito = mv.crear(conn, fecha=FEB, tipo="ingreso", valor=8000, es_credito=True,
                             tercero_id=terceros_srv.obtener_o_crear(conn, "Cliente Febrero"))
        d.marzo = mv.crear(conn, fecha=MARZO, tipo="egreso", valor=2000, cuenta_id=d.efectivo)
        caja_srv.cerrar(conn, FEB_CERRADO, {}, 0)
        aid = conn.execute("INSERT INTO adjuntos(movimiento_id, nombre, ruta, tipo_mime, tamano) "
                           "VALUES (?, 'r.jpg', 'r.jpg', 'image/jpeg', 10)", (d.venta,)).lastrowid
        d.adjunto = db.fila(conn, "SELECT * FROM adjuntos WHERE id = ?", (aid,))
        aid = conn.execute("INSERT INTO adjuntos(fecha, nombre, ruta, tipo_mime, tamano) "
                           "VALUES (?, 'p.pdf', 'p.pdf', 'application/pdf', 10)", (FEB,)).lastrowid
        d.adjunto_dia = db.fila(conn, "SELECT * FROM adjuntos WHERE id = ?", (aid,))
        periodos.cerrar_mes(conn, 2026, 2, None, "prueba")
        conn.execute("UPDATE meses_cerrados SET cerrado_en = '2026-03-03 10:00:00'")
    return d


CASOS = {
    "movimientos.crear": lambda c, d: mv.crear(c, fecha="2026-02-20", tipo="ingreso", valor=1000,
                                               cuenta_id=d.efectivo),
    "movimientos.actualizar (fecha anterior)": lambda c, d: mv.actualizar(c, d.venta, {"fecha": MARZO}),
    "movimientos.actualizar (mismo dia)": lambda c, d: mv.actualizar(c, d.venta, {"valor": 1}),
    "movimientos.actualizar (fecha nueva)": lambda c, d: mv.actualizar(c, d.marzo, {"fecha": FEB}),
    "movimientos.anular": lambda c, d: mv.anular(c, d.venta, "x"),
    "movimientos.restaurar": lambda c, d: mv.restaurar(c, d.anulado),
    "caja.cerrar": lambda c, d: caja_srv.cerrar(c, FEB, {"1000": 2}, 0),
    "caja.reabrir": lambda c, d: caja_srv.reabrir(c, FEB_CERRADO, None),
    "caja.guardar_base": lambda c, d: caja_srv.guardar_base(c, FEB, 1000, None),
    "cartera.cobrar (fecha del pago)": lambda c, d: cartera_srv.cobrar(c, [d.credito], "2026-02-27", d.efectivo),
    "cartera.saldar_historico": lambda c, d: cartera_srv.saldar_historico(c, "2026-02-28"),
    "adjuntos.marcar_borrado (movimiento)": lambda c, d: adj_srv.marcar_borrado(c, d.adjunto, None),
    "adjuntos.marcar_borrado (dia)": lambda c, d: adj_srv.marcar_borrado(c, d.adjunto_dia, None),
    "adjuntos.eliminar": lambda c, d: adj_srv.eliminar(c, Path("."), d.adjunto["id"]),
}


@pytest.mark.parametrize("caso", CASOS)
def test_cada_entrada_protegida_en_los_servicios(conn, base, caso):
    antes = {t: db.filas(conn, f"SELECT * FROM {t} ORDER BY 1") for t in TABLAS}
    with pytest.raises(periodos.MesCerrado) as e:
        CASOS[caso](conn, base)
    assert str(e.value) == FRASE
    # la revision va antes de escribir: ni siquiera dentro de la transaccion abierta quedo algo cambiado
    assert {t: db.filas(conn, f"SELECT * FROM {t} ORDER BY 1") for t in TABLAS} == antes
    conn.rollback()


def test_en_los_servicios_cobrar_en_mes_abierto_un_credito_viejo(conn, base):
    with db.transaccion(conn):
        rid = cartera_srv.cobrar(conn, [base.credito], f"{MARZO} 09:00", base.efectivo)
    assert db.fila(conn, "SELECT fecha FROM movimientos WHERE id = ?", (rid,))["fecha"] == MARZO
    assert db.fila(conn, "SELECT cobrado_en FROM movimientos WHERE id = ?", (base.credito,))["cobrado_en"] == MARZO


def test_el_importador_omite_los_dias_de_un_mes_cerrado(conn, tmp_path):
    v1 = libro_caja(tmp_path / "caja_v1.xlsx", {"14-02-2026": [(6110847000001, 10000)],
                                                "05-03-2026": [(6110847000002, 7000)]})
    r1 = commit(conn, v1)
    assert r1["dias_importados"] == 2 and r1["omitidos"]["mes_cerrado"] == 0
    with db.transaccion(conn):
        conn.execute("INSERT INTO meses_cerrados(anio, mes, cerrado_en) VALUES (2026, 2, '2026-03-03 10:00:00')")

    # reemplazar no toca el dia del mes cerrado: se queda lo que habia
    v2 = libro_caja(tmp_path / "caja_v2.xlsx", {"14-02-2026": [(6110847000001, 11000)],
                                                "05-03-2026": [(6110847000002, 7500)]})
    r2 = commit(conn, v2, {"modo_duplicados": "reemplazar"})
    assert (r2["dias_importados"], r2["dias_reemplazados"], r2["omitidos"]["mes_cerrado"]) == (1, 1, 1)
    assert r2["dias_omitidos"] == 1
    valores = dict(conn.execute("SELECT fecha, valor FROM movimientos WHERE anulado = 0").fetchall())
    assert valores == {"2026-02-14": 10000, "2026-03-05": 7500}
    aviso = ("1 día de febrero de 2026 no se importó porque el mes está cerrado. Para importarlo, la administradora "
             "debe reabrir el mes en Informes.")
    assert aviso in r2["advertencias"]


def test_aviso_de_dias_omitidos_de_varios_meses():
    assert periodos.aviso_dias_omitidos(3, [(2026, 2), (2026, 1)]) == (
        "3 días no se importaron porque son de meses cerrados (enero y febrero de 2026). Para importarlos, la "
        "administradora debe reabrir esos meses en Informes.")
    assert periodos.aviso_dias_omitidos(2, [(2025, 12), (2026, 1)], futuro=True) == (
        "2 días no se importarán porque son de meses cerrados (diciembre de 2025 y enero de 2026). Para importarlos, "
        "la administradora debe reabrir esos meses en Informes.")
    assert periodos.aviso_dias_omitidos(2, [(2026, 2)]) == (
        "2 días de febrero de 2026 no se importaron porque el mes está cerrado. Para importarlos, la administradora "
        "debe reabrir el mes en Informes.")


# ---------------------------------------------------------------------------------------------------------------------
# Cerrar, ver y reabrir el mes (API de la administradora)
# ---------------------------------------------------------------------------------------------------------------------
def test_cerrar_guarda_los_totales_y_queda_en_la_bitacora(febrero, admin, sql):
    informe = admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 2}).json()
    c = febrero.cierre
    assert (c["anio"], c["mes"], c["nombre"], c["desde"], c["hasta"]) == (2026, 2, "Febrero de 2026", "2026-02-01",
                                                                        "2026-02-28")
    assert c["observaciones"] == "Entregado al contador" and c["cerrado_por_nombre"] == "Administradora"
    assert c["totales"] == {**informe["totales"], "movimientos": 4}
    assert (c["totales"]["ventas"], c["totales"]["gastos"], c["totales"]["creditos"]) == (24000, 30000, 8000)
    fila = sql("SELECT totales, observaciones, cerrado_por FROM meses_cerrados")[0]
    assert json.loads(fila["totales"]) == c["totales"] and fila["cerrado_por"]
    nota = sql("SELECT accion, entidad, entidad_id, detalle FROM bitacora WHERE accion = 'cerrar_mes'")
    assert nota == [{"accion": "cerrar_mes", "entidad": "mes", "entidad_id": 202602,
                     "detalle": "Febrero de 2026. Entregado al contador"}]
    # el informe y la caja de esos dias dicen que el mes esta cerrado
    assert informe["mes_cerrado"]["mensaje"] == FRASE
    assert admin.get(f"/api/caja/{FEB}").json()["mes_cerrado"]["mensaje"] == FRASE
    assert admin.get(f"/api/caja/{MARZO}").json()["mes_cerrado"] is None
    assert admin.get("/api/informes/mensual", params={"anio": 2026, "mes": 3}).json()["mes_cerrado"] is None


def test_listar_meses_cerrados(febrero, admin, cajero, permisos):
    (m,) = admin.get("/api/meses-cerrados").json()
    assert (m["anio"], m["mes"], m["nombre"], m["cerrado_en"], m["mensaje"]) == (
        2026, 2, "Febrero de 2026", "2026-03-03 10:00:00", FRASE)
    assert m["totales"]["ventas"] == 24000 and m["observaciones"] == "Entregado al contador"
    # el cajero ve que meses estan cerrados; los totales y notas, solo si puede ver los informes
    assert cajero.get("/api/meses-cerrados").json()[0]["totales"]["ventas"] == 24000
    permisos(informes=False)
    (m,) = cajero.get("/api/meses-cerrados").json()
    assert m["mensaje"] == FRASE and "totales" not in m and "observaciones" not in m


def test_cerrar_dos_veces_no_cambia_nada(febrero, admin, sql):
    r = admin.post("/api/meses/2026/2/cerrar", json={"observaciones": "otra vez"})
    assert r.status_code == 200 and r.json()["cerrado_en"] == "2026-03-03 10:00:00"
    assert r.json()["observaciones"] == "Entregado al contador"
    assert len(sql("SELECT id FROM bitacora WHERE accion = 'cerrar_mes'")) == 1


def test_reabrir_pide_motivo_y_queda_en_la_bitacora(febrero, admin, venta, sql):
    for sin_motivo in ({}, {"motivo": ""}, {"motivo": "   "}):
        r = admin.post("/api/meses/2026/2/reabrir", json=sin_motivo)
        assert r.status_code == 400 and "motivo" in r.json()["detail"], sin_motivo
    assert sql("SELECT anio FROM meses_cerrados") == [{"anio": 2026}]

    r = admin.post("/api/meses/2026/2/reabrir", json={"motivo": "Faltó una factura de papelería"})
    assert r.status_code == 200, r.text
    assert r.json() == {"anio": 2026, "mes": 2, "nombre": "Febrero de 2026", "cerrado": False, "reabierto": True}
    assert sql("SELECT anio FROM meses_cerrados") == []
    nota = sql("SELECT entidad, entidad_id, detalle FROM bitacora WHERE accion = 'reabrir_mes'")
    assert nota == [{"entidad": "mes", "entidad_id": 202602,
                     "detalle": "Febrero de 2026. Motivo: Faltó una factura de papelería"}]
    # ya se puede corregir
    assert venta(admin, guia="F9", fecha="2026-02-20").status_code == 200
    # reabrir un mes abierto no hace nada
    r = admin.post("/api/meses/2026/2/reabrir", json={"motivo": "otra vez"})
    assert r.status_code == 200 and r.json()["reabierto"] is False
    assert len(sql("SELECT id FROM bitacora WHERE accion = 'reabrir_mes'")) == 1


def test_solo_se_cierra_un_mes_que_ya_termino(admin):
    hoy = date.today()
    r = admin.post(f"/api/meses/{hoy.year}/{hoy.month}/cerrar", json={})
    assert r.status_code == 400 and "ya terminó" in r.json()["detail"]
    if hoy.year < 2099:
        assert admin.post(f"/api/meses/{hoy.year + 1}/1/cerrar").status_code == 400
    for anio, mes in ((1999, 5), (2026, 13), (2026, 0)):
        assert admin.post(f"/api/meses/{anio}/{mes}/cerrar").status_code == 422


def test_cerrar_y_reabrir_solo_la_administradora(app, febrero, cajero):
    assert cajero.post("/api/meses/2026/1/cerrar", json={}).status_code == 403
    assert cajero.post("/api/meses/2026/2/reabrir", json={"motivo": "x"}).status_code == 403
    anonimo = TestClient(app)
    assert anonimo.post("/api/meses/2026/1/cerrar", json={}).status_code == 401
    assert anonimo.get("/api/meses-cerrados").status_code == 401


def test_observaciones_y_motivo_muy_largos(febrero, admin):
    assert admin.post("/api/meses/2026/1/cerrar", json={"observaciones": "x" * 501}).status_code == 400
    assert admin.post("/api/meses/2026/2/reabrir", json={"motivo": "x" * 501}).status_code == 400


# ---------------------------------------------------------------------------------------------------------------------
# Cuerpo de los 409 y 423 (contrato con Interaccion: `detail` siempre es la frase; los datos van aparte)
# ---------------------------------------------------------------------------------------------------------------------
def test_cuerpo_del_423_del_dia_cerrado_y_del_409(admin, cajero, venta):
    # La fecha va con el dia de la semana y sin el año si es el de hoy (texto_dia): no depende del año en que corra
    dia = texto_dia("2026-03-10", hoy_local())
    primera = venta(admin, guia="G1").json()
    r = venta(admin, guia="G1")
    assert r.status_code == 409
    frase = f"La guía G1 ya se registró el {dia} por {pesos(12000)}."
    assert r.json() == {"detail": frase, "mensaje": frase,
                        "guia": "G1", "fecha": "2026-03-10", "movimiento_id": primera["id"], "valor": 12000}
    assert cajero.post("/api/caja/2026-03-10/cerrar", json={"conteo": {}, "entrega": 0}).status_code == 200
    r = venta(cajero, guia="G2")
    assert r.status_code == 423
    frase = f"La caja del {dia} ya está cerrada. Pida a la administradora que la reabra."
    assert r.json() == {"detail": frase, "mensaje": frase, "cerrado": "dia", "fecha": "2026-03-10"}
