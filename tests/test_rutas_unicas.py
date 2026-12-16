"""Rutas únicas y enlaces que llevan a algo (Integración).

1. Cada router se incluye una sola vez, ningún par método + ruta se repite y ninguna ruta queda tapada por otra
   anterior con parámetros (FastAPI atiende la primera que coincide: con /api/x/{id} antes, /api/x/exportar nunca
   llegaría a su función).
2. Lo que enlazan las plantillas, el JavaScript y el servidor existe en el programa:
   - plantillas: href="/…" y action="/…" (una página GET o un archivo de /static), :href de Alpine con texto fijo y
     estatico('…') (el archivo existe);
   - JavaScript (los .js y lo que va dentro de las plantillas): api('…'), imprimir('…'), descargar('…'),
     verDocumento('…'), location.href = '…', location.assign('…') y location.replace('…'): una ruta con ese camino;
   - servidor: "enlace": …, "url": …, enlace = … y RedirectResponse(…) de app/: una página GET;
   - ayuda: ir('/…') lleva a una página GET; enlace('tema'), abrirAyuda('tema') y data-tema-ayuda="tema" llevan a un
     tema con su plantilla ayuda/<tema>.html, y cada pantalla del menú tiene el suyo (el «?» y F1 abren ese).
   Lo que no es texto fijo se prueba con «1» en su lugar ('/api/caja/' + fecha + '/cerrar' → /api/caja/1/cerrar; lo
   mismo `${…}`, {{ … }} y el {…} de un f-string). Lo que va después de «?» o de «#» no cuenta.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest
from starlette.routing import Match

from app.config import APP_DIR
from app.web import comun

PLANTILLAS = APP_DIR / "templates"
ESTATICOS = APP_DIR / "static"


# ---------------------------------------------------------------------------------------------------------------------
# Las rutas del programa
# ---------------------------------------------------------------------------------------------------------------------
def _planas(rutas, prefijo=""):
    """(metodo, ruta, expresion, funcion) de cada ruta, en el orden en que FastAPI las prueba."""
    for r in rutas:
        incluido = getattr(r, "original_router", None)          # routers incluidos (FastAPI los guarda aparte)
        if incluido is not None:
            assert not r.include_context.prefix, "los routers del programa no llevan prefijo"
            yield from _planas(incluido.routes, prefijo + r.include_context.prefix)
        elif getattr(r, "methods", None) and getattr(r, "endpoint", None):
            for metodo in sorted(r.methods - {"HEAD"}):
                yield metodo, prefijo + r.path, r.path_regex, f"{r.endpoint.__module__}.{r.endpoint.__name__}"


def test_cada_router_se_incluye_una_vez(app):
    incluidos = Counter(id(r.original_router) for r in app.router.routes if getattr(r, "original_router", None))
    assert len(incluidos) >= 20 and set(incluidos.values()) == {1}


def test_cada_metodo_y_ruta_una_sola_vez(app):
    rutas = list(_planas(app.router.routes))
    assert len(rutas) > 150
    repetidas = {f"{m} {r}": n for (m, r), n in Counter((m, r) for m, r, _, _ in rutas).items() if n > 1}
    assert not repetidas, f"Método y ruta registrados más de una vez: {repetidas}"


def test_ninguna_ruta_queda_tapada_por_otra_anterior(app):
    rutas = list(_planas(app.router.routes))
    tapadas = []
    for j, (metodo, ruta, _, funcion) in enumerate(rutas):
        prueba = re.sub(r"\{[^}]+\}", "x", ruta)
        for metodo_antes, ruta_antes, expresion, funcion_antes in rutas[:j]:
            if metodo_antes == metodo and ruta_antes != ruta and expresion.match(prueba):
                tapadas.append(f"{metodo} {ruta} ({funcion}): la toma antes {ruta_antes} ({funcion_antes})")
    assert not tapadas, tapadas


# ---------------------------------------------------------------------------------------------------------------------
# Lectura de enlaces
# ---------------------------------------------------------------------------------------------------------------------
_CADENA_JS = re.compile(r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`""", re.S)
_CADENA_PY = re.compile(r"""[fFrR]{0,2}(?:"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')""")


