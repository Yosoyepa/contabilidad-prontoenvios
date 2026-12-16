"""Paginas que piden Base visual e Interaccion (punto 9): /muestra, /imprimir/muestra, /favicon.ico, /ayuda/{tema}
(con ?panel=1) y el dict `negocio` del contrato de render()."""
from __future__ import annotations

import json

import jinja2
import pytest
from fastapi.testclient import TestClient

from app.config import APP_DIR
from app.web import comun

CAMPOS_NEGOCIO = {"nombre", "nit", "direccion", "telefono", "ciudad", "correo", "responsable", "pie_documentos"}


@pytest.fixture
def plantillas(tmp_path, monkeypatch):
    """Carpeta de plantillas de prueba que se busca ANTES que app/templates (las reales siguen disponibles)."""
    carpeta = tmp_path / "plantillas"
    carpeta.mkdir()
    cargador = jinja2.ChoiceLoader([jinja2.FileSystemLoader(str(carpeta)), comun.templates.env.loader])
    monkeypatch.setattr(comun.templates.env, "loader", cargador)
    return carpeta


# ---------------------------------------------------------------- negocio
def test_negocio_en_el_contrato_es_un_dict_que_se_escribe_como_el_nombre(admin):
    r = admin.put("/api/config", json={"nit": "900.123.456-7", "ciudad": "Pasto", "direccion": "Calle 18 # 25-30",
                                       "telefono": "602 7210000", "correo": "pasto@ejemplo.com",
                                       "responsable": "Ana Pérez", "pie_documentos": "Gracias por su confianza."})
    assert r.status_code == 200, r.text
    negocio = admin.get("/ayuda").context["negocio"]
    assert CAMPOS_NEGOCIO <= set(negocio)
    assert negocio["nombre"] == "Prontoenvíos Pasto" and negocio["nit"] == "900.123.456-7"
    assert negocio["direccion"] == "Calle 18 # 25-30" and negocio["pie_documentos"] == "Gracias por su confianza."
    # usos de antes: {{ negocio }} es el nombre, y se compara con un texto
    assert str(negocio) == "Prontoenvíos Pasto" and negocio == "Prontoenvíos Pasto" and f"{negocio}" == str(negocio)
    plantilla = comun.templates.env.from_string(
        "{{ negocio }}|{{ negocio.nit }}|{{ negocio['ciudad'] }}|{{ negocio|upper }}|{{ negocio ~ '!' }}")
    assert plantilla.render(negocio=negocio) == (
        "Prontoenvíos Pasto|900.123.456-7|Pasto|PRONTOENVÍOS PASTO|Prontoenvíos Pasto!")
    datos = json.loads(comun.templates.env.from_string("{{ negocio|tojson }}").render(negocio=negocio))
    assert datos["nombre"] == "Prontoenvíos Pasto" and datos["correo"] == "pasto@ejemplo.com"


def test_negocio_vacio_y_escapado(admin):
    negocio = admin.get("/ayuda").context["negocio"]
    assert negocio["ciudad"] == "Pasto, Nariño"          # la semilla trae la ciudad
    assert all(negocio[c] == "" for c in CAMPOS_NEGOCIO - {"nombre", "ciudad"})
    malo = comun.Negocio({"nombre": "<b>X</b>"})
    assert comun.templates.env.from_string("{{ negocio }}").render(negocio=malo) == "&lt;b&gt;X&lt;/b&gt;"
    assert malo["nit"] == "" and malo.get("ciudad") == ""


def test_negocio_sin_sesion_en_el_ingreso(app, admin):
    ctx = TestClient(app).get("/login").context
    assert ctx["negocio"] == "Prontoenvíos Pasto" and ctx["negocio"]["nit"] == ""


# ---------------------------------------------------------------- /muestra
def test_muestra_con_la_plantilla_del_programa(admin):
    r = admin.get("/muestra")
    assert r.status_code == 200 and r.template.name == "muestra.html"
    assert r.context["titulo"] == "Muestra del sistema" and "<h1>Muestra del sistema</h1>" in r.text


def test_muestra_con_plantilla_recibe_el_contrato(admin, plantillas):
    (plantillas / "muestra.html").write_text(
        "{{ pagina }}|{{ titulo }}|{{ negocio }}|{{ es_admin }}|{{ permisos.informes }}", encoding="utf-8")
    r = admin.get("/muestra")
    assert r.status_code == 200 and r.text == "muestra|Muestra del sistema|Prontoenvíos Pasto|True|True"


