"""Clientes por la API: lista paginada con conteos (CL1), ficha (CL5), cambios en el sitio con bitácora (CL4),
borrar (CL3), traer los datos del reporte de Certipostal (F04), posibles repetidos (CL2) y unificar sin perder datos
(SER-16)."""
from __future__ import annotations

import json

import pytest

from app.services import terceros


def _cliente(admin, nombre, **datos):
    r = admin.post("/api/terceros", json={"nombre": nombre, **datos})
    assert r.status_code == 200, r.text
    return r.json()


def _bitacora(sql, accion, tid):
    return sql("SELECT detalle FROM bitacora WHERE accion = ? AND entidad = 'tercero' AND entidad_id = ? "
               "ORDER BY id", (accion, tid))


# ---------------------------------------------------------------------------------------------------------------------
# Crear
# ---------------------------------------------------------------------------------------------------------------------
def test_crear_cliente_repetido_o_con_datos_malos(admin, sql):
    c = _cliente(admin, "Tienda Muestra", telefono="3001234567")
    assert c["tipo"] == "cliente" and c["telefono"] == "3001234567"
    assert _bitacora(sql, "crear", c["id"])
    r = admin.post("/api/terceros", json={"nombre": "TIENDA  MUESTRA"})
    assert r.status_code == 400 and r.json()["detail"] == "Ya existe un cliente con ese nombre."
    r = admin.post("/api/terceros", json={"nombre": "Otro", "correo": "no-es-correo"})
    assert r.status_code == 400 and "correo válido" in r.json()["detail"]
    r = admin.post("/api/terceros", json={"nombre": "  "})
    assert r.status_code == 400 and r.json()["detail"] == "Escriba el nombre."


# ---------------------------------------------------------------------------------------------------------------------
# Lista
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def veinticinco(admin, venta):
    for i in range(25):
        _cliente(admin, f"Cliente {i:02d}", telefono=("300000%04d" % i) if i % 2 else None)
    r = venta(admin, guia="820000000001", valor=9000, fecha="2026-03-02", es_credito=True,
              tercero_nombre="Cliente 07", cuenta_id=None)
    assert r.status_code == 200, r.text


def test_lista_paginada_con_conteos(admin, veinticinco):
    r = admin.get("/api/clientes?por_pagina=10").json()
    assert (r["n"], r["paginas"], r["pagina"], len(r["filas"])) == (25, 3, 1, 10)
    assert r["conteos"] == {"todos": 25, "deben": 1, "sin_telefono": 13}
    assert r["con_saldos"] is True
    ultima = admin.get("/api/clientes?por_pagina=10&pagina=9").json()          # la página se ajusta
    assert ultima["pagina"] == 3 and len(ultima["filas"]) == 5
    deben = admin.get("/api/clientes?filtro=deben").json()
    assert [f["nombre"] for f in deben["filas"]] == ["Cliente 07"] and deben["filas"][0]["deuda"] == 9000
    sin_tel = admin.get("/api/clientes?filtro=sin_telefono&por_pagina=50").json()
    assert sin_tel["n"] == 13 and all(not f["telefono"] for f in sin_tel["filas"])
    q = admin.get("/api/clientes?q=cliente 1").json()
    assert q["n"] == 10                                                        # Cliente 10 a Cliente 19
    por_deuda = admin.get("/api/clientes?orden=deuda").json()
    assert por_deuda["filas"][0]["nombre"] == "Cliente 07"


def test_lista_del_cajero_sin_la_casilla_no_trae_deudas(admin, cajero, permisos, veinticinco):
    permisos(cartera=False)
    r = cajero.get("/api/clientes?filtro=deben&orden=deuda").json()
    assert r["con_saldos"] is False and r["filtro"] == "todos" and r["orden"] == "nombre"
    assert r["conteos"]["deben"] is None and all(f["deuda"] is None for f in r["filas"])


