"""Ronda 2 de pruebas (QA2), área Caja del día: cada prueba reproduce un hallazgo confirmado y comprueba el arreglo.

R2-02  Cerrar la caja: con una entrega escrita, Observaciones quedaba por debajo de la ventana a 1366 × 697. «Se entrega
       a» va junto a la entrega, en el mismo renglón; la nota del cierre anterior, en la cabeza del cuadro; el resumen es
       más ancho y más junto: todo cabe sin desplazar, también con traslados y al cerrar de nuevo
R2-03  «Hay más abajo» tapaba la segunda línea de la última entrega: ahora tiene su renglón debajo de la lista, que
       termina en un renglón entero (caja.js lo mide); la barra de desplazamiento (10 px en Windows) ya no le quita
       ancho a la lista, y el total de un grupo de un solo renglón no se repite
R2-10  A menos de 1600 px el encabezado decía «Reporte», «Reabrir» e Imprimir solo con el ícono: los botones dicen su
       rótulo completo; con menos de 1760 px, «Soportes», «Imprimir» y «Reabrir la caja» van en el menú «Más», Ctrl+P
       imprime la hoja y el título de un día de otro año va sin el día de la semana

Lo que se ve (clics, teclas, medidas y capturas a 1366 × 697 y 1920 × 1009, con días abiertos, cerrados, de otro año,
con traslados y con muchos gastos) lo probó el guion de la corrección con Edge.
"""
from __future__ import annotations

import re
from datetime import date

from app.config import APP_DIR
from app.util import DIAS_SEMANA, MESES

PLANTILLA = APP_DIR / "templates" / "caja.html"
JS = APP_DIR / "static" / "js" / "caja.js"
CSS = APP_DIR / "static" / "css" / "paginas" / "caja.css"


# ---------------------------------------------------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------------------------------------------------
def _html() -> str:
    return PLANTILLA.read_text(encoding="utf-8")


def _js() -> str:
    return JS.read_text(encoding="utf-8")


def _css() -> str:
    return CSS.read_text(encoding="utf-8")


def _bloque(html: str, nombre: str) -> str:
    """Un bloque de la plantilla ({% block nombre %} … {% endblock %})."""
    i = html.index("{% block " + nombre + " %}")
    return html[i:html.index("{% endblock %}", i)]


def _regla(css: str, selector: str) -> str:
    """Las declaraciones de la primera regla con ese selector exacto, en un renglón."""
    m = re.search(r"(?:^|\n)\s*" + re.escape(selector) + r" \{([^}]*)\}", css)
    assert m, f"caja.css no tiene la regla {selector}"
    return " ".join(m.group(1).split())


def _media(css: str, condicion: str) -> str:
    i = css.index("@media (" + condicion + ") {")
    bloque = css[i:]
    return bloque[:bloque.index("\n}\n")]


def _metodo(js: str, nombre: str) -> str:
    """El cuerpo de un método de Alpine.data('caja') (sangría de 6 espacios)."""
    m = re.search(r"\n      (?:async )?" + re.escape(nombre) + r"\([^)]*\) \{\n(.*?)\n      \},?\n", js, re.S)
    assert m, f"caja.js no tiene {nombre}()"
    return m.group(1)


def _botones(html: str) -> list[tuple[str, str]]:
    """(etiqueta de apertura, rótulo) de cada botón; el rótulo sin íconos, contadores ni espacios de más."""
    salida = []
    for etiqueta, dentro in re.findall(r"(<button\b[^>]*>)(.*?)</button>", html, re.S):
        texto = re.sub(r"\{\{.*?\}\}|<[^>]+>", " ", dentro)
        salida.append((" ".join(etiqueta.split()), " ".join(texto.split())))
    return salida


def _partes_acciones() -> tuple[str, str]:
    """Los botones del encabezado: (los que están a la vista, el menú «Más»)."""
    acciones = _bloque(_html(), "acciones")
    i = acciones.index('<div class="ancla-menu caja-angosto"')
    j = acciones.index("\n</div>\n", i) + len("\n</div>\n")
    return acciones[:i] + acciones[j:], acciones[i:j]


def _abiertas(texto: str) -> int:
    return len(re.findall(r"<div\b", texto)) - texto.count("</div>")


