"""Inicio: la página (app/templates/inicio.html, js/inicio.js, css/paginas/inicio.css).

La página llega con los datos del tablero ya puestos (sin esperar a /api/tablero) y con solo las secciones que la
persona puede ver; las reglas de las plantillas y del JavaScript de la base valen también aquí.
"""
from __future__ import annotations

import json
import re

from app.config import APP_DIR
from app.services import tablero

PLANTILLA = APP_DIR / "templates" / "inicio.html"
JS = APP_DIR / "static" / "js" / "inicio.js"
CSS = APP_DIR / "static" / "css" / "paginas" / "inicio.css"
DISENO_26 = """.hoy-cabeza { display: flex; align-items: center; gap: var(--e-3); margin-bottom: var(--e-4); }
.hoy-cabeza h2 { font-size: var(--t-16); line-height: var(--l-16); font-weight: 700; }
.hoy-cabeza .fin { margin-left: auto; display: flex; gap: var(--e-2); }
.inicio .franja > div { flex: 1 1 0; }
.inicio .franja > .franja-final { flex: 0 0 auto; padding-right: 0; }"""


def _datos(html: str) -> dict | None:
    m = re.search(r'<script type="application/json" id="datos-inicio">(.*?)</script>', html, re.S)
    assert m, "la página no trae los datos del tablero"
    return json.loads(m.group(1))


def _sin_comentarios(texto: str) -> str:
    texto = re.sub(r"\{#.*?#\}", "", texto, flags=re.S)
    return re.sub(r"<!--.*?-->", "", texto, flags=re.S)


def test_pagina_con_los_datos_ya_puestos(admin):
    r = admin.get("/")
    assert r.status_code == 200
    h = r.text
    assert '<main class="pagina inicio"' in h
    assert "css/paginas/inicio.css" in h and "js/inicio.js" in h
    datos = _datos(h)
    assert datos["dia"]["estado"] == "sin_abrir" and datos["puesta_en_marcha"]["total"] == 7
    for seccion in ('id="t-hoy"', 'id="t-pendientes"', 'id="t-mes"', 'id="t-grafica"', 'id="t-saldos"',
                    'id="t-deben"', 'id="t-gastos"', 'id="t-puesta"'):
        assert seccion in h, seccion


def test_cajero_sin_informes_ve_el_dia_y_sus_pendientes(cajero, permisos):
    permisos(informes=False)
    h = cajero.get("/").text
    datos = _datos(h)
    assert datos["mes"] is None and datos["puesta_en_marcha"] is None
    assert 'id="t-hoy"' in h and 'id="t-pendientes"' in h
    for seccion in ('id="t-mes"', 'id="t-grafica"', 'id="t-saldos"', 'id="t-deben"', 'id="t-gastos"',
                    'id="t-puesta"'):
        assert seccion not in h, seccion


def test_cajero_con_informes_sin_bancos_ni_cartera(cajero, permisos):
    permisos(bancos=False, cartera=False)
    h = cajero.get("/").text
    assert 'id="t-mes"' in h and 'id="t-grafica"' in h and 'id="t-gastos"' in h
    assert 'id="t-saldos"' not in h and 'id="t-deben"' not in h and 'id="t-puesta"' not in h


def test_accesos_de_siempre_y_bienvenida_del_primer_dia(admin, cajero, permisos):
    """Se conservan los accesos de la pantalla anterior (caja de hoy, buscar guía, cobrar un crédito) y la bienvenida
    con pasos cuando la base no tiene movimientos; el enlace a Importar de la bienvenida es solo de la administradora."""
    h = admin.get("/").text
    assert 'href="/guias"' in h and 'href="/cartera"' in h and 'href="/caja"' in h
    assert 'id="t-empezar"' in h and "Abra la caja de hoy" in h and 'href="/importar"' in h
    assert _datos(h)["total_movimientos"] == 0
    permisos(informes=False)
    h = cajero.get("/").text
    assert 'href="/guias"' in h and 'href="/cartera"' in h
    assert 'id="t-empezar"' in h and 'href="/importar"' not in h


