"""Lee y revisa el contenido del manual: contenido/manual.toml y un archivo .toml por capítulo.

El esquema completo, con ejemplos, está en LEEME.md. Aquí se valida todo antes de capturar o componer, para que un
error de escritura salga con el archivo, el tema y lo que falta, y no a mitad de una corrida.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import marcado
from .rutas import CONTENIDO, PROGRAMA, ErrorDelManual

TIPOS_TEMA = ("tarea", "referencia", "texto", "problemas", "convenciones")
TIPOS_BLOQUE = ("texto", "subtitulo", "paso", "pasos", "figura", "figuras", "zonas", "consejo", "atencion",
                "importante", "tabla", "lista", "problema", "termino", "muestras")
SIMBOLOS = ("numero", "recuadro", "puntero", "doble-clic", "cursor", "tecla", "negrita", "ruta", "consejo", "atencion",
            "importante", "solo")
TIPOS_MARCA = ("clic", "doble-clic", "escribir", "tecla", "zona")
SESIONES = ("ninguna", "administradora", "cajero")
ETAPAS = ("primer-uso", "normal")
ACCIONES = ("escribir", "clic", "doble_clic", "tecla", "esperar", "pausa", "js", "mover", "ir", "esperar_url",
            "desplazar", "quitar_foco", "subir")
# Qué lleva cada clave de una acción: texto, número o sí/no (para que un error de escritura salga claro)
_TIPOS_ACCION = {"escribir": str, "en": str, "clic": str, "doble_clic": str, "tecla": str, "esperar": str,
                 "pausa": (int, float), "segundos": (int, float), "js": str, "mover": str, "ir": str,
                 "esperar_url": str, "desplazar": str, "quitar_foco": bool, "subir": str}
# Las casillas de «Lo que puede ver el cajero» (Configuración › Usuarios; app\claves_config.py, PERMISOS_CAJERO)
PERMISOS_CAJERO = ("informes", "bancos", "movimientos", "cartera")
DIBUJOS = ("acceso-directo",)
# Las figuras del instalador (LEEME, 4.7; motor\instalador_muestra.py)
PROGRAMAS = ("contabilidad", "instalador")
EQUIPOS = ("principal", "caja")                 # CONTABILIDAD-1 (192.168.1.20) o CONTABILIDAD-2 (192.168.1.21)
REDES = ("con-principal", "sin-principal")      # si el principal de muestra responde en la red de la oficina
PERMISOS = ("si", "no", "error")                # lo que contesta la persona al permiso de Windows (simulado)
PAUSAS = ("copia", "permiso")                   # el instalador se detiene ahí hasta que se captura
LADOS = ("izquierda", "derecha", "arriba", "abajo", "esquina", "esquina-der", "esquina-abajo", "esquina-abajo-der",
         "arriba-der", "abajo-der", "dentro", "junto")     # dónde puede ir el número de una marca (figuras.capa)
_ID = re.compile(r"[a-z0-9][a-z0-9-]{1,60}")


@dataclass
class Marca:
    en: str
    tipo: str = "clic"
    tecla: str | None = None
    numero: int | None = None
    punta: tuple[float, float] | None = None
    lado: str | None = None          # dónde va el número: izquierda, derecha, arriba, abajo (por defecto, el que quepa)
    recuadro: bool = True            # False: solo el número (y el puntero o la tecla), sin recuadro: se ve el control tal cual
    todos: bool = False              # zona que abarca todo lo que cumple el selector (una columna, dos textos seguidos)


@dataclass
class Figura:
    id: str
    archivo: str
    pantalla: str | None = None
    sesion: str = "administradora"
    etapa: str = "normal"
    acciones: list[dict] = field(default_factory=list)
    despues: list[dict] = field(default_factory=list)
    recorte: str = "auto"
    margen: int | list = 24          # px alrededor del recorte; o [arriba, derecha, abajo, izquierda]
    contexto: list[str] = field(default_factory=list)
    atenuar: bool = False
    foco: bool = False
    marco: bool = False
    vista_general: bool = False
    leyenda: str = ""
    ancho: float | None = None
    dibujo: str | None = None
    velo_liso: bool = False          # el fondo de un cuadro (velo) liso, sin la pantalla de atrás
    ocultar: list[str] = field(default_factory=list)   # lo que no se muestra en la captura (selectores)
    # D10: las casillas del cajero encendidas durante la figura ([] = todas apagadas; None = todas, como siempre)
    permisos_cajero: list[str] | None = None
    marcas: list[Marca] = field(default_factory=list)
    # El tamaño de la ventana de la captura [ancho, alto] en px (None: 1366 x 697; el instalador: 760 x 560)
    ventana: list[int] | None = None
    # El instalador (LEEME, 4.7): programa = "instalador", en qué computador de muestra corre, si el principal de
    # muestra responde en la red, qué contesta la persona al permiso de Windows y dónde se detiene para la captura
    programa: str = "contabilidad"
    equipo: str = "principal"
    red: str = "con-principal"
    permiso: str = "si"
    pausar: str | None = None

    @property
    def capturable(self) -> bool:
        return self.dibujo is None


@dataclass
class Bloque:
    tipo: str
    datos: dict


@dataclass
class Tema:
    id: str
    tipo: str
    titulo: str
    capitulo: "Capitulo"
    para_que: str = ""
    donde: str = ""
    quien: str = ""
    bloques: list[Bloque] = field(default_factory=list)
    solo_administradora: bool = False
    numero: str = ""                  # «1.2» (o «3» si es el único tema de su capítulo); vacío en los preliminares


@dataclass
class Capitulo:
    clave: str
    parte: str
    titulo: str
    orden: int
    archivo: Path
    resumen: str = ""
    temas: list[Tema] = field(default_factory=list)
    quien: str = ""
    numero: int | None = None         # el de «orden» (el número del capítulo en el PLAN); None en los preliminares

    @property
    def tema_unico(self) -> bool:
        """Un capítulo de un solo tema con su mismo título (por ejemplo «Teclas rápidas»): sin número de sección."""
        return len(self.temas) == 1 and marcado.solo_texto(self.temas[0].titulo) == marcado.solo_texto(self.titulo)

    @property
    def solo_administradora(self) -> bool:
        """Todas sus secciones son solo de la administradora: el índice y la portadilla lo dicen junto al capítulo."""
        return bool(self.temas) and all(t.solo_administradora for t in self.temas)


@dataclass
class Parte:
    clave: str
    titulo: str
    resumen: str = ""
    portadilla: bool = True
    capitulos: list[Capitulo] = field(default_factory=list)
    numero: int | None = None


@dataclass
class Manual:
    titulo: str
    producto: str
    negocio: str
    negocio_detalle: list[str]
    version: str
    partes: list[Parte]
    figuras: dict[str, Figura]
    muestra: list[str]
    lead: str = ""
    muestra_sin_portadilla: list[str] = field(default_factory=list)
    completo: "Manual | None" = field(default=None, repr=False)   # el manual entero, si este es una parte (filtrar)

    def capitulos(self) -> list[Capitulo]:
        return [c for p in self.partes for c in p.capitulos]

    def temas(self) -> list[Tema]:
        return [t for c in self.capitulos() for t in c.temas]

    def filtrar(self, claves: list[str]) -> "Manual":
        """Solo los capítulos o temas pedidos (por clave de capítulo o id de tema), en el orden del manual."""
        pedidas = set(claves)
        conocidas = {c.clave for c in self.capitulos()} | {t.id for t in self.temas()}
        faltan = pedidas - conocidas
        if faltan:
            raise ErrorDelManual("No existe el capítulo o tema «" + "», «".join(sorted(faltan)) + "». Los capítulos "
                                 "son: " + ", ".join(c.clave for c in self.capitulos()) + ".")
        partes = []
        for p in self.partes:      # los números (parte, capítulo, sección) siguen siendo los del manual completo
            caps = []
            for c in p.capitulos:
                if c.clave in pedidas:
                    caps.append(c)
                else:
                    temas = [t for t in c.temas if t.id in pedidas]
                    if temas:
                        caps.append(replace(c, temas=temas))
            if caps:
                partes.append(replace(p, capitulos=caps))
        usadas = figuras_usadas(partes)
        return Manual(self.titulo, self.producto, self.negocio, self.negocio_detalle, self.version, partes,
                      {k: v for k, v in self.figuras.items() if k in usadas}, self.muestra, self.lead,
                      self.muestra_sin_portadilla, completo=self.completo or self)

    def de_muestra(self) -> "Manual":
        """La muestra de manual.toml: sus capítulos y temas, y sin la portadilla de las partes que diga."""
        if not self.muestra:
            raise ErrorDelManual("manual.toml no dice qué va en la muestra ([muestra] incluye = [...]).")
        m = self.filtrar(self.muestra)
        for p in m.partes:
            if p.clave in self.muestra_sin_portadilla:
                p.portadilla = False
        return m


def figuras_usadas(partes: list[Parte]) -> set[str]:
    usadas: set[str] = set()
    for p in partes:
        for c in p.capitulos:
            for t in c.temas:
                for b in t.bloques:
                    usadas.update(ids_de_figuras(b))
    return usadas


def ids_de_figuras(b: Bloque) -> list[str]:
    if b.tipo == "figuras":
        return list(b.datos["figuras"])
    f = b.datos.get("figura")
    return [f] if f else []


# --------------------------------------------------------------------------------------------------- lectura
def version_del_programa() -> str:
    init = PROGRAMA / "app" / "__init__.py"
    try:
        m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)", init.read_text(encoding="utf-8"))
        return m.group(1) if m else ""
    except OSError:
        return ""


def cargar(carpeta: Path = CONTENIDO) -> Manual:
    general = _leer(carpeta / "manual.toml")
    _solo_claves(general, {"titulo", "producto", "negocio", "negocio_detalle", "version", "parte", "muestra", "lead"},
                 "manual.toml")
    muestra = general.get("muestra", {})
    if not isinstance(muestra, dict):
        raise ErrorDelManual("manual.toml: [muestra] lleva incluye = [...] y, si hace falta, sin_portadilla = [...].")
    _solo_claves(muestra, {"incluye", "sin_portadilla"}, "manual.toml [muestra]")
    detalle = general.get("negocio_detalle", [])
    detalle = [detalle] if isinstance(detalle, str) else list(detalle)
    partes: dict[str, Parte] = {}
    for p in general.get("parte", []):
        _solo_claves(p, {"clave", "titulo", "resumen", "portadilla"}, "manual.toml [[parte]]")
        clave = _texto(p, "clave", "manual.toml [[parte]]")
        partes[clave] = Parte(clave, _texto(p, "titulo", f"manual.toml parte «{clave}»"), p.get("resumen", ""),
                              bool(p.get("portadilla", True)))
    if not partes:
        raise ErrorDelManual("manual.toml no tiene partes ([[parte]] con clave y titulo).")

    figuras: dict[str, Figura] = {}
    ids_temas: dict[str, str] = {}
    for archivo in sorted(carpeta.glob("*.toml")):
        if archivo.name == "manual.toml":
            continue
        datos = _leer(archivo)
        donde = archivo.name
        _solo_claves(datos, {"clave", "parte", "titulo", "orden", "resumen", "quien", "tema", "figura"}, donde)
        parte = _texto(datos, "parte", donde)
        if parte not in partes:
            raise ErrorDelManual(f"{donde}: la parte «{parte}» no está en manual.toml. Partes: "
                                 + ", ".join(partes) + ".")
        orden = datos.get("orden")
        if isinstance(orden, bool) or not isinstance(orden, int) or orden < 0:
            raise ErrorDelManual(f"{donde}: «orden» es el número del capítulo en el PLAN, un número entero sin comillas "
                                 "(por ejemplo orden = 3; los preliminares, orden = 0).")
        for clave in ("resumen", "quien"):
            if not isinstance(datos.get(clave, ""), str):
                raise ErrorDelManual(f"{donde}: «{clave}» es un texto entre comillas.")
        cap = Capitulo(_texto(datos, "clave", donde), parte, _texto(datos, "titulo", donde), orden, archivo,
                       datos.get("resumen", ""), quien=datos.get("quien", ""))
        if not _ID.fullmatch(cap.clave):
            raise ErrorDelManual(f"{donde}: la clave del capítulo va en minúsculas, sin tildes ni espacios (use guiones).")
        for f in datos.get("figura", []):
            _agregar_figura(figuras, f, donde)
        for t in datos.get("tema", []):
            tema = _tema(t, cap, donde, figuras)
            if tema.id in ids_temas:
                raise ErrorDelManual(f"{donde}: el tema «{tema.id}» ya existe en {ids_temas[tema.id]}.")
            ids_temas[tema.id] = donde
            cap.temas.append(tema)
        partes[parte].capitulos.append(cap)
    for p in partes.values():
        p.capitulos.sort(key=lambda c: (c.orden, c.archivo.name))
    claves = [c.clave for p in partes.values() for c in p.capitulos]
    repetidas = sorted({c for c in claves if claves.count(c) > 1})
    if repetidas:
        raise ErrorDelManual("Hay dos capítulos con la misma clave: " + ", ".join(repetidas) + ".")
    if choque := sorted(set(claves) & set(ids_temas)):
        raise ErrorDelManual("Un capítulo y un tema no pueden tener el mismo nombre (clave e id): " + ", ".join(choque)
                             + ".")
    _numerar(list(partes.values()))

    manual = Manual(
        titulo=general.get("titulo", "Manual de uso"), producto=general.get("producto", "Contabilidad de la oficina"),
        negocio=general.get("negocio", ""), negocio_detalle=detalle,
        version=general.get("version") or version_del_programa(), partes=[p for p in partes.values() if p.capitulos],
        figuras=figuras, muestra=list(muestra.get("incluye", [])), lead=general.get("lead", ""),
        muestra_sin_portadilla=list(muestra.get("sin_portadilla", [])))
    _revisar_referencias(manual)
    return manual


def _numerar(partes: list[Parte]) -> None:
    """Partes 1, 2… en el orden de manual.toml; cada capítulo lleva el número de su «orden» (el del PLAN, aunque todavía
    falten capítulos anteriores); secciones 1.1, 1.2… en el orden del archivo. La parte «inicio», sin número."""
    n_parte = 0
    vistos: dict[int, str] = {}
    for p in partes:
        if p.clave == "inicio":
            continue
        n_parte += 1                       # el número de la parte es su lugar en manual.toml, tenga o no capítulos
        p.numero = n_parte
        for c in p.capitulos:
            if c.orden < 1:
                raise ErrorDelManual(f"{c.archivo.name}: orden = 0 es solo para los preliminares (parte «inicio»). "
                                     "Ponga el número del capítulo en el PLAN.")
            if c.orden in vistos:
                raise ErrorDelManual(f"{c.archivo.name} y {vistos[c.orden]} tienen el mismo orden ({c.orden}): cada "
                                     "capítulo lleva su propio número.")
            vistos[c.orden] = c.archivo.name
            c.numero = c.orden
            for i, t in enumerate(c.temas, 1):
                t.numero = str(c.numero) if c.tema_unico else f"{c.numero}.{i}"
    numeros = [c.numero for p in partes for c in p.capitulos if c.numero is not None]
    if numeros != sorted(numeros):
        raise ErrorDelManual("Los capítulos no quedan en orden de número: revise «orden» y la parte de cada capítulo "
                             "(las partes van en el orden de manual.toml).")


# Los errores de tomllib más comunes, en español (la línea y la columna se agregan aparte)
_ERRORES_TOML = (
    (r"Expected '=' after a key", "falta el signo = después de un nombre (o sobra un espacio dentro del nombre)"),
    (r"Illegal character '\\n'|Unterminated string|Illegal character '\\r'",
     "hay un salto de línea dentro de comillas sencillas: para un texto de varios renglones use comillas triples \"\"\""),
    (r"Unclosed array|Unclosed inline table", "falta cerrar un corchete ] o una llave }"),
    (r"Cannot (overwrite|declare|mutate)", "hay un nombre repetido en el mismo bloque"),
    (r"Invalid value", "un valor no es válido: los textos van entre comillas y los números sin ellas"),
    (r"Expected newline or end of document", "sobra algo al final del renglón (¿una coma o unas comillas de más?)"),
    (r"Invalid initial character for a key part", "un nombre empieza con un carácter que no vale"),
    (r"Illegal character", "hay un carácter que no vale en ese lugar"),
)


def _leer(archivo: Path) -> dict:
    try:
        with open(archivo, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        raise ErrorDelManual(f"Falta el archivo {archivo}.") from None
    except UnicodeDecodeError:
        raise ErrorDelManual(f"{archivo.name} no está guardado en UTF-8. Guárdelo otra vez con esa codificación.") from None
    except tomllib.TOMLDecodeError as e:
        texto = str(e)
        donde = re.search(r"\(at line (\d+), column (\d+)\)", texto)
        lugar = f" (renglón {donde.group(1)}, columna {donde.group(2)})" if donde else ""
        causa = next((es for patron, es in _ERRORES_TOML if re.search(patron, texto)), None)
        explicacion = causa or "revise comillas, corchetes y el signo ="
        raise ErrorDelManual(f"{archivo.name} está mal escrito{lugar}: {explicacion}. (Detalle: "
                             f"{texto.split(' (at line')[0]}.)") from None


def _texto(d: dict, clave: str, donde: str) -> str:
    v = d.get(clave)
    if not isinstance(v, str) or not v.strip():
        raise ErrorDelManual(f"{donde}: falta «{clave}» (un texto).")
    return v.strip()


def _solo_claves(d: dict, permitidas: set[str], donde: str) -> None:
    sobran = set(d) - permitidas
    if sobran:
        raise ErrorDelManual(f"{donde}: no se conoce «" + "», «".join(sorted(sobran)) + "». Se puede usar: "
                             + ", ".join(sorted(permitidas)) + ".")


def _tema(t: dict, cap: Capitulo, archivo: str, figuras: dict[str, Figura]) -> Tema:
    donde = f"{archivo}, tema «{t.get('id', '?')}»"
    _solo_claves(t, {"id", "tipo", "titulo", "para_que", "donde", "quien", "solo_administradora", "bloque", "figura"},
                 donde)
    tid = _texto(t, "id", donde)
    if not _ID.fullmatch(tid):
        raise ErrorDelManual(f"{donde}: el id debe ir en minúsculas, sin tildes ni espacios (use guiones).")
    tipo = t.get("tipo", "tarea")
    if tipo not in TIPOS_TEMA:
        raise ErrorDelManual(f"{donde}: tipo «{tipo}» no existe. Use: {', '.join(TIPOS_TEMA)}.")
    tema = Tema(tid, tipo, _texto(t, "titulo", donde), cap, t.get("para_que", ""), t.get("donde", ""),
                t.get("quien", cap.quien), solo_administradora=bool(t.get("solo_administradora", False)))
    for f in t.get("figura", []):
        _agregar_figura(figuras, f, donde)
    for i, b in enumerate(t.get("bloque", []), 1):
        tema.bloques.append(_bloque(b, f"{donde}, bloque {i}"))
    if not tema.bloques and not tema.para_que:
        raise ErrorDelManual(f"{donde}: el tema no tiene bloques.")
    _probar_marcado(tema, donde)
    return tema


def _bloque(b: dict, donde: str) -> Bloque:
    tipos = [k for k in b if k in TIPOS_BLOQUE and k not in ("figura",)] or (["figura"] if "figura" in b else [])
    # «figura» acompaña a un paso o a unos pasos; sola es un bloque de figura
    if "paso" in b or "pasos" in b:
        tipos = ["paso" if "paso" in b else "pasos"]
    if len(set(tipos) - {"figura"}) > 1:
        raise ErrorDelManual(f"{donde}: un bloque lleva una sola cosa (texto, paso, figura, tabla…); este trae "
                             + ", ".join(tipos) + ".")
    if not tipos:
        raise ErrorDelManual(f"{donde}: bloque vacío. Use una de: {', '.join(TIPOS_BLOQUE)}.")
    tipo = tipos[0]
    extras = {"figura", "leyenda", "titulo", "disposicion", "anchos", "columnas", "filas", "solucion", "definicion",
              "lado", "figuras", "inicio", "ver"}
    _solo_claves(b, set(TIPOS_BLOQUE) | extras, donde)
    if "inicio" in b and (tipo not in ("paso", "pasos") or not isinstance(b["inicio"], int)
                          or isinstance(b["inicio"], bool) or not 1 <= b["inicio"] <= 30):
        raise ErrorDelManual(f"{donde}: inicio = N (un número de 1 a 30) va solo en un paso o en unos pasos: con él, "
                             "ese bloque se numera desde N.")
    if tipo == "tabla":
        tabla = b["tabla"]
        if (not isinstance(tabla, dict) or not isinstance(tabla.get("filas"), list) or not tabla["filas"]
                or not all(isinstance(f, list) and all(isinstance(c, str) for c in f) for f in tabla["filas"])):
            raise ErrorDelManual(f"{donde}: tabla = {{ columnas = [\"…\", \"…\"], filas = [[\"…\", \"…\"], …] }}, con "
                                 "al menos una fila y cada celda entre comillas.")
        ncol = len(tabla.get("columnas") or tabla["filas"][0])
        for fila in tabla["filas"]:
            if len(fila) != ncol:
                raise ErrorDelManual(f"{donde}: cada fila de la tabla debe tener {ncol} celdas: {fila}.")
        anchos = tabla.get("anchos")
        if anchos is not None and (not isinstance(anchos, list) or len(anchos) != ncol or not all(
                isinstance(a, (int, float)) and not isinstance(a, bool) for a in anchos)):
            raise ErrorDelManual(f"{donde}: anchos = [{', '.join(['…'] * ncol)}], un número (por ciento) por columna.")
    if tipo == "problema" and not b.get("solucion"):
        raise ErrorDelManual(f"{donde}: un problema lleva también «solucion».")
    if tipo == "termino" and not b.get("definicion"):
        raise ErrorDelManual(f"{donde}: un término lleva también «definicion».")
    if "ver" in b and (tipo != "termino" or not isinstance(b["ver"], str) or not b["ver"]):
        raise ErrorDelManual(f"{donde}: ver = \"id\" va solo en un término (la sección donde se explica).")
    if tipo == "figuras" and (not isinstance(b["figuras"], list) or len(b["figuras"]) < 2):
        raise ErrorDelManual(f"{donde}: figuras = [\"id-1\", \"id-2\"] (dos o tres figuras en una fila).")
    if b.get("disposicion") not in (None, "al_lado", "debajo"):
        raise ErrorDelManual(f"{donde}: disposicion es «al_lado» o «debajo».")
    if tipo == "zonas":
        for z in b["zonas"]:
            if not isinstance(z, dict) or not {"numero", "nombre"} <= set(z):
                raise ErrorDelManual(f"{donde}: cada zona es {{ numero = 1, nombre = \"Menú\", texto = \"…\" }}.")
    if tipo == "muestras":
        for s in b["muestras"]:
            if not isinstance(s, dict) or s.get("simbolo") not in SIMBOLOS or not s.get("texto"):
                raise ErrorDelManual(f"{donde}: cada muestra es {{ simbolo = \"numero\", texto = \"…\" }}; símbolos: "
                                     + ", ".join(SIMBOLOS) + ".")
    if tipo == "pasos" and (not isinstance(b["pasos"], list) or not b["pasos"]):
        raise ErrorDelManual(f"{donde}: pasos = [\"primer paso\", \"segundo paso\"].")
    return Bloque(tipo, dict(b))


def _agregar_figura(figuras: dict[str, Figura], f: dict, donde: str) -> None:
    lugar = f"{donde}, figura «{f.get('id', '?')}»"
    _solo_claves(f, {"id", "pantalla", "sesion", "etapa", "acciones", "despues", "recorte", "margen", "contexto",
                     "atenuar", "foco", "marco", "vista_general", "leyenda", "ancho", "dibujo", "velo_liso", "ocultar",
                     "permisos_cajero", "marca", "ventana", "programa", "equipo", "red", "permiso", "pausar"}, lugar)
    ventana = f.get("ventana")
    if ventana is not None and not (isinstance(ventana, list) and len(ventana) == 2 and all(
            isinstance(v, int) and not isinstance(v, bool) and 320 <= v <= 2400 for v in ventana)):
        raise ErrorDelManual(f"{lugar}: ventana = [ancho, alto] en px, por ejemplo [1366, 900] (de 320 a 2400).")
    for clave, opciones in (("programa", PROGRAMAS), ("equipo", EQUIPOS), ("red", REDES), ("permiso", PERMISOS),
                            ("pausar", PAUSAS)):
        if clave in f and f[clave] not in opciones:
            raise ErrorDelManual(f"{lugar}: {clave} es uno de {', '.join(opciones)}.")
    if f.get("programa", "contabilidad") != "instalador" and set(f) & {"equipo", "red", "permiso", "pausar"}:
        raise ErrorDelManual(f"{lugar}: equipo, red, permiso y pausar son solo para las figuras del instalador "
                             "(programa = \"instalador\").")
    permisos = f.get("permisos_cajero")
    if permisos is not None and (not isinstance(permisos, list) or not all(p in PERMISOS_CAJERO for p in permisos)):
        raise ErrorDelManual(f"{lugar}: permisos_cajero es la lista de casillas que el cajero tiene encendidas en la "
                             f"figura ([] = ninguna): {', '.join(PERMISOS_CAJERO)}.")
    fid = _texto(f, "id", lugar)
    if not _ID.fullmatch(fid):
        raise ErrorDelManual(f"{lugar}: el id debe ir en minúsculas, sin tildes ni espacios (use guiones).")
    if fid in figuras:
        raise ErrorDelManual(f"{lugar}: ya hay otra figura con el id «{fid}» (en {figuras[fid].archivo}).")
    fig = Figura(fid, donde.split(",")[0], pantalla=f.get("pantalla"), sesion=f.get("sesion", "administradora"),
                 etapa=f.get("etapa", "normal"), acciones=list(f.get("acciones", [])),
                 despues=list(f.get("despues", [])), recorte=f.get("recorte", "auto"), margen=_margen(f.get("margen", 24), lugar),
                 contexto=list(f.get("contexto", [])), atenuar=bool(f.get("atenuar", False)), foco=bool(f.get("foco")),
                 marco=bool(f.get("marco")), vista_general=bool(f.get("vista_general")), leyenda=f.get("leyenda", ""),
                 ancho=f.get("ancho"), dibujo=f.get("dibujo"), velo_liso=bool(f.get("velo_liso")), ocultar=list(f.get("ocultar", [])),
                 permisos_cajero=list(permisos) if permisos is not None else None,
                 ventana=list(ventana) if ventana is not None else None, programa=f.get("programa", "contabilidad"),
                 equipo=f.get("equipo", "principal"), red=f.get("red", "con-principal"),
                 permiso=f.get("permiso", "si"), pausar=f.get("pausar"))
    if fig.programa == "instalador" and (fig.sesion != "administradora" and "sesion" in f or fig.etapa != "normal"
                                         or fig.permisos_cajero is not None):
        raise ErrorDelManual(f"{lugar}: una figura del instalador no lleva sesion, etapa ni permisos_cajero (el "
                             "instalador no tiene personas).")
    if fig.sesion not in SESIONES:
        raise ErrorDelManual(f"{lugar}: sesion es una de {', '.join(SESIONES)}.")
    if fig.etapa not in ETAPAS:
        raise ErrorDelManual(f"{lugar}: etapa es una de {', '.join(ETAPAS)}.")
    if fig.dibujo is None and not fig.pantalla:
        raise ErrorDelManual(f"{lugar}: falta «pantalla» (la ruta que se abre, por ejemplo \"/login\").")
    if fig.dibujo is not None and fig.dibujo not in DIBUJOS:
        raise ErrorDelManual(f"{lugar}: dibujo es uno de {', '.join(DIBUJOS)}.")
    if fig.pantalla and not fig.pantalla.startswith("/"):
        raise ErrorDelManual(f"{lugar}: la pantalla es una ruta del programa que empieza con / (por ejemplo \"/ayuda\").")
    for i, a in enumerate(fig.acciones + fig.despues, 1):
        if not isinstance(a, dict) or len(set(a) & set(ACCIONES)) != 1:
            raise ErrorDelManual(f"{lugar}, acción {i}: {a!r} no es una acción. Cada acción lleva una sola de: "
                                 f"{', '.join(ACCIONES)}.")
        for clave, valor in a.items():
            esperado = _TIPOS_ACCION.get(clave)
            if esperado is None:
                raise ErrorDelManual(f"{lugar}, acción {i}: no se conoce «{clave}». Se puede usar: "
                                     f"{', '.join(_TIPOS_ACCION)}.")
            if isinstance(valor, bool) and esperado is not bool or not isinstance(valor, esperado):
                que = {str: "un texto entre comillas", bool: "true o false"}.get(esperado, "un número sin comillas")
                raise ErrorDelManual(f"{lugar}, acción {i}: «{clave}» es {que}.")
        if "ir" in a and not a["ir"].startswith("/"):
            raise ErrorDelManual(f"{lugar}, acción {i}: ir = \"/ruta\", una pantalla del programa que empieza con /.")
    for i, m in enumerate(f.get("marca", []), 1):
        _solo_claves(m, {"en", "tipo", "tecla", "numero", "punta", "lado", "recuadro", "todos"}, f"{lugar}, marca {i}")
        for clave in ("recuadro", "todos"):
            if not isinstance(m.get(clave, clave == "recuadro"), bool):
                raise ErrorDelManual(f"{lugar}, marca {i}: {clave} es true o false.")
        tipo = m.get("tipo", "clic")
        if tipo not in TIPOS_MARCA:
            raise ErrorDelManual(f"{lugar}, marca {i}: tipo «{tipo}» no existe. Use: {', '.join(TIPOS_MARCA)}.")
        if m.get("todos") and tipo != "zona":
            raise ErrorDelManual(f"{lugar}, marca {i}: todos = true es solo para marcas de tipo «zona» (una zona que "
                                 "abarca varios elementos, como una columna).")
        if tipo == "tecla" and not m.get("tecla"):
            raise ErrorDelManual(f"{lugar}, marca {i}: una marca de tecla lleva tecla = \"Ctrl+B\" (por ejemplo).")
        if m.get("lado") is not None and m["lado"] not in LADOS:
            raise ErrorDelManual(f"{lugar}, marca {i}: lado es uno de {', '.join(LADOS)}.")
        if m.get("lado") == "junto" and tipo != "escribir":
            raise ErrorDelManual(f"{lugar}, marca {i}: lado = \"junto\" (dentro del campo, junto al cursor) es solo "
                                 "para marcas de tipo «escribir».")
        numero = m.get("numero")
        if numero is not None and (isinstance(numero, bool) or not isinstance(numero, int) or numero < 0):
            raise ErrorDelManual(f"{lugar}, marca {i}: numero es un número entero (0 = sin número).")
        punta = m.get("punta")
        if punta is not None and (not isinstance(punta, list) or len(punta) != 2 or not all(
                isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1 for x in punta)):
            raise ErrorDelManual(f"{lugar}, marca {i}: punta = [x, y], fracciones del ancho y del alto del control "
                                 "entre 0 y 1 (por ejemplo [0.5, 0.6]).")
        if punta is not None and tipo not in ("clic", "doble-clic"):
            raise ErrorDelManual(f"{lugar}, marca {i}: punta solo se usa en marcas de clic o doble clic.")
        fig.marcas.append(Marca(_texto(m, "en", f"{lugar}, marca {i}"), tipo, m.get("tecla"), m.get("numero"),
                                tuple(punta) if punta else None, m.get("lado"), bool(m.get("recuadro", True)),
                                bool(m.get("todos", False))))
    if fig.vista_general and any(m.tipo != "zona" for m in fig.marcas):
        raise ErrorDelManual(f"{lugar}: una vista general solo lleva marcas de tipo «zona» (para señalar dónde "
                             "hacer clic, use un recorte que se pueda leer).")
    figuras[fid] = fig


def _margen(m, lugar: str):
    if isinstance(m, int):
        return m
    if isinstance(m, list) and len(m) == 4 and all(isinstance(x, int) for x in m):
        return list(m)
    raise ErrorDelManual(f"{lugar}: margen es un número (px) o [arriba, derecha, abajo, izquierda].")


def textos_del_tema(tema: Tema) -> list[str]:
    """Todos los textos con marcado de un tema (título, cabeza y bloques)."""
    textos = [tema.titulo, tema.para_que, tema.donde, tema.quien]
    for b in tema.bloques:
        for k, v in b.datos.items():
            if k in ("figura", "figuras", "disposicion", "anchos", "lado"):
                continue
            if isinstance(v, str):
                textos.append(v)
            elif isinstance(v, list):
                textos.extend(x for x in v if isinstance(x, str))
                for x in v:
                    if isinstance(x, list):
                        textos.extend(y for y in x if isinstance(y, str))
                    elif isinstance(x, dict):
                        textos.extend(y for y in x.values() if isinstance(y, str))
            elif isinstance(v, dict):
                textos.extend(y for y in v.get("columnas", []) if isinstance(y, str))
                for x in v.get("filas", []):
                    textos.extend(y for y in x if isinstance(y, str))
    return [t for t in textos if t]


def _probar_marcado(tema: Tema, donde: str) -> None:
    for t in textos_del_tema(tema):
        try:
            marcado.en_linea(t)
        except marcado.ErrorDeMarcado as e:
            raise ErrorDelManual(f"{donde}: {e}") from None


def _revisar_referencias(manual: Manual) -> None:
    usadas = figuras_usadas(manual.partes)
    for t in manual.temas():
        for i, b in enumerate(t.bloques, 1):
            for fid in ids_de_figuras(b):
                if fid not in manual.figuras:
                    raise ErrorDelManual(f"{t.capitulo.archivo.name}, tema «{t.id}», bloque {i}: la figura «{fid}» "
                                         "no está declarada (falta su [[tema.figura]] con ese id).")
    sueltas = set(manual.figuras) - usadas
    if sueltas:
        raise ErrorDelManual("Figuras declaradas que ningún bloque muestra: " + ", ".join(sorted(sueltas))
                             + ". Quítelas o agréguelas a un bloque (figura = \"id\").")
    claves = {c.clave for c in manual.capitulos()} | {t.id for t in manual.temas()}
    for m in manual.muestra:
        if m not in claves:
            raise ErrorDelManual(f"manual.toml: la muestra pide «{m}», que no es un capítulo ni un tema.")
    for t in manual.temas():
        for texto in textos_del_tema(t):
            for ref in marcado.referencias(texto):
                if ref not in claves:
                    raise ErrorDelManual(f"{t.capitulo.archivo.name}, tema «{t.id}»: la referencia @[{ref}] no es el id "
                                         "de ningún tema ni la clave de ningún capítulo.")
                destino = next((c for c in manual.capitulos() if c.clave == ref), None)
                if destino is None:
                    destino = next(x for x in manual.temas() if x.id == ref).capitulo
                if destino.numero is None:
                    raise ErrorDelManual(f"{t.capitulo.archivo.name}, tema «{t.id}»: @[{ref}] está en los preliminares, "
                                         "que no llevan número. Nómbrelo por su título.")