# ---------------------------------------------------------------------------------------------------------------------
# R2-10: el encabezado con los rótulos completos
# ---------------------------------------------------------------------------------------------------------------------
def test_los_botones_del_encabezado_dicen_su_rotulo_completo():
    """A 1366 px se leía «Reporte», «Reabrir» e Imprimir solo con el ícono: con menos de 1600 px caja.css escondía el
    rótulo largo (.caja-largo) y la tecla. Los botones dicen siempre su rótulo completo, a cualquier ancho."""
    acciones = _bloque(_html(), "acciones")
    assert "caja-largo" not in acciones and "caja-corto" not in acciones
    rotulos = [r for _, r in _botones(acciones)]
    for rotulo in ("Soportes", "Comparar con el reporte", "Imprimir Ctrl+P", "Más", "Cerrar caja", "Reabrir la caja"):
        assert rotulo in rotulos, (rotulo, rotulos)
    assert not {"Reporte", "Reabrir", "Imprimir", ""} & set(rotulos), rotulos
    # Con menos de 1600 px nada del encabezado se acorta (antes: .caja-imprimir solo ícono y .tecla escondida)
    angosta = _media(_css(), "max-width: 1599.98px")
    assert ".encabezado-acciones" not in angosta and "caja-imprimir" not in _css()


def test_con_menos_de_1760_px_soportes_imprimir_y_reabrir_van_en_el_menu_mas():
    """Con su rótulo completo no caben todos junto al título a 1366 px: un día cerrado de la administradora, con
    «Cambió tras el cierre», pedía 1382 px de los 1272 que hay a 1600. Con menos de 1760 px quedan a la vista
    «Comparar con el reporte», «Más» y «Cerrar caja»; «Soportes» (con su contador), «Imprimir» (con Ctrl+P) y «Reabrir
    la caja» van en el menú. Medido en Edge de 1366 a 1920 px: nada se monta ni se corta."""
    fuera, menu = _partes_acciones()
    vista = {r: e for e, r in _botones(fuera)}
    for rotulo in ("Soportes", "Imprimir Ctrl+P", "Reabrir la caja"):
        assert "caja-ancho" in vista[rotulo], rotulo
    for rotulo in ("Comparar con el reporte", "Cerrar caja"):
        assert "caja-ancho" not in vista[rotulo], rotulo
    assert "data-imprimir" in vista["Imprimir Ctrl+P"]
    assert 'x-show="$store.caja.puedeReabrir"' in vista["Reabrir la caja"]
    # El menú: el mismo de las demás pantallas (menuDesplegable, flechas, Inicio, Fin, Esc)
    assert menu.startswith('<div class="ancla-menu caja-angosto" x-data="menuDesplegable"')
    boton_mas = _botones(menu)[0]
    assert boton_mas[1] == "Más" and 'id="caja-acciones-boton"' in boton_mas[0]
    assert 'aria-haspopup="menu" aria-controls="caja-acciones-menu"' in boton_mas[0]
    assert '<div class="menu" id="caja-acciones-menu" role="menu" aria-labelledby="caja-acciones-boton"' in menu
    opciones = [(e, r) for e, r in _botones(menu) if 'role="menuitem"' in e]
    assert [r for _, r in opciones] == ["Soportes", "Imprimir Ctrl+P", "Reabrir la caja"]
    for (etiqueta, _), que in zip(opciones, ("soportes", "imprimir", "reabrir")):
        assert f"cerrar(true); $dispatch('caja-accion', {{ que: '{que}' }})" in etiqueta, que
    assert 'x-text="$store.caja.nSoportes ? numero($store.caja.nSoportes) : \'\'"' in menu
    # «Reabrir la caja» solo para la administradora y en un día cerrado: con x-if, no x-show (menuDesplegable recorre
    # todas las opciones del menú; una escondida atajaría las flechas)
    reabrir = menu[menu.index("Imprimir<span"):]
    assert reabrir.count('<template x-if="$store.caja.puedeReabrir">') == 2 and 'role="separator"' in reabrir
    assert "x-show" not in reabrir
    css = _css()
    assert _regla(css, ".encabezado-acciones .caja-angosto") == "display: none;"
    assert _regla(css, ".encabezado-acciones .menu-opcion .fin:empty") == "display: none;"
    ancho = _media(css, "max-width: 1759.98px")
    assert ".encabezado-acciones .caja-ancho { display: none; }" in ancho
    assert ".encabezado-acciones .caja-angosto { display: inline-flex; }" in ancho


