"""Movimientos, Buscar guía y Clasificar gastos: las pantallas (MV1-MV9, GU1-GU6, F09).

Lo que entrega el servidor (la plantilla con sus piezas y lo que ve cada rol) y las reglas de la guía (docs/INTERFAZ.md)
en las plantillas, el JavaScript y las hojas de estilos del área:
- cada expresión de Alpine usa lo que su componente define o una función global de app.js o modales.js (el marcado y
  el comportamiento no se separan: un nombre mal escrito deja la pantalla con errores en la consola);
- cada clase de la plantilla existe en sistema.css o en la hoja de la pantalla;
- lo que el JavaScript busca en la plantilla (x-ref, id) existe;
- sin style=, sin ventanas nuevas, sin confirm()/alert()/prompt(), sin fetch() suelto, sin toISOString(), sin innerHTML;
  lo que crea un movimiento lleva token_envio.
"""
from __future__ import annotations

import re

import pytest

from app.config import APP_DIR
from app.util import hoy_local, pesos

PLANTILLAS = APP_DIR / "templates"
JS = APP_DIR / "static" / "js"
CSS = APP_DIR / "static" / "css"

# pantalla: (plantilla, componente, JavaScript, hoja de estilos)
PANTALLAS = {
    "movimientos": ("movimientos.html", "movimientos", "movimientos.js", "paginas/movimientos.css"),
    "guias": ("guias.html", "buscarGuia", "guias.js", "paginas/guias.css"),
    "clasificar": ("clasificar.html", "clasificar", "clasificar.js", "paginas/clasificar.css"),
}

# Clases sin regla propia a propósito: marcan el bloque de la pantalla (para leer el marcado y para una regla futura)
GANCHOS = {
    "gu": "Buscar guía: el componente", "gu-hoja": "Buscar guía: la hoja", "gu-guia": "la guía encontrada",
    "gu-caja": "lo registrado en la caja", "gu-reporte": "lo que dice el reporte",
    "cl": "Clasificar gastos: el componente", "cl-lista": "la lista de grupos", "cl-regla": "el modo ?regla=",
}

_PALABRAS_JS = {"true", "false", "null", "undefined", "in", "of", "new", "typeof", "instanceof", "this", "window",
                "document", "Math", "Number", "String", "JSON", "Array", "Object", "Date", "encodeURIComponent",
                "if", "else", "return", "let", "const", "var"}
_ATRIBUTO_ALPINE = re.compile(r'\s(?:x-(?!data\b|ref\b|cloak\b|transition\b)[\w:.-]+|@[\w.:-]+|:[\w.-]+)="([^"]*)"')


def _sin_comentarios(texto: str) -> str:
    texto = re.sub(r"\{#.*?#\}", "", texto, flags=re.S)
    return re.sub(r"<!--.*?-->", "", texto, flags=re.S)


def _sin_comentarios_js(texto: str) -> str:
    texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", texto)


def _plantilla(nombre: str) -> str:
    return _sin_comentarios((PLANTILLAS / nombre).read_text(encoding="utf-8"))


def _js(nombre: str) -> str:
    return _sin_comentarios_js((JS / nombre).read_text(encoding="utf-8"))


def _metodo(js: str, firma: str) -> str:
    """El cuerpo de un método de un componente (hasta su cierre «\\n    },»)."""
    partes = js.split(firma, 1)
    assert len(partes) == 2, f"falta {firma}"
    return partes[1].split("\n    },", 1)[0]


def _miembros(js: str, componente: str) -> set[str]:
    """Propiedades (clave: valor) y métodos (nombre(…) {) del Alpine.data('componente', …) del archivo."""
    partes = js.split(f"Alpine.data('{componente}'", 1)
    assert len(partes) == 2, f"falta Alpine.data('{componente}', …)"
    cuerpo = partes[1]
    claves = set(re.findall(r"(?:^|[{,])\s*(\w+)\s*:(?!:)", cuerpo, flags=re.M))
    metodos = set(re.findall(r"(?m)^\s+(?:async\s+)?(?:get\s+)?(\w+)\s*\([^)]*\)\s*\{", cuerpo))
    return claves | metodos


