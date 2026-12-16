"""Cartera por la API y sus documentos: lista, lo que debe un cliente, cobro con token (SER-01), recibo, estado de
cuenta (documento y Excel), recordatorio, lo que ve el cajero (F15) y las pantallas."""
from __future__ import annotations

import io
import re

import pytest
from openpyxl import load_workbook


def _credito(admin, venta, cliente, guia, valor, fecha):
    r = venta(admin, guia=guia, valor=valor, fecha=fecha, es_credito=True, tercero_nombre=cliente, cuenta_id=None)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def cart(admin, venta, sql):
    """Ana debe dos guías ($ 20.000), Beto una ($ 5.000) y queda un crédito sin cliente ($ 3.000)."""
    a1 = _credito(admin, venta, "Ana Gómez", "800000000001", 12000, "2026-03-01")
    a2 = _credito(admin, venta, "Ana Gómez", "800000000002", 8000, "2026-03-05")
    b1 = _credito(admin, venta, "Beto Ruiz", "800000000003", 5000, "2026-03-09")
    s1 = _credito(admin, venta, "Quien Sea", "800000000004", 3000, "2026-03-02")
    sql("UPDATE movimientos SET tercero_id = NULL WHERE id = ?", (s1["id"],))       # como llegan del Excel
    return {"ana": a1["tercero_id"], "beto": b1["tercero_id"], "a1": a1["id"], "a2": a2["id"], "b1": b1["id"],
            "s1": s1["id"]}


# ---------------------------------------------------------------------------------------------------------------------
# Lista y cliente
# ---------------------------------------------------------------------------------------------------------------------
def test_la_cartera_separa_con_cliente_y_sin_cliente(admin, cart):
    r = admin.get("/api/cartera")
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["n_clientes"] == 2 and c["total"] == 28000 and c["n_creditos"] == 4
    assert c["con_cliente"]["valor"] == 25000 and c["sin_cliente"]["valor"] == 3000
    assert [x["nombre"] for x in c["clientes"]] == ["Ana Gómez", "Beto Ruiz"]
    ana = c["clientes"][0]
    assert ana["pendientes"] == 2 and sum(ana["tramos"]) == 20000 and len(ana["tramos"]) == 4


def test_el_cajero_sin_la_casilla_no_ve_la_lista_pero_cobra(admin, cajero, permisos, cart):
    permisos(cartera=False)
    r = cajero.get("/api/cartera")
    assert r.status_code == 403
    assert r.json()["detail"] == ("No tiene permiso para ver la cartera completa. Para cobrar, busque al cliente: "
                                  "verá lo que debe.")
    d = cajero.get(f"/api/cartera/cliente/{cart['ana']}")
    assert d.status_code == 200 and d.json()["total_pendiente"] == 20000
    permisos()
    assert cajero.get("/api/cartera").status_code == 200


def test_lo_que_debe_un_cliente_y_los_sin_cliente(admin, cart):
    d = admin.get(f"/api/cartera/cliente/{cart['ana']}").json()
    assert d["tercero"]["nombre"] == "Ana Gómez"
    assert [p["id"] for p in d["pendientes"]] == [cart["a1"], cart["a2"]]          # el más antiguo primero
    assert all(isinstance(p["dias"], int) for p in d["pendientes"])
    sin = admin.get("/api/cartera/cliente/0").json()
    assert sin["tercero"] is None and [p["id"] for p in sin["pendientes"]] == [cart["s1"]]
    assert admin.get("/api/cartera/cliente/99999").status_code == 404


