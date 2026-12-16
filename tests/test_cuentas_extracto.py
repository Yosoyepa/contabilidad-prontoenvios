"""Bancos y Nequi: extracto de una cuenta (REN-02, REN-04, CU1) y su Excel.

GET /api/cuentas/{id}/extracto?desde&hasta (los dos opcionales) -> {cuenta, desde, hasta, inicio, sin_partida,
antes_de_partida, n_antes_de_partida, saldo_inicial, saldo_final, entradas, salidas, n_entradas, n_salidas,
total_filas, omitidas, filas}. Los totales y los saldos se calculan sobre todo el rango; solo se mandan las ultimas
LIMITE_FILAS filas (omitidas dice cuantas quedaron por fuera, cuanto sumaron y el saldo despues de ellas).
GET /api/cuentas/{id}/extracto.xlsx: las mismas filas, con saldo al empezar y saldo al final.
"""
from __future__ import annotations

from datetime import date, timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.services import cuentas as cuentas_srv
from app.util import hoy_local

RANGO = {"desde": "2026-03-01", "hasta": "2026-03-31"}


def _mov(cliente, **campos):
    datos = {"fecha": "2026-03-10", "tipo": "ingreso", "valor": 10000, **campos}
    r = cliente.post("/api/movimientos", json=datos)
    assert r.status_code == 200, r.text
    return r.json()


def _partida(cliente, cuenta_id, fecha, valor):
    r = cliente.post("/api/cuentas/saldos-iniciales", json={"fecha": fecha, "saldos": [{"cuenta_id": cuenta_id,
                                                                                         "valor": valor}]})
    assert r.status_code == 200, r.text


def _extracto(cliente, cuenta_id, **params):
    r = cliente.get(f"/api/cuentas/{cuenta_id}/extracto", params=params)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def banco(admin, cuentas):
    """Banco con partida de 1.000.000 el 1 de marzo, una venta y un gasto de febrero (no cuentan), y en marzo: una
    consignacion desde el efectivo, un GMF y una venta con guia."""
    b = cuentas["banco"]
    _mov(admin, cuenta_id=b, fecha="2026-02-20", valor=60000, guia="111111111111")
    _mov(admin, cuenta_id=b, fecha="2026-02-21", tipo="egreso", valor=5000, descripcion="Papeleria")
    _partida(admin, b, "2026-03-01", 1_000_000)
    _mov(admin, cuenta_id=cuentas["efectivo"], cuenta_destino_id=b, fecha="2026-03-02", tipo="transferencia",
         valor=200000, descripcion="Consignación")
    _mov(admin, cuenta_id=b, fecha="2026-03-03", tipo="egreso", valor=800, descripcion="GMF 4x1000",
         categoria_id=next(c["id"] for c in admin.get("/api/catalogos").json()["categorias"]
                           if c["clave"] == "impuestos"))
    _mov(admin, cuenta_id=b, fecha="2026-03-04", valor=15000, guia="222222222222", tercero_nombre="Ana Ruiz")
    return b


def test_extracto_con_saldo_al_empezar_y_al_final(admin, banco):
    e = _extracto(admin, banco, **RANGO)
    assert e["cuenta"]["id"] == banco and e["sin_partida"] is False and e["antes_de_partida"] is False
    assert e["desde"] == "2026-03-01" and e["hasta"] == "2026-03-31" and e["inicio"] == "2026-03-01"
    assert e["saldo_inicial"] == 1_000_000 and e["saldo_final"] == 1_214_200
    assert (e["entradas"], e["salidas"], e["n_entradas"], e["n_salidas"]) == (215000, 800, 2, 1)
    assert e["total_filas"] == 3 and e["omitidas"] is None
    assert [f["saldo"] for f in e["filas"]] == [1_200_000, 1_199_200, 1_214_200]
    assert [f["efecto"] for f in e["filas"]] == [200000, -800, 15000]