def _globales() -> set[str]:
    nombres: set[str] = set()
    for archivo in ("app.js", "modales.js"):
        t = _js(archivo)
        nombres |= set(re.findall(r"(?m)^(?:async\s+)?function\s+(\w+)", t))
        nombres |= set(re.findall(r"(?m)^(?:const|let|var)\s+(\w+)", t))
    return nombres


def _identificadores(expresion: str) -> set[str]:
    expresion = re.sub(r"'(?:[^'\\]|\\.)*'", "''", expresion)
    expresion = re.sub(r"`(?:[^`\\]|\\.)*`", "''", expresion)
    return set(re.findall(r"(?<![\w.$])([A-Za-z_]\w*)", expresion))


def _clases_de(texto: str) -> set[str]:
    clases: set[str] = set()
    forma = re.compile(r"[a-z][\w-]*[a-z0-9]")
    for m in re.finditer(r'\sclass="([^"]*)"', texto):
        valor = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", " ", m.group(1))
        clases |= {c for c in valor.split() if forma.fullmatch(c)}
    for m in re.finditer(r'\s:class="([^"]*)"', texto):
        expresion = re.sub(r"[!=]==?\s*'[^']*'", "", m.group(1))          # 'transferencia' en m.tipo === '…' no es clase
        for cadena in re.findall(r"'([^']*)'", expresion):
            clases |= {c for c in cadena.split() if forma.fullmatch(c)}
    return clases


def _definidas(*hojas: str) -> set[str]:
    definidas: set[str] = set()
    for hoja in hojas:
        css = re.sub(r"/\*.*?\*/", "", (CSS / hoja).read_text(encoding="utf-8"), flags=re.S)
        css = re.sub(r"url\([^)]*\)", "", css)
        definidas |= set(re.findall(r"\.(-?[_a-zA-Z][\w-]*)", css))
    return definidas


# ---------------------------------------------------------------------------------------------------------------------
# Movimientos: lo que entrega el servidor
# ---------------------------------------------------------------------------------------------------------------------
def test_la_pantalla_de_la_administradora(admin):
    r = admin.get("/movimientos")
    assert r.status_code == 200 and r.template.name == "movimientos.html"
    h = r.text
    assert "<h1>Movimientos</h1>" in h
    assert re.search(r'<link rel="stylesheet" href="/static/css/paginas/movimientos\.css\?v=\d+">', h)
    assert re.search(r'<script src="/static/js/movimientos\.js\?v=\d+"></script>', h)
    assert 'class="pagina pagina-fija"' in h and 'x-data="movimientos"' in h
    # pestañas con su cuenta; las entregas, aparte de los gastos
    for nombre in ("Todos", "Ingresos", "Gastos", "Entregas", "Créditos", "Traslados"):
        assert f'data-t="{nombre}"' in h, nombre
    # MV4: nuevo movimiento con Ctrl+G (gasto, ingreso o traslado, con el recibo); exportar e imprimir (F12)
    assert "Nuevo movimiento" in h and 'aria-keyshortcuts="Control+G"' in h
    for clase in ("Gasto", "Ingreso", "Traslado"):
        assert f'data-t="{clase}"' in h, clase
    assert "Exportar a Excel" in h and "Imprimir el listado" in h and "Foto del recibo" in h
    # F09 para la administradora; los catálogos van en la página (también los desactivados)
    assert 'href="/movimientos/clasificar"' in h
    assert '<script type="application/json" id="mv-catalogos">' in h
    # estados de la lista: cargando, falla con Reintentar, vacío
    assert "Cargando los movimientos" in h and "No se pudieron cargar los movimientos" in h and "Reintentar" in h
    assert 'data-dia="' in h and "data-hoy" not in h.split('x-data="movimientos"', 1)[1].split(">", 1)[0]


def test_la_pantalla_del_cajero_sin_lo_de_la_administradora(cajero, permisos):
    permisos(movimientos=True)
    r = cajero.get("/movimientos")
    assert r.status_code == 200 and r.template.name == "movimientos.html"
    assert "Nuevo movimiento" in r.text and "/movimientos/clasificar" not in r.text


def test_el_cajero_sin_la_casilla_va_a_la_caja(cajero, permisos):
    permisos(movimientos=False)
    r = cajero.get("/movimientos?q=123", follow_redirects=False)
    # QA1-cajero-17: llega a la caja con el aviso de por qué (comun.ir_sin_permiso)
    assert r.status_code == 303 and r.headers["location"] == "/caja?sin-permiso=movimientos"


