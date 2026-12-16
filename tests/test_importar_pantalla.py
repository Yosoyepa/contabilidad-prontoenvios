"""Importar Excel: la pantalla (IP1-IP10 y FRO-14).

La arma static/js/importar.js con las rutas de app/web/importar.py. Aquí se revisa lo que entrega el servidor (la
plantilla con sus piezas; el cajero vuelve a Inicio), que cada función que llama la plantilla exista en el componente o
en el núcleo (el contrato entre los dos archivos: un nombre cambiado en uno solo dejaría un botón muerto) y las reglas de
la guía (docs/INTERFAZ.md) en la plantilla, el JavaScript y la hoja de estilos: sin style=, sin ventanas nuevas, sin
confirm()/alert(), sin fetch() suelto, sin la fecha en UTC y sin innerHTML.
"""
from __future__ import annotations

import re

from app.config import APP_DIR

PLANTILLA = APP_DIR / "templates" / "importar.html"
JS = APP_DIR / "static" / "js" / "importar.js"
APP_JS = APP_DIR / "static" / "js" / "app.js"
CSS = APP_DIR / "static" / "css" / "paginas" / "importar.css"


def _sin_comentarios(texto: str) -> str:
    texto = re.sub(r"\{#.*?#\}", "", texto, flags=re.S)
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.S)
    texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", texto)


# ---------------------------------------------------------------------------------------------------------------------
# La página
# ---------------------------------------------------------------------------------------------------------------------
def test_la_pantalla_de_la_administradora(admin):
    r = admin.get("/importar")
    assert r.status_code == 200 and r.template.name == "importar.html"
    h = r.text
    assert re.search(r'<link rel="stylesheet" href="/static/css/paginas/importar\.css\?v=\d+">', h)
    assert re.search(r'<script src="/static/js/importar\.js\?v=\d+"></script>', h)
    assert 'class="pagina pagina-fija"' in h and 'x-data="importar"' in h
    # IP4: los pasos a la izquierda y lo ya importado
    assert 'class="pasos imp-pasos"' in h and "Importaciones hechas" in h
    # IP1, IP2 e IP9: archivos sueltos o una carpeta (con sus subcarpetas) y la zona que se activa al arrastrar
    assert "Elegir archivos…" in h and "Elegir carpeta…" in h and "Con sus subcarpetas" in h
    assert 'accept=".xlsx,.xlsm,.csv,.xls"' in h and "soportes-zona imp-zona" in h and "es-encima" in h
    # IP8: una línea y, al desplegarla, qué archivos sirven
    assert "Qué archivos se pueden importar" in h and "No sirven los .xls de Excel 97-2003" in h
    # IP6: diálogo propio con el avance por archivo y «Detener»
    assert 'x-dialogo="corrida.abierto"' in h and "<progress" in h and "detenerLote()" in h
    # IP10: «Deshacer» dice el archivo, las fechas, los movimientos y los cierres que se quitan
    assert 'x-dialogo="det.abierto"' in h and "Deshacer la importación" in h
    assert "Cierres de caja" in h and "Movimientos" in h and "impRango(det.d.desde, det.d.hasta)" in h
    # IP5: la fecha de una hoja se corrige en la misma tabla, como texto
    assert 'id="imp-editor-fecha"' in h and 'x-fecha="editor.valor"' in h
    assert 'type="date"' not in PLANTILLA.read_text(encoding="utf-8")
    # Las etiquetas que nombran los mensajes del importador (runner.py)
    assert "Reemplazar los días que cambiaron" in h and "Opciones de importación" in h
    # IP7: el historial dice las guías de los reportes; «Ver movimientos» con el rango importado
    assert "queTrajo(h).texto" in h and "urlMovimientos(h)" in h
    # Lo viejo no vuelve
    assert "pantallaImportar" not in h and "confirm(" not in h.replace("confirmar(", "")


