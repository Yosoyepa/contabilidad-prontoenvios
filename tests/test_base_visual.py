"""Base visual (docs/INTERFAZ.md): íconos, reglas de todas las plantillas (sin style="", sin ventanas nuevas, sin
internet) y las páginas que tienen que verse: base, Entrar, primer uso, error, ayuda (página y panel), muestra y
documento."""
from __future__ import annotations

import re

import jinja2
import pytest
from fastapi.testclient import TestClient

from app.config import APP_DIR
from app.web import comun

PLANTILLAS = APP_DIR / "templates"
CSS = APP_DIR / "static" / "css" / "sistema.css"
HTML = {"Accept": "text/html,application/xhtml+xml"}

# Todas las plantillas del programa (la base y cada pantalla) siguen las mismas reglas: al agregar una, queda revisada.
TODAS = sorted(p.relative_to(PLANTILLAS).as_posix() for p in PLANTILLAS.rglob("*.html"))

SECCIONES_DE_LA_MUESTRA = ["m-colores", "m-iconos", "m-botones", "m-campos", "m-estados", "m-cifras", "m-tabla",
                           "m-avisos", "m-vacio", "m-flotantes", "m-dialogos", "m-calendario", "m-disposiciones"]


def _sin_comentarios(texto: str) -> str:
    """Quita los comentarios de Jinja y de HTML (ahí se puede nombrar lo prohibido para explicarlo)."""
    texto = re.sub(r"\{#.*?#\}", "", texto, flags=re.S)
    return re.sub(r"<!--.*?-->", "", texto, flags=re.S)


def _leer(nombre: str) -> str:
    return _sin_comentarios((PLANTILLAS / nombre).read_text(encoding="utf-8"))


def _iconos() -> tuple[set[str], dict[str, str]]:
    modulo = comun.templates.env.get_template("_iconos.html").module
    return set(modulo.ICONOS), dict(modulo.OTROS_NOMBRES)


@pytest.fixture
def plantillas(tmp_path, monkeypatch):
    """Carpeta de plantillas de prueba que se busca ANTES que app/templates (las reales siguen disponibles)."""
    carpeta = tmp_path / "plantillas"
    carpeta.mkdir()
    cargador = jinja2.ChoiceLoader([jinja2.FileSystemLoader(str(carpeta)), comun.templates.env.loader])
    monkeypatch.setattr(comun.templates.env, "loader", cargador)
    return carpeta


# ---------------------------------------------------------------- íconos
USO_DE_ICONO = re.compile(r"""(?:\bicono\(\s*|\bboton_icono\(\s*|\bico\s*=\s*|['"]ico['"]\s*:\s*)(['"])([^'"]+)\1""")


def test_todo_icono_usado_existe():
    nombres, otros = _iconos()
    validos = nombres | set(otros)
    faltan = []
    for ruta in sorted(PLANTILLAS.rglob("*.html")):
        texto = _sin_comentarios(ruta.read_text(encoding="utf-8"))
        faltan += [f"{ruta.relative_to(PLANTILLAS)}: {m.group(2)}" for m in USO_DE_ICONO.finditer(texto)
                   if m.group(2) not in validos]
    assert not faltan, f"Íconos que no existen en _iconos.html: {faltan}"
    assert {o.icono for o in comun.OPCIONES.values()} <= validos      # los del menú
    assert set(otros.values()) <= nombres                              # cada nombre anterior lleva a uno que existe


def test_cada_icono_se_dibuja_con_el_mismo_trazo():
    env = comun.templates.env
    plantilla = env.from_string('{% from "_iconos.html" import icono %}{{ icono(n) }}')
    nombres, otros = _iconos()
    for n in sorted(nombres | set(otros)):
        svg = plantilla.render(n=n)
        assert svg.startswith('<svg class="ico"') and 'viewBox="0 0 20 20"' in svg, n
        assert 'aria-hidden="true"' in svg and 'focusable="false"' in svg, n
        assert re.search(r"<(path|rect|circle|line|polyline|ellipse)\b", svg), n
        assert "fill=" not in svg and "stroke=" not in svg, n           # el color y el trazo los pone sistema.css
    assert not re.search(r"<(path|rect|circle)", plantilla.render(n="no-existe"))   # un cuadro vacío, sin error
    con_nombre = env.from_string(
        '{% from "_iconos.html" import icono %}{{ icono("cerrar", "ico-16", etiqueta="Cerrar") }}').render()
    assert 'class="ico ico-16"' in con_nombre and 'role="img" aria-label="Cerrar"' in con_nombre
    assert "aria-hidden" not in con_nombre


