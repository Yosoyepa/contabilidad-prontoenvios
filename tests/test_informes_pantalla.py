"""Informes: la pantalla (IF1-IF9, F09, F10, F14, F17, F19) y las reglas de la guía en sus archivos.

La pantalla la arma static/js/informes.js (store «informe» y componente «informes») con las rutas de
app/web/informes.py y app/web/meses.py. Aquí se revisa lo que entrega el servidor a cada rol y las reglas de
docs/INTERFAZ.md en la plantilla, el JavaScript y la hoja de estilos: sin style=, sin ventanas nuevas, sin
confirm()/alert(), sin fetch() suelto, sin toISOString() y sin innerHTML. Las rutas y los datos están en
test_informes_api.py y test_informes_servicio.py.
"""
from __future__ import annotations

import re

from app.config import APP_DIR

PLANTILLAS = APP_DIR / "templates"
PLANTILLA = PLANTILLAS / "informes.html"
DOCUMENTOS = [PLANTILLAS / "imprimir_informe.html", PLANTILLAS / "imprimir_entregas.html"]
JS = APP_DIR / "static" / "js" / "informes.js"
CSS = APP_DIR / "static" / "css" / "paginas" / "informes.css"
SISTEMA = APP_DIR / "static" / "css" / "sistema.css"


def _sin_comentarios(texto: str) -> str:
    texto = re.sub(r"\{#.*?#\}", "", texto, flags=re.S)
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.S)
    texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", texto)


def _clases(texto: str, prefijo: str) -> set[str]:
    """Las clases que empiezan con `prefijo`: en class="...", en los :class de Alpine y en clase='...' de los macros."""
    nombres: set[str] = set()
    for valor in re.findall(r'(?<![\w:-])class="([^"]*)"', texto):
        nombres.update(valor.split())
    for valor in re.findall(r':class="([^"]*)"', texto):
        nombres.update(re.findall(r"'([a-z][a-z0-9-]*)'", valor))
    nombres.update(re.findall(r"clase='([a-z][a-z0-9-]*)'", texto))
    return {n for n in nombres if n.startswith(prefijo)}


# ---------------------------------------------------------------------------------------------------------------------
# La página para cada rol
# ---------------------------------------------------------------------------------------------------------------------
def test_la_pantalla_de_la_administradora(admin):
    r = admin.get("/informes")
    assert r.status_code == 200 and r.template.name == "informes.html"
    h = r.text
    assert "<h1>Informes</h1>" in h                                  # el título es el del menú
    assert re.search(r'<link rel="stylesheet" href="/static/css/paginas/informes\.css\?v=\d+">', h)
    assert re.search(r'<script src="/static/js/informes\.js\?v=\d+"></script>', h)
    assert 'x-data="informes"' in h and 'data-admin="si"' in h and 'data-movimientos="si"' in h
    # F14: cerrar, reabrir y guardar la carpeta del mes son de la administradora
    for texto in ("Cerrar el mes", "Reabrir el mes", "Guardar la carpeta del mes", 'id="dlg-cierre-titulo"'):
        assert texto in h, texto
    assert "Excel del mes" in h and "Excel del año" in h and 'data-imprimir=""' in h
    assert 'href="/configuracion/gastos-fijos"' in h
    # cargando, error con «Reintentar» y vacío en el mismo lugar para las cinco vistas
    assert 'class="fallo"' in h and "Reintentar" in h and 'x-if="sinDatos"' in h
    # el error dice lo que pasó (sesión terminada, sin permiso, sin conexión), no siempre «el programa no respondió»
    # (la macro fallo() de _componentes.html: dice la frase de carga.error o cierre.error y, si no la hay, el texto fijo)
    for titulo, frase in (("No se pudo cargar el informe", "$data.carga && $data.carga.error"),
                          ("No se pudo revisar el mes", "$data.cierre && $data.cierre.error")):
        i = h.index(f"<h3>{titulo}</h3>")
        assert frase.replace("&", "&amp;") in h[i:i + 400], titulo      # en el atributo, && va escapado
    for vista in ("mes", "anio", "comparar", "personas", "comprobantes"):
        assert f'id="panel-{vista}"' in h and f'id="pestana-{vista}"' in h, vista


def test_el_cajero_con_informes_ve_la_banda_sin_las_acciones_del_cierre(cajero, permisos):
    permisos(informes=True, movimientos=False, cartera=False)
    r = cajero.get("/informes")
    assert r.status_code == 200
    h = r.text
    assert 'data-admin="no"' in h and 'data-movimientos="no"' in h and 'data-cartera="no"' in h
    assert "banda-cerrado" in h                                      # la banda del mes cerrado la ve cualquiera
    for texto in ("Cerrar el mes", "Reabrir el mes", "Guardar la carpeta del mes", "/configuracion/gastos-fijos",
                  "/movimientos/clasificar"):
        assert texto not in h, texto
    assert "Excel del mes" in h


def test_el_cajero_sin_la_casilla_informes_va_a_la_caja(cajero, permisos):
    permisos(informes=False)
    r = cajero.get("/informes?vista=comparar&anio=2026&mes=3", follow_redirects=False)
    # llega a la caja con el aviso de por qué (comun.ir_sin_permiso, QA1-cajero-17)
    assert r.status_code == 303 and r.headers["location"] in ("/caja", "/caja?sin-permiso=informes")
    assert cajero.get("/api/informes/mensual?anio=2026&mes=3").status_code == 403
    assert cajero.get("/api/informes/anual?anio=2026").status_code == 403


