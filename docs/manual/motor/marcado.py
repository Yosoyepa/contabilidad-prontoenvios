"""Marcado del texto del manual (en los TOML de contenido) a HTML.

    **Guardar**                 nombre de un botón, campo, menú u opción, tal como se ve en pantalla (negrita)
    [[Enter]]  [[Ctrl+B]]       teclas (tapas de tecla); «Ctrl+B» sale como dos tapas unidas por «+»
    ((Configuración › Usuarios)) camino en el programa (migas); separe con › o con >
    {2}                         el número de un paso o de una marca de figura (círculo azul noche)
    sección @[entrar]           referencia a un tema (o capítulo @[clave]): sale «sección 1.2, página 6», con enlace
    «...»                       comillas latinas, tal cual
    ···                         el botón de más opciones (tres puntos medios): sale dibujado, como en la pantalla
    Una línea en blanco separa párrafos. \\* \\[ \\( \\{ \\@ escriben el carácter tal cual.
"""
from __future__ import annotations

import html
import re

ESCAPES = {"\\*": "\x01", "\\[": "\x02", "\\(": "\x03", "\\{": "\x04", "\\]": "\x05", "\\)": "\x06", "\\}": "\x07",
           "\\@": "\x08"}
DEVOLVER = {"\x01": "*", "\x02": "[", "\x03": "(", "\x04": "{", "\x05": "]", "\x06": ")", "\x07": "}", "\x08": "@"}

_NEGRITA = re.compile(r"\*\*(.+?)\*\*", re.S)
_TECLAS = re.compile(r"\[\[(.+?)\]\]")
_RUTA = re.compile(r"\(\((.+?)\)\)")
_NUMERO = re.compile(r"\{(\d{1,2})\}")
REFERENCIA = re.compile(r"@\[([a-z0-9][a-z0-9-]*)\]")
NOMBRES_TECLA = {"windows": "Windows", "win": "Windows", "esc": "Esc", "enter": "Enter", "tab": "Tab",
                 "mayus": "Mayús", "mayús": "Mayús", "shift": "Mayús", "ctrl": "Ctrl", "alt": "Alt",
                 "supr": "Supr", "inicio": "Inicio", "fin": "Fin", "espacio": "Espacio", "retroceso": "Retroceso",
                 "bloq mayús": "Bloq Mayús", "bloq mayus": "Bloq Mayús"}
FLECHAS = {"arriba": "↑", "abajo": "↓", "izquierda": "←", "derecha": "→", "↑": "↑", "↓": "↓", "←": "←", "→": "→"}
# El ícono «mas-opciones» de app/templates/_iconos.html (20 x 20): tres puntos, dibujados con trazo redondo
MAS_OPCIONES = ('<span class="mas-opciones" role="img" aria-label="más opciones"><svg viewBox="2.5 7.5 15 5" '
                'aria-hidden="true"><path d="M4.75 10h.01M10 10h.01M15.25 10h.01"/></svg></span>')
_SIN_CORTE = re.compile(r'(?:\b(tecla|teclas) )?(<span class="teclas">(?:(?!<span class="teclas">).)*?</kbd></span>)'
                        r'([.,;:)»]*)')


def _sin_corte(m: re.Match) -> str:
    palabra, tapa, signo = m.group(1), m.group(2), m.group(3)
    if not palabra and not signo:
        return tapa
    return f'<span class="sin-corte">{palabra + chr(0xA0) if palabra else ""}{tapa}{signo}</span>'


class ErrorDeMarcado(ValueError):
    pass


def tecla_html(texto: str) -> str:
    """«Ctrl+B» -> dos tapas unidas por «+». «+» solo (la tecla) se escribe [[Más]]."""
    partes = [p.strip() for p in texto.split("+")]
    if not all(partes):
        raise ErrorDeMarcado(f"Tecla mal escrita: «[[{texto}]]». Ejemplos: [[Enter]], [[Ctrl+B]], [[F2]].")
    tapas = []
    for p in partes:
        bajo = p.lower()
        nombre = NOMBRES_TECLA.get(bajo) or FLECHAS.get(bajo) or (p.upper() if len(p) == 1 else p)
        if bajo == "más":
            nombre = "+"
        clase = "tecla tecla-flecha" if nombre in FLECHAS.values() else "tecla"
        tapas.append(f'<kbd class="{clase}">{html.escape(nombre)}</kbd>')
    return '<span class="teclas">' + '<span class="mas">+</span>'.join(tapas) + "</span>"


def ruta_html(texto: str) -> str:
    partes = [p.strip() for p in re.split(r"\s*(?:›|>)\s*", texto) if p.strip()]
    sep = '<span class="sep" aria-hidden="true">›</span>'
    return '<span class="ruta">' + sep.join(f"<b>{html.escape(p)}</b>" for p in partes) + "</span>"


def circulo_html(n: int | str, clase: str = "num-paso") -> str:
    """Un número en su círculo azul noche (pasos, zonas y {n} del texto). El círculo y la cifra van dibujados (SVG):
    como texto de HTML la cifra se ajusta al píxel y quedaba hasta medio milímetro arriba del centro. La cifra de
    Instrument Sans tiene el centro a 0,36 em sobre la línea de base; el tamaño de la letra lo da la hoja de estilo."""
    n = html.escape(str(n))
    return (f'<span class="{clase}"><svg role="presentation"><circle cx="50%" cy="50%" r="50%"/>'
            f'<text x="50%" y="50%" dy="0.36em" text-anchor="middle">{n}</text></svg></span>')