def test_sin_la_casilla_no_hay_lista_recortada_en_movimientos(cajero, permisos):
    """R2-11 (F15; decisión: se mantiene lo de la ronda 1). Sin «Movimientos de otros días» el cajero ve lo de hoy en
    la Caja del día y Movimientos no está en su menú: la dirección lo lleva a la caja, que le dice por qué. La pantalla
    no tiene aviso para una lista recortada: el de antes («Aquí están los movimientos de hoy y los que usted
    registró.») no salía al entrar, solo si la casilla se apagaba con la pantalla abierta."""
    permisos(movimientos=False)
    caja = cajero.get("/movimientos")                                    # sigue la redirección
    assert caja.template.name == "caja.html" and str(caja.url).endswith("/caja?sin-permiso=movimientos")
    assert 'data-titulo="No tiene permiso para ver los movimientos de otros días"' in caja.text
    # ni la plantilla, ni el JavaScript, ni la hoja tienen algo para una vista que no existe
    html = (PLANTILLAS / "movimientos.html").read_text(encoding="utf-8")
    assert "los movimientos de hoy y los que usted registró" not in html and "mv-aviso" not in html
    assert "avisoRestringido" not in html and "avisoRestringido" not in _js("movimientos.js")
    assert ".mv-aviso" not in (CSS / "paginas" / "movimientos.css").read_text(encoding="utf-8")
    # con la casilla, la pantalla de siempre
    permisos(movimientos=True)
    r = cajero.get("/movimientos")
    assert r.template.name == "movimientos.html" and "usted registró" not in r.text


def test_si_le_apagan_la_casilla_con_la_pantalla_abierta_va_a_la_caja():
    """R2-11: GET /api/movimientos le da al cajero sin la casilla solo lo de hoy y lo suyo (solo_hoy_y_propios: la red
    de seguridad del servidor). Si la casilla se apaga con Movimientos abierto, la próxima carga trae eso y la pantalla
    hace lo mismo que al recargarla: va a la caja con el aviso de por qué (la dirección de comun.ir_sin_permiso), sin
    poner la lista recortada y sin volver con Atrás. Con un cuadro abierto espera a que se cierre: no se pierde lo que
    se está escribiendo."""
    from app.web import comun

    js = _js("movimientos.js")
    destino = f"{comun.DESTINO_SIN_PERMISO}?{comun.PARAMETRO_SIN_PERMISO}=movimientos"
    assert f"const SIN_LA_CASILLA = '{destino}';" in js
    poner = _metodo(js, "_poner(r) {")
    assert "if (r.solo_hoy_y_propios) { this._sinLaCasilla(); return; }" in poner
    assert poner.index("r.solo_hoy_y_propios") < poner.index("this.datos = r;")
    salir = _metodo(js, "_sinLaCasilla() {")
    assert "Dialogos.abierto()" in salir and "location.replace(SIN_LA_CASILLA)" in salir
    assert salir.index("Dialogos.abierto()") < salir.index("location.replace(")
    assert "this._sinLaCasilla()" in _metodo(js, "alCerrarNuevo() {")


def test_cartera_solo_con_su_permiso(cajero, permisos):
    """La ficha del cliente (MV5) lleva a su cartera solo si la persona puede ver Cartera."""
    enlace = ":href=\"'/cartera?cliente=' + tercero_id\""
    permisos(movimientos=True, cartera=False)
    assert enlace not in cajero.get("/movimientos").text
    permisos(movimientos=True, cartera=True)
    assert enlace in cajero.get("/movimientos").text


# ---------------------------------------------------------------------------------------------------------------------
# El marcado y el comportamiento encajan
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("pantalla", PANTALLAS)
def test_las_expresiones_de_alpine_usan_lo_que_define_el_componente(pantalla):
    plantilla, componente, js, _ = PANTALLAS[pantalla]
    texto = _plantilla(plantilla)
    assert f'x-data="{componente}"' in texto
    marcado = texto.split(f'x-data="{componente}"', 1)[1]
    miembros, globales = _miembros(_js(js), componente), _globales()
    variables = set()
    for m in re.finditer(r'x-for="\(?\s*(\w+)\s*(?:,\s*(\w+))?\s*\)?\s+in\s', marcado):
        variables |= {v for v in m.groups() if v}
    faltan = []
    for m in _ATRIBUTO_ALPINE.finditer(marcado):
        for ident in _identificadores(m.group(1)) - _PALABRAS_JS - variables - miembros - globales:
            faltan.append(f"{ident}  ({m.group(0).strip()[:80]})")
    assert not faltan, f"{plantilla} usa lo que «{componente}» no define:\n" + "\n".join(faltan)