def test_muestra_solo_para_la_administradora(cajero):
    r = cajero.get("/muestra", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/caja"


def test_muestra_pide_sesion(app, admin):
    r = TestClient(app).get("/muestra", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_imprimir_muestra_lleva_el_negocio_completo(cajero, admin, plantillas):
    admin.put("/api/config", json={"nit": "900.123.456-7", "telefono": "602 7210000"})
    (plantillas / "imprimir_muestra.html").write_text(
        "{{ pagina }}|{{ negocio.nombre }}|{{ negocio.nit }}|{{ negocio.telefono }}|{{ negocio.correo }}|"
        "{{ negocio|length }}", encoding="utf-8")
    r = cajero.get("/imprimir/muestra")
    assert r.status_code == 200
    partes = r.text.split("|")
    assert partes[:5] == ["imprimir_muestra", "Prontoenvíos Pasto", "900.123.456-7", "602 7210000", ""]
    assert int(partes[5]) >= len(CAMPOS_NEGOCIO)


def test_imprimir_muestra_con_la_plantilla_del_programa(admin):
    r = admin.get("/imprimir/muestra")
    assert r.status_code == 200 and r.template.name == "imprimir_muestra.html"


# ---------------------------------------------------------------- /favicon.ico
def test_favicon_sin_sesion(app):
    r = TestClient(app).get("/favicon.ico")
    assert r.status_code == 200
    assert r.content == (APP_DIR / "static" / "favicon.ico").read_bytes()
    assert "icon" in r.headers["content-type"]


# ---------------------------------------------------------------- /ayuda/{tema}
# Como base.html: con `panel` (BS-1) un documento completo sin barras ni menu, con el mismo bloque `contenido`.
BASE_DE_PRUEBA = ("<html>{% if panel %}<main class=panel>{% else %}<nav>MENU</nav>{% endif %}"
                  "{% block contenido %}{% endblock %}{% if not panel %}<footer>PIE</footer>{% endif %}</html>")


def test_ayuda_de_un_tema(admin, plantillas):
    (plantillas / "ayuda").mkdir()
    (plantillas / "base_prueba.html").write_text(BASE_DE_PRUEBA, encoding="utf-8")
    (plantillas / "ayuda" / "caja.html").write_text(
        '{% extends "base_prueba.html" %}{% set extra = "!" %}{% block contenido %}<h2>Cómo cerrar la caja</h2>'
        '{{ tema }}{{ extra }}{% endblock %}', encoding="utf-8")
    r = admin.get("/ayuda/caja")
    assert r.status_code == 200
    assert r.text == "<html><nav>MENU</nav><h2>Cómo cerrar la caja</h2>caja!<footer>PIE</footer></html>"
    assert r.context["pagina"] == "ayuda" and r.context["tema"] == "caja" and r.context["panel"] is False
    panel = admin.get("/ayuda/caja?panel=1")
    assert panel.status_code == 200 and panel.context["panel"] is True
    assert panel.text == "<html><main class=panel><h2>Cómo cerrar la caja</h2>caja!</html>"   # con lo de fuera del bloque


def test_ayuda_de_un_tema_que_no_existe_muestra_el_indice(admin):
    r = admin.get("/ayuda/no-existe")
    assert r.status_code == 200 and r.template.name == "ayuda.html"
    assert r.context["tema"] == "no-existe"                  # BS-1: el indice sabe que tema se pidio
    for raro in ("a%20b", "Caja", "a.b", "x" * 80, "%C3%B1"):
        r = admin.get(f"/ayuda/{raro}")
        assert r.status_code == 200 and r.template.name == "ayuda.html", raro
        assert r.context["tema"] is None, raro               # un nombre no valido no se pasa


def test_ayuda_en_panel_es_la_pagina_en_modo_panel(admin, plantillas):
    (plantillas / "base_prueba.html").write_text(BASE_DE_PRUEBA, encoding="utf-8")
    (plantillas / "ayuda.html").write_text(
        '{% extends "base_prueba.html" %}{% block contenido %}INDICE {{ tema }}{% endblock %}', encoding="utf-8")
    assert admin.get("/ayuda").text == "<html><nav>MENU</nav>INDICE None<footer>PIE</footer></html>"
    assert admin.get("/ayuda?panel=1").text == "<html><main class=panel>INDICE None</html>"
    assert admin.get("/ayuda/otro?panel=1").text == "<html><main class=panel>INDICE otro</html>"


def test_ayuda_en_panel_de_una_plantilla_suelta(admin, plantillas):
    (plantillas / "ayuda").mkdir()
    (plantillas / "ayuda" / "suelto.html").write_text("<p>Texto suelto</p>", encoding="utf-8")
    assert admin.get("/ayuda/suelto?panel=1").text == "<p>Texto suelto</p>"


def test_ayuda_del_cajero(cajero):
    r = cajero.get("/ayuda/no-existe")
    assert r.status_code == 200 and r.context["es_admin"] is False
