"""Movimientos por la API (área Movimientos): lista con entregas aparte (G19, MV2), totales y conteos por tipo,
páginas y orden (MV6), el cliente filtrado (MV5), el editor con lo que no se puede cambiar y por qué (MV9),
la entrega del cierre (SER-04), el pago de créditos, la categoría del tipo contrario y la guía repetida al editar y
al restaurar (SER-13), la categoría elegida por una persona (F09), lo que ve el cajero (F15), el filtro por
importación (PE-38), el Excel con las palabras del glosario (PE-37) y el documento impreso (F12)."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime

import openpyxl
import pytest

from app.services.pendientes import texto_dia
from app.util import hoy_local, pesos

DIA = "2026-03-10"
OTRO_DIA = "2026-03-05"


@pytest.fixture
def cats(admin):
    return {c["clave"]: c["id"] for c in admin.get("/api/catalogos").json()["categorias"] if c.get("clave")}


@pytest.fixture
def mov(admin, cuentas):
    """mov(**datos) -> el movimiento creado por la administradora (egreso en efectivo el DIA, si no se dice otra
    cosa)."""
    def _mov(cliente=None, **datos):
        base = {"fecha": DIA, "tipo": "egreso", "valor": 1000, "cuenta_id": cuentas["efectivo"]}
        r = (cliente or admin).post("/api/movimientos", json={**base, **datos})
        assert r.status_code == 200, r.text
        return r.json()
    return _mov


def _lista(cliente, **params):
    r = cliente.get("/api/movimientos", params={"desde": DIA, "hasta": DIA, **params})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------------------------------------------- lista
def test_lista_separa_ingresos_gastos_entregas_creditos_y_traslados(admin, mov, cuentas, cats):
    mov(tipo="ingreso", valor=12000, guia="2936950000011")
    mov(tipo="ingreso", valor=8000, es_credito=True, tercero_nombre="Notaría Segunda", guia="2936950000012")
    mov(valor=3000, descripcion="tintos")
    mov(valor=50000, descripcion="Entrega a la propietaria", categoria_id=cats["propietaria"])
    mov(tipo="transferencia", valor=20000, cuenta_destino_id=cuentas["nequi1"])
    anulado = mov(valor=700, descripcion="lapicero")
    assert admin.post(f"/api/movimientos/{anulado['id']}/anular", json={"motivo": "repetido"}).status_code == 200

    r = _lista(admin)
    t = r["totales"]
    assert (t["ingresos"], t["gastos"], t["entregas"], t["creditos"], t["transferencias"]) == (12000, 3000, 50000,
                                                                                               8000, 20000)
    assert t["egresos"] == 53000 and t["n"] == 5 and r["n"] == 5
    assert r["conteos"] == {"todos": 5, "ingreso": 1, "gasto": 1, "entrega": 1, "credito": 1, "transferencia": 1}

    entregas = _lista(admin, tipo="entrega")
    assert [f["valor"] for f in entregas["filas"]] == [50000]
    assert entregas["totales"]["entregas"] == 50000 and entregas["totales"]["gastos"] == 0 and entregas["n"] == 1
    assert entregas["conteos"]["todos"] == 5          # las pestañas siguen contando todo
    assert [f["valor"] for f in _lista(admin, tipo="gasto")["filas"]] == [3000]
    assert sorted(f["valor"] for f in _lista(admin, tipo="egreso")["filas"]) == [3000, 50000]
    assert [f["valor"] for f in _lista(admin, tipo="credito")["filas"]] == [8000]

    todos = _lista(admin, estado="todos")
    assert todos["conteos"]["todos"] == 6 and todos["totales"]["anulados"] == 1
    assert todos["totales"]["gastos"] == 3000          # lo anulado se ve, pero no suma
    solo = _lista(admin, estado="anulados", tipo="gasto")
    assert [f["valor"] for f in solo["filas"]] == [700] and solo["totales"]["gastos"] == 0


def test_la_entrega_del_cierre_cuenta_como_entrega(admin, cuentas, cats, sql):
    sql("""INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, descripcion, origen)
           VALUES (?, 'egreso', ?, ?, 90000, 'Entrega del cierre', 'cierre')""",
        (DIA, cuentas["efectivo"], cats["otros_gastos"]))
    r = _lista(admin)
    assert r["totales"]["entregas"] == 90000 and r["totales"]["gastos"] == 0 and r["conteos"]["entrega"] == 1


def test_paginas_y_orden(admin, mov):
    for valor in (1000, 3000, 2000):
        mov(valor=valor, descripcion=f"gasto de {valor}")
    r = _lista(admin, por_pagina=2, pagina=9, orden="mayor")
    assert (r["pagina"], r["paginas"], r["n"]) == (2, 2, 3)        # una página que ya no existe: la última
    assert [f["valor"] for f in r["filas"]] == [1000]
    assert [f["valor"] for f in _lista(admin, por_pagina=2, orden="menor")["filas"]] == [1000, 2000]
    assert [f["valor"] for f in _lista(admin, orden="antiguo")["filas"]] == [1000, 3000, 2000]


def test_el_filtro_por_cliente_trae_su_nombre(admin, mov):
    m = mov(tipo="ingreso", valor=15000, guia="2936950000021", tercero_nombre="Ana Pérez")
    r = admin.get("/api/movimientos", params={"tercero_id": m["tercero_id"]}).json()
    assert r["tercero"]["nombre"] == "Ana Pérez" and [f["id"] for f in r["filas"]] == [m["id"]]
    assert admin.get("/api/movimientos").json()["tercero"] is None


# ---------------------------------------------------------------------------------------------------- editor
def test_ver_un_movimiento_trae_sus_limites(admin, mov):
    m = mov(valor=4500, descripcion="tintos")
    r = admin.get(f"/api/movimientos/{m['id']}")
    assert r.status_code == 200
    v = r.json()
    assert v["id"] == m["id"] and v["creado_por_nombre"] == "Administradora"
    lim = v["limites"]
    assert lim["editable"] and lim["anulable"] and not lim["restaurable"] and lim["campos_fijos"] == {}
    assert admin.get("/api/movimientos/999999").status_code == 404


def test_entrega_del_cierre_solo_cambia_descripcion_y_comprobante(admin, cuentas, cats, sql):
    """SER-04: el valor, la cuenta o la fecha se cambian reabriendo la caja; no se anula aparte."""
    sql("""INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, descripcion, origen)
           VALUES (?, 'egreso', ?, ?, 150000, 'Entrega del cierre', 'cierre')""",
        (DIA, cuentas["efectivo"], cats["propietaria"]))
    mid = sql("SELECT id FROM movimientos WHERE origen = 'cierre'")[0]["id"]
    lim = admin.get(f"/api/movimientos/{mid}").json()["limites"]
    assert lim["anulable"] is False and "reabra la caja de ese día" in lim["motivo_anular"]
    assert "valor" in lim["campos_fijos"] and "fecha" in lim["campos_fijos"]
    assert "descripcion" not in lim["campos_fijos"] and "comprobante" not in lim["campos_fijos"]

    r = admin.post(f"/api/movimientos/{mid}/anular", json={"motivo": "prueba"})
    assert r.status_code == 400 and "reabra la caja de ese día" in r.json()["detail"]
    base = {"fecha": DIA, "tipo": "egreso", "valor": 150000, "cuenta_id": cuentas["efectivo"],
            "categoria_id": cats["propietaria"], "descripcion": "Entrega del cierre"}
    r = admin.put(f"/api/movimientos/{mid}", json={**base, "valor": 140000})
    assert r.status_code == 400 and "reabra la caja de ese día" in r.json()["detail"]
    r = admin.put(f"/api/movimientos/{mid}", json={**base, "descripcion": "Entrega a doña Marta",
                                                  "comprobante": "CE-12"})
    assert r.status_code == 200, r.text
    assert (r.json()["descripcion"], r.json()["comprobante"], r.json()["valor"]) == ("Entrega a doña Marta", "CE-12",
                                                                                     150000)


def test_pago_de_creditos_mueve_la_fecha_del_cobro_y_sigue_en_recaudo(admin, cuentas, cats, sql, venta):
    """SER-13: la fecha del pago cambia la de los créditos que paga (no antes de ellos); su categoría es Recaudo."""
    cred = venta(admin, guia="2936950000031", es_credito=True, tercero_nombre="Cliente A", fecha=OTRO_DIA).json()
    sql("""INSERT INTO movimientos(fecha, tipo, cuenta_id, categoria_id, valor, origen, tercero_id)
           VALUES ('2026-03-12', 'ingreso', ?, ?, 12000, 'cobro', ?)""",
        (cuentas["efectivo"], cats["recaudo"], cred["tercero_id"]))
    pid = sql("SELECT id FROM movimientos WHERE origen = 'cobro'")[0]["id"]
    sql("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = '2026-03-12' WHERE id = ?", (pid, cred["id"]))

    v = admin.get(f"/api/movimientos/{pid}").json()
    assert {"tipo", "valor", "categoria_id"} <= set(v["limites"]["campos_fijos"])
    assert [c["id"] for c in v["limites"]["creditos"]] == [cred["id"]]
    base = {"tipo": "ingreso", "valor": 12000, "cuenta_id": cuentas["efectivo"], "categoria_id": cats["envios"]}
    r = admin.put(f"/api/movimientos/{pid}", json={**base, "fecha": "2026-03-15"})
    assert r.status_code == 200, r.text
    assert r.json()["categoria_clave"] == "recaudo"
    assert sql("SELECT cobrado_en FROM movimientos WHERE id = ?", (cred["id"],))[0]["cobrado_en"] == "2026-03-15"
    r = admin.put(f"/api/movimientos/{pid}", json={**base, "fecha": "2026-03-01"})
    assert r.status_code == 400 and "antes del crédito" in r.json()["detail"]
    r = admin.put(f"/api/movimientos/{pid}", json={**base, "fecha": "2026-03-15", "valor": 9000})
    assert r.status_code == 400
    # el crédito cobrado no se anula sin anular primero el pago
    assert "anule primero el pago" in admin.get(f"/api/movimientos/{cred['id']}").json()["limites"]["motivo_anular"]


def test_ingreso_unido_a_su_credito_se_protege_como_el_pago_de_cartera(admin, cuentas, cats, sql, venta):
    """SER-13 también para el ingreso que ya estaba y se unió a su crédito («Depurar la cartera» o la importación):
    no pasa a venta ni a gasto (se contaría dos veces), no queda antes del crédito y el crédito queda cobrado en la
    fecha del pago. Su valor sí se puede corregir (puede ser distinto del crédito)."""
    cred = venta(admin, guia="2936950000032", es_credito=True, tercero_nombre="Cliente B", fecha=OTRO_DIA).json()
    pago = venta(admin, guia="2936950000032", fecha="2026-03-12", permitir_duplicado=True,
                 descripcion="PAGO CREDITO").json()
    r = admin.post("/api/cartera/depurar/enlazar", json={"pares": [{"credito_id": cred["id"], "pago_id": pago["id"]}]})
    assert r.status_code == 200 and r.json()["unidos"] == 1, r.text

    def cobrado():
        return sql("SELECT cobrado_en FROM movimientos WHERE id = ?", (cred["id"],))[0]["cobrado_en"]

    lim = admin.get(f"/api/movimientos/{pago['id']}").json()["limites"]
    assert {"tipo", "es_credito", "categoria_id"} <= set(lim["campos_fijos"]) and "valor" not in lim["campos_fijos"]
    assert "pago de un crédito" in lim["campos_fijos"]["categoria_id"]
    assert [c["id"] for c in lim["creditos"]] == [cred["id"]]

    base = {"tipo": "ingreso", "valor": 12000, "cuenta_id": cuentas["efectivo"], "guia": "2936950000032",
            "categoria_id": cats["envios"], "descripcion": "PAGO CREDITO"}
    r = admin.put(f"/api/movimientos/{pago['id']}", json={**base, "fecha": "2026-03-15"})
    assert r.status_code == 200, r.text
    assert r.json()["categoria_clave"] == "recaudo" and cobrado() == "2026-03-15"
    r = admin.put(f"/api/movimientos/{pago['id']}", json={**base, "fecha": "2026-03-01"})
    assert r.status_code == 400 and "antes del crédito" in r.json()["detail"] and cobrado() == "2026-03-15"
    r = admin.put(f"/api/movimientos/{pago['id']}", json={**base, "fecha": "2026-03-15", "tipo": "egreso",
                                                          "categoria_id": cats["otros_gastos"]})
    assert r.status_code == 400 and "pago de un crédito" in r.json()["detail"]
    r = admin.put(f"/api/movimientos/{pago['id']}", json={**base, "fecha": "2026-03-15", "es_credito": True,
                                                          "tercero_nombre": "Cliente B"})
    assert r.status_code == 400
    r = admin.put(f"/api/movimientos/{pago['id']}", json={**base, "fecha": "2026-03-15", "valor": 11000})
    assert r.status_code == 200 and r.json()["valor"] == 11000 and r.json()["categoria_clave"] == "recaudo"
    # anulado, el crédito vuelve a quedar pendiente y el pago ya no se restaura (PE-31): se registra de nuevo
    assert admin.post(f"/api/movimientos/{pago['id']}/anular", json={"motivo": "no era ese pago"}).status_code == 200
    assert cobrado() is None
    r = admin.post(f"/api/movimientos/{pago['id']}/restaurar", json={"permitir_duplicado": True})
    assert r.status_code == 400 and "no se restaura" in r.json()["detail"] and cobrado() is None


def test_el_servicio_cuida_el_pago_que_tiene_creditos_aunque_no_venga_de_cartera(app, admin, cats, sql, venta):
    """PE-30: la regla vive en services/movimientos y se decide por «tiene créditos pagados con él», no por el origen
    «cobro»: quien llame a actualizar() sin pasar por PUT /api/movimientos tampoco lo vuelve venta, gasto o crédito,
    ni lo deja antes del crédito, y el crédito queda pagado en la fecha nueva."""
    from app import db
    from app.services import movimientos as mv

    cred = venta(admin, guia="2936950000034", es_credito=True, tercero_nombre="Cliente D", fecha=OTRO_DIA).json()
    pago = venta(admin, guia="2936950000034", fecha="2026-03-12", permitir_duplicado=True).json()
    r = admin.post("/api/cartera/depurar/enlazar", json={"pares": [{"credito_id": cred["id"], "pago_id": pago["id"]}]})
    assert r.status_code == 200 and r.json()["unidos"] == 1, r.text

    conn = db.conectar(app.state.settings.db_path)
    try:
        actual = mv.obtener(conn, pago["id"])
        assert actual["origen"] != "cobro"
        lim = mv.limites(conn, actual)
        assert [c["id"] for c in lim["creditos"]] == [cred["id"]]
        assert {"tipo", "es_credito", "categoria_id"} <= set(lim["campos_fijos"]) and "valor" not in lim["campos_fijos"]
        for cambio in ({"tipo": "egreso", "categoria_id": cats["otros_gastos"]},
                       {"es_credito": True, "tercero_id": cred["tercero_id"]}):
            with pytest.raises(mv.ErrorValidacion, match="pago de un crédito"):
                with db.transaccion(conn):
                    mv.actualizar(conn, pago["id"], cambio)
        with pytest.raises(mv.ErrorValidacion, match="antes del crédito"):
            with db.transaccion(conn):
                mv.actualizar(conn, pago["id"], {"fecha": "2026-03-01"})
        with db.transaccion(conn):
            nuevo = mv.actualizar(conn, pago["id"], {"fecha": "2026-03-15", "valor": 11000,
                                                      "categoria_id": cats["envios"]})
        assert (nuevo["valor"], nuevo["categoria_id"], nuevo["tipo"]) == (11000, cats["recaudo"], "ingreso")
        assert mv.obtener(conn, cred["id"])["cobrado_en"] == "2026-03-15"
    finally:
        conn.close()


def test_el_pago_que_solto_sus_creditos_al_anularse_no_se_restaura(admin, sql, venta):
    """PE-31: al anular un pago con créditos, los créditos vuelven a quedar pendientes y el pago anota cuáles soltó.
    Restaurarlo lo dejaría como pago de crédito con sus créditos pendientes (Cartera pediría otra vez lo ya pagado y el
    dinero entraría dos veces): se registra de nuevo desde Cartera. Lo demás se sigue restaurando."""
    a = venta(admin, guia="2936950000035", es_credito=True, tercero_nombre="Cliente E", fecha=OTRO_DIA).json()
    b = venta(admin, guia="2936950000036", es_credito=True, tercero_nombre="Cliente E", fecha=OTRO_DIA).json()
    pago = venta(admin, guia="2936950000035", fecha="2026-03-12", permitir_duplicado=True, valor=24000,
                 descripcion="PAGO CREDITOS CLIENTE E").json()
    # unido como lo deja la importación o la Cartera anterior (origen «manual», no «cobro»)
    sql("UPDATE movimientos SET pagado_con_id = ?, cobrado_en = '2026-03-12' WHERE id IN (?, ?)",
        (pago["id"], a["id"], b["id"]))

    r = admin.post(f"/api/movimientos/{pago['id']}/anular", json={"motivo": "no era ese pago"})
    assert r.status_code == 200, r.text
    assert json.loads(r.json()["creditos_soltados"]) == [a["id"], b["id"]]
    assert sql("SELECT pagado_con_id, cobrado_en FROM movimientos WHERE id IN (?, ?)", (a["id"], b["id"])) == \
        [{"pagado_con_id": None, "cobrado_en": None}] * 2

    # con las palabras de la oficina (defectos del manual, 17:00): antes decía «Este pago soltó sus créditos al anularse»
    frase = ("Un pago de créditos anulado no se restaura: sus guías ya volvieron a deber lo que ese pago les dio. "
             "Regístrelo de nuevo desde Cartera.")
    lim = admin.get(f"/api/movimientos/{pago['id']}").json()["limites"]
    assert lim["restaurable"] is False and lim["motivo_restaurar"] == frase and lim["creditos"] == []
    for datos in ({}, {"permitir_duplicado": True}):     # sin preguntar antes por la guía repetida
        r = admin.post(f"/api/movimientos/{pago['id']}/restaurar", json=datos)
        assert r.status_code == 400 and r.json()["detail"] == frase
    assert admin.get(f"/api/movimientos/{pago['id']}").json()["anulado"] == 1

    # un movimiento que no pagaba créditos no anota nada y se restaura como siempre
    g = venta(admin, guia="2936950000037").json()
    r = admin.post(f"/api/movimientos/{g['id']}/anular", json={"motivo": "repetida"})
    assert r.status_code == 200 and r.json()["creditos_soltados"] is None
    assert admin.get(f"/api/movimientos/{g['id']}").json()["limites"]["restaurable"] is True
    assert admin.post(f"/api/movimientos/{g['id']}/restaurar").status_code == 200


def test_categoria_del_tipo_contrario(admin, mov, cuentas, cats):
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "ingreso", "valor": 5000,
                                             "cuenta_id": cuentas["efectivo"], "categoria_id": cats["arriendo"]})
    assert r.status_code == 400 and "es de gastos" in r.json()["detail"]
    g = mov(valor=5000, descripcion="tintos")
    r = admin.put(f"/api/movimientos/{g['id']}", json={"fecha": DIA, "tipo": "egreso", "valor": 5000,
                                                       "cuenta_id": cuentas["efectivo"],
                                                       "categoria_id": cats["envios"]})
    assert r.status_code == 400 and "es de ingresos" in r.json()["detail"]


def test_traslado_sin_las_dos_cuentas_lo_dice_con_la_palabra_traslado(admin, cuentas):
    """PE-32: el glosario dice «traslado», nunca «transferencia» (la misma frase de «Nuevo movimiento»)."""
    r = admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "transferencia", "valor": 5000,
                                             "cuenta_id": cuentas["efectivo"]})
    assert r.status_code == 400
    assert r.json()["detail"] == "Un traslado necesita la cuenta de donde sale el dinero y la cuenta a la que entra."


def test_guia_repetida_al_editar_y_al_restaurar(admin, venta, cuentas):
    a = venta(admin, guia="2936950000041").json()
    b = venta(admin, guia="2936950000042").json()
    base = {"fecha": DIA, "tipo": "ingreso", "valor": 12000, "cuenta_id": cuentas["efectivo"]}
    r = admin.put(f"/api/movimientos/{b['id']}", json={**base, "guia": "2936950000041"})
    assert r.status_code == 409 and r.json()["movimiento_id"] == a["id"], r.text
    # PE-36: la fecha como se dice en la oficina («el martes 10 de marzo», con el año solo si no es el de hoy)
    assert r.json()["detail"] == f"La guía 2936950000041 ya se registró el {texto_dia(DIA, hoy_local())} por {pesos(12000)}."
    assert r.json()["fecha"] == DIA and r.json()["valor"] == 12000
    assert admin.put(f"/api/movimientos/{b['id']}", json={**base, "guia": "2936950000042",
                                                          "descripcion": "sin cambiar la guía"}).status_code == 200
    r = admin.put(f"/api/movimientos/{b['id']}", json={**base, "guia": "2936950000041", "permitir_duplicado": True})
    assert r.status_code == 200, r.text

    c = venta(admin, guia="2936950000043").json()
    assert admin.post(f"/api/movimientos/{c['id']}/anular", json={"motivo": "se registró mal"}).status_code == 200
    d = venta(admin, guia="2936950000043").json()          # anulada, la guía se puede registrar otra vez
    r = admin.post(f"/api/movimientos/{c['id']}/restaurar")
    assert r.status_code == 409 and r.json()["movimiento_id"] == d["id"]
    r = admin.post(f"/api/movimientos/{c['id']}/restaurar", json={"permitir_duplicado": True})
    assert r.status_code == 200 and r.json()["anulado"] == 0


def test_categoria_elegida_por_la_persona_queda_revisada(admin, mov, cuentas, cats, sql):
    def revisada(mid):
        return sql("SELECT categoria_revisada FROM movimientos WHERE id = ?", (mid,))[0]["categoria_revisada"]
    auto = mov(valor=2000, descripcion="tintos")
    igual = mov(valor=2000, descripcion="tintos", categoria_id=cats["cafeteria"])
    otra = mov(valor=2000, descripcion="tintos", categoria_id=cats["papeleria"])
    assert (revisada(auto["id"]), revisada(igual["id"]), revisada(otra["id"])) == (0, 0, 1)
    base = {"fecha": DIA, "tipo": "egreso", "valor": 2000, "cuenta_id": cuentas["efectivo"], "descripcion": "tintos"}
    assert admin.put(f"/api/movimientos/{auto['id']}", json={**base, "categoria_id": cats["otros_gastos"]}).status_code == 200
    assert revisada(auto["id"]) == 1
    assert admin.put(f"/api/movimientos/{auto['id']}", json=base).status_code == 200       # «La pone el programa»
    assert revisada(auto["id"]) == 0


def test_token_envio_no_duplica(admin, cuentas):
    datos = {"fecha": DIA, "tipo": "egreso", "valor": 2500, "cuenta_id": cuentas["efectivo"],
             "descripcion": "tintos", "token_envio": "prueba-token-0001"}
    a = admin.post("/api/movimientos", json=datos).json()
    b = admin.post("/api/movimientos", json=datos).json()
    assert a["id"] == b["id"] and _lista(admin)["n"] == 1


# ---------------------------------------------------------------------------------------------------- cajero
def test_cajero_sin_la_casilla_no_abre_movimientos_ajenos(admin, cajero, permisos, mov, venta):
    ajeno = mov(valor=3000, descripcion="tintos", fecha=OTRO_DIA)
    con_guia = venta(admin, guia="2936950000051", fecha=OTRO_DIA).json()
    assert cajero.get(f"/api/movimientos/{ajeno['id']}").status_code == 200
    permisos(movimientos=False)
    r = cajero.get(f"/api/movimientos/{ajeno['id']}")
    assert r.status_code == 403 and r.json()["permiso"] == "movimientos"
    assert cajero.get(f"/api/movimientos/{con_guia['id']}").status_code == 200      # Buscar guía lo muestra
    lista = cajero.get("/api/movimientos").json()
    assert lista["solo_hoy_y_propios"] is True and lista["n"] == 0


def test_caja_cerrada_bloquea_el_editor_del_cajero(admin, cajero, venta, sql):
    m = venta(admin, guia="2936950000061").json()
    sql("INSERT INTO cierres(fecha, cerrado) VALUES (?, 1)", (DIA,))
    lim = cajero.get(f"/api/movimientos/{m['id']}").json()["limites"]
    assert lim["editable"] is False and lim["anulable"] is False
    # PE-36: la misma frase del 423 (deps.py), con el día como se dice en la oficina
    assert lim["motivo"] == (f"La caja del {texto_dia(DIA, hoy_local())} ya está cerrada. Pida a la administradora "
                             "que la reabra.")
    assert admin.get(f"/api/movimientos/{m['id']}").json()["limites"]["editable"] is True
    hoy = venta(admin, guia="2936950000062", fecha=hoy_local()).json()
    sql("INSERT INTO cierres(fecha, cerrado) VALUES (?, 1)", (hoy_local(),))
    lim = cajero.get(f"/api/movimientos/{hoy['id']}").json()["limites"]
    assert lim["motivo"] == "La caja de hoy ya está cerrada. Pida a la administradora que la reabra."


def test_mes_cerrado_bloquea_el_editor(admin, mov, sql):
    m = mov(valor=3000, descripcion="tintos")
    sql("INSERT INTO meses_cerrados(anio, mes) VALUES (2026, 3)")
    lim = admin.get(f"/api/movimientos/{m['id']}").json()["limites"]
    assert lim["mes_cerrado"] and lim["editable"] is False and "cerrado" in lim["motivo"].lower()


# ---------------------------------------------------------------------------------------------------- Excel e impreso
def test_excel_lo_anulado_se_lee_pero_no_suma(admin, mov):
    mov(valor=3000, descripcion="tintos")
    anulado = mov(valor=700, descripcion="lapicero")
    admin.post(f"/api/movimientos/{anulado['id']}/anular", json={"motivo": "repetido"})
    r = admin.get("/api/movimientos/exportar", params={"desde": DIA, "hasta": DIA, "estado": "todos"})
    assert r.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    filas = {f[6].value: f for f in ws.iter_rows(min_row=2)}          # por DESCRIPCIÓN
    assert filas["tintos"][11].value == 3000
    celda = filas["lapicero"][11]
    assert celda.data_type == "s" and "700" in celda.value and celda.font.strike
    assert filas["lapicero"][14].value == "Anulado"
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert not any(b"<f>" in z.read(n) for n in z.namelist() if n.startswith("xl/worksheets/"))


def test_excel_con_las_palabras_del_glosario(admin, mov, cats):
    """PE-37: TIPO con las palabras del listado impreso (imprimir_movimientos.html), ENTRADA y SALIDA en vez de INGRESO
    y EGRESO (SALIDA y no GASTO: lleva también las entregas, que no son gastos) y el crédito pagado «Pagado el
    dd/mm/aaaa»."""
    from app.exporters import excel
    base = {"fecha": DIA, "valor": 1000, "guia": None, "orden": None, "comprobante": None, "tercero": None,
            "descripcion": None, "categoria": None, "cuenta": "Efectivo", "cuenta_destino": None, "es_credito": 0,
            "anulado": 0, "cobrado_en": None, "origen": "manual", "categoria_clave": None}
    casos = [({"tipo": "ingreso", "categoria_clave": "envios"}, "Venta", "ENTRADA"),
             ({"tipo": "ingreso"}, "Venta", "ENTRADA"),
             ({"tipo": "ingreso", "categoria_clave": "otros_ingresos"}, "Ingreso", "ENTRADA"),
             ({"tipo": "ingreso", "categoria_clave": "recaudo"}, "Pago de crédito", "ENTRADA"),
             ({"tipo": "ingreso", "es_credito": 1}, "Crédito", "CRÉDITO"),
             ({"tipo": "ingreso", "es_credito": 1, "cobrado_en": "2026-03-15"}, "Crédito pagado", "CRÉDITO"),
             ({"tipo": "egreso", "categoria_clave": "cafeteria"}, "Gasto", "SALIDA"),
             ({"tipo": "egreso", "categoria_clave": "propietaria"}, "Entrega", "SALIDA"),
             ({"tipo": "egreso", "categoria_clave": "otros_gastos", "origen": "cierre"}, "Entrega", "SALIDA"),
             ({"tipo": "transferencia", "cuenta_destino": "Banco"}, "Traslado", "TRASLADO")]
    ws = openpyxl.load_workbook(io.BytesIO(excel.movimientos([{**base, **d} for d, _, _ in casos]))).active
    encabezado = [c.value for c in ws[1]]
    assert encabezado == excel.COLUMNAS_MOVIMIENTOS
    assert encabezado[10:15] == ["ENTRADA", "SALIDA", "TRASLADO", "CRÉDITO", "ESTADO"]
    filas = [dict(zip(encabezado, f)) for f in ws.iter_rows(min_row=2, values_only=True)]
    for (datos, tipo, columna), f in zip(casos, filas):
        assert f["TIPO"] == tipo and f[columna] == 1000, datos
    assert [f["ESTADO"] for f in filas[4:6]] == ["Pendiente", "Pagado el 15/03/2026"]
    assert not {"Ingreso", "Egreso"} & {f["TIPO"] for f in filas[:2] + filas[6:]}

    # por la API (SQL_MOVS trae categoria_clave y origen)
    mov(valor=50000, descripcion="Entrega a la propietaria", categoria_id=cats["propietaria"])
    mov(valor=3000, descripcion="tintos")
    r = admin.get("/api/movimientos/exportar", params={"desde": DIA, "hasta": DIA})
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    tipos = {f[6]: f[1] for f in ws.iter_rows(min_row=2, values_only=True)}
    assert tipos == {"Entrega a la propietaria": "Entrega", "tintos": "Gasto"}


def test_filtro_por_importacion(admin, mov, sql):
    """PE-38: ?importacion=<id> deja solo lo que trajo ese archivo, en la lista, el Excel y el impreso (con un rango de
    fechas salían también los movimientos de esos días que no vinieron de él)."""
    del_archivo = mov(valor=1000, descripcion="del archivo")
    mov(valor=2000, descripcion="registrado a mano")
    sql("INSERT INTO importaciones(id, archivo, sha256, plantilla) VALUES (7, 'caja de marzo.xlsx', 'x', 'caja_diaria')")
    sql("UPDATE movimientos SET importacion_id = 7 WHERE id = ?", (del_archivo["id"],))

    r = _lista(admin, importacion=7)
    assert [f["id"] for f in r["filas"]] == [del_archivo["id"]] and r["n"] == 1
    assert r["totales"]["gastos"] == 1000 and r["conteos"]["todos"] == 1
    assert _lista(admin)["n"] == 2 and _lista(admin, importacion=8)["n"] == 0
    assert admin.get("/api/movimientos", params={"importacion": "x"}).status_code == 422

    excel = admin.get("/api/movimientos/exportar", params={"importacion": 7})
    assert excel.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(excel.content)).active
    assert [f[6] for f in ws.iter_rows(min_row=2, values_only=True)] == ["del archivo"]

    html = admin.get("/imprimir/movimientos", params={"importacion": "7"}).text
    assert "del archivo" in html and "registrado a mano" not in html
    assert "importados de «caja de marzo.xlsx»" in html
    assert "registrado a mano" in admin.get("/imprimir/movimientos", params={"importacion": "nada"}).text


def test_la_lista_no_trae_el_token_del_envio(admin, cuentas):
    """PE-40: token_envio es del servidor (no duplicar un envío); ninguna pantalla lo usa."""
    admin.post("/api/movimientos", json={"fecha": DIA, "tipo": "egreso", "valor": 2500, "cuenta_id": cuentas["efectivo"],
                                         "descripcion": "tintos", "token_envio": "prueba-token-0002"})
    filas = _lista(admin)["filas"]
    assert len(filas) == 1 and "token_envio" not in filas[0] and filas[0]["descripcion"] == "tintos"


def test_excel_rapido_con_muchos_movimientos():
    """REN: el libro de movimientos se escribe directo; 11.000 filas en mucho menos de un segundo."""
    import time

    from app.exporters import excel
    movs = [{"fecha": "2025-05-28", "tipo": "ingreso" if i % 3 else "egreso", "valor": 1000 + i,
             "guia": f"29369500{i:05d}", "orden": None, "comprobante": None, "tercero": "Cliente & Cía <uno>",
             "descripcion": "=tintos" if i == 5 else "Venta", "categoria": "Envíos y guías", "cuenta": "Efectivo",
             "cuenta_destino": None, "es_credito": 0, "anulado": 1 if i == 7 else 0, "cobrado_en": None}
            for i in range(11000)]
    inicio = time.perf_counter()
    contenido = excel.movimientos(movs, "Movimientos de mayo")
    assert time.perf_counter() - inicio < 1.5
    libro = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True)
    ws = libro["Movimientos de mayo"]
    filas = list(ws.iter_rows(min_row=1, max_row=9, values_only=True))
    assert list(filas[0]) == excel.COLUMNAS_MOVIMIENTOS
    assert filas[1][5] == "Cliente & Cía <uno>" and filas[6][6] == "=tintos"
    assert isinstance(filas[8][10], str) and filas[8][14] == "Anulado"     # su valor como texto: no suma
    assert filas[7][11] == 1006 and isinstance(filas[1][0], datetime)


def test_imprimir_listado_con_los_filtros(admin, mov, cats):
    mov(valor=3000, descripcion="tintos")
    mov(valor=50000, descripcion="Entrega a la propietaria", categoria_id=cats["propietaria"])
    r = admin.get("/imprimir/movimientos", params={"desde": DIA, "hasta": DIA, "tipo": "gasto", "cuenta_id": ""})
    assert r.status_code == 200, r.text
    html = r.text
    assert "Listado de movimientos" in html and "Gastos" in html and "tintos" in html
    assert "Entrega a la propietaria" not in html
    r = admin.get("/imprimir/movimientos", params={"desde": "fecha mala"}, follow_redirects=False)
    assert r.status_code == 303


def test_cajero_imprime_solo_lo_suyo(admin, cajero, permisos, mov):
    mov(valor=3000, descripcion="gasto de la administradora", fecha=OTRO_DIA)
    mov(cliente=cajero, valor=1500, descripcion="gasto del cajero")
    permisos(movimientos=False)
    html = cajero.get("/imprimir/movimientos").text
    assert "gasto del cajero" in html and "gasto de la administradora" not in html
