"""Pedidos de otras áreas a la base visual (PE-1 a PE-12 de la revisión de integración).

PE-8   fallo() dice la frase del error de la carga (carga.error) y, si no la hay, el texto fijo.
PE-9   el correo, el responsable y el pie de los documentos (Configuración › Datos del negocio) salen en lo impreso.
PE-10  el pie del documento dice también el periodo (subtitulo).
PE-11  «Mi contraseña» del menú de la persona va directo a /configuracion/mi-clave.
PE-12  el pie de la barra lateral se pone al día con el evento copias-cambiadas, también desde «Sin copia».
PE-1 a PE-7 son reglas de sistema.css: se comprobaron en Edge (capturas antes y después); aquí, que sigan en la hoja.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

import jinja2
import pytest

from app.config import APP_DIR
from app.web import comun

CSS = (APP_DIR / "static" / "css" / "sistema.css").read_text(encoding="utf-8")
FIJO = "El programa no respondió. Sus datos no se perdieron."


def _regla(selector: str) -> str:
    """Cuerpo de la primera regla de sistema.css con ese selector exacto."""
    m = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    assert m, f"falta la regla {selector}"
    return m.group(1)


class _Etiquetas(HTMLParser):
    def __init__(self, etiqueta: str):
        super().__init__()
        self.etiqueta, self.atributos = etiqueta, []

    def handle_starttag(self, tag, attrs):
        if tag == self.etiqueta:
            self.atributos.append(dict(attrs))


def _atributos(h: str, etiqueta: str) -> list[dict]:
    """Atributos (ya decodificados, como los lee el navegador) de cada <etiqueta> de h."""
    p = _Etiquetas(etiqueta)
    p.feed(h)
    return p.atributos


@pytest.fixture
def plantillas(tmp_path, monkeypatch):
    """Carpeta de plantillas de prueba que se busca ANTES que app/templates (las reales siguen disponibles)."""
    carpeta = tmp_path / "plantillas"
    carpeta.mkdir()
    cargador = jinja2.ChoiceLoader([jinja2.FileSystemLoader(str(carpeta)), comun.templates.env.loader])
    monkeypatch.setattr(comun.templates.env, "loader", cargador)
    return carpeta


# ---------------------------------------------------------------- PE-1 a PE-7: sistema.css
def test_lo_absoluto_de_la_pagina_se_mide_contra_la_pagina():
    """PE-1: .pagina posicionada, sin z-index (no crea capa: los menús y los avisos siguen encima)."""
    regla = _regla(".pagina")
    assert "position: relative" in regla and "z-index" not in regla


def test_con_un_cuadro_abierto_los_avisos_suben():
    """PE-2: con un velo abierto (sin hidden) los avisos van arriba; los velos de la muestra no cuentan."""
    regla = _regla("body:has(.velo:not([hidden]):not(.muestra-velo)) .toasts")
    assert "top:" in regla and "bottom: auto" in regla


def test_reglas_pedidas_por_las_pantallas():
    assert "min-width: 0" in _regla(".superior-datos")                                         # PE-3
    assert "line-height: 1;" in _regla(".campo-rotulo .opcional, .campo > label .opcional")     # PE-4
    assert "font-size: var(--t-16)" in _regla(".franja-compacta > .franja-final dd:not(.franja-nota)")  # PE-5
    assert not re.search(r"(?m)^\.franja-compacta > \.franja-final dd\s*\{", CSS)
    assert "overflow-wrap: anywhere" in _regla(".ruta")                                         # PE-6
    assert "grid-column-end: span 2" in _regla(".formulario .doble")                            # PE-7


# ---------------------------------------------------------------- PE-8: fallo() con la frase del error
def _fallo(llamada: str) -> str:
    return comun.templates.env.from_string('{% from "_componentes.html" import fallo %}' + llamada).render()


def test_fallo_dice_la_frase_del_error_de_la_carga():
    h = _fallo('{{ fallo("No se pudo cargar la caja") }}')
    (p,) = _atributos(h, "p")
    e = "$data.carga && $data.carga.error"
    assert p["x-text"] == f"typeof ({e}) === 'string' && ({e}) ? ({e}) : $el.dataset.texto"
    assert p["data-texto"] == FIJO
    assert f">{FIJO}</p>" in h                     # sin JavaScript (o antes de que arranque Alpine), el texto fijo
    assert "Reintentar" in h and 'role="alert"' in h


def test_fallo_con_la_carga_de_otro_nombre_o_sin_carga():
    h = _fallo('{{ fallo("No se pudieron cargar los cuadres", error="$data.cargaDif && $data.cargaDif.error") }}')
    (p,) = _atributos(h, "p")
    assert "$data.cargaDif.error" in p["x-text"] and "$data.carga " not in p["x-text"]
    # Sin expresión (una muestra fija, fuera de Alpine): el párrafo de siempre
    h = _fallo('{{ fallo("No se pudo cargar la cartera", "Tardó demasiado en responder.", error=None) }}')
    (p,) = _atributos(h, "p")
    assert p == {} and "<p>Tardó demasiado en responder.</p>" in h


def test_fallo_escapa_el_texto():
    h = _fallo('{{ fallo("T", \'Dijo "no" & <b>listo</b>\') }}')
    (p,) = _atributos(h, "p")
    assert p["data-texto"] == 'Dijo "no" & <b>listo</b>' and "<b>listo</b>" not in h


# ---------------------------------------------------------------- PE-9 y PE-10: lo impreso
def _negocio(h: str) -> str:
    return h.split('<div class="doc-negocio">', 1)[1].split("</div>", 1)[0]


def _pie(h: str) -> str:
    return h.split('<footer class="doc-pie">', 1)[1].split("</footer>", 1)[0]


def test_lo_impreso_trae_el_correo_el_responsable_y_el_pie(admin):
    r = admin.put("/api/config", json={"telefono": "602 7300000", "ciudad": "Pasto", "correo": "oficina@ejemplo.com",
                                        "responsable": "Nombre de prueba", "pie_documentos": "Gracias por su confianza."})
    assert r.status_code == 200, r.text
    for tamano in ("carta", "media-carta"):
        h = admin.get("/imprimir/muestra", params={"tamano": tamano}).text
        negocio = _negocio(h)
        assert negocio.index("<span>Tel. 602 7300000 · Pasto</span>") < negocio.index("<span>oficina@ejemplo.com</span>")
        m = re.search(r'<p class="doc-pie-negocio">(.*?)</p>\s*<footer class="doc-pie">', h, re.S)
        assert m, tamano
        assert m.group(1) == "<span>Responsable: Nombre de prueba</span><span>Gracias por su confianza.</span>"


def test_sin_esos_datos_no_quedan_renglones_vacios(admin):
    h = admin.get("/imprimir/muestra").text
    assert "doc-pie-negocio" not in h and "<span></span>" not in _negocio(h)
    assert admin.put("/api/config", json={"responsable": "Nombre de prueba"}).status_code == 200
    h = admin.get("/imprimir/muestra").text
    assert re.search(r'<p class="doc-pie-negocio"><span>Responsable: Nombre de prueba</span></p>', h)
    assert "@" not in _negocio(h)


def test_el_pie_del_documento_dice_el_periodo(admin):
    pie = _pie(admin.get("/imprimir/muestra").text)
    assert "<b>Prontoenvíos Pasto</b> · Documento de muestra · Del 1 al 31 de mayo de 2025" in pie


def test_en_media_carta_el_periodo_no_cabe_en_el_pie(admin):
    """«Prontoenvíos Pasto · Documento de muestra · Del 1 al 31…» no cabe en un renglón de 5,5 pulgadas."""
    pie = _pie(admin.get("/imprimir/muestra", params={"tamano": "media-carta"}).text)
    assert "<b>Prontoenvíos Pasto</b> · Documento de muestra</span>" in pie


def test_con_un_subtitulo_largo_el_pie_lleva_solo_el_titulo(admin, plantillas):
    """Como el de la hoja de la caja (quién cerró y a qué hora): el pie queda como antes, en un renglón."""
    (plantillas / "imprimir_muestra.html").write_text(
        "{%- set titulo = 'Cierre de caja · 6 dic 2026' -%}"
        "{%- set subtitulo = 'Domingo 6 de diciembre de 2026 · cerrada el 6 dic 2026, 6:05 p. m. por Nombre de prueba' -%}"
        '{%- extends "_documento.html" -%}{% block contenido %}<p>cuerpo</p>{% endblock %}', encoding="utf-8")
    pie = _pie(admin.get("/imprimir/muestra").text)
    assert "<b>Prontoenvíos Pasto</b> · Cierre de caja · 6 dic 2026</span>" in pie


def test_el_documento_puede_poner_su_propio_pie(admin, plantillas):
    """Un documento cuyo subtítulo es largo o repite el título pone el texto del pie con {% set pie_titulo = … %}."""
    (plantillas / "imprimir_muestra.html").write_text(
        "{%- set titulo = 'Cierre de caja · 6 dic 2026' -%}"
        "{%- set subtitulo = 'Domingo 6 de diciembre de 2026 · cerrada el 6 dic 2026, 6:05 p. m.' -%}"
        "{%- set pie_titulo = 'Cierre de caja del domingo 6 de diciembre' -%}"
        '{%- extends "_documento.html" -%}{% block contenido %}<p>cuerpo</p>{% endblock %}', encoding="utf-8")
    pie = _pie(admin.get("/imprimir/muestra").text)
    assert "<b>Prontoenvíos Pasto</b> · Cierre de caja del domingo 6 de diciembre</span>" in pie
    assert "cerrada el" not in pie and "6 dic 2026" not in pie


# ---------------------------------------------------------------- PE-11: «Mi contraseña»
def test_mi_contrasena_va_directo_a_su_seccion(admin, cajero):
    h = admin.get("/ayuda").text
    menu = h.split('id="menu-usuario"', 1)[1].split("</form>", 1)[0]
    assert 'href="/configuracion/mi-clave"' in menu and "/configuracion#clave" not in h
    assert cajero.get("/configuracion/mi-clave").status_code == 200


# ---------------------------------------------------------------- PE-12: el pie de la barra lateral
def _pie_lateral(h: str) -> str:
    return h.split('<div class="lateral-pie"', 1)[1].split("</aside>", 1)[0]


def _icono(nombre: str) -> str:
    return comun.templates.env.from_string('{% from "_iconos.html" import icono %}{{ icono(n) }}').render(n=nombre)


def _copias(app, *momentos):
    import os

    carpeta = app.state.settings.respaldos_dir
    for p in carpeta.glob("contabilidad_*.db"):
        p.unlink()
    for i, momento in enumerate(momentos):
        p = carpeta / f"contabilidad_prueba{i}_manual.db"
        p.write_bytes(b"")
        os.utime(p, (momento.timestamp(), momento.timestamp()))
    os.utime(carpeta, None)              # como al crear o borrar una copia: la carpeta cambia


def _al_dia_con_el_evento(pie: str) -> None:
    """La parte que pinta Alpine al llegar copias-cambiadas: oculta hasta entonces, al día, con la hora nueva."""
    (div,) = [a for a in _atributos('<div class="lateral-pie"' + pie, "div") if "x-data" in a]
    assert "@copias-cambiadas.window" in div
    nueva = re.search(r'<strong x-show="nueva" x-cloak>(.*?)</strong>', pie, re.S)
    assert nueva and nueva.group(1) == _icono("bien") + "Copia de seguridad"
    (t,) = [a for a in _atributos(pie, "time") if ":datetime" in a]
    assert "fecha_hora" in t[":datetime"] and "toUpperCase()" in t["x-text"] and "cuando" in t["x-text"]


def test_el_pie_de_la_barra_se_pone_al_dia_desde_sin_copia(app, admin):
    _copias(app)
    pie = _pie_lateral(admin.get("/ayuda").text)
    assert re.search(r'<strong class="es-alerta" x-show="!nueva">' + re.escape(_icono("alerta"))
                     + r"Sin copia de seguridad</strong>", pie)
    _al_dia_con_el_evento(pie)


def test_el_pie_de_la_barra_se_pone_al_dia_desde_la_alerta_y_desde_al_dia(app, admin):
    from datetime import datetime, timedelta

    ahora = datetime.now().replace(microsecond=0)
    _copias(app, ahora - timedelta(days=3))
    pie = _pie_lateral(admin.get("/ayuda").text)
    assert re.search(r'<strong class="es-alerta" x-show="!nueva">' + re.escape(_icono("alerta"))
                     + r"Copia de seguridad</strong>", pie)
    assert re.search(r'<span x-show="!nueva"><time datetime="[^"]+">\d', pie)
    _al_dia_con_el_evento(pie)
    _copias(app, ahora)
    pie = _pie_lateral(admin.get("/ayuda").text)
    assert re.search(r'<strong x-show="!nueva">' + re.escape(_icono("bien")) + r"Copia de seguridad</strong>", pie)
    assert re.search(r'<span x-show="!nueva"><time datetime="[^"]+">Hoy, ', pie)
    _al_dia_con_el_evento(pie)
