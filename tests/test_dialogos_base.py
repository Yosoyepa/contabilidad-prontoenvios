"""Las piezas de la base encajan entre sí (revisión final de la base, docs/INTERFAZ.md):

- cada expresión de Alpine de _modales.html, _dialogos.html y _buscador.html usa solo lo que su componente define
  (modales.js o Alpine.data de app.js) o una función global de app.js: el marcado y el comportamiento no se separan
  (BI-2: el marcado nuevo de soportes y del editor nombraba cuenta(), ocupado(), tactil… que modales.js no tenía y
  cada página de la base mostraba errores en la consola);
- toda clase que esas plantillas y las de la base ponen existe en sistema.css, salvo los ganchos anotados abajo;
- los diálogos de _modales.html son de la pila de app.js (x-dialogo sobre .velo > .dialogo), sin el adaptador del
  marcado anterior ni diálogos del navegador.
"""
from __future__ import annotations

import re

import pytest

from app.config import APP_DIR

PLANTILLAS = APP_DIR / "templates"
JS = APP_DIR / "static" / "js"
CSS = APP_DIR / "static" / "css" / "sistema.css"

PARCIALES = ["_modales.html", "_dialogos.html", "_buscador.html"]
BASE = ["base.html", "_iconos.html", "_componentes.html", "_suelta.html", "_documento.html", "login.html",
        "primer_uso.html", "error.html", "ayuda.html", "muestra.html", "imprimir_muestra.html"] + PARCIALES