def test_marcar_un_paso_con_el_teclado_no_pierde_el_foco():
    """Probado con Enter real: «Marcar como hecho» con :disabled mientras guarda perdía el foco (se iba a BODY, al
    principio de la página). Va con aria-disabled (marcarPaso ya no repite si está ocupado) y, si con ese paso la
    puesta en marcha queda completa y se esconde, el foco pasa al contenido como con «Ocultar»."""
    plantilla = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    boton = re.search(r'<button[^>]*@click="[^"]*marcarPaso\(p\)"[^>]*>', plantilla, re.S)
    assert boton, "falta el botón de marcar el paso"
    assert ":disabled=" not in boton.group(0) and ":aria-disabled=" in boton.group(0)
    js = JS.read_text(encoding="utf-8")
    marcar = js[js.index("async marcarPaso("):js.index("async ocultarPuesta(")]
    assert "if (this.pasoOcupado) return;" in marcar and "if (!this.verPuesta) this.enfocarContenido();" in marcar


def _apertura(plantilla: str, titulo: str) -> str:
    """La etiqueta de apertura de la sección con aria-labelledby=titulo."""
    m = re.search(r'<section[^>]*aria-labelledby="%s"[^>]*>' % titulo, plantilla, re.S)
    assert m, titulo
    return m.group(0)


def test_cada_parte_se_ve_segun_los_permisos_que_traen_los_datos():
    """Revisión: con Inicio abierto, la administradora le quita al cajero «informes», «bancos» o «cartera»; la siguiente
    actualización trae esas partes vacías y la pantalla afirmaba «No hay cuentas activas», «No hay créditos por
    cobrar», «Sin movimientos en los últimos 30 días»: falso. Cada parte va atada a lo que dicen los datos (y si su
    cálculo falló, tampoco se muestra vacía: sale el aviso de lo que no se pudo calcular)."""
    plantilla = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    assert "verParte('serie')" in _apertura(plantilla, "t-grafica")
    assert "verParte('saldos')" in _apertura(plantilla, "t-saldos")
    assert "verParte('cartera')" in _apertura(plantilla, "t-deben")
    assert "verParte('mes')" in _apertura(plantilla, "t-gastos")
    pie = re.search(r'<p class="inicio-pie"[^>]*>', plantilla).group(0)
    assert "permisos.informes" in pie
    js = JS.read_text(encoding="utf-8")
    ver = js[js.index("verParte(nombre)"):js.index("get textoFallas()")]
    for permiso in ("informes", "bancos", "cartera"):
        assert permiso in ver
    assert "textoFallas" in plantilla


def test_arriba_hoy_pendientes_y_el_mes_luego_la_puesta_en_marcha():
    """Revisión: a 1366×697 la puesta en marcha (siete renglones) iba entre «Hoy» y «Pendientes» y dejaba los
    pendientes y el mes fuera de la vista. El diseño (libro/NOTAS.md): «arriba se ven Hoy, Pendientes y el mes»."""
    plantilla = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    orden = [plantilla.index(f'id="{x}"') for x in ("t-hoy", "t-pendientes", "t-mes", "t-puesta", "t-grafica")]
    assert orden == sorted(orden)


def test_actualizar_a_mano_mientras_actualiza_solo_no_se_pierde():
    """Revisión: «Actualizar» con una actualización de fondo en curso quedaba como de fondo: sin «Cifras
    actualizadas», sin aviso si fallaba y sin el diálogo de la sesión vencida."""
    js = JS.read_text(encoding="utf-8")
    actualizar = js[js.index("async actualizar(manual = false)"):js.index("poner(datos) {")]
    assert "if (manual && this.enCurso !== 'manual') this.otraVez = 'manual';" in actualizar
    assert "this.actualizar(otra === 'manual')" in actualizar


