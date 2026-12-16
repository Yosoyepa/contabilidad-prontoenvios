"""Puesta en marcha (F06): los siete pasos para dejar el programa listo. Solo la administradora la ve, en Inicio,
mientras falte algo; se oculta y se vuelve a abrir desde Ayuda (enlace /?puesta-en-marcha=1).

calcular(conn) -> {"oculta", "completa", "hechos", "total", "siguiente", "pasos": [paso, ...]}
    oculta     clave puesta_en_marcha_oculta («Ocultar» en Inicio)
    completa   los siete pasos hechos; siguiente = clave del primer paso que falta (None si no falta ninguno)
    paso       {clave, numero, titulo, detalle, hecho, deducido, marcado, enlace, texto_enlace}
               deducido  lo que dicen los datos (ver DEDUCCIONES)
               marcado   la administradora lo marco a mano distinto de lo deducido (clave puesta_en_marcha_marcas,
                         JSON {paso: true|false}); hecho = la marca si la hay, si no lo deducido
               El paso «pistola» no usa esa marca: su dato ES la clave pistola_probada (la escribe tambien la prueba
               de la pistola en Configuracion), y marcarlo a mano la cambia.

marcar(conn, clave, hecho, usuario_id) y ocultar(conn, oculta, usuario_id) guardan y dejan bitacora:
    puesta_en_marcha_paso      «Traer los libros de Excel: hecho (marcado a mano).» / «…: pendiente (…).»
    puesta_en_marcha_ocultar   «Ocultó la puesta en marcha de Inicio.»
    puesta_en_marcha_mostrar   «Volvió a mostrar la puesta en marcha en Inicio.»
Si no cambia nada, no escriben. Llamelas fuera de una transaccion abierta o dentro de db.transaccion (se integran).
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import date

from .. import claves_config, db
from ..util import con_punto, fecha_larga, marca_tiempo, pesos
from . import abonos, pendientes

log = logging.getLogger("contabilidad.inicio")

CLAVE_MARCAS = "puesta_en_marcha_marcas"

# clave, titulo, enlace, texto del boton mientras falta
PASOS: tuple[tuple[str, str, str, str], ...] = (
    ("negocio", "Completar los datos del negocio", "/configuracion/negocio", "Completar"),
    ("personas", "Crear las personas y decidir qué ve el cajero", "/configuracion/usuarios", "Personas"),
    ("importar", "Traer los libros de Excel", "/importar", "Importar"),
    ("cartera", "Depurar la cartera importada", "/cartera/depurar", "Depurar"),
    ("saldos", "Poner los saldos iniciales", "/cuentas?saldos=partida", "Poner saldos"),
    ("copia", "Guardar una copia fuera del computador", "/configuracion/copias", "Configurar"),
    ("pistola", "Probar la pistola y el escáner", "/configuracion/escaner", "Probar"),
)
CLAVES = tuple(p[0] for p in PASOS)
TITULOS = {p[0]: p[1] for p in PASOS}
TEXTO_HECHO = "Ver"

# Lo que el cajero no ve, para la frase del paso «personas»
_NO_VE = {"informes": "los informes", "bancos": "los saldos de bancos y Nequi",
          "movimientos": "los movimientos de otros días", "cartera": "la cartera completa"}
_LIBROS = {"caja_diaria": "caja diaria", "mensual": "libro mensual"}
_PENDIENTE = "m.es_credito = 1 AND m.anulado = 0 AND m.cobrado_en IS NULL"


def _texto(conn: sqlite3.Connection, clave: str) -> str:
    return (db.get_config(conn, clave) or "").strip()


def _fecha(texto: str | None) -> str:
    """«domingo 6 de diciembre»: con el año solo si no es el de hoy, como el resto de Inicio."""
    t = fecha_larga(texto) or (texto or "")
    anio = f" de {date.today().year}"
    return t[:-len(anio)] if t.endswith(anio) else t


def _enumerar(textos: list[str], maximo: int = 3) -> str:
    """Como pendientes.enumerar, sin «y 1 más»: si solo sobraria uno, se nombra («a, b, c y d»; «a, b, c y 2 más»)."""
    return pendientes.enumerar(textos, maximo + 1 if len(textos) == maximo + 1 else maximo)


def _ni(textos: list[str]) -> str:
    """«a», «a ni b», «a, b ni c»."""
    if len(textos) <= 1:
        return "".join(textos)
    return ", ".join(textos[:-1]) + " ni " + textos[-1]


# ---------------------------------------------------------------------------------------------------------------------
# Lo que dicen los datos: cada funcion da (hecho, detalle)
# ---------------------------------------------------------------------------------------------------------------------
def _negocio(conn) -> tuple[bool, str]:
    campos = (("nombre_negocio", "el nombre"), ("nit", "el NIT"), ("direccion", "la dirección"),
              ("telefono", "el teléfono"))
    faltan = [texto for clave, texto in campos if not _texto(conn, clave)]
    if faltan:
        verbo = "Falta" if len(faltan) == 1 else "Faltan"
        return False, f"{verbo} {pendientes.enumerar(faltan, 4)}: salen en los documentos impresos."
    return True, f"{_texto(conn, 'nombre_negocio')} · NIT {_texto(conn, 'nit')}"


def _personas(conn) -> tuple[bool, str]:
    cajeros = [r[0] for r in conn.execute(
        "SELECT nombre FROM usuarios WHERE activo = 1 AND rol != 'admin' ORDER BY nombre")]
    if not cajeros:
        return False, "Por ahora solo entra la administradora. Cree el usuario de quien atiende la caja."
    # El nombre puede traer su punto («Cajera N.»): con_punto no lo repite (QA1-administradora-15)
    quien = con_punto(("Cajero: " if len(cajeros) == 1 else "Cajeros: ") + _enumerar(cajeros))
    permisos = claves_config.leer_permisos(conn)
    ocultos = [_NO_VE[k] for k in claves_config.PERMISOS_CAJERO if not permisos.get(k, True)]
    return True, f"{quien} No ve {_ni(ocultos)}." if ocultos else f"{quien} Ve todo el programa."


def _importar(conn) -> tuple[bool, str]:
    filas = db.filas(conn, """SELECT plantilla, MAX(creado_en) AS ultima FROM importaciones
                              WHERE COALESCE(deshecha, 0) = 0 AND plantilla IN ('caja_diaria', 'mensual')
                              GROUP BY plantilla""")
    if not filas:
        return False, "Traiga la historia de los libros de Excel o empiece sin ella."
    nombres = [_LIBROS[f["plantilla"]] for f in sorted(filas, key=lambda f: f["plantilla"])]
    ultima = max(f["ultima"] or "" for f in filas)
    cuando = f"; la última importación, el {_fecha(ultima)}" if ultima else ""
    return True, f"Importados: {pendientes.enumerar(nombres)}{cuando}."


def _cartera(conn) -> tuple[bool, str]:
    depurada = _texto(conn, "cartera_depurada")
    if depurada:
        return True, f"Depurada el {_fecha(depurada)}."
    # Solo cuantos importados faltan por pagar: los que no tienen cliente (todos, no solo los importados) ya los dicen
    # Pendientes («Depurar la cartera importada») y «Créditos sin cliente», en la misma pantalla y con otra cifra
    fila = db.fila(conn, f"""SELECT COUNT(*) AS n, COALESCE(SUM({abonos.SALDO}), 0) AS valor
                             FROM movimientos m WHERE {_PENDIENTE} AND m.importacion_id IS NOT NULL""")
    if not fila or not fila["n"]:
        return True, "No hay créditos importados sin pagar."
    return False, (f"{pendientes.cantidad(fila['n'], 'crédito importado', 'créditos importados')} sin pagar por "
                   f"{pesos(fila['valor'])}.")


def _saldos(conn) -> tuple[bool, str]:
    cuentas = db.filas(conn, "SELECT nombre, fecha_saldo_inicial FROM cuentas WHERE activa = 1 ORDER BY orden, id")
    if not cuentas:
        return False, "No hay cuentas activas."
    faltan = [c["nombre"] for c in cuentas if not c["fecha_saldo_inicial"]]
    if faltan:
        return False, con_punto(f"Falta en {_enumerar(faltan)}")
    fechas = sorted({c["fecha_saldo_inicial"] for c in cuentas})
    if len(fechas) == 1:
        return True, f"Todas las cuentas parten del {_fecha(fechas[0])}."
    return True, f"Puestos en las {len(cuentas)} cuentas."


def _copia(conn) -> tuple[bool, str]:
    carpeta = claves_config.leer(conn, "carpeta_respaldo_externo").strip()
    ultima = claves_config.leer(conn, "respaldo_externo_ultimo").strip()
    if not carpeta:
        return False, "Elija una memoria USB o un disco externo para la segunda copia."
    if not ultima:
        return False, "La carpeta ya está elegida; falta guardar la primera copia allí."
    return True, con_punto(f"Última copia fuera del computador: {marca_tiempo(ultima)}")   # «… 8:18 p. m.», sin otro


def _pistola(conn) -> tuple[bool, str]:
    if claves_config.leer_si_no(conn, "pistola_probada"):
        return True, "La pistola ya leyó bien una guía de prueba."
    return False, "Pase una guía con la pistola para comprobar que el programa la lee bien."


DEDUCCIONES = {"negocio": _negocio, "personas": _personas, "importar": _importar, "cartera": _cartera,
               "saldos": _saldos, "copia": _copia, "pistola": _pistola}


# ---------------------------------------------------------------------------------------------------------------------
# Marcas a mano
# ---------------------------------------------------------------------------------------------------------------------
def _marcas(conn: sqlite3.Connection) -> dict[str, bool]:
    """{paso: bool} guardado; lo que no sirve (JSON dañado, pasos desconocidos, valores que no son si/no) se ignora."""
    texto = _texto(conn, CLAVE_MARCAS)
    if not texto:
        return {}
    try:
        datos = json.loads(texto)
    except ValueError:
        log.warning("Puesta en marcha: las marcas guardadas no se pueden leer (%r); se ignoran.", texto[:80])
        return {}
    if not isinstance(datos, dict):
        return {}
    return {k: v for k, v in datos.items() if k in CLAVES and k != "pistola" and isinstance(v, bool)}


def _paso(conn: sqlite3.Connection, numero: int, clave: str, marcas: dict[str, bool]) -> dict:
    _, titulo, enlace, texto_enlace = PASOS[numero - 1]
    deducido, detalle = DEDUCCIONES[clave](conn)
    marca = marcas.get(clave)
    hecho = deducido if marca is None else marca
    if marca is not None:
        if clave == "importar" and marca:
            detalle = "Se empezó sin la historia de los libros de Excel."
        elif marca:
            detalle = "Marcado como hecho a mano. " + detalle
        else:
            detalle = "Marcado como pendiente a mano. " + detalle
    return {"clave": clave, "numero": numero, "titulo": titulo, "detalle": detalle, "hecho": bool(hecho),
            "deducido": bool(deducido), "marcado": marca is not None, "enlace": enlace,
            "texto_enlace": TEXTO_HECHO if hecho else texto_enlace}


def calcular(conn: sqlite3.Connection) -> dict:
    marcas = _marcas(conn)
    pasos = [_paso(conn, i, clave, marcas) for i, clave in enumerate(CLAVES, start=1)]
    hechos = sum(1 for p in pasos if p["hecho"])
    return {
        "oculta": claves_config.leer_si_no(conn, "puesta_en_marcha_oculta"),
        "completa": hechos == len(pasos),
        "hechos": hechos,
        "total": len(pasos),
        "siguiente": next((p["clave"] for p in pasos if not p["hecho"]), None),
        "pasos": pasos,
    }


def marcar(conn: sqlite3.Connection, clave: str, hecho: bool, usuario_id: int | None) -> dict:
    """Marca a mano un paso. Si queda igual a lo que dicen los datos, la marca se quita. KeyError si no existe."""
    if clave not in CLAVES:
        raise KeyError(clave)
    hecho = bool(hecho)
    with db.transaccion(conn):
        if clave == "pistola":
            antes = claves_config.leer_si_no(conn, "pistola_probada")
            cambio = antes != hecho
            if cambio:
                db.set_config(conn, "pistola_probada", claves_config.normalizar("pistola_probada", hecho))
        else:
            marcas = _marcas(conn)
            antes = marcas.get(clave)
            deducido = DEDUCCIONES[clave](conn)[0]
            if hecho == deducido:
                marcas.pop(clave, None)
            else:
                marcas[clave] = hecho
            cambio = marcas.get(clave) != antes
            if cambio:
                db.set_config(conn, CLAVE_MARCAS, json.dumps(marcas, sort_keys=True) if marcas else "")
        if cambio:
            estado = "hecho" if hecho else "pendiente"
            db.bitacora(conn, usuario_id, "puesta_en_marcha_paso", "puesta_en_marcha", None,
                        f"{TITULOS[clave]}: {estado} (marcado a mano).")
    return calcular(conn)


def ocultar(conn: sqlite3.Connection, oculta: bool, usuario_id: int | None) -> dict:
    oculta = bool(oculta)
    with db.transaccion(conn):
        if claves_config.leer_si_no(conn, "puesta_en_marcha_oculta") != oculta:
            db.set_config(conn, "puesta_en_marcha_oculta", claves_config.normalizar("puesta_en_marcha_oculta", oculta))
            if oculta:
                db.bitacora(conn, usuario_id, "puesta_en_marcha_ocultar", "puesta_en_marcha", None,
                            "Ocultó la puesta en marcha de Inicio.")
            else:
                db.bitacora(conn, usuario_id, "puesta_en_marcha_mostrar", "puesta_en_marcha", None,
                            "Volvió a mostrar la puesta en marcha en Inicio.")
    return calcular(conn)
