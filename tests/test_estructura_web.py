"""Pruebas de la estructura de la capa web (docs/ESTRUCTURA.md): inventario de rutas por area, registro automatico
de los routers, contrato de render() para las plantillas y menu segun el rol.

Inventario: cada modulo de app/web con rutas tiene su archivo tests/rutas/<modulo>.txt (METODO RUTA funcion). Quien
agrega, quita o mueve una ruta cambia el archivo de su modulo (asi varias personas pueden trabajar a la vez sin chocar
en un mismo archivo de pruebas) y la tabla de su area en docs/ESTRUCTURA.md, seccion 3 (la guia no promete rutas que
no existen ni calla las que hay).
"""
from __future__ import annotations

import importlib
import re
import sys
from datetime import date
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import __version__, main
from app.config import BASE_DIR
from app.web import comun

CONTRATO = {"usuario", "es_admin", "menu", "pagina", "titulo", "negocio", "hoy", "ahora", "version", "permisos",
            "copia"}
CARPETA_RUTAS = Path(__file__).parent / "rutas"
PERMISOS_COMPLETOS = {"informes": True, "bancos": True, "movimientos": True, "cartera": True}

MENU_ADMIN = [
    ("Operación", [("inicio", "Inicio", "/", "inicio"), ("caja", "Caja del día", "/caja", "caja"),
                   ("guias", "Buscar guía", "/guias", "guia"), ("cartera", "Cartera", "/cartera", "cartera")]),
    ("Libros", [("movimientos", "Movimientos", "/movimientos", "movimientos"),
                ("cuentas", "Bancos y Nequi", "/cuentas", "banco"), ("clientes", "Clientes", "/clientes", "clientes"),
                ("informes", "Informes", "/informes", "informes")]),
    ("Administración", [("importar", "Importar Excel", "/importar", "importar"),
                        ("configuracion", "Configuración", "/configuracion", "configuracion"),
                        ("ayuda", "Ayuda", "/ayuda", "ayuda")]),
]


def _rutas(rutas, prefijo=""):
    for r in rutas:
        incluido = getattr(r, "original_router", None)     # routers incluidos (FastAPI los guarda aparte)
        if incluido is not None:
            yield from _rutas(incluido.routes, prefijo + r.include_context.prefix)
        elif getattr(r, "methods", None) and getattr(r, "endpoint", None):
            for metodo in r.methods - {"HEAD"}:
                yield metodo, prefijo + r.path, f"{r.endpoint.__module__.removeprefix('app.web.')}.{r.endpoint.__name__}"


def _menu(menu) -> list:
    return [(g["grupo"], [(i["clave"], i["titulo"], i["url"], i["icono"]) for i in g["items"]]) for g in menu]


def _inventario() -> dict[str, set[tuple[str, str, str]]]:
    """{modulo: {(metodo, ruta, funcion)}} segun tests/rutas/*.txt (lineas «METODO RUTA funcion»; # comenta)."""
    salida: dict[str, set] = {}
    for archivo in sorted(CARPETA_RUTAS.glob("*.txt")):
        filas = salida.setdefault(archivo.stem, set())
        for n, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), 1):
            linea = linea.split("#", 1)[0].strip()
            if not linea:
                continue
            partes = linea.split()
            assert len(partes) == 3, f"{archivo.name}:{n}: use «METODO RUTA funcion»"
            filas.add(tuple(partes))
    return salida


# ---------------------------------------------------------------- rutas
def test_inventario_de_rutas_por_area(app):
    reales: dict[str, set] = {}
    for metodo, ruta, nombre in _rutas(app.router.routes):
        modulo, funcion = nombre.split(".", 1)
        reales.setdefault(modulo, set()).add((metodo, ruta, funcion))
    esperado = _inventario()
    sin_archivo = sorted(set(reales) - set(esperado))
    assert not sin_archivo, f"Modulos con rutas sin su tests/rutas/<modulo>.txt: {sin_archivo}"
    for modulo in sorted(esperado):
        faltan = sorted(esperado[modulo] - reales.get(modulo, set()))
        sobran = sorted(reales.get(modulo, set()) - esperado[modulo])
        assert not faltan and not sobran, (f"tests/rutas/{modulo}.txt no coincide con app/web/{modulo}.py. "
                                           f"En el archivo y no en el modulo: {faltan}. En el modulo y no en el "
                                           f"archivo: {sobran}")
    assert "/static" in {getattr(r, "path", None) for r in app.router.routes}


def test_sin_documentacion_automatica(app):
    assert app.docs_url is None and app.redoc_url is None and app.openapi_url is None


