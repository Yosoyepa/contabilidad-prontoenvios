"""Revisión de Importar: lo que se encontró al repetir las pruebas del análisis contra el código corregido.

- Un cierre de caja importado que la persona reabrió o volvió a hacer en el programa es trabajo suyo: el día queda
  protegido al reemplazar, y ni «Deshacer» ni «Reemplazar» lo borran (antes se borraba y la entrega del cierre quedaba
  suelta, sin su cierre).
- «Deshacer» no se ofrece si tendría que cambiar un pago de Cartera de un mes cerrado (antes se ofrecía y el servidor
  respondía 423 al confirmar).
- Un crédito cuyo pago ya estaba en el programa como venta (importada antes, desde otro archivo) se avisa y se lleva a
  «Depurar la cartera»: el resultado no puede depender del orden en que se importan los archivos sin decirlo.
- La pantalla nombra todos los motivos por los que un día no se importó.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import db
from app.importers import commit, deshacer, preview
from app.importers.runner import detalle
from app.services import caja, cartera, periodos
from app.services import movimientos as mv
from test_importers import _movs, dia_simple, escribir_xlsx

RAIZ = Path(__file__).resolve().parents[1]
JS = RAIZ / "app" / "static" / "js" / "importar.js"
PLANTILLA = RAIZ / "app" / "templates" / "importar.html"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _cierre(conn, fecha: str) -> dict | None:
    r = conn.execute("SELECT * FROM cierres WHERE fecha = ?", (fecha,)).fetchone()
    return dict(r) if r else None


# ---------------------------------------------------------------------------------------------------------------------
# Cierre de caja rehecho en el programa
# ---------------------------------------------------------------------------------------------------------------------
def test_deshacer_conserva_el_cierre_que_se_hizo_de_nuevo_en_el_programa(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": dia_simple([(6110847100001, None, 50000, None, None)])})
    r = commit(conn, ruta)
    assert _cierre(conn, "2024-10-05")["importacion_id"] == r["importacion_id"]
    with conn:
        caja.reabrir(conn, "2024-10-05", None, "Se contó mal")
        caja.cerrar(conn, "2024-10-05", {"50000": 1}, entrega=40000)
    entrega = conn.execute("SELECT id FROM movimientos WHERE fecha = '2024-10-05' AND origen = 'cierre' "
                           "AND anulado = 0").fetchone()[0]

    d = detalle(conn, r["importacion_id"])
    assert (d["cierres"], d["cierres_conservados"], d["puede_deshacer"]) == (0, 1, True)

    res = deshacer(conn, r["importacion_id"])
    assert (res["movimientos"], res["cierres"], res["cierres_conservados"]) == (1, 0, 1)
    assert any("05-10-2024" in a and "se conserva" in a for a in res["advertencias"])
    # el cierre hecho a mano sigue, ya como del programa, con su entrega
    ci = _cierre(conn, "2024-10-05")
    assert (ci["cerrado"], ci["importacion_id"], ci["efectivo_contado"], ci["entrega_cierre"]) == (1, None, 50000, 40000)
    assert conn.execute("SELECT anulado FROM movimientos WHERE id = ?", (entrega,)).fetchone()[0] == 0


def test_deshacer_quita_el_cierre_importado_que_nadie_toco(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": dia_simple([(6110847100002, None, 50000, None, None)])})
    r = commit(conn, ruta)
    assert detalle(conn, r["importacion_id"])["cierres"] == 1
    res = deshacer(conn, r["importacion_id"])
    assert (res["cierres"], res["cierres_conservados"]) == (1, 0)
    assert _cierre(conn, "2024-10-05") is None


def _dos_versiones(tmp_path):
    v1 = escribir_xlsx(tmp_path / "caja_v1.xlsx", {"05-10-2024": dia_simple([(6110847200001, None, 10000, None, None)])})
    v2 = escribir_xlsx(tmp_path / "caja_v2.xlsx", {"05-10-2024": dia_simple([(6110847200001, None, 10000, None, None),
                                                                           (6110847200002, None, 2000, None, None)])})
    return v1, v2


def test_caja_reabierta_en_el_programa_protege_el_dia_al_reemplazar(conn, tmp_path):
    v1, v2 = _dos_versiones(tmp_path)
    commit(conn, v1)
    with conn:
        caja.reabrir(conn, "2024-10-05", None, "Falta un gasto")
    d = preview(conn, v2, {"modo_duplicados": "reemplazar"})["dias"][0]
    assert (d["estado"], d["importar"], d["protegido"]) == ("diferente", False, True)
    assert "la caja reabierta" in d["trabajo"]
    r = commit(conn, v2, {"modo_duplicados": "reemplazar"})
    assert (r["dias_reemplazados"], r["omitidos"]["protegidos"]) == (0, 1)
    ci = _cierre(conn, "2024-10-05")
    assert (ci["cerrado"], ci["importacion_id"]) == (0, 1)


def test_cierre_rehecho_se_conserva_si_se_reemplaza_el_dia_a_mano(conn, tmp_path):
    v1, v2 = _dos_versiones(tmp_path)
    commit(conn, v1)
    with conn:
        caja.reabrir(conn, "2024-10-05", None, "Recontar")
        caja.cerrar(conn, "2024-10-05", {"10000": 1})
    d = preview(conn, v2, {"modo_duplicados": "reemplazar"})["dias"][0]
    assert d["protegido"] and "el cierre de caja hecho de nuevo" in d["trabajo"]
    r = commit(conn, v2, {"modo_duplicados": "reemplazar", "incluir": ["caja_diaria|05-10-2024"]})
    assert (r["dias_reemplazados"], r["cierres"], r["movimientos"]) == (1, 0, 2)
    ci = _cierre(conn, "2024-10-05")
    assert (ci["cerrado"], ci["importacion_id"], ci["efectivo_contado"]) == (1, None, 10000)
    assert any("05-10-2024" in a and "se conserva" in a for a in r["advertencias"])


def test_cierre_rehecho_y_reabierto_otra_vez_sigue_siendo_trabajo_de_la_persona(conn, tmp_path):
    """IM-P5: al volver a cerrar un día importado, Caja deja el cierre como del programa (sin importacion_id). Importar
    lo sigue reconociendo en los días que trajo esa importación, también si después se reabrió otra vez."""
    v1, v2 = _dos_versiones(tmp_path)
    r = commit(conn, v1)
    with conn:
        caja.reabrir(conn, "2024-10-05", None, "Recontar")
        caja.cerrar(conn, "2024-10-05", {"10000": 1})
    assert _cierre(conn, "2024-10-05")["importacion_id"] is None
    with conn:
        caja.reabrir(conn, "2024-10-05", None, "Falta un gasto")
    d = preview(conn, v2, {"modo_duplicados": "reemplazar"})["dias"][0]
    assert d["protegido"] and "la caja reabierta" in d["trabajo"]
    assert detalle(conn, r["importacion_id"])["cierres_conservados"] == 1
    res = deshacer(conn, r["importacion_id"])
    assert (res["cierres"], res["cierres_conservados"]) == (0, 1)
    assert (_cierre(conn, "2024-10-05")["cerrado"], _cierre(conn, "2024-10-05")["efectivo_contado"]) == (0, 10000)


def test_el_cierre_que_ya_estaba_antes_de_importar_no_lo_trajo_la_importacion(conn, tmp_path):
    """La caja cerrada en el programa antes de importar ese día (que se incluyó a mano) no la trajo la importación ni se
    volvió a hacer después: no protege el día al reemplazar ni sale como «Cierres rehechos en Caja» al deshacer."""
    v1, v2 = _dos_versiones(tmp_path)
    with conn:
        caja.cerrar(conn, "2024-10-05", {"10000": 1})
        conn.execute("UPDATE cierres SET cerrado_en = '2024-10-05 18:00:00' WHERE fecha = '2024-10-05'")
    r = commit(conn, v1, {"incluir": ["caja_diaria|05-10-2024"]})
    assert r["cierres"] == 0
    d = preview(conn, v2, {"modo_duplicados": "reemplazar"})["dias"][0]
    assert (d["estado"], d["protegido"], d["trabajo"]) == ("diferente", False, [])
    assert detalle(conn, r["importacion_id"])["cierres_conservados"] == 0
    res = deshacer(conn, r["importacion_id"])
    assert res["cierres_conservados"] == 0 and not any("se conserva" in a for a in res["advertencias"])
    assert _cierre(conn, "2024-10-05")["cerrado"] == 1


def test_movimiento_cambiado_de_dia_protege_el_dia_y_no_se_duplica(conn, tmp_path):
    v1 = escribir_xlsx(tmp_path / "caja_v1.xlsx", {"05-10-2024": dia_simple(
        [(6110847600001, None, 10000, None, None)], [("tinto", 1000, None)])})
    v2 = escribir_xlsx(tmp_path / "caja_v2.xlsx", {"05-10-2024": dia_simple(
        [(6110847600001, None, 10000, None, None)], [("tinto", 1000, None), ("aseo", 5000, None)])})
    commit(conn, v1)
    tinto = next(m for m in _movs(conn) if m["valor"] == 1000)
    with conn:
        mv.actualizar(conn, tinto["id"], {"fecha": "2024-10-04"})
    d = preview(conn, v2, {"modo_duplicados": "reemplazar"})["dias"][0]
    assert d["protegido"] and "1 movimiento cambiado de día" in d["trabajo"]
    assert commit(conn, v2, {"modo_duplicados": "reemplazar"})["dias_reemplazados"] == 0
    # incluido a mano: el tinto se queda en su día nuevo y no entra otra vez el 05-10
    r = commit(conn, v2, {"modo_duplicados": "reemplazar", "incluir": ["caja_diaria|05-10-2024"]})
    assert (r["dias_reemplazados"], r["movidos_conservados"]) == (1, 1)
    assert sorted((m["fecha"], m["valor"]) for m in _movs(conn) if not m["anulado"]) == [
        ("2024-10-04", 1000), ("2024-10-05", 5000), ("2024-10-05", 10000)]


# ---------------------------------------------------------------------------------------------------------------------
# Deshacer y los meses cerrados de los pagos de Cartera
# ---------------------------------------------------------------------------------------------------------------------
def _credito_cobrado_en_noviembre(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"01-10-2024": dia_simple([(6110847300001, "ROSA DEBE", None, None, 12000)])})
    r = commit(conn, ruta)
    credito = next(m for m in _movs(conn) if m["es_credito"])
    with conn:
        pago = cartera.cobrar(conn, [credito["id"]], "2024-11-15", mv.cuentas_por_clave(conn)["efectivo"])
        periodos.cerrar_mes(conn, 2024, 11, None)
    return r["importacion_id"], pago


def test_deshacer_no_se_ofrece_si_cambiaria_un_pago_de_un_mes_cerrado(conn, tmp_path):
    imp, pago = _credito_cobrado_en_noviembre(conn, tmp_path)
    d = detalle(conn, imp)
    assert d["puede_deshacer"] is False
    assert d["meses_cerrados"] == ["Noviembre de 2024"]
    assert d["mes_cerrado"].startswith("Deshacerla anularía 1 pago registrado en Cartera el 15/11/2024. Noviembre "
                                       "de 2024 está cerrado")
    with pytest.raises(periodos.MesCerrado):
        deshacer(conn, imp)
    assert conn.execute("SELECT COUNT(*) FROM movimientos WHERE importacion_id = ?", (imp,)).fetchone()[0] == 1
    assert conn.execute("SELECT anulado FROM movimientos WHERE id = ?", (pago,)).fetchone()[0] == 0


def test_deshacer_por_la_web_responde_423_y_no_cambia_nada(admin, app, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"01-10-2024": dia_simple([(6110847300002, "ROSA DEBE", None, None, 12000)])})
    f = admin.post("/api/importar/subir", files={"archivo": (ruta.name, ruta.read_bytes(), XLSX)}).json()
    imp = admin.post("/api/importar/confirmar", json={"token": f["token"], "opciones": {}}).json()["importacion_id"]
    c = db.conectar(app.state.settings.db_path)
    try:
        credito = c.execute("SELECT id FROM movimientos WHERE es_credito = 1").fetchone()[0]
        with db.transaccion(c):
            cartera.cobrar(c, [credito], "2024-11-15", mv.cuentas_por_clave(c)["efectivo"])
            periodos.cerrar_mes(c, 2024, 11, None)
    finally:
        c.close()
    d = admin.get(f"/api/importaciones/{imp}").json()
    assert d["puede_deshacer"] is False and "15/11/2024" in d["mes_cerrado"]
    r = admin.post(f"/api/importaciones/{imp}/deshacer")
    assert r.status_code == 423, r.text
    assert admin.get(f"/api/importaciones/{imp}").json()["movimientos"] == 1


# ---------------------------------------------------------------------------------------------------------------------
# IMP-02: el pago importado antes que su crédito (otro archivo, otro orden)
# ---------------------------------------------------------------------------------------------------------------------
def test_credito_cuyo_pago_ya_estaba_importado_se_avisa_para_depurar(conn, tmp_path):
    credito = escribir_xlsx(tmp_path / "octubre_1.xlsx", {"01-10-2024": dia_simple([(6110847400001, "ROSA DEBE", None, None, 12000)])})
    pago = escribir_xlsx(tmp_path / "octubre_5.xlsx", {"05-10-2024": dia_simple([(6110847400001, None, 12000, None, None)])})
    commit(conn, pago)                      # primero el archivo más nuevo, como en «Importar la lista»
    r = commit(conn, credito)
    assert (r["n_creditos"], r["creditos_enlazados"], r["creditos_por_unir"]) == (1, 0, 1)
    aviso = next(a for a in r["advertencias"] if "Depurar la cartera" in a and "posterior" in a)
    assert aviso.startswith("1 crédito de este archivo tiene una venta posterior de la misma guía y el mismo valor")
    # «Depurar la cartera» lo propone marcado
    assert cartera.pagos_probables(conn)["n"] == 1


def test_credito_y_pago_en_el_mismo_archivo_no_piden_depurar(conn, tmp_path):
    libro = escribir_xlsx(tmp_path / "octubre.xlsx", {
        "01-10-2024": dia_simple([(6110847400002, "ROSA DEBE", None, None, 12000)]),
        "05-10-2024": dia_simple([(6110847400002, None, 12000, None, None)])})
    r = commit(conn, libro)
    assert (r["creditos_enlazados"], r["creditos_por_unir"]) == (1, 0)
    assert not any("Depurar la cartera" in a and "posterior" in a for a in r["advertencias"])


# ---------------------------------------------------------------------------------------------------------------------
# Pantalla: todos los motivos de los días que no se importaron y los contadores del resultado
# ---------------------------------------------------------------------------------------------------------------------
def test_la_pantalla_nombra_cada_motivo_de_dia_no_importado(conn, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": dia_simple([(6110847500001, None, 10000, None, None)])})
    claves = set(commit(conn, ruta)["omitidos"])
    js = JS.read_text(encoding="utf-8")
    bloque = re.search(r"const IMP_OMITIDOS = \{(.*?)\n\};", js, re.S).group(1)
    en_pantalla = set(re.findall(r"^\s*(\w+):", bloque, re.M))
    # «vacios» son hojas sin movimientos (plantillas sin llenar): no se nombran
    assert claves - {"vacios"} == en_pantalla


def test_el_resultado_conserva_sus_contadores():
    js = JS.read_text(encoding="utf-8")
    plantilla = PLANTILLA.read_text(encoding="utf-8")
    assert "textoAdemas()" in plantilla
    cuerpo = re.search(r"\n    textoAdemas\(\) \{(.*?)\n    \},", js, re.S).group(1)
    for campo in ("cierres", "dias_reemplazados", "creditos_enlazados", "duplicados_guia", "pagos_anulados"):
        assert f"'{campo}'" in cuerpo, campo
    assert "creditos_por_unir" in js
