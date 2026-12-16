"""Ayuda (F18): /ayuda con sus temas por tarea y por pantalla, el panel «?», permisos, «Acerca del programa», las
teclas de las formas de pago y que lo que dice la ayuda coincida con lo que registran las pantallas."""
from __future__ import annotations

import html
import re
from pathlib import Path

import jinja2
import pytest

from app.web import ayuda as ayuda_web
from app.web import comun

RAIZ = Path(__file__).resolve().parent.parent
PLANTILLAS = RAIZ / "app" / "templates"
TEMAS_DIR = PLANTILLAS / "ayuda"
JS = RAIZ / "app" / "static" / "js"
CSS = RAIZ / "app" / "static" / "css"

# Las tareas que pide F18, con la clave de su tema
TAREAS = ["abrir-caja", "pistola", "credito", "cerrar-caja", "no-cuadra", "gasto", "corregir", "copias", "libros-excel",
          "reporte", "cerrar-mes"]
SOLO_ADMIN = {"cerrar-mes", "copias", "libros-excel", "importar"}
PANTALLAS = [o.clave for o in comun.OPCIONES.values() if o.clave != "ayuda"]


@pytest.fixture
def plantillas(tmp_path, monkeypatch):
    """Carpeta de plantillas que se busca antes que app/templates (las reales siguen disponibles)."""
    carpeta = tmp_path / "plantillas"
    (carpeta / "ayuda").mkdir(parents=True)
    cargador = jinja2.ChoiceLoader([jinja2.FileSystemLoader(str(carpeta)), comun.templates.env.loader])
    monkeypatch.setattr(comun.templates.env, "loader", cargador)
    return carpeta


def _articulo(h: str, clave: str) -> str:
    m = re.search(r'<article class="ayuda-tema texto-ayuda" id="%s"([^>]*)>(.*?)</article>' % re.escape(clave), h, re.S)
    assert m, f"no está el tema {clave}"
    return m.group(1) + ">" + m.group(2)


def _ids_de_temas(h: str) -> list[str]:
    return re.findall(r'<article class="ayuda-tema texto-ayuda" id="([^"]+)"', h)


def _region(h: str) -> str:
    """Solo la ayuda (sin la barra de arriba, el menú ni el buscador de todo el programa)."""
    inicio = h.index("data-tema-vista=")
    return h[inicio:h.index("</footer>", inicio)]


# ---------------------------------------------------------------------------------------------------------- página
def test_pagina_con_todos_los_temas_en_tres_grupos(admin):
    r = admin.get("/ayuda")
    assert r.status_code == 200
    h = r.text
    ids = _ids_de_temas(h)
    for clave in TAREAS + PANTALLAS + ["buscar", "teclas", "acerca"]:
        assert ids.count(clave) == 1, clave
        assert f'<a href="#{clave}"' in h, clave                     # en el índice
    # los grupos, en orden: primero las tareas, luego las pantallas y al final «Además»
    assert h.index('id="grupo-tareas"') < h.index('id="grupo-pantallas"') < h.index('id="grupo-mas"')
    assert ids.index("cerrar-mes") < ids.index("inicio") < ids.index("buscar")
    # el buscador filtra en la misma página
    assert 'id="buscar-ayuda"' in h and 'aria-controls="ayuda-temas"' in h and "js/ayuda.js" in h
    assert 'id="ayuda-nada" hidden' in h


def test_cada_tarea_en_3_a_6_pasos(admin):
    h = admin.get("/ayuda").text
    for clave in TAREAS:
        texto = _articulo(h, clave)
        pasos = re.search(r"<ol>(.*?)</ol>", texto, re.S)
        assert pasos, f"{clave}: sin pasos"
        n = len(re.findall(r"<li>", pasos.group(1)))
        assert 3 <= n <= 6, f"{clave}: {n} pasos"


def test_cada_pantalla_del_menu_tiene_su_tema():
    for clave in PANTALLAS:
        assert (TEMAS_DIR / f"{clave}.html").is_file(), clave
        assert ayuda_web.plantilla_de_tema(clave) == f"ayuda/{clave}.html"
    assert ayuda_web.plantilla_de_tema("_partes") is None              # las piezas no son un tema
    assert ayuda_web.plantilla_de_tema("../base") is None
    assert "_partes" not in ayuda_web.temas_con_plantilla()


