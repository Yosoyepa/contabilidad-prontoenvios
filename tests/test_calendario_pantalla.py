"""Caja · mes en pantalla (F07 y F05): la plantilla y el comportamiento casan.

- Cada expresión de Alpine de la página armada por el servidor (caja_mes.html con el parcial _caja_reporte.html) usa
  solo lo que define su componente (cajaMes de caja_mes.js, comparacionReporte de caja_reporte.js), un x-data en
  línea, una variable de su x-for o una función global (app.js, modales.js, caja_reporte.js). Así apareció que el
  parcial nombraba coincideBusqueda() y diaCorto(), que el JS no tenía: la consola se llenaba de errores y las filas
  de las diferencias no se veían.
- x-if y x-for van en <template> con un solo elemento adentro; x-show nunca va en <template>.
- Lo que el JS busca en la página existe: x-ref, los id cr-valor-, cr-cliente- y cr-pago- de cada guía, data-guia de
  cada fila (la pistola la busca) y data-fecha de cada día.
- Toda clase existe en sistema.css o en las hojas de la pantalla; las hojas usan solo los colores y medidas de
  sistema.css (variables), letra de 400 o 700 y nada de internet.
- Reglas del programa: sin style=, sin ventanas nuevas, sin diálogos del navegador, sin fetch suelto, sin innerHTML,
  sin toISOString (corre la fecha a UTC) y lo que agrega ventas lleva token_envio.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

import pytest

from app.config import APP_DIR

PLANTILLAS = APP_DIR / "templates"
ESTATICOS = APP_DIR / "static"
JS = ESTATICOS / "js"
SISTEMA = ESTATICOS / "css" / "sistema.css"
HOJAS = [ESTATICOS / "css" / "paginas" / "caja_mes.css", ESTATICOS / "css" / "paginas" / "caja_reporte.css"]
MIAS = ["caja_mes.html", "_caja_reporte.html"]
COMPONENTES = {"cajaMes": "caja_mes.js", "cajaMesBarra": "caja_mes.js", "comparacionReporte": "caja_reporte.js"}
ARCHIVOS_JS = sorted(set(COMPONENTES.values()))

# Clases que no llevan regla propia a propósito: marcan un bloque para el JS o para una regla de contexto.
GANCHOS = {
    "comparacion-reporte": "raíz del parcial: solo lleva el x-data (el diálogo es .velo > .dialogo)",
}

_PALABRAS_JS = {"true", "false", "null", "undefined", "in", "of", "new", "typeof", "instanceof", "this", "window",
                "document", "Math", "Number", "String", "JSON", "Array", "Object", "Date", "Boolean",
                "encodeURIComponent", "if", "else", "return", "let", "const", "var", "location", "history"}
_SIN_REVISAR = re.compile(r"^x-(?:data|ref|cloak|ignore|transition(?:[:.].*)?)$")
_ALPINE = re.compile(r"^(?:x-[\w:.-]+|@[\w.:-]+|:[\w.-]+)$")
_VACIOS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


# ------------------------------------------------------------------------------------------------------- utilidades
def _sin_comentarios(texto: str) -> str:
    texto = re.sub(r"\{#.*?#\}", "", texto, flags=re.S)
    return re.sub(r"<!--.*?-->", "", texto, flags=re.S)


def _sin_comentarios_js(texto: str) -> str:
    texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", texto)


def _js(archivo: str) -> str:
    return _sin_comentarios_js((JS / archivo).read_text(encoding="utf-8"))


def _plantilla(nombre: str) -> str:
    return _sin_comentarios((PLANTILLAS / nombre).read_text(encoding="utf-8"))


def _miembros(nombre: str) -> set[str]:
    """Propiedades, métodos y getters del objeto de Alpine.data(nombre): las líneas con la sangría del primero."""
    archivo = COMPONENTES[nombre]
    js = _js(archivo)
    m = re.search(r"Alpine\.data\('" + nombre + r"',\s*\(\)\s*=>\s*\(\{\n", js)
    assert m, f"{archivo} no registra Alpine.data('{nombre}', () => ({{ … }}))"
    lineas = js[m.end():].split("\n")
    sangria = len(lineas[0]) - len(lineas[0].lstrip())
    miembros: set[str] = set()
    for linea in lineas:
        if not linea.strip():
            continue
        s = len(linea) - len(linea.lstrip())
        if s < sangria:
            break
        if s == sangria:
            mm = re.match(r"\s*(?:async\s+)?(?:get\s+)?([A-Za-z_$][\w$]*)\s*[:(]", linea)
            if mm:
                miembros.add(mm.group(1))
    assert len(miembros) > 3, (nombre, miembros)
    return miembros


def _globales() -> set[str]:
    nombres: set[str] = set()
    for archivo in ("app.js", "modales.js", "caja_reporte.js", "caja_mes.js"):
        t = _js(archivo)
        nombres |= set(re.findall(r"(?m)^(?:async\s+)?function\s+(\w+)", t))
        nombres |= set(re.findall(r"(?m)^(?:const|let|var|class)\s+(\w+)", t))
    return nombres


def _identificadores(expresion: str) -> set[str]:
    expresion = re.sub(r"'(?:[^'\\]|\\.)*'", "''", expresion)
    expresion = re.sub(r'"(?:[^"\\]|\\.)*"', "''", expresion)
    expresion = re.sub(r"`(?:[^`\\]|\\.)*`", "''", expresion)
    expresion = re.sub(r"([{,]\s*)[A-Za-z_$][\w$]*(\s*:)(?!:)", r"\1\2", expresion)     # claves de un objeto
    return set(re.findall(r"(?<![\w.$])([A-Za-z_]\w*)", expresion))


def _claves_en_linea(valor: str) -> set[str]:
    return set(re.findall(r"(?:^|[{,])\s*([A-Za-z_$][\w$]*)\s*:", valor))


def _variables_del_for(valor: str) -> set[str]:
    m = re.match(r"\s*\(?\s*(\w+)\s*(?:,\s*(\w+))?\s*\)?\s+(?:in|of)\s", valor)
    assert m, f"x-for sin variables: {valor}"
    return {v for v in m.groups() if v}


class _Pagina(HTMLParser):
    """Recorre el marcado con el ámbito de Alpine de cada elemento: componentes (x-data con nombre), claves de los
    x-data en línea y variables de los x-for de sus antepasados."""

    def __init__(self, miembros: dict[str, set[str]], globales: set[str]):
        super().__init__(convert_charrefs=True)
        self.miembros, self.globales = miembros, globales
        self.pila: list[dict] = []
        self.problemas: list[str] = []
        self.revisadas = 0
        self.componentes: list[str] = []

    def _ambito(self) -> tuple[tuple[str, ...], frozenset]:
        if not self.pila:
            return (), frozenset()
        return self.pila[-1]["comps"], self.pila[-1]["nombres"]

    def _abrir(self, etiqueta: str, attrs: list[tuple[str, str | None]], vacio: bool) -> None:
        if self.pila:
            self.pila[-1]["hijos"] += 1
        comps, nombres = self._ambito()
        a = {k: (v or "") for k, v in attrs}
        if "x-data" in a:
            valor = a["x-data"].strip()
            if re.fullmatch(r"\w+(?:\(\))?", valor):
                nombre = valor.removesuffix("()")
                if nombre not in self.miembros:
                    self.problemas.append(f"x-data='{nombre}' no es un componente de la pantalla")
                else:
                    comps = comps + (nombre,)
                    self.componentes.append(nombre)
            else:
                nombres = nombres | _claves_en_linea(valor)
        if "x-for" in a:
            nombres = nombres | _variables_del_for(a["x-for"])
        conocidos = set(nombres) | self.globales | _PALABRAS_JS
        for c in comps:
            conocidos |= self.miembros[c]
        for k, v in attrs:
            if not _ALPINE.match(k) or _SIN_REVISAR.match(k):
                continue
            self.revisadas += 1
            if "x-data" not in a and not any("x-data" in p["a"] for p in self.pila):
                self.problemas.append(f"<{etiqueta} {k}> fuera de un x-data")
                continue
            for ident in sorted(_identificadores(v or "") - conocidos):
                self.problemas.append(f"{'/'.join(comps) or 'x-data en línea'}: {ident}  (<{etiqueta} {k}=\"{(v or '')[:80]}\">)")
        if etiqueta != "template" and ("x-if" in a or "x-for" in a):
            self.problemas.append(f"x-if o x-for fuera de <template>: <{etiqueta} {' '.join(a)}>")
        if etiqueta == "template" and "x-show" in a:
            self.problemas.append(f"x-show en <template> (no hace nada): {a['x-show']}")
        if not vacio:
            self.pila.append({"etiqueta": etiqueta, "comps": comps, "nombres": frozenset(nombres), "hijos": 0, "a": a})

    def handle_starttag(self, etiqueta, attrs):
        self._abrir(etiqueta, attrs, etiqueta in _VACIOS)

    def handle_startendtag(self, etiqueta, attrs):
        self._abrir(etiqueta, attrs, True)

    def handle_endtag(self, etiqueta):
        for i in range(len(self.pila) - 1, -1, -1):
            if self.pila[i]["etiqueta"] == etiqueta:
                cerrado = self.pila[i]
                del self.pila[i:]
                a = cerrado["a"]
                if etiqueta == "template" and ("x-if" in a or "x-for" in a) and cerrado["hijos"] != 1:
                    que = f"x-if=\"{a['x-if']}\"" if "x-if" in a else f"x-for=\"{a['x-for']}\""
                    self.problemas.append(f"<template {que}> con {cerrado['hijos']} elementos adentro (debe ser uno)")
                return


def _principal(html: str) -> str:
    i = html.index("<main")
    return html[html.index(">", i) + 1:html.index("</main>", i)]


@pytest.fixture
def pagina(admin):
    r = admin.get("/caja/mes/2026-03")
    assert r.status_code == 200, r.text
    return r.text


# ------------------------------------------------------------------------------------------------------- pruebas
def test_las_expresiones_de_alpine_usan_lo_que_define_su_componente(pagina):
    miembros = {nombre: _miembros(nombre) for nombre in COMPONENTES}
    p = _Pagina(miembros, _globales())
    p.feed(_principal(pagina))
    p.close()
    # la página, las dos piezas de la barra (flechas e «Ir a este mes») y el parcial del reporte
    assert sorted(p.componentes) == ["cajaMes", "cajaMesBarra", "cajaMesBarra", "comparacionReporte"]
    assert p.revisadas > 150                       # recorrió de verdad el mes y el parcial
    assert not p.problemas, "La página usa lo que su componente no define:\n" + "\n".join(p.problemas)


def test_la_pagina_trae_sus_hojas_y_su_comportamiento(admin, pagina):
    for ruta in ("css/paginas/caja_mes.css", "css/paginas/caja_reporte.css", "js/caja_reporte.js", "js/caja_mes.js"):
        assert ruta in pagina, ruta
        assert (ESTATICOS / ruta).is_file(), ruta
        assert admin.get(f"/static/{ruta}").status_code == 200, ruta
    # se registran en alpine:init: van antes de Alpine
    assert pagina.index("js/caja_reporte.js") < pagina.index("js/caja_mes.js") < pagina.index("vendor/alpine.min.js")
    assert pagina.count('x-data="cajaMes"') == 1 and pagina.count('x-data="comparacionReporte"') == 1
    assert pagina.count('x-data="cajaMesBarra"') == 2


def test_lo_que_el_js_busca_existe_en_la_plantilla():
    mes, reporte = _plantilla("caja_mes.html"), _plantilla("_caja_reporte.html")
    for archivo, html in (("caja_mes.js", mes), ("caja_reporte.js", reporte)):
        for ref in sorted(set(re.findall(r"\$refs\.(\w+)", _js(archivo)))):
            assert f'x-ref="{ref}"' in html, f"{archivo} usa $refs.{ref} y la plantilla no lo tiene"
    js = _js("caja_reporte.js")
    # _errorEn() y alMarcar() ponen el cursor en el campo de la guía: cr-valor-, cr-cliente- y cr-pago-
    assert "`cr-${campo}-${f.guia}`" in js and "'cr-valor-' + f.guia" in js
    for campo in ("valor", "cliente", "pago"):
        assert f":id=\"'cr-{campo}-' + f.guia\"" in reporte, campo
    # la pistola lleva la vista a la fila de la guía leída (tr[data-guia~=…]) en cada lista
    assert "tr[data-guia~=" in js
    filas = re.findall(r'<template x-for="(\w+) in [^"]+"[^>]*>\s*<tr\b([^>]*)>', reporte)
    assert len(filas) >= 5, filas
    for variable, atributos in filas:
        assert ":data-guia=" in atributos, f"la fila de x-for '{variable}' no lleva :data-guia"
    assert 'class="dialogo dialogo-ancho dialogo-reporte"' in reporte and "data-cerrar" in reporte
    # la cuadrícula: el día con el foco se busca por data-fecha; «Ver la lista» baja a la tabla de cuadres
    assert 'button[data-fecha="${fecha}"]' in _js("caja_mes.js") and ':data-fecha="d.fecha"' in mes
    for clase in ("mes-hoja-cuadres", "mes-diferencias-tabla"):
        assert f".{clase}'" in _js("caja_mes.js") and clase in mes, clase


def _clases_de(texto: str) -> set[str]:
    """Las clases de class="…" y las cadenas de :class="…" que son clases: claves de un objeto, ramas de un ternario
    o el valor entero (no los argumentos de una función, como claseDif(t('diferencia_neta')))."""
    texto = _sin_comentarios(texto)
    clases: set[str] = set()
    forma = re.compile(r"[a-z][\w-]*[a-z0-9]")
    for m in re.finditer(r'\sclass="([^"]*)"', texto):
        valor = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", " ", m.group(1))
        clases |= {c for c in valor.split() if forma.fullmatch(c)}
    for m in re.finditer(r'\s:class="([^"]*)"', texto):
        for cadena in re.finditer(r"'([^']*)'", m.group(1)):
            antes = m.group(1)[:cadena.start()].rstrip()
            despues = m.group(1)[cadena.end():].lstrip()
            if antes.endswith(("(", ",")) and not despues.startswith(":"):
                continue                                                   # argumento de una función
            clases |= {c for c in cadena.group(1).split() if forma.fullmatch(c)}
    for m in re.finditer(r"""['"]clase['"]\s*:\s*['"]([^'"]+)['"]|\bclase\s*=\s*['"]([^'"]+)['"]""", texto):
        clases |= set((m.group(1) or m.group(2)).split())
    return clases


def _clases_del_js() -> set[str]:
    """Las que el JS devuelve para un :class (claseDia, claseDif, claseEstado, el punto de cada pendiente…)."""
    clases: set[str] = set()
    for archivo in ARCHIVOS_JS:
        clases |= set(re.findall(r"(?:return |\? |: |\{ |, )'((?:es|mes|cr|estado|punto|con)-[a-z][\w-]*[a-z0-9])'",
                                 _js(archivo)))
    m = re.search(r"claseEstado\(x\) \{(.*?)\n    \},", _js("caja_mes.js"), flags=re.S)
    assert m, "caja_mes.js sin claseEstado(x)"
    estados = re.findall(r"return (?:[^;]*\? )?'(\w+)'(?: : '(\w+)')?", m.group(1))
    clases |= {f"mes-estado-{e}" for par in estados for e in par if e}
    assert {"mes-estado-bien", "mes-estado-alerta", "mes-estado-activo", "mes-estado-neutro"} <= clases
    return clases


def _definidas() -> set[str]:
    clases: set[str] = set()
    for hoja in [SISTEMA, *HOJAS]:
        css = re.sub(r"/\*.*?\*/", "", hoja.read_text(encoding="utf-8"), flags=re.S)
        css = re.sub(r"url\([^)]*\)", "", css)
        clases |= set(re.findall(r"\.(-?[_a-zA-Z][\w-]*)", css))
    return clases


def test_toda_clase_tiene_su_regla():
    for hoja in HOJAS:
        assert hoja.is_file(), f"falta {hoja.relative_to(ESTATICOS)}"
    definidas = _definidas()
    faltan = []
    for nombre in MIAS:
        faltan += [f"{nombre}: .{c}" for c in sorted(_clases_de((PLANTILLAS / nombre).read_text(encoding="utf-8")))
                   if c not in definidas and c not in GANCHOS]
    faltan += [f"JS: .{c}" for c in sorted(_clases_del_js()) if c not in definidas and c not in GANCHOS]
    assert not faltan, "Clases sin regla en sistema.css ni en las hojas de la pantalla:\n" + "\n".join(faltan)
    assert not (set(GANCHOS) & definidas), "Un gancho ya tiene regla: quítelo de GANCHOS"


@pytest.mark.parametrize("hoja", HOJAS, ids=lambda h: h.name)
def test_las_hojas_usan_lo_de_sistema_css(hoja):
    texto = re.sub(r"/\*.*?\*/", "", hoja.read_text(encoding="utf-8"), flags=re.S)
    sistema = SISTEMA.read_text(encoding="utf-8")
    propias = set(re.findall(r"(--[\w-]+)\s*:", texto))
    for variable in sorted(set(re.findall(r"var\((--[\w-]+)", texto))):
        assert re.search(re.escape(variable) + r"\s*:", sistema) or variable in propias, variable
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", texto), "colores sueltos: use las variables"
    pesos = set(re.findall(r"font-weight:\s*([^;}\s]+)", texto))
    assert pesos <= {"400", "700", "inherit"}, f"solo letra de 400 o 700: {pesos}"
    assert "@import" not in texto and not re.search(r"url\(\s*['\"]?https?:", texto)
    assert "!important" not in texto


@pytest.mark.parametrize("nombre", MIAS)
def test_reglas_de_las_plantillas(nombre):
    texto = _plantilla(nombre)
    assert not re.search(r"[\s:]style\s*=", texto) and "<style" not in texto, "style= (use una clase)"
    assert "_blank" not in texto and "window.open" not in texto
    assert not re.search(r"""(?:src|href)=["']/static/""", texto)           # siempre estatico('ruta')
    assert not re.search(r"""(?:src|href)=["']https?://""", texto)
    for caracter in ("◀", "▶", "☰", "▲", "▼", "&times;", "×", "✓", "✔"):
        assert caracter not in texto, caracter                             # íconos de _iconos.html


@pytest.mark.parametrize("archivo", ARCHIVOS_JS)
def test_reglas_del_js(archivo):
    js = _js(archivo)
    for llamada in ("confirm", "prompt", "alert", "fetch"):
        assert not re.search(rf"(?<![\w.$]){llamada}\s*\(", js), f"{llamada}() (use confirmar() y api() de app.js)"
    for prohibido in ("window.open", "_blank", "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write",
                      "toISOString", ".style.", "setAttribute('style'"):
        assert prohibido not in js, prohibido
    if "NBSP" in js:
        assert "const NBSP = ' ';" in js and len(re.findall(r"\bNBSP\b", js)) > 1   # espacio duro y en uso


def test_agregar_las_guias_lleva_token_de_envio():
    js = _js("caja_reporte.js")
    assert re.search(r"/agregar`,\s*\{[^;]*token_envio: this\.token", js)
    despues = js.split("/agregar`", 1)[1]
    assert despues.index("this.token = tokenEnvio()") < despues.index("catch (e)")   # uno nuevo tras agregar
    assert "this.token = tokenEnvio();" in js.split("abrir(fecha) {", 1)[1].split("},", 1)[0]


def test_las_preguntas_de_la_comparacion_no_se_encolan():
    """confirmar() de app.js encola: con un doble clic en «Agregar las marcadas» salía una segunda confirmación igual
    al aceptar la primera. Todas las preguntas pasan por _preguntar, que no abre otra mientras hay una abierta."""
    js = _js("caja_reporte.js")
    assert len(re.findall(r"(?<![\w.$])confirmar\s*\(", js)) == 1
    preguntar = js.split("async _preguntar(opciones) {", 1)[1].split("},", 1)[0]
    assert "if (this._preguntando) return false;" in preguntar and "confirmar(opciones)" in preguntar
    assert len(re.findall(r"await this\._preguntar\(\{", js)) == 5   # agregar, usar el valor, usar el número, pasar, quitar


def test_cerrar_con_guias_marcadas_pregunta_por_ellas():
    """PE-28 (con PE-15 de app.js): con guías marcadas, Escape preguntaba «¿Descartar lo que escribió?» y la persona no
    escribió nada: marcó guías (visto en Edge con 3 marcadas). El velo pasa en x-dialogo:opciones su propia pregunta
    (descartar), que cuenta las marcadas y dice si también se pierde la observación; si solo hay una observación sin
    guardar, devuelve {} y queda la pregunta general, que entonces sí es cierta."""
    reporte = _plantilla("_caja_reporte.html")
    velo = re.search(r'<div class="velo" hidden x-dialogo="abierto"(?:[^>"]|"[^"]*")*>', reporte)   # «=>» va entre comillas
    assert velo and 'x-dialogo:opciones="{ descartar: () => textoDescartar() }"' in velo.group(0)
    assert "textoDescartar" in _miembros("comparacionReporte")
    texto = _js("caja_reporte.js").split("textoDescartar() {", 1)[1].split("\n      },", 1)[0]
    assert "const n = this.nMarcadas();" in texto and "if (!n) return {};" in texto
    for frase in ("'¿Cerrar sin agregar la guía marcada?'", "'¿Cerrar sin agregar las guías marcadas?'",
                  "'La guía marcada no se agrega a la caja.'", "`Las ${n} guías marcadas no se agregan a la caja.`",
                  "'Cerrar sin agregarla'", "'Cerrar sin agregarlas'", "cancelar: 'Seguir revisando'",
                  "' La observación tampoco se guarda.'"):
        assert frase in texto, frase


def test_al_leer_el_reporte_dice_que_quedo_guardado():
    """CJ15: el reporte queda guardado al subirlo y el texto no lo decía. Lo dice en cuanto termina de leerlo."""
    carga = _js("caja_reporte.js").split("textoCarga() {", 1)[1].split("\n      },", 1)[0]
    assert carga.count("quedó guardado") == 2            # el archivo nuevo y el que trae guías nuevas