@pytest.mark.parametrize("pantalla", PANTALLAS)
def test_las_clases_existen(pantalla):
    plantilla, _, _, hoja = PANTALLAS[pantalla]
    definidas = _definidas("sistema.css", hoja)
    faltan = sorted(_clases_de(_plantilla(plantilla)) - definidas - set(GANCHOS))
    assert not faltan, f"Clases de {plantilla} sin regla en sistema.css ni en {hoja}: {faltan}"
    assert not (set(GANCHOS) & definidas), "Un gancho ya tiene regla: quítelo de GANCHOS"


def test_lo_que_el_javascript_busca_existe_en_la_plantilla():
    html = _plantilla("movimientos.html")
    js = _js("movimientos.js")
    for ref in set(re.findall(r"\$refs\.(\w+)", js)):
        assert f'x-ref="{ref}"' in html, ref
    for id_ in ("mv-catalogos", "mv-periodo-panel", "mv-mas-panel", "mv-n-fecha", "mv-n-valor", "mv-n-cuenta",
                "mv-n-destino", "mv-n-descripcion", "mv-n-tercero", "mv-n-guia", "mv-n-categoria"):
        assert f'id="{id_}"' in html and f"'{id_}'" in js, id_
    assert 'id="mv-pestana-{{ clave or \'todos\' }}"' in (PLANTILLAS / "movimientos.html").read_text(encoding="utf-8")
    # la clase que pone el JavaScript para la entrega existe
    assert "mv-entrega" in js and ".mv-entrega" in (CSS / "paginas" / "movimientos.css").read_text(encoding="utf-8")


def test_el_segundo_clic_de_un_doble_clic_no_abre_otro_movimiento():
    """Doble clic en «Guardar cambios» o en «Sí, anular»: el primer clic guarda y cierra el cuadro, y el segundo
    (event.detail = 2) caía en la fila de abajo y abría otro movimiento (revisión, u2_editor.py). Todo lo que abre o
    lleva a algo desde la tabla deja pasar ese segundo clic."""
    html = _plantilla("movimientos.html")
    cuerpo = html.split('x-ref="cuerpo"', 1)[1].split("</tbody>", 1)[0]
    clics = re.findall(r'@click="([^"]*)"', cuerpo)
    assert len(clics) == 4, clics                                        # la fila, el enlace de la fecha y los dos botones
    assert all("segundoClic($event)" in c or c == "abrirFila($event, m)" for c in clics), clics
    assert re.search(r"<a [^>]*@click=\"segundoClic\(\$event\)", cuerpo)
    js = _js("movimientos.js")
    assert re.search(r"segundoClic\(e\) \{[^}]*e\.detail > 1", js)
    assert re.search(r"abrirFila\(e, m\) \{\s*if \(this\.segundoClic\(e\)", js)


def test_nuevo_movimiento_en_un_mes_cerrado_senala_la_fecha():
    """423 (mes cerrado o caja del día cerrada): lo decide la fecha. La frase del mes («Noviembre de 2026 está
    cerrado…») no nombra ningún campo y el error quedaba sin campo ni foco (revisión, u3_nuevo_soportes.py)."""
    js = _js("movimientos.js")
    registrar = js.split("async registrar(", 1)[1].split("\n    },", 1)[0]
    assert re.search(r"this\._errorNuevo\(e\.status === 423 \? 'fecha' : _campoDelMensaje\(e\.message\), e\.message\)",
                     registrar)


def test_los_eventos_del_encabezado_los_escucha_la_pantalla():
    html = _plantilla("movimientos.html")
    for evento in ("nuevo-movimiento", "exportar-movimientos", "imprimir-movimientos"):
        assert f"$dispatch('{evento}')" in html and f"@{evento}.window=" in html, evento
    for evento in ("movimiento-guardado", "soportes-cambiados"):
        assert f"@{evento}.window=" in html, evento