def test_tema_en_la_pagina_entera_y_en_el_panel(admin):
    h = admin.get("/ayuda/guias").text
    assert 'data-tema-vista="guias"' in h and '<a href="#guias" aria-current="true">' in h
    p = admin.get("/ayuda/guias?panel=1").text
    ids = _ids_de_temas(p)
    assert ids[0] == "guias" and "hidden" not in _articulo(p, "guias").split(">")[0]
    assert all("hidden data-fuera" in _articulo(p, c).split(">")[0] for c in ids[1:])
    otros = p[p.index('id="ayuda-otros"'):]
    assert '<h2 id="otros-titulo">Otros temas</h2>' in otros
    assert 'href="/ayuda/caja?panel=1"' in otros and 'href="/ayuda/guias?panel=1"' not in otros
    assert 'target="_blank"' not in p
    # en el panel, los enlaces a otro tema no salen del panel; los de una pantalla salen (target="_top")
    c = admin.get("/ayuda/caja?panel=1").text
    assert 'href="/ayuda/abrir-caja?panel=1"' in _articulo(c, "caja") and 'href="#' not in _region(c)
    assert '<a href="/caja" target="_top">' in _articulo(c, "pistola")
    # en la página entera, los enlaces a otro tema son anclas de la misma página
    assert '<a href="#abrir-caja">' in _articulo(admin.get("/ayuda").text, "caja")


def test_tema_que_no_existe_muestra_el_indice(admin):
    for ruta in ("/ayuda/no-existe", "/ayuda/_partes", "/ayuda/no-existe?panel=1"):
        r = admin.get(ruta)
        assert r.status_code == 200, ruta
        assert 'id="caja"' in r.text and "{%" not in r.text, ruta


def test_enlaces_a_otros_temas_llevan_a_temas_que_existen(admin):
    h = admin.get("/ayuda").text
    ids = set(_ids_de_temas(h))
    for clave in re.findall(r'href="#([a-z0-9_-]+)"', _region(h)):
        assert clave in ids, clave
    p = admin.get("/ayuda/caja?panel=1").text
    for clave in re.findall(r'href="/ayuda/([a-z0-9_-]+)\?panel=1"', p):
        assert clave in ids, clave


# ---------------------------------------------------------------------------------------------------------- permisos
def test_cajero_no_ve_lo_de_la_administradora(cajero):
    h = cajero.get("/ayuda").text
    ids = _ids_de_temas(h)
    for clave in SOLO_ADMIN:
        assert clave not in ids, clave
    for ruta in ('href="/configuracion/copias"', 'href="/configuracion/historial"', 'href="/importar"'):
        assert ruta not in h, ruta
    acerca = _articulo(h, "acerca")
    assert "Cajero" in acerca and "data-carpeta" not in acerca and "data-abrir-carpeta" not in acerca
    assert "Puesta en marcha" not in acerca
    # Configuración del cajero: su contraseña
    assert "Cambiar la contraseña" in _articulo(h, "configuracion")


def test_cajero_sin_permisos_no_ve_esas_pantallas_ni_enlaces(cajero, permisos):
    permisos(informes=False, bancos=False, movimientos=False, cartera=False)
    for ruta in ("/ayuda", "/ayuda/caja?panel=1", "/ayuda/teclas?panel=1"):
        h = _region(cajero.get(ruta).text)
        ids = _ids_de_temas(h)
        for clave in ("movimientos", "cuentas", "informes"):
            assert clave not in ids, (ruta, clave)
        for enlace in ('href="/movimientos"', 'href="/informes"', 'href="/cuentas"'):
            assert enlace not in h, (ruta, enlace)
        assert "En Movimientos" not in h and "En Bancos y Nequi" not in h, ruta


def test_cartera_sin_la_casilla_habla_de_buscar_al_cliente(cajero, admin, permisos):
    """Sin la casilla «cartera» el cajero no ve el total ni la lista: busca al cliente (revisión RCO-12)."""
    permisos(cartera=False)
    for ruta in ("/ayuda", "/ayuda/cartera?panel=1"):
        texto = _articulo(cajero.get(ruta).text, "cartera")
        assert "total por cobrar" not in texto and "La lista va por cliente" not in texto, ruta
        assert "Busque al cliente" in texto and "registrar el pago" in texto, ruta
    permisos(cartera=True)
    assert "total por cobrar" in _articulo(cajero.get("/ayuda").text, "cartera")
    assert "total por cobrar" in _articulo(admin.get("/ayuda").text, "cartera")