def test_detalle_de_cada_renglon(admin, banco, cuentas):
    traslado, gmf, venta = _extracto(admin, banco, **RANGO)["filas"]
    assert traslado["etiqueta"] == "Traslado" and traslado["detalle"] == "Desde Efectivo (caja) · Consignación"
    assert gmf["etiqueta"] == "Gasto" and gmf["detalle"] == "GMF 4x1000"
    assert venta["etiqueta"] == "Venta" and venta["detalle"] == "Guía 222222222222 · Ana Ruiz"
    # del otro lado, el mismo traslado sale hacia el banco
    efectivo = _extracto(admin, cuentas["efectivo"], **RANGO)["filas"][0]
    assert efectivo["detalle"] == "Hacia Banco Caja Social · Consignación" and efectivo["efecto"] == -200000


def test_solo_las_columnas_que_usa_la_pantalla(admin, banco):
    fila = _extracto(admin, banco, **RANGO)["filas"][0]
    for clave in ("id", "fecha", "tipo", "valor", "efecto", "saldo", "etiqueta", "detalle", "categoria",
                  "categoria_clave", "cuenta_id", "cuenta_destino_id", "n_adjuntos", "guia", "tercero", "descripcion"):
        assert clave in fila, clave
    for sobra in ("creado_en", "creado_por", "modificado_en", "token_envio", "pagado_con_id", "saldado_lote"):
        assert sobra not in fila, sobra


def test_antes_de_la_partida_no_cuenta(admin, banco):
    """CU1: lo anterior al saldo inicial no se muestra ni suma; el saldo al empezar es el saldo inicial."""
    e = _extracto(admin, banco, desde="2026-02-01", hasta="2026-03-31")
    assert e["antes_de_partida"] is True and e["n_antes_de_partida"] == 2
    assert e["inicio"] == "2026-03-01" and e["saldo_inicial"] == 1_000_000
    assert e["total_filas"] == 3 and e["saldo_final"] == 1_214_200
    # todo el rango antes de la partida: no hay saldo que mostrar
    e = _extracto(admin, banco, desde="2026-02-01", hasta="2026-02-27")
    assert e["filas"] == [] and e["saldo_inicial"] is None and e["saldo_final"] is None
    assert e["antes_de_partida"] is True and e["n_antes_de_partida"] == 2


def test_cuenta_sin_partida(admin, cuentas):
    _mov(admin, cuenta_id=cuentas["nequi1"], fecha="2026-02-01", valor=1000)
    _mov(admin, cuenta_id=cuentas["nequi1"], fecha="2026-03-05", valor=2000)
    e = _extracto(admin, cuentas["nequi1"], **RANGO)
    assert e["sin_partida"] is True and e["antes_de_partida"] is False
    assert e["saldo_inicial"] == 1000 and e["saldo_final"] == 3000 and e["total_filas"] == 1


def test_sin_fechas_va_de_la_partida_a_hoy(admin, banco, cuentas):
    e = _extracto(admin, banco)
    assert e["desde"] == "2026-03-01" and e["hasta"] == hoy_local() and e["total_filas"] == 3
    # primera_fecha: desde dónde va «Todo» en la pantalla, también si se pidió otro rango
    assert e["primera_fecha"] == "2026-03-01"
    assert _extracto(admin, banco, **RANGO)["primera_fecha"] == "2026-03-01"
    # sin partida: desde el primer movimiento
    _mov(admin, cuenta_id=cuentas["nequi2"], fecha="2025-11-03", valor=500)
    assert _extracto(admin, cuentas["nequi2"])["desde"] == "2025-11-03"
    assert _extracto(admin, cuentas["nequi2"], desde="2026-01-01")["primera_fecha"] == "2025-11-03"
    e = _extracto(admin, cuentas["nequi1"])                                 # sin nada: hoy
    assert e["desde"] == hoy_local() and e["primera_fecha"] is None