def test_revisa_todas_las_plantillas():
    assert len(TODAS) > 60 and {"base.html", "caja.html", "_dialogos.html", "config/_copias.html"} <= set(TODAS)


def test_no_quedan_caracteres_como_iconos():
    for nombre in TODAS:
        texto = _leer(nombre)
        for prohibido in ("◀", "▶", "☰", "▲", "▼", "&times;", "×"):
            assert prohibido not in texto, (nombre, prohibido)


# ---------------------------------------------------------------- reglas de las plantillas
@pytest.mark.parametrize("nombre", TODAS)
def test_sin_estilos_en_linea(nombre):
    texto = _leer(nombre)
    assert not re.search(r"[\s:]style\s*=", texto), f"{nombre} tiene style= (pida la clase en sistema.css)"
    assert "<style" not in texto


@pytest.mark.parametrize("nombre", TODAS)
def test_no_abre_ventanas_ni_pestanas(nombre):
    texto = _leer(nombre)
    assert "_blank" not in texto and "window.open" not in texto, nombre


@pytest.mark.parametrize("nombre", TODAS)
def test_estaticos_con_estatico_y_nada_de_internet(nombre):
    texto = _leer(nombre)
    assert not re.search(r"""(?:src|href)=["']/static/""", texto), nombre      # siempre estatico('ruta')
    assert not re.search(r"""(?:src|href)=["']https?://""", texto), nombre


def test_sistema_css_sin_internet_ni_pesos_falsos():
    css = CSS.read_text(encoding="utf-8")
    assert "@import" not in css
    assert not re.search(r"url\(\s*['\"]?https?:", css)
    assert not re.search(r"font-weight:\s*[5-6]00", css)                       # solo 400 y 700


# ---------------------------------------------------------------- base.html
def test_base_estructura_y_orden_de_carga(admin):
    r = admin.get("/ayuda")
    assert r.status_code == 200
    h = r.text
    for pieza in ('class="saltar" href="#contenido"', '<nav class="lateral-nav" aria-label="Menú principal">',
                  'aria-current="page"', "data-pendientes", '<form id="form-salir" method="post" action="/salir">',
                  "<h1>Ayuda</h1>", 'id="contenido"', 'x-data="menuDesplegable"', "abrirMiClave",
                  "abrirCambiarPersona"):
        assert pieza in h, pieza
    orden = [h.index(x) for x in ("css/sistema.css", "js/app.js", "js/modales.js", "vendor/alpine.min.js")]
    assert orden == sorted(orden)
    assert re.search(r'<script defer src="[^"]*vendor/alpine\.min\.js', h)
    assert re.search(r'<script src="[^"]*js/app\.js', h)                         # sin defer
    # tres grupos del menú, cada uno con su nombre
    assert len(re.findall(r'<p class="lateral-grupo" id="menu-grupo-\d"', h)) == 3
    # sin restos de la plantilla anterior (menú en tuplas, hoy_largo)
    assert "for clave, ruta, titulo, icono in menu" not in (PLANTILLAS / "base.html").read_text(encoding="utf-8")
    assert "hoy_largo" not in (PLANTILLAS / "base.html").read_text(encoding="utf-8")


def test_titulo_de_las_pantallas_viejas_y_nuevas(admin, plantillas):
    """El bloque encabezado es el texto del <h1> (las pantallas viejas escriben ahí el texto suelto)."""
    (plantillas / "muestra.html").write_text(
        '{% extends "base.html" %}{% block encabezado %}Caja del día{% endblock %}'
        '{% block encabezado_nota %}<span class="nota">martes 26 de agosto de 2025</span>{% endblock %}'
        '{% block contenido %}<p>cuerpo</p>{% endblock %}', encoding="utf-8")
    h = admin.get("/muestra").text
    assert '<h1>Caja del día</h1><span class="nota">martes 26 de agosto de 2025</span>' in h
    assert "<p>cuerpo</p>" in h


