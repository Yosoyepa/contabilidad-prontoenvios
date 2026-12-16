"""Historial de cambios (F13, CF8): la bitacora contada en frases para la persona.

- frase(fila, mov=None, nombres=None, en_movimiento=False) -> «Registró una venta de $ 18.000 (guía 700012345678) del
  5 de diciembre.» Sin la persona ni la hora (las pone la pantalla). Nombres de los campos en espanol, pesos con
  formato, fechas en palabras. Tolera los detalles viejos en texto libre y los JSON; para una accion desconocida arma
  algo razonable con el codigo y el detalle.
- tema_de(fila) -> clave de TEMAS; es_delicado(fila) -> bool; enlace(fila, mov) -> {"url", "texto"} o None.
- consultar(conn, ...) -> pagina de filas ya contadas (GET /api/historial); historia_de_movimiento(conn, id) (lo usa
  el editor de un movimiento); excel(conn, ...) -> bytes.

Codigos que conoce (accion · entidad): ver FRASES y TEMA_POR_ACCION. Los de copias de seguridad son de este mismo
modulo: copia_manual, copia_fallida, carpeta_copias, recuperar_copia, descargar_copia, descargar_paquete y
clave_equivocada.
"""
from __future__ import annotations

import io
import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

from .. import claves_config, db
from ..util import MESES, formato_pesos, marca_tiempo

# ---------------------------------------------------------------------------------------------------------------------
# Temas y cambios delicados
# ---------------------------------------------------------------------------------------------------------------------
TEMAS = {
    "caja": "Caja y cierres",
    "movimientos": "Movimientos y soportes",
    "cartera": "Cartera y clientes",
    "cuentas": "Bancos y Nequi",
    "configuracion": "Configuración y usuarios",
    "importar": "Importación de Excel",
    "copias": "Copias de seguridad",
    "ingresos": "Entradas al programa",
}
TEMA_POR_ENTIDAD = {
    "movimiento": "movimientos", "adjunto": "movimientos", "gastos": "movimientos",
    "cierre": "caja", "mes": "caja", "conciliacion": "caja",
    "cartera": "cartera", "tercero": "cartera", "cliente": "cartera",
    "cuenta": "cuentas", "verificacion": "cuentas",
    "config": "configuracion", "categoria": "configuracion", "regla": "configuracion",
    "gasto_fijo": "configuracion", "usuario": "configuracion", "permisos": "configuracion",
    "puesta_en_marcha": "configuracion",
    "importacion": "importar",
    "copia": "copias",
}
# La accion manda sobre la entidad
TEMA_POR_ACCION = {
    "iniciar_sesion": "ingresos", "cerrar_sesion": "ingresos", "inicio_fallido": "ingresos",
    "cambio_de_persona": "ingresos", "primer_uso": "ingresos", "cambiar_clave": "ingresos",
    "restablecer_clave_pedido": "ingresos", "restablecer_clave_fallido": "ingresos", "restablecer_clave": "ingresos",
    "clave_equivocada": "ingresos",
    "carpeta_copias": "copias", "copia_manual": "copias", "copia_fallida": "copias", "recuperar_copia": "copias",
    "descargar_copia": "copias", "descargar_paquete": "copias",
    "reaplicar_regla": "movimientos", "clasificar": "movimientos", "deshacer_clasificacion": "movimientos",
    "saldar_historico": "cartera", "dar_por_pagados": "cartera", "deshacer_pagados": "cartera",
    "importar": "importar", "deshacer_importacion": "importar", "reemplazar_dias": "importar",
    "cerrar_caja": "caja", "reabrir_caja": "caja", "base_caja": "caja", "cerrar_mes": "caja", "reabrir_mes": "caja",
}
# Siempre delicados (cambian lo ya cuadrado, el dinero de partida, quien entra o los datos enteros)
DELICADAS = {
    "anular", "restaurar", "reabrir_caja", "reabrir_mes", "saldo_inicial", "ajustar_saldo_cuadre",
    "saldo_punto_partida", "saldar_historico", "dar_por_pagados", "deshacer_pagados", "unificar",
    "enlazar_pagos", "deshacer_enlace",
    "restablecer_clave", "recuperar_copia", "carpeta_copias", "deshacer_importacion", "reemplazar_dias",
    "desactivar",
}
# Campos de un movimiento cuyo cambio es delicado (dinero, dia o cuenta)
CAMPOS_DELICADOS = ("valor", "fecha", "tipo", "cuenta_id", "cuenta_destino_id", "es_credito")


# (accion, entidad) que tienen frase propia; las demas usan _generica (que tambien se lee bien). Las pruebas avisan
# si en el codigo aparece una accion que no esta aqui.
CONOCIDAS = {
    ("crear", "movimiento"), ("editar", "movimiento"), ("anular", "movimiento"), ("restaurar", "movimiento"),
    ("enlazar_gasto_fijo", "movimiento"), ("soltar_gasto_fijo", "movimiento"),
    ("base_caja", "cierre"), ("cerrar_caja", "cierre"), ("reabrir_caja", "cierre"),
    ("cerrar_mes", "mes"), ("reabrir_mes", "mes"),
    ("comparar_reporte", "conciliacion"), ("observacion_reporte", "conciliacion"),
    ("quitar_comparacion", "conciliacion"), ("agregar_del_reporte", "conciliacion"),
    ("saldar_historico", "cartera"), ("unificar", "tercero"),
    ("enlazar_pagos", "cartera"), ("deshacer_enlace", "cartera"), ("asignar_cliente", "cartera"),
    ("quitar_cliente", "cartera"), ("deshacer_pagados", "cartera"), ("marcar_cartera_depurada", "cartera"),
    ("crear", "tercero"), ("editar", "tercero"), ("borrar", "tercero"), ("copiar_del_reporte", "tercero"),
    ("saldo_inicial", "cuenta"), ("crear", "cuenta"), ("editar", "cuenta"), ("activar", "cuenta"),
    ("desactivar", "cuenta"), ("verificar_saldo", "cuenta"), ("ajustar_saldo_cuadre", "cuenta"),
    ("saldo_punto_partida", "cuenta"),
    ("configurar", "config"), ("crear", "categoria"), ("editar", "categoria"),
    ("crear", "regla"), ("crear_regla", "regla"), ("quitar_regla", "regla"), ("borrar", "regla"),
    ("reaplicar_regla", "regla"),
    ("crear", "usuario"), ("editar", "usuario"),
    ("crear", "gasto_fijo"), ("editar", "gasto_fijo"), ("borrar", "gasto_fijo"),
    ("clasificar", "gastos"), ("deshacer_clasificacion", "gastos"),
    ("subir", "adjunto"), ("borrar", "adjunto"),
    ("importar", "importacion"), ("deshacer_importacion", "importacion"), ("reemplazar_dias", "importacion"),
    ("iniciar_sesion", "usuario"), ("cerrar_sesion", "usuario"), ("inicio_fallido", "usuario"),
    ("cambio_de_persona", "usuario"), ("primer_uso", "usuario"), ("cambiar_clave", "usuario"),
    ("restablecer_clave_pedido", "usuario"), ("restablecer_clave_fallido", "usuario"),
    ("restablecer_clave", "usuario"), ("clave_equivocada", "copia"),
    ("copia_manual", "copia"), ("copia_fallida", "copia"), ("carpeta_copias", "config"),
    ("recuperar_copia", "copia"), ("descargar_copia", "copia"), ("descargar_paquete", "copia"),
    ("puesta_en_marcha_paso", "puesta_en_marcha"), ("puesta_en_marcha_ocultar", "puesta_en_marcha"),
    ("puesta_en_marcha_mostrar", "puesta_en_marcha"),
}


def conocida(accion: str, entidad: str | None) -> bool:
    return (accion, entidad) in CONOCIDAS


def tema_de(fila: dict) -> str:
    accion, entidad = fila.get("accion") or "", fila.get("entidad") or ""
    return TEMA_POR_ACCION.get(accion) or TEMA_POR_ENTIDAD.get(entidad) or "otros"