def test_diferencias_de_cuadre_solo_con_movimientos_de_otros_dias(cajero, admin, permisos):
    """La vista Mes de la caja trae «Diferencias de cuadre» solo con la casilla «Movimientos de otros días»
    (ve_otros_dias en app/web/calendario.py): la ayuda de la caja y la de «Si la caja no cuadra» la nombran solo
    entonces (PE-47)."""
    permisos(movimientos=False)
    for ruta in ("/ayuda", "/ayuda/caja?panel=1"):
        h = cajero.get(ruta).text
        for clave in ("caja", "no-cuadra"):
            assert "Diferencias de cuadre" not in _articulo(h, clave), (ruta, clave)
    permisos(movimientos=True)
    for cliente in (cajero, admin):
        h = cliente.get("/ayuda").text
        for clave in ("caja", "no-cuadra"):
            assert "Diferencias de cuadre" in _articulo(h, clave), clave


# ---------------------------------------------------------------------------------------------------------- acerca
def test_acerca_de_la_administradora(admin, monkeypatch):
    monkeypatch.setattr(ayuda_web, "desde_este_computador", lambda request: True)
    h = admin.get("/ayuda/acerca").text
    acerca = _articulo(h, "acerca")
    assert "Versión" in acerca and "Administrador" in acerca
    assert "Carpeta de los datos" in acerca and "data-carpeta" in acerca
    assert 'data-abrir-carpeta="datos"' in acerca and "Abrir la carpeta" in acerca
    assert 'href="/configuracion/copias"' in acerca
    assert "Última copia de seguridad" in acerca
    # la puesta en marcha se vuelve a abrir desde aquí aunque se haya ocultado
    assert "Puesta en marcha" in acerca and 'href="/?puesta-en-marcha=1"' in acerca


def test_acerca_desde_otro_equipo_no_ofrece_abrir_la_carpeta(admin, monkeypatch):
    monkeypatch.setattr(ayuda_web, "desde_este_computador", lambda request: False)
    acerca = _articulo(admin.get("/ayuda/acerca").text, "acerca")
    assert "Carpeta de los datos" in acerca and "data-abrir-carpeta" not in acerca


@pytest.mark.parametrize("aqui", [True, False])
def test_acerca_dice_donde_estan_los_datos(admin, cajero, monkeypatch, aqui):
    """En una caja «Acerca del programa» decía «Los datos están en este computador»: están en el computador principal."""
    monkeypatch.setattr(ayuda_web, "desde_este_computador", lambda request: aqui)
    donde = "este computador" if aqui else "el computador principal"
    for cliente, final in ((admin, ", en la carpeta de los datos."), (cajero, ".")):
        acerca = re.sub(r"\s+", " ", _articulo(cliente.get("/ayuda/acerca").text, "acerca"))
        assert f"Los datos están en {donde}{final} El programa no necesita internet." in acerca
        assert ("Los datos están en este computador" in acerca) == aqui


# ---------------------------------------------------------------------------------------------------------- corregir
def test_corregir_dice_que_un_pago_de_creditos_anulado_no_se_restaura(admin, cajero):
    """La ayuda daba a entender que todo lo anulado se restaura. Un pago de créditos anulado (completo o abono) no
    vuelve: se registra de nuevo desde Cartera (movimientos.razon_no_restaurable); tampoco la entrega del cierre."""
    for cliente in (admin, cajero):
        texto = re.sub(r"\s+", " ", _articulo(cliente.get("/ayuda/corregir").text, "corregir"))
        assert "Si lo anuló por error, ábralo y haga clic en «Restaurar». Un pago de créditos anulado, completo o " \
               "abono, no se restaura" in texto
        assert "Regístrelo de nuevo desde" in texto and 'href="/cartera"' in texto
        assert "La entrega del cierre tampoco: se registra de nuevo al cerrar la caja de ese día." in texto


