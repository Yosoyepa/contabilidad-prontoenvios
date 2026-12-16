"""La pantalla de la caja del día (templates/caja.html, static/js/caja.js, static/css/paginas/caja.css).

Lo que se puede revisar sin navegador: que la página arme lo que el comportamiento espera (raíz con la fecha, el día
de hoy en data-dia-hoy y no en data-hoy, que _Dia.revisar pisa; CJ19 la banda de un día que no es hoy desde el primer
momento), que cada función que la plantilla llama exista, que no queden piezas de la pantalla vieja (el diálogo del
reporte, FRO-12) y que el código no use lo prohibido (confirm, alert, ventanas nuevas, innerHTML, toISOString).
El recorrido con teclado y pistola se hizo en Edge (informe del área).
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from app.config import APP_DIR

DIA = "2026-03-10"
PLANTILLA = APP_DIR / "templates" / "caja.html"
JS = APP_DIR / "static" / "js" / "caja.js"
CSS = APP_DIR / "static" / "css" / "paginas" / "caja.css"
GLOBALES = [APP_DIR / "static" / "js" / "app.js", APP_DIR / "static" / "js" / "modales.js", JS]


def _raiz(html: str) -> str:
    """La etiqueta de apertura de la raíz de la página (div#caja)."""
    m = re.search(r'<div class="caja-pantalla" id="caja"[^>]*>', html, flags=re.S)
    assert m, "falta la raíz de la caja"
    return m.group(0)


# ---------------------------------------------------------------------------------------------------------------------
# La página
# ---------------------------------------------------------------------------------------------------------------------
def test_la_caja_de_hoy_arma_lo_que_necesita(admin):
    hoy = date.today().isoformat()
    h = admin.get("/caja").text
    raiz = _raiz(h)
    assert f'data-fecha="{hoy}"' in raiz and f'data-dia-hoy="{hoy}"' in raiz and 'data-admin="1"' in raiz
    assert " data-hoy=" not in raiz                    # _Dia.revisar pisa data-hoy: la caja usa data-dia-hoy
    assert 'class="pagina pagina-fija"' in h
    for pieza in ("css/paginas/caja.css", "js/caja.js", 'id="caja-guia"', 'id="caja-valor"', 'id="caja-linea"',
                  'id="caja-base"', "x-dialogo=\"cierreAbierto\"", "x-dialogo=\"gastoAbierto\"",
                  "x-dialogo=\"entregaAbierta\"", "x-dialogo=\"otroDiaAbierto\"", "@reporte-aplicado.window",
                  "@caja-accion.window", 'aria-keyshortcuts="Control+Z"', "Cerrar e imprimir"):
        assert pieza in h, pieza
    assert h.index("css/paginas/caja.css") < h.index("js/caja.js")
    assert "pruebas-nucleo" not in h
    # CJ19: hoy no hay banda de otro día (la arma la página si hace falta)
    assert "(no es hoy)" not in h


def test_otro_dia_trae_la_banda_desde_el_primer_momento(admin):
    """CJ19: la banda «Está en la caja del … (no es hoy)» sale con la página, antes de que llegue el día."""
    h = admin.get(f"/caja/{DIA}").text
    assert 'data-fecha="2026-03-10"' in _raiz(h)
    assert "Está en la caja del <strong>martes 10 de marzo" in h and "(no es hoy)." in h
    assert "Martes 10 de marzo de 2026" in h                       # el título, antes de Alpine
    banda = h[h.index('<div class="banda"'):h.index("</div>", h.index('<div class="banda"'))]
    assert "x-cloak" not in banda                                    # se ve de una vez


def test_el_cajero_no_ve_lo_de_la_administradora(cajero):
    raiz = _raiz(cajero.get("/caja").text)
    assert 'data-admin=""' in raiz


def test_el_dia_siguiente_de_hoy_no_se_ofrece(admin):
    h = admin.get("/caja").text
    siguiente = re.search(r'<button[^>]*aria-label="Día siguiente"[^>]*>', h, flags=re.S).group(0)
    assert " disabled" in siguiente
    ayer = (date.today() - timedelta(days=1)).isoformat()
    h = admin.get(f"/caja/{ayer}").text
    siguiente = re.search(r'<button[^>]*aria-label="Día siguiente"[^>]*>', h, flags=re.S).group(0)
    assert " disabled" not in siguiente.replace(":disabled", "")


def test_la_pantalla_vieja_del_reporte_ya_no_esta(admin):
    """FRO-12: «Comparar con el reporte de Certipostal» abre la comparación del área Caja · mes; el diálogo viejo de
    subir el reporte y agregar guías ya no está en la caja."""
    h = admin.get("/caja").text
    js = JS.read_text(encoding="utf-8")
    for viejo in ("subirReporte", "agregarGuiasReporte", "reporteAbierto", "pantallaCaja"):
        assert viejo not in h and viejo not in js, viejo
    assert "abrirComparacionReporte" in js
    assert "js/caja_reporte.js" in h and "css/paginas/caja_reporte.css" in h and "Comparar con el reporte" in h
    assert 'x-data="comparacionReporte"' in h                      # el parcial _caja_reporte.html va en la página


# ---------------------------------------------------------------------------------------------------------------------
# Plantilla y comportamiento coinciden
# ---------------------------------------------------------------------------------------------------------------------
NO_SON_FUNCIONES = {"if", "in", "of", "for", "while", "switch", "return", "typeof", "function", "catch", "new", "await", "async",
                    "String", "Number", "Boolean", "Math", "Object", "Array", "JSON", "Date", "parseInt", "isNaN",
                    "encodeURIComponent", "setTimeout", "clearTimeout", "filter", "map", "some", "find", "slice",
                    "trim", "includes", "focus", "select", "click", "splice", "join", "toUpperCase", "replace",
                    "startsWith", "querySelector", "closest", "test", "push", "indexOf", "String", "keys",
                    "$dispatch", "$nextTick", "$watch", "$el", "$refs", "$store", "$event", "$root", "$data"}


def _definidas() -> set[str]:
    nombres = set()
    for archivo in GLOBALES:
        texto = archivo.read_text(encoding="utf-8")
        nombres |= set(re.findall(r"\bfunction\s+([A-Za-z_$][\w$]*)", texto))
        nombres |= set(re.findall(r"^\s*(?:async\s+)?([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{", texto, flags=re.M))
        nombres |= set(re.findall(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=", texto))
    return nombres


def test_cada_funcion_de_la_plantilla_existe():
    html = PLANTILLA.read_text(encoding="utf-8")
    html = re.sub(r"\{#.*?#\}", "", html, flags=re.S)
    expresiones = re.findall(r'\s(?:x-[\w:.-]+|@[\w.:-]+|:[\w.-]+)="([^"]*)"', html)
    usadas = set()
    for e in expresiones:
        e = re.sub(r"'[^']*'", "''", e)                                  # sin los textos entre comillas
        for nombre in re.findall(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*\(", e):
            usadas.add(nombre)
    faltan = sorted(usadas - _definidas() - NO_SON_FUNCIONES)
    assert not faltan, f"La plantilla llama funciones que no existen: {faltan}"


def test_lo_que_el_codigo_no_usa():
    js = JS.read_text(encoding="utf-8")
    sin_comentarios = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    sin_comentarios = re.sub(r"(?m)^\s*//.*$", "", sin_comentarios)
    for prohibido in (r"\bconfirm\(", r"\balert\(", r"\bprompt\(", r"window\.open", r"\.innerHTML", r"toISOString",
                      r"_blank", r"insertAdjacentHTML"):
        assert not re.search(prohibido, sin_comentarios), prohibido
    assert "'use strict'" in js
    assert "token_envio" in js and js.count("token_envio") >= 4      # venta, gasto, entrega o traslado, cobro


def test_lo_que_piden_otras_pantallas(admin):
    """Pedidos de Inicio (IN-P1) y de Movimientos (2 y 3): llegar a cerrar (/caja?cerrar=1), llegar con la guía
    (/caja?guia=) y la guía que otra caja registró entre la consulta y el envío (409) leída con guiaRepetida (el 409
    trae la guía en e.datos o en la frase; e.detalle.guia nunca existía). El recorrido en Edge lo probó con teclas."""
    js = JS.read_text(encoding="utf-8")
    assert "q.get('guia')" in js and "q.get('cerrar') === '1'" in js and "hacerAlAbrir()" in js
    assert "guiaRepetida(e)" in js and "e.detalle.guia" not in js
    for ruta in ("/caja?guia=622895200825", "/caja?cerrar=1", f"/caja/{DIA}?cerrar=1"):
        assert admin.get(ruta).status_code == 200, ruta
    # el pago de un crédito se deshace como pago (no vuelve al formulario como una venta nueva)
    assert "deshacerQue: 'cobro'" in js and "Se deshizo el pago del crédito" in js


def test_la_pantalla_abierta_de_un_dia_para_otro():
    """FRO-04: antes de mandar una venta se revisa el día; si cambió, la venta no se manda al día viejo: la caja pasa a
    hoy, la venta queda escrita y el cursor vuelve al valor (el recorrido en Edge simuló la medianoche)."""
    js = JS.read_text(encoding="utf-8")
    registrar = js[js.index("async _registrar("):js.index("async _registrar(") + 900]
    assert "revisarDia()" in registrar and "Cambió el día: la venta no se registró" in registrar
    cambio = js[js.index("alCambiarDia(nuevo, antes) {"):js.index("abrirOtroDia() {")]
    assert "this.irA(nuevo" in cambio and "this.enfocarValor()" in cambio and "Volver al " in cambio


def test_gastos_y_entregas_con_su_recibo():
    """CJ21: el gasto, la entrega o el traslado con su recibo adjunto lleva el clip, como las ventas del libro, y el
    título trae el concepto completo (en la columna se corta con «…»). El recorrido en Edge adjuntó un recibo."""
    html = PLANTILLA.read_text(encoding="utf-8")
    assert html.count('<span class="soporte" x-show="s.m.n_adjuntos" x-cloak>') == 3
    js = JS.read_text(encoding="utf-8")
    salida = js[js.index("filaSalida(m) {"):js.index("async irA(")]
    assert "const partes = [concepto," in salida and "'soporte adjunto', 'soportes adjuntos'" in salida


def test_la_venta_deshecha_no_se_registra_sola():
    """Revisión: «Deshacer» devuelve la venta al formulario para corregirla. Si la pistola lee otra guía y la venta
    sigue igual a como se deshizo, no se registra sola (FRO-02 la registraba otra vez: la venta que se quiso quitar
    volvía a la caja); queda el aviso con «Volver a ella». Si se corrigió, sí se registra. Enter la registra siempre.
    El recorrido en Edge lo comprobó con la pistola."""
    js = JS.read_text(encoding="utf-8")
    deshacer = js[js.index("async deshacer(id, que = 'venta') {"):js.index("verAnterior() {")]
    assert "this._deshecha = this.firmaVenta();" in deshacer
    siguiente = js[js.index("async siguienteGuia(codigo) {"):js.index("volverA(datos) {")]
    assert "const deshecha = !!this._deshecha && this._deshecha === this.firmaVenta();" in siguiente
    assert "this.ventaCompleta() && !deshecha" in siguiente and "'La había deshecho.'" in siguiente
    limpiar = js[js.index("limpiarVenta(conservarPago = false) {"):js.index("ventaCompleta() {")]
    assert "_deshecha: null" in limpiar


def test_el_segundo_clic_de_un_doble_clic_no_abre_nada():
    """Revisión: con doble clic en «Registrar gasto» el primero registra y cierra el diálogo, y el segundo caía en la
    fila del libro que quedaba debajo y abría «Editar movimiento». Con doble clic en «Registrar el pago» (crédito leído)
    el segundo caía en «Deshacer», que aparece en el mismo lugar, y deshacía el pago. Las filas, sus botones, los
    renglones de gastos y entregas, «Registrar el pago» y «Deshacer» piden un clic suelto (con el teclado, detail es 0)."""
    html = PLANTILLA.read_text(encoding="utf-8")
    for llamada in ("abrirMovimiento(f.m)", "abrirMovimiento(s.m)", "anular(f.m)", "soportesDe(f.m)", "cobrarPendiente()",
                    "deshacer(linea.deshacer, linea.deshacerQue)"):
        usos = re.findall(r'@click(?:\.stop)?="([^"]*)' + re.escape(llamada), html)
        assert usos and all(u == "clicSuelto($event) && " for u in usos), llamada
    assert html.count('="clicSuelto($event) && ') == 9
    js = JS.read_text(encoding="utf-8")
    assert re.search(r"clicSuelto\(e\) \{ return !\(e && e\.detail > 1\); \}", js)


def test_el_segundo_clic_no_cierra_el_cuadro_que_abrio_el_primero():
    """Revisión: con doble clic en «Agregar» (gasto o entrega), «Cerrar caja», «Soportes», el calendario, «Comparar con
    el reporte» o «Registrarla otra vez», el primero abría el cuadro y el segundo caía en su velo y lo cerraba: el
    cuadro se veía un instante y desaparecía. En la caja, un clic que es parte de un doble clic no cierra nada al caer
    en el velo (un clic suelto sí). Va en la captura de window, antes que Dialogos (captura de document)."""
    js = JS.read_text(encoding="utf-8")
    assert re.search(r"window\.addEventListener\('click', e => \{\s*if \(e\.detail > 1 && e\.target instanceof Element "
                     r"&& e\.target\.classList\.contains\('velo'\)\) \{\s*e\.stopPropagation\(\);\s*e\.preventDefault\(\);", js)


def test_registrarla_otra_vez_con_el_valor_por_escribir():
    """Revisión (CONSERVAR 4 y 7): con la guía repetida, «Registrarla otra vez» y «Sí» pedían el valor; al escribirlo y
    presionar Enter la caja pitaba y seleccionaba la guía, porque seguía repetida y Enter no traía el permiso: había que
    confirmar dos veces. El «Sí» vale para esa guía hasta que se registre o se cambie (otraVez): Enter en el valor o en
    la guía la registra, y la pistola la registra sola al leer la siguiente si está completa. Tras un 409 confirmado,
    la venta grande no vuelve a preguntar el valor. El recorrido en Edge lo comprobó (escenario conservar)."""
    js = JS.read_text(encoding="utf-8")
    otra = js[js.index("async registrarOtraVez() {"):js.index("async cobrarPendiente() {")]
    assert "this.otraVez = guia;" in otra and "se registra otra vez." in otra
    registrar = js[js.index("async _registrar("):js.index("async deshacer(id, que = 'venta') {")]
    assert "const repetirla = permitirDuplicado || (!!guia && this.otraVez === guia);" in registrar
    assert "this.estadoGuia === 'repetida' && !repetirla" in registrar and "permitir_duplicado: repetirla," in registrar
    assert "if (desde && valor >= desde && !valorVisto)" in registrar and "permitirDuplicado: true, valorVisto: true" in registrar
    limpiar = js[js.index("limpiarVenta(conservarPago = false) {"):js.index("firmaVenta() {")]
    assert "otraVez: ''" in limpiar
    consulta = js[js.index("async guiaLista("):js.index("async registrarVenta(")]
    assert "otraVez: ''" in consulta
    guia = js[js.index("enterGuia() {"):js.index("async siguienteGuia(codigo) {")]
    assert "this.otraVez === g" in guia
    siguiente = js[js.index("async siguienteGuia(codigo) {"):js.index("volverA(datos) {")]
    assert "const repetida = this.estadoGuia === 'repetida' && this.otraVez !== anterior;" in siguiente
    # aceptada, la guía deja de verse en rojo (la línea dice que se registra otra vez); el crédito sin pagar leído con
    # la pistola tampoco es un error (QA1-cajero-12: Enter registra el pago)
    html = PLANTILLA.read_text(encoding="utf-8")
    assert (":aria-invalid=\"estadoGuia === 'repetida' && otraVez !== v.guia.trim() && !porCobrar() ? 'true' : null\""
            in html)


def test_la_nota_de_la_base_no_pide_escribir_en_un_campo_apagado():
    """Revisión: con el mes cerrado el campo de la base está apagado, pero la nota decía «No hay un cierre anterior:
    escriba con cuánto abrió la caja.». La nota sale solo cuando la base se puede escribir (puedeBase)."""
    js = JS.read_text(encoding="utf-8")
    inicio = js.index("notaBase() {")
    nota = js[inicio:js.index("return { texto: '', clase: '' };\n      },", inicio)]
    assert "if (!r || !this.puedeBase()) return { texto: '', clase: '' };" in nota
    html = PLANTILLA.read_text(encoding="utf-8")
    assert ':disabled="!puedeBase()"' in html


def test_la_hoja_de_estilos_es_la_del_diseno():
    css = CSS.read_text(encoding="utf-8")
    assert "/* 25. Pantalla: Caja del día" in css                        # la sección del diseño, tal cual
    for regla in (".registro-estado {", ".libro .c-num {", ".debe-haber {", ".salida-vacia {"):
        assert regla in css, regla
    assert not re.search(r"font-weight:\s*[5-6]00", css)
    assert "gradient" not in css          # PRINCIPIOS-DISENO §1: sin degradados (las acciones de la fila tenían uno)
    assert "@import" not in css and not re.search(r"url\(\s*['\"]?https?:", css)
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b", css.split("Hoja impresa de la caja")[0].split("Lo propio de la pantalla")[1])