def _json(texto: Any) -> Any:
    if not isinstance(texto, str) or not texto[:1] in ("{", "["):
        return None
    try:
        return json.loads(texto)
    except ValueError:
        return None


def es_delicado(fila: dict) -> bool:
    accion, entidad, detalle = fila.get("accion") or "", fila.get("entidad") or "", fila.get("detalle") or ""
    if accion in DELICADAS:
        return True
    if entidad == "usuario" and accion in ("crear", "editar", "borrar"):
        return True
    if entidad == "adjunto" and accion == "borrar":
        return True
    if entidad in ("tercero", "cliente") and accion == "borrar":
        return True
    if accion == "editar" and entidad == "movimiento":
        cambios = _json(detalle)
        return isinstance(cambios, dict) and any(c in cambios for c in CAMPOS_DELICADOS)
    if accion == "configurar" and "permisos" in detalle:
        return True
    return False


def _sql_tema(tema: str) -> tuple[str, list]:
    """Condicion SQL (sobre la bitacora b) de un tema, la misma regla de tema_de()."""
    propias = [a for a, t in TEMA_POR_ACCION.items() if t == tema]
    ajenas = [a for a, t in TEMA_POR_ACCION.items() if t != tema]
    entidades = [e for e, t in TEMA_POR_ENTIDAD.items() if t == tema]
    partes, params = [], []
    if propias:
        partes.append(f"b.accion IN ({','.join('?' * len(propias))})")
        params += propias
    if entidades:
        partes.append(f"(b.entidad IN ({','.join('?' * len(entidades))}) "
                      f"AND b.accion NOT IN ({','.join('?' * len(ajenas))}))")
        params += entidades + ajenas
    return ("(" + " OR ".join(partes) + ")") if partes else "0", params


def _sql_delicados() -> tuple[str, list]:
    siempre = sorted(DELICADAS)
    campos = " OR ".join(f"b.detalle LIKE '%\"{c}\"%'" for c in CAMPOS_DELICADOS)
    sql = (f"(b.accion IN ({','.join('?' * len(siempre))})"
           " OR (b.entidad = 'usuario' AND b.accion IN ('crear', 'editar', 'borrar'))"
           " OR (b.entidad = 'adjunto' AND b.accion = 'borrar')"
           " OR (b.entidad IN ('tercero', 'cliente') AND b.accion = 'borrar')"
           f" OR (b.entidad = 'movimiento' AND b.accion = 'editar' AND ({campos}))"
           " OR (b.accion = 'configurar' AND b.detalle LIKE '%permisos%'))")
    return sql, siempre


# ---------------------------------------------------------------------------------------------------------------------
# Textos de apoyo
# ---------------------------------------------------------------------------------------------------------------------
_FECHA = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def dia(fecha: Any, hoy: date | None = None) -> str:
    """«5 de diciembre» (con el año si no es este año). Texto que no es fecha: tal cual."""
    if not fecha:
        return ""
    m = _FECHA.match(str(fecha))
    if not m:
        return str(fecha)
    try:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return str(fecha)
    anio = (hoy or date.today()).year
    texto = f"{d.day} de {MESES[d.month - 1]}"
    return texto if d.year == anio else f"{texto} de {d.year}"


def _pesos(valor: Any) -> str:
    try:
        return formato_pesos(int(float(valor)))
    except (TypeError, ValueError):
        return str(valor)


def _cuantos(n: Any) -> str:
    """Una cantidad con puntos de miles: 1250 -> «1.250». Lo que no es número, tal cual."""
    try:
        return f"{int(n):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(n)


def _fechas_en_palabras(texto: str) -> str:
    """Cambia las fechas AAAA-MM-DD de un texto libre por «5 de diciembre»."""
    return _FECHA.sub(lambda m: dia(m.group(0)), texto)


def _limpio(texto: Any, largo: int = 240) -> str:
    t = re.sub(r"\s+", " ", str(texto or "")).strip()
    return t if len(t) <= largo else t[:largo - 1].rstrip() + "…"


def _punto(texto: str) -> str:
    texto = texto.strip()
    if not texto:
        return texto
    # Como en el español escrito: el punto va después de las comillas y del paréntesis de cierre.
    return texto if texto[-1] in ".…?" else texto + "."


def _equipo(texto: str) -> str:
    """«desde este computador» o «desde el equipo 192.168.1.20» a partir de «desde 127.0.0.1»."""
    m = re.search(r"desde\s+(\S+)", texto or "")
    if not m:
        return ""
    equipo = m.group(1).rstrip(";,.")
    if equipo in ("127.0.0.1", "::1", "localhost"):
        return "desde este computador"
    if equipo in ("testclient", "desconocido"):
        return ""
    return f"desde el equipo {equipo}"


# Etiquetas del glosario para un movimiento: (articulo, nombre)
def etiqueta_mov(mov: dict | None, tipo: str | None = None) -> tuple[str, str]:
    tipo = (mov or {}).get("tipo") or tipo or ""
    clave = (mov or {}).get("categoria_clave") or ""
    if (mov or {}).get("es_credito"):
        return "un", "crédito"
    if tipo == "ingreso":
        if clave == "recaudo":
            return "un", "pago de crédito"
        if clave == "otros_ingresos":
            return "un", "ingreso"
        return "una", "venta"
    if tipo == "egreso":
        return ("una", "entrega") if clave == "propietaria" else ("un", "gasto")
    if tipo == "transferencia":
        return "un", "traslado"
    return "un", "movimiento"


def _descripcion_mov(mov: dict | None, *, valor: Any = None, fecha: Any = None, guia: Any = None,
                     tipo: str | None = None, articulo: bool = True) -> str:
    """«una venta de $ 18.000 (guía 700012345678) del 5 de diciembre»."""
    art, nombre = etiqueta_mov(mov, tipo)
    m = mov or {}
    valor = m.get("valor") if valor is None else valor
    fecha = m.get("fecha") if fecha is None else fecha
    guia = m.get("guia") if guia is None else guia
    texto = f"{art} {nombre}" if articulo else nombre
    if valor not in (None, ""):
        texto += f" de {_pesos(valor)}"
    if nombre == "gasto" and m.get("categoria"):
        texto += f" en {m['categoria']}"
    elif nombre in ("crédito", "venta") and m.get("tercero"):
        texto += f" a {m['tercero']}"
    elif nombre == "pago de crédito" and m.get("tercero"):
        texto += f" de {m['tercero']}"
    elif nombre == "traslado" and m.get("cuenta") and m.get("cuenta_destino"):
        texto += f" de {m['cuenta']} a {m['cuenta_destino']}"
    if guia:
        texto += f" (guía {guia})"
    if fecha:
        texto += f" del {dia(fecha)}"
    return texto


def _con_articulo_definido(descripcion: str) -> str:
    """«una venta de…» -> «la venta de…»; «un gasto…» -> «el gasto…»."""
    if descripcion.startswith("una "):
        return "la " + descripcion[4:]
    if descripcion.startswith("un "):
        return "el " + descripcion[3:]
    return descripcion


# Campos de un movimiento: (articulo y nombre, como mostrar el valor)
CAMPOS_MOV = {
    "fecha": "la fecha", "tipo": "el tipo", "cuenta_id": "la cuenta", "cuenta_destino_id": "la cuenta de destino",
    "categoria_id": "la categoría", "valor": "el valor", "es_credito": "el crédito", "guia": "la guía",
    "orden": "la orden", "comprobante": "el comprobante", "tercero_id": "el cliente", "destino": "el destino",
    "destinatario": "el destinatario", "descripcion": "la descripción", "gasto_fijo_id": "el gasto fijo",
    "cobrado_en": "la fecha de pago", "pagado_con_id": "el pago",
}
_TIPOS = {"ingreso": "venta o ingreso", "egreso": "gasto o entrega", "transferencia": "traslado"}