# ---------------------------------------------------------------------------------------------------------------------
# Reglas de la guía en los archivos del área
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("pantalla", PANTALLAS)
def test_plantilla_sin_estilos_ni_ventanas(pantalla):
    texto = _plantilla(PANTALLAS[pantalla][0])
    assert not re.search(r"[\s:]style\s*=", texto) and "<style" not in texto
    assert "_blank" not in texto and "window.open" not in texto
    assert not re.search(r"""(?:src|href)=["'](?:/static/|https?://)""", texto)
    for prohibido in ("◀", "▶", "☰", "▲", "▼", "&times;", "×"):
        assert prohibido not in texto, prohibido
    assert "pruebas-nucleo" not in texto
    assert not re.search(r'x-data="\w+"[^>]*\sdata-hoy\b', texto)      # _Dia.revisar() reescribe data-hoy


@pytest.mark.parametrize("archivo", ["movimientos.js", "guias.js", "clasificar.js", "modales.js"])
def test_javascript_con_el_nucleo(archivo):
    texto = _js(archivo).replace("confirmar(", "").replace("confirmarGuiaRepetida(", "")
    for prohibido in ("confirm(", "alert(", "prompt(", "toISOString", "innerHTML", "outerHTML", "insertAdjacentHTML",
                      "window.open", "_blank", "document.write", "eval("):
        assert prohibido not in texto, (archivo, prohibido)
    assert not re.search(r"(?<![\w.])fetch\(", texto), archivo           # siempre api() de app.js
    assert ".style." not in texto and "setAttribute('style'" not in texto, archivo


def test_lo_que_crea_un_movimiento_lleva_token_envio():
    js = _js("movimientos.js")
    assert "token_envio: this.nToken" in js and "this.nToken = tokenEnvio()" in js
    assert "guardarRecibos(" in js                                       # CJ21: el recibo, con el movimiento


def test_la_guia_repetida_se_lee_donde_la_manda_el_programa(admin):
    """El 409 trae {guia, fecha, valor, movimiento_id} AL LADO de `detail` (web/errores.py); `detail` es la frase.
    api() de app.js guarda en e.detalle solo `detail` (un texto): leer e.detalle.guia nunca encontraba la guía y la
    pregunta «¿Registrarla otra vez?» no salía (quedaba un error sin salida). Todo pasa por guiaRepetida(e)."""
    cuerpo = {"fecha": hoy_local(), "tipo": "ingreso", "valor": 9000, "cuenta_id": 1, "guia": "700055500011"}
    assert admin.post("/api/movimientos", json={**cuerpo, "token_envio": "prueba-guia-1"}).status_code == 200
    r = admin.post("/api/movimientos", json={**cuerpo, "token_envio": "prueba-guia-2"})
    assert r.status_code == 409
    datos = r.json()
    assert isinstance(datos["detail"], str) and datos["guia"] == "700055500011" and datos["fecha"] == cuerpo["fecha"]
    # PE-36: la fecha como se dice en la oficina (hoy, o «el viernes 5 de diciembre»), con el valor
    assert datos["detail"] == f"La guía 700055500011 ya se registró hoy por {pesos(9000)}."
    # el lado del navegador: nadie lee e.detalle.guia; guiaRepetida(e) mira e.datos (api() lo trae, PE-14) y e.detalle;
    # ya no saca la guía de la frase
    modales = _js("modales.js")
    assert "function guiaRepetida(e)" in modales and "e.datos" in modales
    assert "ya fue registrada" not in modales and ".exec(String(e.message" not in modales
    for archivo in ("movimientos.js", "modales.js"):
        texto = _js(archivo)
        assert "e.detalle.guia" not in texto and "e.detalle && e.detalle.guia" not in texto, archivo
    assert "guiaRepetida(e)" in _js("movimientos.js")