def numero_html(n: int | str) -> str:
    return circulo_html(n, "num-paso")


def en_linea(texto: str) -> str:
    """Una línea o párrafo de marcado -> HTML (sin <p>)."""
    if texto is None:
        return ""
    t = str(texto)
    for k, v in ESCAPES.items():
        t = t.replace(k, v)
    t = html.escape(t, quote=False)
    # Las teclas y rutas primero: pueden llevar caracteres que la negrita no debe tocar
    t = _TECLAS.sub(lambda m: tecla_html(html.unescape(m.group(1))), t)
    # «la tecla [[Enter]].» no se parte al final del renglón: ni «tecla» de su tapa, ni la tapa del punto que la sigue
    # (Edge corta antes y después de una tapa aunque haya un espacio duro: va todo en un <span> sin cortes)
    t = _SIN_CORTE.sub(_sin_corte, t)
    t = _RUTA.sub(lambda m: ruta_html(html.unescape(m.group(1))), t)
    t = _NEGRITA.sub(lambda m: f'<b class="ui">{_nombre_sin_corte(m.group(1))}</b>', t)
    t = _NUMERO.sub(lambda m: numero_html(m.group(1)), t)
    # «···»: el botón de más opciones, dibujado (con letra, los tres puntos se juntan y parecen una raya)
    t = t.replace("···", MAS_OPCIONES)
    # Referencias: el compositor les pone el número y la página (componer.Compositor.referencias)
    t = REFERENCIA.sub(lambda m: f'<a class="ref" data-ref="{m.group(1)}"></a>', t)
    if "@[" in t:
        raise ErrorDeMarcado(f"Referencia mal escrita cerca de: «{_contexto(texto, '@[')}». Escriba, por ejemplo, "
                             "«sección @[entrar]» con el id del tema en minúsculas.")
    sobrante = re.search(r"\*\*|\[\[|\]\]|\(\(|\)\)", t)
    if sobrante:
        raise ErrorDeMarcado(f"Marcado sin cerrar cerca de: «{_contexto(texto, sobrante.group(0))}»")
    # Espacio no separable antes de « · » y de signos de cierre de una unidad, como en el programa
    t = t.replace(" · ", "\u00a0· ")
    for k, v in DEVOLVER.items():
        t = t.replace(k, v)
    return t


def _nombre_sin_corte(contenido: str) -> str:
    """Un nombre de pantalla, botón o campo de hasta tres palabras no se parte entre renglones («Caja del día»)."""
    if "<" in contenido or len(contenido.split()) > 3:
        return contenido
    return contenido.replace(" ", " ")


def atar_final(h: str, largo: int = 16) -> str:
    """Une con un espacio duro las dos últimas palabras de un párrafo (HTML), para que la última no quede sola en su
    renglón. No toca las etiquetas; si la última palabra es muy larga, lo deja como está."""
    i = len(h) - 1
    while i >= 0:
        c = h[i]
        if c == ">":                        # saltar la etiqueta entera
            j = h.rfind("<", 0, i)
            if j < 0:
                return h
            i = j - 1
            continue
        if c == " ":
            cola = re.sub(r"<[^>]+>", "", h[i + 1:])
            if 0 < len(cola) <= largo and cola.strip():
                return h[:i] + " " + h[i + 1:]
            return h
        i -= 1
    return h


def en_linea_atada(texto: str) -> str:
    """en_linea() y, además, la última palabra pegada a la anterior (leyendas, zonas, celdas de tabla)."""
    return atar_final(en_linea(texto))


def parrafos(texto: str, clase: str = "") -> str:
    """Texto con líneas en blanco -> varios <p>. Las líneas seguidas se unen (un salto de línea es un espacio). La
    última palabra de cada párrafo va pegada a la anterior (no queda sola en un renglón)."""
    if not texto:
        return ""
    bloques = [b.strip() for b in re.split(r"\n\s*\n", str(texto).strip()) if b.strip()]
    atributo = f' class="{clase}"' if clase else ""
    return "".join(f"<p{atributo}>{atar_final(en_linea(' '.join(b.split())))}</p>" for b in bloques)


def solo_texto(texto: str) -> str:
    """El texto sin marcado (para marcadores del PDF, títulos de página y búsquedas)."""
    t = str(texto or "")
    t = _TECLAS.sub(lambda m: m.group(1), t)
    t = _RUTA.sub(lambda m: m.group(1), t)
    t = _NEGRITA.sub(lambda m: m.group(1), t)
    t = _NUMERO.sub(lambda m: m.group(1), t)
    t = REFERENCIA.sub(lambda m: m.group(1), t)
    for k in ESCAPES:
        t = t.replace(k, k[-1])
    return " ".join(t.split())


def referencias(texto: str) -> list[str]:
    """Los ids de tema o capítulo que nombra un texto con @[id]."""
    t = str(texto or "").replace("\\@", "")
    return REFERENCIA.findall(t)


def _contexto(texto: str, marca: str) -> str:
    i = str(texto).find(marca)
    if i < 0:
        return str(texto)[:60]
    return str(texto)[max(0, i - 25): i + 35]