def test_pagos_recibidos_dice_cuantos_hay_y_trae_los_demas_por_partes(app, admin, cajero, cuentas):
    """QA1-cifras-04: con 144 pagos de créditos sin cliente, la API devolvía 100 y la pantalla decía «Pagos recibidos
    100», sin avisar que faltaban. Ahora n_pagos trae el total y ?pagos=N, los N más recientes (la pantalla pide más
    con «Mostrar más»)."""
    from app import db
    from app.services import cartera
    from app.services import movimientos as mv
    from app.services.categorizar import Categorizador
    c = db.conectar(app.state.settings.db_path)
    try:
        with db.transaccion(c):
            envios = Categorizador(c).id_por_clave("envios")
            for i in range(103):
                cid = mv.crear(c, fecha=f"2026-01-{1 + i % 28:02d}", tipo="ingreso", valor=1000, es_credito=True,
                               guia=f"81{i:010d}", categoria_id=envios)
                cartera.cobrar(c, [cid], "2026-02-10", cuentas["efectivo"])
    finally:
        c.close()
    d = admin.get("/api/cartera/cliente/0").json()
    assert (len(d["pagos"]), d["n_pagos"], len(d["cobrados"]), d["n_cobrados"]) == (100, 103, 103, 103)
    mas = admin.get("/api/cartera/cliente/0?pagos=200").json()
    assert (len(mas["pagos"]), mas["n_pagos"]) == (103, 103)
    assert [p["id"] for p in mas["pagos"][:100]] == [p["id"] for p in d["pagos"]]
    assert len(cajero.get("/api/cartera/cliente/0?pagos=200").json()["pagos"]) == 103     # cobrar no pide la casilla
    r = admin.get("/api/cartera/cliente/0?pagos=muchos")
    assert r.status_code == 422 and "pagos" in r.json()["detail"]


# ---------------------------------------------------------------------------------------------------------------------
# Cobro
# ---------------------------------------------------------------------------------------------------------------------
def _cobrar(cliente, ids, cuentas, fecha="2026-03-10", token="cobro-prueba-0001"):
    return cliente.post("/api/cartera/cobrar", json={"credito_ids": ids, "fecha": fecha,
                                                     "cuenta_id": cuentas["efectivo"], "token_envio": token})


def test_cobrar_dos_veces_el_mismo_envio_registra_un_solo_pago(admin, cuentas, cart):
    r1 = _cobrar(admin, [cart["a1"], cart["a2"]], cuentas)
    assert r1.status_code == 200, r1.text
    pago = r1.json()
    assert pago["valor"] == 20000 and pago["tercero_id"] == cart["ana"]
    r2 = _cobrar(admin, [cart["a1"], cart["a2"]], cuentas)
    assert r2.status_code == 200 and r2.json()["id"] == pago["id"]
    d = admin.get(f"/api/cartera/cliente/{cart['ana']}").json()
    assert d["pendientes"] == [] and d["pagos"][0]["id"] == pago["id"] and d["pagos"][0]["creditos"] == 2
    # otro envío con lo ya cobrado
    r3 = _cobrar(admin, [cart["a1"]], cuentas, token="cobro-prueba-0002")
    assert r3.status_code == 400 and "ya no está pendiente" in r3.json()["detail"]


def test_cobrar_rechaza_fechas_y_envios_no_validos(admin, cuentas, cart):
    r = _cobrar(admin, [cart["b1"]], cuentas, fecha="2026-03-01", token="cobro-prueba-0003")
    assert r.status_code == 400 and "anterior al crédito más reciente que paga" in r.json()["detail"]
    r = _cobrar(admin, [cart["b1"]], cuentas, token="x y")
    assert r.status_code == 400 and "identificador del envío" in r.json()["detail"]
    r = _cobrar(admin, [], cuentas, token="cobro-prueba-0004")
    assert r.status_code == 400 and "al menos un crédito" in r.json()["detail"]


def test_cobrar_en_un_mes_cerrado(admin, cuentas, cart, sql):
    sql("INSERT INTO meses_cerrados(anio, mes, cerrado_en) VALUES (2026, 3, '2026-04-03 10:00:00')")
    r = _cobrar(admin, [cart["b1"]], cuentas, token="cobro-prueba-0005")
    assert r.status_code == 423
    assert admin.get(f"/api/cartera/cliente/{cart['beto']}").json()["total_pendiente"] == 5000


