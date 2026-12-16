"""Configuración, pantalla: una página por sección con navegación vertical agrupada (CF1), el cajero solo «Mi
contraseña» (CF6), Copias e Historial con su JavaScript y las reglas de la base (sin style=, sin pestañas nuevas, sin
internet) en las plantillas, el JavaScript y el CSS de Configuración."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.config import APP_DIR

SECCIONES = ["negocio", "avisos", "cuentas", "categorias", "gastos-fijos", "usuarios", "mi-clave", "escaner",
             "copias", "historial"]
PLANTILLAS = ["configuracion.html", "config/_negocio.html", "config/_avisos.html", "config/_cuentas.html",
              "config/_categorias.html", "config/_usuarios.html", "config/_gastos_fijos.html", "config/_escaner.html",
              "config/_mi_clave.html"]


def _navegacion(ctx) -> list[tuple[str, list[str]]]:
    return [(g["grupo"], [i["clave"] for i in g["items"]]) for g in ctx["grupos"]]


def test_cada_seccion_es_una_pagina(admin):
    r = admin.get("/configuracion", follow_redirects=False)
    assert r.status_code == 200 and r.template.name == "configuracion.html"
    assert r.context["pagina"] == "configuracion" and r.context["titulo"] == "Configuración"
    assert r.context["seccion"] == "negocio"
    for clave in SECCIONES:
        r = admin.get(f"/configuracion/{clave}", follow_redirects=False)
        assert r.status_code == 200, clave
        assert r.context["seccion"] == clave and r.context["pagina"] == "configuracion"
        assert f'href="/configuracion/{clave}" aria-current="page"' in r.text, clave
    assert admin.get("/configuracion/no-existe", follow_redirects=False).status_code == 404


def test_navegacion_agrupada(admin):
    ctx = admin.get("/configuracion/negocio").context
    assert _navegacion(ctx) == [
        ("El negocio", ["negocio", "avisos", "cuentas", "categorias", "gastos-fijos"]),
        ("Personas", ["usuarios", "mi-clave"]),
        ("Equipo y datos", ["escaner", "copias", "historial"]),
    ]
    assert all(i["url"] == f"/configuracion/{i['clave']}" for g in ctx["grupos"] for i in g["items"])


def test_el_instalador_nombra_las_secciones_como_la_pantalla():
    """docs/INSTALADOR.md decía «Configuración > Usuarios»: la sección se llama «Usuarios y permisos». Cada
    «Configuración › X» del documento es una sección que existe, con el nombre que lleva en la navegación."""
    from app.web.admin import SECCIONES as DE_LA_PANTALLA
    titulos = {s["titulo"] for s in DE_LA_PANTALLA}
    texto = re.sub(r"\s+", " ", (APP_DIR.parent / "docs" / "INSTALADOR.md").read_text(encoding="utf-8"))
    nombradas = re.findall(r"Configuración › ([^,.;)]+)", texto)
    assert "Usuarios y permisos" in nombradas and "Usuarios y permisos" in titulos
    for nombre in nombradas:
        assert nombre.strip() in titulos, nombre
    assert "Configuración > Usuarios" not in texto


def test_el_cajero_solo_ve_mi_contrasena(cajero):
    r = cajero.get("/configuracion", follow_redirects=False)
    assert r.status_code == 200 and r.context["seccion"] == "mi-clave"
    assert _navegacion(r.context) == []                     # sin navegación: no hay a dónde más ir
    for clave in SECCIONES:
        if clave == "mi-clave":
            continue
        r = cajero.get(f"/configuracion/{clave}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/configuracion/mi-clave", clave
    assert cajero.get("/configuracion/mi-clave").status_code == 200


def test_copias_e_historial_traen_su_javascript(admin):
    """Copias e Historial (área Copias) cargan cada una su JavaScript, y solo el suyo."""
    r = admin.get("/configuracion/copias")
    assert r.status_code == 200
    assert "js/config_copias.js" in r.text and "js/config_historial.js" not in r.text
    r = admin.get("/configuracion/historial")
    assert r.status_code == 200
    assert "js/config_historial.js" in r.text and "js/config_copias.js" not in r.text


def _botones_ayuda(html: str) -> list[str]:
    return re.findall(r'<a class="btn btn-texto btn-icono btn-ayuda"[^>]*>', html, re.S)


def test_la_ayuda_de_copias_abre_su_propio_tema(admin, cajero):
    """PE-43 (pedido de Copias): el «?» de Configuración › Copias de seguridad abría el tema general de Configuración
    y había que dar un clic más para llegar a «Copias de seguridad y cómo recuperar». En Copias el enlace, el clic y
    data-tema-ayuda (lo lee F1) llevan a ese tema; las demás secciones siguen con el de Configuración."""
    assert (APP_DIR / "templates" / "ayuda" / "copias.html").is_file()
    botones = _botones_ayuda(admin.get("/configuracion/copias").text)
    assert len(botones) == 1
    assert 'href="/ayuda#copias"' in botones[0] and 'data-tema-ayuda="copias"' in botones[0]
    assert "abrirAyuda('copias')" in botones[0] and "configuracion" not in botones[0]
    for clave in [s for s in SECCIONES if s != "copias"]:
        botones = _botones_ayuda(admin.get(f"/configuracion/{clave}").text)
        assert len(botones) == 1, clave
        assert 'href="/ayuda#configuracion"' in botones[0] and 'data-tema-ayuda="configuracion"' in botones[0], clave
        assert "abrirAyuda('configuracion')" in botones[0], clave
    botones = _botones_ayuda(cajero.get("/configuracion").text)
    assert len(botones) == 1 and 'data-tema-ayuda="configuracion"' in botones[0]


def test_los_datos_de_la_seccion_van_en_la_pagina(admin):
    """Sin esperar a la red: los datos de la sección llegan con la página (y se recargan después con la API)."""
    r = admin.get("/configuracion/negocio")
    m = re.search(r'<script type="application/json" id="datos-config">(.*?)</script>', r.text, re.S)
    assert m and '"nombre_negocio"' in m.group(1)
    r = admin.get("/configuracion/categorias")
    assert '"reglas"' in re.search(r'id="datos-config">(.*?)</script>', r.text, re.S).group(1)


# ---------------------------------------------------------------------------------------------------------------------
# Reglas de la base para los archivos de Configuración
# ---------------------------------------------------------------------------------------------------------------------
def _archivos_js() -> list[Path]:
    carpeta = APP_DIR / "static" / "js"
    return [carpeta / "configuracion.js"] + sorted(p for p in carpeta.glob("config_*.js")
                                                   if p.name not in ("config_copias.js", "config_historial.js"))


@pytest.mark.parametrize("nombre", PLANTILLAS)
def test_plantillas_sin_estilos_sueltos_ni_internet(nombre):
    texto = (APP_DIR / "templates" / nombre).read_text(encoding="utf-8")
    assert not re.search(r"\sstyle\s*=", texto), nombre
    assert "_blank" not in texto and "window.open" not in texto, nombre
    assert not re.search(r"https?://", texto), nombre
    assert not re.search(r"<script(?![^>]*\bsrc=)(?![^>]*application/json)", texto), nombre   # nada de código suelto


def test_javascript_sin_lo_que_la_base_prohibe():
    for archivo in _archivos_js():
        texto = archivo.read_text(encoding="utf-8")
        for prohibido in (r"(?<![\w.])confirm\(", r"(?<![\w.])alert\(", r"(?<![\w.])prompt\(", r"window\.open",
                          r"\.innerHTML", r"toISOString", r"(?<![\w.])fetch\(", r"_blank", r"https?://"):
            assert not re.search(prohibido, texto), f"{archivo.name}: {prohibido}"


def test_css_sin_colores_sueltos():
    texto = (APP_DIR / "static" / "css" / "paginas" / "configuracion.css").read_text(encoding="utf-8")
    sin_comentarios = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", sin_comentarios)
    assert "http" not in sin_comentarios


def test_la_pistola_no_escribe_ni_guarda_en_los_campos_de_configuracion():
    """Una lectura de la pistola (dígitos muy rápidos y Enter) con el cursor en «Nombre del negocio» cambiaba el nombre
    por la guía y el Enter lo guardaba (la barra de arriba y el Historial lo mostraban); en Escáner mandaba la guía como
    carpeta. Configuración escucha la pistola en modo documento: el campo vuelve a su texto, el Enter no guarda y la guía
    va al buscador. Solo el campo de prueba de la pistola recibe la lectura (data-acepta-lectura)."""
    js = (APP_DIR / "static" / "js" / "configuracion.js").read_text(encoding="utf-8")
    sin_comentarios = re.sub(r"/\*.*?\*/|//[^\n]*", "", js, flags=re.S)
    assert re.search(r"LectorCodigo\.escuchar\(.*?\{\s*modo:\s*'documento'\s*\}\)", sin_comentarios, re.S)
    escaner = (APP_DIR / "templates" / "config" / "_escaner.html").read_text(encoding="utf-8")
    prueba = re.search(r'<input[^>]*id="cfg-pistola"[^>]*>', escaner, re.S)
    assert prueba and "data-acepta-lectura" in prueba.group(0)


def test_lo_absoluto_queda_dentro_del_desplazamiento_de_la_pagina():
    """La casilla escondida de un interruptor es absoluta (sistema.css) y en Configuración no tiene padre posicionado:
    sin .pagina posicionada se medía contra el documento y en Avisos a 1366 × 697 lo alargaba 191 px; un Tab o un clic
    desplazaba la pantalla entera (menú lateral incluido) y dejaba una franja vacía abajo. La base lo resuelve para todas
    las páginas (PE-1, sistema.css); configuracion.css ya no lo repite."""
    for hoja in ("sistema.css", "paginas/configuracion.css"):
        texto = (APP_DIR / "static" / "css" / hoja).read_text(encoding="utf-8")
        sin_comentarios = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
        posicionada = re.search(r"(?m)^\.pagina\s*\{[^}]*\bposition:\s*relative\b", sin_comentarios)
        assert bool(posicionada) == (hoja == "sistema.css"), hoja