def _operandos(texto: str, i: int, cadena: re.Pattern, python: bool) -> list[str] | None:
    """Los sumandos de la expresion que empieza en i (hasta , ; o el cierre del parentesis de afuera). None si es una
    condicion (a ? b : c, «x if c else y» se queda con x)."""
    partes, actual, hondo, j = [], "", 0, i
    while j < len(texto):
        c = texto[j]
        m = cadena.match(texto, j) if (c in "'\"`" or (python and c in "fFrR")) else None
        if m and (not python or c in "'\"" or texto[j + 1:j + 2] in "'\"" or texto[j + 2:j + 3] in "'\""):
            actual += m.group(0)
            j = m.end()
            continue
        if hondo == 0:
            if c in ",;" or c in ")]}":
                break
            if python and texto.startswith(" if ", j):
                break
            if not python and c == "?" and not texto.startswith("?.", j):
                return None
            if c == "+":
                partes.append(actual)
                actual = ""
                j += 1
                continue
        if c in "([{":
            hondo += 1
        elif c in ")]}":
            hondo -= 1
        actual += c
        j += 1
    partes.append(actual)
    return partes


def _direccion(partes: list[str] | None, cadena: re.Pattern, python: bool) -> str | None:
    """La direccion que arman los sumandos: el texto fijo tal cual y «1» por cada parte variable de un camino."""
    if not partes:
        return None
    url = ""
    for k, p in enumerate(partes):
        p = p.strip()
        if cadena.fullmatch(p):
            prefijo = re.match(r"[fFrR]*", p).group(0) if python else ""
            cuerpo = p[len(prefijo) + 1:-1]
            hueco = None
            if python and "f" in prefijo.lower():
                hueco = r"\{[^{}]*\}"
            if not python and p.startswith("`"):
                hueco = r"\$\{[^}]*\}"
            if hueco:
                cuerpo = re.sub(hueco, lambda m: _relleno(url + m.string[:m.start()]), cuerpo)
            url += cuerpo
        elif k == 0:
            return None
        else:
            url += _relleno(url)
    return url if url.startswith("/") else None


def _relleno(antes: str) -> str:
    """Lo que va en lugar de una parte variable: «1» si ocupa un tramo del camino (después de «/»); si no, nada (es
    parte de la consulta o un agregado al final, como «?desde=…»)."""
    return "1" if antes.endswith("/") else ""


def _camino(url: str) -> str:
    return re.split(r"[?#]", url, maxsplit=1)[0]


def _renglon(texto: str, i: int) -> int:
    return texto.count("\n", 0, i) + 1


def _archivos(carpeta: Path, patron: str) -> list[Path]:
    return sorted(p for p in carpeta.rglob(patron) if p.is_file())


JS_LLAMADAS = re.compile(r"(?<![\w$.])(?:api|imprimir|descargar|verDocumento)\(\s*|"
                         r"(?<![\w$])(?:window\.)?location(?:\.href)?\s*=(?!=)\s*|"
                         r"(?<![\w$])(?:window\.)?location\.(?:assign|replace)\(\s*")


def _enlaces_js(texto: str) -> list[tuple[int, str]]:
    salida = []
    for m in JS_LLAMADAS.finditer(texto):
        url = _direccion(_operandos(texto, m.end(), _CADENA_JS, False), _CADENA_JS, False)
        if url:
            salida.append((_renglon(texto, m.start()), url))
    return salida