def test_la_pregunta_de_la_guia_repetida_dice_el_dia_como_la_oficina():
    """PE-36: «La guía … ya se registró hoy por $ 12.000» o «… el viernes 5 de diciembre por …» (el año solo si no es
    el de hoy), la misma frase del programa; antes decía «ya fue registrada el 05/12/2026»."""
    modales = _js("modales.js")
    confirmar = modales.split("function confirmarGuiaRepetida(", 1)[1].split("\n}", 1)[0]
    assert "titulo: `La guía ${d.guia} ya se registró ${cuando}${valor}`" in confirmar
    assert re.search(r"d\.fecha === hoyISO\(\) \? 'hoy'", confirmar) and "fechaLarga(d.fecha)" in confirmar
    assert re.search(r"replace\(/ de \\d\{4\}\$/, ''\)", confirmar)       # sin « de AAAA» en el año de hoy


def test_el_pago_con_creditos_se_reconoce_por_sus_creditos_al_anular():
    """PE-33: el cuadro de anular y el «Deshacer» del aviso reconocen el pago de créditos por `lim.creditos` (también el
    que se unió en «Depurar la cartera» o al importar), no por el origen «cobro». La frase dice que sus créditos vuelven
    a quedar pendientes en Cartera y no dice «se puede restaurar»; el aviso no ofrece «Deshacer» (PE-31: ese pago no
    se restaura: la anulación soltó sus créditos)."""
    js = _js("modales.js")
    consecuencia = _metodo(js, "consecuenciaAnular() {")
    assert "const n = (this.lim.creditos || []).length;" in consecuencia and "origen" not in consecuencia
    pago, otro = consecuencia.split("if (n) {", 1)[1].split("\n      }\n", 1)
    assert "'El crédito que paga vuelve a quedar pendiente'" in pago
    assert "`Los ${n} créditos que paga vuelven a quedar pendientes`" in pago
    assert "en Cartera" in pago and "no se restaura" in pago and "se puede restaurar" not in pago
    assert "se puede restaurar" in otro
    anular = _metodo(js, "async anular() {")
    assert anular.index("const n = (this.lim.creditos || []).length;") < anular.index("await api(")
    assert "const restaurable = !n && !r.creditos_soltados && r.origen !== 'cobro' && r.origen !== 'cierre';" in anular
    assert "accion: restaurable ? { texto: 'Deshacer'" in anular


def test_el_editor_del_pago_de_creditos_no_dice_que_vino_de_cartera():
    """Defectos del manual (17:00): el pago de un crédito cobrado en la caja del día decía «Se registró con «Registrar
    pago» en Cartera.»: los pagos de Cartera y los de la caja guardan el mismo origen («cobro»). La frase vale para
    los dos."""
    origen = _metodo(_js("modales.js"), "origen() {")
    assert "«Registrar pago»" not in origen
    assert "if (b.origen === 'cobro') partes.push('Se registró como pago de créditos, en Cartera o en la caja del día.');" \
        in origen
    caja = _js("caja.js")
    assert "api('/api/cartera/cobrar'" in caja       # la caja cobra por la misma ruta de Cartera: origen «cobro»


def test_el_423_del_editor_lo_decide_la_fecha():
    """PE-34: en el editor, un 423 (mes o caja de ese día cerrados) se señala en la fecha, como en «Nuevo movimiento»:
    _campoDelMensaje no reconoce la frase del mes cerrado y el error quedaba sin campo."""
    error = _metodo(_js("modales.js"), "_errorDelServidor(e, campo = null) {")
    assert "if (e.status === 423) campo = 'fecha';" in error
    assert error.index("e.status === 423") < error.index("this._mostrarError(")


def test_buscar_guia_concuerda_el_tipo():
    """PE-35: «Entrega registrada el …» (antes «Entrega registrado»); las ventas tienen su frase aparte."""
    js = _js("guias.js")
    assert ("`${etiquetaTipo(m)} ${etiquetaTipo(m) === 'Entrega' ? 'registrada' : 'registrado'} el "
            "${fechaLarga(m.fecha)} por ${pesos(m.valor)}.`") in js
    assert "${etiquetaTipo(m)} registrado el" not in js


def test_el_credito_pagado_dice_pagado():
    """PE-37 (decisión 6: «pago de crédito», nunca «cobro» a la vista): la columna Cuenta del crédito pagado dice
    «Pagado el 6 dic»."""
    js = _js("movimientos.js")
    cuenta = _metodo(js, "cuentaDe(m) {")
    assert "'Pagado el ' + fechaBreve(m.cobrado_en)" in cuenta and "Cobrado" not in cuenta
    assert "'Crédito pagado el ' + fechaCorta(m.cobrado_en)" in _metodo(js, "tituloCuenta(m) {")