def _valor_campo(campo: str, valor: Any, nombres: dict) -> str:
    if valor in (None, ""):
        return ""
    if campo == "valor":
        return _pesos(valor)
    if campo in ("fecha", "cobrado_en"):
        return dia(valor)
    if campo == "tipo":
        return _TIPOS.get(str(valor), str(valor))
    if campo == "es_credito":
        return "sí" if valor else ""
    if campo in ("cuenta_id", "cuenta_destino_id"):
        return nombres.get("cuentas", {}).get(valor) or f"la cuenta {valor}"
    if campo == "categoria_id":
        return nombres.get("categorias", {}).get(valor) or f"la categoría {valor}"
    if campo == "tercero_id":
        return nombres.get("terceros", {}).get(valor) or f"el cliente {valor}"
    return _limpio(valor, 80)


def _cambio_campo(campo: str, antes: Any, despues: Any, nombres: dict) -> str:
    nombre = CAMPOS_MOV.get(campo, campo.replace("_", " "))
    if campo == "es_credito":
        return "lo marcó como crédito" if despues else "le quitó el crédito"
    a, d = _valor_campo(campo, antes, nombres), _valor_campo(campo, despues, nombres)
    sin_articulo = nombre.split(" ", 1)[1] if " " in nombre else nombre
    if not a and d:
        return f"agregó {nombre} {d}" if campo not in ("descripcion", "destino", "destinatario") \
            else f"agregó {nombre} «{d}»"
    if a and not d:
        return f"quitó {nombre} ({a})"
    if campo in ("descripcion", "destino", "destinatario"):
        return f"{sin_articulo} de «{a}» a «{d}»"
    return f"{sin_articulo} de {a} a {d}"


def _lista(partes: list[str]) -> str:
    partes = [p for p in partes if p]
    if len(partes) <= 1:
        return "".join(partes)
    return ", ".join(partes[:-1]) + " y " + partes[-1]


# Nombres en espanol de las claves de configuracion
_CLAVES_VIEJAS = {"nombre_negocio": "nombre del negocio", "descripcion_negocio": "descripción del negocio",
                  "nit": "NIT", "ciudad": "ciudad", "carpeta_escaneos": "carpeta de escaneos",
                  "denominaciones": "billetes y monedas del conteo", "respaldo_automatico": "copia automática",
                  "schema_version": "versión de la base"}


def nombre_clave(clave: str) -> str:
    if clave in _CLAVES_VIEJAS:
        return _CLAVES_VIEJAS[clave]
    c = claves_config.POR_CLAVE.get(clave)
    if c:
        return c.etiqueta[:1].lower() + c.etiqueta[1:] if not c.etiqueta[:3].isupper() else c.etiqueta
    return clave.replace("_", " ")


_CLAVE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b|\b(?:nit|ciudad|correo|telefono|direccion|responsable)\b")


def _claves_en_palabras(texto: str) -> str:
    return _CLAVE.sub(lambda m: nombre_clave(m.group(0)), texto)


# Verbos para acciones desconocidas: infinitivo -> pasado
_VERBOS = {
    "crear": "Creó", "editar": "Cambió", "cambiar": "Cambió", "borrar": "Borró", "quitar": "Quitó", "anular": "Anuló",
    "restaurar": "Restauró", "cerrar": "Cerró", "reabrir": "Reabrió", "importar": "Importó", "deshacer": "Deshizo",
    "comparar": "Comparó", "agregar": "Agregó", "enlazar": "Enlazó", "soltar": "Soltó", "clasificar": "Clasificó",
    "reaplicar": "Volvió a aplicar", "aplicar": "Aplicó", "verificar": "Verificó", "cobrar": "Cobró",
    "saldar": "Saldó", "unificar": "Unificó", "configurar": "Configuró", "guardar": "Guardó", "marcar": "Marcó",
    "desmarcar": "Desmarcó", "asignar": "Asignó", "pagar": "Pagó", "registrar": "Registró", "imprimir": "Imprimió",
    "exportar": "Exportó", "descargar": "Descargó", "subir": "Subió", "mover": "Movió", "renombrar": "Renombró",
    "activar": "Activó", "desactivar": "Desactivó", "pausar": "Pausó", "dar": "Dio", "ajustar": "Ajustó",
    "usar": "Usó", "ocultar": "Ocultó", "mostrar": "Mostró", "escanear": "Escaneó", "probar": "Probó",
    "recuperar": "Recuperó", "copiar": "Copió", "elegir": "Eligió", "enviar": "Envió", "reemplazar": "Reemplazó",
}
_ENTIDADES = {"movimiento": "un movimiento", "cuenta": "una cuenta", "categoria": "una categoría",
              "regla": "una regla", "usuario": "un usuario", "tercero": "un cliente", "cliente": "un cliente",
              "adjunto": "un soporte", "gasto_fijo": "un gasto fijo", "cierre": "la caja", "mes": "un mes",
              "importacion": "una importación", "conciliacion": "la comparación con Certipostal",
              "config": "la configuración", "copia": "una copia de seguridad", "gastos": "gastos",
              "cartera": "la cartera", "verificacion": "una verificación de saldo"}


def _generica(accion: str, entidad: str, detalle: str) -> str:
    """Frase razonable para una accion que este modulo no conoce todavia."""
    palabras = (accion or "").split("_")
    verbo = _VERBOS.get(palabras[0]) if palabras else None
    if verbo:
        resto = " ".join(palabras[1:])
        objeto = resto.replace("de ", "").strip() if resto else ""
        texto = f"{verbo} {objeto}".strip() if objeto else f"{verbo} {_ENTIDADES.get(entidad, entidad or '').strip()}"
    else:
        texto = (accion or "Cambio").replace("_", " ").capitalize()
        if entidad:
            texto += f" ({_ENTIDADES.get(entidad, entidad).replace('un ', '').replace('una ', '')})"
    detalle_texto = _detalle_legible(detalle)
    return _punto(texto.strip() + (f": {detalle_texto}" if detalle_texto else ""))


def _detalle_legible(detalle: Any) -> str:
    if detalle in (None, ""):
        return ""
    datos = _json(detalle)
    if isinstance(datos, dict):
        partes = []
        for k, v in list(datos.items())[:6]:
            if isinstance(v, (dict, list)) or v in (None, "", False):
                continue
            if isinstance(v, bool):
                v = "sí"
            elif k in ("valor", "total") or k.startswith("valor"):
                v = _pesos(v)
            partes.append(f"{nombre_clave(k)} {v}")
        return _limpio("; ".join(partes))
    if isinstance(datos, list):
        return f"{len(datos)} elementos"
    return _limpio(_fechas_en_palabras(str(detalle)))


# ---------------------------------------------------------------------------------------------------------------------
# Frases
# ---------------------------------------------------------------------------------------------------------------------
_CREAR_MOV = re.compile(r"(ingreso|egreso|transferencia)\s+(-?\d+)\s+(\d{4}-\d{2}-\d{2})(?:\s+gu[ií]a\s+(\S+))?")