def test_el_cajero_no_cobra_en_un_dia_con_la_caja_cerrada(admin, cajero, cuentas, cart, sql):
    sql("INSERT INTO cierres(fecha, cerrado, cerrado_en) VALUES ('2026-03-10', 1, '2026-03-10 19:00:00')")
    r = _cobrar(cajero, [cart["b1"]], cuentas, token="cobro-prueba-0006")
    assert r.status_code == 423 and "ya está cerrada" in r.json()["detail"]
    assert admin.get(f"/api/cartera/cliente/{cart['beto']}").json()["total_pendiente"] == 5000
    r = _cobrar(cajero, [cart["b1"]], cuentas, fecha="2026-03-11", token="cobro-prueba-0007")
    assert r.status_code == 200, r.text                                         # otro día abierto, sí


# ---------------------------------------------------------------------------------------------------------------------
# Recibo y estado de cuenta
# ---------------------------------------------------------------------------------------------------------------------
def test_recibo_del_pago(admin, cajero, cuentas, cart):
    pago = _cobrar(admin, [cart["a1"], cart["a2"]], cuentas).json()
    r = admin.get(f"/imprimir/recibo/{pago['id']}")
    assert r.status_code == 200, r.text
    for texto in ("Recibo de pago", "Ana Gómez", "800000000001", "800000000002", "VEINTE MIL PESOS M/CTE",
                  f"/cartera?cliente={cart['ana']}"):
        assert texto in r.text, texto
    assert cajero.get(f"/imprimir/recibo/{pago['id']}").status_code == 200       # el cajero reimprime
    assert admin.get(f"/imprimir/recibo/{cart['b1']}").status_code == 404        # un crédito no es un pago
    assert admin.get("/imprimir/recibo/99999").status_code == 404


def test_estado_de_cuenta_impreso(admin, cuentas, cart):
    r = admin.get(f"/imprimir/estado-cuenta/{cart['ana']}")
    assert r.status_code == 200, r.text
    for texto in ("Estado de cuenta", "Ana Gómez", "800000000001", "800000000002", "Marzo de 2026"):
        assert texto in r.text, texto
    r = admin.get(f"/imprimir/estado-cuenta/{cart['ana']}?desde=2026-03-05&hasta=2026-03-01")
    assert r.status_code == 400 and "posterior a la final" in r.text
    assert admin.get("/imprimir/estado-cuenta/99999").status_code == 404
    _cobrar(admin, [cart["a1"]], cuentas)
    r = admin.get(f"/imprimir/estado-cuenta/{cart['ana']}?desde=2026-03-01&pagos=1")
    assert r.status_code == 200 and "Pagos recibidos" in r.text


def test_estado_de_cuenta_en_excel(admin, cart, sql):
    sql("UPDATE movimientos SET destinatario = '=1+1' WHERE id = ?", (cart["a1"],))
    r = admin.get(f"/api/cartera/cliente/{cart['ana']}/estado-cuenta.xlsx")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert 'filename="estado_de_cuenta_ana_gomez_' in r.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(r.content)).active
    assert str(ws["A1"].value).startswith("Estado de cuenta · Ana Gómez")
    rotulos = {str(f[1].value): f for f in ws.iter_rows() if f[1].value is not None}
    assert rotulos["Total a pagar"][5].value == 20000 and rotulos["Subtotal marzo de 2026"][5].value == 20000
    celdas = [c for f in ws.iter_rows() for c in f if c.value == "=1+1"]
    assert celdas and all(c.data_type == "s" for c in celdas)                  # texto, nunca fórmula
    assert admin.get("/api/cartera/cliente/99999/estado-cuenta.xlsx").status_code == 404


