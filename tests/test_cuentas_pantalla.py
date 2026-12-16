"""Bancos y Nequi: la pantalla (CU1-CU8) y el movimiento completo que pide el editor desde el extracto.

La pantalla la arma static/js/cuentas.js con las rutas de app/web/cuentas.py. Aquí se revisa lo que entrega el
servidor (la plantilla con sus piezas y lo que ve cada rol) y las reglas de la guía (docs/INTERFAZ.md §13 y §25) en la
plantilla, el JavaScript y la hoja de estilos de la pantalla: sin style=, sin ventanas nuevas, sin confirm()/alert(),
sin fetch() suelto, sin toISOString() y sin innerHTML.
"""
from __future__ import annotations

import re

from app.config import APP_DIR
from app.util import hoy_local

PLANTILLA = APP_DIR / "templates" / "cuentas.html"
JS = APP_DIR / "static" / "js" / "cuentas.js"
CSS = APP_DIR / "static" / "css" / "paginas" / "cuentas.css"


def _sin_comentarios(texto: str) -> str:
    texto = re.sub(r"\{#.*?#\}", "", texto, flags=re.S)
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.S)
    texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", texto)


# ---------------------------------------------------------------------------------------------------------------------
# La página
# ---------------------------------------------------------------------------------------------------------------------
def test_la_pantalla_de_la_administradora(admin):
    r = admin.get("/cuentas")
    assert r.status_code == 200 and r.template.name == "cuentas.html"
    h = r.text
    assert "<h1>Bancos y Nequi</h1>" in h                         # el título es el del menú
    assert re.search(r'<link rel="stylesheet" href="/static/css/paginas/cuentas\.css\?v=\d+">', h)
    assert re.search(r'<script src="/static/js/cuentas\.js\?v=\d+"></script>', h)
    assert 'class="pagina pagina-fija"' in h and 'x-data="cuentas"' in h
    # CU2: registrar con Ctrl+G, en cuatro clases; el GMF se calcula de «Valor de la operación»
    assert "Registrar movimiento" in h and 'aria-keyshortcuts="Control+G"' in h
    for clase in ("Entrada", "Salida", "GMF o comisión", "Traslado"):
        assert f'data-t="{clase}"' in h, clase
    assert "Valor de la operación" in h and "data-acepta-lectura" in h
    # F06 y F11: diálogos de la administradora
    assert "¿Con cuánto empezó el día cada cuenta?" in h and 'id="cu-partida-titulo"' in h
    assert 'id="cu-verificar-titulo"' in h and "Tomar este saldo como nuevo punto de partida" in h
    assert 'href="/configuracion/cuentas"' in h
    # estados de carga de la lista y del extracto
    assert h.count('class="fallo"') >= 2 and "Reintentar" in h


def test_la_pantalla_del_cajero_sin_lo_de_la_administradora(cajero, permisos):
    permisos(bancos=True)
    r = cajero.get("/cuentas")
    assert r.status_code == 200 and r.template.name == "cuentas.html"
    h = r.text
    assert "Registrar movimiento" in h and 'x-data="cuentas"' in h
    assert "¿Con cuánto empezó el día cada cuenta?" not in h and 'id="cu-verificar-titulo"' not in h
    assert "/configuracion/cuentas" not in h and 'data-admin="no"' in h


def test_ver_esos_movimientos_solo_con_la_casilla_movimientos(admin, cajero, permisos):
    """QA1-administradora-03: el aviso de lo anterior al saldo inicial lleva a Movimientos solo a quien puede verlo."""
    assert "Ver esos movimientos" in admin.get("/cuentas").text
    permisos(bancos=True, movimientos=True)
    assert "Ver esos movimientos" in cajero.get("/cuentas").text
    permisos(bancos=True, movimientos=False)
    h = cajero.get("/cuentas").text
    assert 'x-data="cuentas"' in h and "Ver esos movimientos" not in h


def test_el_cajero_sin_la_casilla_bancos_va_a_la_caja(cajero, permisos):
    permisos(bancos=False)
    r = cajero.get("/cuentas", follow_redirects=False)
    # a la caja, con el aviso de la casilla que le falta (comun.ir_sin_permiso, QA1-cajero-17)
    assert r.status_code == 303 and r.headers["location"] == "/caja?sin-permiso=bancos"