# ---------------------------------------------------------------- ingreso, primer uso y error
def test_ingreso(app, admin):
    # desde este computador (127.0.0.1): solo aquí ofrece restablecer la contraseña (en una caja, test_sesion.py)
    r = TestClient(app, client=("127.0.0.1", 50123)).get("/login")
    assert r.status_code == 200 and r.template.name == "login.html"
    h = r.text
    assert 'action="/login"' in h and 'name="usuario"' in h and 'name="clave"' in h and 'name="volver"' not in h
    assert "¿Olvidó su contraseña?" in h and "/api/sesion/restablecer/iniciar" in h
    assert "img/marca/" in h and 'class="ingreso-cabeza"' in h
    assert "{{ usuario or '' }}" not in (PLANTILLAS / "login.html").read_text(encoding="utf-8")
    # a dónde vuelve después de entrar (el servidor lo revisa con destino_seguro) y la sesión que venció
    h = TestClient(app).get("/login?volver=/cartera&vencida=1").text
    assert '<input type="hidden" name="volver" value="/cartera">' in h and "Su sesión terminó" in h


def test_ingreso_con_error_conserva_lo_escrito(app, admin):
    r = TestClient(app).post("/login", data={"usuario": "admin", "clave": "equivocada"})
    assert r.status_code == 401
    assert 'class="aviso aviso-error"' in r.text and 'value="admin"' in r.text


def test_primer_uso_paso_1(app):
    r = TestClient(app).get("/primer-uso")
    assert r.status_code == 200 and r.template.name == "primer_uso.html"
    h = r.text
    assert 'action="/primer-uso"' in h
    for campo in ("nombre", "usuario", "clave", "clave2"):
        assert f'name="{campo}"' in h, campo
    assert 'class="ingreso-pasos"' in h and h.count("<li") >= 3


def test_primer_uso_crea_la_cuenta_con_los_campos_del_paso_1(app):
    c = TestClient(app)
    r = c.post("/primer-uso", data={"nombre": "Administradora", "usuario": "admin", "clave": "una-clave-larga",
                                    "clave2": "una-clave-larga"}, follow_redirects=False)
    assert r.status_code == 303


def test_error_404_con_sesion_dentro_del_programa(admin):
    r = admin.get("/esta-pagina-no-existe", headers=HTML)
    assert r.status_code == 404
    assert 'class="lateral"' in r.text and "fallo fallo-neutro" in r.text and "Código 404" in r.text


def test_error_404_sin_sesion_como_pagina_suelta(app, admin):
    r = TestClient(app).get("/esta-pagina-no-existe", headers=HTML)
    assert r.status_code == 404
    assert 'class="ingreso-cabeza"' in r.text and 'class="lateral"' not in r.text and "Código 404" in r.text


# ---------------------------------------------------------------- ayuda
@pytest.mark.parametrize("ruta", ["/ayuda?panel=1", "/ayuda/caja?panel=1", "/ayuda/no-existe?panel=1"])
def test_ayuda_en_panel_es_un_documento_completo(admin, ruta):
    h = admin.get(ruta).text
    assert h.lstrip().startswith("<!DOCTYPE html>"), ruta
    assert "css/sistema.css" in h and 'class="en-panel"' in h, ruta
    assert 'class="lateral"' not in h and "js/app.js" not in h, ruta


def test_ayuda_en_panel_muestra_primero_el_tema_pedido(admin):
    h = admin.get("/ayuda/caja?panel=1").text
    caja = re.search(r'<article class="ayuda-tema texto-ayuda" id="caja"[^>]*>', h).group(0)
    inicio = re.search(r'<article class="ayuda-tema texto-ayuda" id="inicio"[^>]*>', h).group(0)
    assert "hidden" not in caja and "hidden" in inicio
    assert 'href="/ayuda/inicio?panel=1"' in h                  # «Otros temas», sin salir del panel


def test_ayuda_respeta_lo_que_puede_ver_el_cajero(cajero, permisos):
    permisos(informes=False)
    h = cajero.get("/ayuda").text
    assert 'id="caja"' in h and 'id="informes"' not in h and 'id="importar"' not in h