def test_la_cartera_completa_en_excel(admin, cajero, permisos, cart):
    r = admin.get("/api/cartera/exportar.xlsx")
    assert r.status_code == 200, r.text
    assert 'filename="cartera_' in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Cartera", "Guías pendientes"]
    hoja = {str(f[0].value): f for f in wb["Cartera"].iter_rows() if f[0].value is not None}
    assert hoja["Ana Gómez"][3].value == 2 and hoja["Ana Gómez"][10].value == 20000
    assert hoja["Créditos sin cliente"][10].value == 3000
    assert hoja["Total por cobrar"][10].value == 28000
    guias = [f for f in wb["Guías pendientes"].iter_rows(min_row=5, values_only=True) if f[0] and f[0] != "Total"]
    assert len(guias) == 4 and guias[-1][0] == "Sin cliente"
    permisos(cartera=False)
    assert cajero.get("/api/cartera/exportar.xlsx").status_code == 403


def test_textos_de_los_documentos_de_la_cartera(admin, cuentas, cart):
    # Revisión: el Excel decía «Total con cliente (1 clientes)» y los pagos del estado de cuenta tenían dos columnas
    # «Guías» (los números y cuántas): ahora «Guías» y «Cantidad», igual en el impreso y en el Excel. Con los abonos la
    # lista trae también las guías que un pago solo abonó: no se llaman «pagadas» (revisión con los datos reales).
    _cobrar(admin, [cart["b1"]], cuentas)
    wb = load_workbook(io.BytesIO(admin.get("/api/cartera/exportar.xlsx").content))
    assert "Total con cliente (1 cliente)" in [str(f[0].value) for f in wb["Cartera"].iter_rows()]
    assert str(wb["Guías pendientes"]["A2"].value).endswith("· 3 guías")
    _cobrar(admin, [cart["a1"]], cuentas, token="cobro-prueba-0010")
    html = admin.get(f"/imprimir/estado-cuenta/{cart['ana']}?desde=2026-03-01&pagos=1").text
    cabeza = re.search(r'class="doc-tabla doc-estado-pagos".*?<thead>(.*?)</thead>', html, re.S).group(1)
    assert re.findall(r"<th[^>]*>([^<]+)</th>", cabeza) == ["Fecha", "Guías", "Forma de pago", "Cantidad", "Valor"]
    ws = load_workbook(io.BytesIO(admin.get(f"/api/cartera/cliente/{cart['ana']}/estado-cuenta.xlsx",
                                            params={"desde": "2026-03-01", "incluir_pagos": "true"}).content)).active
    cabezas = [[c.value for c in f] for f in ws.iter_rows() if f[0].value == "FECHA"]
    assert len(cabezas) == 2 and cabezas[1][:3] == ["FECHA", "GUÍAS", "FORMA DE PAGO"]
    assert cabezas[1][4:6] == ["CANTIDAD", "VALOR"]


def test_la_pistola_encuentra_la_guia_pendiente(admin, cajero, permisos, cart, sql):
    r = admin.get("/api/cartera/guia/800000000002").json()
    assert [(x["id"], x["tercero_id"], x["nombre"]) for x in r] == [(cart["a2"], cart["ana"], "Ana Gómez")]
    sql("INSERT INTO guias_plataforma(guia, codigo_impresion) VALUES ('800000000003', 'IMP-77001')")
    assert [x["id"] for x in admin.get("/api/cartera/guia/IMP-77001").json()] == [cart["b1"]]
    assert admin.get("/api/cartera/guia/999999999").json() == []
    permisos(cartera=False)                                                     # cobrar no necesita la casilla
    assert cajero.get("/api/cartera/guia/800000000004").json()[0]["tercero_id"] is None


def test_recordatorio(admin, cart):
    r = admin.get(f"/api/cartera/cliente/{cart['ana']}/recordatorio")
    assert r.status_code == 200
    d = r.json()
    assert d["n_guias"] == 2 and d["valor"] == 20000
    assert d["texto"].startswith("Buen día. Le escribimos de Prontoenvíos Pasto. A la fecha tiene 2 guías pendientes "
                                 "por $ 20.000; la más antigua es del 1 de marzo")
    nadie = admin.post("/api/terceros", json={"nombre": "Sin Deuda"}).json()
    assert admin.get(f"/api/cartera/cliente/{nadie['id']}/recordatorio").json()["texto"] is None
    assert admin.get("/api/cartera/cliente/99999/recordatorio").status_code == 404


