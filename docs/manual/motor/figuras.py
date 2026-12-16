"""Dibuja las figuras: la captura con su capa vectorial (SVG) de recuadros, números, puntero, cursor de texto y
teclas; el marco de ventana; el velo que atenúa el resto; y los dibujos propios (el acceso directo del Escritorio, que
no se captura).

Todo se dibuja encima de la imagen, nunca pintado en ella. Las medidas de las marcas están en milímetros impresos y
se pasan a unidades de la figura (px de pantalla del recorte) con la escala con que se imprime la figura (k = unidades
por mm): un número mide lo mismo en una figura grande que en una chica.

Dónde va cada cosa: el recuadro rodea el control con una holgura que se achica si al lado hay texto (la etiqueta de un
campo no queda tapada); el puntero tiene la punta donde se hace clic (la mide capturas.py, al final del texto del
control); la tecla y el número prueban varios lugares alrededor del recuadro y se quedan con el que menos tapa
(renglones de texto, controles y las otras marcas, que vienen en el JSON de la captura) sin salirse de la figura. El
número de una marca «escribir» también puede ir dentro del campo, junto al cursor (lado = "junto").
"""
from __future__ import annotations

import base64
import html
import math
from dataclasses import dataclass
from functools import lru_cache

from .rutas import RECURSOS

AZUL = "#032E43"
TURQUESA = "#0C7B83"
TINTA_2 = "#4A6978"
FILETE_UI = "#C3CDD2"

# Medidas impresas (mm)
TRAZO = 0.5           # recuadro
HALO = 0.25           # borde blanco a cada lado del recuadro, para que se vea sobre cualquier fondo
HOLGURA = 0.7         # el recuadro queda un poco por fuera del control (menos si al lado hay texto)
DIAMETRO = 5.0        # número
LETRA_NUMERO = 3.0    # 8,5 pt
SEPARACION = 1.2      # entre el recuadro y su número o su tecla
ALTO_PUNTERO = 6.4
ALTO_CURSOR = 5.0
ALTO_TECLA = 4.6
LETRA_TECLA = 2.82    # 8 pt
ESPACIO_MAS = 4.2     # entre dos tapas: 1,3 mm, el «+» (1,6 mm) y 1,3 mm
SEPARACION_MARCOS = 2.0   # entre dos recuadros vecinos: si quedan más cerca, se achica su holgura; si no alcanza, avisa
HOLGURA_MINIMA = 0.4      # hasta dónde se achica la holgura de dos recuadros vecinos
LETRA_MINIMA = 2.33   # 6,6 pt: el título dibujado del marco de ventana
BARRA_MARCO = 30      # px de pantalla: barra de título del marco de ventana

PUNTERO = "M0,0 L0,17 L4.2,13.1 L7.1,19.8 L9.7,18.7 L6.9,12.1 L12.3,12.1 Z"   # flecha clásica, punta en 0,0
ALTO_PUNTERO_PATH = 19.8
ANCHO_PUNTERO_PATH = 12.3


@lru_cache(maxsize=None)
def recurso_base64(nombre: str, tipo: str) -> str:
    datos = (RECURSOS / nombre).read_bytes()
    return f"data:{tipo};base64," + base64.b64encode(datos).decode("ascii")


def esc(t) -> str:
    return html.escape(str(t), quote=True)


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


@dataclass
class Caja:
    x: float
    y: float
    w: float
    h: float

    @property
    def x2(self):
        return self.x + self.w

    @property
    def y2(self):
        return self.y + self.h

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

    def inflar(self, d: float) -> "Caja":
        return Caja(self.x - d, self.y - d, self.w + 2 * d, self.h + 2 * d)

    def cruza(self, o: "Caja") -> bool:
        return not (self.x2 <= o.x or o.x2 <= self.x or self.y2 <= o.y or o.y2 <= self.y)

    def dentro(self, o: "Caja") -> bool:
        return self.x >= o.x - 0.01 and self.y >= o.y - 0.01 and self.x2 <= o.x2 + 0.01 and self.y2 <= o.y2 + 0.01

    def area_comun(self, o: "Caja") -> float:
        w = min(self.x2, o.x2) - max(self.x, o.x)
        h = min(self.y2, o.y2) - max(self.y, o.y)
        return w * h if w > 0 and h > 0 else 0.0