def test_doble_clic_no_deshace_lo_que_acaba_de_hacer():
    """Revisión (Edge real, doble clic con el ratón): «Marcar como hecho» guardaba dos veces. La respuesta llega antes
    del segundo clic, el botón ya dice «Marcar como pendiente» y el segundo clic lo devolvía: el paso quedaba como
    estaba, con dos renglones en la bitácora. El segundo clic de un doble clic ($event.detail 2) no cuenta; con el
    teclado detail es 0."""
    plantilla = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    marcar = re.search(r'<button[^>]*marcarPaso\(p\)[^>]*>', plantilla, re.S).group(0)
    assert '@click="$event.detail < 2 && marcarPaso(p)"' in marcar
    actualizar = re.search(r'<button[^>]*inicio-actualizar[^>]*>', plantilla, re.S).group(0)
    assert "$event.detail < 2 &&" in actualizar
    vista = re.search(r'<button[^>]*cambiarVista\(\)[^>]*>', plantilla, re.S).group(0)
    assert "$event.detail < 2 &&" in vista


def test_la_nota_de_la_cuenta_respeta_el_nuevo_punto_de_partida_y_dice_saldo_inicial():
    """PE-29 (pedido de Bancos y Nequi): si la última verificación se tomó como nuevo punto de partida, el saldo inicial
    ya es lo que mostraba el banco y el programa coincide; la nota decía «Diferencia de $ 734.500 al verificar el 5 dic»
    y hacía buscar un error que no existe (visto en Edge con los datos de prueba). Ahora dice el saldo inicial nuevo
    antes de mirar la diferencia. Y decisión 1 del glosario: «saldo inicial», nunca «saldo de partida»."""
    js = JS.read_text(encoding="utf-8")
    nota = re.sub(r"/\*.*?\*/|//[^\n]*", "", js[js.index("notaCuenta(c) {"):js.index("cuadreCuenta(c) {")], flags=re.S)
    assert "'Sin saldo inicial'" in nota and "partida de" not in nota
    punto = nota.index("if (v.punto_partida) return `Saldo inicial de ${pesos(c.saldo_inicial || 0)} desde el "
                       "${fechaBreve(c.fecha_saldo_inicial)}`;")
    assert punto < nota.index("Diferencia de") and punto > nota.index("if (v && v.fecha)")
    assert "`Saldo inicial de ${pesos(c.saldo_inicial || 0)} el ${fechaBreve(c.fecha_saldo_inicial)}`" in nota


def test_la_pagina_aguanta_que_el_tablero_falle(admin, monkeypatch):
    def roto(*a, **k):
        raise RuntimeError("base dañada")

    monkeypatch.setattr(tablero, "calcular", roto)
    r = admin.get("/")
    assert r.status_code == 200 and _datos(r.text) is None          # la pantalla lo pide y muestra «Reintentar»
    assert 'id="t-hoy"' in r.text


def test_reglas_de_la_plantilla():
    texto = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    assert not re.search(r"[\s:]style\s*=", texto) and "<style" not in texto
    assert "_blank" not in texto and "window.open" not in texto
    assert not re.search(r"""(?:src|href)=["']/static/""", texto)
    assert not re.search(r"""(?:src|href)=["']https?://""", texto)
    assert re.search(r'\{%-?\s*extends\s+"base\.html"\s*-?%\}', texto)


def test_reglas_del_javascript():
    js = re.sub(r"/\*.*?\*/|//[^\n]*", "", JS.read_text(encoding="utf-8"), flags=re.S)
    for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "confirm(", "alert(", "prompt(", "fetch(",
                      "toISOString", "window.open", "_blank", "eval("):
        assert prohibido not in js, prohibido
    assert "Alpine.data('inicio'" in js and "alRecuperarFoco(" in js and "cambioDeDia(" in js


def test_hoja_de_estilos_con_la_seccion_26_del_diseno():
    css = CSS.read_text(encoding="utf-8")
    assert DISENO_26 in css
    assert ".lista-cifras li.aparte {" in css and ".comparativo .c-mes { width: 21%; }" in css
    assert "@import" not in css and not re.search(r"url\(\s*['\"]?https?:", css)
    assert not re.search(r"font-weight:\s*[5-6]00", css)
