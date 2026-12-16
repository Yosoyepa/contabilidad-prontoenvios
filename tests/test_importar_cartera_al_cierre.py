"""QA1-administradora-02 por la puerta de Importar (pedido PC-3 de la ronda 1; R2-13 de la ronda 2).

Deshacer una importación de un mes abierto quita sus créditos; si alguno estaba pendiente al cierre de un mes cerrado
posterior (o un pago suyo pagaba créditos de otros días), la cartera al cierre de ese mes cambiaba sin aviso. Ahora la
vista previa lo dice y «Deshacer» responde 423 (periodos.CierrePosterior) sin tocar nada. Lo que no toca la cartera de
un mes cerrado se deshace como siempre.

Importar (R2-13): un día de un mes abierto que trae créditos sin pagar al cierre de un mes cerrado posterior, o el pago
de un crédito que el programa tenía sin pagar a ese cierre, también la cambiaría. La revisión lo pone aparte
(`cartera_cerrada`, con la frase de periodos y su aviso) y al importar se omite; el resto se importa. Reemplazar un día
sigue la misma regla. Si aun así algo cambiara la cartera de un mes cerrado, nada se guarda (423).
"""
from __future__ import annotations

import pytest

from app import db
from app.importers import runner
from app.services import informes, periodos, terceros
from app.services import movimientos as mv
from test_importers import dia_simple, escribir_xlsx

FRASE = ("Noviembre de 2025 está cerrado y su cartera al cierre cambiaría. {para}, la administradora debe reabrir el "
         "mes en Informes.")


def _importacion(conn, fecha, cobrado=None) -> int:
    with db.transaccion(conn):
        imp = conn.execute("INSERT INTO importaciones(archivo, sha256, plantilla) VALUES ('libro.xlsx', 'x', "
                           "'mensual')").lastrowid
        c = mv.crear(conn, fecha=fecha, tipo="ingreso", valor=8000, es_credito=True, importacion_id=imp,
                     origen="importacion", tercero_id=terceros.obtener_o_crear(conn, "Cliente de prueba"))
        if cobrado:
            conn.execute("UPDATE movimientos SET cobrado_en = ? WHERE id = ?", (cobrado, c))
    return imp


def _cerrar_noviembre(conn) -> None:
    with db.transaccion(conn):
        conn.execute("INSERT INTO meses_cerrados(anio, mes) VALUES (2025, 11)")


def test_no_se_deshace_si_cambia_la_cartera_de_un_mes_cerrado_despues(conn):
    imp = _importacion(conn, "2025-10-01")                  # pendiente al 30 de noviembre
    _cerrar_noviembre(conn)
    d = runner.detalle(conn, imp)
    assert d["puede_deshacer"] is False and d["meses_cerrados"] == ["Noviembre de 2025"]
    assert d["mes_cerrado"] == FRASE.format(para="Para deshacerla")
    with pytest.raises(periodos.CierrePosterior) as e:
        runner.deshacer(conn, imp)
    assert str(e.value) == FRASE.format(para="Para deshacer esta importación")
    assert conn.execute("SELECT COUNT(*) FROM movimientos WHERE importacion_id = ?", (imp,)).fetchone()[0] == 1


def test_lo_que_no_toca_un_mes_cerrado_se_deshace(conn):
    pagado = _importacion(conn, "2025-10-01", cobrado="2025-10-20")    # ya pagado al cierre de noviembre
    despues = _importacion(conn, "2025-12-01")                          # después del mes cerrado
    _cerrar_noviembre(conn)
    for imp in (pagado, despues):
        assert runner.detalle(conn, imp)["puede_deshacer"] is True
        assert runner.deshacer(conn, imp)["movimientos"] == 1


# ---------------------------------------------------------------------------------------------------------------------
# Importar días antes de un mes cerrado (R2-13)
# ---------------------------------------------------------------------------------------------------------------------
def _libro(ruta, dias: dict[str, list]):
    """Libro de caja: {"01-10-2025": [(guia, orden, efectivo, nequi, credito), ...]}."""
    return escribir_xlsx(ruta, {hoja: dia_simple(ventas) for hoja, ventas in dias.items()})