# --------------------------------------------------------------------------------------------------- piezas
def numero_svg(cx: float, cy: float, k: float, numero) -> str:
    r = DIAMETRO / 2 * k
    return (f'<g class="m-numero"><circle cx="{n(cx)}" cy="{n(cy)}" r="{n(r + 0.3 * k)}" fill="#fff"/>'
            f'<circle cx="{n(cx)}" cy="{n(cy)}" r="{n(r)}" fill="{AZUL}"/>'
            f'<text x="{n(cx)}" y="{n(cy + LETRA_NUMERO * 0.36 * k)}" text-anchor="middle" fill="#fff" '
            f'font-family="Instrument Sans" font-weight="700" font-size="{n(LETRA_NUMERO * k)}">{esc(numero)}</text></g>')


def recuadro_svg(c: Caja, k: float, radio: float = 0, zona: bool = False) -> str:
    rad = max(radio, 0.6 * k)
    trazo = TRAZO * (0.85 if zona else 1)
    return (f'<rect x="{n(c.x)}" y="{n(c.y)}" width="{n(c.w)}" height="{n(c.h)}" rx="{n(rad)}" fill="none" '
            f'stroke="#fff" stroke-opacity=".96" stroke-width="{n((trazo + 2 * HALO) * k)}"/>'
            f'<rect x="{n(c.x)}" y="{n(c.y)}" width="{n(c.w)}" height="{n(c.h)}" rx="{n(rad)}" fill="none" '
            f'stroke="{TURQUESA}" stroke-width="{n(trazo * k)}"/>')


def puntero_svg(x: float, y: float, k: float, doble: bool = False) -> str:
    """El puntero del mouse con la punta en (x, y). Doble clic: «2×» a la derecha de la flecha, a la altura de su
    parte ancha (como se dice en el texto: «haga doble clic»)."""
    s = ALTO_PUNTERO * k / ALTO_PUNTERO_PATH
    trazo = 0.3 * k / s
    veces = ""
    if doble:
        tx, ty = x + ANCHO_PUNTERO_PATH * s + 0.5 * k, y + 2.6 * k
        veces = (f'<text x="{n(tx)}" y="{n(ty)}" font-family="Instrument Sans" font-weight="700" '
                 f'font-size="{n(LETRA_NUMERO * k)}" fill="{AZUL}" stroke="#fff" stroke-width="{n(0.9 * k)}" '
                 f'stroke-linejoin="round" paint-order="stroke">2×</text>')
    return (f'<g class="m-puntero"><path d="{PUNTERO}" transform="translate({n(x)},{n(y)}) scale({n(s)})" '
            f'fill="#fff" stroke="{AZUL}" stroke-width="{n(trazo)}" stroke-linejoin="round"/>{veces}</g>')


def caja_puntero(x: float, y: float, k: float, doble: bool = False) -> Caja:
    s = ALTO_PUNTERO * k / ALTO_PUNTERO_PATH
    ancho = ANCHO_PUNTERO_PATH * s + 0.8 * k + (4.2 * k if doble else 0)
    return Caja(x - 0.4 * k, y - 0.4 * k, ancho, ALTO_PUNTERO_PATH * s + 0.8 * k)


def cursor_svg(x: float, y: float, k: float) -> str:
    """Cursor de texto (I) con la parte de arriba y de abajo: «escriba aquí»."""
    h = ALTO_CURSOR * k
    a = 1.1 * k
    d = (f"M{n(x - a)},{n(y - h / 2)} Q{n(x)},{n(y - h / 2)} {n(x)},{n(y - h / 2 + 0.6 * k)} "
         f"Q{n(x)},{n(y - h / 2)} {n(x + a)},{n(y - h / 2)} "
         f"M{n(x)},{n(y - h / 2 + 0.6 * k)} L{n(x)},{n(y + h / 2 - 0.6 * k)} "
         f"M{n(x - a)},{n(y + h / 2)} Q{n(x)},{n(y + h / 2)} {n(x)},{n(y + h / 2 - 0.6 * k)} "
         f"Q{n(x)},{n(y + h / 2)} {n(x + a)},{n(y + h / 2)}")
    return (f'<g class="m-cursor"><path d="{d}" fill="none" stroke="#fff" stroke-width="{n(1.0 * k)}" '
            f'stroke-linecap="round" stroke-linejoin="round"/><path d="{d}" fill="none" stroke="{AZUL}" '
            f'stroke-width="{n(0.38 * k)}" stroke-linecap="round" stroke-linejoin="round"/></g>')


def caja_cursor(x: float, y: float, k: float) -> Caja:
    h = ALTO_CURSOR * k
    return Caja(x - 1.4 * k, y - h / 2 - 0.4 * k, 2.8 * k, h + 0.8 * k)