def test_tema_propio_en_la_pagina_y_en_el_panel(admin, plantillas):
    (plantillas / "ayuda").mkdir()
    (plantillas / "ayuda" / "caja.html").write_text(
        '{% extends "ayuda.html" %}{% block tema %}<p>Texto largo de la caja.</p>{% endblock %}', encoding="utf-8")
    pagina = admin.get("/ayuda/caja").text
    assert 'class="lateral"' in pagina and pagina.count("Texto largo de la caja.") == 1
    panel = admin.get("/ayuda/caja?panel=1").text
    assert panel.lstrip().startswith("<!DOCTYPE html>") and 'class="lateral"' not in panel
    assert "css/sistema.css" in panel and panel.count("Texto largo de la caja.") == 1
    # un tema que no es de una pantalla: con su propio título, primero
    (plantillas / "ayuda" / "copias.html").write_text(
        '{% extends "ayuda.html" %}{% block tema_titulo %}Copias de seguridad{% endblock %}'
        '{% block tema %}<p>Cómo sacar una copia.</p>{% endblock %}', encoding="utf-8")
    h = admin.get("/ayuda/copias?panel=1").text
    assert "<h2>Copias de seguridad</h2>" in h and "Cómo sacar una copia." in h
    assert h.index("Copias de seguridad") < h.index('id="buscar"')


# ---------------------------------------------------------------- muestra y documento
def test_muestra_con_todas_sus_secciones(admin):
    r = admin.get("/muestra")
    assert r.status_code == 200 and r.template.name == "muestra.html"
    for seccion in SECCIONES_DE_LA_MUESTRA:
        assert f'id="{seccion}"' in r.text, seccion


def test_documento_de_muestra_en_carta_y_media_carta(admin):
    carta = admin.get("/imprimir/muestra")
    assert carta.status_code == 200
    assert 'class="doc-mesa"' in carta.text and "data-imprimir" in carta.text
    assert "<thead>" in carta.text and "<tfoot>" in carta.text and 'class="doc-firmas"' in carta.text
    media = admin.get("/imprimir/muestra?tamano=media-carta")
    assert 'class="doc-mesa doc-media-carta"' in media.text


def test_documento_vuelve_solo_a_rutas_del_programa(admin):
    h = admin.get("/imprimir/muestra", params={"volver": "/caja?dia=2026-03-10"}).text
    assert 'href="/caja?dia=2026-03-10"' in h
    for malo in ("//malo.example", "https://malo.example", "/\\malo.example", "javascript:alert(1)"):
        h = admin.get("/imprimir/muestra", params={"volver": malo}).text
        barra = h.split('class="doc-barra"', 1)[1].split("</div>", 1)[0]
        assert "malo" not in barra and "javascript" not in barra, malo
        assert "history.back()" in barra, malo


# ---------------------------------------------------------------- macros
def test_dinero_con_el_formato_de_la_oficina():
    plantilla = comun.templates.env.from_string('{% from "_componentes.html" import dinero %}{{ dinero(v, total=t) }}')
    assert plantilla.render(v=1234567, t=False) == '<span class="din"><i>$</i>1.234.567</span>'
    assert plantilla.render(v=-19000, t=False) == '<span class="din"><i>−&nbsp;$</i>19.000</span>'
    assert "din-cero" in plantilla.render(v=0, t=False)
    assert "din-total" in plantilla.render(v=5, t=True)
    assert "—" in plantilla.render(v=None, t=False)


def test_boton_con_atajo_escrito_y_una_sola_clase_por_tipo():
    plantilla = comun.templates.env.from_string(
        '{% from "_componentes.html" import boton %}{{ boton("Imprimir", "principal", ico="imprimir", atajo="Ctrl+P") }}')
    h = plantilla.render()
    assert 'class="btn btn-primario"' in h and '<span class="tecla">Ctrl+P</span>' in h
    assert 'aria-keyshortcuts="Control+P"' in h and 'type="button"' in h


def test_campo_con_error_unido_al_campo():
    plantilla = comun.templates.env.from_string(
        '{% from "_componentes.html" import campo %}{{ campo("guia", "Guía", "123", error="Tiene 13 cifras.") }}')
    h = plantilla.render()
    assert '<label for="guia">Guía</label>' in h
    assert 'aria-describedby="guia-error"' in h and 'aria-invalid="true"' in h and 'id="guia-error"' in h
