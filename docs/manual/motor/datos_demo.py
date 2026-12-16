"""Datos de muestra para las capturas del manual: inventados, realistas y siempre los mismos.

Todo se crea por la API del programa, como lo haría una persona desde las pantallas (nunca con SQL a mano), en la
carpeta de datos de la corrida (salida\\_trabajo\\corrida-<n>\\datos, que se borra al terminar). Los archivos que la
oficina tendría en el computador (libros de Excel, el reporte de Certipostal, fotos de recibos) los escribe
libros_demo.py en la carpeta de la corrida; los libros y reportes reales nunca se abren.

Calendario, relativo al día de la corrida («hoy»):
- Operación en el programa: los DIAS_HABILES días hábiles anteriores a hoy (sin domingos) y hoy. El primero es la
  fecha de inicio de uso y la de los saldos iniciales.
- Historia importada (D7): los DIAS_IMPORTADOS días hábiles anteriores, en dos libros CONTROL CAJA DIARIA que se
  importan del más nuevo al más viejo, como aconseja la pantalla Importar Excel.
- Libros sin importar (D6) y el reporte de Certipostal de hoy (D4): en la carpeta Descargas de la persona de muestra
  (CARPETA_PERFIL, que el programa de la corrida usa como carpeta de la persona: ver programa.py).

Siempre los mismos: cada día tiene su propio sorteo, según cuántos días hábiles hay entre él y hoy (hoy es el 0), y
sus guías empiezan en un número fijo. Así lo que sale (ventas, guías, nombres) no depende de la fecha en que se genere
el manual. Cambian con la fecha: los sábados (menos ventas), los viernes (el cierre se consigna en el banco), los días
de pago del mes y en qué días caen los créditos de cada tramo de antigüedad.

Escenarios (PLAN.md, 4.3; cómo se usan en una figura: LEEME.md, 4.6):
  D0  primer uso sobre datos vacíos (lo hacen las figuras de etapa «primer-uso»; si no hay, se hace aquí)
  D1  hoy abierto: base, 30 ventas con guía, 3 a crédito, 2 sin guía, 1 pago de crédito, 4 gastos con comprobante
      (el almuerzo con «Pagado a»), 1 entrega, 2 soportes de gastos y 1 del día, un traslado de Nequi 1 al banco, una
      guía anulada y vuelta a registrar, un valor cambiado
  D2  ayer cerrado con un faltante de $ 2.000; anteayer cerrado y cuadrado; hace 3 días hábiles, sin cerrar
  D3  Inmobiliaria Altamira con 12 créditos en los cuatro tramos; Estudio Jurídico Arcos al día; 5 créditos sin cliente
  D4  el reporte de Certipostal de hoy, ya comparado: 3 guías que faltan en la caja, 1 con un dígito cambiado, 1 con
      valor distinto
  D5  el mes antepasado cerrado; el anterior, terminado y sin cerrar; el de hoy, abierto (ver mes_a_cerrar)
  D6  dos libros sin importar (caja diaria con una hoja sin año, y mensual) en Descargas
  D7  la historia importada sin depurar: pagos probables, créditos sin cliente, un cliente escrito de tres formas.
      Los pagos probables son ventas de la operación (mes abierto) con la guía de un crédito importado, para que
      Depurar los deje unir: 3 de igual valor, 1 de valor distinto y 1 crédito con su venta el mismo día
  D8  saldo inicial en Efectivo, Nequi 1 y el banco; Nequi 2 sin él; Nequi 1 verificado con $ 14.000 de diferencia
  D9  gastos fijos: arriendo pagado, energía atrasada, internet por vencer y agua, que este mes no toca
  D10 lo que ve el cajero: todo encendido (la figura puede apagarlo con permisos_cajero, capturas.py)
  D11 copias de seguridad (una por cierre y una a mano) y una carpeta de segunda copia en la carpeta de la corrida
  D12 historial: anulación con motivo y cambio de valor (el cajero, hoy) y una caja reabierta y vuelta a cerrar
  D13 abonos: Julián Montenegro con 4 guías a crédito; un abono de $ 20.000 paga la más antigua ($ 13.800) y deja la
      siguiente ($ 22.000) con saldo; otro de $ 10.000 a esa guía (queda debiendo $ 5.800); uno de $ 5.000, anulado

Personas de muestra: Marta Ruiz (usuario marta), la administradora, y Raúl Galeano (usuario raul), el cajero. Sus
contraseñas se generan al azar en cada corrida (claves_nuevas) y solo viven en memoria: no se escriben en ningún
archivo.

Nombres de personas, clientes, destinatarios y guías son inventados (plan del contenido, apartado 4.3) y se revisan
contra copias de los datos reales antes de usarlos (LEEME, «Datos de muestra»): ningún nombre con su apellido puede
coincidir con una persona de verdad. Guías de 12 cifras que empiezan por 9000, para que no coincidan con guías reales;
teléfonos con un patrón que se nota inventado (300 000 00 0n); valores de una oficina real (guías de $ 10.000 a
$ 25.000, base de $ 100.000). Los municipios son de Nariño (y algunas ciudades del país).
"""
from __future__ import annotations

import calendar
import datetime as dt
import http.cookiejar
import json
import random
import secrets
import string
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import libros_demo as libros
from .rutas import ErrorDelManual

SEMILLA = 2025
DIAS_HABILES = 54        # días de operación antes de hoy (sin domingos): siempre los mismos, sea cual sea la fecha
DIAS_IMPORTADOS = 34     # días hábiles de la historia importada (D7), antes de los de operación
GUIA_INICIAL = 12340000  # cada día de operación empieza sus guías 1.000 más arriba que el anterior
GUIA_IMPORTADA = 11000000
GUIA_LIBROS = 10000000
BASE = 100000            # la base de la caja (lo que queda al cerrar)
COMPROBANTE_INICIAL = 2400
# Días especiales, en días hábiles antes de hoy (hoy = 0)
AYER, ANTEAYER, SIN_CERRAR, REABIERTO = 1, 2, 3, 5

# El rol (la clave del diccionario) va aparte del nombre de la persona: en las figuras se ve «Marta Ruiz».
# Para el texto del manual: {usuario_administradora}, {nombre_cajero}… (capturas.py los reemplaza).
USUARIOS = {
    "administradora": {"usuario": "marta", "nombre": "Marta Ruiz", "rol": "admin"},
    "cajero": {"usuario": "raul", "nombre": "Raúl Galeano", "rol": "cajero"},
}
NEGOCIO = {
    "nombre_negocio": "Prontoenvíos",
    "descripcion_negocio": "Correo certificado · Punto Certipostal",
    "ciudad": "Pasto, Nariño",
    "telefono": "602 731 4580",
    "direccion": "Calle 18 n.º 25-41, local 3",
}

# Inventados y revisados (7 de diciembre de 2026) contra copias de la base de prueba y de los 339 libros y reportes
# de la oficina: ninguno coincide completo, ni con su primer nombre y su último apellido, con un texto real; tampoco
# los clientes a crédito, las formas de la Cooperativa ni el teléfono y la dirección del negocio. Si cambia un nombre,
# repita la revisión (LEEME, «Datos de muestra»).
CLIENTES = [
    "Sofía Villota", "Tomás Eraso", "Valentina Rosales", "Julián Montenegro", "Camila Ojeda", "Samuel Paz",
    "Daniela Bucheli", "Nicolás Arévalo", "Mariana Coral", "Felipe Tulcán", "Laura Insuasti", "Tobías Erazo",
]
CLIENTE_DOCE = "Inmobiliaria Altamira"         # D3: 12 créditos en los cuatro tramos de antigüedad, ninguno pagado
CLIENTE_AL_DIA = "Estudio Jurídico Arcos"      # D3: paga cada viernes lo de la semana
CLIENTE_REPETIDO = "Cooperativa Los Andes"     # D7: en los libros viejos, escrito de tres formas
FORMAS_REPETIDO = ("COOPERATIVA LOS ANDES", "COOP LOS ANDES", "COOPERATIVA ANDES")
CLIENTES_A_CREDITO = [   # quienes mandan correspondencia seguido y pagan cada semana o cada mes
    CLIENTE_DOCE, CLIENTE_AL_DIA, CLIENTE_REPETIDO, "Paula Andrade", "Mateo Guerrero",
]
# Cada cuántos días hábiles paga cada cliente lo pendiente (y con qué corrimiento); Altamira no paga (D3)
PAGOS = {"Paula Andrade": (9, 4), "Mateo Guerrero": (11, 7), CLIENTE_REPETIDO: (13, 2)}
DESTINATARIOS = [
    "Herminia Solarte Vallejo", "Gregorio Almeida Tafur", "Leopoldo Iriarte Cuéllar", "Marina Pardo Escobar",
    "Clemente Ríos Zuluaga", "Teresa Uribe Londoño", "Claudia Patricia Revelo", "Fabio Nelson Arteaga",
    "Rodrigo Bernal Salcedo", "Amparo Leyva Cifuentes", "Liliana Marcela Enríquez", "Ricardo Antonio Ordóñez",
    "Hernán Darío Quiñones", "Nelly del Carmen Jurado", "Hernando José Zambrano", "Doris Amparo Caicedo",
]
DESTINOS = (["Pasto"] * 6 + ["Ipiales"] * 3 + ["Tumaco"] * 2 + ["Túquerres"] * 2 +
            ["La Unión", "Samaniego", "Sandoná", "Cumbal", "Barbacoas", "Buesaco", "La Cruz", "Pupiales", "El Tambo",
             "Bogotá", "Bogotá", "Cali", "Cali", "Medellín", "Popayán", "Mocoa"])