def test_la_vista_de_la_direccion_llega_marcada(admin):
    h = admin.get("/informes", params={"vista": "comprobantes", "anio": 2026, "mes": 3}).text
    assert re.search(r'id="pestana-comprobantes"[^>]*aria-selected="true"', h)
    assert re.search(r'id="pestana-mes"[^>]*aria-selected="false"', h)


# ---------------------------------------------------------------------------------------------------------------------
# Reglas de la guía en los archivos de la pantalla
# ---------------------------------------------------------------------------------------------------------------------
def test_plantillas_sin_estilos_ni_ventanas():
    for ruta in [PLANTILLA, *DOCUMENTOS]:
        texto = _sin_comentarios(ruta.read_text(encoding="utf-8"))
        assert not re.search(r"[\s:]style\s*=", texto) and "<style" not in texto, ruta.name
        assert "_blank" not in texto and "window.open" not in texto, ruta.name
        assert not re.search(r"""(?:src|href)=["'](?:/static/|https?://)""", texto), ruta.name
        for prohibido in ("◀", "▶", "☰", "▲", "▼", "&times;", "×", "→", "←"):
            assert prohibido not in texto, (ruta.name, prohibido)
        assert "pruebas-nucleo" not in texto, ruta.name
        # « · » siempre pegado a lo anterior con un espacio duro: ningún renglón empieza con «·»
        assert " · " not in texto and " ·<" not in texto, ruta.name


def test_textos_de_la_oficina_en_la_pantalla():
    # En la pantalla no se dice «ingresos» ni «egresos» (glosario de INTERFAZ.md); el documento para el contador sí
    plantilla = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    js = _sin_comentarios(JS.read_text(encoding="utf-8"))
    for palabra in ("Total ingresos", "Ingresos", "Egresos", "ingresos menos", "egresos del"):
        assert palabra not in plantilla and palabra not in js, palabra
    for texto in (plantilla, js):
        assert "¡" not in texto                                      # sin signos de exclamación en los textos
    assert "Total recibido" in js and "Vendido a crédito" in js and "Queda en el negocio" in js


def test_javascript_con_el_nucleo():
    texto = _sin_comentarios(JS.read_text(encoding="utf-8"))
    for prohibido in ("confirm(", "alert(", "prompt(", "fetch(", "toISOString", "innerHTML", "window.open",
                      "_blank", "location.href =", "errorToast", "toast(", ".style.", "outerHTML"):
        assert prohibido not in texto.replace("confirmar(", "").replace("Alpine.", ""), prohibido
    assert "Alpine.data('informes'" in texto and "Alpine.store('informe'" in texto
    # lo que usa la pantalla (contratos con las otras áreas)
    for pieza in ("/api/informes/mensual?", "/api/informes/anual?", "/api/informes/comparativo?",
                  "/api/informes/beneficiarios?", "/api/informes/comprobantes?", "/api/informes/mensual/revision?",
                  "/api/informes/anios", "/api/gastos-fijos/mes?", "/api/meses-cerrados", "/cerrar", "/reabrir",
                  "/paquete", "mensual.xlsx", "anual.xlsx", "/imprimir/informe/", "/imprimir/entregas?"):
        assert pieza in texto, pieza
    assert "descargar(" in texto and "imprimir(" in texto and "verDocumento(" in texto
    assert "urlEstado.leer(" in texto and "urlEstado.escribir(" in texto        # vista, año y mes en la dirección
    assert "obligatorio: true" in texto                                         # reabrir pide el motivo
    assert texto.count("pendientes-cambiados") >= 2                             # cerrar y reabrir avisan
    assert "estadoCarga()" in texto and "unico:" in texto                       # FRO-07: respuestas viejas


def test_hoja_de_estilos_con_los_tokens():
    css = _sin_comentarios(CSS.read_text(encoding="utf-8"))
    assert "@import" not in css and "http" not in css
    assert not re.search(r"font-weight:\s*[5-6]00", css)
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b", css)                  # colores solo con los tokens de sistema.css
    assert not re.search(r"rgba?\(", css)
    assert "outline: none" not in css and "outline:none" not in css


def test_lo_oculto_a_la_vista_no_alarga_la_ventana():
    # .oculto-visual (caption de las tablas, etiquetas de los select) es position: absolute: sin un bloque de referencia
    # dentro de lo que se desplaza, el «Día por día» alargaba el documento y la ventana entera se corría con la rueda.
    # La página (.pagina de sistema.css, PE-1) es ese bloque para todas las pantallas; informes.css ya no lo repite.
    assert re.search(r"(?m)^\.pagina \{[^}]*\bposition: relative;", _sin_comentarios(SISTEMA.read_text(encoding="utf-8")))
    assert "position: relative" not in _sin_comentarios(CSS.read_text(encoding="utf-8")).split(".informe {", 1)[-1][:80]
    assert 'class="disp-informe informe"' in PLANTILLA.read_text(encoding="utf-8")


def test_las_clases_de_la_pantalla_y_de_los_documentos_tienen_estilo():
    css = CSS.read_text(encoding="utf-8") + SISTEMA.read_text(encoding="utf-8")
    definidas = set(re.findall(r"\.([a-z][a-z0-9-]*)", css))
    pantalla = _clases(_sin_comentarios(PLANTILLA.read_text(encoding="utf-8")), "informe-")
    ganchos = {"informe-categorias", "informe-personas"}               # solo para encontrarlas (pruebas, capturas)
    assert not (pantalla - ganchos - definidas), sorted(pantalla - ganchos - definidas)
    for ruta in DOCUMENTOS:
        texto = _sin_comentarios(ruta.read_text(encoding="utf-8"))
        usadas = _clases(texto, "doc-") | _clases(texto, "c-")
        assert not (usadas - definidas), (ruta.name, sorted(usadas - definidas))