def test_buscar_por_la_guia_trae_al_cliente_que_la_envio(admin, venta, sql):
    """La pistola (o el número escrito) en la búsqueda de Clientes: el cliente de esa guía, también por el código de
    barras del reporte de Certipostal; `por_guia` dice cuáles salieron por la guía."""
    venta(admin, guia="871000000001", es_credito=True, tercero_nombre="Lina Ruiz", cuenta_id=None)
    otro = _cliente(admin, "Bodega 871000000001")                     # un nombre con esas cifras también sale
    sql("INSERT INTO guias_plataforma(guia, fecha, codigo_impresion) VALUES ('871000000001', '2026-03-10', "
        "'CB871000000001')")
    lina = admin.get("/api/clientes?q=lina").json()["filas"][0]["id"]
    r = admin.get("/api/clientes?q=871000000001").json()
    assert sorted(f["nombre"] for f in r["filas"]) == ["Bodega 871000000001", "Lina Ruiz"]
    assert r["por_guia"] == [lina] and otro["id"] not in r["por_guia"]
    r = admin.get("/api/clientes?q=cb871000000001").json()                # el código de barras del reporte
    assert [f["nombre"] for f in r["filas"]] == ["Lina Ruiz"] and r["por_guia"] == [lina]
    assert admin.get("/api/clientes?q=lina").json()["por_guia"] == []
    assert admin.get("/api/clientes?q=871").json()["n"] == 1                 # tres cifras: solo el nombre


def test_la_lista_cuenta_los_soportes_de_cada_cliente(admin, sql):
    """CL5: cada cliente dice cuántos soportes tiene guardados (los borrados no cuentan)."""
    nora, olga = _cliente(admin, "Nora Paz"), _cliente(admin, "Olga Paz")
    for nombre, borrado in (("rut.pdf", None), ("cedula.jpg", None), ("viejo.pdf", "2026-01-02 10:00:00")):
        sql("INSERT INTO adjuntos(tercero_id, nombre, ruta, borrado_en) VALUES (?, ?, ?, ?)",
            (nora["id"], nombre, f"terceros/{nombre}", borrado))
    filas = {f["nombre"]: f for f in admin.get("/api/clientes?q=paz").json()["filas"]}
    assert filas["Nora Paz"]["documentos"] == 2 and filas["Olga Paz"]["documentos"] == 0
    assert admin.get(f"/api/terceros/{nora['id']}/ficha").json()["documentos"] == 2


# ---------------------------------------------------------------------------------------------------------------------
# Ficha y cambios en el sitio
# ---------------------------------------------------------------------------------------------------------------------
def test_ficha_del_cliente(admin, cajero, permisos, venta):
    venta(admin, guia="830000000001", valor=7000, fecha="2026-03-03", es_credito=True, tercero_nombre="Dora Paz",
          cuenta_id=None)
    tid = admin.get("/api/clientes?q=dora").json()["filas"][0]["id"]
    f = admin.get(f"/api/terceros/{tid}/ficha").json()
    assert f["tercero"]["nombre"] == "Dora Paz" and f["movimientos"] == 1 and f["borrable"] is False
    assert f["deuda"]["valor"] == 7000 and f["deuda"]["creditos"] == 1 and f["deuda"]["desde"] == "2026-03-03"
    assert len(f["ultimos"]) == 1 and f["documentos"] == 0
    permisos(movimientos=False)
    assert cajero.get(f"/api/terceros/{tid}/ficha").json()["ultimos"] is None
    assert admin.get("/api/terceros/99999/ficha").status_code == 404


def test_cambiar_solo_el_telefono_queda_en_la_bitacora(admin, sql):
    c = _cliente(admin, "Eva Rosero", documento="27111222")
    r = admin.patch(f"/api/terceros/{c['id']}", json={"telefono": "3105556677"})
    assert r.status_code == 200, r.text
    assert r.json()["telefono"] == "3105556677" and r.json()["documento"] == "27111222"
    cambios = json.loads(_bitacora(sql, "editar", c["id"])[-1]["detalle"])
    assert cambios == {"telefono": [None, "3105556677"]}
    _cliente(admin, "Fabio Ejemplo")
    r = admin.patch(f"/api/terceros/{c['id']}", json={"nombre": "fabio ejemplo"})
    assert r.status_code == 400 and "Unificar" in r.json()["detail"]
    r = admin.patch(f"/api/terceros/{c['id']}", json={"correo": "eva@"})
    assert r.status_code == 400
    assert admin.patch("/api/terceros/99999", json={"telefono": "1"}).status_code == 404