def test_ctrl_p_imprime_la_hoja_de_la_caja():
    """Con «Imprimir» dentro de «Más» no queda un botón a la vista con data-imprimir y el Ctrl+P de todo el programa
    diría que la pantalla no tiene documento: la caja registra su propio Ctrl+P (también lo dice la ayuda de teclas).
    En Edge: Ctrl+P con el cursor en la guía imprime la hoja sin escribir nada, a 1366 y a 1920 px."""
    js = _js()
    atajos = _metodo(js, "registrarAtajos")
    assert re.search(r"Atajos\.registrar\(\{ tecla: 'Ctrl\+P', descripcion: 'Imprimir la hoja de la caja del día',\s*"
                     r"accion: \(\) => this\.accion\(\{ que: 'imprimir' \}\) \}\);", atajos)
    assert "case 'imprimir': return imprimir('/imprimir/caja/' + this.fecha);" in _metodo(js, "accion")


def test_el_titulo_de_un_dia_de_otro_anio_va_sin_el_dia_de_la_semana(admin):
    """Con los rótulos completos, «Miércoles 24 de septiembre de 2025» y el estado no cabían a 1366 px (el estado se
    cortaba). Con menos de 1600 px (.caja-corto) el título de otro año va sin el día de la semana, que dice la banda; el
    de este año, sin el año, como antes. La página lo trae escrito antes de que llegue el día y caja.js (tituloCorto)
    arma el mismo al cambiar de día."""
    hoy = date.today()
    otro = date(hoy.year - 1, 9, 24)
    h = admin.get(f"/caja/{otro.isoformat()}").text
    largo = re.search(r'class="caja-largo"[^>]*>([^<]*)</span>', h).group(1)
    corto = re.search(r'class="caja-corto"[^>]*>([^<]*)</span>', h).group(1)
    assert largo == f"{DIAS_SEMANA[otro.weekday()].capitalize()} 24 de septiembre de {otro.year}"
    assert corto == f"24 de septiembre de {otro.year}"
    assert f"Está en la caja del <strong>{DIAS_SEMANA[otro.weekday()]} 24 de septiembre de {otro.year}</strong>" in h
    h = admin.get("/caja").text
    corto = re.search(r'class="caja-corto"[^>]*>([^<]*)</span>', h).group(1)
    assert corto == f"{DIAS_SEMANA[hoy.weekday()].capitalize()} {hoy.day} de {MESES[hoy.month - 1]}"
    funcion = re.search(r"\n  function tituloCorto\(iso, hoy\) \{\n(.*?)\n  \}\n", _js(), re.S).group(1)
    assert "iso.slice(0, 4) === hoy.slice(0, 4) ? t.replace(/ de \\d{4}$/, '') : t.replace(/^\\S+ /, '')" in funcion
    assert _js().count("tituloCorto: tituloCorto(") == 2          # al abrir la página y al cambiar de día