def _frase_movimiento(accion: str, detalle: str, mov: dict | None, nombres: dict, en_mov: bool) -> str:
    if accion == "crear":
        m = _CREAR_MOV.match(detalle or "")
        valor, fecha, guia, tipo = (m.group(2), m.group(3), m.group(4), m.group(1)) if m else (None, None, None, None)
        if en_mov:
            return "Lo registró" + (f" por {_pesos(valor)}" if valor else "") + "."
        if mov is None and not m:
            return _punto("Registró un movimiento" + (f": {_limpio(detalle)}" if detalle else ""))
        return _punto("Registró " + _descripcion_mov(mov, valor=valor, fecha=fecha, guia=guia, tipo=tipo))
    if accion == "editar":
        cambios = _json(detalle)
        if isinstance(cambios, dict):
            partes = []
            for campo, par in cambios.items():
                if isinstance(par, list) and len(par) == 2:
                    partes.append(_cambio_campo(campo, par[0], par[1], nombres))
            lista = _lista(partes)
        else:
            lista = _limpio(detalle)
        if en_mov:
            return _punto("Lo corrigió" + (f": {lista}" if lista else ""))
        que = _con_articulo_definido(_descripcion_mov(mov)) if mov else "un movimiento"
        return _punto(f"Corrigió {que}" + (f": {lista}" if lista else ""))
    if accion == "anular":
        motivo = _limpio(detalle, 160)
        if en_mov:
            return _punto("Lo anuló" + (f". Motivo: «{motivo}»" if motivo else ""))
        que = _con_articulo_definido(_descripcion_mov(mov)) if mov else "un movimiento"
        return _punto(f"Anuló {que}" + (f". Motivo: «{motivo}»" if motivo else ""))
    if accion == "restaurar":
        if en_mov:
            return "Lo restauró: volvió a contar."
        que = _con_articulo_definido(_descripcion_mov(mov)) if mov else "un movimiento"
        return _punto(f"Restauró {que}, que estaba anulado")
    if accion in ("enlazar_gasto_fijo", "soltar_gasto_fijo"):
        texto = _limpio(detalle, 160)
        if en_mov:
            return _punto(texto or ("Lo enlazó con un gasto fijo" if accion.startswith("enlazar")
                                    else "Lo soltó de su gasto fijo"))
        que = _con_articulo_definido(_descripcion_mov(mov)) if mov else "un gasto"
        if accion == "enlazar_gasto_fijo":
            return _punto(f"Marcó {que} como {texto[:1].lower() + texto[1:]}" if texto else f"Enlazó {que} con un gasto fijo")
        return _punto(f"Soltó {que} de su gasto fijo" + (f" ({texto[:1].lower() + texto[1:]})" if texto else ""))
    return _generica(accion, "movimiento", detalle)


def _frase_caja(accion: str, detalle: str, entidad_id: Any) -> str:
    d = detalle or ""
    if accion == "base_caja":
        m = re.match(r"(\d{4}-\d{2}-\d{2})\s+base\s+(-?\d+)(.*)", d, re.S)
        if m:
            resto = _limpio(_fechas_en_palabras(m.group(3).strip(" .;,")), 160)
            resto = re.sub(r"(-?\d{4,})", lambda x: _pesos(x.group(1)), resto)
            return _punto(f"Guardó la base de la caja del {dia(m.group(1))}: {_pesos(m.group(2))}"
                          + (f" ({resto})" if resto else ""))
    if accion == "cerrar_caja":
        m = re.match(r"(\d{4}-\d{2}-\d{2})\s+contado\s+(-?\d+)\s+esperado\s+(-?\d+)\s+diferencia\s+(-?\d+)(.*)", d, re.S)
        if m:
            dif = int(m.group(4))
            cuadre = "cuadró" if dif == 0 else (f"sobraron {_pesos(dif)}" if dif > 0 else f"faltaron {_pesos(-dif)}")
            resto = _limpio(m.group(5).strip(" .;,"), 160)
            return _punto(f"Cerró la caja del {dia(m.group(1))}: contó {_pesos(m.group(2))} y el programa esperaba "
                          f"{_pesos(m.group(3))}; {cuadre}" + (f". {resto}" if resto else ""))
        m = re.match(r"(\d{4}-\d{2}-\d{2})(.*)", d, re.S)
        if m:
            return _punto(f"Cerró la caja del {dia(m.group(1))}" + (f": {_limpio(m.group(2).strip(' .:;'))}"
                                                                    if m.group(2).strip(" .:;") else ""))
    if accion == "reabrir_caja":
        m = re.match(r"(\d{4}-\d{2}-\d{2})(.*)", d, re.S)
        if m:
            resto = m.group(2).strip(" .:;")
            resto = re.sub(r"contado\s+(-?\d+)", lambda x: f"contado {_pesos(x.group(1))}", resto)
            resto = re.sub(r"esperado\s+(-?\d+)", lambda x: f"esperado {_pesos(x.group(1))}", resto)
            resto = re.sub(r"diferencia\s+(-?\d+)", lambda x: f"diferencia {_pesos(x.group(1))}", resto)
            return _punto(f"Reabrió la caja del {dia(m.group(1))}" + (f". {_limpio(resto, 200)}" if resto else ""))
    if accion in ("cerrar_mes", "reabrir_mes"):
        verbo = "Cerró" if accion == "cerrar_mes" else "Reabrió"
        texto = _limpio(d, 220)
        mes = _mes_de(entidad_id)
        if texto and mes and texto.lower().startswith(mes.lower()):
            texto = texto[len(mes):].lstrip(" .")
        return _punto(f"{verbo} el mes de {mes or 'un mes'}" + (f". {texto}" if texto else ""))
    if accion == "comparar_reporte":
        m = re.match(r"(\d{4}-\d{2}-\d{2})\s*(.*?):\s*(.*)", d, re.S)
        if m:
            archivo = m.group(2).strip()
            return _punto(f"Comparó la caja del {dia(m.group(1))} con el reporte de Certipostal"
                          + (f" «{archivo}»" if archivo and archivo != "reporte" else "") + f": {_limpio(m.group(3))}")
    if accion == "observacion_reporte":
        m = re.match(r"(\d{4}-\d{2}-\d{2}):\s*(.*)", d, re.S)
        if m:
            texto = m.group(2).strip()
            if texto in ("(sin observación)", ""):
                return _punto(f"Borró la observación de la comparación con Certipostal del {dia(m.group(1))}")
            return _punto(f"Escribió una observación en la comparación con Certipostal del {dia(m.group(1))}: "
                          f"«{_limpio(texto, 160)}»")
    if accion == "quitar_comparacion":
        m = re.match(r"(\d{4}-\d{2}-\d{2}):\s*(?:se quitó el reporte\s*)?(.*)", d, re.S)
        if m:
            return _punto(f"Quitó el reporte de Certipostal del {dia(m.group(1))}"
                          + (f" {_limpio(m.group(2))}" if m.group(2).strip() else ""))
    if accion == "agregar_del_reporte":
        m = re.match(r"(\d{4}-\d{2}-\d{2}):\s*(.*)", d, re.S)
        if m:
            return _punto(f"Agregó a la caja del {dia(m.group(1))} las guías que faltaban del reporte de Certipostal: "
                          f"{_limpio(m.group(2))}")
    return _generica(accion, "cierre", detalle)


def _mes_de(entidad_id: Any) -> str:
    try:
        n = int(entidad_id)
        anio, mes = divmod(n, 100)
        if 1 <= mes <= 12 and 2000 <= anio <= 2099:
            return f"{MESES[mes - 1]} de {anio}"
    except (TypeError, ValueError):
        pass
    return ""


def _frase_sesion(accion: str, detalle: str, entidad_id: Any, nombres: dict) -> str:
    d = detalle or ""
    equipo = _equipo(d)
    sufijo = f" {equipo}" if equipo else ""
    usuario = nombres.get("usuarios", {}).get(entidad_id) if entidad_id is not None else None
    if accion == "iniciar_sesion":
        return f"Entró al programa{sufijo}."
    if accion == "cerrar_sesion":
        return "Salió del programa."
    if accion == "inicio_fallido":
        m = re.match(r"«(.*?)»", d)
        escrito = m.group(1) if m else ""
        if entidad_id is not None:
            return _punto(f"Intento de entrar con una contraseña equivocada para el usuario «{escrito}»{sufijo}")
        return _punto(f"Intento de entrar con el usuario «{escrito}», que no existe{sufijo}")
    if accion == "cambio_de_persona":
        m = re.match(r"antes estaba (.*?)(?: \((.*?)\))?;", d)
        antes = m.group(1) if m else ""
        return _punto(f"Entró en lugar de {antes} (cambio de persona){sufijo}" if antes
                      else f"Entró con «Cambiar de persona»{sufijo}")
    if accion == "primer_uso":
        return "Creó la cuenta de la administradora: primer uso del programa."
    if accion == "cambiar_clave":
        return "Cambió su contraseña."
    if accion == "restablecer_clave_pedido":
        m = re.search(r"usuario «(.*?)» que no existe", d)
        if m:
            return _punto(f"Pidieron restablecer la contraseña del usuario «{m.group(1)}», que no existe{sufijo}")
        return _punto(f"Pidieron restablecer la contraseña de {usuario or 'un usuario'}{sufijo}: el código quedó en "
                      "el archivo de la carpeta de datos")
    if accion == "restablecer_clave_fallido":
        motivo = "vencido o no pedido" if "vencido" in d else "equivocado"
        return _punto(f"Código {motivo} al restablecer la contraseña de {usuario or 'un usuario'}{sufijo}")
    if accion == "restablecer_clave":
        return _punto(f"Restableció la contraseña de {usuario or 'un usuario'} con el código del archivo{sufijo}")
    if accion == "clave_equivocada":
        return _punto("Escribió una contraseña equivocada " + (_limpio(d, 120) or "al confirmar una acción"))
    return _generica(accion, "usuario", detalle)