# ---------------------------------------------------------------------------------------------------------------------
# Reglas de la guía en los archivos de la pantalla
# ---------------------------------------------------------------------------------------------------------------------
def test_plantilla_sin_estilos_ni_ventanas():
    texto = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    assert not re.search(r"[\s:]style\s*=", texto) and "<style" not in texto
    assert "_blank" not in texto and "window.open" not in texto
    assert not re.search(r"""(?:src|href)=["'](?:/static/|https?://)""", texto)
    for prohibido in ("◀", "▶", "☰", "▲", "▼", "&times;", "×", "→", "←"):
        assert prohibido not in texto, prohibido
    assert "pruebas-nucleo" not in texto


def test_javascript_con_el_nucleo():
    texto = _sin_comentarios(JS.read_text(encoding="utf-8"))
    for prohibido in ("confirm(", "alert(", "prompt(", "fetch(", "toISOString", "innerHTML", "window.open",
                      "_blank", "location.href =", "errorToast", "toast("):
        assert prohibido not in texto.replace("confirmar(", "").replace("Alpine.", ""), prohibido
    assert "Alpine.data('cuentas'" in texto
    assert "tokenEnvio()" in texto and "token_envio" in texto          # SER-01: lo que crea un movimiento
    assert "descargar(" in texto and "/extracto.xlsx" in texto          # REN-04: el Excel de la pantalla


def test_lo_que_arreglo_la_revision_sigue_en_su_sitio():
    """Revisión (pruebas en pantalla en trabajo/cuentas/revision): «Reintentar» de la lista trae también el extracto
    y lo que pidió la dirección; el extracto largo se pinta por tandas (REN-02); sin saldo inicial, «Verificar» no
    compara contra lo registrado contado desde cero; un doble clic en el lápiz no abre dos editores."""
    plantilla = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    js = _sin_comentarios(JS.read_text(encoding="utf-8"))
    assert "'@click': 'reintentarLista()'" in plantilla and "async reintentarLista()" in js
    assert 'x-for="m in vista"' in plantilla and "pintar(r.filas" in js
    assert "v.programa = v.cuenta.sin_partida ? null : e.saldo_final" in js
    assert "unico: 'cuentas-editar'" in js
    assert 'x-text="etiquetaFila(m)"' in plantilla                     # «Entrega de efectivo…» sin «Entrega» delante


def test_lo_que_arreglo_la_ronda_1_de_qa_sigue_en_su_sitio():
    """QA ronda 1. Comprobado en el navegador, con las funciones del componente y datos armados
    (trabajo/qa/ronda-1/corregir-cuentas/s/comprobar_js.py) y con teclado y ratón (s/reproducir.py):
    - 04: «Todo» y «Ver todo» nunca empiezan después de hoy, aunque el saldo inicial empiece mañana (la caja ajustada
      al cuadre de hoy): armaban «Del 08/12/2026 al 07/12/2026» con un error rojo.
    - 13: «Movimientos del 1 de octubre de 2024 al 7 de diciembre de 2026»: si los años son distintos, las dos fechas
      llevan el año (decía «… al 7 de diciembre», que se lee como 2024).
    - 03: el extracto vacío decía «no entró ni salió dinero» aunque hubiera movimientos antes del saldo inicial; ahora
      el título y el texto lo dicen, y el aviso lleva a Movimientos con esa cuenta y esas fechas. La lista de
      «Verificar saldo» decía «No hay movimientos en esas fechas» en el mismo caso.
    - 01: «Verificar saldo» de hoy pide el saldo de ahora (el día no ha terminado) y Registrar movimiento avisa si la
      fecha es anterior al saldo inicial de la cuenta."""
    plantilla = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    js = _sin_comentarios(JS.read_text(encoding="utf-8"))
    # 04
    assert "inicioTodo(id = this.cuenta)" in js and "return p > this.hoy ? this.hoy : p;" in js
    assert js.count("this.inicioTodo(") >= 3, "ponerRango, rangoActual y elegir"
    assert "this.primeraDe[this.cuenta] || h" not in js and "this.primeraDe[c.id] || this.hoy" not in js
    # 13
    assert "${diaMes(desde, otroAnio)} al ${diaMes(hasta, otroAnio || null)}" in js
    # 03
    assert 'x-text="tituloVacio()"' in plantilla and "Sin movimientos en estas fechas</h3>" not in plantilla
    assert "e.n_antes_de_partida" in js[js.index("textoVacio() {"):js.index("avisoAntes() {")]
    assert "'Ver esos movimientos'" in plantilla and "':href': 'enlaceAntes()'" in plantilla
    assert "{%- if permisos and permisos.movimientos %}" in PLANTILLA.read_text(encoding="utf-8")
    assert 'x-text="verVacio()"' in plantilla and "en esas fechas.</p>" not in plantilla   # lo mismo en «Verificar saldo»
    # 01
    assert 'x-text="verAyudaSaldo()"' in plantilla and "Al terminar ese día.</p>" not in plantilla
    assert 'x-text="regAvisoPartida()"' in plantilla and "regAvisoPartida() {" in js


