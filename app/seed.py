"""Datos iniciales: cuentas, categorias y reglas de categorizacion automatica.

Todo esto se puede cambiar despues desde Configuracion.

sembrar() corre al final de db.inicializar(), despues de las migraciones, y solo llena tablas vacias: lo que se
agregue o cambie aqui llega a las bases NUEVAS. Para las bases que ya existen hace falta ademas una migracion
(ver app/migraciones/__init__.py; ejemplo: categorias_de_fabrica en m0002_base_v2.py).
Las claves nuevas de config no se siembran: su valor por defecto esta en app/claves_config.py.
"""
from __future__ import annotations

import json
import sqlite3

from .db import get_config, set_config

CUENTAS = [
    # nombre, tipo, clave, atajo (la tecla en la caja; F4 es de Crédito), orden. El banco trae F5, la que la caja le
    # daba sola (R2-09): m0017_teclas_de_las_cuentas la guarda en las bases que ya existen.
    ("Efectivo (caja)", "efectivo", "efectivo", "F1", 1),
    ("Nequi 1", "digital", "nequi1", "F2", 2),
    ("Nequi 2", "digital", "nequi2", "F3", 3),
    ("Banco Caja Social", "banco", "banco", "F5", 4),
]

# clave, nombre, tipo, patrones (prioridad, [patrones]); '*' al final = prefijo
CATEGORIAS = [
    ("envios", "Envíos y guías", "ingreso", []),
    # «Pagos de créditos» y «Entregas a la propietaria»: nombres del glosario (decisiones 6 y 7); m0015_glosario_categorias
    # hace lo mismo en las bases que ya existen. Las palabras de las reglas se quedan: clasifican descripciones del banco.
    ("recaudo", "Pagos de créditos", "ingreso",
     [(10, ["pago credito*", "pago de credito*", "abono*", "recaudo*", "cancela credito*"])]),
    ("digitales", "Notificaciones digitales (WhatsApp / correo)", "ingreso",
     [(20, ["whatsapp*", "wasap*", "correo electronico*", "e-mail", "email", "notificacion digital*"])]),
    ("servicios", "Servicios y diligencias", "ingreso",
     [(30, ["acompanamiento*", "diligencia*", "tramite*", "instrumentos publicos", "radicacion*", "fotocopia*"])]),
    ("sobres", "Venta de sobres y empaques", "ingreso", [(40, ["sobre*", "empaque*"])]),
    ("otros_ingresos", "Otros ingresos", "ingreso", []),

    ("despachos", "Despachos y fletes", "egreso",
     [(30, ["despacho*", "flete*", "encomienda*", "transportadora*"])]),
    ("transporte", "Transporte y mensajería", "egreso",
     [(40, ["transp*", "taxi*", "bus", "buseta*", "pasaje*", "gasolina*", "parqueadero*", "mensajer*", "domicilio*", "moto*", "viatic*"])]),
    # v2 (F09): corresponsales sin reglas de fabrica; "prestamos" cambia de nombre (m0002_base_v2 hace lo mismo
    # en las bases que ya existen).
    ("corresponsales", "Corresponsales y mensajeros", "egreso", []),
    ("prestamos", "Préstamos y anticipos", "egreso",
     [(15, ["prestamo*", "presto", "prestado*"])]),
    ("cafeteria", "Cafetería y refrigerios", "egreso",
     [(5, ["agua en bolsa", "botellon*"]),
      (40, ["cafe*", "tinto*", "papas", "almuerzo*", "refrigerio*", "gaseosa*", "pan", "onces", "desayuno*", "comida*"])]),
    ("papeleria", "Papelería y suministros", "egreso",
     [(40, ["bolsa*", "sobre*", "papel*", "tinta*", "toner*", "cinta*", "embuelto*", "envuelto*", "resma*", "lapicero*", "marcador*", "sello*", "etiqueta*", "carpeta*", "impresion*", "fotocopia*"])]),
    ("servicios_publicos", "Servicios públicos e internet", "egreso",
     [(10, ["agua", "pago agua", "luz", "energia*", "internet*", "claro", "movistar", "tigo", "telefono*", "gas", "recarga*", "acueducto*", "empopasto*", "cedenar*"])]),
    ("arriendo", "Arriendo", "egreso", [(10, ["arriendo*", "alquiler*", "canon*"])]),
    ("impuestos", "Impuestos, tasas y gastos bancarios", "egreso",
     [(10, ["gmf", "4x1000", "4 x 1000", "cuota de manejo", "comision*", "industria y comercio", "ica", "sayco*", "acinpro*", "dian", "retencion*", "iva", "predial*", "camara de comercio*", "impuesto*"])]),
    ("honorarios", "Honorarios y asesorías", "egreso",
     [(10, ["contador*", "contadora*", "honorario*", "abogad*", "asesoria*"])]),
    ("propietaria", "Entregas a la propietaria", "egreso",
     [(20, ["eddis*", "edis", "envio dinero*", "envio de dinero*", "enviado*", "retiro*", "entrega*"])]),
    ("aseo", "Aseo y mantenimiento", "egreso",
     [(40, ["aseo*", "limpieza*", "mantenimiento*", "reparacion*", "ferreteria*", "jabon*", "escoba*", "trapero*"])]),
    ("personal", "Pagos a personal", "egreso",
     [(60, ["pago", "nomina*", "sueldo*", "quincena*", "salario*", "prima*", "liquidacion*", "auxilio*"])]),
    ("otros_gastos", "Otros gastos", "egreso", []),
]

DENOMINACIONES = [100000, 50000, 20000, 10000, 5000, 2000, 1000, 500, 200, 100, 50]

CONFIG_INICIAL = {
    "nombre_negocio": "Prontoenvíos",
    "descripcion_negocio": "Correo certificado · Punto Certipostal",
    "nit": "",
    "ciudad": "Pasto, Nariño",
    "denominaciones": json.dumps(DENOMINACIONES),
    "carpeta_escaneos": "",
    "respaldo_automatico": "si",
}


def sembrar(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM cuentas").fetchone()[0] == 0:
        for nombre, tipo, clave, atajo, orden in CUENTAS:
            conn.execute(
                "INSERT INTO cuentas(nombre, tipo, clave, atajo, orden) VALUES (?, ?, ?, ?, ?)",
                (nombre, tipo, clave, atajo, orden),
            )
    if conn.execute("SELECT COUNT(*) FROM categorias").fetchone()[0] == 0:
        for clave, nombre, tipo, grupos in CATEGORIAS:
            cur = conn.execute(
                "INSERT INTO categorias(clave, nombre, tipo) VALUES (?, ?, ?)", (clave, nombre, tipo)
            )
            cat_id = cur.lastrowid
            for prioridad, patrones in grupos:
                for patron in patrones:
                    conn.execute(
                        "INSERT INTO reglas(patron, categoria_id, prioridad) VALUES (?, ?, ?)",
                        (patron, cat_id, prioridad),
                    )
    for clave, valor in CONFIG_INICIAL.items():
        if get_config(conn, clave) is None:
            set_config(conn, clave, valor)