def _cartera_noviembre(conn) -> tuple[int, int]:
    c = informes.cartera_al(conn, "2025-11-30")
    return c["creditos"], c["valor"]


def _dias(pv) -> dict:
    return {d["fecha"]: d for d in pv["dias"]}


def _fechas(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT fecha FROM movimientos ORDER BY fecha")]


def _credito_del_programa(conn, guia: str, fecha: str = "2025-10-01", valor: int = 12000) -> int:
    with db.transaccion(conn):
        return mv.crear(conn, fecha=fecha, tipo="ingreso", valor=valor, es_credito=True, guia=guia,
                        tercero_id=terceros.obtener_o_crear(conn, "Cliente de prueba"))


AVISO = ("1 día (01-10-2025) no se {verbo} porque noviembre de 2025 está cerrado y su cartera al cierre cambiaría. "
         "Para importarlo, la administradora debe reabrir el mes en Informes.")


def test_sin_meses_cerrados_todo_se_importa_como_antes(conn, tmp_path):
    ruta = _libro(tmp_path / "caja.xlsx", {
        "01-10-2025": [(6110849100001, "CLIENTE UNO", None, None, 8000), (6110849100002, None, 10000, None, None)],
        "02-10-2025": [(6110849100003, None, 7000, None, None)],
    })
    pv = runner.preview(conn, ruta)
    assert [(d["importar"], d["cartera_cerrada"]) for d in pv["dias"]] == [(True, None), (True, None)]
    assert (pv["totales"]["dias"], pv["totales"]["dias_cartera_cerrada"], pv["aviso_cartera_cerrada"]) == (2, 0, None)
    r = runner.commit(conn, ruta)
    assert (r["dias_importados"], r["movimientos"], r["omitidos"]["cartera_cerrada"]) == (2, 3, 0)


def test_un_dia_con_creditos_antes_de_un_mes_cerrado_se_omite_y_el_resto_se_importa(conn, tmp_path):
    ruta = _libro(tmp_path / "caja.xlsx", {
        "01-10-2025": [(6110849100011, "CLIENTE UNO", None, None, 8000), (6110849100012, None, 10000, None, None)],
        "02-10-2025": [(6110849100013, None, 7000, None, None)],                # sin créditos ni pagos
        "03-12-2025": [(6110849100014, "CLIENTE DOS", None, None, 5000)],       # crédito después del mes cerrado
    })
    _cerrar_noviembre(conn)
    pv = runner.preview(conn, ruta)
    dias = _dias(pv)
    assert [dias[f]["importar"] for f in ("2025-10-01", "2025-10-02", "2025-12-03")] == [False, True, True]
    assert dias["2025-10-01"]["cartera_cerrada"] == {
        "meses": ["Noviembre de 2025"],
        "causas": ["Trae 1 crédito que estaría sin pagar al cierre de noviembre de 2025."],
        "frase": FRASE.format(para="Para importar este día"),
    }
    assert dias["2025-10-02"]["cartera_cerrada"] is None and dias["2025-12-03"]["cartera_cerrada"] is None
    assert dias["2025-10-01"]["mes_cerrado"] is False
    tot = pv["totales"]
    assert (tot["dias"], tot["movimientos"], tot["creditos"], tot["dias_cartera_cerrada"]) == (2, 2, 5000, 1)
    assert pv["aviso_cartera_cerrada"] == AVISO.format(verbo="importará")
    assert pv["advertencias"][0] == pv["aviso_cartera_cerrada"]

    antes = _cartera_noviembre(conn)
    r = runner.commit(conn, ruta)
    assert (r["dias_importados"], r["movimientos"], r["omitidos"]["cartera_cerrada"], r["dias_omitidos"]) == (2, 2, 1, 1)
    assert AVISO.format(verbo="importó") in r["advertencias"]
    assert _fechas(conn) == ["2025-10-02", "2025-12-03"]
    assert _cartera_noviembre(conn) == antes == (0, 0)


def test_el_aviso_del_mes_cerrado_sigue_primero(conn, tmp_path):
    ruta = _libro(tmp_path / "caja.xlsx", {
        "01-10-2025": [(6110849100021, "CLIENTE UNO", None, None, 8000)],
        "05-11-2025": [(6110849100022, None, 7000, None, None)],                # del mes cerrado
    })
    _cerrar_noviembre(conn)
    pv = runner.preview(conn, ruta)
    assert pv["advertencias"][:2] == [pv["aviso_mes_cerrado"], pv["aviso_cartera_cerrada"]]
    assert [(d["mes_cerrado"], bool(d["cartera_cerrada"])) for d in pv["dias"]] == [(False, True), (True, False)]


def test_el_pago_de_un_credito_que_estaba_sin_pagar_al_cierre_se_omite(conn, tmp_path):
    credito = _credito_del_programa(conn, "6110849200001")
    _cerrar_noviembre(conn)
    ruta = _libro(tmp_path / "caja.xlsx", {
        "20-10-2025": [(6110849200001, "pago credito CLIENTE", 12000, None, None),
                       (6110849200002, None, 5000, None, None)],
        "21-10-2025": [(6110849200003, None, 7000, None, None)],
    })
    pv = runner.preview(conn, ruta)
    dias = _dias(pv)
    assert (dias["2025-10-20"]["importar"], dias["2025-10-21"]["importar"]) == (False, True)
    assert dias["2025-10-20"]["cartera_cerrada"]["causas"] == [
        "Trae el pago de 1 crédito que estaba sin pagar al cierre de noviembre de 2025."]
    antes = _cartera_noviembre(conn)
    r = runner.commit(conn, ruta)
    assert (r["dias_importados"], r["omitidos"]["cartera_cerrada"]) == (1, 1)
    assert conn.execute("SELECT cobrado_en FROM movimientos WHERE id = ?", (credito,)).fetchone()[0] is None
    assert _cartera_noviembre(conn) == antes == (1, 12000)


def test_una_venta_que_seria_el_pago_de_un_credito_del_programa_tambien_cuenta(conn, tmp_path):
    """IMP-02: una venta con la guía y el valor de un crédito anterior aún pendiente se importa como su pago."""
    _credito_del_programa(conn, "6110849200011")
    _cerrar_noviembre(conn)
    ruta = _libro(tmp_path / "caja.xlsx", {"20-10-2025": [(6110849200011, None, 12000, None, None)]})
    pv = runner.preview(conn, ruta)
    assert pv["dias"][0]["importar"] is False and pv["dias"][0]["cartera_cerrada"]
    assert runner.commit(conn, ruta)["omitidos"]["cartera_cerrada"] == 1


def test_el_pago_despues_del_mes_cerrado_de_un_credito_anterior_si_se_importa(conn, tmp_path):
    credito = _credito_del_programa(conn, "6110849200021")
    _cerrar_noviembre(conn)
    ruta = _libro(tmp_path / "caja.xlsx", {"05-12-2025": [(6110849200021, "pago credito CLIENTE", 12000, None, None)]})
    pv = runner.preview(conn, ruta)
    assert (pv["dias"][0]["importar"], pv["dias"][0]["cartera_cerrada"]) == (True, None)
    r = runner.commit(conn, ruta)
    assert (r["dias_importados"], r["creditos_enlazados"]) == (1, 1)
    assert conn.execute("SELECT cobrado_en FROM movimientos WHERE id = ?", (credito,)).fetchone()[0] == "2025-12-05"
    assert _cartera_noviembre(conn) == (1, 12000)       # al 30 de noviembre seguía sin pagar: no cambia


def test_un_credito_pagado_en_el_mismo_archivo_antes_del_cierre_se_importa(conn, tmp_path):
    ruta = _libro(tmp_path / "caja.xlsx", {
        "01-10-2025": [(6110849300001, "CLIENTE UNO", None, None, 12000)],
        "20-10-2025": [(6110849300001, "pago credito CLIENTE UNO", 12000, None, None)],
    })
    _cerrar_noviembre(conn)
    pv = runner.preview(conn, ruta)
    assert [(d["importar"], d["cartera_cerrada"]) for d in pv["dias"]] == [(True, None), (True, None)]
    # sin el día del pago, el crédito quedaría sin pagar al cierre de noviembre
    sin_pago = runner.preview(conn, ruta, {"excluir": ["caja_diaria|20-10-2025"]})
    assert sin_pago["dias"][0]["importar"] is False and sin_pago["dias"][0]["cartera_cerrada"]
    r = runner.commit(conn, ruta)
    assert (r["dias_importados"], r["creditos_enlazados"], r["omitidos"]["cartera_cerrada"]) == (2, 1, 0)
    assert _cartera_noviembre(conn) == (0, 0)


def test_un_credito_que_se_paga_despues_del_cierre_se_omite_y_su_pago_entra(conn, tmp_path):
    ruta = _libro(tmp_path / "caja.xlsx", {
        "01-10-2025": [(6110849300011, "CLIENTE UNO", None, None, 12000)],
        "05-12-2025": [(6110849300011, "pago credito CLIENTE UNO", 12000, None, None)],
    })
    _cerrar_noviembre(conn)
    pv = runner.preview(conn, ruta)
    assert [(d["fecha"], d["importar"], bool(d["cartera_cerrada"])) for d in pv["dias"]] == [
        ("2025-10-01", False, True), ("2025-12-05", True, False)]
    r = runner.commit(conn, ruta)
    assert (r["dias_importados"], r["omitidos"]["cartera_cerrada"]) == (1, 1)
    assert _fechas(conn) == ["2025-12-05"] and _cartera_noviembre(conn) == (0, 0)


def test_varios_meses_cerrados_despues(conn, tmp_path):
    with db.transaccion(conn):
        conn.execute("INSERT INTO meses_cerrados(anio, mes) VALUES (2025, 11), (2025, 12)")
    ruta = _libro(tmp_path / "caja.xlsx", {"01-10-2025": [(6110849300021, "CLIENTE UNO", None, None, 8000)]})
    d = runner.preview(conn, ruta)["dias"][0]
    assert d["cartera_cerrada"] == {
        "meses": ["Noviembre de 2025", "Diciembre de 2025"],
        "causas": ["Trae 1 crédito que estaría sin pagar al cierre de noviembre y diciembre de 2025."],
        "frase": ("Noviembre y diciembre de 2025 están cerrados y la cartera al cierre de esos meses cambiaría. Para "
                  "importar este día, la administradora debe reabrir esos meses en Informes."),
    }


def test_reemplazar_un_dia_sigue_la_misma_regla(conn, tmp_path):
    v1 = _libro(tmp_path / "caja_v1.xlsx", {"01-10-2025": [(6110849400001, None, 10000, None, None)]})
    assert runner.commit(conn, v1)["dias_importados"] == 1
    _cerrar_noviembre(conn)
    v2 = _libro(tmp_path / "caja_v2.xlsx", {"01-10-2025": [(6110849400001, None, 10000, None, None),
                                                           (6110849400002, "CLIENTE UNO", None, None, 8000)]})
    opciones = {"modo_duplicados": "reemplazar"}
    d = runner.preview(conn, v2, opciones)["dias"][0]
    assert (d["estado"], d["importar"]) == ("diferente", False)
    assert d["cartera_cerrada"]["causas"] == [
        "Al reemplazarlo cambiarían los créditos sin pagar al cierre de noviembre de 2025."]
    r = runner.commit(conn, v2, opciones)
    assert (r["dias_reemplazados"], r["omitidos"]["cartera_cerrada"]) == (0, 1)
    assert conn.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0] == 1 and _cartera_noviembre(conn) == (0, 0)


