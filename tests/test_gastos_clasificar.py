"""Clasificar gastos (F09): grupos por descripción sin números, de mayor a menor; clasificar en lote con «Pagado a»
(proveedor o empleado, nunca cliente) y «Recordar para los próximos»; deshacer el último lote; meses cerrados; la
palabra suelta «pago» de última (SER-06); una regla nueva que se aplica a los gastos anteriores (Configuración →
Categorías) y el pendiente de los gastos del mes sin clasificar."""
from __future__ import annotations

import json

import pytest

from app.util import hoy_local

DIA = "2026-03-10"


@pytest.fixture
def cats(admin):
    return {c["clave"]: c["id"] for c in admin.get("/api/catalogos").json()["categorias"] if c.get("clave")}


@pytest.fixture
def gasto(admin, cuentas):
    """gasto(valor, descripcion, fecha=DIA) -> id del gasto en efectivo registrado por la administradora."""
    def _gasto(valor=1000, descripcion=None, fecha=DIA, **datos):
        r = admin.post("/api/movimientos", json={"fecha": fecha, "tipo": "egreso", "valor": valor,
                                                 "cuenta_id": cuentas["efectivo"], "descripcion": descripcion,
                                                 **datos})
        assert r.status_code == 200, r.text
        return r.json()["id"]
    return _gasto


@pytest.fixture
def categoria_de(sql):
    def _categoria_de(mid):
        return sql("SELECT categoria_id FROM movimientos WHERE id = ?", (mid,))[0]["categoria_id"]
    return _categoria_de


