"""Configuracion: una pagina por seccion (/configuracion/{seccion}), datos del negocio y avisos, categorias y palabras
clave, usuarios y lo que ve el cajero, escaner y pistola, y gastos fijos (F10).

(Importar esta en importar.py; copias de seguridad en copias.py; historial en historial.py; ayuda en ayuda.py; crear y
editar cuentas en cuentas.py. Las secciones Copias e Historial de esta pantalla son plantillas de esa otra area.)

- Pagina: GET /configuracion (Negocio; el cajero, Mi contrasena) y GET /configuracion/{seccion}. El cajero solo ve
  «Mi contrasena» (CF6): cualquier otra seccion lo lleva alli. Los datos de la seccion van en la pagina
  (<script type="application/json" id="datos-config">) y la pantalla los recarga con la API despues de guardar.
- Configuracion: PUT /api/config guarda las claves de siempre (CLAVES_CONFIG) y las nuevas de app/claves_config.py
  (NOMBRES_EDITABLES), cada una validada; la bitacora dice que cambio («Nombre del negocio: «A» → «B»»). Un cajero no
  ve rutas de este PC (API-19).
- Categorias: las del sistema (CATEGORIAS_DEL_SISTEMA) se renombran pero no se desactivan (SER-14). Una palabra clave
  no puede llevar a dos categorias del mismo tipo.
- Usuarios: cambiar la contrasena o desactivar a alguien cierra sus sesiones abiertas (API-08).
- Escaner (API-13, API-14): solo fotos y PDF que esten directamente en la carpeta configurada; el escaneo directo solo
  desde este computador; un escaneo a la vez.
- Gastos fijos (F10): /api/gastos-fijos (logica en services/gastos_fijos.py). GET /api/gastos-fijos/mes es el
  contrato del area Informes (quien puede ver los informes).

Bitacora (accion / entidad): configurar / config; crear, editar / categoria; crear, borrar / regla; crear, editar /
usuario; crear, editar, borrar / gasto_fijo; enlazar_gasto_fijo, soltar_gasto_fijo / movimiento.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from .. import claves_config, db
from ..config import Settings
from ..services import adjuntos as adj_srv
from ..services import auth, categorizar, escaner, gastos_fijos
from ..services import cuentas as cuentas_srv
from ..services.caja import cuenta_caja
from ..util import ErrorValidacion, hoy_local, limpiar_texto, texto_busqueda
from . import comun, deps
from .adjuntos import adjunto_json, guardar_soportes, respuesta_archivo
from .deps import (Rechazo, carpeta_para, fecha_valida, get_conn, requiere_admin, requiere_permiso, settings,
                   usuario_actual)

router = APIRouter(dependencies=[Depends(usuario_actual)])


# ---------------------------------------------------------------- secciones de la pantalla
# clave (en la URL), titulo, grupo de la navegacion, plantilla, quien la ve
SECCIONES: tuple[dict, ...] = (
    {"clave": "negocio", "titulo": "Datos del negocio", "grupo": "El negocio", "plantilla": "config/_negocio.html"},
    {"clave": "avisos", "titulo": "Avisos y plazos", "grupo": "El negocio", "plantilla": "config/_avisos.html"},
    {"clave": "cuentas", "titulo": "Cuentas", "grupo": "El negocio", "plantilla": "config/_cuentas.html"},
    {"clave": "categorias", "titulo": "Categorías", "grupo": "El negocio", "plantilla": "config/_categorias.html"},
    {"clave": "gastos-fijos", "titulo": "Gastos fijos", "grupo": "El negocio",
     "plantilla": "config/_gastos_fijos.html"},
    {"clave": "usuarios", "titulo": "Usuarios y permisos", "grupo": "Personas", "plantilla": "config/_usuarios.html"},
    {"clave": "mi-clave", "titulo": "Mi contraseña", "grupo": "Personas", "plantilla": "config/_mi_clave.html",
     "todos": True},
    {"clave": "escaner", "titulo": "Escáner, pistola y conteo", "grupo": "Equipo y datos",
     "plantilla": "config/_escaner.html"},
    {"clave": "copias", "titulo": "Copias de seguridad", "grupo": "Equipo y datos", "plantilla": "config/_copias.html",
     "js": "js/config_copias.js"},
    {"clave": "historial", "titulo": "Historial de cambios", "grupo": "Equipo y datos",
     "plantilla": "config/_historial.html", "js": "js/config_historial.js"},
)
POR_SECCION = {s["clave"]: s for s in SECCIONES}
GRUPOS = ("El negocio", "Personas", "Equipo y datos")


def _grupos(usuario: dict, actual: str) -> list[dict]:
    if usuario.get("rol") != "admin":
        return []           # el cajero solo tiene «Mi contrasena»: no hay a donde mas ir
    return [{"grupo": g, "items": [{"clave": s["clave"], "titulo": s["titulo"], "url": f"/configuracion/{s['clave']}",
                                    "actual": s["clave"] == actual} for s in SECCIONES if s["grupo"] == g]}
            for g in GRUPOS]


def _cuentas(conn: sqlite3.Connection) -> list[dict]:
    """Las cuentas con su saldo de hoy y cual es la de la caja (no se desactiva ni deja de ser de efectivo).
    sin_partida: la cuenta no tiene saldo inicial, asi que el programa no conoce su saldo (la misma regla de Bancos y
    Nequi, cuentas_srv.saldos()); la pantalla muestra «Sin saldo inicial» y «—», no la suma de toda la historia
    (QA1-administradora-05)."""
    caja = cuenta_caja(conn)
    cuentas = db.filas(conn, "SELECT * FROM cuentas ORDER BY activa DESC, orden, id")
    for c in cuentas:
        c["es_caja"] = bool(caja and caja["id"] == c["id"])
        c["saldo"] = cuentas_srv.saldo(conn, c["id"])
        c["sin_partida"] = cuentas_srv._partida(c) is None
    return cuentas


def _mes_pedido(texto: str | None, hoy: str) -> tuple[int, int]:
    """?mes=AAAA-MM de la dirección (el enlace de Pendientes); si no sirve, el mes de hoy (una página no da error)."""
    m = re.fullmatch(r"(20[0-9]{2})-(0[1-9]|1[0-2])", (texto or "").strip())
    return (int(m.group(1)), int(m.group(2))) if m else (int(hoy[:4]), int(hoy[5:7]))


def _datos_de(seccion: str, conn: sqlite3.Connection, usuario: dict, request: Request, s: Settings) -> dict:
    """Lo que la seccion necesita al abrir (lo mismo que dan sus rutas de la API)."""
    if seccion in ("negocio", "avisos"):
        return {"config": _ver_config(conn, usuario), "avisos": AVISOS, "marcas": MARCAS_RECORDATORIO,
                "defecto_recordatorio": claves_config.TEXTO_RECORDATORIO}
    if seccion == "cuentas":
        return {"cuentas": _cuentas(conn), "teclas": list(cuentas_srv.TECLAS),
                "tecla_credito": cuentas_srv.TECLA_CREDITO}
    if seccion == "categorias":
        return {"categorias": _categorias(conn), "sistema": CATEGORIAS_DEL_SISTEMA}
    if seccion == "gastos-fijos":
        hoy = hoy_local()
        anio, mes = _mes_pedido(request.query_params.get("mes"), hoy)
        return {"hoy": hoy, "anio": anio, "mes": mes,
                "gastos": gastos_fijos.listar(conn, anio, mes), "sugerencias": gastos_fijos.sugerencias(conn),
                "categorias": db.filas(conn, "SELECT id, nombre FROM categorias WHERE tipo = 'egreso' AND activa = 1 "
                                             "AND COALESCE(clave, '') <> 'propietaria' ORDER BY nombre"),
                "cuentas": db.filas(conn, "SELECT id, nombre FROM cuentas WHERE activa = 1 ORDER BY orden, id")}
    if seccion == "usuarios":
        return {"usuarios": _usuarios(conn), "permisos": claves_config.leer_permisos(conn),
                "casillas": claves_config.PERMISOS_CAJERO, "yo": usuario["id"], "minimos": auth.MINIMO_CLAVE}
    if seccion == "mi-clave":
        # en otro equipo (una caja) la nota no ofrece «¿Olvidó su contraseña?»: restablecerla solo sirve aquí
        return {"minimo": auth.MINIMO_CLAVE.get(usuario.get("rol"), 8),
                "este_computador": deps.desde_este_computador(request)}
    if seccion == "escaner":
        red = escaner.acceso_en_red(s.host, request.url.port or s.puerto)
        # Lo que se escribe en el navegador del otro equipo: «192.168.1.20:8765», sin «http://» ni la barra final
        red["para_escribir"] = [d.split("://", 1)[-1].rstrip("/") for d in red["direcciones"]]
        return {"config": _ver_config(conn, usuario), "comunes": DENOMINACIONES_COMUNES, "red": red}
    return {}


def _pagina(request: Request, seccion: str | None, conn: sqlite3.Connection, usuario: dict, s: Settings):
    es_admin = usuario.get("rol") == "admin"
    if seccion is None:
        seccion = "negocio" if es_admin else "mi-clave"
    info = POR_SECCION.get(seccion)
    if info is None:
        raise HTTPException(status_code=404, detail="Esa parte de la configuración no existe.")
    if not es_admin and not info.get("todos"):
        return RedirectResponse("/configuracion/mi-clave", status_code=303)
    js = info.get("js")
    return comun.render(
        request, "configuracion.html", "configuracion", comun.titulo_de("configuracion"),
        seccion=seccion, seccion_info=info, grupos=_grupos(usuario, seccion),
        plantilla_seccion=info["plantilla"], js_seccion=comun.estatico(js) if js else None,
        datos=_datos_de(seccion, conn, usuario, request, s),
        avisos=AVISOS, denominaciones_comunes=DENOMINACIONES_COMUNES, marcas_recordatorio=MARCAS_RECORDATORIO,
        categorias_sistema=CATEGORIAS_DEL_SISTEMA)


@router.get("/configuracion", response_class=HTMLResponse)
def pagina_configuracion(request: Request, conn: sqlite3.Connection = Depends(get_conn),
                         usuario: dict = Depends(usuario_actual), s: Settings = Depends(settings)):
    return _pagina(request, None, conn, usuario, s)      # el cajero entra a cambiar su contrasena


@router.get("/configuracion/{seccion}", response_class=HTMLResponse)
def pagina_seccion(seccion: str, request: Request, conn: sqlite3.Connection = Depends(get_conn),
                   usuario: dict = Depends(usuario_actual), s: Settings = Depends(settings)):
    return _pagina(request, seccion, conn, usuario, s)


# ---------------------------------------------------------------- configuracion
CLAVES_CONFIG = ("nombre_negocio", "descripcion_negocio", "nit", "ciudad", "carpeta_escaneos",
                 "denominaciones", "respaldo_automatico")
ETIQUETAS_CLASICAS = {"nombre_negocio": "Nombre del negocio", "descripcion_negocio": "Descripción", "nit": "NIT",
                      "ciudad": "Ciudad", "carpeta_escaneos": "Carpeta de escaneos",
                      "denominaciones": "Billetes y monedas del conteo",
                      "respaldo_automatico": "Copia automática diaria"}
MARCAS_RECORDATORIO = ("negocio", "cliente", "n_guias", "valor", "fecha_mas_antigua")

# Avisos y plazos: clave de claves_config, como se escribe (pesos, dias, fecha, si_no, texto) y para que sirve
AVISOS: tuple[dict, ...] = (
    {"clave": "fecha_inicio_uso", "forma": "fecha", "grupo": "Pendientes",
     "ayuda": "Pendientes revisa la operación desde este día; la historia importada de antes no se revisa. Sin fecha, "
              "desde el primer registro hecho en el programa."},
    {"clave": "aviso_soporte_desde", "forma": "pesos", "grupo": "Pendientes",
     "ayuda": "Un gasto desde este valor sin foto o PDF del recibo aparece en Pendientes. 0 = no avisar."},
    {"clave": "aviso_diferencia_caja", "forma": "pesos", "grupo": "Pendientes",
     "ayuda": "Un sobrante o faltante del cuadre desde este valor aparece en Pendientes. 0 = avisar cualquier "
              "diferencia."},
    {"clave": "cartera_plazo_dias", "forma": "dias", "grupo": "Pendientes",
     "ayuda": "Un crédito sin pagar después de estos días se ve como vencido en Cartera y en Pendientes."},
    {"clave": "aviso_respaldo_dias", "forma": "dias", "grupo": "Pendientes",
     "ayuda": "Si pasan estos días sin copia fuera de este computador, se avisa. 0 = no avisar."},
    {"clave": "aviso_verificacion_dias", "forma": "dias", "grupo": "Pendientes",
     "ayuda": "Si pasan estos días sin comparar el saldo de Nequi o del banco, se avisa. 0 = no avisar."},
    {"clave": "aviso_venta_desde", "forma": "pesos", "grupo": "Caja",
     "ayuda": "En la caja, una venta desde este valor pide confirmar antes de guardar. 0 = no pedir."},
    {"clave": "aviso_gasto_desde", "forma": "pesos", "grupo": "Caja",
     "ayuda": "En la caja, un gasto desde este valor pide confirmar antes de guardar. 0 = no pedir."},
    {"clave": "comprobante_automatico", "forma": "si_no", "grupo": "Caja",
     "ayuda": "Al registrar un gasto, el campo Comprobante propone el número siguiente."},
    {"clave": "texto_recordatorio", "forma": "texto", "grupo": "Cartera",
     "ayuda": "Lo que se copia para WhatsApp al recordar un pago. Las marcas entre llaves se cambian por los datos."},
)
for _a in AVISOS:
    _a["etiqueta"] = claves_config.POR_CLAVE[_a["clave"]].etiqueta

# Billetes y monedas de Colombia para las casillas del conteo (CF10)
DENOMINACIONES_COMUNES = {"billetes": [100000, 50000, 20000, 10000, 5000, 2000],
                          "monedas": [1000, 500, 200, 100, 50]}


def _ver_config(conn: sqlite3.Connection, usuario: dict) -> dict:
    datos = {c: db.get_config(conn, c, "") for c in CLAVES_CONFIG}
    datos.update(claves_config.valores(conn))
    if usuario["rol"] == "admin":
        datos["carpetas_sugeridas"] = escaner.carpetas_sugeridas()
    else:   # API-19: el cajero no ve rutas de este PC
        datos["carpeta_escaneos"] = ""
        datos["carpetas_sugeridas"] = []
    return datos


def _valor_clasico(clave: str, valor) -> str:
    """Valida y deja listo para guardar el valor de una de las CLAVES_CONFIG."""
    if clave == "denominaciones":
        try:
            lista = valor if isinstance(valor, list) else json.loads(valor or "[]")
            numeros = sorted({int(x) for x in lista}, reverse=True)
        except (ValueError, TypeError, OverflowError):     # OverflowError: 1e400 llega como infinito
            raise ErrorValidacion("Las denominaciones deben ser números.") from None
        if not numeros:
            raise ErrorValidacion("Marque al menos un billete o una moneda para el conteo de la caja.")
        if any(n <= 0 or n > 1_000_000 for n in numeros):
            raise ErrorValidacion("Escriba las denominaciones como números mayores que cero, "
                                  "por ejemplo 50000 20000 10000.")
        return json.dumps(numeros)
    if clave == "respaldo_automatico":
        texto = {True: "si", False: "no"}.get(valor) if isinstance(valor, bool) else str(valor or "").strip().lower()
        if texto in ("si", "sí", "no"):
            return "no" if texto == "no" else "si"
        raise ErrorValidacion("En «copia automática» elija sí o no.")
    texto = limpiar_texto(valor) or ""
    if clave == "nombre_negocio":
        if not texto:
            raise ErrorValidacion("Escriba el nombre del negocio.")
        if len(texto) > 120:
            raise ErrorValidacion("El nombre del negocio es muy largo (máximo 120 caracteres).")
        return texto
    if clave == "carpeta_escaneos":
        texto = texto.strip('"').strip()
        if texto and not Path(texto).is_dir():
            raise ErrorValidacion("La carpeta de escaneos no existe en este computador. Revise la ruta.")
        return texto
    if len(texto) > 200:
        raise ErrorValidacion("El texto es muy largo (máximo 200 caracteres).")
    return texto


def _revisar_marcas(texto: str) -> None:
    desconocidas = [m for m in re.findall(r"\{([^{}]*)\}", texto or "") if m not in MARCAS_RECORDATORIO]
    if desconocidas:
        validas = ", ".join("{" + m + "}" for m in MARCAS_RECORDATORIO[:-1]) + " o {" + MARCAS_RECORDATORIO[-1] + "}"
        raise ErrorValidacion(f"El texto del recordatorio tiene una marca que el programa no conoce: "
                              f"{{{desconocidas[0]}}}. Use {validas}.")


def _corto(texto: str, largo: int = 60) -> str:
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= largo else texto[:largo - 1] + "…"


def _antes(conn: sqlite3.Connection, clave: str) -> str:
    if clave in CLAVES_CONFIG:
        return db.get_config(conn, clave, "") or ""
    return claves_config.leer(conn, clave)


def _cambio(clave: str, antes: str, despues: str) -> str | None:
    """Una linea de la bitacora para una clave que cambio, o None si quedo igual."""
    if clave == "permisos_cajero":
        viejo, nuevo = _permisos_de_texto(antes), _permisos_de_texto(despues)
        cambios = [f"{claves_config.PERMISOS_CAJERO[k]}: {'sí' if nuevo[k] else 'no'}"
                   for k in claves_config.PERMISOS_CAJERO if viejo.get(k) != nuevo.get(k)]
        return "Lo que puede ver el cajero: " + "; ".join(cambios) if cambios else None
    if antes == despues:
        return None
    if clave == "denominaciones":
        uno = " ".join(str(n) for n in json.loads(antes or "[]")) if antes.startswith("[") else antes
        dos = " ".join(str(n) for n in json.loads(despues))
        return f"Billetes y monedas del conteo: {_corto(uno, 80)} → {_corto(dos, 80)}"
    definicion = claves_config.POR_CLAVE.get(clave)
    etiqueta = ETIQUETAS_CLASICAS.get(clave) or (definicion.etiqueta if definicion else clave)
    if definicion and definicion.tipo in ("entero", "si_no"):
        return f"{etiqueta}: {antes} → {despues}"
    return f"{etiqueta}: {'«' + _corto(antes) + '»' if antes else '—'} → {'«' + _corto(despues) + '»' if despues else '—'}"


def _permisos_de_texto(texto: str) -> dict:
    try:
        datos = json.loads(texto or "{}")
    except ValueError:
        datos = {}
    datos = datos if isinstance(datos, dict) else {}
    return {k: bool(datos.get(k, True)) for k in claves_config.PERMISOS_CAJERO}


@router.get("/api/config")
def ver_config(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    return _ver_config(conn, usuario)


@router.put("/api/config")
def guardar_config(data: dict, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    cambios: dict[str, str] = {}
    for clave, valor in data.items():        # las claves desconocidas se ignoran, como siempre
        if clave in CLAVES_CONFIG:
            cambios[clave] = _valor_clasico(clave, valor)
        elif clave in claves_config.NOMBRES_EDITABLES:
            cambios[clave] = claves_config.normalizar(clave, valor)
            if clave == "texto_recordatorio":
                _revisar_marcas(cambios[clave])
    with db.transaccion(conn):
        lineas = []
        for clave, valor in cambios.items():
            linea = _cambio(clave, _antes(conn, clave), valor if valor or clave in CLAVES_CONFIG
                            else claves_config.DEFECTOS.get(clave, ""))
            db.set_config(conn, clave, valor)
            if linea:
                lineas.append(linea)
        if lineas:
            db.bitacora(conn, usuario["id"], "configurar", "config", None, "; ".join(lineas))
    return _ver_config(conn, usuario)


# ---------------------------------------------------------------- categorias y reglas
# Categorias que usa el codigo: se pueden renombrar, pero no desactivar (SER-14). La frase sale en la nota de
# Configuracion > Categorias y en el aviso al querer desactivarla: con las palabras del glosario (decisiones 6 y 7,
# PE-44): «pago de credito» y «entrega a la propietaria».
CATEGORIAS_DEL_SISTEMA = {
    "envios": "es la de las ventas de guías",
    "recaudo": "es la de los pagos de créditos",
    "otros_ingresos": "recibe los ingresos que no coinciden con ninguna palabra clave",
    "otros_gastos": "recibe los gastos que no coinciden con ninguna palabra clave",
    "propietaria": "separa las entregas a la propietaria de los gastos del negocio",
    "impuestos": "la usan los informes de impuestos y gastos bancarios",
}


class CategoriaIn(BaseModel):
    nombre: str
    tipo: str
    activa: bool = True


def _categorias(conn: sqlite3.Connection) -> list[dict]:
    cats = db.filas(conn, """SELECT c.*, (SELECT COUNT(*) FROM movimientos m WHERE m.categoria_id = c.id) AS usos
                             FROM categorias c ORDER BY c.tipo DESC, c.nombre""")
    reglas = db.filas(conn, "SELECT * FROM reglas ORDER BY prioridad, patron")
    for c in cats:
        c["reglas"] = [r for r in reglas if r["categoria_id"] == c["id"]]
        c["sistema"] = c["clave"] in CATEGORIAS_DEL_SISTEMA
    return cats


@router.get("/api/categorias")
def listar_categorias(conn: sqlite3.Connection = Depends(get_conn)):
    return _categorias(conn)


def _nombre_categoria(valor) -> str:
    nombre = limpiar_texto(valor)
    if not nombre:
        raise ErrorValidacion("Escriba el nombre de la categoría.")
    if len(nombre) > 100:
        raise ErrorValidacion("El nombre de la categoría es muy largo (máximo 100 caracteres).")
    return nombre


@router.post("/api/categorias")
def crear_categoria(data: CategoriaIn, conn: sqlite3.Connection = Depends(get_conn),
                    usuario: dict = Depends(requiere_admin)):
    if data.tipo not in ("ingreso", "egreso"):
        raise ErrorValidacion("Escriba el nombre y el tipo de la categoría.")
    nombre = _nombre_categoria(data.nombre)
    with db.transaccion(conn):
        for otro_id, otro in conn.execute("SELECT id, nombre FROM categorias WHERE tipo = ?", (data.tipo,)):
            if texto_busqueda(otro) == texto_busqueda(nombre):
                raise ErrorValidacion(f"Ya existe una categoría que se llama «{otro}».")
        try:
            cid = conn.execute("INSERT INTO categorias(nombre, tipo, activa) VALUES (?, ?, ?)",
                               (nombre, data.tipo, 1 if data.activa else 0)).lastrowid
        except sqlite3.IntegrityError:
            raise ErrorValidacion("Ya existe una categoría con ese nombre.") from None
        db.bitacora(conn, usuario["id"], "crear", "categoria", cid,
                    f"{nombre} ({'gasto' if data.tipo == 'egreso' else 'ingreso'})")
    return db.fila(conn, "SELECT * FROM categorias WHERE id = ?", (cid,))


@router.put("/api/categorias/{cat_id}")
def editar_categoria(cat_id: int, data: CategoriaIn, conn: sqlite3.Connection = Depends(get_conn),
                     usuario: dict = Depends(requiere_admin)):
    nombre = _nombre_categoria(data.nombre)
    with db.transaccion(conn):
        antes = db.fila(conn, "SELECT * FROM categorias WHERE id = ?", (cat_id,))
        if not antes:
            raise HTTPException(status_code=404, detail="La categoría no existe.")
        if not data.activa and antes["clave"] in CATEGORIAS_DEL_SISTEMA:
            raise ErrorValidacion(f"«{antes['nombre']}» la usa el programa ({CATEGORIAS_DEL_SISTEMA[antes['clave']]}): "
                                  "se le puede cambiar el nombre, pero no se puede desactivar.")
        for otro_id, otro in conn.execute("SELECT id, nombre FROM categorias WHERE tipo = ? AND id <> ?",
                                          (antes["tipo"], cat_id)):
            if texto_busqueda(otro) == texto_busqueda(nombre):
                raise ErrorValidacion(f"Ya existe una categoría que se llama «{otro}».")
        try:
            conn.execute("UPDATE categorias SET nombre = ?, activa = ? WHERE id = ?",
                         (nombre, 1 if data.activa else 0, cat_id))
        except sqlite3.IntegrityError:
            raise ErrorValidacion("Ya existe una categoría con ese nombre.") from None
        renombrada = antes["nombre"] != nombre
        estado = None if bool(antes["activa"]) == data.activa else ("activada" if data.activa else "desactivada")
        if renombrada or estado:
            detalle = f"«{antes['nombre']}» → «{nombre}»" if renombrada else nombre
            if estado:
                detalle += f"; {estado}" if renombrada else f": {estado}"
            db.bitacora(conn, usuario["id"], "editar", "categoria", cat_id, detalle)
    return db.fila(conn, "SELECT * FROM categorias WHERE id = ?", (cat_id,))


class ReglaIn(BaseModel):
    patron: str
    categoria_id: int
    prioridad: int | None = None        # sin prioridad: la de la persona (le gana a las reglas de fabrica)


@router.post("/api/reglas")
def crear_regla(data: ReglaIn, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    """Palabra clave de una categoria, escrita como en Clasificar gastos (categorizar.normalizar_patron). Si ya existe
    en esa categoria, la devuelve; si lleva a otra categoria del mismo tipo, 400 con el nombre de esa categoria.
    «Deshacer» la vuelve a crear con su prioridad de antes."""
    patron = categorizar.normalizar_patron(data.patron)
    prioridad = categorizar.PRIORIDAD_DE_LA_PERSONA if data.prioridad is None else data.prioridad
    if not 0 <= prioridad <= 1000:
        raise ErrorValidacion("La prioridad debe ser un número entre 0 y 1000.")
    with db.transaccion(conn):
        cat = db.fila(conn, "SELECT id, nombre, tipo FROM categorias WHERE id = ?", (data.categoria_id,))
        if not cat:
            raise ErrorValidacion("La categoría elegida no existe. Actualice la página.")
        for r in db.filas(conn, """SELECT r.*, c.nombre AS categoria FROM reglas r
                                   JOIN categorias c ON c.id = r.categoria_id WHERE c.tipo = ?""", (cat["tipo"],)):
            if texto_busqueda(r["patron"]) != texto_busqueda(patron):
                continue
            if r["categoria_id"] == cat["id"]:
                return db.fila(conn, "SELECT * FROM reglas WHERE id = ?", (r["id"],))
            raise ErrorValidacion(f"La palabra «{r['patron']}» ya lleva a «{r['categoria']}». Quítela de allá si "
                                  "la quiere en esta categoría.")
        rid, _ = categorizar.crear_regla(conn, patron, cat["id"], usuario["id"], prioridad)   # deja la bitacora
    return db.fila(conn, "SELECT * FROM reglas WHERE id = ?", (rid,))


@router.get("/api/reglas/probar")
def probar_reglas(texto: str = "", tipo: str = "egreso", conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(requiere_admin)):
    """«Probar una descripción»: a que categoria iria un gasto (o un ingreso) con ese texto y por cual palabra.
    -> {categoria_id, categoria, regla: {id, patron} o None (va a la categoria de lo que no coincide)}."""
    if tipo not in ("ingreso", "egreso"):
        raise ErrorValidacion("El tipo debe ser ingreso o egreso.")
    if len(texto) > 300:
        raise ErrorValidacion("El texto es muy largo (máximo 300 caracteres).")
    c = categorizar.Categorizador(conn)
    regla = c.buscar_regla(texto, tipo)
    cat_id = regla["categoria_id"] if regla else c.categoria_para(texto, tipo)
    nombre = db.escalar(conn, "SELECT nombre FROM categorias WHERE id = ?", (cat_id,)) if cat_id else None
    return {"categoria_id": cat_id, "categoria": nombre,
            "regla": {"id": regla["regla_id"], "patron": regla["patron"]} if regla else None}


@router.delete("/api/reglas/{regla_id}")
def borrar_regla(regla_id: int, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        regla = db.fila(conn, """SELECT r.patron, c.nombre AS categoria FROM reglas r
                                 JOIN categorias c ON c.id = r.categoria_id WHERE r.id = ?""", (regla_id,))
        if not regla or not conn.execute("DELETE FROM reglas WHERE id = ?", (regla_id,)).rowcount:
            raise HTTPException(status_code=404, detail="La regla no existe.")
        db.bitacora(conn, usuario["id"], "borrar", "regla", regla_id, f"{regla['patron']} → {regla['categoria']}")
    return {"ok": True}


# ---------------------------------------------------------------- usuarios
class UsuarioIn(BaseModel):
    usuario: str
    nombre: str
    clave: str | None = None
    rol: str = "cajero"
    activo: bool = True


ROL_TEXTO = {"admin": "administrador", "cajero": "cajero"}


def _usuarios(conn: sqlite3.Connection) -> list[dict]:
    usuarios = db.filas(conn, "SELECT id, usuario, nombre, rol, activo, creado_en FROM usuarios ORDER BY nombre")
    ingresos = {f["entidad_id"]: f["ultimo"] for f in db.filas(
        conn, """SELECT entidad_id, MAX(fecha_hora) AS ultimo FROM bitacora
                 WHERE entidad = 'usuario' AND accion IN ('iniciar_sesion', 'cambio_de_persona', 'primer_uso')
                 GROUP BY entidad_id""")}
    for u in usuarios:
        u["ultimo_ingreso"] = ingresos.get(u["id"])
    return usuarios


@router.get("/api/usuarios")
def listar_usuarios(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    return _usuarios(conn)


@router.post("/api/usuarios")
def crear_usuario(data: UsuarioIn, conn: sqlite3.Connection = Depends(get_conn),
                  usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        uid = auth.crear_usuario(conn, data.usuario, data.nombre, data.clave or "", data.rol)
        nuevo = db.fila(conn, "SELECT usuario, nombre FROM usuarios WHERE id = ?", (uid,))
        db.bitacora(conn, usuario["id"], "crear", "usuario", uid,
                    f"{nuevo['usuario']} ({nuevo['nombre']}, {ROL_TEXTO[data.rol]})")
    return {"id": uid}


@router.put("/api/usuarios/{uid}")
def editar_usuario(uid: int, data: UsuarioIn, request: Request, conn: sqlite3.Connection = Depends(get_conn),
                   usuario: dict = Depends(requiere_admin)):
    if data.rol not in auth.ROLES:
        raise ErrorValidacion("Rol no válido: elija administrador o cajero.")
    if uid == usuario["id"] and (data.rol != "admin" or not data.activo):
        raise ErrorValidacion("No puede quitarse a sí mismo el rol de administrador ni desactivarse.")
    nombre = auth.validar_nombre(data.nombre)
    marca = None
    with db.transaccion(conn):
        antes = db.fila(conn, "SELECT usuario, nombre, rol, activo FROM usuarios WHERE id = ?", (uid,))
        if not antes:
            raise HTTPException(status_code=404, detail="El usuario no existe.")
        if antes["rol"] != "admin" and data.rol == "admin" and not data.clave:
            # la de cajero se acepto con menos caracteres de los que pide un administrador
            raise ErrorValidacion(f"Para pasar a {antes['nombre']} a administrador, póngale una contraseña nueva de al "
                                  f"menos {auth.MINIMO_CLAVE['admin']} caracteres.")
        conn.execute("UPDATE usuarios SET nombre = ?, rol = ?, activo = ? WHERE id = ?",
                     (nombre, data.rol, 1 if data.activo else 0, uid))
        cambios = []
        if antes["nombre"] != nombre:
            cambios.append(f"nombre «{antes['nombre']}» → «{nombre}»")
        if antes["rol"] != data.rol:
            cambios.append(f"rol: {ROL_TEXTO[antes['rol']]} → {ROL_TEXTO[data.rol]}")
        if data.clave:
            marca = auth.cambiar_clave(conn, uid, data.clave)      # tambien cierra sus sesiones abiertas
            cambios.append("contraseña nueva")
        if antes["activo"] and not data.activo:
            auth.anular_sesiones(conn, uid)
            cambios.append("desactivado")
        elif not antes["activo"] and data.activo:
            cambios.append("activado")
        if cambios:     # «usuario (cambios)»: la forma que lee el Historial
            db.bitacora(conn, usuario["id"], "editar", "usuario", uid, f"{antes['usuario']} ({'; '.join(cambios)})")
    if marca and uid == usuario["id"]:
        request.session["t"] = marca       # quien cambio su propia contrasena sigue con esta sesion
    return {"ok": True}


# ---------------------------------------------------------------- escaner
# La misma frase que dice «Escanear» en una caja antes de intentarlo (modales.js, soportes.escanear)
MENSAJE_ESCANER_OTRO_EQUIPO = ("El escáner de documentos se usa en el computador principal. Desde este equipo, tome una "
                               "foto del documento o elija el archivo.")


class DestinoSoporte(BaseModel):
    movimiento_id: int | None = None
    fecha: str | None = None
    tercero_id: int | None = None
    descripcion: str | None = None
    token_envio: str | None = None


def _revisar_destino(data: DestinoSoporte) -> None:
    if not (data.movimiento_id or data.fecha or data.tercero_id):
        raise ErrorValidacion("Indique a qué movimiento, día o cliente pertenece el soporte.")
    if data.fecha:
        fecha_valida(data.fecha)


def _guardar(conn: sqlite3.Connection, s: Settings, archivos: list, data: DestinoSoporte, usuario: dict,
             descripcion: str | None) -> dict:
    """guardar_soportes con el token_envio del envio (IS-4: un reintento devuelve el soporte que ya guardo)."""
    return guardar_soportes(conn, s, archivos, movimiento_id=data.movimiento_id, fecha=data.fecha,
                            tercero_id=data.tercero_id, descripcion=descripcion, usuario_id=usuario["id"],
                            token_envio=data.token_envio)[0]


def _ya_guardado(conn: sqlite3.Connection, token: str | None) -> dict | None:
    """El soporte que ya guardo ese envio (IS-4), o None si es la primera vez."""
    token = adj_srv.token_valido(token)
    ids = adj_srv.ya_guardados(conn, token) if token else []
    return adjunto_json(db.fila(conn, "SELECT * FROM adjuntos WHERE id = ?", (ids[0],))) if ids else None


@router.post("/api/escaner/escanear")
def escanear(data: DestinoSoporte, request: Request, conn: sqlite3.Connection = Depends(get_conn),
             s: Settings = Depends(settings), usuario: dict = Depends(usuario_actual)):
    _revisar_destino(data)          # antes de escanear: que no haya que repetir el escaneo por un dato que falta
    if not deps.desde_este_computador(request):     # API-14 b: el dialogo de Windows saldria en otra pantalla
        raise Rechazo(403, MENSAJE_ESCANER_OTRO_EQUIPO, motivo="otro_equipo")
    previo = _ya_guardado(conn, data.token_envio)   # el reintento de un envio ya guardado no pasa otra hoja
    if previo:
        return previo
    contenido, nombre = escaner.escanear()
    return _guardar(conn, s, [(nombre, contenido)], data, usuario, data.descripcion or "Escaneado")


def _carpeta_escaneos(conn: sqlite3.Connection) -> str:
    carpeta = db.get_config(conn, "carpeta_escaneos", "") or ""
    if not carpeta:
        raise ErrorValidacion("Configure primero la carpeta donde el escáner guarda los documentos (Configuración).")
    return carpeta


@router.get("/api/escaner/carpeta")
def archivos_escaneados(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(usuario_actual)):
    carpeta = _carpeta_escaneos(conn)
    return {"carpeta": carpeta_para(usuario, carpeta), "archivos": escaner.archivos_recientes(carpeta)}


@router.get("/escaner/carpeta/{nombre}")
def ver_escaneado(nombre: str, conn: sqlite3.Connection = Depends(get_conn)):
    archivo = escaner.archivo_de_carpeta(_carpeta_escaneos(conn), nombre)
    tipo = adj_srv.tipo_de(archivo.name) if archivo else None
    if archivo is None or tipo is None:
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    return respuesta_archivo(archivo, archivo.name, tipo)


class DesdeCarpeta(DestinoSoporte):
    nombre: str


@router.post("/api/escaner/carpeta/adjuntar")
def adjuntar_desde_carpeta(data: DesdeCarpeta, conn: sqlite3.Connection = Depends(get_conn),
                           s: Settings = Depends(settings), usuario: dict = Depends(usuario_actual)):
    _revisar_destino(data)
    contenido = escaner.leer_de_carpeta(_carpeta_escaneos(conn), data.nombre)
    return _guardar(conn, s, [(data.nombre, contenido)], data, usuario, data.descripcion)


# ---------------------------------------------------------------- gastos fijos (F10)
def _sin_gasto_fijo(funcion, *args, **kwargs):
    try:
        return funcion(*args, **kwargs)
    except gastos_fijos.NoExiste as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@router.get("/api/gastos-fijos")
def listar_gastos_fijos(anio: int | None = None, mes: int | None = None, conn: sqlite3.Connection = Depends(get_conn),
                        usuario: dict = Depends(requiere_admin)):
    """Todos los gastos fijos con el estado del mes pedido (o el de hoy). Ver gastos_fijos.listar."""
    return gastos_fijos.listar(conn, anio, mes)


@router.get("/api/gastos-fijos/mes", dependencies=[Depends(requiere_permiso("informes"))])
def gastos_fijos_del_mes(anio: int | None = None, mes: int | None = None,
                         conn: sqlite3.Connection = Depends(get_conn)):
    """Contrato del area Informes: {items: [{id, nombre, dia, valor_aprox, estado, pagado, vence, dias_atraso}],
    total_aprox, total_pagado}. Sin anio y mes, el mes de hoy."""
    hoy = hoy_local()
    return gastos_fijos.del_mes(conn, anio or int(hoy[:4]), mes or int(hoy[5:7]), hoy)


@router.get("/api/gastos-fijos/sugerencias")
def sugerir_gastos_fijos(conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    """Pagos de la historia que se repiten todos los meses y aun no son gasto fijo. Ver gastos_fijos.sugerencias."""
    return gastos_fijos.sugerencias(conn)


class VariosIn(BaseModel):
    items: list[dict]


@router.post("/api/gastos-fijos/sugerencias")
def agregar_sugerencias(data: VariosIn, conn: sqlite3.Connection = Depends(get_conn),
                        usuario: dict = Depends(requiere_admin)):
    """Agrega las sugerencias elegidas, todas o ninguna. -> lista de gastos fijos creados."""
    with db.transaccion(conn):
        ids = gastos_fijos.crear_varios(conn, data.items, usuario["id"])
    return [g for g in gastos_fijos.listar(conn) if g["id"] in ids]


@router.post("/api/gastos-fijos")
def crear_gasto_fijo(data: dict, conn: sqlite3.Connection = Depends(get_conn),
                     usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        gid = gastos_fijos.crear(conn, data, usuario["id"])
    return gastos_fijos.uno(conn, gid)


@router.put("/api/gastos-fijos/{gid}")
def editar_gasto_fijo(gid: int, data: dict, conn: sqlite3.Connection = Depends(get_conn),
                      usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        _sin_gasto_fijo(gastos_fijos.editar, conn, gid, data, usuario["id"])
    return gastos_fijos.uno(conn, gid)


@router.delete("/api/gastos-fijos/{gid}")
def borrar_gasto_fijo(gid: int, conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        _sin_gasto_fijo(gastos_fijos.borrar, conn, gid, usuario["id"])
    return {"ok": True}


@router.get("/api/gastos-fijos/{gid}/candidatos")
def candidatos_de_pago(gid: int, anio: int | None = None, mes: int | None = None, q: str = "",
                       conn: sqlite3.Connection = Depends(get_conn), usuario: dict = Depends(requiere_admin)):
    """Gastos de ese mes que pueden ser el pago (el valor mas parecido primero), para enlazarlo a mano."""
    hoy = hoy_local()
    return _sin_gasto_fijo(gastos_fijos.candidatos, conn, gid, anio or int(hoy[:4]), mes or int(hoy[5:7]), q)


class EnlaceIn(BaseModel):
    movimiento_id: int


def _del_mes_de(conn: sqlite3.Connection, gid: int, movimiento_id: int) -> dict:
    fecha = db.escalar(conn, "SELECT fecha FROM movimientos WHERE id = ?", (movimiento_id,)) or ""
    anio, mes = (int(fecha[:4]), int(fecha[5:7])) if len(fecha) >= 7 else (None, None)
    return gastos_fijos.uno(conn, gid, anio, mes)


@router.post("/api/gastos-fijos/{gid}/pagos")
def enlazar_pago(gid: int, data: EnlaceIn, conn: sqlite3.Connection = Depends(get_conn),
                 usuario: dict = Depends(requiere_admin)):
    """Este gasto es el pago del gasto fijo (gana sobre las palabras). 423 si su mes esta cerrado. -> el gasto fijo
    con el estado del mes del pago."""
    with db.transaccion(conn):
        _sin_gasto_fijo(gastos_fijos.enlazar, conn, gid, data.movimiento_id, usuario["id"])
    return _del_mes_de(conn, gid, data.movimiento_id)


@router.delete("/api/gastos-fijos/{gid}/pagos/{movimiento_id}")
def soltar_pago(gid: int, movimiento_id: int, conn: sqlite3.Connection = Depends(get_conn),
                usuario: dict = Depends(requiere_admin)):
    with db.transaccion(conn):
        _sin_gasto_fijo(gastos_fijos.soltar, conn, gid, movimiento_id, usuario["id"])
    return _del_mes_de(conn, gid, movimiento_id)