# ---------------------------------------------------------------------------------------------------------------------
# R2-03: «Hay más abajo» no tapa nada
# ---------------------------------------------------------------------------------------------------------------------
def test_hay_mas_abajo_va_debajo_de_la_lista_y_no_tapa_nada():
    """El aviso iba encima del pie de la lista (position: absolute, movido por animation-timeline) y tapaba la segunda
    línea de la última entrega. Ahora es un renglón propio, debajo de lo que se desplaza: si la lista no cabe, termina
    en el último renglón entero que cabe con el aviso debajo (caja.js pone ese alto en --salidas-alto) y, al llegar al
    final, el aviso se apaga sin dejar su lugar (nada salta al desplazar). En Edge, con nueve gastos, dos entregas y un
    traslado a 1366 × 697: ningún renglón cortado ni tapado, el clic lleva al final y a 1366 × 600 se mide de nuevo."""
    html = _html()
    salidas = html[html.index('<section class="margen-seccion salidas"'):]
    salidas = salidas[:salidas.index("</section>")]
    inicio = salidas.index('<div class="desplaza" x-ref="salidas" @scroll.passive="verSalidas()">')
    aviso = salidas.index('<button class="salidas-mas"')
    assert inicio < aviso and _abiertas(salidas[inicio:aviso]) == 0          # la lista ya se cerró: el aviso va afuera
    etiqueta = salidas[aviso:salidas.index(">", aviso) + 1]
    assert 'x-show="salidasCorte"' in etiqueta and ":class=\"salidasMas ? '' : 'es-al-final'\"" in etiqueta
    css = _css()
    mas = _regla(css, ".salidas-mas")
    assert "position" not in mas and "animation" not in mas and "flex: none;" in mas and "min-height: 30px;" in mas
    assert _regla(css, ".salidas-mas.es-al-final") == "visibility: hidden;"
    assert "max-height: var(--salidas-alto, none);" in _lista(css)
    assert "scroll-timeline" not in css and "@keyframes salidas-mas" not in css
    js = _js()
    assert "const AVISO_SALIDAS = 30;" in js                                  # el alto del renglón del aviso
    medir = _metodo(js, "medirSalidas")
    for pieza in ("const bloque = d.parentElement.clientHeight;", "const libre = bloque - AVISO_SALIDAS;",
                  "const caben = fondos.filter(f => f <= libre + 0.5);", "d.style.setProperty('--salidas-alto', ",
                  "d.style.removeProperty('--salidas-alto');", "this.verSalidas();"):
        assert pieza in medir, pieza
    # cada renglón y cada título cuentan entero: la lista nunca termina en medio de uno
    assert "g.querySelectorAll('.salida, .salida-vacia')" in medir and "cabeza.offsetHeight" in medir
    vigilar = _metodo(js, "vigilarSalidas")
    assert "new ResizeObserver(() => this.medirSalidas())" in vigilar
    assert "vigia.observe(d.parentElement);" in vigilar and "vigia.observe(g)" in vigilar
    assert "this.vigilarSalidas();" in _metodo(js, "init")
    assert "this.salidasMas = this.salidasCorte && " in _metodo(js, "verSalidas")


def _lista(css: str) -> str:
    """La regla propia de la lista de gastos y entregas (la de «Lo propio de la pantalla», con el alto que mide caja.js)."""
    reglas = re.findall(r"\n\.salidas > \.desplaza \{([^}]*)\}", css)
    propia = [r for r in reglas if "--salidas-alto" in r]
    assert len(propia) == 1, reglas
    return " ".join(propia[0].split())


def test_la_barra_de_desplazamiento_no_le_quita_ancho_a_la_lista():
    """En la ventana de verdad (Edge en Windows) la barra de desplazamiento ocupa 10 px: con la lista desbordada, «Gastos
    del negocio» bajaba a dos renglones, la lista crecía y dejaba de caber, y la entrega quedaba debajo del aviso (las
    capturas sin barras no lo mostraban). El canal de la barra va siempre reservado dentro del relleno de la derecha,
    que se achica en lo que mide (caja.js pone --salidas-barra): la lista tiene el mismo ancho con barra o sin ella y
    sus cifras siguen en la vertical del cuadre. Sin relleno abajo: 8 px de aire bastaban para que una lista que cabe
    justa sacara la barra. En Edge con barras: hoy, con cuatro gastos y una entrega, todo a la vista y sin barra."""
    lista = _lista(_css())
    for pieza in ("scrollbar-gutter: stable;", "padding-bottom: 0;",
                  "padding-right: max(0px, calc(var(--hoja-sangria) - var(--salidas-barra, 0px)));"):
        assert pieza in lista, pieza
    medir = _metodo(_js(), "medirSalidas")
    assert "const barra = d.offsetWidth - d.clientWidth;" in medir
    assert "d.style.setProperty('--salidas-barra', barra + 'px')" in medir
    assert "d.style.removeProperty('--salidas-barra')" in medir
    # se pone antes de medir los renglones: se miden con el ancho que van a tener
    assert medir.index("--salidas-barra") < medir.index("const fondos = [];")


def test_el_total_de_un_grupo_de_un_solo_renglon_no_se_repite():
    """Con un solo renglón, «Total entregas · 1» repetía su valor y le quitaba a la columna el lugar de la entrega: a
    1366 × 697, con cuatro gastos y una entrega, la entrega quedaba debajo del aviso. El total sale con dos renglones
    o más."""
    js = _js()
    assert "conTotal(tipo) { return this.totalSalidas(tipo).n > 0 && this.salidasVista(tipo).length > 1; }," in js
    html = _html()
    for tipo in ("gasto", "entrega"):
        assert f'<div class="salida salida-total" x-show="r && conTotal(\'{tipo}\')">' in html, tipo


# ---------------------------------------------------------------------------------------------------------------------
# R2-02: el cuadro de cierre cabe entero
# ---------------------------------------------------------------------------------------------------------------------
def _cierre() -> str:
    html = _html()
    i = html.index('x-dialogo="cierreAbierto"')
    return html[i:html.index('<div class="dialogo-pie">', i)]