# ---------------------------------------------------------------------------------------------------------------------
# Pantallas
# ---------------------------------------------------------------------------------------------------------------------
def test_pantalla_de_cartera(admin, cajero, permisos, cart):
    r = admin.get("/cartera")
    assert r.status_code == 200
    for texto in ("Cartera", "Con cliente", "Sin cliente", "Registrar pago", "Más de 90", "Solo vencidos",
                  "/cartera/depurar"):
        assert texto in r.text, texto
    permisos(cartera=False)
    r = cajero.get("/cartera")
    assert r.status_code == 200 and "Registrar pago" in r.text
    assert "/cartera/depurar" not in r.text                                    # depurar es de la administradora


def test_cartera_conserva_lapiz_enlace_a_la_caja_nota_y_confirmacion(admin, cajero, permisos, cuentas, cart):
    """Revisión (ui.md §2.6, «CONSERVAR SÍ O SÍ»): el rediseño había quitado el lápiz de cada crédito, el enlace de
    cada fecha a la caja, la nota del pago y la confirmación con la cantidad y el valor. Vuelven: lápiz y enlaces con la
    casilla «movimientos» (la administradora siempre; el cajero sin ella no ve otros días ni los edita), y la
    confirmación con la nota para todos. La nota llega al servidor como `descripcion`."""
    from pathlib import Path
    r = admin.get("/cartera")
    assert r.status_code == 200
    for texto in ("editarMovimiento({ id: g.id })", "'/caja/' + g.fecha", "'/caja/' + p.fecha", 'x-dialogo="cpAbierto"',
                  'id="ca-cp-nota"', "tituloConfirmarPago()", "tabla-acciones-ocultas"):
        assert texto in r.text, texto
    permisos(movimientos=False)
    r = cajero.get("/cartera")
    assert r.status_code == 200
    for texto in ("editarMovimiento({ id: g.id })", "'/caja/' + g.fecha", "'/caja/' + p.fecha"):
        assert texto not in r.text, texto
    assert 'x-dialogo="cpAbierto"' in r.text and 'id="ca-cp-nota"' in r.text
    js = (Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "cartera.js").read_text(encoding="utf-8")
    assert "descripcion: this.nota.trim() || null" in js and "this.cpAbierto = true" in js
    r = cajero.post("/api/cartera/cobrar", json={"credito_ids": [cart["b1"]], "fecha": "2026-03-10",
                                                 "cuenta_id": cuentas["efectivo"], "descripcion": "Lo trajo la hija",
                                                 "token_envio": "cobro-prueba-0099"})
    assert r.status_code == 200, r.text
    assert r.json()["descripcion"].endswith(" · Lo trajo la hija") and r.json()["descripcion"].startswith("Pago de crédito")


def test_pantalla_de_clientes(admin, cajero):
    r = admin.get("/clientes")
    assert r.status_code == 200 and "Posibles repetidos" in r.text
    r = cajero.get("/clientes")
    assert r.status_code == 200 and "Posibles repetidos" not in r.text