# ---------------------------------------------------------------------------------------------------------------------
# Borrar
# ---------------------------------------------------------------------------------------------------------------------
def test_borrar_solo_sin_movimientos_ni_documentos(admin, cajero, venta, sql):
    venta(admin, guia="840000000001", es_credito=True, tercero_nombre="Gina Mora", cuenta_id=None)
    gina = admin.get("/api/clientes?q=gina").json()["filas"][0]["id"]
    r = admin.delete(f"/api/terceros/{gina}")
    assert r.status_code == 400 and r.json()["detail"] == (
        "Gina Mora tiene 1 movimiento: no se puede borrar. Si está repetido, use «Unificar».")
    con_doc = _cliente(admin, "Hugo Lasso")
    sql("INSERT INTO adjuntos(tercero_id, nombre, ruta) VALUES (?, 'rut.pdf', 'terceros/rut.pdf')", (con_doc["id"],))
    assert admin.delete(f"/api/terceros/{con_doc['id']}").status_code == 400
    libre = _cliente(admin, "Iris Bravo")
    assert cajero.delete(f"/api/terceros/{libre['id']}").status_code == 403
    r = admin.delete(f"/api/terceros/{libre['id']}")
    assert r.status_code == 200 and r.json() == {"borrado": "Iris Bravo"}
    assert _bitacora(sql, "borrar", libre["id"])[0]["detalle"] == "Iris Bravo"
    assert admin.delete(f"/api/terceros/{libre['id']}").status_code == 404


def test_borrar_dice_el_motivo_exacto(admin, sql):
    """Un soporte en singular; los soportes quitados (en la papelera) también impiden borrar y se dice así. La ficha
    trae cuántos movimientos anulados y soportes quitados tiene, para que la pantalla diga por qué no se puede."""
    rita = _cliente(admin, "Rita Paz")
    sql("INSERT INTO adjuntos(tercero_id, nombre, ruta) VALUES (?, 'rut.pdf', 'terceros/rut.pdf')", (rita["id"],))
    r = admin.delete(f"/api/terceros/{rita['id']}")
    assert r.status_code == 400 and r.json()["detail"] == "Rita Paz tiene 1 soporte guardado: no se puede borrar."
    sara = _cliente(admin, "Sara Paz")
    sql("INSERT INTO adjuntos(tercero_id, nombre, ruta, borrado_en) VALUES (?, 'viejo.pdf', 'terceros/viejo.pdf', "
        "'2026-01-02 10:00:00')", (sara["id"],))
    r = admin.delete(f"/api/terceros/{sara['id']}")
    assert r.status_code == 400 and r.json()["detail"] == (
        "Sara Paz tiene soportes quitados, que se guardan en la papelera de la carpeta de datos: no se puede borrar.")
    f = admin.get(f"/api/terceros/{sara['id']}/ficha").json()
    assert f["borrable"] is False and f["documentos"] == 0 and f["soportes_quitados"] == 1 and f["anulados"] == 0


# ---------------------------------------------------------------------------------------------------------------------
# Datos del reporte de Certipostal
# ---------------------------------------------------------------------------------------------------------------------
def test_traer_telefono_y_documento_del_reporte(admin, venta, sql):
    venta(admin, guia="850000000001", es_credito=True, tercero_nombre="Juan Pérez", cuenta_id=None)
    sql("""INSERT INTO guias_plataforma(guia, fecha, remitente, remitente_tel, remitente_doc)
           VALUES ('850000000001', '2026-03-10', 'JUAN PEREZ', '3201112233', '1085000111')""")
    tid = admin.get("/api/clientes?q=juan").json()["filas"][0]["id"]
    assert admin.get(f"/api/terceros/{tid}/ficha").json()["del_reporte"] == {"telefono": "3201112233",
                                                                              "documento": "1085000111"}
    r = admin.post(f"/api/terceros/{tid}/completar-desde-reporte")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["encontrado"] is True and d["copiados"] == {"telefono": "3201112233", "documento": "1085000111"}
    assert d["tercero"]["telefono"] == "3201112233"
    assert _bitacora(sql, "copiar_del_reporte", tid)
    otra = admin.post(f"/api/terceros/{tid}/completar-desde-reporte").json()   # la segunda vez no hay nada que copiar
    assert otra["copiados"] == {} and otra["distintos"] == {}
    assert admin.post("/api/terceros/99999/completar-desde-reporte").status_code == 404