def test_al_cerrar_la_caja_el_destino_va_junto_a_la_entrega():
    """Con una entrega escrita aparecía «Se entrega a» debajo de los botones rápidos y bajaba Observaciones y la línea
    de Certipostal por debajo de la ventana a 1366 × 697. Ahora va en el mismo renglón que la entrega (aparece sin
    mover lo de abajo), con las cuentas bajo «Consignación a» y su nombre solo («Consignación a Banco Caja Social» no
    cabía al lado), y los botones rápidos debajo de los dos. Enter sigue: entrega → destino → Observaciones."""
    cierre = _cierre()
    entrega = cierre[cierre.index('<div class="cierre-entrega">'):cierre.index('<dl class="cifras">')]
    assert entrega.index('id="ci-entrega"') < entrega.index('id="ci-destino"') < entrega.index('class="cierre-rapidas"')
    destino = entrega[entrega.index('<div class="campo" x-show="ci.entrega > 0">'):]
    assert '<label for="ci-destino">Se entrega a</label>' in destino
    assert '<option value="">La propietaria, en efectivo</option>' in destino
    assert '<optgroup label="Consignación a">' in destino and 'x-text="c.nombre"' in destino
    assert "'Consignación a ' + c.nombre" not in cierre
    assert 'x-ref="ciDestino"' in destino and '@keydown.enter.prevent="$refs.ciObs.focus()"' in destino
    assert '@keydown.enter.prevent="despuesEntrega()"' in entrega
    css = _css()
    assert _regla(css, ".cierre-entrega") == ("display: grid; grid-template-columns: 174px minmax(0, 1fr); "
                                              "column-gap: var(--e-5); align-items: end;")
    assert _regla(css, ".cierre-entrega .cierre-rapidas") == "grid-column: 1 / -1;"


def test_al_cerrar_de_nuevo_la_nota_del_cierre_anterior_va_en_la_cabeza():
    """La nota «Se trajo el cierre anterior…» iba arriba del resumen y empujaba lo de abajo fuera de la ventana. Va en
    la cabeza del cuadro, en lugar de la indicación de contar (las dos no hacen falta a la vez), en tinta."""
    cierre = _cierre()
    cabeza = cierre[cierre.index('<div class="dialogo-cabeza">'):cierre.index('<div class="dialogo-cuerpo">')]
    assert re.search(r'<small\s+x-show="!textoCierreAnterior\(\)">Cuente los billetes', cabeza)
    assert '<small class="cierre-anterior" role="status" x-show="textoCierreAnterior()" x-cloak' in cabeza
    assert 'x-text="textoCierreAnterior()"' in cabeza
    resumen = cierre[cierre.index('<div class="cierre-resumen">'):]
    assert "textoCierreAnterior" not in resumen
    assert _regla(_css(), ".dialogo-cabeza .cierre-anterior") == "color: var(--tinta);"


def test_el_cuadro_de_cierre_cabe_en_1366_x_697():
    """El cuerpo del cuadro tiene 525 px a 1366 × 697. Con su relleno, el conteo pide 518 (doce billetes y monedas,
    «Otras monedas o sueltos», el título y el total, a 34 px por renglón) y el resumen, en el día más largo (con
    «Traslados» y la entrega escrita), otro tanto: el resumen es más ancho (408 px: la entrega y su destino en un
    renglón), sus partes van a 8 px y Observaciones con sus dos renglones justos (58 px). Medido en Edge: el cuerpo
    no se desplaza (518 de 518), con traslados, con la entrega y su destino y al cerrar de nuevo."""
    css = _css()
    assert _regla(css, ".cierre") == "display: grid; grid-template-columns: minmax(0, 1fr) 408px; gap: var(--e-6); align-items: start;"
    assert _regla(css, ".cierre-conteo .tabla td, .cierre-conteo .tabla th") == "height: 34px;"
    assert _regla(css, ".cierre-conteo .entrada") == "height: var(--alto-t);"
    assert _regla(css, ".cierre-resumen") == "display: flex; flex-direction: column; gap: var(--e-2);"
    assert _regla(css, ".cierre-resumen textarea.entrada") == "min-height: 0;"
    assert '<textarea class="entrada" id="ci-obs" rows="2"' in _cierre()