def test_todo_no_empieza_despues_de_hoy(admin, cuentas, sql):
    """QA1-administradora-04: con un saldo inicial que empieza mañana (la caja ajustada al cuadre de hoy), «Todo» y
    «Ver todo» armaban «Del 08/12 al 07/12» y salía un error rojo. primera_fecha, desde donde va «Todo», nunca pasa
    de hoy; el extracto de hoy dice que lo de hoy queda antes del saldo inicial."""
    hoy = hoy_local()
    manana = (date.fromisoformat(hoy) + timedelta(days=1)).isoformat()
    caja = cuentas["efectivo"]
    _mov(admin, cuenta_id=caja, fecha=hoy, valor=5000)
    sql("INSERT INTO cierres(fecha, base_inicial, conteo, efectivo_contado, efectivo_esperado, diferencia, "
        "entrega_cierre, queda_en_caja, cerrado) VALUES (?, 0, '{}', 70000, 70000, 0, 0, 70000, 1)", (hoy,))
    r = admin.post(f"/api/cuentas/{caja}/ajustar-al-cuadre", json={"fecha": hoy})
    assert r.status_code == 200 and r.json()["fecha_saldo_inicial"] == manana, r.text
    e = _extracto(admin, caja)
    assert e["partida"] == manana and e["primera_fecha"] == hoy and (e["desde"], e["hasta"]) == (hoy, hoy)
    assert e["antes_de_partida"] is True and e["n_antes_de_partida"] == 1 and e["saldo_final"] == 70000
    assert _extracto(admin, caja, desde=hoy[:8] + "01", hasta=hoy)["primera_fecha"] == hoy
    # «Todo» pide desde primera_fecha hasta hoy: un rango que el servidor acepta
    assert _extracto(admin, caja, desde=e["primera_fecha"], hasta=hoy)["saldo_final"] == 70000


def test_extracto_largo_manda_solo_las_ultimas_filas(admin, cuentas, monkeypatch):
    """REN-02: los totales salen de todo el rango; las filas, solo las últimas; lo omitido va resumido."""
    n1 = cuentas["nequi1"]
    _partida(admin, n1, "2026-03-01", 100)
    for i, valor in enumerate([1000, 2000, 3000, 4000, 5000]):
        _mov(admin, cuenta_id=n1, fecha=f"2026-03-{10 + i:02d}", valor=valor)
    _mov(admin, cuenta_id=n1, fecha="2026-03-20", tipo="egreso", valor=700, descripcion="Comisión")
    monkeypatch.setattr(cuentas_srv, "LIMITE_FILAS", 2)
    e = _extracto(admin, n1, **RANGO)
    assert e["total_filas"] == 6 and len(e["filas"]) == 2
    assert e["entradas"] == 15000 and e["salidas"] == 700 and e["saldo_final"] == 14400
    assert e["omitidas"] == {"n": 4, "entradas": 10000, "salidas": 0, "saldo": 10100}
    assert [f["saldo"] for f in e["filas"]] == [15100, 14400]


def test_errores(admin, cuentas):
    r = admin.get("/api/cuentas/999999/extracto", params=RANGO)
    assert r.status_code == 404 and r.json()["detail"] == "La cuenta no existe."
    r = admin.get(f"/api/cuentas/{cuentas['banco']}/extracto", params={"desde": "2026-03-31", "hasta": "2026-03-01"})
    assert r.status_code == 400 and "anterior" in r.json()["detail"]
    r = admin.get(f"/api/cuentas/{cuentas['banco']}/extracto", params={"desde": "2026-02-30"})
    assert r.status_code == 400


def test_extracto_con_el_cajero(cajero, cuentas, permisos):
    assert cajero.get(f"/api/cuentas/{cuentas['banco']}/extracto", params=RANGO).status_code == 200
    assert cajero.get(f"/api/cuentas/{cuentas['banco']}/extracto.xlsx", params=RANGO).status_code == 200
    permisos(bancos=False)
    assert cajero.get(f"/api/cuentas/{cuentas['banco']}/extracto", params=RANGO).status_code == 403
    assert cajero.get(f"/api/cuentas/{cuentas['banco']}/extracto.xlsx", params=RANGO).status_code == 403


# ---------------------------------------------------------------------------------------------------------------------
# REN-04: Excel del extracto
# ---------------------------------------------------------------------------------------------------------------------
def _hoja(respuesta):
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "attachment" in respuesta.headers["content-disposition"]
    hoja = load_workbook(BytesIO(respuesta.content)).active
    filas = [[c.value for c in fila] for fila in hoja.iter_rows()]
    i = next(n for n, f in enumerate(filas) if f and f[0] == "FECHA")
    return filas[:i], filas[i], filas[i + 1:]


