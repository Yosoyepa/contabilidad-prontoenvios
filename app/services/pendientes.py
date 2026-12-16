"""Pendientes (F03): una sola lista de lo que falta, armada con revisiones que cada area registra.

Respuesta (GET /api/pendientes): {"total": n, "items": [item, ...]}; GET /api/pendientes/conteo: {"total": n}.
`total` es el numero de lineas (items). Cada item tiene exactamente estas claves:

    clave          texto unico de la linea ("caja_sin_cerrar"; si una revision da varias lineas, "<clave>:<n>")
    nivel          "alta" | "media" | "baja" (orden de la lista: alta primero; dentro del nivel, el `orden` de la revision)
    titulo         tarea que empieza con un verbo: «Cerrar la caja del viernes 5 de diciembre»
    detalle        el dato que la justifica: «Quedó abierta: 34 registros y $ 488.150 vendido.» ("" si no hay)
    cantidad       entero (dias, gastos, clientes...; 1 si no se dice)
    valor          pesos enteros o null
    enlace         ruta de este programa donde se resuelve ("/caja/2026-12-05") o null
    texto_enlace   texto del boton ("Cerrar") o null

Cada linea desaparece sola cuando se resuelve: todo se calcula de los datos en cada llamada (no hay nada que marcar).

Como agrega un area sus revisiones (sin tocar este archivo): cree app/services/pendientes_<area>.py, uno de MODULOS,
que se importa solo si existe:

    from . import pendientes

    @pendientes.revision("gastos_sin_clasificar", roles=("admin",), orden=60)
    def gastos_sin_clasificar(conn, ctx):
        n, total = ...                      # consultas de solo lectura; ctx.hoy, ctx.desde_uso, ctx.config...
        if not n:
            return []
        return [{"titulo": f"Clasificar {n} gastos de este mes", "detalle": "...", "cantidad": n, "valor": total,
                 "enlace": "/movimientos?tipo=egreso", "texto_enlace": "Clasificar", "nivel": "media"}]

- La funcion recibe (conn, ctx) y devuelve una lista de dicts (vacia si no hay nada). Solo `titulo` es obligatorio.
- `roles`: quien la ve ("admin", "cajero"). El cajero ve solo lo suyo: si una revision es para los dos, filtre con
  ctx.es_admin / ctx.usuario_id (p. ej., sus propios gastos). `permiso` (opcional): casilla de lo que ve el cajero
  (F15) sin la cual el cajero no la ve. `orden`: menor = mas arriba dentro de su nivel.
- Si una revision falla (excepcion o datos mal formados), queda en el registro del programa (logger
  "contabilidad.pendientes") y las demas siguen: la lista nunca se cae por una revision.
- Las revisiones de la operacion diaria miran desde ctx.desde_uso (clave fecha_inicio_uso o, si esta vacia, el primer
  movimiento registrado en el programa, no importado) para no llenar la lista con la historia importada; las de
  cartera y saldos miran todo.

ctx (Contexto): hoy 'AAAA-MM-DD', usuario {id, usuario, nombre, rol} o None, rol, usuario_id, es_admin, permisos
(F15, {"informes", "bancos", "movimientos", "cartera"} -> bool), config (claves de app/claves_config.py:
ctx.config.texto(clave), .entero(clave), .si_no(clave); con su valor por defecto), desde_uso, dias_antes(n).
Textos: texto_dia(fecha, hoy), cantidad(n, "registro", "registros"), enumerar([...]) y util.pesos para el dinero.
"""
from __future__ import annotations

import importlib
import importlib.util
import logging
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable

from .. import claves_config, db
from ..util import ErrorValidacion, fecha_larga, hoy_local, normalizar_fecha

log = logging.getLogger("contabilidad.pendientes")

NIVELES = ("alta", "media", "baja")
ROLES = ("admin", "cajero")
# Modulos de las areas, en este orden. Se importan solo si existen; uno que falle al importar queda en el registro.
MODULOS = ("pendientes_base", "pendientes_caja", "pendientes_cartera", "pendientes_cuentas", "pendientes_gastos",
           "pendientes_config", "pendientes_copias")
CLAVES_ITEM = ("clave", "nivel", "titulo", "detalle", "cantidad", "valor", "enlace", "texto_enlace")


@dataclass(frozen=True)
class Revision:
    clave: str
    funcion: Callable[[sqlite3.Connection, "Contexto"], list[dict]]
    roles: tuple[str, ...]
    orden: int
    permiso: str | None


REVISIONES: dict[str, Revision] = {}
_cargados = False


def _origen(funcion) -> str:
    return f"{getattr(funcion, '__module__', '')}.{getattr(funcion, '__qualname__', repr(funcion))}"