def test_corregir_no_dice_que_nada_se_borra_y_nombra_los_botones_reales(admin, cajero):
    """Defectos del manual (17:00): decía «En el programa nada se borra.» (los soportes, un cliente sin movimientos y una
    importación deshecha sí se borran) y «confirme con «Sí, anular»», un botón que no existe: el botón dice qué anula
    («Sí, anular la guía» en el editor y en la caja, «Sí, anular el gasto» en la caja; caja.js arma 'Sí, anular ' + que)."""
    modales = (JS / "modales.js").read_text(encoding="utf-8")
    caja = (JS / "caja.js").read_text(encoding="utf-8")
    for cliente in (admin, cajero):
        texto = re.sub(r"\s+", " ", _articulo(cliente.get("/ayuda/corregir").text, "corregir"))
        assert "nada se borra" not in texto and "«Sí, anular»" not in texto
        assert "lo que no debía estar se anula, sin borrarlo." in texto
        assert re.findall(r"«(Sí, anular [^»]+)»", texto) == ["Sí, anular la guía", "Sí, anular el gasto"]
    assert "return 'Sí, anular la guía';" in modales
    assert "boton: 'Sí, anular ' + que" in caja and "(m.guia ? 'la guía' : 'la venta')" in caja
    assert "(esEntrega(m) ? 'la entrega' : 'el gasto')" in caja


# ---------------------------------------------------------------------------------------------------------- teclas
def _cuentas(conn):
    return conn.execute("SELECT id, nombre FROM cuentas WHERE activa = 1 ORDER BY orden, id").fetchall()


def test_teclas_de_pago_como_las_arma_la_caja(conn):
    filas = _cuentas(conn)
    assert len(filas) >= 4
    lista = ayuda_web._teclas_pago(conn)
    # cada cuenta con la tecla que tiene guardada (la que muestra Configuración › Cuentas); F4 es siempre Crédito
    guardadas = dict(conn.execute("SELECT nombre, atajo FROM cuentas WHERE activa = 1 AND atajo IS NOT NULL").fetchall())
    assert len(guardadas) >= 3
    assert {p["nombre"]: p["tecla"] for p in lista if p["nombre"] != "Crédito"} == guardadas
    assert {"tecla": "F4", "nombre": "Crédito"} in lista
    assert [p["tecla"] for p in lista] == sorted((p["tecla"] for p in lista), key=lambda t: int(t[1:]))
    # una tecla propia se respeta (F9 también); F4 (de Crédito), una repetida o ninguna: la cuenta no recibe otra
    # (R2-09), no sale en la lista y en la caja se elige con un clic
    conn.execute("UPDATE cuentas SET atajo = 'F9' WHERE id = ?", (filas[1][0],))
    conn.execute("UPDATE cuentas SET atajo = 'F4' WHERE id = ?", (filas[0][0],))
    conn.execute("UPDATE cuentas SET atajo = 'F9' WHERE id = ?", (filas[2][0],))
    conn.execute("UPDATE cuentas SET atajo = NULL WHERE id = ?", (filas[3][0],))
    teclas = {p["nombre"]: p["tecla"] for p in ayuda_web._teclas_pago(conn)}
    assert teclas == {filas[1][1]: "F9", "Crédito": "F4"}


def test_la_pistola_dice_las_teclas_de_pago(admin):
    texto = _articulo(admin.get("/ayuda").text, "pistola")
    assert '<span class="tecla">F4</span>&nbsp;Crédito' in texto
    assert '<span class="tecla">F1</span>&nbsp;' in texto


def _teclas_registradas(archivo: Path) -> set[str]:
    texto = archivo.read_text(encoding="utf-8")
    return set(re.findall(r"Atajos\.registrar\(\{\s*tecla:\s*'([^']+)'", texto))


def _cubre(h: str, clave: str) -> set[str]:
    texto = _articulo(h, clave)
    teclas = set()
    for c in re.findall(r'data-cubre="([^"]*)"', texto):
        teclas.update(c.split())
    return teclas


@pytest.mark.parametrize("archivo,tema", [
    ("caja.js", "caja"),
    ("guias.js", "guias"),
    ("movimientos.js", "movimientos"),
    ("informes.js", "informes"),
    ("clientes.js", "clientes"),
    ("cartera.js", "cartera"),
])
def test_la_ayuda_de_cada_pantalla_trae_las_teclas_que_registra(admin, archivo, tema):
    """Si una pantalla registra una tecla nueva (Atajos.registrar), su tema de ayuda tiene que decirla."""
    ruta = JS / archivo
    assert ruta.is_file(), f"{archivo} no está"
    registradas = _teclas_registradas(ruta)
    cubiertas = _cubre(admin.get("/ayuda").text, tema)
    faltan = sorted(t for t in registradas if t not in cubiertas)
    assert not faltan, f"ayuda/{tema}.html no dice: {faltan}"