_NOMBRE_DE_COPIA = re.compile(r"contabilidad_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})_[a-z][a-z-]*?(?:_\d+)?\.db")


def _copia_por_fecha(nombre: str) -> str:
    """«contabilidad_20261205_080000_manual.db» -> «del 5 dic 2026, 8:00 a. m.», como la lista de copias (revision
    RCO-07: el nombre del archivo no es lenguaje de la oficina). Otro nombre queda tal cual."""
    m = _NOMBRE_DE_COPIA.fullmatch((nombre or "").strip())
    if not m:
        return nombre
    try:
        return "del " + marca_tiempo(datetime(*(int(g) for g in m.groups())))
    except ValueError:
        return nombre


def _antes_se_guardo(parte: str) -> str:
    """«antes se guardó contabilidad_…_antes-de-restaurar.db» -> «antes se guardó la copia del 7 dic 2026, …»."""
    m = re.fullmatch(r"antes se guardó (\S+\.db)", parte)
    if not m:
        return parte
    fecha = _copia_por_fecha(m.group(1))
    return f"antes se guardó la copia {fecha}" if fecha != m.group(1) else parte


def _frase_copias(accion: str, detalle: str) -> str:
    d = detalle or ""
    if accion == "copia_manual":
        return "Hizo una copia de seguridad."
    if accion == "copia_fallida":
        que, _, porque = d.partition(": ")
        que = que or "copia de seguridad"
        articulo = "la" if que.startswith(("copia", "segunda")) else "una"
        return _punto(f"Falló {articulo} {que}" + (f": {_limpio(porque, 200)}" if porque else ""))
    if accion == "carpeta_copias":
        if d.startswith("sin segunda copia"):
            m = re.search(r"antes «(.*?)»", d)
            return _punto("Dejó de guardar la segunda copia" + (f" (estaba en {m.group(1)})" if m else ""))
        m = re.match(r"«(.*?)»(?: \(antes «(.*?)»\))?", d)
        if m:
            return _punto(f"Eligió dónde guardar la segunda copia: {m.group(1)}"
                          + (f" (antes, {m.group(2)})" if m.group(2) else ""))
    if accion == "recuperar_copia":
        partes = d.split("; ")
        principal = partes[0]
        extras = [p for p in partes[1:] if p]
        deshacer = "para deshacer la anterior" in extras
        # al deshacer, cual copia se habia puesto (revision RCO-11)
        puesta = next((p[len("que había puesto "):] for p in extras if p.startswith("que había puesto ")), "")
        extras = [p for p in extras if p != "para deshacer la anterior" and not p.startswith("que había puesto ")]
        extras = [_antes_se_guardo(p) for p in extras]
        deshizo = (f"Deshizo la recuperación de la copia de seguridad {_copia_por_fecha(_limpio(puesta, 120))}" if puesta
                   else "Deshizo la recuperación de una copia de seguridad")
        m = re.match(r"(.*?):\s*([\d.]+)\s+movimientos(?: hasta el (\d{4}-\d{2}-\d{2}))?", principal)
        if m:
            cuantos = f"{m.group(2)} {'movimiento' if m.group(2) == '1' else 'movimientos'}" \
                      + (f" hasta el {dia(m.group(3))}" if m.group(3) else "")
            texto = (f"{deshizo}: los datos volvieron a como estaban, con {cuantos}"
                     if deshacer else f"Recuperó la copia de seguridad {_copia_por_fecha(m.group(1))}, con {cuantos}")
        elif deshacer:
            texto = deshizo
        else:
            texto = f"Recuperó una copia de seguridad: {_limpio(principal)}"
        return _punto(texto + (f" ({'; '.join(extras)})" if extras else ""))
    if accion == "descargar_copia":
        return _punto(f"Descargó la copia de seguridad {_copia_por_fecha(_limpio(d, 120))}" if d
                      else "Descargó una copia de seguridad")
    if accion == "descargar_paquete":
        return "Descargó todos los datos y los soportes en un archivo."
    return _generica(accion, "copia", detalle)


def _frase_config(accion: str, entidad: str, detalle: str, entidad_id: Any, nombres: dict) -> str:
    d = detalle or ""
    if accion == "configurar":
        if d in ("", "sin cambios"):
            return "Guardó la configuración sin cambios."
        return _punto(f"Cambió la configuración: {_limpio(_claves_en_palabras(d), 260)}")
    if entidad == "categoria":
        m = re.match(r"(.*?)\s*\((activa|inactiva)\)$", d)
        if accion == "crear":
            return _punto(f"Creó la categoría {d}")
        if m:
            return _punto(f"Cambió la categoría {m.group(1)} ({m.group(2)})")
        return _punto(f"Cambió la categoría {d}" if d else "Cambió una categoría")
    if entidad == "regla":
        if accion == "reaplicar_regla":
            datos = _json(d) or {}
            if isinstance(datos, dict) and datos.get("patron"):
                return _punto(f"Aplicó la regla «{datos.get('patron')}» a {datos.get('n', 0)} gastos por "
                              f"{_pesos(datos.get('total', 0))}: quedaron en {datos.get('categoria', '')}")
        partes = re.split(r"\s*(?:→|->)\s*", d, maxsplit=1)
        if accion in ("crear", "crear_regla") and len(partes) == 2:
            return _punto(f"Creó la regla: lo que diga «{partes[0]}» va a {partes[1]}")
        if accion in ("borrar", "quitar_regla") and len(partes) == 2:
            return _punto(f"Quitó la regla «{partes[0]}» de {partes[1]}")
        return _generica(accion, entidad, detalle)
    if entidad == "usuario":
        if accion == "crear":
            return _punto(f"Creó el usuario «{d}»" if d else "Creó un usuario")
        if accion == "editar":
            m = re.match(r"(\S+)(?:\s+\((.*)\))?$", d)
            if m:
                return _punto(f"Cambió el usuario «{m.group(1)}»" + (f": {m.group(2)}" if m.group(2) else ""))
    if entidad == "gasto_fijo":
        if accion == "crear":
            return _punto(f"Creó el gasto fijo {d}")
        if accion == "editar":
            return _punto(f"Cambió el gasto fijo {d}")
        if accion == "borrar":
            return _punto(f"Quitó el gasto fijo {d}")
    if entidad == "puesta_en_marcha":
        if accion == "puesta_en_marcha_paso":
            m = re.match(r"(.*?):\s*(hecho|pendiente)", d)
            if m:
                return _punto(f"Marcó como {m.group(2)} el paso «{m.group(1)}» de la puesta en marcha")
        if accion == "puesta_en_marcha_ocultar":
            return "Ocultó la puesta en marcha de Inicio."
        if accion == "puesta_en_marcha_mostrar":
            return "Volvió a mostrar la puesta en marcha en Inicio."
    return _generica(accion, entidad, detalle)


def _soporte(detalle: str) -> dict | None:
    """Partes del detalle de un soporte (adjuntos.py): «factura.jpg (movimiento 41, día AAAA-MM-DD, cliente 30, huella
    …)», con «-» donde no hay movimiento o día. {nombre, movimiento, dia, cliente} o None si no tiene esa forma."""
    m = re.match(r"(.+?) \((movimiento [^,()]*,.*)\)\s*$", detalle or "", flags=re.S)
    if not m:
        return None
    resto = m.group(2)
    mov = re.search(r"movimiento (\d+)", resto)
    fecha = re.search(r"día (\d{4}-\d{2}-\d{2})", resto)
    cliente = re.search(r"cliente (\d+)", resto)
    return {"nombre": m.group(1).strip() or "sin nombre", "movimiento": int(mov.group(1)) if mov else None,
            "dia": fecha.group(1) if fecha else None, "cliente": int(cliente.group(1)) if cliente else None}