def test_lo_del_reporte_no_pisa_lo_que_ya_tiene(admin, venta, sql):
    venta(admin, guia="860000000001", es_credito=True, tercero_nombre="Karen Díaz", cuenta_id=None)
    sql("""INSERT INTO guias_plataforma(guia, fecha, remitente, remitente_tel)
           VALUES ('860000000001', '2026-03-10', 'KAREN DIAZ', '3009998877')""")
    tid = admin.get("/api/clientes?q=karen").json()["filas"][0]["id"]
    admin.patch(f"/api/terceros/{tid}", json={"telefono": "3000000000"})
    d = admin.post(f"/api/terceros/{tid}/completar-desde-reporte").json()
    assert d["copiados"] == {} and d["distintos"] == {"telefono": "3009998877"}
    assert d["tercero"]["telefono"] == "3000000000"


# ---------------------------------------------------------------------------------------------------------------------
# Repetidos y unificar
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("a, b, igual", [
    ("TIENDA MUESTRA", "TIENDAMUESTRA", True),
    ("FERRETERIA", "FERETERIA", True),
    ("LUIS PEREZ", "LUIS PEREZ RUIZ M", True),
    ("ACME SERVE", "ACME SERVICE MONTANA SAS", True),
    ("ANA GOMEZ", "ANA LUCIA", False),
    ("CARLOS", "CARLOS ANDRES", False),             # una sola palabra no basta
    ("", "ANA", False),
])
def test_nombres_similares(a, b, igual):
    assert terceros.similares(a, b) is igual


def test_posibles_repetidos(admin, cajero, venta):
    venta(admin, guia="870000000001", es_credito=True, tercero_nombre="Acme Service Montaña SAS", cuenta_id=None)
    _cliente(admin, "Acme Serve")
    _cliente(admin, "Tienda Muestra")
    _cliente(admin, "TiendaMuestra")
    _cliente(admin, "Mario Ruiz", documento="111")
    _cliente(admin, "Mario Ruíz Pérez", documento="222")                        # documentos distintos: no se juntan
    r = admin.get("/api/terceros/parecidos")
    assert r.status_code == 200
    grupos = [sorted(c["nombre"] for c in g["clientes"]) for g in r.json()]
    assert ["Acme Serve", "Acme Service Montaña SAS"] in grupos
    assert ["Tienda Muestra", "TiendaMuestra"] in grupos
    assert not any("Mario Ruiz" in g for g in grupos)
    legal = next(g for g in r.json() if any(c["nombre"] == "Acme Serve" for c in g["clientes"]))
    assert legal["clientes"][0]["nombre"] == "Acme Service Montaña SAS"         # el de más movimientos primero
    assert legal["deuda"] == 12000
    assert cajero.get("/api/terceros/parecidos").status_code == 403


