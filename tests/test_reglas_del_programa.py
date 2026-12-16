"""Reglas de todo el programa (Integración): lo que ninguna pantalla, plantilla ni servicio debe traer, revisado en
todos los archivos de app/ y no solo en los de cada área (cada área ya revisa los suyos).

- Sin style="…" en plantillas ni JavaScript: la clase va en sistema.css o en la hoja de la pantalla.
- Sin los cuadros del navegador (confirm(, prompt(, alert(): confirmar() y avisar() de app.js.
- Nada abre pestañas ni ventanas: ni target="_blank" ni window.open (INTERFAZ.md §20).
- Sin marcas de trabajo pendiente (TODO, FIXME, XXX, HACK) ni el signo «¡».
- Sin lo que se retiró en la integración: la hoja vieja app.css, /api/respaldos, /api/bitacora, toast()/errorToast()
  (hoy avisar() y avisarError()) y la carpeta js/paginas (el JavaScript de cada pantalla va en static/js/).
- Los archivos que nombra la configuración de las secciones (SECCIONES de app/web/admin.py) existen.
"""
from __future__ import annotations

import re
from pathlib import Path

from app.config import APP_DIR

# Los libros de Excel se arman con su XML: ahí «style="thin"» es el borde de una celda, no un estilo de pantalla
XML_DE_EXCEL = {"exporters/excel.py"}


def _archivos(*sufijos: str) -> list[Path]:
    return sorted(p for p in APP_DIR.rglob("*") if p.is_file() and p.suffix in sufijos
                  and "vendor" not in p.parts and "migraciones" not in p.parts and "__pycache__" not in p.parts)


def _hallazgos(patron: str, sufijos: tuple[str, ...], fuera: set[str] = frozenset()) -> list[str]:
    expresion = re.compile(patron)
    malos = []
    for p in _archivos(*sufijos):
        rel = p.relative_to(APP_DIR).as_posix()
        if rel in fuera:
            continue
        texto = p.read_text(encoding="utf-8")
        for m in expresion.finditer(texto):
            renglon = texto.count("\n", 0, m.start()) + 1
            malos.append(f"{rel}:{renglon}: {texto.splitlines()[renglon - 1].strip()[:120]}")
    return malos


def test_revisa_todo_el_programa():
    assert len(_archivos(".html")) > 60 and len(_archivos(".js")) > 15 and len(_archivos(".py")) > 60


def test_sin_estilos_escritos_en_la_plantilla_ni_en_el_javascript():
    malos = _hallazgos(r"""(?<![\w-])style\s*=\s*["'{]""", (".html", ".js", ".py"), fuera=XML_DE_EXCEL)
    assert not malos, "style= (pida la clase):\n" + "\n".join(malos)


def test_sin_los_cuadros_del_navegador():
    malos = _hallazgos(r"(?<![\w$.])(?:window\.)?(?:confirm|prompt|alert)\s*\(", (".html", ".js"))
    assert not malos, "Use confirmar() o avisar():\n" + "\n".join(malos)


def test_nada_abre_pestanas_ni_ventanas():
    malos = _hallazgos(r"_blank|window\.open\b", (".html", ".js", ".py"))
    assert not malos, "\n".join(malos)


def test_sin_marcas_de_trabajo_pendiente_ni_signo_de_apertura():
    malos = _hallazgos(r"\b(?:TODO|FIXME|XXX|HACK)\b|¡", (".html", ".js", ".py", ".css"))
    assert not malos, "\n".join(malos)


def test_sin_lo_que_se_retiro():
    malos = _hallazgos(r"\bapp\.css\b|/api/respaldos|/api/bitacora|(?<![\w$.])(?:toast|errorToast)\(|js/paginas/",
                       (".html", ".js", ".py", ".css"))
    assert not malos, "\n".join(malos)
    assert not (APP_DIR / "static" / "css" / "app.css").exists()
    assert not (APP_DIR / "static" / "js" / "paginas").exists()


def test_los_archivos_de_las_secciones_de_configuracion_existen():
    from app.web import admin

    for s in admin.SECCIONES:
        assert (APP_DIR / "templates" / s["plantilla"]).is_file(), s
        if s.get("js"):
            assert (APP_DIR / "static" / s["js"]).is_file(), s