# Cartera depurada (services/cartera.py): el detalle ya es una frase; aquí va el comienzo y se le quita el lote del
# final («Lote E20261207-1a2b3c4d.»: letra, fecha y código; los de antes, «Lote 12.»). Sirve para deshacer y a la
# persona no le dice nada.
_LOTE_AL_FINAL = re.compile(r"\s*Lote [\w-]+\.?\s*$")
_FRASES_CARTERA = {
    "enlazar_pagos": "Unió créditos con los pagos que ya estaban registrados",
    "deshacer_enlace": "Deshizo la unión de créditos con sus pagos",
    "asignar_cliente": "Puso créditos sin cliente a nombre de un cliente",
    "quitar_cliente": "Deshizo una asignación de cliente",
    "deshacer_pagados": "Deshizo «dar por pagados»",
    "marcar_cartera_depurada": "Marcó la cartera como depurada",
}
# Campos de un cliente (terceros.CAMPOS) en palabras, para «Cambió el teléfono y la dirección del cliente …»
_CAMPOS_CLIENTE = {"nombre": "el nombre", "tipo": "el tipo", "documento": "el documento", "telefono": "el teléfono",
                   "correo": "el correo", "direccion": "la dirección", "notas": "las notas"}


def _frase_cartera(accion: str, detalle: str, entidad_id: Any, nombres: dict) -> str:
    texto = _LOTE_AL_FINAL.sub("", detalle or "")
    texto = _limpio(re.sub(r"^hasta (\d)", r"hasta el \1", _fechas_en_palabras(texto)), 300)
    texto = re.sub(r"^(hasta el [^:]+):", r"\1,", texto)
    inicio = _FRASES_CARTERA[accion]
    cliente = nombres.get("terceros", {}).get(entidad_id) if entidad_id else None
    if accion == "asignar_cliente" and cliente:
        inicio = f"Puso créditos sin cliente a nombre de {cliente}"
    if not texto:
        return _punto(inicio)
    return _punto(f"{inicio}: {texto[:1].lower()}{texto[1:]}")


def _frase_cliente(accion: str, detalle: str, entidad_id: Any, nombres: dict) -> str:
    cliente = nombres.get("terceros", {}).get(entidad_id) if entidad_id else None
    if accion in ("crear", "borrar"):
        nombre = _limpio(detalle, 120) or cliente or ""
        return _punto(f"{'Creó' if accion == 'crear' else 'Borró'} el cliente {nombre}".rstrip())
    datos = _json(detalle)
    campos = _lista([_CAMPOS_CLIENTE.get(k, k) for k in datos]) if isinstance(datos, dict) else ""
    quien = f"del cliente {cliente}" if cliente else "de un cliente"
    if accion == "editar":
        return _punto(f"Cambió {campos or 'los datos'} {quien}")
    return _punto(f"Copió del reporte de Certipostal {campos or 'datos'} {quien}")


def _frase_otros(accion: str, entidad: str, detalle: str, entidad_id: Any, nombres: dict) -> str | None:
    d = detalle or ""
    if entidad == "cartera" and accion in _FRASES_CARTERA:
        return _frase_cartera(accion, d, entidad_id, nombres)
    if entidad in ("tercero", "cliente") and accion in ("crear", "editar", "borrar", "copiar_del_reporte"):
        return _frase_cliente(accion, d, entidad_id, nombres)
    if accion == "saldar_historico":
        m = re.match(r"hasta (\d{4}-\d{2}-\d{2}):\s*(\d+)\s+créditos?", d)
        cliente = nombres.get("terceros", {}).get(entidad_id) if entidad_id else None
        if m:
            n = int(m.group(2))
            cuantos = f"{'pagado' if n == 1 else 'pagados'} {_cuantos(n)} {'crédito' if n == 1 else 'créditos'}"
            return _punto(f"Dio por {cuantos}" + (f" de {cliente}" if cliente else "") + f" hasta el {dia(m.group(1))}")
    if accion == "unificar":
        ids = _json(d)
        cliente = nombres.get("terceros", {}).get(entidad_id) if entidad_id else None
        n = len(ids) if isinstance(ids, list) else 0
        return _punto(f"Unificó {n + 1 if n else 'varios'} clientes repetidos en uno solo"
                      + (f": {cliente}" if cliente else ""))
    if entidad == "cuenta":
        cuenta = nombres.get("cuentas", {}).get(entidad_id)
        if accion == "saldo_inicial":
            return _punto(f"Cambió el saldo inicial de {_limpio(d, 200)}")
        if accion == "crear":
            return _punto(f"Creó la cuenta {d or cuenta or ''}")
        if accion == "editar":
            datos = _json(d)
            nombre = (datos or {}).get("nombre") if isinstance(datos, dict) else None
            return _punto(f"Cambió los datos de la cuenta {nombre or cuenta or ''}".rstrip())
        if accion in ("activar", "desactivar"):
            return _punto(f"{'Activó' if accion == 'activar' else 'Desactivó'} la cuenta {cuenta or _limpio(d, 80)}")
        if accion == "verificar_saldo":
            return _punto(f"Verificó el saldo de {cuenta or 'una cuenta'}" + (f": {_limpio(_fechas_en_palabras(d))}"
                                                                              if d else ""))
        if accion == "ajustar_saldo_cuadre":
            return _punto(f"Ajustó el saldo de {cuenta or 'la caja'} al último cuadre"
                          + (f": {_limpio(_fechas_en_palabras(d))}" if d else ""))
        if accion == "saldo_punto_partida":
            return _punto(f"Fijó un nuevo saldo inicial para {cuenta or 'una cuenta'}"
                          + (f": {_limpio(_fechas_en_palabras(d))}" if d else ""))
        return _generica(accion, entidad, detalle)
    if entidad == "adjunto" and accion in ("subir", "borrar"):
        s = _soporte(d)
        if s is None:
            return _punto(f"{'Agregó' if accion == 'subir' else 'Borró'} un soporte: {_limpio(d)}")
        if s["movimiento"]:
            donde = "un movimiento" + (f" del {dia(s['dia'])}" if s["dia"] else "")
        elif s["dia"]:
            donde = f"la caja del {dia(s['dia'])}"
        elif s["cliente"]:
            cliente = nombres.get("terceros", {}).get(s["cliente"])
            donde = f"los documentos de {cliente or 'un cliente'}"
        else:
            donde = ""
        if accion == "subir":
            return _punto(f"Agregó el soporte «{s['nombre']}»" + (f" a {donde}" if donde else ""))
        return _punto(f"Borró el soporte «{s['nombre']}»" + (f" de {donde}" if donde else "")
                      + "; quedó en la papelera de la carpeta de datos")
    if entidad == "importacion" or accion in ("importar", "deshacer_importacion", "reemplazar_dias"):
        if accion == "importar":
            return _punto(f"Importó el libro de Excel «{d}»" if d else "Importó un libro de Excel")
        if accion == "deshacer_importacion":
            datos = _json(d)
            if isinstance(datos, dict):
                n, dias_ = datos.get("movimientos", 0), datos.get("dias", 0)
                return _punto(f"Deshizo una importación de Excel: {'se quitó' if n == 1 else 'se quitaron'} "
                              f"{_cuantos(n)} {'movimiento' if n == 1 else 'movimientos'} de {_cuantos(dias_)} "
                              f"{'día' if dias_ == 1 else 'días'}")
            return _punto("Deshizo una importación de Excel")
        if accion == "reemplazar_dias":
            return _punto(f"Al importar reemplazó {_limpio(d)}" if d else "Al importar reemplazó días")
    if entidad == "gastos" or accion in ("clasificar", "deshacer_clasificacion"):
        datos = _json(d) or {}
        if accion == "clasificar" and isinstance(datos, dict):
            n = datos.get("n", 0)
            texto = (f"Clasificó {_cuantos(n)} {'gasto' if n == 1 else 'gastos'} por {_pesos(datos.get('total', 0))} en "
                     f"{datos.get('categoria', 'otra categoría')}")
            if datos.get("tercero"):
                texto += f", pagados a {datos['tercero']}"
            return _punto(texto)
        if accion == "deshacer_clasificacion" and isinstance(datos, dict):
            n = datos.get("restaurados", 0)
            texto = (f"Deshizo una clasificación de gastos: {_cuantos(n)} {'gasto volvió' if n == 1 else 'gastos volvieron'} "
                     "a su categoría anterior")
            # la regla que se creó con «Recordar para los próximos» se quita con el deshacer (gastos.deshacer):
            # la línea lo dice, porque la de «Creó la regla…» sigue en el historial (QA1-administradora-17)
            if datos.get("regla_borrada"):
                texto += " y se quitó la regla que se había creado con ella"
            return _punto(texto)
    return None