def _tabla_de_teclas(h: str, titulo: str) -> str:
    texto = _articulo(h, "teclas")
    assert f">{titulo}<" in texto, titulo
    tabla = texto[texto.index(f">{titulo}<"):]
    return tabla[:tabla.index("</table>")]


@pytest.mark.parametrize("archivo,titulo", [("cartera.js", "En Cartera"), ("clientes.js", "En Clientes")])
def test_teclas_rapidas_trae_cartera_y_clientes(admin, cajero, permisos, archivo, titulo):
    """«Teclas rápidas» no tenía Cartera ni Clientes. Las dos pantallas son de todos (también del cajero sin casillas):
    llevan lo que registran (Atajos.registrar) más la lista (↑ ↓ y Enter, teclaTabla) y Esc (escDetalle)."""
    permisos(informes=False, bancos=False, movimientos=False, cartera=False)
    for cliente in (admin, cajero):
        tabla = _tabla_de_teclas(cliente.get("/ayuda/teclas?panel=1").text, titulo)
        cubre = set()
        for c in re.findall(r'data-cubre="([^"]*)"', tabla):
            cubre.update(c.split())
        assert _teclas_registradas(JS / archivo) | {"ArrowUp", "ArrowDown", "Esc"} == cubre, cubre
        assert "Buscar un cliente" in tabla and "Enter abre el cliente" in tabla and "Cerrar el cliente" in tabla
    js = (JS / archivo).read_text(encoding="utf-8")
    assert "teclaTabla(e)" in js and "escDetalle(e)" in js and "'ArrowDown'" in js and "'Escape'" in js


def test_teclas_de_todo_el_programa_iguales_al_registro(admin):
    """La tabla «En todo el programa» lleva las teclas y las frases del registro de app.js."""
    app_js = (JS / "app.js").read_text(encoding="utf-8")
    globales = dict(re.findall(r"Atajos\.registrar\(\{ tecla: '([^']+)', descripcion: '([^']+)', grupo: 'En todo el programa'",
                               app_js))
    assert {"Ctrl+B", "Ctrl+P", "Esc"} <= set(globales)
    h = _articulo(admin.get("/ayuda").text, "teclas")
    tabla = h[h.index('data-registro="programa"'):]
    tabla = tabla[:tabla.index("</table>")]
    for tecla, descripcion in globales.items():
        assert f'data-cubre="{tecla}"' in tabla, tecla
        assert descripcion in tabla, descripcion


# ---------------------------------------------------------------------------------------------------------- robustez
def test_un_tema_con_error_no_tumba_la_ayuda(admin, plantillas):
    admin.get("/ayuda")                                   # los temas reales ya quedaron en memoria
    (plantillas / "ayuda" / "guias.html").write_text(
        '{% extends "ayuda.html" %}{% block tema %}{{ nada.que.no_existe() }}{% endblock %}', encoding="utf-8")
    r = admin.get("/ayuda")
    assert r.status_code == 200
    # queda la frase corta del tema
    assert "Encontrar una guía por su número" in _articulo(r.text, "guias")


def test_un_tema_nuevo_aparece_sin_reiniciar(admin, plantillas):
    admin.get("/ayuda")
    (plantillas / "ayuda" / "cartera.html").write_text(
        '{% extends "ayuda.html" %}{% block tema %}<p>Texto nuevo de cartera.</p>{% endblock %}', encoding="utf-8")
    assert "Texto nuevo de cartera." in _articulo(admin.get("/ayuda").text, "cartera")
    assert "Texto nuevo de cartera." in admin.get("/ayuda/cartera?panel=1").text


# ---------------------------------------------------------------------------------------------------------- reglas
PROHIBIDO_JS = ("confirm(", "alert(", "prompt(", "window.open", "_blank", "innerHTML", "toISOString", "fetch(",
                "http://", "https://")