def test_reemplazar_un_dia_que_conserva_sus_creditos_si_se_puede(conn, tmp_path):
    v1 = _libro(tmp_path / "caja_v1.xlsx", {"01-10-2025": [(6110849400011, "CLIENTE UNO", None, None, 8000)]})
    assert runner.commit(conn, v1)["dias_importados"] == 1
    _cerrar_noviembre(conn)
    v2 = _libro(tmp_path / "caja_v2.xlsx", {"01-10-2025": [(6110849400011, "CLIENTE UNO", None, None, 8000),
                                                           (6110849400012, None, 10000, None, None)]})
    opciones = {"modo_duplicados": "reemplazar"}
    d = runner.preview(conn, v2, opciones)["dias"][0]
    assert (d["estado"], d["importar"], d["cartera_cerrada"]) == ("diferente", True, None)
    r = runner.commit(conn, v2, opciones)
    assert (r["dias_reemplazados"], r["movimientos"], r["omitidos"]["cartera_cerrada"]) == (1, 2, 0)
    assert _cartera_noviembre(conn) == (1, 8000)


def test_reemplazar_un_dia_que_pierde_un_credito_pendiente_no_se_puede(conn, tmp_path):
    v1 = _libro(tmp_path / "caja_v1.xlsx", {"01-10-2025": [(6110849400021, "CLIENTE UNO", None, None, 8000),
                                                           (6110849400022, None, 10000, None, None)]})
    assert runner.commit(conn, v1)["dias_importados"] == 1
    _cerrar_noviembre(conn)
    v2 = _libro(tmp_path / "caja_v2.xlsx", {"01-10-2025": [(6110849400022, None, 10000, None, None)]})
    d = runner.preview(conn, v2, {"modo_duplicados": "reemplazar"})["dias"][0]
    assert d["importar"] is False and d["cartera_cerrada"]["meses"] == ["Noviembre de 2025"]
    assert runner.commit(conn, v2, {"modo_duplicados": "reemplazar"})["dias_reemplazados"] == 0
    assert _cartera_noviembre(conn) == (1, 8000)