def frase(fila: dict, mov: dict | None = None, nombres: dict | None = None, en_movimiento: bool = False) -> str:
    """Frase en espanol de una fila de la bitacora (sin la persona ni la hora). Nunca lanza error."""
    nombres = nombres or {}
    accion = str(fila.get("accion") or "")
    entidad = str(fila.get("entidad") or "")
    detalle = fila.get("detalle")
    detalle = "" if detalle is None else str(detalle)
    entidad_id = fila.get("entidad_id")
    try:
        if entidad == "movimiento":
            return _frase_movimiento(accion, detalle, mov, nombres, en_movimiento)
        if entidad == "adjunto" and en_movimiento and accion in ("subir", "borrar"):
            s = _soporte(detalle)
            return _punto(f"{'Agregó' if accion == 'subir' else 'Borró'} el soporte "
                          f"«{s['nombre'] if s else 'sin nombre'}»")
        tema = tema_de(fila)
        if tema == "caja":
            return _frase_caja(accion, detalle, entidad_id)
        if tema == "ingresos":
            return _frase_sesion(accion, detalle, entidad_id, nombres)
        if tema == "copias":
            return _frase_copias(accion, detalle)
        otra = _frase_otros(accion, entidad, detalle, entidad_id, nombres)
        if otra:
            return otra
        if tema == "configuracion":
            return _frase_config(accion, entidad, detalle, entidad_id, nombres)
        return _generica(accion, entidad, detalle)
    except Exception:       # una frase rara nunca debe romper el historial
        return _generica(accion, entidad, detalle)


# ---------------------------------------------------------------------------------------------------------------------
# Enlaces
# ---------------------------------------------------------------------------------------------------------------------
_SECCION_DE_CLAVE = (("permisos_cajero", "usuarios"), ("aviso_", "avisos"), ("cartera_plazo", "avisos"),
                     ("texto_recordatorio", "avisos"), ("carpeta_escaneos", "escaner"), ("denominaciones", "escaner"),
                     ("pistola", "escaner"), ("respaldo", "copias"), ("comprobante_automatico", "avisos"))


def enlace(fila: dict, mov: dict | None = None) -> dict | None:
    """{"url", "texto"} de la pantalla donde se ve lo que cambio, o None."""
    accion, entidad = fila.get("accion") or "", fila.get("entidad") or ""
    detalle, eid = fila.get("detalle") or "", fila.get("entidad_id")
    if entidad == "movimiento":
        if mov and mov.get("fecha"):
            return {"url": f"/caja/{mov['fecha']}?movimiento={mov['id']}", "texto": "Ver en la caja"}
        return None
    tema = tema_de(fila)
    if tema == "caja":
        if entidad == "mes" or accion in ("cerrar_mes", "reabrir_mes"):
            try:
                anio, mes = divmod(int(eid), 100)
                if 1 <= mes <= 12:
                    return {"url": f"/caja/mes/{anio:04d}-{mes:02d}", "texto": "Ver el mes"}
            except (TypeError, ValueError):
                return None
            return None
        m = _FECHA.match(detalle)
        if m:
            return {"url": f"/caja/{m.group(0)}", "texto": "Ver la caja"}
        return None
    if accion in ("saldar_historico", "dar_por_pagados", "deshacer_pagados") and eid is not None:
        return {"url": f"/cartera?cliente={eid}", "texto": "Ver la cartera"}
    if entidad == "cartera" and accion in _FRASES_CARTERA:
        return {"url": "/cartera" + (f"?cliente={eid}" if eid is not None else ""), "texto": "Ver la cartera"}
    if entidad in ("tercero", "cliente") and accion == "borrar":
        return None                                  # el cliente ya no existe
    if entidad in ("tercero", "cliente") and eid is not None:
        return {"url": f"/clientes?id={eid}", "texto": "Ver el cliente"}
    if entidad == "cuenta" and eid is not None:
        return {"url": f"/cuentas?cuenta={eid}", "texto": "Ver la cuenta"}
    if entidad == "adjunto":
        m = re.search(r"día (\d{4}-\d{2}-\d{2})", detalle)
        return {"url": f"/caja/{m.group(1)}", "texto": "Ver la caja"} if m else None
    if tema == "importar":
        return {"url": "/importar", "texto": "Ver las importaciones"}
    if tema == "copias":
        return {"url": "/configuracion/copias", "texto": "Ver las copias"}
    if entidad == "gastos" or accion in ("clasificar", "deshacer_clasificacion", "reaplicar_regla"):
        return {"url": "/movimientos/clasificar", "texto": "Ver los gastos"}
    if tema == "configuracion":
        if entidad == "usuario":
            return {"url": "/configuracion/usuarios", "texto": "Ver los usuarios"}
        if entidad in ("categoria", "regla"):
            return {"url": "/configuracion/categorias", "texto": "Ver las categorías"}
        if entidad == "gasto_fijo":
            return {"url": "/configuracion/gastos-fijos", "texto": "Ver los gastos fijos"}
        if entidad == "puesta_en_marcha":
            return {"url": "/", "texto": "Ver la puesta en marcha"}
        if accion == "configurar":
            for prefijo, seccion in _SECCION_DE_CLAVE:
                if prefijo in detalle:
                    return {"url": f"/configuracion/{seccion}", "texto": "Ver la configuración"}
            return {"url": "/configuracion/negocio", "texto": "Ver la configuración"}
    return None


# ---------------------------------------------------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------------------------------------------------
def _cargar_nombres(conn: sqlite3.Connection, filas: list[dict]) -> tuple[dict, dict]:
    """Movimientos de las filas y nombres de cuentas, categorias, clientes y usuarios, en pocas consultas."""
    ids_mov = {f["entidad_id"] for f in filas if f.get("entidad") == "movimiento" and f.get("entidad_id")}
    movs: dict[int, dict] = {}
    if ids_mov:
        lista = sorted(ids_mov)
        for i in range(0, len(lista), 500):
            parte = lista[i:i + 500]
            for m in db.filas(conn, f"""
                    SELECT m.id, m.fecha, m.tipo, m.valor, m.es_credito, m.guia, m.anulado,
                           c.clave AS categoria_clave, c.nombre AS categoria, t.nombre AS tercero,
                           cu.nombre AS cuenta, cd.nombre AS cuenta_destino
                    FROM movimientos m
                    LEFT JOIN categorias c ON c.id = m.categoria_id
                    LEFT JOIN terceros t ON t.id = m.tercero_id
                    LEFT JOIN cuentas cu ON cu.id = m.cuenta_id
                    LEFT JOIN cuentas cd ON cd.id = m.cuenta_destino_id
                    WHERE m.id IN ({','.join('?' * len(parte))})""", parte):
                movs[m["id"]] = m
    nombres: dict[str, dict] = {"cuentas": {}, "categorias": {}, "terceros": {}, "usuarios": {}}
    nombres["cuentas"] = {r["id"]: r["nombre"] for r in db.filas(conn, "SELECT id, nombre FROM cuentas")}
    nombres["categorias"] = {r["id"]: r["nombre"] for r in db.filas(conn, "SELECT id, nombre FROM categorias")}
    nombres["usuarios"] = {r["id"]: r["nombre"] for r in db.filas(conn, "SELECT id, nombre FROM usuarios")}
    ids_ter: set[int] = set()
    for f in filas:
        if f.get("entidad") in ("tercero", "cliente", "cartera") and f.get("entidad_id"):
            ids_ter.add(f["entidad_id"])
        if f.get("entidad") == "movimiento" and f.get("accion") == "editar":
            cambios = _json(f.get("detalle"))
            if isinstance(cambios, dict) and isinstance(cambios.get("tercero_id"), list):
                ids_ter.update(v for v in cambios["tercero_id"] if isinstance(v, int))
    if ids_ter:
        lista = sorted(ids_ter)
        nombres["terceros"] = {r["id"]: r["nombre"] for r in db.filas(
            conn, f"SELECT id, nombre FROM terceros WHERE id IN ({','.join('?' * len(lista))})", lista)}
    return movs, nombres