@pytest.mark.parametrize("nombre", ["ayuda.js", "config_copias.js", "config_historial.js"])
def test_js_sin_lo_prohibido(nombre):
    texto = (JS / nombre).read_text(encoding="utf-8")
    texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)                  # sin comentarios
    texto = re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", texto)
    for p in PROHIBIDO_JS:
        assert p not in texto, f"{nombre}: {p}"


# Decisiones 8 y 16 del glosario en lo que ve la persona: «entrar» (nunca «ingresar» ni «iniciar sesión») y «haga clic»
# o «presione» (no «oprima»). Sin los comentarios de las fuentes; los nombres de rutas y funciones no son texto.
PALABRAS_VIEJAS = re.compile(r"(?i)\boprim\w*|\bingres(ar|e)\b|iniciar sesi[oó]n")
FUENTES_DE_COPIAS = ["templates/config/_copias.html", "templates/config/_historial.html", "templates/ayuda.html",
                     "static/js/config_copias.js", "static/js/config_historial.js", "static/js/ayuda.js",
                     *sorted(f"templates/ayuda/{p.name}" for p in TEMAS_DIR.glob("*.html"))]


@pytest.mark.parametrize("archivo", FUENTES_DE_COPIAS)
def test_lo_que_ve_la_persona_con_las_palabras_del_glosario(archivo):
    texto = (RAIZ / "app" / archivo).read_text(encoding="utf-8")
    texto = re.sub(r"\{#.*?#\}|<!--.*?-->|/\*.*?\*/", "", texto, flags=re.S)
    texto = re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", texto)
    viejo = PALABRAS_VIEJAS.search(texto)
    assert not viejo, f"{archivo}: {viejo.group(0)}"


# Guía de redacción del manual (docs/manual/GUIA-DE-REDACCION.md, apartado 4): lo que la persona hace con la pistola se
# dice siempre con el mismo verbo que en el manual, «pase la pistola por la guía»; nunca «dispare», «escanee la guía»,
# «lea la guía» ni «el lector» (R2-01). Que el programa «lee» el código de barras sí se puede decir.
PISTOLA_OTRO_VERBO = re.compile(
    r"(?i)\bdispar\w*"                                                            # dispare la pistola
    r"|\bescane\w*\s+(?:\w+\s+){0,2}?gu[ií]as?\b"                                 # escanee la guía
    r"|\blector(?:es)?\b"                                                         # el lector (es la pistola)
    r"|\b(?:lea|lean|lee|leer)\s+(?:de\s+una\s+vez\s+)?(?:(?:la|las|una|otra|cada|esa|esta)\s+)?gu[ií]as?\b"
    r"|\bleerlas?\b|\bgu[ií]as?\s+le[ií]das?\b")                                  # al leerlas, la guía leída
PASAR_LA_PISTOLA = re.compile(r"(?i)\bpas(?:e|a|ar)\s+(?:de\s+una\s+vez\s+)?la\s+pistola\s+por\b")
# Los temas que dicen qué hacer con la pistola
TEMAS_CON_PISTOLA = ["pistola", "credito", "guias", "cartera", "clientes", "buscar"]


def _visible(h: str) -> str:
    """El texto que se ve: sin etiquetas ni sus atributos (data-palabras son palabras para el buscador)."""
    h = re.sub(r"<(script|style)\b.*?</\1>", " ", h, flags=re.S)
    texto = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h)))
    return re.sub(r"([(«])\s+", r"\1", re.sub(r"\s+([,.;:)»])", r"\1", texto)).strip()


def _texto_del_tema(h: str, clave: str) -> str:
    return _visible(_articulo(h, clave).split(">", 1)[1])