def registrar(clave: str, funcion: Callable, *, roles: tuple[str, ...] | list[str] = ("admin",), orden: int = 100,
              permiso: str | None = None) -> Revision:
    """Agrega una revision. ValueError si la clave ya es de otra funcion o si roles/permiso no existen."""
    clave = (clave or "").strip()
    if not clave or ":" in clave:
        raise ValueError("La clave de una revisión de pendientes no puede estar vacía ni llevar «:».")
    roles = tuple(roles)
    if not roles or any(r not in ROLES for r in roles):
        raise ValueError(f"Roles no válidos para la revisión {clave!r}: {roles!r}. Use {ROLES!r}.")
    if permiso is not None and permiso not in claves_config.PERMISOS_CAJERO:
        raise ValueError(f"Permiso desconocido en la revisión {clave!r}: {permiso!r}.")
    previa = REVISIONES.get(clave)
    if previa is not None and _origen(previa.funcion) != _origen(funcion):
        raise ValueError(f"Ya hay una revisión de pendientes con la clave {clave!r} ({_origen(previa.funcion)}).")
    rev = Revision(clave, funcion, roles, int(orden), permiso)
    REVISIONES[clave] = rev
    return rev


def revision(clave: str, *, roles: tuple[str, ...] | list[str] = ("admin",), orden: int = 100,
             permiso: str | None = None):
    """Decorador: @pendientes.revision("clave", roles=("admin", "cajero"), orden=10)."""
    def decorador(funcion):
        registrar(clave, funcion, roles=roles, orden=orden, permiso=permiso)
        return funcion
    return decorador


def quitar(clave: str) -> None:
    REVISIONES.pop(clave, None)


def _importar(nombre: str):
    """Importa app.services.<nombre> si el archivo existe; si no existe, None."""
    ruta = f"{__package__}.{nombre}"
    if importlib.util.find_spec(ruta) is None:
        return None
    return importlib.import_module(ruta)


def cargar_modulos() -> list[str]:
    """Importa los MODULOS que existan (una sola vez). Devuelve los que quedaron cargados."""
    global _cargados
    cargados = []
    for nombre in MODULOS:
        try:
            if _importar(nombre) is not None:
                cargados.append(nombre)
        except Exception:
            log.exception("No se pudo cargar el módulo de pendientes %s; las demás revisiones siguen.", nombre)
    _cargados = True
    return cargados