def ancho_tecla(texto: str, k: float) -> float:
    return (max(len(texto), 1) * 0.6 * LETRA_TECLA + 2.6) * k


def caja_teclas(k: float, combinacion: str) -> Caja:
    partes = [p.strip() for p in combinacion.split("+")]
    w = sum(ancho_tecla(p, k) for p in partes) + ESPACIO_MAS * k * (len(partes) - 1)
    return Caja(0, 0, w, ALTO_TECLA * k + 0.4 * k)


def teclas_svg(x: float, y: float, k: float, combinacion: str) -> tuple[str, Caja]:
    """Tapas de tecla («Ctrl» + «B») desde (x, y) = esquina superior izquierda. Devuelve el SVG y su caja. Entre dos
    tapas, el «+» con 1,3 mm de aire a cada lado."""
    partes = [p.strip() for p in combinacion.split("+")]
    h = ALTO_TECLA * k
    salida, cx = [], x
    for i, p in enumerate(partes):
        if i:
            salida.append(f'<text x="{n(cx + ESPACIO_MAS / 2 * k)}" y="{n(y + h * 0.68)}" text-anchor="middle" '
                          f'fill="{AZUL}" font-family="Instrument Sans" font-weight="700" '
                          f'font-size="{n(LETRA_TECLA * k)}">+</text>')
            cx += ESPACIO_MAS * k
        w = ancho_tecla(p, k)
        salida.append(f'<rect x="{n(cx)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{n(0.8 * k)}" fill="#fff" '
                      f'stroke="{AZUL}" stroke-width="{n(0.28 * k)}"/>'
                      f'<path d="M{n(cx + 0.6 * k)},{n(y + h)} H{n(cx + w - 0.6 * k)}" stroke="{AZUL}" '
                      f'stroke-width="{n(0.55 * k)}" stroke-linecap="round"/>'
                      f'<text x="{n(cx + w / 2)}" y="{n(y + h * 0.66)}" text-anchor="middle" fill="{AZUL}" '
                      f'font-family="Instrument Sans" font-weight="700" font-size="{n(LETRA_TECLA * k)}">{esc(p)}</text>')
        cx += w
    return "".join(salida), Caja(x, y, cx - x, h + 0.4 * k)


# --------------------------------------------------------------------------------------------------- capa
class _Lugares:
    """Lo que ya hay en la figura, para elegir dónde poner un número o una tecla."""

    def __init__(self, limites: Caja, textos: list[Caja], controles: list[Caja], k: float):
        self.limites = limites
        self.textos = textos
        self.controles = controles
        self.marcas: list[Caja] = []          # recuadros, punteros, cursores, teclas y números ya puestos
        self.k = k

    def costo(self, c: Caja, propios: tuple = ()) -> float:
        area = max(c.w * c.h, 1e-6)
        dentro = self.limites.inflar(-0.4 * self.k)
        if not c.dentro(dentro):
            fuera = area - c.area_comun(dentro)
            return 1e6 + fuera
        total = 0.0
        for t in self.textos:                      # el texto no se tapa nunca, ni el del propio control
            total += 140 * c.area_comun(t.inflar(0.25 * self.k)) / area
        for o in self.controles:
            if not any(_misma(o, p) or o.dentro(p.inflar(2)) or p.dentro(o.inflar(2)) for p in propios):
                total += 35 * c.area_comun(o) / area
        for m in self.marcas:
            if not any(_misma(m, p) for p in propios):
                total += 260 * c.area_comun(m.inflar(0.3 * self.k)) / area
        return total


def _holgura(c: Caja, textos: list[Caja], k: float, zona: bool) -> tuple[float, float]:
    """Cuánto sale el recuadro del control (a los lados, arriba y abajo): HOLGURA, menos si hay texto cerca (sin tapar
    la etiqueta de arriba ni el texto de al lado). Igual en los cuatro lados: así el recuadro tapa parejo el borde del
    campo (con más a los lados se vería el borde gris del campo por dentro)."""
    deseada = (0.6 if zona else HOLGURA) * k
    borde = (TRAZO / 2 + HALO) * k + 0.6
    lados, alto = deseada, deseada
    for t in textos:
        if t.dentro(c.inflar(1)):
            continue                                          # el texto del propio control
        h_cruza = t.x < c.x2 and t.x2 > c.x
        v_cruza = t.y < c.y2 and t.y2 > c.y
        if h_cruza and t.y2 <= c.y + 1:
            alto = min(alto, c.y - t.y2 - borde)
        elif h_cruza and t.y >= c.y2 - 1:
            alto = min(alto, t.y - c.y2 - borde)
        elif v_cruza and t.x2 <= c.x + 1:
            lados = min(lados, c.x - t.x2 - borde)
        elif v_cruza and t.x >= c.x2 - 1:
            lados = min(lados, t.x - c.x2 - borde)
    parejo = max(min(lados, alto), 0.8)
    return parejo, parejo


