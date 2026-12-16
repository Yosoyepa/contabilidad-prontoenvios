"""Claves nuevas de la tabla config (base v2): valor por defecto y para que sirve cada una.

Estas claves NO se escriben en la base al crearla ni al actualizarla. Mientras nadie las cambie, el programa usa el
valor por defecto de esta lista. Asi, si un valor por defecto cambia en una version futura, cambia tambien para
quien nunca lo toco.

Uso:
- Leer (servicios, rutas, revisiones de Pendientes): leer(conn, clave) da el texto (lo guardado o el valor por
  defecto); leer_entero, leer_si_no y leer_permisos lo dan ya convertido. valores(conn) da {clave: texto} de todas las
  editables (GET /api/config).
- Guardar desde Configuracion: PUT /api/config (app/web/admin.py) acepta las claves de NOMBRES_EDITABLES ademas de
  las de siempre (admin.CLAVES_CONFIG) y guarda db.set_config(conn, clave, normalizar(clave, valor)). normalizar lanza
  ErrorValidacion (respuesta 400) con un mensaje para la persona.
- Las claves con editable=False las escribe el programa o una ruta propia que las valida, nunca PUT /api/config.
- Una clave nueva se agrega SOLO aqui, en CLAVES_CONFIG_NUEVAS (no en migraciones ni en seed.py).
- `etiqueta` es el nombre corto para la persona (formulario y mensajes); `para_que`, la explicacion de una linea.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass

from .util import ErrorValidacion, a_pesos, limpiar_texto, normalizar_fecha

# Casillas de «Lo que puede ver el cajero» (F15). Por defecto todo visible: el programa queda como hoy hasta que la
# propietaria decida otra cosa.
PERMISOS_CAJERO = {
    "informes": "Informes y utilidad",
    "bancos": "Bancos y Nequi",
    "movimientos": "Movimientos de otros días",
    "cartera": "Cartera completa",
}

TEXTO_RECORDATORIO = ("Buen día. Le escribimos de {negocio}. A la fecha tiene {n_guias} guías pendientes por {valor}; "
                      "la más antigua es del {fecha_mas_antigua}.")

TIPOS = ("texto", "correo", "carpeta", "entero", "si_no", "fecha", "fecha_hora", "permisos")


@dataclass(frozen=True)
class ClaveConfig:
    clave: str
    defecto: str             # siempre texto, tal como quedaria guardado
    tipo: str                # uno de TIPOS
    etiqueta: str            # nombre corto para la persona
    para_que: str            # una linea: para que sirve
    propuesta: str           # propuesta(s) de funciones.md que la usan
    editable: bool = True    # True: se guarda desde Configuracion (PUT /api/config)
    minimo: int = 0          # solo tipo entero
    maximo: int = 0          # solo tipo entero
    largo: int = 200         # largo maximo de los textos


_DIAS = 3650
_PESOS = 1_000_000_000

CLAVES_CONFIG_NUEVAS: tuple[ClaveConfig, ...] = (
    # F12. Datos del negocio en los documentos impresos
    ClaveConfig("direccion", "", "texto", "Dirección",
                "Dirección del negocio en el encabezado de los documentos impresos.", "F12"),
    ClaveConfig("telefono", "", "texto", "Teléfono",
                "Teléfono del negocio en los documentos impresos.", "F12", largo=40),
    ClaveConfig("correo", "", "correo", "Correo",
                "Correo del negocio en los documentos impresos.", "F12", largo=120),
    ClaveConfig("responsable", "", "texto", "Responsable",
                "Nombre de la persona responsable que firma los documentos.", "F12"),
    ClaveConfig("pie_documentos", "", "texto", "Pie de los documentos",
                "Texto corto al pie de los documentos impresos.", "F12", largo=300),
    # F02. Segunda copia fuera del computador
    ClaveConfig("carpeta_respaldo_externo", "", "carpeta", "Carpeta de la segunda copia",
                "Carpeta de la segunda copia (memoria USB, disco externo o carpeta sincronizada); vacío = sin segunda "
                "copia. Se cambia con su propia ruta, que comprueba que se pueda escribir allí.", "F02",
                editable=False, largo=500),
    ClaveConfig("respaldo_externo_ultimo", "", "fecha_hora", "Última segunda copia",
                "Fecha y hora (AAAA-MM-DD HH:MM:SS) de la última copia guardada en la carpeta externa; la escribe el "
                "programa.", "F02", editable=False),
    ClaveConfig("aviso_respaldo_dias", "7", "entero", "Días sin segunda copia antes de avisar",
                "Días sin copia fuera del computador antes de avisar en Pendientes; 0 = no avisar.", "F02 F03",
                maximo=_DIAS),
    # F03. Pendientes
    ClaveConfig("fecha_inicio_uso", "", "fecha", "Fecha de inicio de uso",
                "Día desde el que se usa el programa: las revisiones de la operación diaria en Pendientes miran desde "
                "ahí. Vacío = desde el primer movimiento registrado en el programa (no importado).", "F03"),
    ClaveConfig("aviso_soporte_desde", "100000", "entero", "Avisar gastos sin soporte desde",
                "Valor desde el cual un gasto sin soporte aparece en Pendientes; 0 = no avisar.", "F03", maximo=_PESOS),
    ClaveConfig("cartera_plazo_dias", "30", "entero", "Días para considerar vencido un crédito",
                "Días después de los cuales un crédito se considera vencido (Pendientes y Cartera).", "F03 F04",
                minimo=1, maximo=_DIAS),
    ClaveConfig("aviso_diferencia_caja", "5000", "entero", "Avisar diferencias de caja desde",
                "Sobrante o faltante del cuadre desde el cual se avisa en Pendientes; 0 = avisar cualquier diferencia.",
                "F03", maximo=_PESOS),
    # F04. Cartera
    ClaveConfig("texto_recordatorio", TEXTO_RECORDATORIO, "texto", "Texto del recordatorio de pago",
                "Texto base del recordatorio de pago para copiar en WhatsApp. Marcas que se reemplazan: {negocio}, "
                "{cliente}, {n_guias}, {valor}, {fecha_mas_antigua}. Vacío = texto de fábrica.", "F04", largo=1000),
    # F06. Puesta en marcha
    ClaveConfig("puesta_en_marcha_oculta", "no", "si_no", "Ocultar la puesta en marcha",
                "si = no mostrar el bloque «Puesta en marcha» en Inicio (se vuelve a abrir desde Ayuda).", "F06"),
    ClaveConfig("pistola_probada", "no", "si_no", "Pistola y escáner probados",
                "si = ya se probaron la pistola y el escáner (paso de la puesta en marcha).", "F06"),
    # F11. Verificacion de saldos (aviso opcional)
    ClaveConfig("aviso_verificacion_dias", "15", "entero", "Días sin verificar saldos antes de avisar",
                "Días sin verificar el saldo de Nequi o del banco antes de avisar en Pendientes; 0 = no avisar.", "F11",
                maximo=_DIAS),
    # F15. Lo que ve el cajero
    ClaveConfig("permisos_cajero", json.dumps({k: True for k in PERMISOS_CAJERO}), "permisos",
                "Lo que puede ver el cajero",
                "Qué puede ver el cajero: JSON con las casillas " + ", ".join(PERMISOS_CAJERO) + " (true = puede). "
                "Por defecto todo, como hoy.", "F15"),
    # F16. Avisos de digitacion en la caja
    ClaveConfig("aviso_venta_desde", "200000", "entero", "Confirmar ventas desde",
                "Pedir confirmación cuando una venta pase de este valor; 0 = no pedir.", "F16", maximo=_PESOS),
    ClaveConfig("aviso_gasto_desde", "500000", "entero", "Confirmar gastos desde",
                "Pedir confirmación cuando un gasto pase de este valor; 0 = no pedir.", "F16", maximo=_PESOS),
    # F19. Comprobante de egreso
    ClaveConfig("comprobante_automatico", "si", "si_no", "Número de comprobante automático",
                "si = el campo Comprobante del gasto propone el número siguiente.", "F19"),
    # F06. Puesta en marcha: pasos marcados a mano en Inicio (JSON {paso: true|false}); la escribe su propia ruta
    ClaveConfig("puesta_en_marcha_marcas", "", "texto", "Pasos de la puesta en marcha marcados a mano",
                "Pasos que la administradora marcó a mano como hechos o pendientes, distinto de lo que dicen los "
                "datos (JSON {paso: true|false}); lo escribe Inicio.", "F06", editable=False, largo=500),
    # F01. Depurar la cartera importada: fecha (AAAA-MM-DD) en que la administradora terminó de depurarla; la escribe
    # POST /api/cartera/depurar/terminar. Con fecha, la puesta en marcha da el paso por hecho y Pendientes deja de avisar.
    ClaveConfig("cartera_depurada", "", "fecha", "Cartera depurada",
                "Fecha en que se terminó de depurar la cartera importada; la escribe Cartera al terminar.", "F01",
                editable=False),
)

POR_CLAVE: dict[str, ClaveConfig] = {c.clave: c for c in CLAVES_CONFIG_NUEVAS}
DEFECTOS: dict[str, str] = {c.clave: c.defecto for c in CLAVES_CONFIG_NUEVAS}
NOMBRES_EDITABLES: tuple[str, ...] = tuple(c.clave for c in CLAVES_CONFIG_NUEVAS if c.editable)

_CORREO = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_FECHA_HORA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")
_SI = {"si", "sí", "s", "1", "true"}
_NO = {"no", "n", "0", "false", ""}
# Tipos en los que un texto vacio guardado significa "use el valor por defecto"
_VACIO_ES_DEFECTO = {"entero", "si_no", "permisos"}


def _definicion(clave: str) -> ClaveConfig:
    try:
        return POR_CLAVE[clave]
    except KeyError:
        raise KeyError(f"La clave {clave!r} no está en CLAVES_CONFIG_NUEVAS.") from None


def _miles(numero: int) -> str:
    return f"{numero:,}".replace(",", ".")


def _permisos(valor, estricto: bool = True) -> dict[str, bool]:
    """{casilla: bool} con todas las casillas. estricto: casillas desconocidas o valores que no son si/no -> error."""
    mensaje = "Los permisos del cajero no tienen el formato esperado."
    if isinstance(valor, str):
        try:
            valor = json.loads(valor or "{}")
        except ValueError:
            raise ErrorValidacion(mensaje) from None
    if not isinstance(valor, dict):
        raise ErrorValidacion(mensaje)
    if estricto:
        desconocidas = [k for k in valor if k not in PERMISOS_CAJERO]
        if desconocidas:
            raise ErrorValidacion(f"Casilla de permisos del cajero desconocida: {desconocidas[0]}.")
    salida = {}
    for k in PERMISOS_CAJERO:
        v = valor.get(k, True)                  # casilla que falta = como hoy (visible)
        if not isinstance(v, bool):
            if estricto:
                raise ErrorValidacion(mensaje)
            v = True
        salida[k] = v
    return salida


def normalizar(clave: str, valor) -> str:
    """Texto listo para db.set_config(conn, clave, ...), o ErrorValidacion con un mensaje para la persona."""
    c = _definicion(clave)
    if c.tipo == "permisos":
        return json.dumps(_permisos(valor))
    if c.tipo == "si_no":
        if isinstance(valor, bool):
            return "si" if valor else "no"
        texto = str(valor if valor is not None else "").strip().lower()
        if texto in _SI:
            return "si"
        if texto in _NO:
            return "no"
        raise ErrorValidacion(f"En «{c.etiqueta}» elija sí o no.")
    if c.tipo == "entero":
        numero = a_pesos(valor)
        if numero is None:
            raise ErrorValidacion(f"En «{c.etiqueta}» escriba un número.")
        if not c.minimo <= numero <= c.maximo:
            raise ErrorValidacion(f"En «{c.etiqueta}» escriba un número entre {_miles(c.minimo)} y "
                                  f"{_miles(c.maximo)}.")
        return str(numero)
    texto = limpiar_texto(valor) or ""
    if c.tipo == "carpeta":
        texto = texto.strip('"').strip()
    if len(texto) > c.largo:
        raise ErrorValidacion(f"El texto de «{c.etiqueta}» es muy largo (máximo {_miles(c.largo)} caracteres).")
    if not texto:
        return ""
    if c.tipo == "correo" and not _CORREO.fullmatch(texto):
        raise ErrorValidacion("Escriba un correo válido, por ejemplo nombre@dominio.com.")
    if c.tipo == "fecha":           # sin la fecha cruda (AAAA-MM-DD) ni comillas rectas en el mensaje (PE-26)
        return normalizar_fecha(texto, c.etiqueta.lower(), mostrar_valor=False)
    if c.tipo == "fecha_hora" and not _FECHA_HORA.fullmatch(texto):
        raise ErrorValidacion(f"«{c.etiqueta}» debe tener la forma AAAA-MM-DD HH:MM:SS.")
    return texto


def leer(conn: sqlite3.Connection, clave: str) -> str:
    """Texto guardado o, si no hay nada guardado, el valor por defecto.

    En los tipos entero, si_no y permisos (y en el texto del recordatorio) un texto vacio tambien da el valor por
    defecto. Devuelve el texto tal como esta: para usarlo convertido use leer_entero, leer_si_no o leer_permisos.
    """
    c = _definicion(clave)
    fila = conn.execute("SELECT valor FROM config WHERE clave = ?", (clave,)).fetchone()
    valor = fila[0] if fila else None
    if valor is None:
        return c.defecto
    valor = valor if isinstance(valor, str) else str(valor)
    if not valor.strip() and (c.tipo in _VACIO_ES_DEFECTO or clave == "texto_recordatorio"):
        return c.defecto
    return valor


def valores(conn: sqlite3.Connection, solo_editables: bool = True) -> dict[str, str]:
    """{clave: texto} de las claves nuevas (lo guardado o el valor por defecto), para GET /api/config."""
    return {c.clave: leer(conn, c.clave) for c in CLAVES_CONFIG_NUEVAS if c.editable or not solo_editables}


def leer_entero(conn: sqlite3.Connection, clave: str) -> int:
    """Valor entero de una clave de tipo entero; si lo guardado no sirve, el valor por defecto."""
    c = _definicion(clave)
    if c.tipo != "entero":
        raise KeyError(f"La clave {clave!r} no es de tipo entero.")
    try:
        return int(normalizar(clave, leer(conn, clave)))
    except ErrorValidacion:
        return int(c.defecto)


def leer_si_no(conn: sqlite3.Connection, clave: str) -> bool:
    """True si la clave (de tipo si_no) vale «si»; si lo guardado no sirve, el valor por defecto."""
    c = _definicion(clave)
    if c.tipo != "si_no":
        raise KeyError(f"La clave {clave!r} no es de tipo si_no.")
    try:
        return normalizar(clave, leer(conn, clave)) == "si"
    except ErrorValidacion:
        return c.defecto == "si"


def leer_permisos(conn: sqlite3.Connection) -> dict[str, bool]:
    """Permisos del cajero (F15): {"informes": bool, "bancos": bool, "movimientos": bool, "cartera": bool}.

    Si lo guardado esta danado, todo visible (como hoy). Casillas desconocidas se ignoran.
    """
    try:
        return _permisos(leer(conn, "permisos_cajero"), estricto=False)
    except ErrorValidacion:
        return _permisos(DEFECTOS["permisos_cajero"])