# ---------------------------------------------------------------------------------------------------------------------
# Contexto de una revision
# ---------------------------------------------------------------------------------------------------------------------
class Config:
    """Claves de config (app/claves_config.py) leidas una sola vez por calculo, con su valor por defecto."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn
        self._valores: dict[tuple[str, str], object] = {}

    def _leer(self, tipo: str, clave: str, lector):
        llave = (tipo, clave)
        if llave not in self._valores:
            self._valores[llave] = lector(self._conn, clave)
        return self._valores[llave]

    def texto(self, clave: str) -> str:
        return self._leer("texto", clave, claves_config.leer)

    def entero(self, clave: str) -> int:
        return self._leer("entero", clave, claves_config.leer_entero)

    def si_no(self, clave: str) -> bool:
        return self._leer("si_no", clave, claves_config.leer_si_no)

    def __getitem__(self, clave: str) -> str:
        return self.texto(clave)


_SIN_CALCULAR = object()


class Contexto:
    """Lo que recibe cada revision. Ver el comentario del modulo."""

    def __init__(self, conn: sqlite3.Connection, usuario: dict | None, hoy: str | date | None = None,
                 permisos: dict[str, bool] | None = None):
        self._conn = conn
        self.hoy = normalizar_fecha(hoy) if hoy else hoy_local()
        self.usuario = usuario
        self.rol = (usuario or {}).get("rol") or "cajero"
        self.usuario_id = (usuario or {}).get("id")
        self.es_admin = self.rol == "admin"
        self.config = Config(conn)
        if permisos is None:
            permisos = ({k: True for k in claves_config.PERMISOS_CAJERO} if self.es_admin
                        else claves_config.leer_permisos(conn))
        self.permisos = permisos
        self._desde_uso = _SIN_CALCULAR

    @property
    def desde_uso(self) -> str | None:
        """Dia desde el que miran las revisiones de la operacion: fecha_inicio_uso o, si esta vacia (o danada), el
        primer movimiento registrado en el programa (no importado) que no este anulado. None: aun no se usa."""
        if self._desde_uso is _SIN_CALCULAR:
            texto = (self.config.texto("fecha_inicio_uso") or "").strip()
            try:
                desde = normalizar_fecha(texto) if texto else None
            except ErrorValidacion:
                desde = None
            if desde is None:
                desde = db.escalar(self._conn, "SELECT MIN(fecha) FROM movimientos "
                                               "WHERE importacion_id IS NULL AND anulado = 0")
            self._desde_uso = desde
        return self._desde_uso

    def dias_antes(self, n: int) -> str:
        """Fecha de hace n dias ('AAAA-MM-DD')."""
        return (date.fromisoformat(self.hoy) - timedelta(days=int(n))).isoformat()

    def primer_dia_mes_anterior(self) -> str:
        d = date.fromisoformat(self.hoy).replace(day=1) - timedelta(days=1)
        return d.replace(day=1).isoformat()


# ---------------------------------------------------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------------------------------------------------
def texto_dia(fecha: str, hoy: str) -> str:
    """«viernes 5 de diciembre» (con « de 2025» si no es del año de hoy)."""
    texto = fecha_larga(fecha)
    if texto and str(fecha)[:4] == str(hoy)[:4]:
        return texto.rsplit(" de ", 1)[0]
    return texto


def cantidad(n: int, singular: str, plural: str) -> str:
    """«1 registro», «1.234 registros»."""
    return f"{n:,}".replace(",", ".") + " " + (singular if n == 1 else plural)


def enumerar(textos: list[str], maximo: int = 3) -> str:
    """«a», «a y b», «a, b y c», «a, b, c y 2 más»."""
    textos = [str(t) for t in textos]
    if len(textos) > maximo:
        resto = len(textos) - maximo
        return ", ".join(textos[:maximo]) + f" y {resto} más"
    if len(textos) <= 1:
        return "".join(textos)
    return ", ".join(textos[:-1]) + " y " + textos[-1]


# ---------------------------------------------------------------------------------------------------------------------
# Calculo
# ---------------------------------------------------------------------------------------------------------------------
def _entero(valor, campo: str, *, nulo: bool) -> int | None:
    if valor is None and nulo:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{campo} debe ser un número")
    return int(round(valor))


def _item(rev: Revision, dato: dict, numero: int, varios: bool) -> dict:
    if not isinstance(dato, dict):
        raise ValueError("cada línea debe ser un dict")
    titulo = str(dato.get("titulo") or "").strip()
    if not titulo:
        raise ValueError("falta el título")
    nivel = dato.get("nivel") or "media"
    if nivel not in NIVELES:
        raise ValueError(f"nivel desconocido {nivel!r}")
    clave = str(dato.get("clave") or (f"{rev.clave}:{numero}" if varios else rev.clave))
    enlace = dato.get("enlace") or None
    texto_enlace = dato.get("texto_enlace") or None
    if enlace is not None and (not isinstance(enlace, str) or not enlace.startswith("/") or enlace.startswith("//")
                               or "\\" in enlace):
        log.warning("Pendientes: la revisión %s dio un enlace que no es de este programa (%r); se quita.",
                    rev.clave, enlace)
        enlace = texto_enlace = None
    cuantos = dato.get("cantidad")
    return {
        "clave": clave,
        "nivel": nivel,
        "titulo": titulo,
        "detalle": str(dato.get("detalle") or "").strip(),
        "cantidad": 1 if cuantos is None else _entero(cuantos, "cantidad", nulo=False),
        "valor": _entero(dato.get("valor"), "valor", nulo=True),
        "enlace": enlace,
        "texto_enlace": str(texto_enlace) if texto_enlace else None,
    }


def _visibles(ctx: Contexto) -> list[Revision]:
    revisiones = []
    for rev in REVISIONES.values():
        if ctx.rol not in rev.roles:
            continue
        if rev.permiso and not ctx.es_admin and not ctx.permisos.get(rev.permiso, True):
            continue
        revisiones.append(rev)
    return sorted(revisiones, key=lambda r: (r.orden, r.clave))


def calcular(conn: sqlite3.Connection, usuario: dict | None, hoy: str | date | None = None,
             permisos: dict[str, bool] | None = None) -> dict:
    """{"total": n, "items": [...]} para esa persona (ver el comentario del modulo)."""
    if not _cargados:
        cargar_modulos()
    if not usuario:
        return {"total": 0, "items": []}
    ctx = Contexto(conn, usuario, hoy, permisos)
    lineas = []
    for rev in _visibles(ctx):
        try:
            datos = rev.funcion(conn, ctx)
        except Exception:
            log.exception("Pendientes: la revisión %s falló; las demás siguen.", rev.clave)
            continue
        if datos is None:
            continue
        if isinstance(datos, dict):
            datos = [datos]
        if not isinstance(datos, (list, tuple)):
            log.error("Pendientes: la revisión %s no devolvió una lista (%s); se omite.", rev.clave,
                      type(datos).__name__)
            continue
        varios = len(datos) > 1
        for numero, dato in enumerate(datos, start=1):
            try:
                item = _item(rev, dato, numero, varios)
            except (ValueError, TypeError) as e:
                log.error("Pendientes: una línea de la revisión %s no es válida (%s); se omite.", rev.clave, e)
                continue
            lineas.append((NIVELES.index(item["nivel"]), rev.orden, rev.clave, numero, item))
    lineas.sort(key=lambda x: x[:4])
    items = [x[4] for x in lineas]
    return {"total": len(items), "items": items}


def conteo(conn: sqlite3.Connection, usuario: dict | None, hoy: str | date | None = None,
           permisos: dict[str, bool] | None = None) -> dict:
    """{"total": n}: el numero que muestra el menu junto a Inicio (el mismo `total` de calcular)."""
    return {"total": calcular(conn, usuario, hoy, permisos)["total"]}