def _sin_media_tapa(c: Caja, h: float, textos: list[Caja], k: float, zona: bool) -> float:
    """El borde del control (1 px gris) queda tapado del todo o se ve entero por dentro del recuadro, nunca a medias.
    Si el borde blanco del recuadro cae justo sobre él, se ve una línea gris cortada pegada al trazo (más aún al pasar
    el PDF a imagen, que la suaviza). En ese caso el recuadro se pone encima del borde del control, salvo que el texto
    del control llegue a su borde (un título): ahí no hay borde que tapar y el recuadro no debe acercarse a las letras."""
    tapa = (TRAZO * (0.85 if zona else 1) / 2 + HALO) * k      # lo que cubre el recuadro hacia adentro de su línea
    if not tapa - 2.0 < h < tapa + 0.5:
        return h
    nueva = max(tapa - 2.0, 0.0)
    adentro = tapa - nueva + 1.5          # hasta dónde entraría el recuadro en el control, con aire para su texto
    for t in textos:
        if t.dentro(c.inflar(1)) and min(t.x - c.x, c.x2 - t.x2, t.y - c.y, c.y2 - t.y2) < adentro:
            return h
    return nueva


def _como_se_pinto(c: dict, escala: float) -> dict:
    """La caja de una marca como la pintó el navegador. getBoundingClientRect da fracciones (un campo centrado queda en
    x = 40,19), pero el navegador pinta cada borde en un pixel entero de la pantalla (con la captura al doble, en 40,0).
    Con la caja medida, el recuadro quedaba corrido y dejaba ver por dentro una línea del borde gris del campo."""
    if not escala:
        return c

    def al_pixel(v: float) -> float:
        return math.floor(v * escala + 0.5) / escala

    x1, y1 = al_pixel(c["x"]), al_pixel(c["y"])
    x2, y2 = al_pixel(c["x"] + c["w"]), al_pixel(c["y"] + c["h"])
    return {**c, "x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1}


def capa(datos: dict, numeros: list, k: float, ancho_u: float, alto_u: float, desplazamiento_y: float = 0,
         atenuar: bool = False, avisos: list | None = None) -> str:
    """SVG de las marcas de una figura. datos: el JSON de la captura (o del dibujo); numeros: el número que lleva cada
    marca (None = sin número); k: unidades de la figura por mm impreso. Lo que no encuentra lugar limpio va a avisos."""
    dy = desplazamiento_y
    limites = Caja(0, dy, ancho_u, alto_u - dy)
    # cada renglón trae, después de su caja, el tamaño de su letra (para la revisión de componer.py)
    textos = [Caja(x, y + dy, w, h) for x, y, w, h, *_ in datos.get("renglones", [])]
    controles = [Caja(x, y + dy, w, h) for x, y, w, h, *_ in datos.get("controles", [])]
    lugares = _Lugares(limites, textos, controles, k)
    marcas = datos["marcas"]
    ident = datos.get("id", "?")

    # 1. recuadros (uno por control, aunque dos marcas lo señalen: clic y tecla). La primera marca del control dice si
    #    se dibuja (recuadro = false: solo el número).
    originales, piezas_fondo, piezas, numeros_svg = [], [], [], []
    vistos: dict[tuple, int] = {}
    marcos: list[dict] = []                   # un recuadro por control
    de_marca: list[int] = []                  # el recuadro de cada marca
    escala = (datos.get("ventana") or {}).get("escala") or 0      # los dibujos no traen ventana: sus cajas van tal cual
    for m in marcas:
        c = _como_se_pinto(m["caja"], escala)
        base = Caja(c["x"], c["y"] + dy, c["w"], c["h"])
        clave = (round(base.x), round(base.y), round(base.w), round(base.h))
        originales.append(base)
        if clave not in vistos:
            zona = m["tipo"] == "zona"
            vistos[clave] = len(marcos)
            marcos.append({"base": base, "holgura": _holgura(base, textos, k, zona)[0], "zona": zona,
                           "radio": m.get("radio", 0) or 0, "dibujar": m.get("recuadro", True)})
        de_marca.append(vistos[clave])

    def caja_de(mc: dict) -> Caja:
        b, h = mc["base"], mc["holgura"]
        return Caja(b.x - h, b.y - h, b.w + 2 * h, b.h + 2 * h)

    def hueco(a: Caja, b: Caja) -> float:
        return max(b.x - a.x2, a.x - b.x2, b.y - a.y2, a.y - b.y2)

    # Dos recuadros casi pegados se leen como uno: entre recuadros vecinos, al menos 2 mm. Primero se achica la
    # holgura de los dos (hasta HOLGURA_MINIMA); si así no alcanza, se avisa.
    dibujar = [mc for mc in marcos if mc["dibujar"]]
    for i, a in enumerate(dibujar):
        for b in dibujar[i + 1:]:
            falta = SEPARACION_MARCOS * k - hueco(caja_de(a), caja_de(b))
            if falta > 0:
                for mc in (a, b):
                    mc["holgura"] = max(min(mc["holgura"], HOLGURA_MINIMA * k), mc["holgura"] - falta / 2)
    for mc in marcos:
        mc["holgura"] = _sin_media_tapa(mc["base"], mc["holgura"], textos, k, mc["zona"])
    for i, a in enumerate(dibujar):
        for b in dibujar[i + 1:]:
            h = hueco(caja_de(a), caja_de(b))
            if h < SEPARACION_MARCOS * k - 0.05 * k and avisos is not None:
                avisos.append(f"Figura «{ident}»: dos recuadros quedan a {max(h, 0) / k:.1f} mm (mínimo "
                              f"{SEPARACION_MARCOS:.0f} mm). Marque uno solo, use una zona que abarque los dos o "
                              "ponga recuadro = false en una marca.")
    for mc in marcos:
        mc["caja"] = caja_de(mc)
        if mc["dibujar"]:
            piezas.append(recuadro_svg(mc["caja"], k, mc["radio"] + mc["holgura"], mc["zona"]))
            lugares.marcas.append(mc["caja"])
    cajas = [marcos[j]["caja"] for j in de_marca]

    if atenuar:
        sub = [f"M{n(limites.x)},{n(limites.y)} H{n(limites.x2)} V{n(limites.y2)} H{n(limites.x)} Z"]
        for c in (mc["caja"] for mc in marcos):
            sub.append(f"M{n(c.x)},{n(c.y)} H{n(c.x2)} V{n(c.y2)} H{n(c.x)} Z")
        piezas_fondo.append(f'<path d="{" ".join(sub)}" fill="{AZUL}" fill-opacity=".22" fill-rule="evenodd"/>')

    # 2. puntero y cursor (su lugar es fijo: donde se hace clic o se escribe)
    cursores: dict[int, Caja] = {}
    punteros: list[tuple[Caja, Caja]] = []        # (recuadro del control, caja del puntero)
    for i, m in enumerate(marcas):
        punta = m.get("punta")
        if m["tipo"] in ("clic", "doble-clic") and punta:
            x, y = punta[0], punta[1] + dy
            doble = m["tipo"] == "doble-clic"
            piezas.append(puntero_svg(x, y, k, doble))
            punteros.append((cajas[i], caja_puntero(x, y, k, doble)))
            lugares.marcas.append(punteros[-1][1])
            # El puntero entero dentro de la figura: si el borde lo corta, se ve una flecha mocha
            flecha = caja_puntero(x, y, k)
            if not flecha.dentro(limites.inflar(0.3 * k)) and avisos is not None:
                avisos.append(f"Figura «{ident}»: el borde de la figura corta el puntero de la marca {i + 1}. Dele "
                              "más margen abajo o a la derecha (margen = [arriba, derecha, abajo, izquierda]).")
            # El puntero no debe tapar el texto de otro control (el renglón de al lado o de abajo)
            flecha = caja_puntero(x, y, k)
            propio = originales[i].inflar(2)
            tapado = sum(flecha.area_comun(t) for t in textos if not t.dentro(propio) and not propio.dentro(t))
            if tapado > 0.06 * flecha.w * flecha.h and avisos is not None:
                avisos.append(f"Figura «{ident}»: el puntero de la marca {i + 1} tapa parte de un texto vecino. Mueva "
                              "la punta (punta = [x, y] en la marca).")
        elif m["tipo"] == "escribir" and punta:
            x, y = punta[0], punta[1] + dy
            piezas.append(cursor_svg(x, y, k))
            cursores[i] = caja_cursor(x, y, k)
            lugares.marcas.append(cursores[i])

    # 3. teclas: al lado del recuadro, donde menos tapen
    sep = SEPARACION * k
    for m, c, base in zip(marcas, cajas, originales):
        if m["tipo"] != "tecla" or not m.get("tecla"):
            continue
        t = caja_teclas(k, m["tecla"])
        # a la derecha del control, o del puntero si el puntero del mismo control sale por la derecha
        der = max([c.x2] + [p.x2 for cp, p in punteros if _misma(cp, c) and p.y < c.y2 and p.y2 > c.y])
        opciones = [(der + sep, c.cy - t.h / 2), (c.x2 - t.w, c.y2 + sep), (c.x, c.y2 + sep),
                    (c.x - sep - t.w, c.cy - t.h / 2), (c.x2 - t.w, c.y - sep - t.h), (c.x, c.y - sep - t.h)]
        mejor = min(((lugares.costo(Caja(ox, oy, t.w, t.h), (c, base)) + i * 0.4, ox, oy)
                     for i, (ox, oy) in enumerate(opciones)), key=lambda x: x[0])
        if mejor[0] >= 1e6:
            # no cabe al lado: dentro del recuadro, abajo a la derecha
            mejor = (mejor[0], c.x2 - t.w - 0.6 * k, c.y2 - t.h - 0.6 * k)
        if mejor[0] > 25 and avisos is not None:
            avisos.append(f"Figura «{ident}»: la tecla {m['tecla']} tapa un poco la pantalla (no hay un lugar libre al "
                          "lado del control).")
        svg_t, caja_t = teclas_svg(mejor[1], mejor[2], k, m["tecla"])
        piezas.append(svg_t)
        lugares.marcas.append(caja_t)

    # 4. números: a la izquierda del recuadro, centrado en su alto; el segundo de un par (dos marcas con el mismo
    #    número), a la derecha. Si ahí tapa algo, el lugar que menos tape alrededor del recuadro (nunca encima del borde).
    r = DIAMETRO / 2 * k
    ya_puestos: set = set()
    for i, (m, c, base, numero) in enumerate(zip(marcas, cajas, originales, numeros)):
        if numero is None:
            continue
        segundo = numero in ya_puestos
        ya_puestos.add(numero)
        alto = c.cy if c.h <= 4.4 * r else c.y + r + 0.8 * k
        candidatos = {
            "izquierda": (c.x - sep - r, alto),
            "esquina": (c.x + 0.15 * r, c.y + 0.15 * r),
            "arriba": (c.x + r, c.y - sep - r),
            "derecha": (c.x2 + sep + r, alto),
            "abajo": (c.x + r, c.y2 + sep + r),
            "arriba-der": (c.x2 - r, c.y - sep - r),
            "abajo-der": (c.x2 - r, c.y2 + sep + r),
            "esquina-der": (c.x2 - 0.15 * r, c.y + 0.15 * r),
            "esquina-abajo": (c.x + 0.15 * r, c.y2 - 0.15 * r),
            "esquina-abajo-der": (c.x2 - 0.15 * r, c.y2 - 0.15 * r),
            "dentro": (c.x + r + 1.2 * k, c.y + r + 1.2 * k),
        }
        orden = (["izquierda", "derecha", "abajo", "arriba", "esquina", "esquina-der", "esquina-abajo",
                  "esquina-abajo-der", "arriba-der", "abajo-der", "dentro"] if m["tipo"] == "zona"
                 else ["izquierda", "derecha", "abajo", "arriba", "abajo-der", "arriba-der"])
        if segundo:
            orden = ["derecha"] + [o for o in orden if o != "derecha"]
        if i in cursores:
            # dentro del campo, a la derecha del cursor de texto (lo escrito queda a la izquierda, a la vista)
            cur = cursores[i]
            candidatos["junto"] = (cur.x2 + 0.6 * sep + r, base.cy)
            orden.append("junto")
        if m.get("lado") in candidatos:
            orden = [m["lado"]] + [o for o in orden if o != m["lado"]]
        mejor = None
        for j, lado in enumerate(orden):
            cx, cy = candidatos[lado]
            circulo = Caja(cx - r, cy - r, 2 * r, 2 * r)
            propios = (c, base) if lado.startswith(("esquina", "dentro", "junto")) else (base,)
            costo = lugares.costo(circulo, propios) + j * (0.3 if m.get("lado") is None else 5)
            if mejor is None or costo < mejor[0]:
                mejor = (costo, cx, cy, circulo)
        costo, cx, cy, circulo = mejor
        if costo > 25 and avisos is not None:
            avisos.append(f"Figura «{ident}»: el número {numero} tapa un poco la pantalla (no hay un lugar libre "
                          "alrededor del control).")
        numeros_svg.append(numero_svg(cx, cy, k, numero))
        lugares.marcas.append(circulo)
    return "".join(piezas_fondo) + "".join(piezas) + "".join(numeros_svg)


def _misma(a: Caja, b: Caja) -> bool:
    return abs(a.x - b.x) < 0.5 and abs(a.y - b.y) < 0.5 and abs(a.w - b.w) < 0.5 and abs(a.h - b.h) < 0.5


# --------------------------------------------------------------------------------------------------- marco
def marco_svg(ancho_u: float, alto_u: float, titulo: str = "", k: float = 1.0) -> str:
    """Barra de título mínima: ícono del programa, el título de la ventana (el de la página capturada, como lo muestra
    Windows) y los botones de la ventana. El título se dibuja a 6,6 pt o más; sin título, la barra va sin texto."""
    b = BARRA_MARCO
    icono = recurso_base64("icono-192.png", "image/png")
    x_ctrl = ancho_u - 46 * 3
    letra = max(12.0, LETRA_MINIMA * k)
    lado = min(b - 8, letra * 1.25)
    texto = (f'<text x="{n(11 + lado + 8)}" y="{n(b / 2 + letra * 0.35)}" font-family="Instrument Sans" '
             f'font-size="{n(letra)}" fill="{AZUL}">{esc(titulo)}</text>') if titulo else ""
    return (
        f'<path d="M0.5,{b} V7 Q0.5,0.5 7,0.5 H{n(ancho_u - 7)} Q{n(ancho_u - 0.5)},0.5 {n(ancho_u - 0.5)},7 V{b} Z" '
        f'fill="#fff"/>'
        f'<path d="M0,{b - 0.5} H{n(ancho_u)}" stroke="{FILETE_UI}" stroke-width="1"/>'
        f'<image href="{icono}" x="11" y="{n((b - lado) / 2)}" width="{n(lado)}" height="{n(lado)}"/>'
        f'{texto}'
        f'<g stroke="{TINTA_2}" stroke-width="1" fill="none">'
        f'<path d="M{n(x_ctrl + 18)},15.5 H{n(x_ctrl + 28)}"/>'
        f'<rect x="{n(x_ctrl + 46 + 18)}" y="10.5" width="10" height="10" rx="1.5"/>'
        f'<path d="M{n(x_ctrl + 92 + 18)},10.5 l10,10 M{n(x_ctrl + 92 + 28)},10.5 l-10,10"/></g>'
        f'<path d="M7,0.5 H{n(ancho_u - 7)} Q{n(ancho_u - 0.5)},0.5 {n(ancho_u - 0.5)},7 V{n(alto_u - 0.5)} '
        f'H0.5 V7 Q0.5,0.5 7,0.5 Z" fill="none" stroke="{FILETE_UI}" stroke-width="1"/>'
    )


# --------------------------------------------------------------------------------------------------- dibujos
def dibujo(nombre: str) -> dict:
    """Dibujos propios (no son capturas): devuelve un dict como el JSON de una captura, con «svg» = el fondo."""
    if nombre == "acceso-directo":
        return _acceso_directo()
    raise ValueError(nombre)


def _texto(x, y, t, tam=13, peso=400, color=AZUL, ancla="start") -> str:
    return (f'<text x="{n(x)}" y="{n(y)}" font-family="Instrument Sans" font-size="{n(tam)}" font-weight="{peso}" '
            f'fill="{color}" text-anchor="{ancla}">{esc(t)}</text>')


def _acceso_directo() -> dict:
    """Una parte del Escritorio de Windows con el acceso directo «Contabilidad» (dibujado, no capturado): fondo liso,
    el ícono del programa con la flecha de acceso directo y la barra de tareas con el botón Inicio y «Buscar»."""
    w, h = 330, 196
    icono = recurso_base64("icono-192.png", "image/png")
    ix, iy, lado = 141, 30, 48                 # el ícono
    # el resaltado de Windows al pasar el ratón: con lugar a la derecha del ícono para el puntero y su «2×», que así
    # quedan dentro del recuadro (sin cruzar su borde)
    sel = Caja(99, 22, 132, 98)
    barra = h - 40
    logo = "".join(f'<rect x="{n(x)}" y="{n(y)}" width="7.4" height="7.4" rx="0.8"/>'
                   for x, y in ((24, barra + 12.5), (32.6, barra + 12.5), (24, barra + 21.1), (32.6, barra + 21.1)))
    fondo = (
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="#3D6576"/>'
        # el ícono «Contabilidad», resaltado como cuando el ratón está encima
        f'<rect x="{n(sel.x)}" y="{n(sel.y)}" width="{n(sel.w)}" height="{n(sel.h)}" rx="4" fill="#fff" '
        f'fill-opacity=".16" stroke="#fff" stroke-opacity=".38"/>'
        f'<image href="{icono}" x="{ix}" y="{iy}" width="{lado}" height="{lado}"/>'
        # la flecha de acceso directo de Windows, chica, en la esquina de abajo a la izquierda (no tapa el monograma)
        f'<g transform="translate({ix - 3},{iy + lado - 10}) scale(0.8125)">'
        f'<rect x="0" y="0" width="16" height="16" rx="2" fill="#fff" stroke="{FILETE_UI}" stroke-width="0.9"/>'
        f'<path d="M4.5,12.5 V8 Q4.5,5 7.5,5 H11.5 M9,2.4 L11.8,5 L9,7.6" fill="none" stroke="{AZUL}" '
        f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></g>'
        + _texto(sel.cx, iy + lado + 26, "Contabilidad", 13, 400, "#fff", "middle") +
        # barra de tareas: botón Inicio y «Buscar»
        f'<rect x="0" y="{barra}" width="{w}" height="40" fill="#F1F4F5"/>'
        f'<path d="M0,{barra + 0.5} H{w}" stroke="{FILETE_UI}"/>'
        f'<g fill="#2F7FC1">{logo}</g>'
        f'<rect x="54" y="{barra + 8}" width="150" height="24" rx="12" fill="#fff" stroke="{FILETE_UI}"/>'
        f'<circle cx="69" cy="{barra + 19}" r="4.6" fill="none" stroke="{TINTA_2}" stroke-width="1.4"/>'
        f'<path d="M72.4,{barra + 22.4} L76,{barra + 26}" stroke="{TINTA_2}" stroke-width="1.4" stroke-linecap="round"/>'
        + _texto(84, barra + 24, "Buscar", 12, 400, TINTA_2)
    )
    return {
        "id": "acceso-directo", "dibujo": True, "svg": fondo, "recorte": {"x": 0, "y": 0, "w": w, "h": h},
        "letra_base_px": 12, "letra_marcas_px": 12, "vista_general": False, "marco": False, "atenuar": False,
        "renglones": [[24, barra + 8, 186, 26]], "controles": [],
        "marcas": [{"en": "icono", "tipo": "doble-clic", "tecla": None, "numero": None, "lado": None,
                    "caja": {"x": sel.x, "y": sel.y, "w": sel.w, "h": sel.h}, "radio": 4,
                    # la punta en el borde derecho del ícono: el puntero no tapa el monograma ni el nombre
                    "punta": [ix + lado - 7, iy + lado * 0.42], "verificado": True}],
    }

# --------------------------------------------------------------------------------------------------- muestras
def muestra(simbolo: str) -> str:
    """Dibujos chicos para la tabla de «Cómo usar este manual» (en mm: k = 1 unidad por mm)."""
    k = 1.0
    if simbolo == "numero":
        return _svg(8, 7, numero_svg(4, 3.5, k, 1))
    if simbolo == "recuadro":
        control = (f'<rect x="3" y="2" width="16" height="5" rx="0.9" fill="#fff" stroke="{TINTA_2}" '
                   'stroke-width="0.25"/>')
        return _svg(22, 9, control + recuadro_svg(Caja(2.3, 1.3, 17.4, 6.4), k, 1.6))
    if simbolo == "puntero":
        return _svg(10, 9, puntero_svg(3, 1.2, k))
    if simbolo == "doble-clic":
        return _svg(14, 9, puntero_svg(2.4, 1.2, k, doble=True))
    if simbolo == "cursor":
        control = (f'<rect x="1" y="1.5" width="18" height="6" rx="0.9" fill="#fff" stroke="{TINTA_2}" '
                   f'stroke-width="0.25"/><text x="2.6" y="5.6" font-family="Instrument Sans" font-size="3" '
                   f'fill="{TINTA_2}">marta</text>')
        return _svg(20, 9, control + cursor_svg(12.2, 4.5, k))
    if simbolo == "tecla":
        svg_t, c = teclas_svg(0.4, 1.6, k, "Enter")
        return _svg(c.w + 1, 7.2, svg_t)
    raise ValueError(simbolo)


def _svg(w: float, h: float, cuerpo: str) -> str:
    return (f'<svg class="muestra" viewBox="0 0 {n(w)} {n(h)}" width="{n(w)}mm" height="{n(h)}mm" aria-hidden="true">'
            f'{cuerpo}</svg>')
