"""Ayuda: «Manual de uso (PDF)». En este computador el lector de PDF de Windows abre docs/Manual de uso.pdf en su propia
ventana (POST /api/ayuda/abrir-manual); desde otro equipo se lee en el navegador (GET /ayuda/manual-de-uso.pdf)."""
from __future__ import annotations

import pytest

from app.web import ayuda as ayuda_web


@pytest.fixture
def manual(tmp_path, monkeypatch):
    pdf = tmp_path / "Manual de uso.pdf"
    pdf.write_bytes(b"%PDF-1.4\n% manual de prueba\n")
    monkeypatch.setattr(ayuda_web, "MANUAL_PDF", pdf)
    return pdf


@pytest.fixture
def lector(monkeypatch):
    """Lo que se mandó a abrir con el lector de PDF de Windows (sin abrir nada de verdad)."""
    abiertos = []
    monkeypatch.setattr(ayuda_web.escritorio_srv, "abrir_carpeta", abiertos.append)
    return abiertos


def test_la_ayuda_ofrece_el_manual_a_todos(admin, cajero):
    for cliente in (admin, cajero):
        for ruta in ("/ayuda", "/ayuda/caja", "/ayuda/caja?panel=1"):
            h = cliente.get(ruta).text
            assert 'href="/ayuda/manual-de-uso.pdf" data-abrir-manual' in h, ruta
            assert "Manual de uso (PDF)" in h, ruta


def test_el_pdf_se_lee_en_el_navegador(admin, cajero, manual):
    for cliente in (admin, cajero):
        r = cliente.get("/ayuda/manual-de-uso.pdf")
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/pdf"
        assert r.headers["content-disposition"].startswith("inline")
        assert r.content == manual.read_bytes()


def test_sin_el_pdf_lo_dice(admin, tmp_path, monkeypatch, lector):
    monkeypatch.setattr(ayuda_web, "MANUAL_PDF", tmp_path / "no-esta.pdf")
    assert admin.get("/ayuda/manual-de-uso.pdf").status_code == 404
    monkeypatch.setattr(ayuda_web, "desde_este_computador", lambda request: True)
    r = admin.post("/api/ayuda/abrir-manual")
    assert r.status_code == 404 and "manual de uso" in r.json()["detail"]
    assert lector == []


def test_en_este_computador_lo_abre_el_lector_de_pdf(admin, cajero, manual, lector, monkeypatch):
    monkeypatch.setattr(ayuda_web, "desde_este_computador", lambda request: True)
    for cliente in (admin, cajero):
        r = cliente.post("/api/ayuda/abrir-manual")
        assert r.status_code == 200 and r.json() == {"ok": True}
    assert lector == [manual, manual]


def test_desde_otro_equipo_no_abre_nada_aqui(admin, manual, lector, monkeypatch):
    monkeypatch.setattr(ayuda_web, "desde_este_computador", lambda request: False)
    r = admin.post("/api/ayuda/abrir-manual")
    assert r.status_code == 200 and r.json() == {"ok": False, "url": "/ayuda/manual-de-uso.pdf"}
    assert lector == []


def test_los_temas_siguen_en_su_ruta(admin):
    # /ayuda/manual-de-uso.pdf va antes que /ayuda/{tema}: los temas siguen funcionando
    assert 'id="caja"' in admin.get("/ayuda/caja").text