def test_el_filtro_por_importacion_se_lee_de_la_direccion_y_se_puede_quitar():
    """PE-38: /movimientos?importacion=<id> (los enlaces de Importar): la lista solo con lo que trajo ese archivo, en
    todas las fechas, y un filtro con nombre que se quita: «Importados de «archivo»» (el nombre sale de
    GET /api/importaciones/{id}; si esa consulta falla, «Importados de un archivo»)."""
    js = _js("movimientos.js")
    leer = _metodo(js, "_leerUrl() {")
    assert "importacion: 0" in leer and "this.importacion = Math.max(0, Math.round(u.importacion) || 0);" in leer
    assert "this.q || this.tercero_id || this.importacion" in leer               # sin fechas: todas
    assert "importacion: this.importacion" in _metodo(js, "_escribirUrl() {")
    assert "importacion: this.importacion" in _metodo(js, "_filtros() {")
    chips = _metodo(js, "chips() {")
    assert "clave: 'importacion'" in chips and "'Importados de un archivo'" in chips
    assert "`Importados de «${this.importacionArchivo}»`" in chips
    assert "clave === 'importacion'" in _metodo(js, "quitarChip(clave) {")
    assert "this.importacion" in _metodo(js, "hayFiltros() {")
    assert "importacion: 0" in _metodo(js, "quitarFiltros() {")
    nombre = _metodo(js, "async _nombrarImportacion() {")
    assert "api('/api/importaciones/' + id" in nombre
    assert re.search(r"'importacion'[^\]]*\]\) \{\s*this\.\$watch\(k", js)          # cambiar el filtro recarga


def test_el_editor_del_gasto_no_deja_la_tercera_columna_vacia():
    """PE-39 (con PE-7, .formulario .doble de sistema.css): en el editor de un gasto las filas 2 y 3 tienen dos campos
    (Cuenta y Categoría; «Pagado a» y Comprobante) y dejaban vacía la tercera columna. Categoría y «Pagado a» ocupan
    dos columnas solo en el gasto (en la venta esas filas ya van llenas) y «Pagado a» solo si su fila queda con dos
    campos (un gasto que trae guía, orden, destino o destinatario ya llena la fila)."""
    assert re.search(r"\.formulario \.doble \{[^}]*span 2", (CSS / "sistema.css").read_text(encoding="utf-8"))
    html = _plantilla("_modales.html")
    editor = html.split('<fieldset class="formulario formulario-3"', 1)[1].split("</fieldset>", 1)[0]
    categoria = re.search(r'<div class="campo"[^>]*>\s*<label for="dlg-mov-categoria"', editor).group(0)
    tercero = re.search(r'<div class="campo editor-fila"[^>]*>\s*<label for="dlg-mov-tercero"', editor).group(0)
    # sin cadenas que no sean clases en :class (test_dialogos_base las lee como clases de sistema.css)
    assert ":class=\"categoriaDoble() ? 'doble' : ''\"" in categoria
    assert ":class=\"terceroDoble() ? 'doble' : ''\"" in tercero
    js = _js("modales.js")
    assert "categoriaDoble() { return this.m.tipo === 'egreso'; }" in js
    ancho = _metodo(js, "terceroDoble() {")
    assert "this.m.tipo !== 'egreso'" in ancho and "this.verCampo(c)" in ancho


@pytest.mark.parametrize("hoja", ["paginas/movimientos.css", "paginas/guias.css", "paginas/clasificar.css"])
def test_hoja_de_estilos_con_los_tokens(hoja):
    css = re.sub(r"/\*.*?\*/", "", (CSS / hoja).read_text(encoding="utf-8"), flags=re.S)
    assert "@import" not in css and "http" not in css
    assert not re.search(r"font-weight:\s*[5-6]00", css)
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b", css)                    # colores solo con los tokens de sistema.css
    assert "outline: none" not in css and "outline:none" not in css
    assert "!important" not in css
    for var in set(re.findall(r"var\((--[\w-]+)", css)):
        assert f"{var}:" in (CSS / "sistema.css").read_text(encoding="utf-8"), (hoja, var)