def test_registro_automatico_de_los_routers(tmp_path, monkeypatch):
    """create_app incluye todo modulo de app/web que defina `router` (y `publico`, sin sesion), en orden de nombre,
    sin tocar app/main.py; los modulos de apoyo no se incluyen aunque definan `router`."""
    paquete = tmp_path / "web_de_prueba"
    paquete.mkdir()
    (paquete / "__init__.py").write_text("", encoding="utf-8")
    con_router = ("from fastapi import APIRouter\nrouter = APIRouter()\n"
                  "@router.get('/{nombre}')\ndef ver():\n    return {'modulo': '{nombre}'}\n")
    for nombre in ("zeta", "alfa", *main.MODULOS_DE_APOYO):
        (paquete / f"{nombre}.py").write_text(con_router.replace("{nombre}", nombre), encoding="utf-8")
    (paquete / "sin_rutas.py").write_text("X = 1\n", encoding="utf-8")
    (paquete / "abierto.py").write_text(
        "from fastapi import APIRouter\npublico = APIRouter()\nrouter = APIRouter()\n"
        "@publico.get('/abierto')\ndef ver():\n    return {}\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        modulo = importlib.import_module("web_de_prueba")
        nombres = [m.__name__.rsplit(".", 1)[1] for m in main.modulos_con_rutas(modulo)]
        assert nombres == ["abierto", "alfa", "zeta"]
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        main.incluir_routers(app, modulo)
        rutas = [ruta for _, ruta, _ in _rutas(app.router.routes)]
        assert rutas == ["/abierto", "/alfa", "/zeta"]
        assert TestClient(app).get("/zeta").json() == {"modulo": "zeta"}
    finally:
        for nombre in [n for n in sys.modules if n == "web_de_prueba" or n.startswith("web_de_prueba.")]:
            del sys.modules[nombre]


def test_los_modulos_reales_se_registran_en_orden():
    from app import web

    nombres = [m.__name__.rsplit(".", 1)[1] for m in main.modulos_con_rutas(web)]
    assert nombres == sorted(nombres)
    assert not set(nombres) & set(main.MODULOS_DE_APOYO)
    assert {"sesion", "caja", "admin", "importar", "ayuda", "copias", "historial", "muestra"} <= set(nombres)
    assert set(main.MODULOS_DE_APOYO) == {"comun", "deps", "errores", "seguridad", "subidas"}


def test_cada_modulo_web_esta_en_la_documentacion():
    """docs/ESTRUCTURA.md dice de que area es cada archivo de app/web (tabla «Qué archivo es de qué área»)."""
    from app import web

    texto = (BASE_DIR / "docs" / "ESTRUCTURA.md").read_text(encoding="utf-8")
    assert "Qué archivo es de qué área" in texto
    for m in main.modulos_con_rutas(web):
        nombre = m.__name__.rsplit(".", 1)[1]
        assert f"app/web/{nombre}.py" in texto, nombre


def _sin_nombres(ruta: str) -> str:
    """/api/cuentas/{cuenta_id}/extracto y /api/cuentas/{id}/extracto son la misma ruta."""
    return re.sub(r"\{[^}]*\}", "{}", ruta)


def test_las_tablas_de_rutas_de_la_documentacion_son_las_del_inventario():
    """Cada ruta del inventario está en la tabla de su área en docs/ESTRUCTURA.md (sección 3), con su módulo y su
    función, y toda ruta que nombra el documento («`POST /api/...`») existe: la guía no promete rutas que se fueron."""
    texto = (BASE_DIR / "docs" / "ESTRUCTURA.md").read_text(encoding="utf-8")
    inventario = _inventario()
    faltan = [f"{m} {r} ({modulo})" for modulo, filas in inventario.items() for m, r, f in sorted(filas)
              if f"| `{m} {r}` | `{modulo}.py` | `{f}` |" not in texto]
    assert not faltan, f"Rutas que faltan en las tablas de docs/ESTRUCTURA.md: {faltan}"
    existentes = {(m, _sin_nombres(r)) for filas in inventario.values() for m, r, _ in filas}
    existentes.add(("GET", "/static/{}"))
    patrones = [(m, re.compile(re.escape(r).replace(r"\{\}", "[^/]+") + "$")) for m, r in existentes]

    def existe(metodo: str, ruta: str) -> bool:      # también una dirección de verdad: /caja/mes → /caja/{fecha}
        return (metodo, _sin_nombres(ruta)) in existentes or any(m == metodo and p.match(ruta) for m, p in patrones)

    nombradas = re.findall(r"`(GET|POST|PUT|DELETE|PATCH) (/[^`\s?#]*)", texto)
    assert len(nombradas) > 190
    sobran = sorted({f"{m} {r}" for m, r in nombradas if "*" not in r and not existe(m, r)})
    assert not sobran, f"docs/ESTRUCTURA.md nombra rutas que no existen: {sobran}"


def test_las_pruebas_que_nombra_la_documentacion_existen():
    """Defectos del manual (17:00): la sección 3 nombraba pruebas que no existen (test_cartera_pantalla_abonos.py,
    test_caja_abonos.py…) y callaba otras (test_cartera_cierres.py…); la 10.12 decía que abonos.quitar_parte servía
    para «deshacer una unión de Depurar», pero Depurar no crea partes y nadie la usaba: se quitó. Cada archivo de
    pruebas que nombra docs/ESTRUCTURA.md existe y cada uno de tests/ está nombrado en algún lugar del documento."""
    from app.services import abonos

    texto = (BASE_DIR / "docs" / "ESTRUCTURA.md").read_text(encoding="utf-8")
    carpeta = Path(__file__).parent
    nombradas = set(re.findall(r"\btest_[a-z0-9_]+\.py\b", texto))
    existen = {p.name for p in carpeta.glob("test_*.py")}
    sobran, faltan = sorted(nombradas - existen), sorted(existen - nombradas)
    assert not sobran, f"docs/ESTRUCTURA.md nombra pruebas que no existen: {sobran}"
    assert not faltan, f"Pruebas que docs/ESTRUCTURA.md no nombra: {faltan}"
    cartera = texto[texto.index("### 3.5 Cartera y Clientes"):]
    assert "`test_cartera_cierres.py`" in cartera[:cartera.index("Rutas (")]
    assert not hasattr(abonos, "quitar_parte") and "quitar_parte" not in texto


# ---------------------------------------------------------------- menu
def test_menu_del_administrador():
    admin = {"id": 1, "usuario": "admin", "nombre": "Admin", "rol": "admin"}
    menu = comun.menu_para(admin, "caja")
    assert _menu(menu) == MENU_ADMIN
    activos = [i["clave"] for g in menu for i in g["items"] if i["activo"]]
    assert activos == ["caja"]
    assert all(set(i) == {"clave", "titulo", "url", "icono", "activo"} for g in menu for i in g["items"])


def test_menu_del_cajero_y_sin_sesion():
    cajero = {"id": 2, "usuario": "cajero", "nombre": "Cajero", "rol": "cajero"}
    menu = _menu(comun.menu_para(cajero, "inicio"))
    esperado = [(g, [i for i in items if i[0] != "importar"]) for g, items in MENU_ADMIN]
    assert menu == esperado
    assert comun.menu_para(None, "inicio") == []
    assert comun.puede_ver(cajero, "caja") and not comun.puede_ver(cajero, "importar")
    assert not comun.puede_ver(None, "caja")


def test_el_menu_se_recorre_en_jinja():
    menu = comun.menu_para({"id": 1, "usuario": "a", "nombre": "A", "rol": "admin"}, "ayuda")
    plantilla = comun.templates.env.from_string(
        "{% for g in menu %}{{ g.grupo }}:{% for i in g.items %}{{ i.clave }}{% if i.activo %}*{% endif %},"
        "{% endfor %}{{ g['items']|length }};{% endfor %}")
    texto = plantilla.render(menu=menu)
    assert texto.startswith("Operación:inicio,caja,guias,cartera,4;")
    assert texto.endswith("Administración:importar,configuracion,ayuda*,3;")
    assert comun.templates.env.from_string("{{ menu|tojson }}").render(menu=menu).startswith('[{"grupo": "Operaci')


def test_titulos_de_las_pantallas():
    assert comun.titulo_de("caja") == "Caja del día" and comun.titulo_de("cuentas") == "Bancos y Nequi"
    assert comun.titulo_de("login") == "Entrar" and comun.titulo_de("error") == "Algo salió mal"


# ---------------------------------------------------------------- contrato de render()
def test_contrato_en_una_pantalla(admin):
    r = admin.get("/ayuda")
    assert r.status_code == 200 and r.template.name == "ayuda.html"
    ctx = r.context
    assert CONTRATO <= set(ctx)
    assert ctx["usuario"] == {"id": ctx["usuario"]["id"], "usuario": "admin", "nombre": "Administradora",
                              "rol": "admin"}
    assert ctx["es_admin"] is True and ctx["pagina"] == "ayuda" and ctx["titulo"] == "Ayuda"
    assert ctx["negocio"] == "Prontoenvíos Pasto" and ctx["hoy"] == date.today().isoformat()
    assert ctx["negocio"]["nombre"] == "Prontoenvíos Pasto" and ctx["negocio"]["nit"] == ""
    assert ctx["version"] == __version__ and ctx["permisos"] == PERMISOS_COMPLETOS
    assert isinstance(ctx["menu"], list) and ctx["menu"]


def test_contrato_en_todas_las_pantallas(admin):
    for ruta, pagina in (("/", "inicio"), ("/caja", "caja"), ("/caja/2026-03-10", "caja"), ("/guias", "guias"),
                         ("/cartera", "cartera"), ("/movimientos", "movimientos"), ("/cuentas", "cuentas"),
                         ("/clientes", "clientes"), ("/informes", "informes"), ("/importar", "importar"),
                         ("/configuracion", "configuracion"), ("/ayuda", "ayuda"),
                         ("/imprimir/caja/2026-03-10", "imprimir_caja")):
        r = admin.get(ruta)
        assert r.status_code == 200, ruta
        assert CONTRATO <= set(r.context), ruta
        assert r.context["pagina"] == pagina and r.context["titulo"] == comun.titulo_de(pagina), ruta


def test_contrato_sin_sesion(app, admin):
    c = TestClient(app)
    ctx = c.get("/login").context
    assert CONTRATO <= set(ctx)
    assert ctx["usuario"] is None
    assert ctx["usuario_escrito"] == "" and ctx["es_admin"] is False and ctx["menu"] == []
    assert ctx["pagina"] == "login" and ctx["titulo"] == "Entrar"
    ctx = c.get("/no-existe", headers={"Accept": "text/html"}).context
    assert CONTRATO <= set(ctx) and ctx["usuario"] is None and ctx["pagina"] == "error"


def test_contrato_del_cajero(cajero):
    ctx = cajero.get("/ayuda").context
    assert ctx["es_admin"] is False and ctx["usuario"]["rol"] == "cajero"
    assert cajero.get("/importar", follow_redirects=False).status_code == 303


def test_contrato_menu_en_grupos(app, admin):
    """El menu va siempre con el formato del contrato (grupos con sus opciones), sin el formato de tuplas anterior."""
    usuario = {"id": 1, "usuario": "admin", "nombre": "Administradora", "rol": "admin"}
    pedido = Request({"type": "http", "app": app, "method": "GET", "path": "/caja", "headers": [],
                      "query_string": b""})
    pedido.state.usuario = usuario
    ctx = comun.contexto_base(pedido, "caja", comun.titulo_de("caja"))
    assert ctx["menu"] == comun.menu_para(usuario, "caja")
    assert {k: ctx[k] for k in ("pagina", "titulo", "negocio", "es_admin")} == {
        "pagina": "caja", "titulo": "Caja del día", "negocio": "Prontoenvíos Pasto", "es_admin": True}


def test_copia_de_seguridad_en_el_contrato(app, admin):
    """`copia`: la ultima copia de seguridad (pie de la barra lateral y del ingreso), con hoy / ayer / fecha."""
    import os
    import time
    from datetime import datetime, timedelta

    carpeta = app.state.settings.respaldos_dir
    for p in carpeta.glob("contabilidad_*.db"):
        p.unlink()
    assert admin.get("/ayuda").context["copia"] is None
    assert "Sin copia de seguridad" in admin.get("/ayuda").text

    def copia(momento: datetime, nombre: str):
        p = carpeta / f"contabilidad_{nombre}_manual.db"
        p.write_bytes(b"")
        os.utime(p, (momento.timestamp(), momento.timestamp()))
        os.utime(carpeta, None)          # como al crear o borrar una copia: la carpeta cambia

    ahora = datetime.now().replace(microsecond=0)
    hace_tres = ahora - timedelta(days=3)
    copia(hace_tres, "a")
    c = admin.get("/ayuda").context["copia"]
    assert c["momento"] == hace_tres.strftime("%Y-%m-%d %H:%M:%S") and c["al_dia"] is False
    assert c["texto"].startswith(f"{hace_tres.day} ") and ("a. m." in c["texto"] or "p. m." in c["texto"])
    time.sleep(0.02)
    copia(ahora, "b")
    c = admin.get("/ayuda").context["copia"]
    assert c["al_dia"] is True and c["texto"].startswith("hoy, ")
    h = admin.get("/ayuda").text
    assert "Copia de seguridad</strong>" in h and "Hoy, " in h
    assert f"Copia de seguridad: <time datetime=\"{c['momento']}\">hoy, " in TestClient(app).get("/login").text


def test_sin_variables_de_las_plantillas_anteriores(admin):
    """La compatibilidad con el base.html y el login.html anteriores se retiro: ni `activo`, ni `descripcion_negocio`,
    ni `hoy_largo`, ni el menu en tuplas, ni `usuario` como lo escrito en el ingreso."""
    ctx = admin.get("/ayuda").context
    assert not {"activo", "descripcion_negocio", "hoy_largo"} & set(ctx)
    assert all(isinstance(g, dict) and "items" in g for g in ctx["menu"])
    assert not hasattr(comun, "plantilla_contiene") and not hasattr(comun, "_menu_anterior")
    assert not hasattr(comun, "MARCA_BASE_ANTERIOR") and not hasattr(comun, "MARCA_LOGIN_ANTERIOR")