def _grupos(admin, **params):
    r = admin.get("/api/gastos/grupos", params={"desde": DIA, "hasta": DIA, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _clasificar(admin, ids, categoria_id, **datos):
    return admin.post("/api/gastos/clasificar", json={"ids": ids, "categoria_id": categoria_id, **datos})


# ---------------------------------------------------------------------------------------------------- grupos
def test_grupos_por_descripcion_sin_numeros_de_mayor_a_menor(admin, gasto):
    gasto(20000, "Pago a José 15/03")
    gasto(30000, "pago a jose")
    gasto(4000, "Compra de focos")
    gasto(6000, "compra de focos 2")
    gasto(2000, "tintos")                      # cafetería por una regla con criterio: ya está clasificado
    gasto(1000)                                # sin descripción

    d = _grupos(admin)
    assert [(g["clave"], g["n"], g["total"]) for g in d["grupos"]] == [
        ("pago a jose", 2, 50000), ("compra de focos", 2, 10000), ("", 1, 1000)]
    assert (d["n"], d["total"], d["n_grupos"]) == (5, 61000, 3)
    primero, ultimo = d["grupos"][0], d["grupos"][-1]
    assert primero["patron"] == "pago a jose" and primero["porcentaje"] == 82.0 and primero["acumulado"] == 82.0
    assert ultimo["texto"] == "Sin descripción" and ultimo["sin_descripcion"] and ultimo["patron"] == ""
    assert ultimo["acumulado"] == 100
    assert {f["valor"] for f in primero["filas"]} == {20000, 30000}
    assert _grupos(admin, categoria="todas")["n"] == 6


def test_el_nombre_del_grupo_no_parece_un_gasto_solo(admin, gasto):
    """«Comprobante 101», «Comprobante 102» y «Comprobante 103» son un grupo: se llama «Comprobante …» (con el número
    de uno solo parecía un único gasto de $ 18.000). Si alguno no trae número, el grupo lleva ese nombre; si todos
    dicen lo mismo, eso."""
    gasto(5000, "Comprobante 101")
    gasto(6000, "Comprobante 102")
    gasto(7000, "Comprobante 103")
    gasto(3000, "Pago a José 15/03")
    gasto(2000, "pago a jose")
    gasto(1000, "Recibo 77")
    gasto(1500, "Recibo 77")
    textos = {g["clave"]: g["texto"] for g in _grupos(admin, categoria="todas")["grupos"]}
    assert textos["comprobante"] == "Comprobante …"
    assert textos["pago a jose"] == "pago a jose"
    assert textos["recibo"] == "Recibo 77"


def test_el_comprobante_que_pone_la_importacion_no_se_recuerda(admin, gasto):
    """«Comprobante 101» lo escribe la importación cuando el Excel no trae detalle: no es una descripción. Una regla
    «comprobante» mandaría a esa categoría todos los gastos importados sin detalle, así que el grupo no ofrece
    recordarla (patron vacío: «Estos gastos no tienen una descripción que se pueda recordar»)."""
    gasto(5000, "Comprobante 101")
    gasto(6000, "Comprobante 102")
    gasto(3000, "Comprobante de luz 7")
    grupos = {g["clave"]: g for g in _grupos(admin, categoria="todas")["grupos"]}
    assert grupos["comprobante"]["patron"] == "" and grupos["comprobante"]["n"] == 2
    assert grupos["comprobante de luz"]["patron"] == "comprobante de luz"


def test_la_palabra_pago_va_de_ultima(admin, gasto, cats, categoria_de):
    """SER-06: «pago» solo decide cuando ninguna otra palabra coincide (y así no cuenta como clasificado)."""
    ids = [gasto(50000, "pago arriendo marzo"), gasto(12000, "pago de luz"), gasto(15000, "pago quincena Ana"),
           gasto(7000, "pago señora del aseo"), gasto(5000, "pago a Pedro")]
    assert [categoria_de(i) for i in ids] == [cats["arriendo"], cats["servicios_publicos"], cats["personal"],
                                             cats["aseo"], cats["personal"]]
    # «quincena» es una regla con criterio: ese pago a personal sí está clasificado
    assert [g["clave"] for g in _grupos(admin)["grupos"]] == ["pago a pedro"]


# ---------------------------------------------------------------------------------------------------- clasificar
def test_clasificar_con_pagado_a_y_recordar(admin, gasto, cats, sql, categoria_de):
    a, b = gasto(20000, "Pago a José 15/03"), gasto(30000, "pago a jose")
    r = _clasificar(admin, [a, b], cats["corresponsales"], tercero_nombre="José Pérez", tercero_tipo="empleado",
                    recordar=True, patron="Pago a José")
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["n"], d["total"], d["categoria"], d["regla_creada"]) == (2, 50000, "Corresponsales y mensajeros", True)
    filas = sql("""SELECT m.categoria_id, m.categoria_revisada, t.tipo FROM movimientos m
                   JOIN terceros t ON t.id = m.tercero_id WHERE m.id IN (?, ?)""", (a, b))
    assert {(f["categoria_id"], f["categoria_revisada"], f["tipo"]) for f in filas} == {
        (cats["corresponsales"], 1, "empleado")}
    assert sql("SELECT patron, prioridad FROM reglas WHERE id = ?", (d["regla_id"],)) == [
        {"patron": "pago a jose", "prioridad": 1}]
    # el próximo «pago a José» llega clasificado: la regla de la persona le gana a la palabra «pago»
    assert categoria_de(gasto(25000, "Pago a José 30/03")) == cats["corresponsales"]
    assert _grupos(admin)["n"] == 0
    lote = sql("SELECT id, entidad, detalle FROM bitacora WHERE accion = 'clasificar'")
    assert len(lote) == 1 and lote[0]["id"] == d["lote"] and lote[0]["entidad"] == "gastos"
    detalle = json.loads(lote[0]["detalle"])
    assert detalle["n"] == 2 and sorted(x[0] for x in detalle["antes"]) == sorted([a, b])
    assert {x[1] for x in detalle["antes"]} == {cats["personal"]}       # la categoría de antes, para deshacer
    assert sql("SELECT COUNT(*) AS n FROM bitacora WHERE accion = 'crear' AND entidad = 'regla'")[0]["n"] == 1


def test_deshacer_el_ultimo_lote(admin, gasto, cats, cuentas, sql, categoria_de):
    a, b = gasto(4000, "Compra de focos"), gasto(6000, "compra de focos 2")
    d = _clasificar(admin, [a, b], cats["aseo"], recordar=True, patron="compra de focos").json()
    # alguien cambió uno después: ese se deja como quedó
    r = admin.put(f"/api/movimientos/{b}", json={"fecha": DIA, "tipo": "egreso", "valor": 6000,
                                                 "cuenta_id": cuentas["efectivo"], "descripcion": "compra de focos 2",
                                                 "categoria_id": cats["papeleria"]})
    assert r.status_code == 200, r.text

    r = admin.post("/api/gastos/deshacer", json={"lote": d["lote"]})
    assert r.status_code == 200, r.text
    assert r.json() == {"restaurados": 1, "omitidos": 1, "regla_borrada": True}
    assert sql("SELECT categoria_id, categoria_revisada FROM movimientos WHERE id = ?", (a,)) == [
        {"categoria_id": cats["otros_gastos"], "categoria_revisada": 0}]
    assert categoria_de(b) == cats["papeleria"]
    assert not sql("SELECT id FROM reglas WHERE id = ?", (d["regla_id"],))
    assert sql("SELECT entidad_id FROM bitacora WHERE accion = 'deshacer_clasificacion'") == [{"entidad_id": d["lote"]}]

    r = admin.post("/api/gastos/deshacer", json={"lote": d["lote"]})
    assert r.status_code == 400 and "ya se deshizo" in r.json()["detail"]
    assert admin.post("/api/gastos/deshacer", json={"lote": 999999}).status_code == 400


def test_mes_cerrado_no_se_clasifica(admin, gasto, cats, sql, categoria_de):
    a = gasto(4000, "Compra de focos")
    sql("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 3)")
    d = _grupos(admin)
    assert d["n"] == 0 and d["cerrados"] == {"n": 1, "total": 4000, "meses": ["Marzo de 2026"]}
    r = _clasificar(admin, [a], cats["aseo"])
    assert r.status_code == 423 and "Marzo de 2026 está cerrado" in r.json()["detail"]
    assert categoria_de(a) == cats["otros_gastos"]
    assert not sql("SELECT id FROM bitacora WHERE accion = 'clasificar'")


def test_lo_que_no_se_clasifica_aqui(admin, cajero, gasto, cats, cuentas):
    a = gasto(4000, "Compra de focos")
    venta = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "ingreso", "valor": 9000,
                                                 "cuenta_id": cuentas["efectivo"]}).json()["id"]
    r = _clasificar(admin, [a, venta], cats["aseo"])
    assert r.status_code == 400 and "cambiaron" in r.json()["detail"]
    r = _clasificar(admin, [a], cats["envios"])
    assert r.status_code == 400 and "categoría de gastos" in r.json()["detail"]
    r = _clasificar(admin, [a], cats["aseo"], tercero_nombre="Ana Ruiz", tercero_tipo="cliente")
    assert r.status_code == 400 and "nunca como cliente" in r.json()["detail"]
    assert _clasificar(admin, [], cats["aseo"]).status_code == 400
    r = _clasificar(admin, [a], cats["aseo"], recordar=True, patron="pago")
    assert r.status_code == 400 and "ya lleva a «Pagos a personal»" in r.json()["detail"]
    r = _clasificar(admin, [a], cats["aseo"], recordar=True, patron="x")
    assert r.status_code == 400 and "al menos 3 letras" in r.json()["detail"]

    assert cajero.get("/api/gastos/grupos").status_code == 403
    assert _clasificar(cajero, [a], cats["aseo"]).status_code == 403
    assert cajero.post("/api/gastos/deshacer", json={"lote": 1}).status_code == 403
    assert cajero.get("/movimientos/clasificar", follow_redirects=False).status_code == 303