def test_el_cajero_vuelve_a_inicio(cajero):
    r = cajero.get("/importar", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"


# ---------------------------------------------------------------------------------------------------------------------
# El contrato entre la plantilla y el componente
# ---------------------------------------------------------------------------------------------------------------------
def _expresiones(plantilla: str) -> list[str]:
    """Las expresiones de Alpine: atributos x-*, :atributo y @evento, también los que arman los macros de Jinja."""
    salida = [m.group(1) for m in re.finditer(r'\s(?:x-[\w:.-]+|:[\w.-]+|@[\w.:-]+)="([^"]*)"', plantilla)]
    salida += [m.group(1) for m in re.finditer(r"""'(?:x-|:|@)[\w.:-]+'\s*:\s*"([^"]*)\"""", plantilla)]
    salida += [m.group(1) for m in re.finditer(r"""'(?:x-|:|@)[\w.:-]+'\s*:\s*'([^']*)'""", plantilla)]
    return salida


def _llamadas(expresiones: list[str]) -> set[str]:
    nombres = set()
    for e in expresiones:
        nombres |= {m.group(1) for m in re.finditer(r"(?<![\w.$])([A-Za-z_]\w*)\s*\(", e)}
    return nombres


def test_cada_funcion_que_llama_la_plantilla_existe():
    plantilla = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    js = JS.read_text(encoding="utf-8")
    metodos = set(re.findall(r"(?m)^ {4}(?:async\s+)?([A-Za-z_]\w*)\s*\([^)]*\)\s*\{", js))
    del_modulo = set(re.findall(r"(?m)^(?:async\s+)?function\s+([A-Za-z_]\w*)", js))
    del_nucleo = set(re.findall(r"(?m)^(?:async\s+)?function\s+([A-Za-z_]\w*)", APP_JS.read_text(encoding="utf-8")))
    llamadas = _llamadas(_expresiones(plantilla))
    assert {"revisar", "abrirCorrida", "correrLote", "deshacerImportacion", "aplicarFecha"} <= llamadas
    faltan = llamadas - metodos - del_modulo - del_nucleo - {"Number", "String"}
    assert not faltan, f"La plantilla llama funciones que no existen: {sorted(faltan)}"


def test_el_estado_que_lee_la_plantilla_existe():
    """Las propiedades del componente que la plantilla lee directo (no las de los datos que llegan del servidor)."""
    js = JS.read_text(encoding="utf-8")
    for nombre in ("paso", "lote", "item", "pv", "op", "vista", "pendiente", "filtro", "abiertos", "verOpciones",
                   "verAvisos", "editor", "importando", "errorImportar", "resultado", "verAvisosResultado", "corrida",
                   "hist", "historial", "filtroHist", "det", "carpeta", "carpetaLeyendo", "arrastre", "verTipos",
                   "subcarpetas"):
        assert re.search(rf"[\s,]{nombre}: ", js), nombre


# ---------------------------------------------------------------------------------------------------------------------
# Lo que pidieron la revisión y el análisis (FRO-14, IP)
# ---------------------------------------------------------------------------------------------------------------------
def test_lo_que_pidio_el_analisis_sigue_en_su_sitio():
    js = _sin_comentarios(JS.read_text(encoding="utf-8"))
    # FRO-14: una respuesta vieja no pinta la vista previa de otro archivo (estadoCarga la descarta)
    assert "this.vista.correr(" in js and "this.item.id !== x.id" in js
    # FRO-14: lo ya importado no queda marcado para importar otra vez
    assert "x.marcado = x.estado === 'listo' && !x.ya_importado" in js
    # FRO-14: horas de este computador, nunca UTC
    assert "getHours()" in js
    # IP6: importar una lista nunca reemplaza días; se detiene al terminar el archivo en curso
    assert "modo_duplicados: 'omitir', nombre_archivo: x.nombre" in js and "if (c.detener) break;" in js
    # Lo que sigue: movimientos del rango importado, saldos iniciales y depurar la cartera
    assert "/movimientos?desde=" in js and "/cuentas?saldos=partida" in js and "/cartera/depurar" in js
    # IP2: el cuadro de Windows para la carpeta y la última usada
    assert "elegirCarpeta(" in js and "localStorage.setItem(IMP_CLAVE_CARPETA" in js
    # IP5: al abrir un archivo con avisos, la pestaña «Con avisos»
    assert "this.diasConAvisos().length ? 'avisos' : 'todas'" in js
    # Los días que ya estaban se reemplazan solo después de confirmarlo
    assert "Importar y reemplazar" in js and "peligro: true" in js


def test_ver_movimientos_lleva_solo_lo_que_trajo_ese_archivo():
    """PE-52 (con PE-38 de Movimientos): «Ver movimientos» de Importaciones hechas y «Revisar los movimientos
    importados» del resultado abrían /movimientos?desde=…&hasta=…, y con el rango salían también los movimientos de
    esos días que no vinieron de ese archivo. Ahora /movimientos?importacion=<id>: Movimientos lo muestra sin fechas,
    con la ficha «Importados de «archivo»». Con varios archivos en el resultado no hay un solo id: sigue el rango."""
    js = _sin_comentarios(JS.read_text(encoding="utf-8"))
    url = js[js.index("urlMovimientos(h) {"):]
    url = url[:url.index("\n    },")]
    assert "return `/movimientos?importacion=${h.id}`;" in url and "desde=" not in url
    sig = js[js.index("siguientes() {"):js.index("siguienteArchivo() {")]
    assert "r.importacion_id" in sig and "archivos.length === 1" in sig
    assert "`/movimientos?importacion=${archivos[0].importacion_id}`" in sig
    assert "`/movimientos?desde=${rango.desde}&hasta=${rango.hasta}`" in sig      # varios archivos


def test_lo_que_sigue_dice_saldos_iniciales():
    """PE-52 (nota) y decisión 1 del glosario: «saldo inicial», nunca «saldo de partida». «Lo que sigue» decía «Fijar
    los saldos de partida»; la dirección /cuentas?saldos=partida es de Bancos y Nequi y no cambia."""
    js = _sin_comentarios(JS.read_text(encoding="utf-8"))
    assert "titulo: 'Fijar los saldos iniciales'" in js and "url: '/cuentas?saldos=partida'" in js
    for texto in (JS.read_text(encoding="utf-8"), PLANTILLA.read_text(encoding="utf-8")):
        assert not re.search(r"(?i)saldos? de partida", texto)


# ---------------------------------------------------------------------------------------------------------------------
# Reglas de la guía en los archivos de la pantalla
# ---------------------------------------------------------------------------------------------------------------------
def test_plantilla_sin_estilos_ni_ventanas():
    texto = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    assert not re.search(r"[\s:]style\s*=", texto) and "<style" not in texto
    assert "_blank" not in texto and "window.open" not in texto
    assert not re.search(r"""(?:src|href)=["'](?:/static/|https?://)""", texto)
    for prohibido in ("◀", "▶", "☰", "▲", "▼", "&times;", "×", "→", "←", "¡"):   # ni íconos de texto ni exclamaciones
        assert prohibido not in texto, prohibido


def test_javascript_con_el_nucleo():
    texto = _sin_comentarios(JS.read_text(encoding="utf-8"))
    for prohibido in ("confirm(", "alert(", "prompt(", "fetch(", "toISOString", "innerHTML", "outerHTML",
                      "insertAdjacentHTML", "document.write", "window.open", "_blank", "eval("):
        assert prohibido not in texto.replace("confirmar(", ""), prohibido
    assert "Alpine.data('importar'" in texto
    assert "¡" not in texto


def test_hoja_de_estilos_sin_internet_ni_pesos_falsos():
    css = CSS.read_text(encoding="utf-8")
    assert "@import" not in css and not re.search(r"url\(\s*['\"]?https?:", css)
    assert not re.search(r"font-weight:\s*[5-6]00", css)                       # solo 400 y 700
    assert ".imp {" in css and ".imp-panel" in css and "@media (max-width: 1099.98px)" in css