def test_excel_con_las_mismas_filas_de_la_pantalla(admin, banco):
    e = _extracto(admin, banco, desde="2026-02-01", hasta="2026-03-31")
    arriba, encabezado, filas = _hoja(admin.get(f"/api/cuentas/{banco}/extracto.xlsx",
                                                params={"desde": "2026-02-01", "hasta": "2026-03-31"}))
    assert encabezado == ["FECHA", "DETALLE", "ENTRADA", "SALIDA", "SALDO"]
    textos = " ".join(str(x) for f in arriba for x in f if x)
    assert "Banco Caja Social" in textos and "no cuentan para el saldo" in textos
    assert filas[0][1].startswith("Saldo") and filas[0][4] == 1_000_000
    cuerpo = filas[1:1 + e["total_filas"]]
    assert [f[4] for f in cuerpo] == [x["saldo"] for x in e["filas"]]
    assert [f[2] or 0 for f in cuerpo] == [max(x["efecto"], 0) for x in e["filas"]]
    assert [f[3] or 0 for f in cuerpo] == [max(-x["efecto"], 0) for x in e["filas"]]
    assert cuerpo[0][1] == "Traslado · Desde Efectivo (caja) · Consignación"
    final = filas[1 + e["total_filas"]]
    assert final[1].startswith("Saldo al final") and final[2:] == [215000, 800, 1_214_200]


def test_excel_trae_todas_las_filas_aunque_la_pantalla_recorte(admin, cuentas, monkeypatch):
    n1 = cuentas["nequi1"]
    _partida(admin, n1, "2026-03-01", 0)
    for dia in range(10, 15):
        _mov(admin, cuenta_id=n1, fecha=f"2026-03-{dia}", valor=1000)
    monkeypatch.setattr(cuentas_srv, "LIMITE_FILAS", 2)
    _, _, filas = _hoja(admin.get(f"/api/cuentas/{n1}/extracto.xlsx", params=RANGO))
    assert len([f for f in filas if isinstance(f[0], type(filas[1][0])) and f[2] == 1000]) == 5


def test_excel_de_una_cuenta_sin_partida_no_trae_saldo(admin, cuentas):
    _mov(admin, cuenta_id=cuentas["nequi2"], fecha="2026-03-05", valor=2000)
    arriba, encabezado, filas = _hoja(admin.get(f"/api/cuentas/{cuentas['nequi2']}/extracto.xlsx", params=RANGO))
    assert encabezado == ["FECHA", "DETALLE", "ENTRADA", "SALIDA"]
    assert "sin saldo inicial" in " ".join(str(x) for f in arriba for x in f if x).lower()
    assert filas[0][2] == 2000 and filas[-1][1] == "Total" and filas[-1][2] == 2000


def test_excel_no_repite_el_tipo_que_ya_dice_el_detalle(admin, cuentas):
    """La entrega del cierre de caja dice «Entrega de efectivo al cierre de caja»: no «Entrega · Entrega de …»."""
    caja = cuentas["efectivo"]
    propietaria = next(c["id"] for c in admin.get("/api/catalogos").json()["categorias"] if c["clave"] == "propietaria")
    _mov(admin, cuenta_id=caja, fecha="2026-03-05", tipo="egreso", valor=4000, categoria_id=propietaria,
         descripcion="Entrega de efectivo al cierre de caja")
    _mov(admin, cuenta_id=caja, fecha="2026-03-06", tipo="egreso", valor=900, categoria_id=propietaria,
         descripcion="Entregas de la semana")
    fila = _extracto(admin, caja, **RANGO)["filas"][0]
    assert fila["etiqueta"] == "Entrega" and fila["detalle"] == "Entrega de efectivo al cierre de caja"
    _, _, filas = _hoja(admin.get(f"/api/cuentas/{caja}/extracto.xlsx", params=RANGO))
    assert [f[1] for f in filas[:2]] == ["Entrega de efectivo al cierre de caja", "Entrega · Entregas de la semana"]


def test_excel_de_una_cuenta_que_no_existe(admin):
    assert admin.get("/api/cuentas/999999/extracto.xlsx").status_code == 404