VALORES = [10000] * 5 + [12700] * 4 + [13800] * 4 + [15000] * 2 + [18000] * 2 + [20000] * 3 + [22000] * 3 + \
          [25000] * 2
VALORES_CREDITO = [12700, 13800, 13800, 15000, 22000]
GASTOS = [   # (descripción, mínimo, máximo, cuenta, probabilidad por día)
    ("Almuerzo", 12000, 15000, "efectivo", 0.55),
    ("Tintos y aromáticas", 4000, 6000, "efectivo", 0.35),
    ("Bolsas y cinta de embalaje", 8000, 15000, "efectivo", 0.15),
    ("Resma de papel carta", 18000, 22000, "efectivo", 0.06),
    ("Taxi con sacas a la oficina principal", 9000, 12000, "efectivo", 0.25),
    ("Despacho de sacas a Bogotá", 38000, 52000, "efectivo", 0.08),
    ("Fotocopias y sellos", 5000, 9000, "efectivo", 0.06),
    ("Aseo del local", 15000, 25000, "efectivo", 0.04),
    # sin palabra clave: quedan en «Otros gastos», para Clasificar los gastos (PLAN 8.4)
    ("Pilas para la pistola", 9000, 12000, "efectivo", 0.05),
    ("Arreglo de la chapa de la reja", 25000, 35000, "efectivo", 0.03),
    ("Llaves del candado", 8000, 12000, "efectivo", 0.03),
]
GASTOS_DE_HOY = [   # D1: cuatro gastos con comprobante (los dos últimos, con su soporte)
    ("Almuerzo", 13000), ("Tintos y aromáticas", 5000), ("Taxi con sacas a la oficina principal", 10000),
    ("Bolsas y cinta de embalaje", 12000),
]
OTROS_INGRESOS = [   # ventas sin guía: (descripción, valores, cuenta, probabilidad por día)
    ("Fotocopias", [2000, 3000, 4000, 6000], "efectivo", 0.3),
    ("Notificación por WhatsApp", [5000], "nequi1", 0.25),
    ("Sobre de manila", [2000, 3000], "efectivo", 0.15),
]
QUINCENA = 650000
# 03-comprobante: a quién se le pagó el gasto de hoy (nombre inventado y revisado: LEEME, «Datos de muestra»)
PAGADO_A = {"Almuerzo": "Rosalba Cuaical"}
# D7: los pagos de los pares, en días hábiles antes de hoy (siempre en el mes pasado o en este, que están abiertos)
PARES_D7 = (19, 15, 10, 8)
DIA_MISMO_DIA = 12       # D7: un crédito y una venta con la misma guía el mismo día («El mismo día»)
# D13 (capítulo 5, abonos): un cliente de mostrador con cuatro guías a crédito y tres abonos, en días de mes abierto
CLIENTE_ABONOS = "Julián Montenegro"
CREDITOS_ABONOS = [(13, 13800, "Ipiales"), (11, 22000, "Cali"), (8, 15000, "Pasto"), (6, 12700, "Túquerres")]
ABONOS = [   # (días hábiles antes de hoy, guías que paga (posición en CREDITOS_ABONOS), valor, cuenta, se anula)
    (7, (0, 1), 20000, "efectivo", False),    # paga la más antigua ($ 13.800) y abona $ 6.200 a la siguiente
    (4, (1,), 10000, "nequi1", False),        # otro abono a esa guía: queda debiendo $ 5.800
    (SIN_CERRAR, (1,), 5000, "efectivo", True),        # un abono anulado (en el día sin cerrar)
]


def claves_nuevas() -> dict[str, str]:
    """Contraseñas al azar para las personas de muestra (solo en memoria)."""
    letras = string.ascii_letters + string.digits
    return {u: "".join(secrets.choice(letras) for _ in range(16)) for u in USUARIOS}


def carpeta_perfil(trabajo: Path) -> Path:
    """La carpeta de la persona de muestra (la que el programa de la corrida cree que es C:\\Users\\<persona>): sus
    Descargas, Documentos y Escritorio. Así las sugerencias de carpetas de Importar Excel y del escáner muestran solo
    archivos inventados, nunca los de este computador."""
    return Path(trabajo) / "perfil-usuario"


class ErrorDeLaApi(ErrorDelManual):
    def __init__(self, metodo: str, ruta: str, estado: int, detalle: str):
        super().__init__(f"El programa rechazó {metodo} {ruta} ({estado}): {detalle}")
        self.estado = estado


class Cliente:
    """Cliente HTTP con su propia sesión (cookie), sin cabecera Origin: como las pruebas del programa."""

    def __init__(self, url: str):
        self.url = url.rstrip("/")
        self.cookies = http.cookiejar.CookieJar()
        self.abridor = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def _enviar(self, metodo: str, ruta: str, cuerpo: bytes | None, cabeceras: dict):
        cabeceras = {"Accept": "application/json", **cabeceras}
        pedido = urllib.request.Request(self.url + ruta, data=cuerpo, method=metodo, headers=cabeceras)
        try:
            with self.abridor.open(pedido, timeout=60) as r:
                texto = r.read().decode("utf-8")
                tipo = r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            texto = e.read().decode("utf-8", errors="replace")
            try:
                detalle = json.loads(texto).get("detail", texto)
            except (ValueError, AttributeError):
                detalle = texto[:300]
            raise ErrorDeLaApi(metodo, ruta, e.code, str(detalle)) from None
        return json.loads(texto) if "json" in tipo and texto else texto

    def pedir(self, metodo: str, ruta: str, datos=None, formulario: dict | None = None):
        if formulario is not None:
            return self._enviar(metodo, ruta, urllib.parse.urlencode(formulario).encode("utf-8"),
                                {"Content-Type": "application/x-www-form-urlencoded"})
        if datos is not None:
            return self._enviar(metodo, ruta, json.dumps(datos).encode("utf-8"), {"Content-Type": "application/json"})
        return self._enviar(metodo, ruta, None, {})

    def get(self, ruta):
        return self.pedir("GET", ruta)

    def post(self, ruta, datos=None):
        return self.pedir("POST", ruta, datos if datos is not None else {})

    def put(self, ruta, datos):
        return self.pedir("PUT", ruta, datos)

    def subir(self, ruta: str, archivos: list[tuple[str, Path]], campos: dict | None = None):
        """POST multipart/form-data: archivos [(campo, ruta del archivo)] y campos de texto."""
        limite = "----manual" + uuid.uuid4().hex
        partes = []
        for k, v in (campos or {}).items():
            partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
        tipos = {".png": "image/png", ".csv": "text/csv", ".xlsx": "application/vnd.openxmlformats-officedocument."
                 "spreadsheetml.sheet", ".jpg": "image/jpeg", ".pdf": "application/pdf"}
        for campo, p in archivos:
            p = Path(p)
            partes.append((f'--{limite}\r\nContent-Disposition: form-data; name="{campo}"; filename="{p.name}"\r\n'
                           f'Content-Type: {tipos.get(p.suffix.lower(), "application/octet-stream")}\r\n\r\n')
                          .encode("utf-8") + p.read_bytes() + b"\r\n")
        cuerpo = b"".join(partes) + f"--{limite}--\r\n".encode("utf-8")
        return self._enviar("POST", ruta, cuerpo, {"Content-Type": f"multipart/form-data; boundary={limite}"})


def dias_habiles(hoy: dt.date, cuantos: int = DIAS_HABILES) -> list[dt.date]:
    """Los `cuantos` días hábiles (sin domingos) anteriores a hoy, del más viejo al más nuevo, y hoy al final (aunque
    sea domingo). Siempre son la misma cantidad, sea cual sea la fecha."""
    dias: list[dt.date] = []
    d = hoy
    while len(dias) < cuantos:
        d -= dt.timedelta(days=1)
        if d.weekday() != 6:
            dias.append(d)
    return dias[::-1] + [hoy]


def azar_del_dia(atras: int) -> random.Random:
    """El sorteo de un día: depende solo de cuántos días hábiles hay entre él y hoy (hoy = 0), no de la fecha."""
    return random.Random(SEMILLA * 1000 + atras)


def telefono_de_muestra(n: int) -> str:
    """Teléfonos que se notan inventados: 300 000 00 01, 300 000 00 02…"""
    return f"300 000 00 {n:02d}"


