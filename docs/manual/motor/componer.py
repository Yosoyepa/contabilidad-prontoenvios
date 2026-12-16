"""Arma el manual: HTML de todas las piezas (portada, índice, portadillas, temas, contraportada), lo reparte en
páginas fijas en Edge (estilo/paginar.js), revisa cada página y lo imprime en PDF.

Medidas (mm): carta 215,9 x 279,4; caja de texto de 177,9 x 237,4; texto corrido de 125 mm de ancho. Figuras a
0,2 mm por px de pantalla (12 px de la pantalla salen a 6,8 pt). Ningún texto que se vea en una figura queda por
debajo de 6,5 pt: capturas.py mide la letra más chica de todo lo que se ve en el recorte y aquí se revisa con el ancho
con que sale la figura. La ventana entera no cabe a esa escala: se muestra por partes (recortes).

Marcadores del PDF: «Parte 1. El día a día» › «1. Abrir el programa y entrar» › «1.1 Abrir y cerrar el programa».
Salen de encabezados que no se ven (clases «oculto» y «oculto-en-linea»: se pintan en blanco casi transparente, porque
el PDF arma cada marcador con el texto pintado); lo que se ve arriba de cada tema es «Capítulo 1 · Título».
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import json
import re
from pathlib import Path

import jinja2

from . import figuras as fg
from . import marcado as mk
from .contenido import Bloque, Figura, Manual, Parte, Tema
from .rutas import CAPTURAS, ESTILO, PLANTILLAS, RECURSOS, SALIDA, ErrorDelManual

ANCHO_UTIL = 177.9
ALTO_UTIL = 237.4
ESCALA = 0.2                  # mm impresos por px de pantalla
SEPARACION = 6.0              # entre una figura y los pasos de al lado
COLUMNA_PASOS = 62.0          # ancho mínimo de la columna de pasos junto a una figura
SANGRIA_PASO = 7.0            # la columna del número de un paso
MIN_PT = 6.5                  # la letra más chica de una figura, impresa
PT_POR_MM = 72 / 25.4
SOLO = '<span class="solo">Solo la administradora</span>'
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
ICONOS = {   # trazos de app/templates/_iconos.html (20 x 20)
    "consejo": '<circle cx="10" cy="10" r="7"/><path d="M10 9.25v4.25M10 6.75h.01"/>',
    "atencion": '<path d="M10 3.5 17.5 16.5h-15L10 3.5z"/><path d="M10 8.5V12M10 14.25h.01"/>',
    "importante": '<circle cx="10" cy="10" r="7"/><path d="M10 6.5v4.25M10 13.5h.01"/>',
}
ROTULOS = {"consejo": "Consejo", "atencion": "Atención", "importante": "Importante"}


def esc(t) -> str:
    return html.escape(str(t), quote=True)


def _misma_marca(en: str, guardada: dict) -> bool:
    """¿La marca del contenido es la de la captura guardada? capturas.py guarda el selector tal como está en el
    contenido («en_plantilla», con sus llaves sin llenar: {cuenta_nequi1}) y lleno («en»). En una captura de antes, que
    solo tiene el lleno, cada {llave} del contenido vale por cualquier texto."""
    if "en_plantilla" in guardada:
        return en == guardada["en_plantilla"]
    patron = re.sub(r"\\\{[a-z][a-z0-9_]*\\\}", ".+?", re.escape(en))
    return re.fullmatch(patron, guardada.get("en") or "", re.S) is not None


def mm(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".") + "mm"


class Compositor:
    def __init__(self, manual: Manual, capturas: Path = CAPTURAS, salida: Path = SALIDA):
        self.manual = manual
        self.capturas = capturas
        self.salida = salida
        self.problemas: list[str] = []
        self.avisos: list[str] = []        # lo que conviene mirar, pero no impide armar
        self.paso = 0
        self.tema: Tema | None = None
        self._datos: dict[str, dict] = {}
        self.env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(PLANTILLAS)), autoescape=False,
                                      trim_blocks=True, lstrip_blocks=True)

    # ------------------------------------------------------------------ datos de las figuras
    def datos(self, fig: Figura) -> dict:
        if fig.id not in self._datos:
            if fig.dibujo:
                self._datos[fig.id] = fg.dibujo(fig.dibujo)
            else:
                archivo = self.capturas / f"{fig.id}.json"
                if not archivo.is_file() or not (self.capturas / f"{fig.id}.png").is_file():
                    raise ErrorDelManual(f"Falta la captura de la figura «{fig.id}» en {self.capturas}. Genere sin "
                                         "--sin-capturas para hacerla.")
                self._datos[fig.id] = json.loads(archivo.read_text(encoding="utf-8"))
        return self._datos[fig.id]

    def ancho_natural(self, fig: Figura) -> float:
        d = self.datos(fig)
        if fig.ancho:
            return float(fig.ancho)
        return d["recorte"]["w"] * ESCALA

    # ------------------------------------------------------------------ HTML de una figura
    def figura(self, fig: Figura, ancho: float, numeros: list, leyenda: str | None) -> str:
        d = self._con_opciones(fig, self.datos(fig))
        w, h = d["recorte"]["w"], d["recorte"]["h"]
        barra = fg.BARRA_MARCO if d.get("marco") else 0
        k = w / ancho                          # unidades de la figura por mm impreso
        alto = (h + barra) / k
        self._revisar_letra(fig, d, ancho)
        capa = fg.capa(d, numeros, k, w, h + barra, barra, bool(fig.atenuar), self.avisos)
        fondo = ""
        img = ""
        if d.get("dibujo"):
            fondo = f'<g transform="translate(0,{barra})">{d["svg"]}</g>'
        else:
            img = (f'<img class="fig-img" src="../capturas/{esc(d["png"])}" alt="" '
                   f'style="top:{mm(barra / k)};width:{mm(ancho)};height:{mm(h / k)}">')
        marco = fg.marco_svg(w, h + barra, d.get("titulo_pagina", ""), k) if barra else ""
        leyenda = fig.leyenda if leyenda is None else leyenda
        pie = f"<figcaption>{mk.en_linea_atada(leyenda)}</figcaption>" if leyenda else ""
        borde = "" if barra else " con-borde"
        return (f'<figure class="fig" id="f-{esc(fig.id)}" style="width:{mm(ancho)}">'
                f'<div class="fig-lienzo{borde}" style="width:{mm(ancho)};height:{mm(alto)}">{img}'
                f'<svg class="fig-capa" viewBox="0 0 {w} {h + barra}" width="{mm(ancho)}" height="{mm(alto)}" '
                f'aria-hidden="true">{fondo}{marco}{capa}</svg></div>{pie}</figure>')

    def _con_opciones(self, fig: Figura, d: dict) -> dict:
        """Las opciones de una marca que no cambian la captura (número, lado, recuadro y tecla) se toman del contenido:
        se pueden cambiar y volver a armar con --sin-capturas. Si cambió qué se marca, hay que capturar otra vez."""
        if fig.dibujo or not fig.marcas:
            return d
        guardadas = d.get("marcas", [])
        if len(guardadas) != len(fig.marcas) or any(not _misma_marca(m.en, g) or m.tipo != g.get("tipo")
                                                    for m, g in zip(fig.marcas, guardadas)):
            self.problemas.append(f"Figura «{fig.id}»: sus marcas cambiaron desde la captura guardada. Genere sin "
                                  "--sin-capturas para capturarla otra vez.")
            return d
        marcas = [{**g, "numero": m.numero, "lado": m.lado, "recuadro": m.recuadro, "tecla": m.tecla}
                  for m, g in zip(fig.marcas, guardadas)]
        return {**d, "marcas": marcas}

    def _revisar_letra(self, fig: Figura, d: dict, ancho: float) -> None:
        """La letra más chica que se ve en la figura (medida en la captura) no puede salir por debajo de MIN_PT."""
        mm_px = ancho / d["recorte"]["w"]
        px = d.get("letra_min_px") or min(d.get("letra_base_px", 14), d.get("letra_marcas_px", 14))
        pt = px * mm_px * PT_POR_MM
        donde = f"Figura «{fig.id}» ({self.tema.capitulo.archivo.name}, tema «{self.tema.id}»)" if self.tema else fig.id
        if pt < MIN_PT - 0.05:
            self.problemas.append(f"{donde}: el texto más chico de la pantalla saldría a {pt:.1f} pt (mínimo {MIN_PT} "
                                  f"pt) con {ancho:.0f} mm de ancho. Recorte menos pantalla (recorte = \"#selector\", "
                                  "menos contexto o margen), oculte lo que no hace falta (ocultar = [...]) o póngala "
                                  "debajo de los pasos (disposicion = \"debajo\").")

    def _numeros(self, fig: Figura, inicio: int, fin: int | None) -> list:
        salida, siguiente = [], inicio
        marcas = fig.marcas
        if fig.dibujo and not marcas:      # los dibujos traen sus marcas (numero None = el que sigue; 0 = sin número)
            from .contenido import Marca
            marcas = [Marca(m["en"], m["tipo"], m.get("tecla"), m.get("numero")) for m in self.datos(fig)["marcas"]]
        for i, m in enumerate(marcas, 1):
            if m.numero is not None:
                salida.append(m.numero or None)
            else:
                salida.append(siguiente)
                siguiente += 1
            if fin is not None and salida[-1] is not None and not inicio <= salida[-1] <= fin:
                self.problemas.append(f"Figura «{fig.id}», marca {i}: lleva el número {salida[-1]}, pero los pasos de "
                                      f"su bloque van del {inicio} al {fin}. Ponga numero = … en la marca.")
        distintos = {n for n in salida if n is not None}
        if len(distintos) > 5:
            self.problemas.append(f"Figura «{fig.id}»: lleva {len(distintos)} números y como mucho van cinco (PLAN.md, "
                                  "4.1). Pártala en dos figuras o recorte una parte.")
        return salida

    # ------------------------------------------------------------------ piezas de un tema
    def _pasos(self, textos: list[str]) -> list[str]:
        piezas = []
        for t in textos:
            self.paso += 1
            piezas.append(f'<div class="pieza paso" data-desc="paso {self.paso}">{mk.circulo_html(self.paso, "paso-num")}'
                          f'<div class="paso-texto">{mk.parrafos(t)}</div></div>')
        return piezas

    def bloque(self, b: Bloque) -> list[str]:
        d = b.datos
        t = b.tipo
        # Los pasos siguen su numeración en todo el tema, también después de un subtítulo (así lo usan los capítulos
        # escritos: una tarea larga partida en dos listas). «inicio = N» en un paso o unos pasos los numera desde N: con
        # inicio = 1, un segundo procedimiento del mismo tema empieza otra vez en 1 (LEEME 3.4).
        if t in ("paso", "pasos") and "inicio" in d:
            self.paso = d["inicio"] - 1
        if t == "texto":
            # Un párrafo que termina en «:» presenta lo que sigue (una lista, una tabla): nunca queda solo al pie de una
            # página, como un subtítulo (pedido de la ronda 2)
            return [f'<div class="pieza texto{" con-siguiente" if p.rstrip().endswith(":") else ""}" '
                    f'data-desc="texto «{esc(mk.solo_texto(p)[:40])}»">{mk.parrafos(p)}</div>'
                    for p in re.split(r"\n\s*\n", d["texto"].strip()) if p.strip()]
        if t == "subtitulo":   # sin <h…>: los marcadores del PDF llegan hasta los temas
            return [f'<p class="pieza subtitulo con-siguiente" data-desc="subtítulo">{mk.en_linea(d["subtitulo"])}</p>']
        if t in ("consejo", "atencion", "importante"):
            rotulo = d.get("titulo") or ROTULOS[t]
            cuerpo = mk.parrafos(d[t])
            cuerpo = cuerpo.replace("<p>", f'<p><strong class="nota-rotulo">{esc(rotulo)}</strong>', 1)
            return [f'<aside class="pieza nota nota-{t}" data-desc="{t}"><svg viewBox="0 0 20 20" aria-hidden="true">'
                    f'{ICONOS[t]}</svg><div>{cuerpo}</div></aside>']
        if t == "lista":
            items = "".join(f"<li>{mk.en_linea_atada(x)}</li>" for x in d["lista"])
            return [f'<ul class="pieza lista" data-desc="lista">{items}</ul>']
        if t == "tabla":
            return [self._tabla(d["tabla"])]
        if t == "problema":
            return [f'<div class="pieza problema" data-desc="problema «{esc(mk.solo_texto(d["problema"])[:40])}»">'
                    f'<div class="problema-que">{mk.parrafos(d["problema"])}'
                    f'</div><div class="problema-hacer">{mk.parrafos(d["solucion"])}</div></div>']
        if t == "termino":
            # ver = "id": dónde se explica, con su página («Sección 3.4, página 23»: Compositor.referencias la llena)
            ver = ""
            if d.get("ver"):
                capitulos = {c.clave: c for c in self._todos_los_capitulos()}
                temas = {x.id: x for c in capitulos.values() for x in c.temas}
                if d["ver"] not in capitulos and d["ver"] not in temas:
                    raise ErrorDelManual(f"Término «{d['termino']}»: ver = \"{d['ver']}\" no es el id de una sección "
                                         "ni la clave de un capítulo.")
                cap = d["ver"] in capitulos or temas[d["ver"]].capitulo.tema_unico
                ver = (f'<p class="termino-ver">{"Capítulo" if cap else "Sección"} '
                       f'<a class="ref" data-ref="{esc(d["ver"])}"></a>.</p>')
            return [f'<dl class="pieza termino" data-desc="término"><dt>{mk.en_linea(d["termino"])}</dt>'
                    f'<dd>{mk.parrafos(d["definicion"])}{ver}</dd></dl>']
        if t == "zonas":
            def zona(z):
                if z.get("texto"):
                    return f'<b>{mk.en_linea(z["nombre"])}</b> {mk.en_linea_atada(z["texto"])}'
                return f'<b>{mk.en_linea_atada(z["nombre"])}</b>'
            filas = "".join(f'<div class="zona">{mk.circulo_html(z["numero"])}<div>{zona(z)}</div></div>'
                            for z in d["zonas"])
            if not d.get("figura"):
                return [f'<div class="pieza zonas" data-desc="zonas">{filas}</div>']
            fig = self.manual.figuras[d["figura"]]
            natural = self.ancho_natural(fig)
            # Como con los pasos: la figura al lado de la lista si cabe sin achicarse; si no, arriba y a su tamaño
            disposicion = d.get("disposicion") or ("al_lado" if natural <= ANCHO_UTIL - SEPARACION - COLUMNA_PASOS
                                                   else "debajo")
            if disposicion == "debajo":
                figura = self.figura(fig, min(natural, ANCHO_UTIL), self._numeros(fig, 1, None), d.get("leyenda"))
                return [f'<div class="pieza fig-sola con-siguiente" data-desc="figura «{esc(fig.id)}»">{figura}</div>',
                        f'<div class="pieza zonas" data-desc="zonas de «{esc(fig.id)}»">{filas}</div>']
            ancho = min(natural, ANCHO_UTIL - SEPARACION - COLUMNA_PASOS)
            figura = self.figura(fig, ancho, self._numeros(fig, 1, None), d.get("leyenda"))
            return [f'<div class="pieza fila-figura fila-zonas" data-desc="figura «{esc(fig.id)}» con sus zonas">'
                    f'{figura}<div class="fila-pasos zonas">{filas}</div></div>']
        if t == "muestras":
            tabla = self._muestras(d["muestras"], int(d.get("columnas", 1)))
            if not d.get("figura"):
                return [tabla]
            fig = self.manual.figuras[d["figura"]]
            ancho = min(self.ancho_natural(fig), ANCHO_UTIL - SEPARACION - COLUMNA_PASOS)
            figura = self.figura(fig, ancho, self._numeros(fig, 1, None), d.get("leyenda"))
            return [f'<div class="pieza fila-figura fila-muestras" data-desc="ejemplo «{esc(fig.id)}» y convenciones">'
                    f'{figura}<div class="fila-pasos">{tabla.replace("pieza dividible ", "")}</div></div>']
        if t == "figura":
            fig = self.manual.figuras[d["figura"]]
            ancho = min(self.ancho_natural(fig), ANCHO_UTIL)
            numeros = self._numeros(fig, 1, None)
            return [f'<div class="pieza fig-sola" data-desc="figura «{esc(fig.id)}»">'
                    f'{self.figura(fig, ancho, numeros, d.get("leyenda"))}</div>']
        if t == "figuras":
            figs = [self.manual.figuras[x] for x in d["figuras"]]
            naturales = [self.ancho_natural(f) for f in figs]
            libre = ANCHO_UTIL - SEPARACION * (len(figs) - 1)
            factor = min(1.0, libre / sum(naturales))
            partes = [self.figura(f, a * factor, self._numeros(f, 1, None), None) for f, a in zip(figs, naturales)]
            return [f'<div class="pieza fila-figuras" data-desc="figuras «{esc(", ".join(d["figuras"]))}»">'
                    + "".join(partes) + "</div>"]
        if t == "paso":
            primero = self.paso + 1
            if not d.get("figura"):
                return self._pasos([d["paso"]])
            fig = self.manual.figuras[d["figura"]]
            ancho = min(self.ancho_natural(fig), ANCHO_UTIL - SANGRIA_PASO)
            self.paso += 1
            figura = self.figura(fig, ancho, self._numeros(fig, primero, primero), d.get("leyenda"))
            return [f'<div class="pieza paso" data-desc="paso {self.paso} con la figura «{esc(fig.id)}»">'
                    f'{mk.circulo_html(self.paso, "paso-num")}<div class="paso-texto">{mk.parrafos(d["paso"])}'
                    f'{figura}</div></div>']
        if t == "pasos":
            textos = d["pasos"]
            if not d.get("figura"):
                return self._pasos(textos)
            fig = self.manual.figuras[d["figura"]]
            primero = self.paso + 1
            ultimo = self.paso + len(textos)
            natural = self.ancho_natural(fig)
            disposicion = d.get("disposicion") or ("al_lado" if natural <= ANCHO_UTIL - SEPARACION - COLUMNA_PASOS
                                                   else "debajo")
            if disposicion == "al_lado":
                ancho = min(natural, ANCHO_UTIL - SEPARACION - COLUMNA_PASOS)
                figura = self.figura(fig, ancho, self._numeros(fig, primero, ultimo), d.get("leyenda"))
                pasos = "".join(self._pasos(textos)).replace('class="pieza paso"', 'class="paso"')
                return [f'<div class="pieza fila-figura" data-desc="figura «{esc(fig.id)}» con los pasos {primero} a '
                        f'{ultimo}">{figura}<div class="fila-pasos">{pasos}</div></div>']
            figura = self.figura(fig, min(natural, ANCHO_UTIL), self._numeros(fig, primero, ultimo), d.get("leyenda"))
            return ([f'<div class="pieza fig-sola con-siguiente" data-desc="figura «{esc(fig.id)}»">{figura}</div>']
                    + self._pasos(textos))
        raise ErrorDelManual(f"Bloque desconocido: {t}")

    def _tabla(self, tabla: dict) -> str:
        columnas = tabla.get("columnas") or []
        anchos = tabla.get("anchos") or []
        col = "".join(f'<col style="width:{a}%">' for a in anchos)
        cabeza = ("<thead><tr>" + "".join(f"<th>{mk.en_linea(c)}</th>" for c in columnas) + "</tr></thead>"
                  if columnas else "")
        filas = "".join("<tr>" + "".join(f"<td>{mk.en_linea_atada(c)}</td>" for c in fila) + "</tr>"
                        for fila in tabla["filas"])
        return (f'<div class="pieza dividible tabla-pieza" data-desc="tabla"><table class="tabla">'
                f'{"<colgroup>" + col + "</colgroup>" if col else ""}{cabeza}<tbody>{filas}</tbody></table></div>')

    def _muestras(self, lista: list[dict], columnas: int = 1) -> str:
        """Tabla de «Cómo usar este manual»: cómo se ve cada marca y qué quiere decir. Con columnas = 2, dos pares por
        renglón (para que quepa en la misma página que el ejemplo)."""
        celdas = []
        for s in lista:
            simbolo = s["simbolo"]
            if simbolo in ("numero", "recuadro", "puntero", "doble-clic", "cursor"):
                ver = fg.muestra(simbolo)
            elif simbolo == "tecla":
                ver = s.get("ejemplo") and mk.en_linea(s["ejemplo"]) or mk.tecla_html("Enter")
            elif simbolo == "negrita":
                ver = mk.en_linea(s.get("ejemplo") or "**Guardar**")
            elif simbolo == "solo":
                ver = SOLO
            elif simbolo == "ruta":
                ver = mk.en_linea(s.get("ejemplo") or "((Configuración › Usuarios))")
            else:
                ver = (f'<span class="nota nota-{simbolo} nota-muestra"><svg viewBox="0 0 20 20" aria-hidden="true">'
                       f'{ICONOS[simbolo]}</svg><strong class="nota-rotulo">{ROTULOS[simbolo]}</strong></span>')
            celdas.append(f'<td class="muestra-celda">{ver}</td><td>{mk.en_linea_atada(s["texto"])}</td>')
        columnas = 2 if columnas == 2 else 1
        filas = []
        for i in range(0, len(celdas), columnas):
            grupo = celdas[i:i + columnas]
            while len(grupo) < columnas:
                grupo.append('<td></td><td></td>')
            filas.append("<tr>" + '<td class="hueco"></td>'.join(grupo) + "</tr>")
        if columnas == 2:
            col = '<col><col><col style="width:6mm"><col><col>'   # «Así se ve» se ajusta a su contenido (CSS)
            cabeza = ('<tr><th>Así se ve</th><th>Qué quiere decir</th><th class="hueco"></th><th>Así se ve</th>'
                      '<th>Qué quiere decir</th></tr>')
        else:
            col = '<col style="width:27mm"><col>'
            cabeza = '<tr><th>Así se ve</th><th>Qué quiere decir</th></tr>'
        return (f'<div class="pieza dividible tabla-pieza muestras muestras-{columnas}" data-desc="convenciones">'
                f'<table class="tabla"><colgroup>{col}</colgroup><thead>{cabeza}</thead><tbody>{"".join(filas)}</tbody>'
                f'</table></div>')

    def cabeza(self, t: Tema, parte: Parte, como_parte: bool, primero_del_capitulo: bool) -> str:
        """Encabezado del tema: arriba, «Capítulo N · Título» (siempre igual); el título del tema con su número; para
        qué sirve; dónde y quién. Los marcadores del PDF salen de encabezados que no se ven: parte (h1) › capítulo (h2)
        › tema (h3). Un capítulo de un solo tema es h2 («16. Teclas rápidas»); los preliminares, h1."""
        c = t.capitulo
        ocultos = []
        if c.numero is None:                       # preliminares («Cómo usar este manual»)
            kicker = f'<p class="kicker">{esc(c.titulo)}</p>'
            nivel, prefijo = 1, ""
        else:
            if como_parte:                         # la parte no tiene portadilla: su marcador va aquí
                ocultos.append(f'<h1 class="oculto" id="p-{esc(parte.clave)}">Parte {parte.numero}. '
                               f'{esc(parte.titulo)}</h1>')
            if primero_del_capitulo and not c.tema_unico:
                ocultos.append(f'<h2 class="oculto" id="c-{esc(c.clave)}">{c.numero}. {esc(c.titulo)}</h2>')
            kicker = f'<p class="kicker">Capítulo {c.numero} <span aria-hidden="true">·</span> {esc(c.titulo)}</p>'
            nivel = 2 if c.tema_unico else 3
            # espacio duro: uno común al final de la caja no se pinta y el marcador saldría «16.Teclas rápidas»
            prefijo = f'<span class="oculto-en-linea">{c.numero}.&nbsp;</span>' if c.tema_unico else ""
        numero = (f'<span class="titulo-num">{esc(t.numero)}</span> '
                  if t.numero and not c.tema_unico else "")
        titulo = (f'<div class="titulo-fila"><h{nivel} class="titulo-tema" id="t-{esc(t.id)}">{prefijo}{numero}'
                  f'{mk.en_linea(t.titulo)}</h{nivel}></div>')
        para_que = (f'<p class="para-que">{mk.en_linea_atada(" ".join(t.para_que.split()))}</p>'
                    if t.para_que else "")
        filas = []
        if t.donde:
            filas.append(f"<div><dt>Dónde</dt><dd>{mk.en_linea(t.donde)}</dd></div>")
        if t.quien and not t.solo_administradora:
            filas.append(f"<div><dt>Quién</dt><dd>{mk.en_linea(t.quien)}</dd></div>")
        if t.solo_administradora:
            filas.append(f'<div class="solo-fila">{SOLO}</div>')
        donde = f'<dl class="donde">{"".join(filas)}</dl>' if filas else ""
        return (f'<header class="pieza cabeza-tema con-siguiente" data-desc="título del tema">{"".join(ocultos)}'
                f'{kicker}{titulo}{para_que}{donde}</header>')

    def flujo_tema(self, t: Tema, parte: Parte, como_parte: bool, primero_del_capitulo: bool = False) -> str:
        self.tema = t
        self.paso = 0
        piezas = [self.cabeza(t, parte, como_parte, primero_del_capitulo)]
        cabeza_puesta = False
        for b in t.bloques:
            if b.tipo in ("problema", "subtitulo") and not cabeza_puesta and any(x.tipo == "problema" for x in t.bloques):
                piezas.append('<div class="pieza problemas-cabeza con-siguiente" data-desc="encabezado"><span>Qué pasa'
                              '</span><span>Qué hacer</span></div>')
                cabeza_puesta = True
            piezas.extend(self.bloque(b))
        pie = f'Manual de uso <span aria-hidden="true">·</span> {esc(t.capitulo.titulo)}'
        return (f'<div class="flujo" data-nombre="{esc(t.id)}" data-titulo="{esc(mk.solo_texto(t.titulo))}" '
                f'data-capitulo="{esc(t.capitulo.titulo)}" data-pie="{esc(pie)}">' + "".join(piezas) + "</div>")

    @staticmethod
    def filas_de_capitulos(capitulos) -> list[dict]:
        """Renglones de un índice: capítulo (con su número) y sus temas (1.1, 1.2…). Un capítulo de un solo tema con
        su mismo título va en un solo renglón; los preliminares, sin número. «solo»: la marca «Solo la administradora»,
        solo donde limita (en el capítulo si todo él es de la administradora; si no, en el tema)."""
        filas = []
        for c in capitulos:
            if c.numero is None:
                filas.extend({"nivel": 1, "numero": "", "titulo": mk.en_linea(t.titulo), "destino": f"t-{t.id}",
                              "capitulo": False, "siguen": False, "solo": False} for t in c.temas)
                continue
            filas.append({"nivel": 1, "numero": str(c.numero), "titulo": esc(c.titulo),
                          "destino": f"t-{c.temas[0].id}", "capitulo": True, "siguen": not c.tema_unico,
                          "solo": c.solo_administradora})
            if not c.tema_unico:
                filas.extend({"nivel": 2, "numero": t.numero, "titulo": mk.en_linea(t.titulo), "destino": f"t-{t.id}",
                              "capitulo": False, "siguen": False,
                              "solo": t.solo_administradora and not c.solo_administradora} for t in c.temas)
        return filas

    def flujo_indice(self) -> str:
        piezas = ['<div class="pieza indice-cabeza con-siguiente" data-desc="título del índice"><p class="kicker">'
                  f'{esc(self.manual.producto)}</p><h1 id="contenido">Contenido</h1></div>']
        for parte in self.manual.partes:
            if parte.numero is not None:
                destino = f"p-{parte.clave}"
                piezas.append(f'<div class="pieza indice-parte con-siguiente" data-desc="renglón de la parte '
                              f'{parte.numero} del índice"><a class="txt" href="#{esc(destino)}">Parte {parte.numero}'
                              f' <span aria-hidden="true">·</span> {esc(parte.titulo)}</a><span class="puntos"></span>'
                              f'<span class="num" data-pagina-de="{esc(destino)}"></span></div>')
            for f in self.filas_de_capitulos(parte.capitulos):
                # Solo el renglón de un capítulo con temas debajo se lleva con el que sigue (M-1: el de un capítulo de
                # un solo tema es un renglón como los demás)
                clase = (f"pieza indice-entrada nivel-{f['nivel']}" + (" indice-capitulo" if f["capitulo"] else "")
                         + (" con-siguiente" if f["siguen"] else ""))
                numero = f'<span class="n">{esc(f["numero"])}</span>' if f["numero"] else ""
                solo = SOLO if f["solo"] else ""
                piezas.append(f'<a class="{clase}" href="#{esc(f["destino"])}" data-desc="renglón del índice '
                              f'«{esc(mk.solo_texto(re.sub(r"<[^>]+>", "", f["titulo"]))[:30])}»">{numero}'
                              f'<span class="txt">{f["titulo"]}</span>{solo}<span class="puntos"></span>'
                              f'<span class="num" data-pagina-de="{esc(f["destino"])}"></span></a>')
        pie = 'Manual de uso <span aria-hidden="true">·</span> Contenido'
        return (f'<div class="flujo" data-nombre="contenido" data-taller="índice" data-titulo="Contenido" '
                f'data-pie="{esc(pie)}">' + "".join(piezas) + "</div>")

    @staticmethod
    def filas_de_portadilla(p: Parte) -> list[dict]:
        """La portadilla lista solo los capítulos de la parte (número, título, qué se aprende y, si limita, «Solo la
        administradora»), sin números de página: las secciones y las páginas están en el contenido."""
        return [{"numero": c.numero, "titulo": esc(c.titulo), "destino": f"t-{c.temas[0].id}",
                 "resumen": mk.en_linea_atada(c.resumen) if c.resumen else "",
                 "solo": SOLO if c.solo_administradora else ""} for c in p.capitulos if c.numero is not None]

    # ------------------------------------------------------------------ referencias (sección @[id])
    def referencias(self, documento: str) -> str:
        """Cambia cada @[id] (ya convertido en <a class="ref" data-ref>) por «1.2, página N» con su enlace. Revisa que
        el texto diga «sección» antes de un tema y «capítulo» antes de un capítulo."""
        capitulos = {c.clave: c for c in self._todos_los_capitulos()}
        temas = {t.id: t for c in capitulos.values() for t in c.temas}
        presentes = {t.id for t in self.manual.temas()}

        def cambiar(m: re.Match) -> str:
            antes, ref = m.group(1), m.group(2)
            if ref in capitulos:
                c = capitulos[ref]
                numero, palabra, destino = str(c.numero), "capítulo", c.temas[0].id
            else:
                t = temas[ref]
                unico = t.capitulo.tema_unico
                numero, palabra, destino = t.numero, ("capítulo" if unico else "sección"), t.id
            previa = re.sub(r"<[^>]+>", "", antes).rstrip().lower()
            if not re.search(r"(sección|secciones|capítulo|capítulos|\by|,)$", previa):
                self.problemas.append(f"Referencia @[{ref}]: escriba «{palabra} @[{ref}]» (el número sale solo).")
            elif previa.endswith(("sección", "secciones", "capítulo", "capítulos")) and not previa.endswith(
                    (palabra, palabra + "s", "secciones" if palabra == "sección" else "capítulos")):
                self.problemas.append(f"Referencia @[{ref}]: es un{'' if palabra == 'capítulo' else 'a'} {palabra}; "
                                      f"escriba «{palabra} @[{ref}]».")
            if destino in presentes:
                return (f'{antes}<a class="ref" href="#t-{esc(destino)}">{esc(numero)}, página '
                        f'<span data-pagina-de="t-{esc(destino)}"></span></a>')
            return f'{antes}<span class="ref">{esc(numero)}</span>'

        return re.sub(r'((?:[^<>]|<b[^>]*>|</b>){0,40})<a class="ref" data-ref="([a-z0-9-]+)"></a>', cambiar, documento)

    def _todos_los_capitulos(self):
        """Los capítulos del manual completo (las referencias pueden apuntar fuera de la muestra)."""
        return (self.manual.completo or self.manual).capitulos()

    # ------------------------------------------------------------------ documento
    def armar(self, nombre: str = "manual", indice: bool = True) -> Path:
        """Arma el HTML. indice = False: sin la página de contenido (generar.py --capitulo)."""
        hoy = dt.date.today()
        fecha = f"{MESES[hoy.month - 1].capitalize()} de {hoy.year}"
        partes_html = []
        inicio = [p for p in self.manual.partes if p.clave == "inicio"]
        cuerpo = [p for p in self.manual.partes if p.clave != "inicio"]
        portada = self.env.get_template("portada.html").render(m=self.manual, fecha=fecha,
                                                                logo=_svg_datos("marca/eu-horizontal-color.svg"))
        partes_html.append(portada)
        for p in inicio:
            partes_html.extend(self._parte(p))
        if indice:
            partes_html.append(self.flujo_indice())
        for p in cuerpo:
            partes_html.extend(self._parte(p))
        partes_html.append(self.env.get_template("contraportada.html").render(
            m=self.manual, fecha=fecha, monograma=_svg_datos("marca/eu-monograma-color.svg")))
        galera = self.referencias("\n".join(partes_html))
        if self.problemas:
            raise ErrorDelManual("No se puede armar el manual:\n  - " + "\n  - ".join(self.problemas))
        css = (ESTILO / "manual.css").read_text(encoding="utf-8")
        for peso in ("400", "700"):
            datos = base64.b64encode((RECURSOS / "fuentes" / f"InstrumentSans-{peso}.ttf").read_bytes()).decode("ascii")
            css = css.replace(f'url("recursos/fuentes/InstrumentSans-{peso}.ttf")', f'url(data:font/ttf;base64,{datos})')
        documento = self.env.get_template("documento.html").render(
            titulo=f"{self.manual.titulo} · {self.manual.producto}", css=css, galera=galera,
            js=(ESTILO / "paginar.js").read_text(encoding="utf-8"))
        self.salida.mkdir(parents=True, exist_ok=True)
        ruta = self.salida / f"{nombre}.html"
        ruta.write_text(documento, encoding="utf-8")
        return ruta

    def _parte(self, p: Parte) -> list[str]:
        salida = []
        if p.portadilla and p.numero is not None:
            salida.append(self.env.get_template("portadilla.html").render(
                p=p, filas=self.filas_de_portadilla(p), resumen=mk.en_linea_atada(p.resumen) if p.resumen else ""))
        primero = True
        for c in p.capitulos:
            for i, t in enumerate(c.temas):
                como_parte = primero and not p.portadilla and p.numero is not None
                salida.append(self.flujo_tema(t, p, como_parte=como_parte, primero_del_capitulo=i == 0))
                primero = False
        return salida


def _svg_datos(nombre: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode((RECURSOS / nombre).read_bytes()).decode("ascii")


# ---------------------------------------------------------------------------------------------------- impresión
def paginar_e_imprimir(nav, html_ruta: Path, pdf_ruta: Path) -> dict:
    """Abre el HTML en Edge, reparte en páginas, revisa y, si todo está bien, imprime el PDF. Devuelve el informe."""
    nav.ir(html_ruta.resolve().as_uri(), tiempo=60)
    informe = nav.js("__paginarManual()", espera=180)
    revision = nav.js("__revisarManual()", espera=180)
    problemas = list(informe.get("problemas", [])) + list(revision.get("problemas", []))
    if problemas:
        raise ErrorDelManual("Hay páginas con problemas:\n  - " + "\n  - ".join(mensajes(problemas)))
    nav.pdf(pdf_ruta, generateDocumentOutline=True, generateTaggedPDF=True)
    return revision


def mensajes(problemas: list[dict]) -> list[str]:
    """Un solo mensaje por pieza: una pieza que no cabe en una página da «grande» al repartir y «sobra» al revisar."""
    vistos: set = set()
    salida = []
    for p in problemas:
        clave = (p.get("flujo"), p.get("pieza")) if p.get("que") in ("grande", "sobra") else None
        if clave and clave in vistos:
            continue
        if clave:
            vistos.add(clave)
        texto = describir(p)
        if texto not in salida:
            salida.append(texto)
    return salida


def _consejo(pieza: str, taller: str) -> str:
    """Qué hacer cuando una pieza no cabe, según qué es."""
    if taller:
        return (f"Es una pieza que arma el Taller ({taller}), no un texto del contenido: avise a quien mantiene el "
                "Taller (motor/componer.py y estilo/manual.css).")
    if "figura" in pieza or pieza.startswith("ejemplo"):
        return "Achique la figura (ancho = …), recorte menos pantalla o ponga los pasos debajo (disposicion = \"debajo\")."
    if pieza.startswith("tabla") or pieza == "convenciones":
        return "Parta la tabla en dos bloques o acorte las filas."
    if pieza.startswith(("texto", "paso", "consejo", "atencion", "importante", "lista", "problema", "término")):
        return "Parta el texto en dos bloques (una línea en blanco separa párrafos) o acórtelo."
    if pieza.startswith("título"):
        return "Acorte el «para qué» del tema o lo que sigue al título."
    return "Achique esa pieza o pártala en dos bloques."


def describir(p: dict) -> str:
    que = p.get("que")
    flujo = p.get("flujo") or ""
    taller = p.get("taller") or ("portadilla" if flujo.startswith("parte-") else "")
    donde = (f"página {p.get('pagina')} (tema «{flujo}»)" if p.get("pagina") else f"tema «{flujo}»")
    if taller:
        donde = f"página {p.get('pagina')} ({taller})" if p.get("pagina") else taller
    pieza = p.get("pieza") or ""
    if que == "grande":
        return (f"{donde}: la pieza «{pieza}» mide {p['mm']:.1f} mm de alto y en una página caben {p['alto']:.1f} mm. "
                + _consejo(pieza, taller))
    if que == "sobra":
        return f"{donde}: la pieza «{pieza}» se pasa {p['mm']:.1f} mm del borde de abajo. " + _consejo(pieza, taller)
    if que == "ancho":
        return f"{donde}: «{pieza}» se sale {p['mm']:.1f} mm por el lado. " + _consejo(pieza, taller)
    if que == "solo-titulo":
        return (f"{donde}: la página queda solo con «{pieza or 'el título'}»; lo que sigue no cabe debajo. "
                + _consejo(p.get("siguiente") or "", taller))
    if que == "letra":
        return f"{donde}: hay texto a {p['pt']:.1f} pt (mínimo 8 pt): «{p.get('texto')}»."
    if que == "familia":
        return f"{donde}: hay texto que no está en Instrument Sans: «{p.get('texto')}»."
    if que == "imagen":
        return f"{donde}: no cargó la imagen {p.get('src')}."
    if que == "fuente":
        return f"No cargaron las dos letras de Instrument Sans (cargadas: {p.get('cargadas')})."
    return json.dumps(p, ensure_ascii=False)