def _enlaces_plantilla(texto: str) -> list[tuple[int, str, str]]:
    """(renglon, direccion, clase) de una plantilla: clase 'pagina' (href, action, ir() de la ayuda), 'estatico' o
    'ruta' (lo que pide el JavaScript de la plantilla)."""
    salida = []
    for m in re.finditer(r"""(?<![\w:-])(href|action)=(["'])(/[^"']*)\2""", texto):
        url = m.group(3)
        if "{%" in url:
            continue
        clase = "pagina" if m.group(1) == "href" else "ruta"            # un formulario puede enviar con POST
        salida.append((_renglon(texto, m.start()), re.sub(r"\{\{.*?\}\}", "1", url), clase))
    for m in re.finditer(r"""(?:\s:|x-bind:)href=(["'])(.*?)\1""", texto, re.S):
        expresion = m.group(2)
        url = _direccion(_operandos(expresion, 0, _CADENA_JS, False), _CADENA_JS, False)
        if url:
            salida.append((_renglon(texto, m.start()), url, "pagina"))
    for m in re.finditer(r"""(?<![\w.])ir\(\s*'(/[^']*)'""", texto):
        salida.append((_renglon(texto, m.start()), m.group(1), "pagina"))
    for m in re.finditer(r"""estatico\(\s*'([^']+)'\s*\)""", texto):
        salida.append((_renglon(texto, m.start()), "/static/" + m.group(1), "estatico"))
    for renglon, url in _enlaces_js(texto):
        salida.append((renglon, url, "ruta"))
    return salida


PY_ENLACES = re.compile(r"""["'](?:enlace|url)["']\s*:\s*|(?<![\w.])enlace\s*=(?!=)\s*|RedirectResponse\(\s*""")


def _enlaces_python(texto: str) -> list[tuple[int, str]]:
    salida = []
    for m in PY_ENLACES.finditer(texto):
        url = _direccion(_operandos(texto, m.end(), _CADENA_PY, True), _CADENA_PY, True)
        if url:
            salida.append((_renglon(texto, m.start()), url))
    return salida


def test_la_lectura_de_enlaces():
    """La lectura misma: texto fijo, partes variables, condiciones y lo que no es un camino."""
    js = ("api('/api/caja/' + this.fecha + '/cerrar', { method: 'POST' }); api(`/api/movimientos/${id}/historia`);"
          " api(url); location.href = '/movimientos?' + q; api(x ? '/a' : '/b'); imprimir('/imprimir/caja/' + f);"
          " window.location.replace('/login?vencida=1');")
    assert [u for _, u in _enlaces_js(js)] == ["/api/caja/1/cerrar", "/api/movimientos/1/historia", "/movimientos?",
                                               "/imprimir/caja/1", "/login?vencida=1"]
    py = ('"enlace": f"/caja/{primero[\'fecha\']}", "url": "/cartera" + (f"?cliente={eid}" if eid else ""),\n'
          'enlace = "/movimientos?" + urlencode({"a": 1})\nreturn RedirectResponse("/login?vencida=1" if v else "/login")')
    assert [u for _, u in _enlaces_python(py)] == ["/caja/1", "/cartera", "/movimientos?", "/login?vencida=1"]
    html = ('<a href="/caja/{{ fecha }}">x</a> <a :href="\'/caja/\' + d.fecha">y</a> <a href="#arriba">z</a>'
            '<link href="{{ estatico(\'css/sistema.css\') }}"> {{ ir(\'/cartera\', \'Cartera\') }}')
    assert [(u, c) for _, u, c in _enlaces_plantilla(html)] == [
        ("/caja/1", "pagina"), ("/caja/1", "pagina"), ("/cartera", "pagina"), ("/static/css/sistema.css", "estatico")]


# ---------------------------------------------------------------------------------------------------------------------
# Que existan
# ---------------------------------------------------------------------------------------------------------------------
def _hay_ruta(app, camino: str, solo_get: bool) -> bool:
    alcance = {"type": "http", "path": camino, "method": "GET", "root_path": "", "query_string": b"", "headers": []}
    for r in app.router.routes:
        coincide, _ = r.matches(alcance)
        if coincide == Match.FULL or (not solo_get and coincide == Match.PARTIAL):
            return True
    return False