def test_la_pistola_no_escribe_ni_guarda_en_los_campos_de_cartera_depurar_y_clientes():
    """Revisión: con el cursor en «Valor que entrega» la lectura (doce cifras y Enter) marcaba todas las guías y decía
    «Sobran $ 573.469.827.825»; en el teléfono la guardaba como teléfono (PATCH); en «Nombre del cliente» de Depurar
    creaba el cliente «…570361800825» y le asignaba las guías; en la búsqueda, la fecha o «Recibido en» se perdía.
    Las tres pantallas escuchan la pistola en modo documento (el campo vuelve a su texto y el Enter no corre) y
    ningún campo suyo recibe la lectura (data-acepta-lectura). Comprobado con Edge y la ráfaga a 6 ms
    (trabajo/cartera/revision/r02_pistola.py)."""
    import re
    from pathlib import Path
    app = Path(__file__).resolve().parent.parent / "app"
    for js in ("cartera.js", "cartera_depurar.js", "clientes.js"):
        texto = re.sub(r"/\*.*?\*/|//[^\n]*", "", (app / "static" / "js" / js).read_text(encoding="utf-8"), flags=re.S)
        llamadas = re.findall(r"LectorCodigo\.escuchar\((.*?)\);", texto, re.S)
        assert llamadas, js
        for llamada in llamadas:
            assert re.search(r"\{\s*modo:\s*'documento'\s*\}\s*$", llamada), f"{js}: {llamada}"
    for plantilla in ("cartera.html", "cartera_depurar.html", "clientes.html"):
        assert "data-acepta-lectura" not in (app / "templates" / plantilla).read_text(encoding="utf-8"), plantilla


def test_los_cuadros_no_se_cierran_con_el_doble_clic_que_los_abre():
    """Revisión: un doble clic en «Estado de cuenta», «Dar por pagados», «Nuevo cliente» o «Posibles repetidos» abría el
    cuadro y el segundo clic (en el fondo, o en la equis que queda encima del botón) lo cerraba en el acto o dejaba el
    foco afuera. Cada cuadro cierra con cierreSinDobleClic (no cierra por clic en el primer medio segundo; Esc sí) y el
    fondo no se lleva el foco. El de confirmar el pago no cierra por el fondo. Con Edge y ratón real:
    trabajo/cartera/revision/r15_doble_cuadros.py (antes 10 de 18, después 18 de 18)."""
    import re
    from pathlib import Path
    app = Path(__file__).resolve().parent.parent / "app"
    for plantilla, cuadros in (("cartera.html", ("ecAbierto", "dpAbierto")),
                               ("clientes.html", ("edAbierto", "repAbierto", "uniAbierto"))):
        texto = (app / "templates" / plantilla).read_text(encoding="utf-8")
        for cuadro in cuadros:
            velo = re.search(r'<div class="velo" hidden x-dialogo="' + cuadro + r'".*?<div class="dialogo', texto, re.S)
            assert velo, cuadro
            assert f"cierreSinDobleClic('{cuadro}')" in velo.group(0) and "@mousedown.self.prevent" in velo.group(0), cuadro
    velo = re.search(r'<div class="velo" hidden x-dialogo="cpAbierto".*?<div class="dialogo',
                     (app / "templates" / "cartera.html").read_text(encoding="utf-8"), re.S)
    assert "fondo: false" in velo.group(0) and "@mousedown.self.prevent" in velo.group(0)
    for js in ("cartera.js", "clientes.js"):
        texto = (app / "static" / "js" / js).read_text(encoding="utf-8")
        assert "cierreSinDobleClic(cual)" in texto and "como !== 'escape'" in texto and "r.abiertoEn < 500" in texto, js


def _codigo(ruta: str) -> str:
    """Un archivo de app/ sin sus comentarios (lo que corre, no lo que se dice de él)."""
    from pathlib import Path
    texto = (Path(__file__).resolve().parent.parent / "app" / ruta).read_text(encoding="utf-8")
    if ruta.endswith(".js"):
        return re.sub(r"/\*.*?\*/|^\s*//[^\n]*", "", texto, flags=re.S | re.M)
    return re.sub(r"\{#.*?#\}", "", texto, flags=re.S)


def _metodo(js: str, nombre: str) -> str:
    """El cuerpo de un método del componente (hasta la llave que lo cierra)."""
    inicio = re.search(r"\n\s*(?:async )?" + nombre + r"\([^)]*\)\s*\{", js)
    assert inicio, nombre
    i, nivel = inicio.end(), 1
    while nivel:
        nivel += {"{": 1, "}": -1}.get(js[i], 0)
        i += 1
    return js[inicio.end():i - 1]