def test_unificar_no_pierde_datos(admin, cajero, venta, sql):
    venta(admin, guia="880000000001", es_credito=True, tercero_nombre="Acme Service Montaña SAS", cuenta_id=None)
    venta(admin, guia="880000000002", es_credito=True, tercero_nombre="Acme Serve", cuenta_id=None)
    filas = {f["nombre"]: f["id"] for f in admin.get("/api/clientes?q=acme").json()["filas"]}
    queda, sale = filas["Acme Service Montaña SAS"], filas["Acme Serve"]
    admin.patch(f"/api/terceros/{sale}", json={"telefono": "3112223344", "documento": "900123456",
                                               "notas": "Paga los viernes"})
    sql("INSERT INTO adjuntos(tercero_id, nombre, ruta) VALUES (?, 'rut.pdf', 'terceros/rut.pdf')", (sale,))
    assert cajero.post("/api/terceros/unificar", json={"conservar_id": queda, "eliminar_ids": [sale]}).status_code == 403
    r = admin.post("/api/terceros/unificar", json={"conservar_id": queda, "eliminar_ids": [sale]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["movimientos_actualizados"] == 1 and d["documentos"] == 1 and d["eliminados"] == ["Acme Serve"]
    assert d["copiados"] == {"telefono": "3112223344", "documento": "900123456", "notas": "Paga los viernes"}
    assert d["tercero"]["telefono"] == "3112223344" and d["tercero"]["notas"] == "Paga los viernes"
    assert admin.get(f"/api/terceros/{sale}/ficha").status_code == 404
    assert admin.get(f"/api/cartera/cliente/{queda}").json()["total_pendiente"] == 24000
    # Revisión: la bitácora guardaba solo los números de los clientes que se borran ([sale]); borrados, ya no se sabía
    # quiénes eran. Ahora guarda número y nombre de los que de verdad se unieron (no el que se conserva ni uno que no
    # existe), y el Historial sigue contándolos.
    assert json.loads(_bitacora(sql, "unificar", queda)[0]["detalle"]) == [{"id": sale, "nombre": "Acme Serve"}]
    from app.services import historial
    assert historial._frase_otros("unificar", "tercero", _bitacora(sql, "unificar", queda)[0]["detalle"], queda,
                                  {"terceros": {queda: "Acme Service Montaña SAS"}}) == \
        "Unificó 2 clientes repetidos en uno solo: Acme Service Montaña SAS."
    # otra pestaña unifica lo mismo (o el nombre ya se borró): lo dice, no anota nada en la bitácora
    r = admin.post("/api/terceros/unificar", json={"conservar_id": queda, "eliminar_ids": [sale, queda, 99999]})
    assert r.status_code == 409 and "ya no existen" in r.json()["detail"]
    assert len(_bitacora(sql, "unificar", queda)) == 1
    r = admin.post("/api/terceros/unificar", json={"conservar_id": 99999, "eliminar_ids": [queda]})
    assert r.status_code == 404


def test_unificar_anota_en_las_notas_los_datos_distintos(admin):
    # Revisión (SER-16): si los dos tenían teléfono (o documento, correo, dirección) y eran distintos, el del que se
    # borraba se perdía. Ahora queda anotado en las notas del que se conserva; lo igual (aunque con espacios) no se repite.
    queda = _cliente(admin, "Rosa Elena Díaz", telefono="315 999 8877", documento="59812345",
                     notas="Oficina en el centro")["id"]
    sale = _cliente(admin, "Rosa Díaz", telefono="3001112233", documento="59.812.345",
                    direccion="Cra 25 # 18-40", correo="rosa@ejemplo.co")["id"]
    r = admin.post("/api/terceros/unificar", json={"conservar_id": queda, "eliminar_ids": [sale]})
    assert r.status_code == 200, r.text
    t = r.json()["tercero"]
    assert t["telefono"] == "315 999 8877" and t["documento"] == "59812345"
    assert t["direccion"] == "Cra 25 # 18-40" and t["correo"] == "rosa@ejemplo.co"
    assert t["notas"] == "Oficina en el centro · Otro teléfono: 3001112233"
    assert r.json()["copiados"]["notas"] == t["notas"]


def test_la_busqueda_de_terceros_de_antes_sigue_igual(admin, cajero, permisos, venta):
    venta(admin, guia="890000000001", valor=6000, es_credito=True, tercero_nombre="Lina Paz", cuenta_id=None)
    t = admin.get("/api/terceros?q=lina").json()
    assert t[0]["nombre"] == "Lina Paz" and t[0]["saldo_pendiente"] == 6000 and t[0]["movimientos"] == 1
    permisos(cartera=False)
    assert cajero.get("/api/terceros?q=lina").json()[0]["saldo_pendiente"] is None
