"""Categorizacion automatica de movimientos segun palabras clave (tabla `reglas`).

Un patron coincide con palabras completas del texto (sin tildes, minusculas).
Si termina en '*' coincide con palabras que empiecen asi: 'cafe*' -> 'cafeteria'.
Gana la regla de menor prioridad; a igual prioridad, la que aparece primero en el texto y luego el patron mas largo.

Prioridades (SER-06): las reglas de fabrica van de 5 a 60 y la palabra suelta «pago» de «Pagos a personal» queda al
final (900, migracion m0013); las que crea la persona (al clasificar gastos o en Configuracion) llevan
PRIORIDAD_DE_LA_PERSONA = 1, asi le ganan a cualquier regla de fabrica.

Reglas que se reaplican (F09): `coincidencias(conn, regla_id)` lista los movimientos anteriores que la regla
clasificaria de otra forma y `reaplicar(conn, regla_id, ids)` les pone su categoria (ver services/gastos.py: un lote
con bitacora que se puede deshacer).
"""
from __future__ import annotations

import re
import sqlite3

from ..db import bitacora, fila
from ..util import ErrorValidacion, texto_busqueda

_POR_DEFECTO = {"ingreso": "otros_ingresos", "egreso": "otros_gastos"}
PRIORIDAD_DE_LA_PERSONA = 1
PRIORIDAD_ULTIMA = 900
# La palabra suelta que manda todo «pago ...» a «Pagos a personal»: no cuenta como clasificacion (F09).
REGLAS_COMODIN = frozenset({("personal", "pago")})
LARGO_PATRON = (3, 60)


def compilar_patron(patron: str) -> re.Pattern | None:
    p = texto_busqueda(patron)
    if not p:
        return None
    prefijo = p.endswith("*")
    p = p.rstrip("*").strip()
    if not p:
        return None
    cuerpo = re.escape(p).replace(r"\ ", r"\s+")
    fin = "" if prefijo else r"(?![a-z0-9])"
    return re.compile(r"(?<![a-z0-9])" + cuerpo + fin)


def normalizar_patron(patron: str | None) -> str:
    """Palabra o frase clave como se guarda: minusculas, sin tildes ni signos, con '*' al final si se escribio.
    ErrorValidacion si queda muy corta o muy larga."""
    crudo = texto_busqueda(patron or "")
    prefijo = crudo.rstrip().endswith("*")
    palabras = re.findall(r"[a-z0-9]+", crudo)
    texto = " ".join(palabras)
    minimo, maximo = LARGO_PATRON
    if len(texto) < minimo:
        raise ErrorValidacion(f"Escriba una palabra clave de al menos {minimo} letras.")
    if len(texto) > maximo:
        raise ErrorValidacion(f"La palabra clave es muy larga (máximo {maximo} caracteres).")
    return texto + ("*" if prefijo else "")