# Clases que no llevan regla propia a propósito: marcan un bloque para que una regla de contexto, una pantalla o una
# prueba lo encuentre.
GANCHOS = {
    "soportes": "el diálogo de soportes (sus partes llevan .soportes-*)",
    "editor-movimiento": "el diálogo del editor (sus partes llevan .editor-*)",
    "doc-emisor": "membrete del documento: lo dibujan .doc-cabeza .logo y .doc-negocio",
    "doc-emitido": "«Emitido el…»: lo dibuja .doc-titulo span",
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
    return re.sub(r"(?m)^\s*//.*$", "", texto)


def _componentes() -> dict[str, str]:
    """{'soportes': cuerpo, 'confirmacion': cuerpo, …}: los de modales.js (function x() { return {…} }) y los
    Alpine.data('x', …) de app.js."""
    comps: dict[str, str] = {}
    modales = _sin_comentarios_js((JS / "modales.js").read_text(encoding="utf-8"))
    partes = re.split(r"(?m)^function (\w+)\(\) \{", modales)
    comps.update({partes[i]: partes[i + 1] for i in range(1, len(partes), 2)})
    app = _sin_comentarios_js((JS / "app.js").read_text(encoding="utf-8"))
    partes = re.split(r"Alpine\.(?:data\('(\w+)'|directive\('\w+')", app)
    comps.update({partes[i]: partes[i + 1] for i in range(1, len(partes), 2) if partes[i]})
    return comps


def _miembros(cuerpo: str) -> set[str]:
    """Propiedades (clave: valor) y métodos (nombre(…) {) definidos en el objeto del componente."""
    claves = set(re.findall(r"(?:^|[{,])\s*(\w+)\s*:(?!:)", cuerpo, flags=re.M))
    metodos = set(re.findall(r"(?m)^\s+(?:async\s+)?(?:get\s+)?(\w+)\s*\([^)]*\)\s*\{", cuerpo))
    return claves | metodos


def _globales() -> set[str]:
    nombres: set[str] = set()
    for archivo in ("app.js", "modales.js"):
        t = _sin_comentarios_js((JS / archivo).read_text(encoding="utf-8"))
        nombres |= set(re.findall(r"(?m)^(?:async\s+)?function\s+(\w+)", t))
        nombres |= set(re.findall(r"(?m)^(?:const|let|var)\s+(\w+)", t))
    return nombres


def _identificadores(expresion: str) -> set[str]:
    expresion = re.sub(r"'(?:[^'\\]|\\.)*'", "''", expresion)
    expresion = re.sub(r"`(?:[^`\\]|\\.)*`", "''", expresion)
    return set(re.findall(r"(?<![\w.$])([A-Za-z_]\w*)", expresion))


def _bloques(texto: str) -> list[tuple[str, str]]:
    """[(componente, marcado)] partiendo la plantilla en cada x-data."""
    marcas = list(re.finditer(r'x-data="(\w+)(?:\(\))?"', texto))
    return [(m.group(1), texto[m.start():(marcas[i + 1].start() if i + 1 < len(marcas) else len(texto))])
            for i, m in enumerate(marcas)]


@pytest.mark.parametrize("nombre", PARCIALES + ["base.html"])
def test_las_expresiones_de_alpine_usan_lo_que_define_su_componente(nombre):
    texto = _sin_comentarios((PLANTILLAS / nombre).read_text(encoding="utf-8"))
    comps, globales = _componentes(), _globales()
    bloques = _bloques(texto)
    assert bloques, nombre
    faltan = []
    for comp, marcado in bloques:
        assert comp in comps, f"{nombre}: x-data='{comp}' no está en modales.js ni en Alpine.data de app.js"
        miembros = _miembros(comps[comp])
        variables = set()
        for m in re.finditer(r'x-for="\(?\s*(\w+)\s*(?:,\s*(\w+))?\s*\)?\s+in\s', marcado):
            variables |= {v for v in m.groups() if v}
        for m in _ATRIBUTO_ALPINE.finditer(marcado):
            for ident in _identificadores(m.group(1)) - _PALABRAS_JS - variables - miembros - globales:
                faltan.append(f"{comp}: {ident}  ({m.group(0).strip()[:70]})")
    assert not faltan, f"{nombre} usa lo que su componente no define:\n" + "\n".join(faltan)


def test_el_menu_de_la_persona_se_cierra_antes_de_abrir_su_dialogo():
    """Al elegir «Mi contraseña» o «Cambiar de persona», el menú se cierra y el foco pasa a su botón antes de abrir el
    diálogo, que al cerrarse devuelve el foco ahí. Antes el menú quedaba abierto detrás del diálogo y después de
    cerrarlo (revisión final de la base; probado con clics y teclas reales)."""
    html = _sin_comentarios((PLANTILLAS / "base.html").read_text(encoding="utf-8"))
    for abrir in ("abrirMiClave()", "abrirCambiarPersona()"):
        m = re.search(r'@click="([^"]*' + re.escape(abrir) + r'[^"]*)"', html)
        assert m, f"la opción que llama {abrir} no está en un @click del menú (menuDesplegable)"
        assert 0 <= m.group(1).find("cerrar(true)") < m.group(1).find(abrir), m.group(1)
    assert "onclick=" not in html.split('id="menu-usuario"', 1)[1].split("</form>", 1)[0]


def test_modales_son_dialogos_de_la_pila():
    html = _sin_comentarios((PLANTILLAS / "_modales.html").read_text(encoding="utf-8"))
    js = _sin_comentarios_js((JS / "modales.js").read_text(encoding="utf-8"))
    for comp in ("soportes()", "editorMovimiento()"):
        assert re.search(rf'<div class="velo" hidden x-data="{re.escape(comp)}" x-dialogo="abierto"', html), comp
    assert html.count('class="dialogo ') == 2 and html.count('class="dialogo-pie"') == 2
    assert "modal-fondo" not in html and "modal-fondo" not in js and "_adoptarModal" not in js
    for prohibido in ("confirm(", "prompt(", "alert(", "window.open", "_blank"):
        assert not re.search(rf"(?<![\w.]){re.escape(prohibido)}", js), prohibido
    # lo que crea un soporte lleva token_envio; los catálogos del editor no se piden al cargar cada página
    assert js.count("token_envio") >= 3
    assert "init()" not in js


def _clases_de(texto: str) -> set[str]:
    texto = _sin_comentarios(texto)
    clases: set[str] = set()
    forma = re.compile(r"[a-z][\w-]*[a-z0-9]")
    for m in re.finditer(r'\sclass="([^"]*)"', texto):
        valor = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", " ", m.group(1))
        clases |= {c for c in valor.split() if forma.fullmatch(c)}
    for m in re.finditer(r'\s:class="([^"]*)"', texto):
        for cadena in re.findall(r"'([^']*)'", m.group(1)):
            clases |= {c for c in cadena.split() if forma.fullmatch(c)}
    return clases


def test_las_clases_de_la_base_existen_en_sistema_css():
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    css = re.sub(r"url\([^)]*\)", "", css)
    definidas = set(re.findall(r"\.(-?[_a-zA-Z][\w-]*)", css))
    faltan = []
    for nombre in BASE:
        for clase in sorted(_clases_de((PLANTILLAS / nombre).read_text(encoding="utf-8"))):
            if clase not in definidas and clase not in GANCHOS:
                faltan.append(f"{nombre}: .{clase}")
    assert not faltan, "Clases sin regla en sistema.css:\n" + "\n".join(faltan)
    assert not (set(GANCHOS) & definidas), "Un gancho ya tiene regla: quítelo de GANCHOS"