def test_pagina_de_clasificar(admin, cats):
    r = admin.get("/movimientos/clasificar", params={"desde": "2026-03-01", "hasta": "2026-03-31"})
    assert r.status_code == 200, r.text
    assert "Clasificar gastos" in r.text and "Corresponsales y mensajeros" in r.text
    assert "Recaudo" not in r.text            # solo categorías de gastos


# ---------------------------------------------------------------------------------------------------- reglas
def test_regla_nueva_se_aplica_a_los_gastos_anteriores(admin, gasto, cats, sql, categoria_de):
    a, b = gasto(8000, "Corresponsal Ipiales"), gasto(9000, "corresponsal de Túquerres")
    tinto = gasto(3000, "tintos")
    regla = admin.post("/api/reglas", json={"patron": "corresponsal*", "categoria_id": cats["corresponsales"]})
    assert regla.status_code == 200, regla.text
    rid = regla.json()["id"]

    r = admin.get(f"/api/reglas/{rid}/coincidencias")
    assert r.status_code == 200, r.text
    d = r.json()
    assert sorted(f["id"] for f in d["filas"]) == sorted([a, b]) and (d["n"], d["total"]) == (2, 17000)
    assert d["regla"]["categoria"] == "Corresponsales y mensajeros"

    r = admin.post(f"/api/reglas/{rid}/aplicar", json={"ids": [a]})
    assert r.status_code == 200, r.text
    assert (r.json()["n"], r.json()["total"]) == (1, 8000)
    assert sql("SELECT categoria_id, categoria_revisada FROM movimientos WHERE id = ?", (a,)) == [
        {"categoria_id": cats["corresponsales"], "categoria_revisada": 1}]
    assert categoria_de(b) == cats["otros_gastos"]
    assert [f["id"] for f in admin.get(f"/api/reglas/{rid}/coincidencias").json()["filas"]] == [b]
    # lo que ya tiene esa categoría o no coincide no se aplica
    assert admin.post(f"/api/reglas/{rid}/aplicar", json={"ids": [a]}).status_code == 400
    assert admin.post(f"/api/reglas/{rid}/aplicar", json={"ids": [tinto]}).status_code == 400

    lote = r.json()["lote"]
    assert sql("SELECT entidad, entidad_id FROM bitacora WHERE id = ?", (lote,)) == [
        {"entidad": "regla", "entidad_id": rid}]
    assert admin.post("/api/gastos/deshacer", json={"lote": lote}).json()["restaurados"] == 1
    assert categoria_de(a) == cats["otros_gastos"]
    assert admin.get("/api/reglas/999999/coincidencias").status_code == 404
    assert admin.post("/api/reglas/999999/aplicar", json={"ids": [a]}).status_code == 404