class Categorizador:
    """Carga las reglas una vez; util para importar miles de filas."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        filas = conn.execute(
            """SELECT r.id, r.patron, r.prioridad, c.id AS categoria_id, c.tipo, c.clave
               FROM reglas r JOIN categorias c ON c.id = r.categoria_id
               WHERE c.activa = 1"""
        ).fetchall()
        reglas = []
        for f in filas:
            rx = compilar_patron(f["patron"])
            if rx is not None:
                comodin = (f["clave"], texto_busqueda(f["patron"])) in REGLAS_COMODIN
                # SER-06: la palabra suelta «pago» va de ultima aunque la base la tenga con la prioridad de fabrica
                # (una base nueva la crea la semilla despues de las migraciones)
                prio = max(f["prioridad"], PRIORIDAD_ULTIMA) if comodin else f["prioridad"]
                reglas.append((prio, -len(f["patron"]), f["tipo"], rx, f["categoria_id"], f["id"],
                               f["patron"], comodin))
        reglas.sort(key=lambda r: (r[0], r[1], r[5]))
        self.reglas = reglas
        self.por_clave = {
            r["clave"]: r["id"]
            for r in conn.execute("SELECT id, clave FROM categorias WHERE clave IS NOT NULL").fetchall()
        }
        self.por_nombre = {
            (texto_busqueda(r["nombre"]), r["tipo"]): r["id"]
            for r in conn.execute("SELECT id, nombre, tipo FROM categorias").fetchall()
        }

    def buscar_regla(self, texto: str | None, tipo: str, sin_comodin: bool = False) -> dict | None:
        """Regla que gana para ese texto: {regla_id, patron, prioridad, categoria_id, comodin}, o None.

        Gana la menor prioridad; a igual prioridad, la palabra que aparece primero en el texto
        ("almuerzo mensajero" -> cafeteria) y despues el patron mas largo. Con sin_comodin no cuenta la palabra
        suelta «pago» (para saber si un gasto quedo clasificado por algo mas que esa palabra)."""
        t = texto_busqueda(texto)
        if not t:
            return None
        mejor = None
        for prio, largo_neg, tipo_regla, rx, cat_id, regla_id, patron, comodin in self.reglas:
            if tipo_regla != tipo or (sin_comodin and comodin):
                continue
            if mejor is not None and prio > mejor[0][0]:
                break  # las reglas estan ordenadas por prioridad
            m = rx.search(t)
            if m:
                clave = (prio, m.start(), largo_neg)
                if mejor is None or clave < mejor[0]:
                    mejor = (clave, {"regla_id": regla_id, "patron": patron, "prioridad": prio,
                                     "categoria_id": cat_id, "comodin": comodin})
        return mejor[1] if mejor else None

    def buscar(self, texto: str | None, tipo: str) -> int | None:
        """Categoria segun reglas o None si ninguna coincide."""
        regla = self.buscar_regla(texto, tipo)
        return regla["categoria_id"] if regla else None

    def categoria_para(self, texto: str | None, tipo: str, defecto_clave: str | None = None) -> int | None:
        """Categoria por reglas; si no hay coincidencia, la categoria por defecto."""
        if tipo == "transferencia":
            return None
        encontrada = self.buscar(texto, tipo)
        if encontrada:
            return encontrada
        clave = defecto_clave or _POR_DEFECTO.get(tipo)
        return self.por_clave.get(clave) if clave else None

    def id_por_clave(self, clave: str) -> int | None:
        return self.por_clave.get(clave)

    def id_por_nombre(self, nombre: str, tipo: str) -> int | None:
        return self.por_nombre.get((texto_busqueda(nombre), tipo))


def texto_de(m: dict) -> str:
    """Texto con que se categoriza un movimiento: descripcion y orden (lo mismo que al registrarlo)."""
    return " ".join(x for x in (m.get("descripcion"), m.get("orden")) if x)


def crear_regla(conn: sqlite3.Connection, patron: str | None, categoria_id: int, usuario_id: int | None = None,
                prioridad: int = PRIORIDAD_DE_LA_PERSONA) -> tuple[int, bool]:
    """Regla de la persona (prioridad 1: le gana a las de fabrica). Si ya hay una igual para esa categoria, la
    reusa. Devuelve (regla_id, creada). Bitacora «crear» «regla» con «patron -> categoria»."""
    patron = normalizar_patron(patron)
    cat = fila(conn, "SELECT id, nombre, tipo, activa FROM categorias WHERE id = ?", (categoria_id,))
    if not cat:
        raise ErrorValidacion("La categoría elegida no existe. Actualice la página.")
    if not cat["activa"]:
        raise ErrorValidacion("La categoría elegida está desactivada.")
    previa = fila(conn, "SELECT id, prioridad FROM reglas WHERE patron = ? AND categoria_id = ?", (patron, categoria_id))
    if previa:
        if previa["prioridad"] > prioridad:
            conn.execute("UPDATE reglas SET prioridad = ? WHERE id = ?", (prioridad, previa["id"]))
        return previa["id"], False
    regla_id = conn.execute("INSERT INTO reglas(patron, categoria_id, prioridad) VALUES (?, ?, ?)",
                            (patron, categoria_id, prioridad)).lastrowid
    bitacora(conn, usuario_id, "crear", "regla", regla_id, f"{patron} → {cat['nombre']}")
    return regla_id, True


def coincidencias(conn: sqlite3.Connection, regla_id: int, limite: int = 2000) -> dict:
    """Movimientos anteriores que la regla clasificaria de otra forma (vista previa de «Aplicar también a esos»)."""
    from . import gastos
    return gastos.coincidencias_de_regla(conn, regla_id, limite)


def reaplicar(conn: sqlite3.Connection, regla_id: int, ids: list[int], usuario_id: int | None = None) -> dict:
    """Pone la categoria de la regla a esos movimientos (los que la persona dejo marcados en la vista previa).
    Respeta los meses cerrados; queda un lote en la bitacora que se puede deshacer. Llamela en db.transaccion."""
    from . import gastos
    return gastos.reaplicar_regla(conn, regla_id, ids, usuario_id)