def test_hoja_de_estilos_con_los_tokens():
    css = _sin_comentarios(CSS.read_text(encoding="utf-8"))
    assert "@import" not in css and "http" not in css
    assert not re.search(r"font-weight:\s*[5-6]00", css)
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b", css)                  # colores solo con los tokens de sistema.css
    assert "outline: none" not in css and "outline:none" not in css


# ---------------------------------------------------------------------------------------------------------------------
# El movimiento completo para el editor (GET /api/cuentas/{id}/movimientos/{mov_id})
# ---------------------------------------------------------------------------------------------------------------------
def _registrar(cliente, **campos):
    r = cliente.post("/api/movimientos", json={"fecha": hoy_local(), "tipo": "ingreso", "valor": 10000, **campos})
    assert r.status_code == 200, r.text
    return r.json()


def test_movimiento_completo_de_la_cuenta(admin, cuentas):
    n1, efectivo = cuentas["nequi1"], cuentas["efectivo"]
    venta = _registrar(admin, cuenta_id=n1, guia="555555555555", tercero_nombre="Ana Ruiz", descripcion="Envío")
    traslado = _registrar(admin, tipo="transferencia", cuenta_id=efectivo, cuenta_destino_id=n1, valor=50000)
    r = admin.get(f"/api/cuentas/{n1}/movimientos/{venta['id']}")
    assert r.status_code == 200
    m = r.json()
    for clave in ("id", "fecha", "tipo", "valor", "cuenta_id", "categoria_id", "guia", "descripcion", "tercero",
                  "cuenta", "n_adjuntos"):
        assert clave in m, clave
    assert m["id"] == venta["id"] and m["tercero"] == "Ana Ruiz" and m["cuenta"] == "Nequi 1"
    # un traslado es de las dos cuentas
    assert admin.get(f"/api/cuentas/{efectivo}/movimientos/{traslado['id']}").status_code == 200
    assert admin.get(f"/api/cuentas/{n1}/movimientos/{traslado['id']}").status_code == 200


def test_movimiento_de_otra_cuenta_o_que_no_existe(admin, cuentas):
    venta = _registrar(admin, cuenta_id=cuentas["nequi1"])
    r = admin.get(f"/api/cuentas/{cuentas['nequi2']}/movimientos/{venta['id']}")
    assert r.status_code == 404 and r.json()["detail"] == "Ese movimiento no es de esta cuenta."
    r = admin.get(f"/api/cuentas/{cuentas['nequi1']}/movimientos/999999")
    assert r.status_code == 404 and r.json()["detail"] == "El movimiento no existe."


def test_movimiento_completo_con_el_cajero(admin, cajero, cuentas, permisos):
    venta = _registrar(admin, cuenta_id=cuentas["nequi1"])
    assert cajero.get(f"/api/cuentas/{cuentas['nequi1']}/movimientos/{venta['id']}").status_code == 200
    permisos(bancos=False)
    assert cajero.get(f"/api/cuentas/{cuentas['nequi1']}/movimientos/{venta['id']}").status_code == 403