def test_la_pistola_se_pasa_por_la_guia(admin, cajero, permisos, monkeypatch):
    """R2-01: «En Caja del día, pase la pistola por la guía», no «dispare la pistola»; y el mismo verbo en cada tema que
    dice qué hacer con la pistola, para la administradora y para el cajero, con sus casillas o sin ellas."""
    paginas = {"administradora": admin.get("/ayuda").text, "cajero": cajero.get("/ayuda").text}
    permisos(informes=False, bancos=False, movimientos=False, cartera=False)
    paginas["cajero sin casillas"] = cajero.get("/ayuda").text
    for quien, h in paginas.items():
        texto = _visible(_region(h))
        viejo = PISTOLA_OTRO_VERBO.search(texto)
        assert not viejo, f"{quien}: «{viejo.group(0)}» en «…{texto[max(0, viejo.start() - 70):viejo.end() + 50]}…»"
        for clave in TEMAS_CON_PISTOLA:
            assert PASAR_LA_PISTOLA.search(_texto_del_tema(h, clave)), f"{quien}: {clave} no dice «pase la pistola por»"
    pasos = re.search(r"<ol>(.*?)</ol>", _articulo(paginas["administradora"], "pistola"), re.S).group(1)
    primero = _visible(re.findall(r"<li>(.*?)</li>", pasos, re.S)[0])
    assert primero.startswith("En Caja del día, pase la pistola por la guía."), primero
    # La frase corta de cada tema (la que sale si su plantilla no se puede armar) usa el mismo verbo
    monkeypatch.setattr(ayuda_web, "textos_de_temas", lambda contexto: {})
    cortas = admin.get("/ayuda").text
    viejo = PISTOLA_OTRO_VERBO.search(_visible(_region(cortas)))
    assert not viejo, f"frase corta: «{viejo.group(0)}»"
    assert PASAR_LA_PISTOLA.search(_texto_del_tema(cortas, "pistola"))


def test_las_pantallas_tambien_dicen_pase_la_pistola():
    """Defectos del manual (17:00): R2-01 valía para la ayuda, pero las pantallas decían «Escanee o escriba la guía»,
    «Escanee una guía con la pistola…», «Lea la guía con la pistola…» y «Con la pistola, lea la guía…» («escáner» es
    el aparato que copia documentos). Ahora todo lo que se ve usa el verbo del manual (sin contar los comentarios ni
    las palabras con que busca el buscador de la ayuda)."""
    hallados = []
    for archivo in sorted(PLANTILLAS.rglob("*.html")) + sorted(JS.glob("*.js")):
        texto = archivo.read_text(encoding="utf-8")
        if archivo.suffix == ".html":
            texto = re.sub(r"\{#.*?#\}|<!--.*?-->", " ", texto, flags=re.S)
            texto = re.sub(r"'palabras':\s*'[^']*'", " ", texto)
        texto = re.sub(r"(?m)(^|\s)//.*$", " ", re.sub(r"/\*.*?\*/", " ", texto, flags=re.S))
        otros = r"\b[Ee]scanee\b|\bvuelva\s+a\s+leer\w*|\bleer\s+con\s+la\s+pistola\b"   # «vuelva a leerlo»
        for m in [*PISTOLA_OTRO_VERBO.finditer(texto), *re.finditer(otros, texto)]:
            hallados.append(f"{archivo.name}: «{m.group(0)}»")
    assert not hallados, hallados
    caja = (PLANTILLAS / "caja.html").read_text(encoding="utf-8")
    assert caja.count('placeholder="Pase la pistola o escríbala"') == 2           # el campo «Guía» de la caja es angosto
    assert 'placeholder="Pase la pistola o escriba la guía"' in (PLANTILLAS / "guias.html").read_text(encoding="utf-8")
    assert "'Pase la pistola por la guía o escríbala y presione Enter." in (JS / "caja.js").read_text(encoding="utf-8")


def test_css_de_la_ayuda_solo_con_variables():
    texto = (CSS / "paginas" / "ayuda.css").read_text(encoding="utf-8")
    sin_comentarios = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", sin_comentarios)
    assert not re.search(r"\b(rgba?|hsla?)\(", sin_comentarios)
    assert "http" not in sin_comentarios and "@import" not in sin_comentarios


def test_plantillas_de_temas_sin_lo_prohibido():
    archivos = sorted(TEMAS_DIR.glob("*.html"))
    assert len(archivos) >= 20
    for archivo in archivos:
        texto = archivo.read_text(encoding="utf-8")
        for p in ("style=", "_blank", "window.open", "http://", "https://", "!"):
            if p == "!":
                # sin signos de exclamación en el texto (las plantillas no usan ! de Jinja)
                sin_codigo = re.sub(r"\{[%{#].*?[%}#]\}", "", texto, flags=re.S)
                assert "¡" not in sin_codigo and "!" not in sin_codigo, archivo.name
            else:
                assert p not in texto, f"{archivo.name}: {p}"