def _revisar(app, url: str, clase: str) -> str | None:
    """None si lleva a algo; si no, por qué no."""
    camino = _camino(url)
    if camino.startswith("/static/"):
        return None if (ESTATICOS / camino[len("/static/"):]).is_file() else "el archivo no existe"
    if clase == "estatico":
        return "no es de /static"
    if not _hay_ruta(app, camino, solo_get=clase == "pagina"):
        return "no hay una página GET en ese camino" if clase == "pagina" else "no hay ninguna ruta en ese camino"
    return None


def test_los_enlaces_de_las_plantillas_existen(app):
    malos, vistos = [], 0
    for p in _archivos(PLANTILLAS, "*.html"):
        texto = p.read_text(encoding="utf-8")
        for renglon, url, clase in _enlaces_plantilla(texto):
            vistos += 1
            falla = _revisar(app, url, clase)
            if falla:
                malos.append(f"{p.relative_to(APP_DIR).as_posix()}:{renglon} {url}: {falla}")
    assert vistos > 150
    assert not malos, "\n".join(malos)


def test_lo_que_pide_el_javascript_existe(app):
    malos, vistos = [], 0
    for p in _archivos(ESTATICOS / "js", "*.js"):
        texto = p.read_text(encoding="utf-8")         # con los comentarios: sus ejemplos también deben existir
        for renglon, url in _enlaces_js(texto):
            vistos += 1
            falla = _revisar(app, url, "ruta")
            if falla:
                malos.append(f"{p.relative_to(APP_DIR).as_posix()}:{renglon} {url}: {falla}")
    assert vistos > 100
    assert not malos, "\n".join(malos)


def test_los_enlaces_que_arma_el_servidor_existen(app):
    malos, vistos = [], 0
    for p in _archivos(APP_DIR, "*.py"):
        if "migraciones" in p.parts:
            continue
        for renglon, url in _enlaces_python(p.read_text(encoding="utf-8")):
            vistos += 1
            falla = _revisar(app, url, "pagina")
            if falla:
                malos.append(f"{p.relative_to(APP_DIR).as_posix()}:{renglon} {url}: {falla}")
    assert vistos > 40
    assert not malos, "\n".join(malos)


# ---------------------------------------------------------------------------------------------------------------------
# Ayuda
# ---------------------------------------------------------------------------------------------------------------------
def _hay_tema(clave: str) -> bool:
    return (PLANTILLAS / "ayuda" / f"{clave}.html").is_file()


def test_cada_pantalla_del_menu_tiene_su_tema_de_ayuda():
    admin = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}
    claves = [i["clave"] for g in comun.menu_para(admin, "inicio") for i in g["items"]]
    assert "caja" in claves and "configuracion" in claves
    sin_tema = [c for c in claves if c != "ayuda" and not _hay_tema(c)]
    assert not sin_tema, f"Pantallas del menú sin ayuda/<clave>.html: {sin_tema}"


TEMAS_QUE_SE_ABREN = re.compile(r"""(?<![\w.])enlace\(\s*'([^']+)'|abrirAyuda\(\s*'([^']+)'|"""
                                r"""data-tema-ayuda=["']([^"']+)["']""")


def test_los_temas_que_se_abren_existen():
    """enlace('tema') de la ayuda, abrirAyuda('tema') y data-tema-ayuda="tema" con el tema escrito (los que lo toman
    de la pantalla, como abrirAyuda('{{ pagina }}'), los cubre la prueba del menú)."""
    malos, vistos = [], 0
    for p in _archivos(PLANTILLAS, "*.html") + _archivos(ESTATICOS / "js", "*.js"):
        texto = p.read_text(encoding="utf-8")
        for m in TEMAS_QUE_SE_ABREN.finditer(texto):
            tema = next(g for g in m.groups() if g is not None)
            if "{{" in tema:
                continue
            vistos += 1
            if not _hay_tema(tema):
                malos.append(f"{p.relative_to(APP_DIR).as_posix()}:{_renglon(texto, m.start())} {tema}")
    assert vistos > 20
    assert not malos, f"Temas de ayuda que no existen: {malos}"