def test_si_algo_cambiara_la_cartera_de_un_mes_cerrado_nada_se_guarda(conn, tmp_path, monkeypatch):
    """La red de seguridad de commit: compara la cartera al cierre de los meses cerrados antes y después."""
    ruta = _libro(tmp_path / "caja.xlsx", {"01-10-2025": [(6110849500001, "CLIENTE UNO", None, None, 8000)]})
    _cerrar_noviembre(conn)
    monkeypatch.setattr(runner, "_proteger_cartera_al_cierre", lambda *a, **k: None)
    with pytest.raises(periodos.CierrePosterior) as e:
        runner.commit(conn, ruta)
    assert str(e.value) == FRASE.format(para="Para importar este archivo")
    assert conn.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM importaciones").fetchone()[0] == 0


def test_la_vista_previa_y_el_resultado_por_la_api(admin, tmp_path, sql):
    ruta = _libro(tmp_path / "caja.xlsx", {
        "01-10-2025": [(6110849600001, "CLIENTE UNO", None, None, 8000)],
        "02-10-2025": [(6110849600002, None, 7000, None, None)],
    })
    sql("INSERT INTO meses_cerrados(anio, mes) VALUES (2025, 11)")
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    token = admin.post("/api/importar/subir", files={"archivo": (ruta.name, ruta.read_bytes(), xlsx)}).json()["token"]
    pv = admin.post("/api/importar/vista-previa", json={"token": token, "opciones": {}}).json()
    assert pv["aviso_cartera_cerrada"] == AVISO.format(verbo="importará")
    assert [bool(d["cartera_cerrada"]) for d in pv["dias"]] == [True, False]
    r = admin.post("/api/importar/confirmar", json={"token": token, "opciones": {}})
    assert r.status_code == 200, r.text
    assert (r.json()["dias_importados"], r.json()["omitidos"]["cartera_cerrada"]) == (1, 1)