def test_registrar_el_pago_desde_buscar_guia_llega_con_la_guia_marcada():
    """R2-04: «Registrar el pago» de Buscar guía abría Cartera en el cliente con todas sus guías sin marcar, y había que
    buscar la guía en la lista. Cartera lee ahora ?guia=<número> (además de ?cliente=) una sola vez y hace lo mismo que
    la pistola: abre al cliente que la debe, la marca, la muestra y la resalta; sin el sonido, que es la respuesta a una
    lectura. Si ya no está pendiente lo dice y abre al cliente de la dirección. La dirección queda sin «guia» (un F5 no
    la vuelve a marcar). Buscar guía manda la guía en urlCobrar (guias.js, de Movimientos: pedido R2-04). Probado en
    la pantalla real a 1366 y a 1920, también con el cajero sin la casilla «cartera»."""
    js = _codigo("static/js/cartera.js")
    init = _metodo(js, "init")
    assert re.search(r"urlEstado\.leer\(\{[^}]*\bguia: ''", init)
    assert re.search(r"if \(guia\) this\._abrirConGuia\(guia, u\.cliente\);\s*else if \(u\.cliente >= 0\)", init)
    abrir = _metodo(js, "_abrirConGuia")
    assert "await this.porGuia(codigo, { sonido: false })" in abrir        # el mismo camino que la pistola
    assert "this.elegir(Math.round(cliente))" in abrir and "this._escribirUrl()" in abrir
    assert re.search(r"urlEstado\.escribir\(\{[^}]*\bguia: ''", _metodo(js, "_escribirUrl"))   # de una sola vez
    pistola = _metodo(js, "porGuia")
    assert "{ sonido = true } = {}" in js and pistola.count("if (sonido) Sonido.") == 3
    assert "Sonido." not in re.sub(r"if \(sonido\) Sonido\.", "", pistola)  # ningún sonido sin preguntar
    assert re.search(r"return true;\s*$", pistola.rstrip()) and pistola.count("return false;") == 4
    assert "LectorCodigo.escuchar(codigo => this.porGuia(codigo), { modo: 'documento' })" in js   # la pistola suena


def test_imprimir_el_recibo_tiene_un_solo_nombre():
    """R2-06: después de registrar un pago, el aviso «Pago registrado» ofrecía «Imprimir recibo» y el botón de cada pago
    en «Pagos recibidos» se llamaba «Imprimir el recibo». Ahora los dos dicen «Imprimir el recibo», como «Ver el
    recibo» a su lado y como lo nombra el manual."""
    js = _codigo("static/js/cartera.js")
    html = _codigo("templates/cartera.html")
    aviso = re.findall(r"accion: \{ texto: '([^']+)', icono: 'imprimir', fn: \(\) => imprimir\('/imprimir/recibo/'", js)
    boton = re.findall(r'imprimir\(\'/imprimir/recibo/\' \+ p\.id\)"\s+aria-label="([^"]+)" title="([^"]+)"', html)
    assert aviso == ["Imprimir el recibo"], aviso
    assert boton == [("Imprimir el recibo", "Imprimir el recibo")], boton
    for nombre, texto in (("cartera.js", js), ("cartera.html", html)):
        assert "Imprimir recibo" not in texto, nombre


def test_textos_sin_exclamaciones():
    """CA7 (sin signos de exclamación), en las pantallas del área. Los abonos ya existen: Cartera los registra."""
    from pathlib import Path
    app = Path(__file__).resolve().parent.parent / "app"
    archivos = ["templates/cartera.html", "static/js/cartera.js", "templates/cartera_depurar.html",
                "static/js/cartera_depurar.js", "templates/clientes.html", "static/js/clientes.js",
                "templates/imprimir_recibo.html", "templates/imprimir_estado_cuenta.html"]
    for nombre in archivos:
        texto = (app / nombre).read_text(encoding="utf-8")
        assert "¡" not in texto, nombre
        assert "todo cobrado" not in texto.lower(), nombre
    assert "Nadie debe nada" in (app / "templates/cartera.html").read_text(encoding="utf-8")