def test_regla_en_mes_cerrado(admin, gasto, cats, sql):
    a = gasto(8000, "Corresponsal Ipiales")
    rid = admin.post("/api/reglas", json={"patron": "corresponsal*", "categoria_id": cats["corresponsales"]}).json()["id"]
    sql("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 3)")
    d = admin.get(f"/api/reglas/{rid}/coincidencias").json()
    assert d["n"] == 0 and d["cerrados"]["n"] == 1
    assert admin.post(f"/api/reglas/{rid}/aplicar", json={"ids": [a]}).status_code == 423


# ---------------------------------------------------------------------------------------------------- pendientes
def test_pendiente_de_gastos_del_mes_sin_clasificar(admin, gasto, cats):
    hoy = hoy_local()
    ids = [gasto(1000 * (i + 1), f"Compra varios {i}", fecha=hoy) for i in range(4)]

    def pendiente():
        return {i["clave"]: i for i in admin.get("/api/pendientes").json()["items"]}.get("gastos_sin_clasificar")

    assert pendiente() is None                              # con menos de 5 no se avisa
    ids.append(gasto(5000, "pago a Pedro", fecha=hoy))
    p = pendiente()
    # La tarea empieza con un verbo (services/pendientes.py: «titulo: tarea que empieza con un verbo»)
    assert p["titulo"] == "Clasificar 5 gastos de este mes" and (p["cantidad"], p["valor"]) == (5, 15000)
    assert p["enlace"] == f"/movimientos/clasificar?desde={hoy[:8]}01&hasta={hoy}"
    assert _clasificar(admin, ids, cats["papeleria"]).status_code == 200
    assert pendiente() is None
