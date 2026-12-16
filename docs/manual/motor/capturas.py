"""Capturas reales del programa para las figuras del manual.

Para cada figura: abre la pantalla en Edge sin ventana (1366 x 697, escala 2), entra con la persona que pida la
figura (escribiendo en el formulario de ingreso, como una persona), hace las acciones con teclado y ratón reales,
mide en la página dónde está cada control marcado (getBoundingClientRect) y guarda:

    <id>.png    el recorte de la pantalla, al doble de resolución
    <id>.json   tamaño, escala, recorte, letras (la más chica de todo el texto que se ve en el recorte), título de la
                página, huella del programa y las marcas (cajas y punta del puntero, ya relativas al recorte)

Las capturas de una corrida se hacen en su carpeta de trabajo y pasan a capturas\\ todas juntas, solo si todas
salieron bien: una corrida que falla no deja capturas\\ a medias. Las capturas de figuras que ya no existen se borran.

Orden: primero las figuras de etapa «primer-uso», sobre el programa vacío y en el orden en que están declaradas
(sus acciones pueden llenar y enviar los formularios del primer uso); después se cargan los datos de muestra
(datos_demo.py) y se hacen las demás.

Las rutas, los selectores y lo que se escribe pueden llevar los datos de muestra entre llaves ({hoy}, {ayer},
{cliente_credito_id}, {reporte_certipostal}…: el resumen de datos_demo, LEEME 4.6). «subir» elige archivos en un
campo de archivo sin abrir el cuadro de Windows; «permisos_cajero» deja al cajero solo con esas casillas durante la
figura (y después, todo encendido otra vez).

Una figura falla (con su nombre y la acción) si la pantalla responde con error (404, 500…), si un archivo del programa
no carga (JavaScript, CSS) o si una marca no se encuentra.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import datos_demo
from .cdp import ErrorDeNavegador, Navegador
from .contenido import PERMISOS_CAJERO, Figura, Manual
from .instalador_muestra import VENTANA as VENTANA_INSTALADOR
from .instalador_muestra import InstaladorDeMuestra, nombres_de_este_computador
from .programa import Programa
from .rutas import (CAPTURAS, DEVTOOLS_CAPTURAS, PROGRAMA, PUERTO_INSTALADOR, PUERTO_PROGRAMA, TRABAJO,
                    ErrorDelManual)

_MARCADOR = re.compile(r"\{([a-z][a-z0-9_]*)\}")     # {hoy}, {cliente_credito_id}… (Capturador._lugar)
ANCHO, ALTO, ESCALA = 1366, 697, 2
MARGEN_MARCAS = 46          # px de pantalla alrededor de las marcas en un recorte automático (números y puntero)
PUNTA = (0.62, 0.58)        # dónde cae la punta del puntero dentro del control (fracción del ancho y del alto)
FRANJA = 12                 # px: una franja más angosta que esto de otra región (el menú oscuro) no se deja en el borde
AIRE_ABAJO = 6              # px: aire mínimo bajo el último renglón que se ve entero

MEDIR = r"""
(spec) => {
  const norm = s => String(s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = el => {
    if (!el || !el.getClientRects().length) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
    return !(r.bottom <= 0 || r.right <= 0 || r.top >= innerHeight || r.left >= innerWidth);
  };
  const buscar = sel => {
    let css = sel, texto = null;
    const i = sel.indexOf('>>');
    if (i >= 0) { css = sel.slice(0, i).trim(); texto = norm(sel.slice(i + 2)); }
    let lista;
    try { lista = [...document.querySelectorAll(css)]; } catch (e) { return { error: 'El selector «' + sel + '» está mal escrito.' }; }
    if (texto) lista = lista.filter(el => norm(el.textContent).includes(texto) || norm(el.getAttribute('aria-label')).includes(texto));
    const vis = lista.filter(visible);
    return { el: vis[0] || null, total: lista.length, vis };
  };
  const caja = el => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
  // Una zona con todos = true abarca todo lo que se ve de lo que cumple el selector (por ejemplo, una columna)
  const union = lista => {
    const c = lista.map(caja);
    const x = Math.min(...c.map(b => b.x)), y = Math.min(...c.map(b => b.y));
    return { x, y, w: Math.max(...c.map(b => b.x + b.w)) - x, h: Math.max(...c.map(b => b.y + b.h)) - y };
  };
  const letra = el => parseFloat(getComputedStyle(el).fontSize) || 0;
  const letraTexto = el => {
    // la letra más chica entre los textos visibles del control (sin contar los íconos)
    let min = 0;
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) {
      const t = w.currentNode;
      if (!t.textContent.trim() || !t.parentElement || !visible(t.parentElement)) continue;
      const f = letra(t.parentElement);
      if (f && (!min || f < min)) min = f;
    }
    if (!min && (el.tagName === 'INPUT' || el.tagName === 'SELECT' || el.tagName === 'TEXTAREA')) min = letra(el);
    return min;
  };
  const finDelTexto = el => {
    if (!(el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) return null;
    const cs = getComputedStyle(el);
    const valor = el.type === 'password' ? '•'.repeat(el.value.length) : el.value;
    // Se mide con un <span> de la misma letra (espaciado y cifras incluidos): un campo de código suele espaciar las cifras.
    const s = document.createElement('span');
    for (const p of ['fontFamily', 'fontSize', 'fontWeight', 'fontStyle', 'fontStretch', 'letterSpacing', 'wordSpacing',
                     'fontVariantNumeric', 'fontFeatureSettings', 'fontKerning', 'textTransform']) s.style[p] = cs[p];
    Object.assign(s.style, {position: 'absolute', left: '-9999px', top: '0', visibility: 'hidden', whiteSpace: 'pre'});
    s.textContent = valor;
    document.body.appendChild(s);
    const ancho = s.getBoundingClientRect().width;
    s.remove();
    const r = el.getBoundingClientRect();
    const izq = r.left + parseFloat(cs.borderLeftWidth) + parseFloat(cs.paddingLeft);
    const der = r.right - parseFloat(cs.borderRightWidth) - parseFloat(cs.paddingRight);
    // Un campo de valores alinea a la derecha: ahí el cursor queda después de la última cifra, junto al borde.
    const derecha = cs.textAlign === 'right' || cs.textAlign === 'end';
    const x = derecha ? Math.min(der + 3, r.right - parseFloat(cs.borderRightWidth) - 2)
                      : Math.min(izq + (valor ? ancho + 3 : 2), der - 2);
    return [x, r.top + r.height / 2];
  };
  // ¿Lo que hay en (x, y) es este elemento (o algo suyo)? Lo tapado por un cuadro o un velo no cuenta.
  const arriba = (el, x, y) => {
    const t = document.elementFromPoint(x, y);
    return !!t && (t === el || el.contains(t) || t.contains(el));
  };
  // Lo que se ve de un elemento: su caja recortada por los que lo contienen y cortan lo que se sale (una lista con
  // barra de desplazamiento, overflow: hidden, clip: el texto .oculto-visual de los lectores de pantalla). null si no
  // queda nada a la vista.
  const corta = cs => ['hidden', 'auto', 'scroll', 'clip'].includes(cs.overflowX) ||
                      ['hidden', 'auto', 'scroll', 'clip'].includes(cs.overflowY);
  const ventanaDe = el => {
    let v = { l: 0, t: 0, r: innerWidth, b: innerHeight };
    for (let p = el; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
      const cs = getComputedStyle(p);
      const recortado = (cs.clip && cs.clip !== 'auto') || (cs.clipPath && cs.clipPath !== 'none');
      if (!corta(cs) && !recortado) continue;
      const c = p.getBoundingClientRect();
      if (recortado && c.width <= 2 && c.height <= 2) return null;      // .oculto-visual
      // el borde no se cuenta: lo de adentro se corta en el borde de adentro (clientLeft/Top)
      const l = c.left + p.clientLeft, t = c.top + p.clientTop;
      v = { l: Math.max(v.l, l), t: Math.max(v.t, t), r: Math.min(v.r, l + (corta(cs) ? p.clientWidth : c.width)),
            b: Math.min(v.b, t + (corta(cs) ? p.clientHeight : c.height)) };
      if (v.r - v.l < 1 || v.b - v.t < 1) return null;
    }
    return v;
  };
  // Renglones de texto que se ven (cada pedazo de renglón, con su alto de letra): lo que una marca no debe tapar y lo
  // que cuenta para la letra más chica de la figura. Un pedazo que queda cortado por la mitad (más de la mitad de su
  // alto fuera de la parte que se ve de su lista) o de menos de 2 px no cuenta.
  const renglones = (raiz) => {
    const salida = [];
    const w = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT);
    const rango = document.createRange();
    const ventanas = new Map();
    while (w.nextNode()) {
      const t = w.currentNode, el = t.parentElement;
      if (!t.textContent.trim() || !el || !visible(el)) continue;
      if (!ventanas.has(el)) ventanas.set(el, ventanaDe(el));
      const v = ventanas.get(el);
      if (!v) continue;
      rango.selectNodeContents(t);
      const tam = letra(el);
      for (const r of rango.getClientRects()) {
        if (r.width < 2 || r.height < 2) continue;
        const l = Math.max(r.left, v.l), tp = Math.max(r.top, v.t), d = Math.min(r.right, v.r), b = Math.min(r.bottom, v.b);
        if (d - l < 2 || b - tp < r.height * 0.5) continue;
        if (!arriba(el, (l + d) / 2, (tp + b) / 2)) continue;
        salida.push([l, tp, d - l, b - tp, tam]);
      }
    }
    return salida;
  };
  // Dónde está el texto de un control (la unión de sus renglones), para poner el puntero al final del texto.
  const textoDe = el => {
    let u = null;
    for (const [x, y, w, h] of renglones(el)) {
      u = u ? { l: Math.min(u.l, x), t: Math.min(u.t, y), r: Math.max(u.r, x + w), b: Math.max(u.b, y + h) }
            : { l: x, t: y, r: x + w, b: y + h };
    }
    return u;
  };
  // La punta del puntero: entre el 55 y el 75 % del ancho del control, justo después del final del texto (la flecha
  // no tapa las letras). Si el texto llega más allá del 75 %, la punta va al pie del texto y la flecha queda debajo.
  const puntaDe = (el, fraccion) => {
    const r = el.getBoundingClientRect();
    if (fraccion) return [r.left + r.width * fraccion[0], r.top + r.height * fraccion[1]];
    const u = el.tagName === 'INPUT' || el.tagName === 'SELECT' || el.tagName === 'TEXTAREA' ? null : textoDe(el);
    if (!u) return [r.left + r.width * 0.62, r.top + r.height * 0.58];
    const desde = r.left + r.width * 0.55, hasta = r.left + r.width * 0.75;
    if (u.r + 5 <= hasta) return [Math.max(desde, u.r + 5), Math.min(r.bottom - 3, u.t + (u.b - u.t) * 0.55)];
    return [r.left + r.width * 0.62, Math.min(r.bottom - 2, u.b - 1)];
  };
  // Regiones grandes con fondo propio (el menú oscuro, la barra de arriba, un cuadro): un recorte no deja en su borde
  // una franja angosta de una de ellas.
  const fondoDe = el => getComputedStyle(el).backgroundColor;
  const regiones = () => [...document.querySelectorAll('body *')].filter(el => {
    if (!visible(el)) return false;
    const c = el.getBoundingClientRect();
    if (!((c.width >= 150 && c.height >= 150) || (c.width >= 600 && c.height >= 30))) return false;
    const f = fondoDe(el);
    if (!f || f === 'transparent' || /rgba\(.*, 0\)$/.test(f)) return false;
    const p = el.parentElement;
    return !p || fondoDe(p) !== f;
  }).map(el => { const c = el.getBoundingClientRect(); return [c.left, c.top, c.width, c.height]; });
  const salida = { marcas: [], contexto: [], recorte: null, letra_base: letra(document.body),
                   scroll: [scrollX, scrollY], ventana: [innerWidth, innerHeight] };
  for (const m of spec.marcas) {
    const b = buscar(m.en);
    if (b.error) { salida.marcas.push({ error: b.error }); continue; }
    if (!b.el) { salida.marcas.push({ error: b.total ? 'está en la página pero no se ve' : 'no está en la página' }); continue; }
    const el = b.el;
    const etiqueta = el.labels && el.labels[0];
    const cs = getComputedStyle(el);
    let cj = m.todos ? union(b.vis) : caja(el);
    // Un control sin relleno a los lados (un enlace, un título): el recuadro no queda pegado a la primera ni a la
    // última letra. Solo a los lados: arriba y abajo, la letra ya trae su aire.
    const esCampo = el.tagName === 'INPUT' || el.tagName === 'SELECT' || el.tagName === 'TEXTAREA';
    if (!esCampo && m.tipo !== 'escribir') {
      let u = null;
      for (const e of (m.todos ? b.vis : [el])) {
        const t = textoDe(e);
        if (t) u = u ? { l: Math.min(u.l, t.l), t: Math.min(u.t, t.t), r: Math.max(u.r, t.r), b: Math.max(u.b, t.b) } : t;
      }
      if (u) {
        const AIRE = 4;
        const izq = Math.max(0, AIRE - (u.l - cj.x)), der = Math.max(0, AIRE - (cj.x + cj.w - u.r));
        cj = { x: cj.x - izq, y: cj.y, w: cj.w + izq + der, h: cj.h };
      }
    }
    const d = { caja: cj, radio: parseFloat(cs.borderTopLeftRadius) || 0,
                letra: m.tipo === 'zona' ? 0 : letraTexto(el),
                letra_etiqueta: etiqueta && visible(etiqueta) ? letraTexto(etiqueta) : 0,
                etiqueta: etiqueta && visible(etiqueta) ? caja(etiqueta) : null,
                descripcion: el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') };
    if (m.tipo === 'escribir') d.punta = finDelTexto(el);
    if (m.tipo === 'clic' || m.tipo === 'doble-clic') {
      const [px, py] = puntaDe(el, m.punta);
      const toca = document.elementFromPoint(px, py);
      d.punta = [px, py];
      d.verificado = !!toca && (toca === el || el.contains(toca) || (toca.control === el) || (toca.closest && toca.closest('label') && toca.closest('label').control === el));
      d.toca = toca ? toca.tagName.toLowerCase() + (toca.id ? '#' + toca.id : '') + (toca.className && typeof toca.className === 'string' ? '.' + toca.className.trim().split(/\s+/).join('.') : '') : 'nada';
    }
    if (m.tipo === 'escribir' && d.punta) {
      const toca = document.elementFromPoint(d.punta[0], d.punta[1]);
      d.verificado = !!toca && (toca === el || el.contains(toca));
    }
    salida.marcas.push(d);
  }
  for (const s of spec.contexto) {
    const b = buscar(s);
    salida.contexto.push(b.el ? caja(b.el) : { error: b.error || (b.total ? 'está en la página pero no se ve' : 'no está en la página') });
  }
  if (spec.recorte) {
    const b = buscar(spec.recorte);
    salida.recorte = b.el ? caja(b.el) : { error: b.error || (b.total ? 'está en la página pero no se ve' : 'no está en la página') };
  }
  salida.renglones = renglones(document.body);
  salida.regiones = regiones();
  salida.titulo = document.title;
  // campos y botones que se ven: tampoco se tapan con un número o una tecla
  // (lo que una lista con barra deja fuera de la vista no cuenta, como en los renglones)
  salida.controles = [...document.querySelectorAll('input:not([type=hidden]), select, textarea, button, .btn, summary, svg')]
    .filter(el => { if (!visible(el)) return false; const c = caja(el), v = ventanaDe(el);
                    const cx = c.x + c.w / 2, cy = c.y + c.h / 2;
                    return !!v && cx >= v.l && cx <= v.r && cy >= v.t && cy <= v.b &&
                           c.w < innerWidth * 0.6 && arriba(el, cx, cy); })
    .map(el => { const c = caja(el); return [c.x, c.y, c.w, c.h]; });
  return salida;
}
"""

# El primer elemento que cumple un selector («css» o «css >> texto»), aunque esté fuera de la vista
_ELEGIR = r"""
(sel) => {
  const norm = s => String(s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  let css = sel, texto = null;
  const i = sel.indexOf('>>');
  if (i >= 0) { css = sel.slice(0, i).trim(); texto = norm(sel.slice(i + 2)); }
  let lista;
  try { lista = [...document.querySelectorAll(css)]; } catch (e) { return null; }
  if (texto) lista = lista.filter(el => norm(el.textContent).includes(texto) || norm(el.getAttribute('aria-label')).includes(texto));
  return lista.find(el => el.getClientRects().length) || null;
}
"""

ESTILO_CAPTURA = ("(() => { if (document.getElementById('manual-captura')) return; const s = document.createElement('style');"
                  " s.id = 'manual-captura'; s.textContent = '*{caret-color:transparent!important}';"
                  " document.head.appendChild(s); })()")
# El velo de los cuadros, liso: el mismo tono que se ve (azul noche al 46 % sobre la hoja), sin la pantalla de atrás
VELO_LISO = ("(() => { if (document.getElementById('manual-velo')) return; const s = document.createElement('style');"
             " s.id = 'manual-velo'; s.textContent = '.velo{background:#8A9BA2!important}';"
             " document.head.appendChild(s); })()")


class Capturador:
    """Hace las capturas de un manual. Uso: Capturador(manual, avisos).correr(figuras)."""

    def __init__(self, manual: Manual, avisos: list[str], registro=print):
        self.manual = manual
        self.avisos = avisos
        self.registro = registro
        self.claves: dict[str, str] = {}
        self.prog: Programa | None = None
        self.nav: Navegador | None = None
        self.sesion: str | None = None      # quién está en el navegador: None = no se sabe
        self.resumen: dict = {}
        self.api: datos_demo.Cliente | None = None   # la administradora por la API (permisos_cajero)
        self.lote: Path = TRABAJO / "capturas"   # las capturas de esta corrida, antes de pasar a capturas\
        self.huella = ""
        self.instalador: InstaladorDeMuestra | None = None   # LEEME, 4.7 (solo si alguna figura es del instalador)

    # ------------------------------------------------------------------ corrida
    def correr(self, figuras: list[Figura], todas: set[str] | None = None) -> None:
        """Captura las figuras. todas: los id de todas las figuras del manual completo (las capturas de figuras que ya
        no existen se borran de capturas\\)."""
        figuras = [f for f in figuras if f.capturable]
        if not figuras:
            return
        lote = TRABAJO / "capturas"
        shutil.rmtree(lote, ignore_errors=True)
        lote.mkdir(parents=True, exist_ok=True)
        self.lote = lote
        self.huella = huella_del_programa()
        self.claves = datos_demo.claves_nuevas()
        self.prog = Programa(TRABAJO / "datos", PUERTO_PROGRAMA, trabajo=TRABAJO)
        self.prog.iniciar()
        try:
            self.nav = Navegador(DEVTOOLS_CAPTURAS, TRABAJO / "perfil-capturas", ANCHO, ALTO, ESCALA,
                                 trabajo=TRABAJO, sitio=self.prog.url)
            primeras = [f for f in figuras if f.etapa == "primer-uso"]
            for f in primeras:
                self._una(f)
            self.sesion = None
            self.registro("  Datos de muestra: dos meses de operación inventada y la historia importada…")
            self.resumen = datos_demo.preparar(self.prog.url, self.claves, self.avisos, carpeta=TRABAJO)
            for f in figuras:
                if f.etapa != "primer-uso":
                    self._una(f)
            errores = [c for c in self.nav.consola if not _ruido(c)]
            for c in errores:
                self.avisos.append("Consola del programa durante las capturas: " + c[:300])
        finally:
            if self.instalador:
                self.instalador.cerrar()
            if self.nav:
                self.nav.cerrar()
            self.prog.detener()
        # Todo salió bien: el lote pasa a capturas\ (cada figura reemplaza la suya)
        CAPTURAS.mkdir(parents=True, exist_ok=True)
        for archivo in sorted(lote.iterdir()):
            archivo.replace(CAPTURAS / archivo.name)
        shutil.rmtree(lote, ignore_errors=True)
        if todas is not None:
            for viejo in sorted(CAPTURAS.glob("*.*")):
                if viejo.suffix.lower() in (".png", ".json") and viejo.stem not in todas:
                    viejo.unlink()
                    self.registro(f"  Borrada la captura {viejo.name}: ya no la usa ninguna figura.")

    def _una(self, fig: Figura) -> None:
        self.registro(f"  Captura «{fig.id}» ({fig.pantalla})")
        if fig.permisos_cajero is not None:
            self._permisos(fig.permisos_cajero)
        try:
            self._una_vez(fig)
        finally:
            if fig.permisos_cajero is not None:
                self._permisos(None)

    def _permisos(self, encendidos: list[str] | None) -> None:
        """D10: lo que ve el cajero en esta figura (las casillas de Configuración › Usuarios). None: todo encendido,
        como quedan los datos de muestra."""
        if self.api is None:
            adm = datos_demo.USUARIOS["administradora"]
            self.api = datos_demo.ingresar(self.prog.url, adm["usuario"], self.claves["administradora"])
        casillas = {k: encendidos is None or k in encendidos for k in PERMISOS_CAJERO}
        try:
            self.api.put("/api/config", {"permisos_cajero": casillas})
        except datos_demo.ErrorDeLaApi as e:
            if e.estado != 401:
                raise
            self.api = None          # la sesión de la API se cerró: se entra de nuevo
            self._permisos(encendidos)

    def _una_vez(self, fig: Figura) -> None:
        for intento in (1, 2):
            paso = "al entrar"
            try:
                ancho, alto = fig.ventana or (VENTANA_INSTALADOR if fig.programa == "instalador" else (ANCHO, ALTO))
                if (self.nav.ancho, self.nav.alto) != (ancho, alto):
                    self.nav.medidas(ancho, alto, ESCALA)
                if fig.programa == "instalador":
                    paso = "al abrir el instalador"
                    self._abrir_instalador(fig)
                else:
                    if fig.etapa == "normal":
                        self._sesion(fig.sesion)
                    paso = "al abrir la pantalla"
                    self.nav.red.clear()
                    self._ir(self._lugar(fig.pantalla), fig)
                for i, a in enumerate(fig.acciones, 1):
                    paso = f"en la acción {i} ({_resumen(a)})"
                    self._accion(fig, a)
                if fig.pausar:
                    paso = f"al esperar la pausa «{fig.pausar}» del instalador"
                    self.instalador.en_pausa(fig.pausar)
                    self.nav.esperar(0.9)          # la ventana pregunta el avance cada 250 ms
                    self.nav.quieta(tiempo=10, calma=0.3)
                paso = "al medir y capturar"
                self._capturar(fig)
                for i, a in enumerate(fig.despues, 1):
                    paso = f"en la acción {i} de «despues» ({_resumen(a)})"
                    self._accion(fig, a)
                if fig.etapa == "primer-uso":
                    self.sesion = None
                return
            except _Reintentar as e:
                if intento == 2:
                    raise ErrorDelManual(f"Figura «{fig.id}»: {e}") from None
                self.sesion = None
            except ErrorDeNavegador as e:
                raise ErrorDelManual(f"Figura «{fig.id}» (pantalla {fig.pantalla}), {paso}: {e}") from None
            finally:
                if fig.programa == "instalador" and self.instalador:
                    self.instalador.cerrar()

    # ------------------------------------------------------------------ el instalador (LEEME, 4.7)
    def _abrir_instalador(self, fig: Figura) -> None:
        """Abre el instalador de muestra de la figura en el navegador de las capturas y espera su primera pantalla."""
        if self.instalador is None:
            self.instalador = InstaladorDeMuestra(TRABAJO, PUERTO_INSTALADOR, PUERTO_PROGRAMA)
        url = self.instalador.abrir(fig)
        self.nav.red.clear()
        self.nav.ir(url.rstrip("/") + (fig.pantalla or "/"))
        fin = time.time() + 20
        leer = ("(() => { const s = [...document.querySelectorAll('section.pantalla')].find(e => e.offsetParent !== "
                "null || e.getClientRects().length); return s ? s.dataset.pantalla : ''; })()")
        while self.nav.js(leer) in ("", "cargando"):
            if time.time() > fin:
                raise ErrorDelManual(f"Figura «{fig.id}»: el instalador se quedó en «Cargando».")
            self.nav.esperar(0.15)
        self.nav.quieta(tiempo=10, calma=0.3)
        self.nav.js(ESTILO_CAPTURA)

    def _sin_datos_de_este_computador(self, fig: Figura) -> None:
        """Una figura del instalador no puede mostrar este computador: ni su nombre, ni sus direcciones, ni carpetas de
        la corrida o de la persona que genera el manual."""
        texto = self.nav.js("document.body.innerText + ' ' + [...document.querySelectorAll('input')].map(e => "
                            "e.value).join(' ')") or ""
        prohibidos = nombres_de_este_computador() + [str(TRABAJO), str(PROGRAMA), str(Path.home())]
        vistos = [p for p in prohibidos if p and p.lower() in texto.lower()]
        if vistos:
            raise ErrorDelManual(f"Figura «{fig.id}»: el instalador muestra datos de este computador (su nombre, una "
                                 "dirección o una carpeta de verdad). Revise motor\\instalador_muestra.py.")

    # ------------------------------------------------------------------ sesión
    def _sesion(self, quien: str) -> None:
        if self.sesion == quien:
            return
        url = self.prog.url
        self.nav.ir(url + "/salir")       # termina la sesión que haya (y lleva al ingreso)
        if quien != "ninguna":
            self.nav.ir(url + "/login")
            self._escribir_en("#usuario", datos_demo.USUARIOS[quien]["usuario"])
            self._escribir_en("#clave", self.claves[quien])
            self.nav.tecla("Enter")
            self.nav.esperar(0.4)
            self.nav.quieta()
            if self.nav.js("location.pathname") == "/login":
                error = self.nav.js("(document.querySelector('#error-ingreso') || {}).textContent || ''")
                raise ErrorDelManual(f"No se pudo entrar como «{quien}» en el navegador de las capturas. {error.strip()}")
        self.sesion = quien

    # ------------------------------------------------------------------ pasos
    def _ir(self, ruta: str, fig: Figura) -> None:
        self.nav.ir(self.prog.url + ruta)
        estado = self.nav.estado_http()
        if estado >= 400:
            raise ErrorDelManual(f"Figura «{fig.id}»: la pantalla «{ruta}» respondió {estado}. Revise «pantalla» (o la "
                                 "acción «ir») en la figura.")
        actual = self.nav.js("location.pathname")
        if fig.etapa == "normal" and fig.sesion != "ninguna" and actual == "/login":
            raise _Reintentar("la sesión se cerró antes de tiempo")
        self.nav.js(ESTILO_CAPTURA)

    def _buscar_caja(self, fig: Figura, selector: str, espera: float = 8) -> dict:
        fin = time.time() + espera
        while True:
            r = self.nav.js(f"({MEDIR})({json.dumps({'marcas': [{'en': selector, 'tipo': 'zona', 'punta': list(PUNTA)}], 'contexto': [], 'recorte': None})})")
            m = r["marcas"][0]
            if "error" not in m:
                return m["caja"]
            if time.time() > fin:
                raise ErrorDelManual(f"Figura «{fig.id}»: el control «{selector}» {m['error']} (pantalla "
                                     f"{fig.pantalla}). Revise el selector o las acciones de la figura.")
            self.nav.esperar(0.15)

    def _escribir_en(self, selector: str, texto: str) -> None:
        c = self.nav.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null; "
                        "const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        if not c:
            raise ErrorDelManual(f"No está el campo «{selector}» en {self.nav.js('location.pathname')}.")
        self.nav.clic(*c)
        self.nav.combo("a", ctrl=True)
        self.nav.escribir(texto)

    def _texto(self, fig: Figura, texto: str) -> str:
        """Lo que se escribe (o el js que corre): las contraseñas de muestra, {codigo} y los datos de _lugar."""
        quien = fig.sesion if fig.sesion != "ninguna" else "administradora"
        reemplazos = {
            "{clave}": self.claves.get(quien if fig.etapa == "normal" else "administradora", ""),
            "{clave_cajero}": self.claves.get("cajero", ""),
            "{clave_administradora}": self.claves.get("administradora", ""),
        }
        for k, v in reemplazos.items():
            texto = texto.replace(k, v)
        if "{codigo}" in texto:
            texto = texto.replace("{codigo}", self._codigo_restablecer())
        return self._lugar(texto)

    def _lugar(self, texto: str | None) -> str | None:
        """Los datos de muestra en una ruta, un selector o un texto: {hoy}, {ayer}, {dia_sin_cerrar},
        {cliente_credito_id}, {reporte_certipostal}… (el resumen de datos_demo; LEEME, 4.6), {usuario_cajero},
        {nombre_administradora}… y {guia_corta} (las 4 últimas cifras de {guia_hoy}). Lo que no se conoce queda igual
        (las llaves de un js)."""
        if not texto or "{" not in texto:
            return texto
        valores = {"guia_corta": str(self.resumen.get("guia_hoy", ""))[-4:]}
        for rol, datos in datos_demo.USUARIOS.items():
            valores["usuario_" + rol] = datos["usuario"]
            valores["nombre_" + rol] = datos["nombre"]

        def poner(m: re.Match) -> str:
            k = m.group(1)
            if k in valores:
                return valores[k]
            v = self.resumen.get(k)
            return str(v) if isinstance(v, (str, int)) and not isinstance(v, bool) else m.group(0)
        return _MARCADOR.sub(poner, texto)

    def _codigo_restablecer(self) -> str:
        archivo = TRABAJO / "datos" / "RESTABLECER-CONTRASEÑA.txt"
        for _ in range(40):
            if archivo.exists():
                m = re.search(r"^\s+(\d{6})\s*$", archivo.read_text(encoding="utf-8-sig"), re.M)
                if m:
                    return m.group(1)
            time.sleep(0.1)
        raise ErrorDelManual("No apareció el archivo con el código para restablecer la contraseña.")

    def _accion(self, fig: Figura, a: dict) -> None:
        nav = self.nav
        # los selectores y las rutas pueden llevar datos de muestra: «tr[data-id="{movimiento_cambiado}"]»
        a = {k: self._lugar(v) if isinstance(v, str) and k not in ("escribir", "js") else v for k, v in a.items()}
        if "escribir" in a:
            texto = self._texto(fig, str(a["escribir"]))
            if a.get("en"):
                c = self._buscar_caja(fig, a["en"])
                nav.clic(c["x"] + c["w"] / 2, c["y"] + c["h"] / 2)
                nav.combo("a", ctrl=True)
            nav.escribir(texto)
            if a.get("en") and ">>" not in a["en"]:
                # el campo debe quedar con lo escrito (si algo lo interrumpió, se escribe de una vez)
                leer = f"(() => {{ const e = document.querySelector({json.dumps(a['en'])}); return e ? e.value : null; }})()"
                nav.esperar(0.1)
                valor = nav.js(leer)
                if valor is not None and valor != texto and not texto.isdigit():
                    nav.js(f"(() => {{ const e = document.querySelector({json.dumps(a['en'])}); e.focus(); e.select(); }})()")
                    nav.ll("Input.insertText", {"text": texto})
                    nav.esperar(0.1)
                    if nav.js(leer) != texto:
                        raise ErrorDelManual(f"Figura «{fig.id}»: no se pudo escribir en «{a['en']}».")
        elif "clic" in a or "doble_clic" in a:
            sel = a.get("clic") or a.get("doble_clic")
            c = self._buscar_caja(fig, sel)
            nav.clic(c["x"] + c["w"] / 2, c["y"] + c["h"] / 2, doble="doble_clic" in a)
        elif "mover" in a:
            c = self._buscar_caja(fig, a["mover"])
            nav.mover(c["x"] + c["w"] / 2, c["y"] + c["h"] / 2)
        elif "tecla" in a:
            _pulsar(nav, a["tecla"])
        elif "esperar" in a:
            self._buscar_caja(fig, a["esperar"], float(a.get("segundos", 10)))
        elif "esperar_url" in a:
            fin = time.time() + float(a.get("segundos", 10))
            while a["esperar_url"] not in nav.js("location.pathname + location.search"):
                if time.time() > fin:
                    raise ErrorDelManual(f"Figura «{fig.id}»: la pantalla no llegó a «{a['esperar_url']}» "
                                         f"(está en {nav.js('location.pathname + location.search')}).")
                nav.esperar(0.15)
            nav.quieta()
            nav.js(ESTILO_CAPTURA)
        elif "pausa" in a:
            nav.esperar(float(a["pausa"]))
        elif "js" in a:
            nav.js("(() => { " + self._texto(fig, a["js"]) + "\n; return true; })()")
        elif "ir" in a:
            self._ir(a["ir"], fig)
        elif "subir" in a:
            self._subir(fig, a["subir"], a.get("en") or "input[type=file]")
        elif "desplazar" in a:
            # el mismo selector que «clic» (con «>> texto»); el control puede estar fuera de la vista
            hecho = nav.js(f"(() => {{ const e = ({_ELEGIR})({json.dumps(a['desplazar'])}); if (!e) return false; "
                           "e.scrollIntoView({block: 'center'}); return true; })()")
            if not hecho:
                raise ErrorDelManual(f"Figura «{fig.id}»: el control «{a['desplazar']}» no está en la pantalla "
                                     f"{fig.pantalla}. Revise el selector de «desplazar».")
        elif "quitar_foco" in a:
            nav.js("document.activeElement && document.activeElement.blur()")
        nav.esperar(0.12)
        try:
            nav.quieta(tiempo=15, calma=0.25)
        except ErrorDelManual:
            pass

    def _subir(self, fig: Figura, rutas: str, selector: str) -> None:
        """Elige archivos en un campo de archivo de la página (Importar, el reporte de Certipostal, los soportes), sin
        abrir el cuadro de Windows: lo que pasa después de elegir en él. rutas: una o varias, separadas por «|»
        (por ejemplo "{libro_caja}" o "{libro_caja}|{libro_mensual}"). El campo suele estar oculto: basta que exista."""
        archivos = [r.strip() for r in rutas.split("|") if r.strip()]
        faltan = [r for r in archivos if not Path(r).is_file()]
        if not archivos or faltan:
            raise ErrorDelManual(f"Figura «{fig.id}»: no está el archivo para «subir»: {', '.join(faltan) or rutas}. "
                                 "Use uno de los datos de muestra ({reporte_certipostal}, {libro_caja}, "
                                 "{libro_mensual}, {soporte}).")
        r = self.nav.ll("Runtime.evaluate", {"expression": f"document.querySelector({json.dumps(selector)})"})
        objeto = r.get("result", {}).get("objectId")
        if not objeto or r.get("result", {}).get("subtype") == "null":
            raise ErrorDelManual(f"Figura «{fig.id}»: no hay un campo de archivo «{selector}» en la pantalla "
                                 f"{fig.pantalla}.")
        self.nav.ll("DOM.setFileInputFiles", {"files": archivos, "objectId": objeto})

    # ------------------------------------------------------------------ la captura
    def _capturar(self, fig: Figura) -> None:
        nav = self.nav
        if fig.programa == "instalador":
            self._sin_datos_de_este_computador(fig)
        ultima = fig.acciones[-1] if fig.acciones else {}
        if "mover" not in ultima:
            nav.mover(nav.ancho - 3, nav.alto - 3)       # el ratón lejos: sin resaltados de «pasar por encima»
        if not fig.foco:
            nav.js("document.activeElement && document.activeElement !== document.body && document.activeElement.blur()")
        if fig.velo_liso:
            nav.js(VELO_LISO)
        if fig.ocultar:
            reglas = "".join(self._lugar(s) + "{visibility:hidden!important}" for s in fig.ocultar)
            nav.js(f"(() => {{ const s = document.createElement('style'); s.textContent = {json.dumps(reglas)}; "
                   "document.head.appendChild(s); })()")
        nav.esperar(0.35)
        spec = {"marcas": [{"en": self._lugar(m.en), "tipo": m.tipo, "punta": list(m.punta) if m.punta else None,
                            "todos": m.todos} for m in fig.marcas],
                "contexto": [self._lugar(c) for c in fig.contexto],
                "recorte": self._lugar(fig.recorte) if fig.recorte not in ("auto", "pantalla") else None}
        medida = nav.js(f"({MEDIR})({json.dumps(spec)})")
        problemas = []
        for i, (m, d) in enumerate(zip(fig.marcas, medida["marcas"]), 1):
            if "error" in d:
                problemas.append(f"marca {i} («{m.en}») {d['error']}")
            elif d.get("verificado") is False:
                problemas.append(f"marca {i}: la punta del puntero no cae sobre «{m.en}» sino sobre {d.get('toca')}")
        for s, d in zip(fig.contexto, medida["contexto"]):
            if "error" in d:
                problemas.append(f"contexto «{s}» {d['error']}")
        if medida.get("recorte") and "error" in medida["recorte"]:
            problemas.append(f"recorte «{fig.recorte}» {medida['recorte']['error']}")
        # Archivos del programa que no cargaron o pedidos con error grave: la pantalla no está bien
        graves = [r for r in nav.red if "/api/" not in r.split(" ")[0] or re.search(r"respondió 5\d\d", r)]
        if graves:
            problemas.append("la pantalla tiene archivos o pedidos con error: " + "; ".join(sorted(set(graves))[:6]))
        if problemas:
            raise ErrorDelManual(f"Figura «{fig.id}» (pantalla {fig.pantalla}): " + "; ".join(problemas) + ".")
        url_final = nav.js("location.pathname + location.search")
        cambia = any(k in a for a in fig.acciones for k in ("clic", "doble_clic", "ir", "esperar_url", "tecla", "js"))
        if urlsplit(url_final).path != urlsplit(self._lugar(fig.pantalla)).path and not cambia:
            self.avisos.append(f"Figura «{fig.id}»: se pidió la pantalla {fig.pantalla} y se capturó {url_final} (el "
                               "programa la llevó a otra). Revise «pantalla».")

        recorte = self._recorte(fig, medida)
        sx, sy = medida["scroll"]
        png = self.lote / f"{fig.id}.png"
        nav.captura(png, {"x": recorte["x"] + sx, "y": recorte["y"] + sy, "w": recorte["w"], "h": recorte["h"]})
        marcas = []
        for m, d in zip(fig.marcas, medida["marcas"]):
            c = d["caja"]
            marca = {"en": self._lugar(m.en), "en_plantilla": m.en, "tipo": m.tipo, "tecla": m.tecla,
                     "numero": m.numero, "lado": m.lado,
                     "caja": _relativa(c, recorte), "radio": round(d.get("radio", 0), 2),
                     "letra": d.get("letra", 0), "letra_etiqueta": d.get("letra_etiqueta", 0),
                     "verificado": d.get("verificado")}
            if d.get("punta"):
                marca["punta"] = [round(d["punta"][0] - recorte["x"], 2), round(d["punta"][1] - recorte["y"], 2)]
            marcas.append(marca)
        letras = [x for d in medida["marcas"] for x in (d.get("letra", 0), d.get("letra_etiqueta", 0)) if x]
        renglones = _dentro(medida.get("renglones", []), recorte, entero=0.6)
        letra_min = min((r[4] for r in renglones if len(r) > 4 and r[4]), default=0)
        datos = {
            "id": fig.id, "pantalla": fig.pantalla, "url_final": url_final, "titulo_pagina": medida.get("titulo", ""),
            "fecha": dt.datetime.now().isoformat(timespec="seconds"),
            "huella": huella_del_instalador() if fig.programa == "instalador" else self.huella,
            "ventana": {"ancho": nav.ancho, "alto": nav.alto, "escala": ESCALA},
            "programa": fig.programa,
            "recorte": recorte, "png": png.name, "png_px": [recorte["w"] * ESCALA, recorte["h"] * ESCALA],
            "letra_base_px": medida["letra_base"], "letra_marcas_px": min(letras) if letras else medida["letra_base"],
            # la letra más chica de todo el texto que se ve en el recorte (la revisa componer.py)
            "letra_min_px": letra_min,
            "vista_general": fig.vista_general, "marco": fig.marco, "atenuar": fig.atenuar,
            "marcas": marcas,
            # lo que las marcas no deben tapar (renglones de texto y controles), relativo al recorte
            "renglones": _dentro(medida.get("renglones", []), recorte),
            "controles": _dentro(medida.get("controles", []), recorte),
        }
        (self.lote / f"{fig.id}.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")

    def _recorte(self, fig: Figura, medida: dict) -> dict:
        ancho, alto = self.nav.ancho, self.nav.alto
        if fig.marco or fig.recorte == "pantalla" or fig.vista_general:
            return {"x": 0, "y": 0, "w": ancho, "h": alto}
        cajas = ([d["caja"] for d in medida["marcas"]] + [d["etiqueta"] for d in medida["marcas"] if d.get("etiqueta")]
                 + list(medida["contexto"]))
        ma, md, mb, mi = fig.margen if isinstance(fig.margen, list) else [fig.margen] * 4
        if medida.get("recorte"):
            # el elemento del recorte y, si alguna marca queda afuera, también la marca
            cajas = [medida["recorte"]] + [d["caja"] for d in medida["marcas"]]
        elif not cajas:
            return {"x": 0, "y": 0, "w": ancho, "h": alto}
        x1 = min(c["x"] for c in cajas) - mi
        y1 = min(c["y"] for c in cajas) - ma
        x2 = max(c["x"] + c["w"] for c in cajas) + md
        y2 = max(c["y"] + c["h"] for c in cajas) + mb
        nucleo = [min(c["x"] for c in cajas), min(c["y"] for c in cajas), max(c["x"] + c["w"] for c in cajas),
                  max(c["y"] + c["h"] for c in cajas)]
        for m, d in zip(fig.marcas, medida["marcas"]):
            if not medida.get("recorte"):
                x1 = min(x1, d["caja"]["x"] - MARGEN_MARCAS)     # lugar para el número, a la izquierda
            if d.get("punta") and m.tipo in ("clic", "doble-clic"):
                # el puntero entero, con un poco de aire (sale abajo a la derecha; mide 6,4 mm: 32 px a escala natural)
                x2 = max(x2, d["punta"][0] + 28)
                y2 = max(y2, d["punta"][1] + 40)
                # y es parte de lo que se muestra: los ajustes de abajo (renglones, franjas) no lo cortan
                nucleo[2] = max(nucleo[2], d["punta"][0] + 28)
                nucleo[3] = max(nucleo[3], d["punta"][1] + 40)
        nucleo = tuple(nucleo)
        renglones = medida.get("renglones", [])
        # Aire bajo el último renglón entero que se ve (que no quede pegado al borde de abajo)
        enteros = [r for r in renglones if r[0] >= x1 - 1 and r[0] + r[2] <= x2 + 1 and r[1] >= y1 - 1
                   and r[1] + r[3] <= y2 + 1]
        if enteros:
            fondo = max(r[1] + r[3] for r in enteros)
            if y2 - fondo < AIRE_ABAJO:
                y2 = fondo + AIRE_ABAJO
        x1, y1, x2, y2 = _sin_cortar_renglones(x1, y1, x2, y2, renglones, nucleo)
        x1, y1, x2, y2 = _sin_franjas(x1, y1, x2, y2, medida.get("regiones", []), nucleo)
        x1, y1 = max(0, int(x1)), max(0, int(y1))
        x2, y2 = min(ancho, int(x2 + 0.999)), min(alto, int(y2 + 0.999))
        return {"x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1}


class _Reintentar(Exception):
    pass


def _dentro(cajas: list, recorte: dict, entero: float = 0.0) -> list:
    """Las cajas [x, y, w, h, …] que se ven en el recorte, relativas a él (con lo que traigan después, como el tamaño
    de la letra). entero: la fracción de la caja que tiene que verse (0 = cualquier parte)."""
    x0, y0, w, h = recorte["x"], recorte["y"], recorte["w"], recorte["h"]
    salida = []
    for x, y, cw, ch, *resto in cajas:
        if x + cw <= x0 or y + ch <= y0 or x >= x0 + w or y >= y0 + h:
            continue
        if entero:
            visto = (min(x + cw, x0 + w) - max(x, x0)) * (min(y + ch, y0 + h) - max(y, y0))
            if visto < entero * cw * ch:
                continue
        salida.append([round(x - x0, 1), round(y - y0, 1), round(cw, 1), round(ch, 1), *resto])
    return salida


def _sin_franjas(x1: float, y1: float, x2: float, y2: float, regiones: list, nucleo: tuple) -> tuple:
    """Si un borde del recorte deja una franja angosta (menos de FRANJA px) de otra región, como el menú oscuro a la
    izquierda, el borde se corre hasta el límite de esa región (sin cortar lo que se muestra: el núcleo)."""
    for rx, ry, rw, rh in regiones:
        for borde in (rx, rx + rw):
            if x1 < borde < x1 + FRANJA and borde <= nucleo[0]:
                x1 = borde
            if x2 - FRANJA < borde < x2 and borde >= nucleo[2]:
                x2 = borde
        for borde in (ry, ry + rh):
            if y1 < borde < y1 + FRANJA and borde <= nucleo[1]:
                y1 = borde
            if y2 - FRANJA < borde < y2 and borde >= nucleo[3]:
                y2 = borde
    return x1, y1, x2, y2


def _resumen(a: dict) -> str:
    """Una acción en pocas palabras, para los mensajes de error."""
    clave = next((k for k in a if k not in ("en", "segundos")), "?")
    valor = str(a.get(clave))
    return f"{clave} = «{valor[:40]}{'…' if len(valor) > 40 else ''}»"


def huella_del_programa() -> str:
    """Huella de las plantillas, la hoja de estilo y el JavaScript del programa: si cambia, las capturas guardadas
    pueden no coincidir con las pantallas de hoy (generar.py --sin-capturas lo avisa)."""
    h = hashlib.sha256()
    app = PROGRAMA / "app"
    for patron in ("templates/**/*.html", "static/css/*.css", "static/js/*.js"):
        for archivo in sorted(app.glob(patron)):
            h.update(archivo.relative_to(app).as_posix().encode())
            h.update(archivo.read_bytes())
    return h.hexdigest()[:16]


def huella_del_instalador() -> str:
    """Lo mismo para las figuras del instalador (LEEME, 4.7): su ventana y sus textos."""
    h = hashlib.sha256()
    carpeta = PROGRAMA / "instalador"
    for archivo in sorted(carpeta.glob("interfaz/*.*")) + [carpeta / "instalar.py"]:
        if archivo.is_file():
            h.update(archivo.relative_to(carpeta).as_posix().encode())
            h.update(archivo.read_bytes())
    return "i" + h.hexdigest()[:15]


def _sin_cortar_renglones(x1: float, y1: float, x2: float, y2: float, renglones: list, nucleo: tuple) -> tuple:
    """Corre los bordes del recorte para no cortar un renglón de texto por la mitad. Arriba y abajo: si el renglón es
    de lo que se muestra (toca el núcleo: marcas, contexto, recorte), lo incluye; si no, lo deja afuera. A los lados,
    lo incluye si está cerca."""
    for _ in range(4):
        cambio = False
        horiz = [r for r in renglones if r[0] < x2 and r[0] + r[2] > x1]
        corta = [r for r in horiz if r[1] + 1 < y1 < r[1] + r[3] - 1]
        if corta:
            arriba = min(r[1] for r in corta)
            propio = any(r[1] + r[3] > nucleo[1] for r in corta)
            y1 = arriba - 3 if propio or y1 - arriba <= 4 else min(max(r[1] + r[3] for r in corta) + 2, nucleo[1])
            cambio = True
        corta = [r for r in horiz if r[1] + 1 < y2 < r[1] + r[3] - 1]
        if corta:
            abajo = max(r[1] + r[3] for r in corta)
            propio = any(r[1] < nucleo[3] for r in corta)
            y2 = abajo + 3 if propio or abajo - y2 <= 4 else max(min(r[1] for r in corta) - 2, nucleo[3])
            cambio = True
        vert = [r for r in renglones if r[1] < y2 and r[1] + r[3] > y1]
        corta = [r for r in vert if r[0] + 1 < x1 < r[0] + r[2] - 1]
        if corta and x1 - min(r[0] for r in corta) <= 60:
            x1 = min(r[0] for r in corta) - 4
            cambio = True
        corta = [r for r in vert if r[0] + 1 < x2 < r[0] + r[2] - 1]
        if corta and max(r[0] + r[2] for r in corta) - x2 <= 60:
            x2 = max(r[0] + r[2] for r in corta) + 4
            cambio = True
        if not cambio:
            break
    return x1, y1, x2, y2


def _relativa(c: dict, recorte: dict) -> dict:
    return {"x": round(c["x"] - recorte["x"], 2), "y": round(c["y"] - recorte["y"], 2),
            "w": round(c["w"], 2), "h": round(c["h"], 2)}


def _pulsar(nav: Navegador, tecla: str) -> None:
    partes = [p.strip() for p in tecla.split("+")]
    nombres = {"esc": "Escape", "escape": "Escape", "enter": "Enter", "tab": "Tab", "abajo": "ArrowDown",
               "arriba": "ArrowUp", "izquierda": "ArrowLeft", "derecha": "ArrowRight", "inicio": "Home", "fin": "End",
               "supr": "Delete", "retroceso": "Backspace", "espacio": " "}
    principal = partes[-1]
    principal = nombres.get(principal.lower(), principal)
    mods = {p.lower() for p in partes[:-1]}
    if mods:
        nav.combo(principal if len(principal) > 1 else principal.lower(), ctrl="ctrl" in mods,
                  shift=bool(mods & {"mayús", "mayus", "shift"}), alt="alt" in mods)
    else:
        nav.tecla(principal)


def _ruido(linea: str) -> bool:
    """Mensajes de consola que no dicen nada del programa (del propio Edge sin ventana)."""
    return any(x in linea for x in ("favicon", "DevTools", "Autofill", "net::ERR_ABORTED"))


def figuras_a_capturar(manual: Manual) -> list[Figura]:
    return [f for f in manual.figuras.values() if f.capturable]


def revisar_guardadas(manual: Manual) -> list[str]:
    """Figuras capturables que no tienen su PNG y su JSON en capturas/ (para --sin-capturas)."""
    return [f.id for f in figuras_a_capturar(manual)
            if not (CAPTURAS / f"{f.id}.png").is_file() or not (CAPTURAS / f"{f.id}.json").is_file()]


def capturas_viejas(manual: Manual) -> list[str]:
    """Figuras cuyas capturas son de otra versión de las pantallas (cambió la huella del programa)."""
    actual = {"contabilidad": huella_del_programa(), "instalador": huella_del_instalador()}
    viejas = []
    for f in figuras_a_capturar(manual):
        try:
            datos = json.loads((CAPTURAS / f"{f.id}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if datos.get("huella") != actual[f.programa]:
            viejas.append(f"{f.id} ({datos.get('fecha', 'sin fecha')[:10]})")
    return viejas