def numero_de_guia(n: int) -> str:
    return f"9000{n:08d}"


def mes_a_cerrar(hoy: dt.date) -> tuple[tuple[int, int], tuple[int, int]]:
    """D5: (mes cerrado, mes terminado sin cerrar), cada uno (año, mes): el antepasado ya cerrado y el anterior
    terminado y sin cerrar todavía (la administradora lo cierra cuando revisa el extracto del banco; sirve para
    mostrar «Cerrar el mes»). Los días especiales (hasta REABIERTO días hábiles atrás) quedan siempre en un mes
    abierto, y el antepasado siempre tiene días de operación (DIAS_HABILES son más de dos meses)."""
    def antes(anio, mes):
        return (anio - 1, 12) if mes == 1 else (anio, mes - 1)
    anterior = antes(hoy.year, hoy.month)
    return antes(*anterior), anterior


def hay_usuarios(url: str) -> bool:
    """El primer uso ya se hizo si /primer-uso (sin sesión) manda a /login."""
    c = Cliente(url)
    pedido = urllib.request.Request(url + "/primer-uso", method="GET")

    class SinRedireccion(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    abridor = urllib.request.build_opener(SinRedireccion, urllib.request.HTTPCookieProcessor(c.cookies))
    try:
        with abridor.open(pedido, timeout=30) as r:
            return r.status != 200
    except urllib.error.HTTPError as e:
        return e.code in (302, 303, 307)


def ingresar(url: str, usuario: str, clave: str) -> Cliente:
    c = Cliente(url)
    c.post("/api/sesion/ingresar", {"usuario": usuario, "clave": clave})
    return c


def preparar(url: str, claves: dict[str, str], avisos: list[str] | None = None, hoy: dt.date | None = None,
             carpeta: Path | None = None) -> dict:
    """Deja el programa listo para las capturas (escenarios D0 a D12). `carpeta`: la carpeta de la corrida, donde van
    los archivos inventados (sin ella, una carpeta temporal). Devuelve el resumen con lo que las figuras usan en sus
    textos (capturas.py: {hoy}, {ayer}, {cliente_credito}, {reporte_certipostal}…). Lo que no se pueda crear (por
    ejemplo, porque una pantalla o una ruta está cambiando) queda en `avisos`."""
    avisos = avisos if avisos is not None else []
    carpeta = Path(carpeta) if carpeta else Path(tempfile.mkdtemp(prefix="manual-datos-"))
    return _Demo(url, claves, avisos, hoy or dt.date.today(), carpeta).preparar()


def conteo_de(total: int, denominaciones: list, azar: random.Random) -> dict[str, int]:
    """Billetes y monedas que suman `total`, como quedan en una caja de verdad (más billetes medianos)."""
    dens = sorted({int(d) for d in denominaciones if int(d) > 0}, reverse=True) or [50000, 20000, 10000, 5000, 2000,
                                                                                      1000, 500, 200, 100, 50]
    conteo: dict[str, int] = {}
    resto = total
    for d in dens:
        if d >= 50000:   # pocos billetes grandes: deja cambio para el día siguiente
            n = min(resto // d, azar.randint(0, 3))
        else:
            n = resto // d
        if n:
            conteo[str(d)] = n
            resto -= n * d
    if resto:
        conteo["otros"] = resto
    return conteo


def _dia_por_edad(candidatos: list[dt.date], hoy: dt.date, edad: int, minimo: int, maximo: int,
                  usados: set[dt.date]) -> dt.date | None:
    """El día de `candidatos` cuya edad (días calendario antes de hoy) está entre minimo y maximo y más cerca de
    `edad`, sin repetir días."""
    opciones = [d for d in candidatos if minimo <= (hoy - d).days <= maximo and d not in usados]
    if not opciones:
        return None
    elegido = min(opciones, key=lambda d: (abs((hoy - d).days - edad), d))
    usados.add(elegido)
    return elegido


def _pesos(v: int) -> str:
    return "$ " + f"{v:,}".replace(",", ".")


class _Demo:
    def __init__(self, url: str, claves: dict[str, str], avisos: list[str], hoy: dt.date, carpeta: Path):
        self.url, self.claves, self.avisos, self.hoy, self.carpeta = url, claves, avisos, hoy, carpeta
        self.dias = dias_habiles(hoy)
        self.importados = dias_habiles(self.dias[0], DIAS_IMPORTADOS)[:-1]
        self.perfil = carpeta_perfil(carpeta)
        self.descargas = self.perfil / "Descargas"
        self.resumen: dict = {"movimientos": 0, "guias": [], "cerrados": 0,
                              "clientes": sorted(set(CLIENTES + CLIENTES_A_CREDITO))}
        self.pendientes: dict[str, list[dict]] = {}
        self.comprobante = COMPROBANTE_INICIAL
        self.guia = GUIA_INICIAL
        self.de_hoy: list[dict] = []        # las guías de hoy (para el reporte de Certipostal, D4)
        self.gastos_hoy: list[dict] = []
        self.pares_d7: list[tuple[list, int]] = []   # D7: (guía del crédito importado, valor de su pago)
        self.abonos: dict = {}              # D13: {"creditos": {posición: {id, guia, valor}}, "pagos": [...]}
        usados: set[dt.date] = set()
        programa = self.dias[:-1]
        # D3: los créditos de Inmobiliaria Altamira en la operación (0 a 30 y 31 a 60 días)
        self.dias_doce = [d for d in (_dia_por_edad(programa, hoy, e, a, b, usados)
                                      for e, a, b in ((3, 1, 30), (13, 1, 30), (24, 1, 30), (36, 31, 60),
                                                      (45, 31, 60), (55, 31, 60))) if d]

    # ------------------------------------------------------------------ utilidades
    def _atras(self, dia: dt.date) -> int:
        return len(self.dias) - 1 - self.dias.index(dia)

    def _aviso(self, que: str, e: Exception) -> None:
        self.avisos.append(f"{que}: {e}")

    def _registrar(self, quien: Cliente, fecha: dt.date, **datos) -> dict:
        m = quien.post("/api/movimientos", {"fecha": fecha.isoformat(), **datos})
        self.resumen["movimientos"] += 1
        return m

    def _gasto(self, quien: Cliente, fecha: dt.date, descripcion: str, valor: int, cuenta: str, **extra) -> dict:
        self.comprobante += 1
        return self._registrar(quien, fecha, tipo="egreso", valor=valor, cuenta_id=self.cuenta[cuenta],
                               descripcion=descripcion, comprobante=str(self.comprobante), **extra)

    def _nueva_guia(self, azar: random.Random) -> str:
        self.guia += azar.randint(1, 37)
        return numero_de_guia(self.guia)

    # ------------------------------------------------------------------ todo
    def preparar(self) -> dict:
        self._entrar()
        self._negocio_y_cuentas()
        self._personas()
        self._gastos_fijos()
        self._historia_importada()
        for dia in self.dias:
            self._un_dia(dia)
        self._hoy()
        self._reporte_de_hoy()
        self._reabrir_y_cerrar()
        self._verificar_nequi()
        self._cerrar_mes()
        self._copias()
        self._escaneos()
        self._libros_sin_importar()
        self._resumen()
        return self.resumen

    def _entrar(self) -> None:
        adm, caj = USUARIOS["administradora"], USUARIOS["cajero"]
        if not hay_usuarios(self.url):           # D0, si la figura del primer uso no lo hizo ya en el navegador
            Cliente(self.url).pedir("POST", "/primer-uso", formulario={
                "negocio": NEGOCIO["nombre_negocio"], "nombre": adm["nombre"], "usuario": adm["usuario"],
                "clave": self.claves["administradora"], "clave2": self.claves["administradora"]})
        self.admin = ingresar(self.url, adm["usuario"], self.claves["administradora"])
        try:
            self.admin.post("/api/usuarios", {"usuario": caj["usuario"], "nombre": caj["nombre"],
                                              "clave": self.claves["cajero"], "rol": "cajero", "activo": True})
        except ErrorDeLaApi as e:
            if "existe" not in str(e).lower():
                raise
        self.cajero = ingresar(self.url, caj["usuario"], self.claves["cajero"])

    def _negocio_y_cuentas(self) -> None:
        # Datos del negocio y fecha de inicio de uso (Pendientes mira desde ahí; lo importado queda antes)
        self.admin.put("/api/config", {**NEGOCIO, "fecha_inicio_uso": self.dias[0].isoformat()})
        filas = self.admin.get("/api/cuentas")
        self.cuenta = {c["clave"]: c["id"] for c in filas if c.get("clave")}
        faltan = [k for k in ("efectivo", "nequi1", "nequi2", "banco") if k not in self.cuenta]
        if faltan:
            raise ErrorDelManual("No están las cuentas de fábrica del programa (" + ", ".join(faltan) + ").")
        # D8: saldo inicial en Efectivo, Nequi 1 y el banco; Nequi 2, sin él
        self.admin.post("/api/cuentas/saldos-iniciales", {"fecha": self.dias[0].isoformat(), "saldos": [
            {"cuenta_id": self.cuenta["efectivo"], "valor": BASE}, {"cuenta_id": self.cuenta["nequi1"], "valor": 315000},
            {"cuenta_id": self.cuenta["banco"], "valor": 2450000}]})
        self.categoria = {c["clave"]: c["id"] for c in self.admin.get("/api/categorias") if c.get("clave")}

    def _personas(self) -> None:
        # Los clientes a crédito, con su teléfono (los demás se crean al registrar sus guías; las otras formas de
        # escribir la Cooperativa, al importar los libros viejos)
        self.tercero: dict[str, int] = {}
        for i, nombre in enumerate(CLIENTES_A_CREDITO, 1):
            try:
                t = self.admin.post("/api/terceros", {"nombre": nombre, "tipo": "cliente",
                                                      "telefono": telefono_de_muestra(i)})
                self.tercero[nombre] = t.get("id") if isinstance(t, dict) else None
            except ErrorDeLaApi as e:
                self._aviso(f"Cliente {nombre}", e)

    # ------------------------------------------------------------------ D9: gastos fijos
    def _gastos_fijos(self) -> None:
        hoy = self.hoy
        anterior = (hoy.replace(day=1) - dt.timedelta(days=1))
        inicio = self.dias[0].strftime("%Y-%m")
        self.fijos = [
            {"nombre": "Arriendo del local", "dia": 1, "valor_aprox": 1200000, "cuenta": "banco",
             "categoria": "arriendo", "patron": "arriendo*", "descripcion": "Arriendo del local", "mes_inicio": inicio},
            {"nombre": "Energía", "dia": max(1, hoy.day - 2), "valor_aprox": 87000, "cuenta": "efectivo",
             "categoria": "servicios_publicos", "patron": "energia*, cedenar*", "descripcion": "Energía Cedenar",
             "mes_inicio": inicio},
            {"nombre": "Internet y teléfono", "dia": min(hoy.day + 3, 31), "valor_aprox": 95000, "cuenta": "nequi1",
             "categoria": "servicios_publicos", "patron": "internet*", "descripcion": "Internet y teléfono",
             "mes_inicio": inicio},
            {"nombre": "Agua", "dia": 20, "valor_aprox": 64000, "cuenta": "efectivo", "cada_meses": 2,
             "categoria": "servicios_publicos", "patron": "acueducto*, empopasto*", "descripcion": "Acueducto Empopasto",
             "mes_inicio": anterior.strftime("%Y-%m")},
        ]
        if hoy.day < 2:
            self.avisos.append("Gastos fijos: hoy es el primer día del mes; la energía queda por vencer, no atrasada.")
        for g in self.fijos:
            try:
                creado = self.admin.post("/api/gastos-fijos", {
                    "nombre": g["nombre"], "dia": g["dia"], "valor_aprox": g["valor_aprox"],
                    "cada_meses": g.get("cada_meses", 1), "mes_inicio": g["mes_inicio"],
                    "categoria_id": self.categoria.get(g["categoria"]), "cuenta_id": self.cuenta[g["cuenta"]],
                    "patron": g["patron"]})
                g["id"] = creado.get("id")
            except ErrorDeLaApi as e:
                self._aviso(f"Gasto fijo {g['nombre']}", e)
        # Cuándo se paga cada uno: el primer día de operación desde su día del mes (este mes, la energía no)
        self.pagos_fijos: dict[dt.date, list[dict]] = {}
        meses = sorted({(d.year, d.month) for d in self.dias})
        for anio, mes in meses:
            ultimo = calendar.monthrange(anio, mes)[1]
            este_mes = (anio, mes) == (hoy.year, hoy.month)
            for g in self.fijos:
                cada = g.get("cada_meses", 1)
                inicio_g = tuple(int(x) for x in g["mes_inicio"].split("-"))
                if ((anio - inicio_g[0]) * 12 + mes - inicio_g[1]) % cada or (anio, mes) < inicio_g:
                    continue
                if este_mes and g["nombre"] != "Arriendo del local":
                    continue           # D9: este mes solo el arriendo está pagado
                vence = dt.date(anio, mes, min(g["dia"], ultimo))
                del_mes = [d for d in self.dias if (d.year, d.month) == (anio, mes)]
                # el primer día de trabajo desde que vence; si el mes ya no tiene, el último antes (pagado antes)
                pago = next((d for d in del_mes if d >= vence), None) or (
                    max((d for d in del_mes if d < hoy), default=None) if not este_mes else None)
                if pago and (pago < hoy or g["nombre"] == "Arriendo del local"):
                    self.pagos_fijos.setdefault(pago, []).append(g)
        # Quincenas del cajero: el día 15 y el último día hábil de cada mes
        self.quincenas: set[dt.date] = set()
        for anio, mes in meses:
            quince = next((d for d in self.dias if d >= dt.date(anio, mes, 15) and (d.year, d.month) == (anio, mes)), None)
            ultimo = max((d for d in self.dias if (d.year, d.month) == (anio, mes)), default=None)
            for d in (quince, ultimo):
                if d and d < hoy and ((d == quince and d.day <= 18) or d.day >= calendar.monthrange(anio, mes)[1] - 2):
                    self.quincenas.add(d)

    # ------------------------------------------------------------------ D7: historia importada sin depurar
    def _historia_importada(self) -> None:
        dias = self.importados
        hoy = self.hoy
        azar = random.Random(SEMILLA * 1000 + 777)
        usados: set[dt.date] = set()
        # El corte entre los dos libros: el primer día de un mes, cerca de la mitad (cada libro, al menos 5 días)
        cortes = [i for i, d in enumerate(dias) if i >= 5 and len(dias) - i >= 5 and (d.day == 1 or (
            i and dias[i - 1].month != d.month))]
        corte = min(cortes, key=lambda i: abs(i - len(dias) // 2)) if cortes else len(dias) // 2
        viejo, nuevo = dias[:corte], dias[corte:]
        por_dia: dict[dt.date, dict] = {d: {"ventas": [], "gastos": [], "entregas": 0} for d in dias}

        # Las filas se arman primero con una guía por asignar (una lista de un elemento, compartida entre un crédito
        # y su pago); los números se ponen al final, día por día, para que crezcan con las fechas como en la oficina.
        def credito(dia, orden, valor) -> list:
            g = [None]
            por_dia[dia]["ventas"].append([g, orden, None, None, None, valor])
            return g

        # Inmobiliaria Altamira (D3): 3 créditos de más de 90 días y 3 de 61 a 90
        for e, a, b in ((92, 91, 200), (96, 91, 200), (100, 91, 200), (66, 61, 90), (75, 61, 90), (85, 61, 90)):
            d = _dia_por_edad(dias, hoy, e, a, b, usados)
            if d:
                credito(d, CLIENTE_DOCE.upper(), azar.choice(VALORES_CREDITO))
        # Cooperativa Los Andes escrita de tres formas (D7)
        for forma, edad in zip(FORMAS_REPETIDO + FORMAS_REPETIDO[:2], (70, 80, 72, 88, 94)):
            d = _dia_por_edad(dias, hoy, edad, 61, 200, usados)
            if d:
                credito(d, forma, azar.choice(VALORES_CREDITO))
        # Pagos probables (D7): créditos del libro viejo que después se cobraron en la caja como una venta con la misma
        # guía. Esos pagos van en la operación, en un mes abierto (PARES_D7, _escenarios_del_dia): si fueran de antes
        # del mes cerrado de D5, Depurar no los dejaría unir («Mes cerrado») porque cambiaría su cartera al cierre.
        self.pares_d7: list[tuple[list, int]] = []
        for (cliente, valor, pago_distinto), _atras in zip((("PAULA ANDRADE", 13800, None), ("PAULA ANDRADE", 22000, None),
                                                            ("MATEO GUERRERO", 12700, None),
                                                            ("PAULA ANDRADE", 15000, 13800)), PARES_D7):
            if len(viejo) < 2 or len(nuevo) < 2:
                break
            d = azar.choice(viejo[:-1])
            self.pares_d7.append((credito(d, cliente, valor), pago_distinto or valor))
            azar.choice(nuevo[1:])          # el día del pago en el libro nuevo, que ya no se usa: el sorteo sigue igual
        azar.choice(viejo or dias)          # ídem: el crédito y su pago el mismo día van en la operación (DIA_MISMO_DIA)
        # Cinco créditos sin cliente (D3, D7)
        for edad in (64, 71, 79, 87, 96):
            d = _dia_por_edad(dias, hoy, edad, 61, 200, usados) or azar.choice(dias)
            credito(d, None, azar.choice(VALORES_CREDITO))
        # Ventas de contado, gastos y entregas de cada día; después, los números de guía en orden
        numero = GUIA_IMPORTADA
        for d in dias:
            dia = por_dia[d]
            n = 6 + azar.randint(0, 3) if d.weekday() == 5 else 9 + azar.randint(0, 4)
            ventas = []
            for _ in range(n):
                r = azar.random()
                valor = azar.choice(VALORES)
                ef, n1, n2 = (valor, None, None) if r < 0.72 else (None, valor, None) if r < 0.9 else (None, None, valor)
                ventas.append([[None], None, ef, n1, n2, None])
            filas = dia["ventas"]
            for f in filas:              # los créditos y pagos, repartidos entre las ventas del día
                ventas.insert(azar.randint(0, len(ventas)), f)
            for f in ventas:
                if f[0][0] is None:
                    numero += azar.randint(3, 41)
                    f[0][0] = int(numero_de_guia(numero))
            dia["ventas"] = [tuple([f[0][0], *f[1:]]) for f in ventas]
            gastos = [("Almuerzo", round(azar.randint(12000, 14000), -3), None)]
            if azar.random() < 0.4:
                gastos.append(("Tintos", 4000, None))
            if azar.random() < 0.3:
                gastos.append(("Taxi sacas", round(azar.randint(9000, 11000), -3), None))
            if azar.random() < 0.15:
                gastos.append(("Recarga celular", None, 10000))
            dia["gastos"] = gastos
            efectivo = sum(v[2] or 0 for v in dia["ventas"])
            dia["entregas"] = max(0, (efectivo - sum(x[1] or 0 for x in gastos)) // 10000 * 10000)
        importados = []
        for parte in (nuevo, viejo):         # del más nuevo al más viejo, como aconseja Importar Excel
            if not parte:
                continue
            meses = [d.month for d in parte]
            mes = max(set(meses), key=meses.count)
            anio = next(d.year for d in parte if d.month == mes)
            ruta = self.carpeta / "libros-importados" / libros.nombre_caja_diaria(anio, mes)
            libros.libro_caja_diaria(ruta, [{"hoja": d.strftime("%d-%m-%Y"), **por_dia[d]} for d in parte],
                                     dt.datetime.combine(parte[-1], dt.time(19, 30)))
            try:
                ficha = self.admin.post("/api/importar/desde-ruta", {"ruta": str(ruta)})
                r = self.admin.post("/api/importar/confirmar", {"token": ficha["token"], "opciones": {}})
                importados.append(r.get("importacion_id"))
            except (ErrorDeLaApi, KeyError, TypeError) as e:
                self._aviso(f"Historia importada ({ruta.name})", e)
        self.resumen["importaciones"] = importados

    # ------------------------------------------------------------------ un día de operación
    def _un_dia(self, dia: dt.date) -> None:
        atras = self._atras(dia)
        azar = azar_del_dia(atras)
        es_hoy = atras == 0
        quien = self.cajero if es_hoy else self.admin
        self.guia = GUIA_INICIAL + (DIAS_HABILES - atras) * 2000     # las guías de cada día empiezan en un número fijo
        try:
            caja = quien.get(f"/api/caja/{dia.isoformat()}")
            base = caja.get("base_sugerida") or BASE      # el primer día no hay cierre anterior: la base de siempre
            quien.post(f"/api/caja/{dia.isoformat()}/base", {"base": int(base)})
        except (ErrorDeLaApi, TypeError, ValueError) as e:
            self._aviso(f"Base de la caja del {dia}", e)
        self._ventas(quien, dia, atras, azar)
        self._creditos(quien, dia, atras, azar)
        self._otros_ingresos(quien, dia, atras, azar)
        self._gastos_del_dia(quien, dia, atras, azar)
        self._pagos_del_mes(dia)
        if not es_hoy:
            self._pagos_de_creditos(dia, atras, azar)
            # dos veces al mes (el primer día hábil desde el 1 y desde el 16), lo de Nequi 1 pasa al banco, para pagar
            # el arriendo y las quincenas; no en la primera semana de uso (Nequi 1 tiene poco todavía)
            desde = 16 if dia.day >= 16 else 1
            if (atras <= DIAS_HABILES - 6 and not any(
                    d for d in self.dias if (d.year, d.month) == (dia.year, dia.month) and desde <= d.day < dia.day)):
                self._registrar(self.admin, dia, tipo="transferencia", valor=600000, cuenta_id=self.cuenta["nequi1"],
                                cuenta_destino_id=self.cuenta["banco"], descripcion="Paso de Nequi 1 al banco")
            self._escenarios_del_dia(dia, atras)       # D7 (pagos de los pares) y D13 (abonos), antes del cierre
            if atras != SIN_CERRAR:
                self._cerrar(dia, atras, azar)

    def _ventas(self, quien: Cliente, dia: dt.date, atras: int, azar: random.Random) -> None:
        r = azar.random()
        sabado = dia.weekday() == 5
        if atras == 0:
            n = 30
        elif atras <= 10:
            n = 10 + int(r * 5) if sabado else 18 + int(r * 9)
        else:
            n = 7 + int(r * 4) if sabado else 12 + int(r * 7)
        formas = ["efectivo"] * 20 + ["nequi1"] * 6 + ["nequi2"] * 4
        azar.shuffle(formas)
        for i in range(n):
            codigo = self._nueva_guia(azar)
            valor = azar.choice(VALORES)
            r = azar.random()
            cta = formas[i] if atras == 0 else (
                "efectivo" if r < 0.72 else "nequi1" if r < 0.88 else "nequi2" if r < 0.95 else "banco")
            cliente = azar.choice(CLIENTES) if azar.random() < 0.35 else None
            destino, destinatario = azar.choice(DESTINOS), azar.choice(DESTINATARIOS)
            m = self._registrar(quien, dia, tipo="ingreso", valor=valor, cuenta_id=self.cuenta[cta], guia=codigo,
                                destino=destino, destinatario=destinatario, tercero_nombre=cliente)
            self.resumen["guias"].append(codigo)
            if atras == AYER and cta == "efectivo" and "guia_ayer" not in self.resumen:
                # 3.7: una guía de contado de ayer (la caja avisa «La guía … ya se registró el …»)
                self.resumen["guia_ayer"], self.resumen["valor_ayer"] = codigo, _pesos(valor)
            if atras == 0:
                self.de_hoy.append({"id": m.get("id"), "guia": codigo, "valor": valor, "destino": destino,
                                    "destinatario": destinatario, "remitente": cliente, "cuenta": cta})

    def _creditos(self, quien: Cliente, dia: dt.date, atras: int, azar: random.Random) -> None:
        if atras == 0:
            lista = [CLIENTE_AL_DIA, "Paula Andrade", "Mateo Guerrero"]
        else:
            lista = [azar.choice(["Paula Andrade", "Mateo Guerrero", CLIENTE_REPETIDO, CLIENTE_AL_DIA])
                     for _ in range(azar.choice([0, 0, 1, 1, 1, 2]))]
        if dia in self.dias_doce:
            lista.append(CLIENTE_DOCE)
        for cliente in lista:
            codigo = self._nueva_guia(azar)
            valor = azar.choice(VALORES_CREDITO)
            destino, destinatario = azar.choice(DESTINOS), azar.choice(DESTINATARIOS)
            m = self._registrar(quien, dia, tipo="ingreso", valor=valor, es_credito=True, tercero_nombre=cliente,
                                guia=codigo, destino=destino, destinatario=destinatario)
            self.pendientes.setdefault(cliente, []).append({"id": m.get("id"), "valor": valor, "fecha": dia,
                                                            "guia": codigo})
            self.resumen["guias"].append(codigo)
            if atras == 0:
                self.de_hoy.append({"id": m.get("id"), "guia": codigo, "valor": valor, "destino": destino,
                                    "destinatario": destinatario, "remitente": cliente, "cuenta": None})

    def _otros_ingresos(self, quien: Cliente, dia: dt.date, atras: int, azar: random.Random) -> None:
        if atras == 0:      # D1: dos ventas sin guía
            self._registrar(quien, dia, tipo="ingreso", valor=2000, cuenta_id=self.cuenta["efectivo"],
                            descripcion="Sobre de manila")
            self._registrar(quien, dia, tipo="ingreso", valor=5000, cuenta_id=self.cuenta["nequi1"],
                            descripcion="Notificación por WhatsApp")
            return
        for descripcion, valores, cta, prob in OTROS_INGRESOS:
            if azar.random() < prob:
                self._registrar(quien, dia, tipo="ingreso", valor=azar.choice(valores), cuenta_id=self.cuenta[cta],
                                descripcion=descripcion)

    def _gastos_del_dia(self, quien: Cliente, dia: dt.date, atras: int, azar: random.Random) -> None:
        if atras == 0:      # D1: cuatro gastos con comprobante (el almuerzo, con «Pagado a»: 03-comprobante)
            for descripcion, valor in GASTOS_DE_HOY:
                pagado_a = ({"tercero_nombre": PAGADO_A[descripcion], "tercero_tipo": "proveedor"}
                            if descripcion in PAGADO_A else {})
                m = self._gasto(quien, dia, descripcion, valor, "efectivo", **pagado_a)
                self.gastos_hoy.append({"id": m.get("id"), "descripcion": descripcion, "valor": valor,
                                        "comprobante": str(self.comprobante)})
            return
        for descripcion, minimo, maximo, cta, prob in GASTOS:
            if azar.random() < prob:
                self._gasto(quien, dia, descripcion, round(azar.randint(minimo, maximo), -2), cta)

    def _pagos_del_mes(self, dia: dt.date) -> None:
        """Gastos fijos (D9) y quincenas del cajero, los registra la administradora."""
        for g in self.pagos_fijos.get(dia, []):
            variacion = 1 + ((dia.month * 7) % 9 - 4) / 100 if g["nombre"] in ("Energía", "Agua") else 1
            valor = int(round(g["valor_aprox"] * variacion, -2))
            self._gasto(self.admin, dia, g["descripcion"], valor, g["cuenta"])
            if g["cuenta"] == "banco":
                self._registrar(self.admin, dia, tipo="egreso", valor=round(valor * 0.004),
                                cuenta_id=self.cuenta["banco"], descripcion="GMF 4x1000")
        if dia in self.quincenas:
            self._gasto(self.admin, dia, f"Quincena de {USUARIOS['cajero']['nombre']}", QUINCENA, "banco",
                        tercero_nombre=USUARIOS["cajero"]["nombre"], tercero_tipo="empleado")
            self._registrar(self.admin, dia, tipo="egreso", valor=round(QUINCENA * 0.004),
                            cuenta_id=self.cuenta["banco"], descripcion="GMF 4x1000")

    def _pagos_de_creditos(self, dia: dt.date, atras: int, azar: random.Random) -> None:
        """Cada cliente paga lo pendiente de días anteriores: Arcos cada viernes (queda al día), los demás cada
        tantos días hábiles. Inmobiliaria Altamira no paga (D3)."""
        for cliente in (CLIENTE_AL_DIA, "Paula Andrade", "Mateo Guerrero", CLIENTE_REPETIDO):
            if cliente == CLIENTE_AL_DIA:
                toca = dia.weekday() == 4
            else:
                cada, corrimiento = PAGOS[cliente]
                toca = atras % cada == corrimiento
            pendientes = [p for p in self.pendientes.get(cliente, []) if p["fecha"] < dia]
            if not toca or not pendientes:
                continue
            try:
                self.admin.post("/api/cartera/cobrar", {"credito_ids": [p["id"] for p in pendientes],
                                                        "fecha": dia.isoformat(),
                                                        "cuenta_id": self.cuenta[azar.choice(["efectivo", "nequi1"])]})
                self.resumen["movimientos"] += 1
                self.pendientes[cliente] = [p for p in self.pendientes[cliente] if p not in pendientes]
            except ErrorDeLaApi as e:
                self._aviso(f"Pago de créditos de {cliente}", e)

    def _guia_extra(self) -> str:
        """Una guía más del día, sin tocar su sorteo (el cierre del día lo usa después)."""
        self.guia += 7
        return numero_de_guia(self.guia)

    def _escenarios_del_dia(self, dia: dt.date, atras: int) -> None:
        """Lo que pasa en días fijos (en días hábiles antes de hoy) de la operación, antes de cerrar la caja:
        D7: las ventas que pagaron créditos de los libros viejos (PARES_D7) y un crédito con su venta el mismo día;
        D13: las guías a crédito de CLIENTE_ABONOS y sus abonos (ABONOS), uno de ellos anulado."""
        efectivo = self.cuenta["efectivo"]
        try:
            for (guia, valor), dia_pago in zip(self.pares_d7, PARES_D7):
                if atras == dia_pago and guia[0]:
                    self._registrar(self.admin, dia, tipo="ingreso", valor=valor, cuenta_id=efectivo,
                                    guia=str(guia[0]), permitir_duplicado=True)
            if atras == DIA_MISMO_DIA:
                g = self._guia_extra()
                self._registrar(self.admin, dia, tipo="ingreso", valor=13800, es_credito=True,
                                tercero_nombre="Mateo Guerrero", guia=g, destino="Ipiales",
                                destinatario=DESTINATARIOS[3])
                self._registrar(self.admin, dia, tipo="ingreso", valor=13800, cuenta_id=efectivo, guia=g,
                                permitir_duplicado=True)
        except ErrorDeLaApi as e:
            self._aviso(f"Pagos probables (D7) del {dia}", e)
        try:
            for i, (dias_atras, valor, destino) in enumerate(CREDITOS_ABONOS):
                if atras == dias_atras:
                    g = self._guia_extra()
                    m = self._registrar(self.admin, dia, tipo="ingreso", valor=valor, es_credito=True,
                                        tercero_nombre=CLIENTE_ABONOS, guia=g, destino=destino,
                                        destinatario=DESTINATARIOS[(5 + 3 * i) % len(DESTINATARIOS)])
                    self.abonos.setdefault("creditos", {})[i] = {"id": m.get("id"), "guia": g, "valor": valor}
                    self.abonos["cliente_id"] = m.get("tercero_id") or self.abonos.get("cliente_id")
                    self.resumen["guias"].append(g)
            for dias_atras, posiciones, valor, cuenta, anular in ABONOS:
                if atras != dias_atras:
                    continue
                creditos = self.abonos.get("creditos", {})
                ids = [creditos[p]["id"] for p in posiciones if p in creditos]
                if len(ids) != len(posiciones):
                    self.avisos.append(f"Abono del {dia}: faltan sus guías a crédito.")
                    continue
                pago = self.admin.post("/api/cartera/cobrar", {"credito_ids": ids, "fecha": dia.isoformat(),
                                                               "cuenta_id": self.cuenta[cuenta], "valor": valor})
                self.resumen["movimientos"] += 1
                self.abonos.setdefault("pagos", []).append({"id": pago.get("id"), "valor": valor, "fecha": dia,
                                                            "guias": len(ids), "anulado": anular})
                if anular:
                    self.admin.post(f"/api/cartera/pago/{pago['id']}/anular", {})
        except (ErrorDeLaApi, KeyError, TypeError) as e:
            self._aviso(f"Abonos (D13) del {dia}", e)

    def _cerrar(self, dia: dt.date, atras: int, azar: random.Random) -> None:
        try:
            caja = self.admin.get(f"/api/caja/{dia.isoformat()}")
            esperado = int(caja["efectivo_esperado"])
            observaciones = None
            if atras == AYER:            # D2: un faltante de $ 2.000, con su observación
                contado = esperado - 2000
                observaciones = "Faltaron $ 2.000. Se revisaron los gastos y las vueltas, y no aparecieron."
            elif atras in (ANTEAYER, REABIERTO):
                contado = esperado
            else:
                contado = esperado if azar.random() < 0.86 else esperado + azar.choice([-1000, -500, 500, 1000, 2000])
                if contado != esperado:
                    diferencia = contado - esperado
                    observaciones = (f"Sobraron {_pesos(diferencia)}." if diferencia > 0
                                     else f"Faltaron {_pesos(-diferencia)}.")
            contado = max(contado, 0)
            queda = BASE if contado >= BASE else contado
            entrega = contado - queda
            consigna = dia.weekday() == 4 and entrega > 0     # los viernes, el efectivo se consigna en el banco
            self.admin.post(f"/api/caja/{dia.isoformat()}/cerrar", {
                "conteo": conteo_de(contado, caja.get("denominaciones") or [], azar), "entrega": entrega,
                "cuenta_entrega_id": self.cuenta["banco"] if consigna else None, "observaciones": observaciones})
            self.resumen["cerrados"] += 1
        except (ErrorDeLaApi, KeyError, TypeError, ValueError) as e:
            self._aviso(f"Cierre de la caja del {dia}", e)

    # ------------------------------------------------------------------ D1 y D12: lo de hoy
    def _hoy(self) -> None:
        hoy = self.hoy
        cajero = self.cajero
        # Entrega a la propietaria a mediodía
        try:
            self._registrar(cajero, hoy, tipo="egreso", valor=200000, cuenta_id=self.cuenta["efectivo"],
                            descripcion="Entrega a la propietaria", categoria_id=self.categoria.get("propietaria"))
        except ErrorDeLaApi as e:
            self._aviso("Entrega de hoy", e)
        # Pago de créditos: la Cooperativa paga en la caja lo que debía de la operación (lo importado sigue pendiente)
        pendientes = [p for p in self.pendientes.get(CLIENTE_REPETIDO, []) if p["fecha"] < hoy]
        if not pendientes:
            pendientes = [p for c in ("Mateo Guerrero", "Paula Andrade") for p in self.pendientes.get(c, [])
                          if p["fecha"] < hoy][:2]
        try:
            if pendientes:
                pago = cajero.post("/api/cartera/cobrar", {"credito_ids": [p["id"] for p in pendientes],
                                                           "fecha": hoy.isoformat(), "cuenta_id": self.cuenta["efectivo"]})
                self.resumen["movimientos"] += 1
                self.resumen["recibo_id"] = pago.get("id")
                for lista in self.pendientes.values():
                    lista[:] = [p for p in lista if p not in pendientes]
            else:
                self.avisos.append("Pago de crédito de hoy: no hay créditos pendientes de la operación.")
        except ErrorDeLaApi as e:
            self._aviso("Pago de crédito de hoy", e)
        # Soportes de dos gastos (D1)
        for i, g in enumerate(self.gastos_hoy[-2:], 1):
            foto = libros.soporte_png(self.carpeta / "soportes" / f"recibo-{i}.png", i)
            try:
                cajero.subir("/api/adjuntos", [("archivos", foto)], {"movimiento_id": g["id"]})
            except ErrorDeLaApi as e:
                self._aviso("Soporte de un gasto de hoy", e)
        self.resumen["soporte"] = str(libros.soporte_png(self.perfil / "Documentos" / "recibo-taxi.png", 3))
        self.resumen["comprobante"] = self.gastos_hoy[0]["comprobante"] if self.gastos_hoy else ""
        # 3.11: un soporte del día (no de un movimiento): la planilla de despacho de las sacas
        try:
            foto = libros.soporte_png(self.carpeta / "soportes" / "planilla-despacho.png", 4)
            cajero.subir("/api/adjuntos", [("archivos", foto)], {"fecha": hoy.isoformat(),
                                                                 "descripcion": "Planilla de despacho de las sacas"})
        except ErrorDeLaApi as e:
            self._aviso("Soporte del día de hoy", e)
        # 3.10: un traslado de hoy, de Nequi 1 al banco (no cambia el efectivo de la caja ni su cierre)
        for quien in (cajero, self.admin):          # el cajero, si su permiso lo deja; si no, la administradora
            try:
                t = self._registrar(quien, hoy, tipo="transferencia", valor=150000, cuenta_id=self.cuenta["nequi1"],
                                    cuenta_destino_id=self.cuenta["banco"], descripcion="Paso de Nequi 1 al banco")
                self.resumen["traslado_hoy"] = t.get("id")
                break
            except ErrorDeLaApi as e:
                if quien is self.admin:
                    self._aviso("Traslado de hoy", e)
        # D12: una guía mal digitada, anulada con su motivo, y registrada otra vez
        azar = azar_del_dia(0)
        try:
            buena = self._nueva_guia(azar)
            mala = numero_de_guia(self.guia + 1)
            destinatario = azar.choice(DESTINATARIOS)
            m = self._registrar(cajero, hoy, tipo="ingreso", valor=13800, cuenta_id=self.cuenta["efectivo"],
                                guia=mala, destino="Ipiales", destinatario=destinatario)
            cajero.post(f"/api/movimientos/{m['id']}/anular", {"motivo": "Número de guía mal digitado"})
            self.resumen["movimiento_anulado"] = m["id"]
            self.resumen["guia_anulada"] = mala
            m2 = self._registrar(cajero, hoy, tipo="ingreso", valor=13800, cuenta_id=self.cuenta["efectivo"],
                                 guia=buena, destino="Ipiales", destinatario=destinatario)
            self.de_hoy.append({"id": m2.get("id"), "guia": buena, "valor": 13800, "destino": "Ipiales",
                                "destinatario": destinatario, "remitente": None, "cuenta": "efectivo"})
            self.resumen["guias"].append(buena)
            self.resumen["guia_hoy"] = buena          # una guía de hoy y su valor, para las figuras
            self.resumen["valor_hoy"] = "$ 13.800"
        except (ErrorDeLaApi, KeyError) as e:
            self._aviso("Guía anulada de muestra", e)
        # D12: el cajero cambia el valor de una venta de hoy (se cobró con la tarifa vieja)
        try:
            venta = next(v for v in self.de_hoy if v["cuenta"] == "efectivo" and v["valor"] == 12700) if any(
                v["cuenta"] == "efectivo" and v["valor"] == 12700 for v in self.de_hoy) else next(
                v for v in self.de_hoy if v["cuenta"] == "efectivo")
            actual = cajero.get(f"/api/movimientos/{venta['id']}")
            datos = {k: actual.get(k) for k in ("fecha", "tipo", "valor", "cuenta_id", "cuenta_destino_id",
                                                "categoria_id", "es_credito", "guia", "orden", "comprobante",
                                                "tercero_id", "destino", "destinatario", "descripcion")}
            datos["valor"] = venta["valor"] + 1100
            cajero.put(f"/api/movimientos/{venta['id']}", datos)
            venta["valor"] = datos["valor"]
            self.resumen["movimiento_cambiado"] = venta["id"]
            self.resumen["guia_cambiada"] = venta["guia"]
        except (ErrorDeLaApi, StopIteration, KeyError) as e:
            self._aviso("Cambio de valor de muestra", e)

    # ------------------------------------------------------------------ D4: el reporte de Certipostal de hoy
    def _reporte_de_hoy(self) -> None:
        azar = random.Random(SEMILLA * 1000 + 404)
        con_guia = [v for v in self.de_hoy if v["guia"] != self.resumen.get("guia_hoy")
                    and v["id"] != self.resumen.get("movimiento_cambiado")]
        contado = [v for v in con_guia if v["cuenta"]]
        if len(contado) < 4:
            self.avisos.append("Reporte de Certipostal: hay muy pocas ventas de hoy.")
            return
        digitada = contado[len(contado) // 3]          # en la caja con un dígito cambiado
        distinta = contado[len(contado) // 2]          # con otro valor en el reporte
        filas = []
        hora = dt.datetime.combine(self.hoy, dt.time(8, 5))
        todas = {v["guia"] for v in self.de_hoy}
        for v in self.de_hoy:
            g = v["guia"]
            if v is digitada:
                # la que vendió la plataforma: la misma guía con un dígito cambiado (y que no sea otra guía de hoy)
                real = next(c for c in (g[:-k] + str((int(g[-k]) + s) % 10) + g[len(g) - k + 1:]
                                        for k in (3, 2, 4) for s in (1, 2, 9)) if c not in todas)
                g = real
                self.resumen["guia_digitada"] = v["guia"]
                self.resumen["guia_reporte"] = real
            valor = v["valor"] + (3000 if v is distinta else 0)
            filas.append({"guia": g, "fecha": self.hoy, "hora": hora.strftime("%H:%M"), "destino": v["destino"],
                          "valor": valor, "remitente": v["remitente"], "destinatario": v["destinatario"]})
            hora += dt.timedelta(minutes=azar.randint(9, 17))
        self.resumen["guia_valor_distinto"] = distinta["guia"]
        remitentes = azar.sample(CLIENTES, 3)
        for valor, remitente in zip((12700, 22000, 15000), remitentes):   # vendidas en la plataforma, no en la caja
            g = self._nueva_guia(azar)
            filas.append({"guia": g, "fecha": self.hoy, "hora": hora.strftime("%H:%M"), "destino": azar.choice(DESTINOS),
                          "valor": valor, "remitente": remitente, "destinatario": azar.choice(DESTINATARIOS)})
            hora += dt.timedelta(minutes=azar.randint(9, 17))
            self.resumen.setdefault("guias_faltan", []).append(g)
        ruta = libros.reporte_certipostal(self.descargas / f"report_{self.hoy:%Y%m%d}.csv", filas)
        self.resumen["reporte_certipostal"] = str(ruta)
        try:
            self.cajero.subir(f"/api/conciliacion/{self.hoy.isoformat()}/reporte", [("archivo", ruta)])
        except ErrorDeLaApi as e:
            self._aviso("Reporte de Certipostal de hoy", e)

    # ------------------------------------------------------------------ D12: una caja reabierta y vuelta a cerrar
    def _reabrir_y_cerrar(self) -> None:
        dia = self.dias[-1 - REABIERTO]
        try:
            self.admin.post(f"/api/caja/{dia.isoformat()}/reabrir", {"motivo": "Faltó registrar el taxi de la tarde."})
            self._gasto(self.admin, dia, "Taxi con sacas a la oficina principal", 11000, "efectivo")
            self._cerrar(dia, REABIERTO, azar_del_dia(REABIERTO))
        except ErrorDeLaApi as e:
            self._aviso(f"Reabrir la caja del {dia}", e)

    # ------------------------------------------------------------------ D8: Nequi 1 verificado con diferencia
    def _verificar_nequi(self) -> None:
        ayer = self.dias[-1 - AYER]
        try:
            filas = self.admin.get(f"/api/cuentas/saldos?fecha={ayer.isoformat()}")
            saldo = next(int(f["saldo"]) for f in filas if f["id"] == self.cuenta["nequi1"])
            self.admin.post(f"/api/cuentas/{self.cuenta['nequi1']}/verificar", {
                "fecha": ayer.isoformat(), "saldo_real": saldo - 14000,
                "observaciones": "Nequi muestra $ 14.000 menos. Falta revisar el extracto."})
        except (ErrorDeLaApi, StopIteration, KeyError, TypeError, ValueError) as e:
            self._aviso("Verificación de Nequi 1", e)

    # ------------------------------------------------------------------ D5: un mes cerrado
    def _cerrar_mes(self) -> None:
        cerrado, abierto = mes_a_cerrar(self.hoy)
        self.meses = {"cerrado": cerrado, "sin_cerrar": abierto}
        try:
            self.admin.post(f"/api/meses/{cerrado[0]}/{cerrado[1]}/cerrar",
                            {"observaciones": "Revisado con el extracto del banco."})
        except ErrorDeLaApi as e:
            self._aviso("Cierre del mes", e)

    # ------------------------------------------------------------------ D11: copias de seguridad
    def _copias(self) -> None:
        try:
            self.admin.post("/api/copias")
            carpeta = self.carpeta / "Memoria USB" / "Copias Contabilidad"
            carpeta.mkdir(parents=True, exist_ok=True)
            self.admin.put("/api/copias/carpeta-externa", {"ruta": str(carpeta)})
            self.admin.post("/api/copias/externa")
            self.resumen["carpeta_segunda_copia"] = str(carpeta)
        except ErrorDeLaApi as e:
            self._aviso("Copia de seguridad", e)

    # ------------------------------------------------------------------ capítulo 15: la carpeta de escaneos
    def _escaneos(self) -> None:
        """Dos recibos escaneados en la carpeta que Windows usa para los escaneos (la del perfil de muestra), y esa
        carpeta elegida en Configuración › Escáner. La pistola queda «Sin probar», como en un programa nuevo."""
        carpeta = self.perfil / "Documentos" / "Documentos escaneados"
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
            for n in (1, 2):
                libros.soporte_png(carpeta / f"Escaneo {n}.png", 10 + n)
            self.admin.put("/api/config", {"carpeta_escaneos": str(carpeta)})
            self.resumen["carpeta_escaneos"] = str(carpeta)
        except (ErrorDeLaApi, OSError) as e:
            self._aviso("Carpeta de escaneos", e)

    # ------------------------------------------------------------------ D6: libros sin importar, en Descargas
    def _libros_sin_importar(self) -> None:
        azar = random.Random(SEMILLA * 1000 + 606)
        for sub in ("Descargas", "Documentos", "Escritorio"):
            (self.perfil / sub).mkdir(parents=True, exist_ok=True)
        guia = [GUIA_LIBROS + 3000]     # el libro mensual, más viejo, usa las de antes (GUIA_LIBROS)

        def otra_guia() -> int:
            guia[0] += azar.randint(3, 41)
            return int(numero_de_guia(guia[0]))

        # Caja diaria de hace unos cinco meses: seis hojas, la cuarta sin el año (fecha deducida)
        ref = self.hoy - dt.timedelta(days=150)
        dias = [d for d in (ref.replace(day=1) + dt.timedelta(days=i) for i in range(12)) if d.weekday() != 6][:6]
        hojas = []
        for i, d in enumerate(dias):
            ventas = []
            for _ in range(8 + azar.randint(0, 3)):
                valor = azar.choice(VALORES)
                r = azar.random()
                ventas.append((otra_guia(), None, *((valor, None, None) if r < 0.75 else (None, valor, None)), None))
            if i in (1, 4):
                ventas.append((otra_guia(), azar.choice([CLIENTE_DOCE, "PAULA ANDRADE"]).upper(), None, None, None,
                               azar.choice(VALORES_CREDITO)))
            gastos = [("Almuerzo", 13000, None), ("Tintos", 4000, None)]
            efectivo = sum(v[2] or 0 for v in ventas)
            hojas.append({"hoja": d.strftime("%d-%m") if i == 3 else d.strftime("%d-%m-%Y"), "ventas": ventas,
                          "gastos": gastos, "entregas": max(0, (efectivo - 17000) // 10000 * 10000)})
        caja = libros.libro_caja_diaria(self.descargas / libros.nombre_caja_diaria(ref.year, ref.month), hojas,
                                        dt.datetime.combine(dias[-1], dt.time(19, 10)))
        # Libro mensual de hace unos seis meses
        ref = self.hoy - dt.timedelta(days=185)
        guia[0] = GUIA_LIBROS
        dias_m = []
        for dia in (1, 2, 3, 4):
            contados = [(otra_guia(), azar.choice(DESTINOS).upper(), azar.choice(VALORES),
                         azar.choice(DESTINATARIOS).upper()) for _ in range(5 + azar.randint(0, 2))]
            dias_m.append({"dia": dia, "contados": contados,
                           "gastos": [("Almuerzo", 12000), ("Tintos", 3000)] if dia != 3 else [("Almuerzo", 12000)]})
        bancos = [[2, otra_guia(), azar.choice(CLIENTES).upper(), None, 22000, None, None],
                  [None, None, None, "Cuota de manejo", None, 14900, None],
                  [4, otra_guia(), azar.choice(CLIENTES).upper(), None, 15000, None, None]]
        mes_nombre = libros.MESES[ref.month - 1]
        cartera = [[mes_nombre], [2, otra_guia(), "IPIALES", 13800, CLIENTE_AL_DIA.upper()],
                   [3, otra_guia(), "TUMACO", 22000, CLIENTE_DOCE.upper()]]
        extra = [[1, "ARRIENDO", None, 1200000], [None, "IMPUESTO ICA", None, 38000]]
        mensual = libros.libro_mensual(self.descargas / libros.nombre_mensual(ref.year, ref.month), dias_m, bancos,
                                       cartera, extra, dt.datetime.combine(ref.replace(day=28), dt.time(18, 0)))
        self.resumen["libro_caja"] = str(caja)
        self.resumen["libro_mensual"] = str(mensual)
        self.resumen["carpeta_descargas"] = str(self.descargas)

    # ------------------------------------------------------------------ lo que usan las figuras
    def _resumen(self) -> None:
        r = self.resumen
        dias = self.dias
        r["hoy"] = self.hoy.isoformat()
        r["ayer"] = dias[-1 - AYER].isoformat()
        r["anteayer"] = dias[-1 - ANTEAYER].isoformat()
        r["dia_sin_cerrar"] = dias[-1 - SIN_CERRAR].isoformat()
        r["dia_reabierto"] = dias[-1 - REABIERTO].isoformat()
        r["inicio_uso"] = dias[0].isoformat()
        r["mes_actual"] = self.hoy.strftime("%Y-%m")
        for clave, (anio, mes) in self.meses.items():
            r[f"mes_{clave}"] = f"{anio:04d}-{mes:02d}"           # /caja/mes/{mes_cerrado}
            r[f"mes_{clave}_ruta"] = f"{anio}/{mes}"              # /imprimir/informe/{mes_cerrado_ruta}
            r[f"mes_{clave}_anio"], r[f"mes_{clave}_numero"] = anio, mes   # /informes?anio=…&mes=…
        r["clientes_credito"] = CLIENTES_A_CREDITO
        r["cliente_credito"] = CLIENTE_DOCE
        r["cliente_al_dia"] = CLIENTE_AL_DIA
        r["cliente_repetido"] = CLIENTE_REPETIDO
        r["busqueda"] = "Altamira"
        for nombre, clave in ((CLIENTE_DOCE, "cliente_credito_id"), (CLIENTE_AL_DIA, "cliente_al_dia_id"),
                              (CLIENTE_REPETIDO, "cliente_repetido_id")):
            if self.tercero.get(nombre):
                r[clave] = self.tercero[nombre]
        doce = self.pendientes.get(CLIENTE_DOCE, [])
        if doce:
            r["guia_credito"] = doce[-1]["guia"]
        for clave, cid in self.cuenta.items():
            r[f"cuenta_{clave}"] = cid
        r["nombre_negocio"] = NEGOCIO["nombre_negocio"]
        r["pagado_a"] = PAGADO_A["Almuerzo"]
        # D13: abonos (capítulo 5)
        a = self.abonos
        creditos, pagos = a.get("creditos", {}), a.get("pagos", [])
        r["cliente_abonos"] = CLIENTE_ABONOS
        if a.get("cliente_id"):
            r["cliente_abonos_id"] = a["cliente_id"]
        if 0 in creditos:
            r["guia_pagada_con_abono"] = creditos[0]["guia"]     # la más antigua: la pagó el primer abono
        if 1 in creditos:
            r["guia_abonada"] = creditos[1]["guia"]              # con dos abonos y saldo
        vigentes = [p for p in pagos if not p["anulado"]]
        if vigentes:
            r["recibo_abono_dos_id"] = vigentes[0]["id"]         # paga una guía y abona a la siguiente
            r["recibo_abono_id"] = vigentes[-1]["id"]            # abono a una sola guía
        anulados = [p for p in pagos if p["anulado"]]
        if anulados:
            r["pago_anulado_id"] = anulados[0]["id"]