def persona_de(fila: dict) -> str:
    if fila.get("usuario"):
        return fila["usuario"]
    accion = fila.get("accion") or ""
    if accion in ("inicio_fallido", "restablecer_clave_pedido", "restablecer_clave_fallido", "restablecer_clave"):
        return "Sin entrar"
    if accion in ("copia_fallida",) or fila.get("usuario_id") is None:
        return "El programa"
    return "Usuario borrado"


def contar(conn: sqlite3.Connection, filas: list[dict], en_movimiento: bool = False) -> list[dict]:
    """Filas de la bitacora (con `usuario`) -> items para la pantalla."""
    movs, nombres = _cargar_nombres(conn, filas)
    salida = []
    for f in filas:
        mov = movs.get(f.get("entidad_id")) if f.get("entidad") == "movimiento" else None
        fh = str(f.get("fecha_hora") or "")
        try:
            momento = datetime.strptime(fh[:19], "%Y-%m-%d %H:%M:%S")
            hora = marca_tiempo(momento).split(", ", 1)[1]
        except ValueError:
            momento, hora = None, ""
        salida.append({
            "id": f.get("id"), "fecha_hora": fh, "fecha": fh[:10], "hora": hora,
            "cuando": marca_tiempo(fh) if fh else "", "usuario_id": f.get("usuario_id"),
            "usuario": persona_de(f), "accion": f.get("accion"), "entidad": f.get("entidad"),
            "entidad_id": f.get("entidad_id"), "tema": tema_de(f), "tema_texto": TEMAS.get(tema_de(f), "Otros"),
            "delicado": es_delicado(f), "frase": frase(f, mov, nombres, en_movimiento=en_movimiento),
            "enlace": None if en_movimiento else enlace(f, mov),
        })
    return salida


def _condiciones(desde: str | None, hasta: str | None, usuario_id: int | None, tema: str | None,
                 delicados: bool) -> tuple[str, list]:
    donde, params = [], []
    if desde:
        donde.append("b.fecha_hora >= ?")
        params.append(f"{desde} 00:00:00")
    if hasta:
        siguiente = (date.fromisoformat(hasta) + timedelta(days=1)).isoformat()
        donde.append("b.fecha_hora < ?")
        params.append(f"{siguiente} 00:00:00")
    if usuario_id is not None:
        if usuario_id == 0:
            donde.append("b.usuario_id IS NULL")
        else:
            donde.append("b.usuario_id = ?")
            params.append(usuario_id)
    if tema and tema in TEMAS:
        sql, p = _sql_tema(tema)
        donde.append(sql)
        params += p
    if delicados:
        sql, p = _sql_delicados()
        donde.append(sql)
        params += p
    return (" WHERE " + " AND ".join(donde)) if donde else "", params


POR_PAGINA = 100


def consultar(conn: sqlite3.Connection, *, desde: str | None = None, hasta: str | None = None,
              usuario_id: int | None = None, tema: str | None = None, delicados: bool = False, pagina: int = 1,
              por_pagina: int = POR_PAGINA) -> dict:
    """Una pagina del historial, lo mas reciente primero: {items, pagina, hay_mas, personas, temas}."""
    donde, params = _condiciones(desde, hasta, usuario_id, tema, delicados)
    pagina = max(1, int(pagina or 1))
    filas = db.filas(conn, f"""SELECT b.*, u.nombre AS usuario FROM bitacora b
                               LEFT JOIN usuarios u ON u.id = b.usuario_id{donde}
                               ORDER BY b.id DESC LIMIT ? OFFSET ?""",
                     (*params, por_pagina + 1, (pagina - 1) * por_pagina))
    hay_mas = len(filas) > por_pagina
    filas = filas[:por_pagina]
    personas = db.filas(conn, """SELECT id, nombre, rol, activo FROM usuarios ORDER BY activo DESC, nombre""")
    return {"items": contar(conn, filas), "pagina": pagina, "hay_mas": hay_mas, "por_pagina": por_pagina,
            "personas": personas, "temas": [{"clave": k, "nombre": v} for k, v in TEMAS.items()]}


def historia_de_movimiento(conn: sqlite3.Connection, movimiento_id: int) -> list[dict]:
    """Lo que paso con un movimiento, del mas viejo al mas nuevo: [{fecha_hora, cuando, usuario, frase}]."""
    filas = db.filas(conn, """SELECT b.*, u.nombre AS usuario FROM bitacora b
                              LEFT JOIN usuarios u ON u.id = b.usuario_id
                              WHERE (b.entidad = 'movimiento' AND b.entidad_id = ?)
                                 OR (b.entidad = 'adjunto' AND b.accion IN ('subir', 'borrar') AND b.detalle LIKE ?)
                              ORDER BY b.id""", (movimiento_id, f"%(movimiento {int(movimiento_id)},%"))
    items = contar(conn, filas, en_movimiento=True)
    return [{"fecha_hora": i["fecha_hora"], "cuando": i["cuando"], "usuario": i["usuario"], "frase": i["frase"],
             "delicado": i["delicado"]} for i in items]


def excel(conn: sqlite3.Connection, *, desde: str | None = None, hasta: str | None = None,
          usuario_id: int | None = None, tema: str | None = None, delicados: bool = False,
          limite: int = 50000) -> bytes:
    """Libro de Excel con el historial filtrado (todas las filas, hasta `limite`).

    Cada texto pasa por exporters.excel.celda (revision RCO-02): sin los caracteres de control que Excel no acepta (una
    descripcion con uno tumbaba la exportacion, y la bitacora no se borra) y nunca como formula (un nombre o una
    descripcion que empieza por = + - @ queda como texto)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    from ..exporters.excel import celda

    donde, params = _condiciones(desde, hasta, usuario_id, tema, delicados)
    filas = db.filas(conn, f"""SELECT b.*, u.nombre AS usuario FROM bitacora b
                               LEFT JOIN usuarios u ON u.id = b.usuario_id{donde}
                               ORDER BY b.id DESC LIMIT ?""", (*params, limite))
    items = contar(conn, filas)
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Historial de cambios"
    for col, texto in enumerate(("Fecha", "Hora", "Persona", "Tema", "Qué pasó", "Delicado"), start=1):
        celda(hoja, 1, col, texto).font = Font(bold=True)
    envolver = Alignment(wrap_text=True, vertical="top")
    for n, i in enumerate(items, start=2):
        try:
            fecha = date.fromisoformat(i["fecha"])
        except (TypeError, ValueError):
            fecha = str(i["fecha"] or "")
        celda(hoja, n, 1, fecha).number_format = "DD/MM/YYYY"
        for col, valor in enumerate((i["hora"], i["usuario"], i["tema_texto"], i["frase"],
                                     "Sí" if i["delicado"] else ""), start=2):
            c = celda(hoja, n, col, str(valor) if valor not in (None, "") else None)
            if col == 5:
                c.alignment = envolver
    for col, ancho in zip("ABCDEF", (12, 12, 24, 26, 110, 10)):
        hoja.column_dimensions[col].width = ancho
    hoja.freeze_panes = "A2"
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
