"""Encontrar el computador principal de Contabilidad en la red de la oficina (docs/INSTALADOR.md).

Lo usan la caja (app/ventana.py y run.py: el principal pudo cambiar de dirección) y el instalador (elegir el
computador principal de una caja). Un computador principal es uno que responde en GET /salud con
{"app": "contabilidad", ...} en alguno de los puertos del programa (8765 y los 29 siguientes, los mismos que prueba
app/servidor.py cuando el de siempre está ocupado).

Cómo busca (unos segundos como mucho):
  1. Las redes IPv4 de este computador (GetIpAddrTable, sin 127.x ni 169.254.x), cada una como su /24.
  2. Intenta conectarse a la vez (sin bloquear) al puerto 8765 de las 254 direcciones de cada red.
  3. A los equipos que respondieron (o que están en la tabla ARP de Windows, porque contestaron a la red) y a este
     mismo computador les prueba los otros 29 puertos, también a la vez.
  4. Pregunta /salud donde se pudo conectar y se queda con lo que es Contabilidad.

Pruebas: CONTABILIDAD_RED_PRUEBA limita la búsqueda a unas direcciones (y puertos) dadas, sin tocar la red de la
oficina: «127.0.0.1» (los puertos de siempre) o «127.0.0.1:8950-8959,127.0.0.1:9001».
"""
from __future__ import annotations

import concurrent.futures
import ctypes
import http.client
import ipaddress
import json
import logging
import os
import re
import select
import socket
import threading
import time
from ctypes import wintypes

from .config import PUERTO_POR_DEFECTO, ErrorDeConfiguracion, escribir_valores, normalizar_principal

log = logging.getLogger("contabilidad")

VARIABLE_PRUEBA = "CONTABILIDAD_RED_PRUEBA"
SIN_PRINCIPAL = ("No se encontró el computador principal de Contabilidad.\n\n"
                 "Revise que el computador principal esté encendido, que Contabilidad esté abierta en él y que este "
                 "computador esté conectado a la misma red de la oficina.")
ESPERA = 0.8            # segundos para que respondan los intentos de conexión de cada vuelta
ESPERA_SALUD = 2.0      # segundos para que responda /salud
POR_VUELTA = 400        # conexiones a la vez en cada select() (Windows acepta 512 como mucho)

WSAEWOULDBLOCK = 10035
WSAECONNREFUSED = 10061
EINPROGRESS = 115


def puertos() -> list[int]:
    """Los puertos en los que puede estar el programa: el de siempre y los alternos de app/servidor.py."""
    from . import servidor

    return list(range(PUERTO_POR_DEFECTO, PUERTO_POR_DEFECTO + servidor.PUERTOS_ALTERNOS))


# ---------------------------------------------------------------------------------------------------------------------
# /salud
# ---------------------------------------------------------------------------------------------------------------------
def consultar_salud(direccion: str, puerto: int, espera: float = ESPERA_SALUD) -> dict | None:
    """Respuesta de GET /salud en ese puerto, o None si allí no responde este programa."""
    conexion = http.client.HTTPConnection(direccion, puerto, timeout=min(espera, 1.0))
    try:
        conexion.connect()
        conexion.sock.settimeout(espera)
        conexion.request("GET", "/salud", headers={"Accept": "application/json"})
        respuesta = conexion.getresponse()
        if respuesta.status != 200:
            return None
        datos = json.loads(respuesta.read(4096).decode("utf-8"))
        return datos if isinstance(datos, dict) else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conexion.close()


def es_contabilidad(datos) -> bool:
    return isinstance(datos, dict) and datos.get("app") == "contabilidad"


def encontrado(equipo_o_ip: str, puerto: int, datos: dict) -> dict:
    """Lo que se sabe de un computador principal que respondió."""
    return {"url": f"http://{equipo_o_ip}:{puerto}/", "ip": equipo_o_ip, "puerto": puerto,
            "equipo": str(datos.get("equipo") or ""), "instancia": str(datos.get("instancia") or ""),
            "version": str(datos.get("version") or ""), "red": bool(datos.get("red"))}


def partes(url: str) -> tuple[str, int]:
    """(equipo o ip, puerto) de una dirección «http://equipo:puerto/» ya normalizada."""
    texto = url[len("http://"):] if url.startswith("http://") else url
    equipo, _, puerto = texto.strip("/").partition(":")
    return equipo, int(puerto or PUERTO_POR_DEFECTO)


# ---------------------------------------------------------------------------------------------------------------------
# Direcciones de prueba
# ---------------------------------------------------------------------------------------------------------------------
def destinos_de_prueba() -> list[tuple[str, list[int]]] | None:
    """[(ip, [puertos])] de CONTABILIDAD_RED_PRUEBA, o None si la variable no está (búsqueda de verdad)."""
    texto = os.environ.get(VARIABLE_PRUEBA, "").strip()
    if not texto:
        return None
    salida: list[tuple[str, list[int]]] = []
    for parte in re.split(r"[,;\s]+", texto):
        ip, _, rango = parte.partition(":")
        try:
            ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if rango:
            desde, _, hasta = rango.partition("-")
            if not desde.isdigit() or (hasta and not hasta.isdigit()):
                continue
            lista = list(range(int(desde), int(hasta or desde) + 1))
        else:
            lista = puertos()
        salida.append((ip, [p for p in lista if 0 < p < 65536]))
    return salida


def _permitida(ip: str, puerto: int | None = None) -> bool:
    """Con CONTABILIDAD_RED_PRUEBA solo se toca lo que ella dice (esa IP y, si se da, ese puerto)."""
    prueba = destinos_de_prueba()
    return prueba is None or any(ip == p and (puerto is None or puerto in ps) for p, ps in prueba)


def _puertos_de(ip: str, pedidos: list[int] | None = None) -> list[int]:
    """Los puertos que se prueban en esa IP: los pedidos (o los del programa). Con CONTABILIDAD_RED_PRUEBA, solo los
    que ella dice para esa IP: nunca los de verdad (8765...), donde puede estar el programa de la oficina (H5)."""
    prueba = destinos_de_prueba()
    if prueba is None:
        return list(pedidos) if pedidos is not None else puertos()
    permitidos = list(dict.fromkeys(p for ip_p, ps in prueba if ip_p == ip for p in ps))
    return permitidos if pedidos is None else [p for p in pedidos if p in permitidos]


# ---------------------------------------------------------------------------------------------------------------------
# Las redes de este computador y los equipos que respondieron (Windows: iphlpapi)
# ---------------------------------------------------------------------------------------------------------------------
class _FilaIP(ctypes.Structure):
    _fields_ = [("dwAddr", wintypes.DWORD), ("dwIndex", wintypes.DWORD), ("dwMask", wintypes.DWORD),
                ("dwBCastAddr", wintypes.DWORD), ("dwReasmSize", wintypes.DWORD), ("unused1", ctypes.c_ushort),
                ("wType", ctypes.c_ushort)]


class _FilaARP(ctypes.Structure):
    _fields_ = [("dwIndex", wintypes.DWORD), ("dwPhysAddrLen", wintypes.DWORD), ("bPhysAddr", ctypes.c_ubyte * 8),
                ("dwAddr", wintypes.DWORD), ("dwType", wintypes.DWORD)]


def _ip(valor: int) -> str:
    return socket.inet_ntoa(int(valor).to_bytes(4, "little"))


def _tabla(funcion: str, fila: type) -> list:
    """Filas de GetIpAddrTable o GetIpNetTable (lista vacía si no se puede)."""
    try:
        iphlp = ctypes.WinDLL("iphlpapi")
        llamar = getattr(iphlp, funcion)
        llamar.restype = wintypes.DWORD
        llamar.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.BOOL)
        for _ in range(3):              # la tabla puede crecer entre una llamada y otra
            tam = wintypes.ULONG(0)
            llamar(None, ctypes.byref(tam), False)
            if not tam.value:
                return []
            memoria = ctypes.create_string_buffer(tam.value + 512)
            tam = wintypes.ULONG(len(memoria))
            if llamar(memoria, ctypes.byref(tam), True) == 0:
                n = wintypes.DWORD.from_buffer(memoria).value
                return list((fila * n).from_buffer(memoria, ctypes.sizeof(wintypes.DWORD)))
    except (OSError, AttributeError, ValueError):
        pass
    return []


def direcciones_locales() -> list[tuple[str, str]]:
    """[(ip, máscara)] de las IPv4 de este computador, sin 127.x ni las automáticas 169.254.x."""
    salida: list[tuple[str, str]] = []
    for f in _tabla("GetIpAddrTable", _FilaIP):
        ip, mascara = _ip(f.dwAddr), _ip(f.dwMask)
        if f.wType & (0x08 | 0x40 | 0x80):       # desconectada, borrada o pasajera
            continue
        if ip.startswith(("127.", "169.254.", "0.")) or (ip, mascara) in salida:
            continue
        salida.append((ip, mascara))
    if not salida:                                  # sin la tabla: lo que diga el nombre del equipo, como /24
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = info[4][0]
                if not ip.startswith(("127.", "169.254.")) and (ip, "255.255.255.0") not in salida:
                    salida.append((ip, "255.255.255.0"))
        except OSError:
            pass
    return salida


def redes_locales() -> list[ipaddress.IPv4Network]:
    """La red de cada IPv4 de este computador: su /24 (o la red misma, si es más chica)."""
    redes: list[ipaddress.IPv4Network] = []
    for ip, mascara in direcciones_locales():
        try:
            red = ipaddress.IPv4Network(f"{ip}/{mascara}", strict=False)
        except ValueError:
            continue
        if red.prefixlen < 24:
            red = ipaddress.IPv4Network(f"{ip}/24", strict=False)
        if red not in redes:
            redes.append(red)
    return redes


def vecinos(redes: list[ipaddress.IPv4Network]) -> set[str]:
    """Equipos de esas redes que están en la tabla ARP de Windows (respondieron hace poco)."""
    salida: set[str] = set()
    for f in _tabla("GetIpNetTable", _FilaARP):
        if f.dwType not in (3, 4):                  # dinámica o fija (2 = no respondió)
            continue
        ip = ipaddress.IPv4Address(_ip(f.dwAddr))
        for red in redes:
            if ip in red and ip not in (red.network_address, red.broadcast_address):
                salida.add(str(ip))
    return salida


def equipo_local() -> dict:
    """El nombre y las IPv4 de este computador (lo muestra el instalador)."""
    return {"equipo": socket.gethostname(), "ips": [ip for ip, _ in direcciones_locales()]}


# ---------------------------------------------------------------------------------------------------------------------
# Conectarse a muchos a la vez
# ---------------------------------------------------------------------------------------------------------------------
def _vuelta(destinos: list[tuple[str, int]], espera: float, abiertos: list, vivos: set, candado) -> None:
    pendientes: dict[socket.socket, tuple[str, int]] = {}
    for ip, puerto in destinos:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setblocking(False)
        try:
            codigo = s.connect_ex((ip, puerto))
        except OSError:
            s.close()
            continue
        if codigo == 0:
            with candado:
                abiertos.append((ip, puerto))
                vivos.add(ip)
            s.close()
        elif codigo in (WSAEWOULDBLOCK, EINPROGRESS):
            pendientes[s] = (ip, puerto)
        else:
            if codigo == WSAECONNREFUSED:
                with candado:
                    vivos.add(ip)
            s.close()
    fin = time.monotonic() + espera
    try:
        while pendientes:
            restante = fin - time.monotonic()
            if restante <= 0:
                break
            lista = list(pendientes)
            try:
                _, listos, fallidos = select.select([], lista, lista, restante)
            except (OSError, ValueError):
                break
            for s in set(listos) | set(fallidos):
                destino = pendientes.pop(s, None)
                if destino is None:
                    continue
                try:
                    error = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                except OSError:
                    error = -1
                with candado:
                    if error == 0 and s in listos:
                        abiertos.append(destino)
                        vivos.add(destino[0])
                    elif error == WSAECONNREFUSED:
                        vivos.add(destino[0])
                s.close()
    finally:
        for s in pendientes:
            s.close()


def sondear(destinos: list[tuple[str, int]], espera: float = ESPERA) -> tuple[list[tuple[str, int]], set[str]]:
    """Intenta conectarse a todos los destinos a la vez. Devuelve ([(ip, puerto) que aceptaron], {ip que respondió,
    aunque fuera para rechazar}). Tarda `espera` como mucho (todas las vueltas van en paralelo)."""
    abiertos: list[tuple[str, int]] = []
    vivos: set[str] = set()
    candado = threading.Lock()
    grupos = [destinos[i:i + POR_VUELTA] for i in range(0, len(destinos), POR_VUELTA)]
    hilos = [threading.Thread(target=_vuelta, args=(g, espera, abiertos, vivos, candado), daemon=True)
             for g in grupos[1:]]
    for h in hilos:
        h.start()
    if grupos:
        _vuelta(grupos[0], espera, abiertos, vivos, candado)
    for h in hilos:
        h.join(espera + 2)
    orden = {d: i for i, d in enumerate(destinos)}
    return sorted(set(abiertos), key=lambda d: orden.get(d, 0)), vivos


def _identificar(abiertos: list[tuple[str, int]], instancia: str | None = None) -> list[dict]:
    """Pregunta /salud a cada uno y se queda con los que son Contabilidad (uno por instancia, en orden)."""
    if not abiertos:
        return []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(32, len(abiertos))) as grupo:
        respuestas = list(grupo.map(lambda d: consultar_salud(d[0], d[1]), abiertos))
    salida: list[dict] = []
    vistas: set[str] = set()
    for (ip, puerto), datos in zip(abiertos, respuestas):
        if not es_contabilidad(datos):
            continue
        uno = encontrado(ip, puerto, datos)
        if instancia and uno["instancia"] != instancia:
            continue
        clave = uno["instancia"] or uno["url"]
        if clave in vistas:
            continue
        vistas.add(clave)
        salida.append(uno)
    return salida


# ---------------------------------------------------------------------------------------------------------------------
# Lo que usan la caja y el instalador
# ---------------------------------------------------------------------------------------------------------------------
def buscar(instancia: str | None = None, espera: float = ESPERA) -> list[dict]:
    """Los computadores de la red con Contabilidad abierta ([{url, ip, puerto, equipo, instancia, version, red}]), o
    solo el de esa instancia. Unos segundos como mucho."""
    inicio = time.monotonic()
    prueba = destinos_de_prueba()
    if prueba is not None:
        abiertos, _ = sondear([(ip, p) for ip, ps in prueba for p in ps], espera)
        hallados = _identificar(abiertos, instancia)
    else:
        redes = redes_locales()
        propias = [ip for ip, _ in direcciones_locales()]
        equipos = [str(h) for red in redes for h in red.hosts()]
        abiertos, vivos = sondear([(h, PUERTO_POR_DEFECTO) for h in equipos], espera)
        hallados = _identificar(abiertos, instancia)
        if not (instancia and hallados):            # el de esa instancia ya apareció en el puerto de siempre
            otros = [p for p in puertos() if p != PUERTO_POR_DEFECTO]
            candidatos = sorted(vivos | vecinos(redes) | set(propias), key=ipaddress.IPv4Address)
            if otros and candidatos:
                mas, _ = sondear([(h, p) for h in candidatos for p in otros], espera)
                vistas = {h["instancia"] or h["url"] for h in hallados}
                hallados += [h for h in _identificar(mas, instancia) if (h["instancia"] or h["url"]) not in vistas]
    log.info("Búsqueda en la red: %s computador(es) con Contabilidad en %.1f s", len(hallados),
             time.monotonic() - inicio)
    return hallados


def resolver(equipo: str, espera: float = 3.0) -> list[str]:
    """Las IPv4 de un nombre de computador de la red (o la IP misma). Lista vacía si no se resuelve a tiempo."""
    try:
        return [str(ipaddress.IPv4Address(equipo))]
    except ValueError:
        pass
    resultado: list[str] = []

    def preguntar():
        try:
            for info in socket.getaddrinfo(equipo, None, socket.AF_INET, socket.SOCK_STREAM):
                if info[4][0] not in resultado:
                    resultado.append(info[4][0])
        except (OSError, UnicodeError):
            pass

    hilo = threading.Thread(target=preguntar, daemon=True)
    hilo.start()
    hilo.join(espera)
    return list(resultado)


def _ips_de(equipo: str) -> list[str]:
    """Las IPv4 a las que se puede preguntar por ese nombre o IP. Con CONTABILIDAD_RED_PRUEBA no se preguntan nombres
    a la red: solo sirven las IP de la prueba (y «localhost»)."""
    if destinos_de_prueba() is None:
        return resolver(equipo)
    try:
        ip = str(ipaddress.IPv4Address(equipo))
    except ValueError:
        ip = "127.0.0.1" if equipo.lower() == "localhost" else ""
    return [ip] if ip and _permitida(ip) else []


def probar(texto: str, espera: float = ESPERA) -> list[dict]:
    """El computador que escribió la persona: nombre o IP, con o sin puerto, o «http://…». Sus puertos de
    Contabilidad (solo el escrito, si trae uno). ValueError si lo escrito no es una dirección."""
    url = normalizar_principal(texto)
    if not url:
        raise ValueError("vacio")
    equipo, puerto = partes(url)
    con_puerto = ":" in texto.split("://", 1)[-1].split("/", 1)[0]
    pedidos = [puerto] if con_puerto else None
    abiertos, _ = sondear([(ip, p) for ip in _ips_de(equipo) for p in _puertos_de(ip, pedidos)], espera)
    return _identificar(abiertos)


def localizar(principal: str, instancia: str = "", equipo: str = "") -> dict | None:
    """El computador principal de una caja: en la dirección guardada; si no responde o ya es otro programa, por su
    nombre de equipo (pudo cambiar de IP) y, si no, buscándolo en toda la red. None si no aparece."""
    if principal:
        host, puerto = partes(principal)
        datos = consultar_salud(host, puerto) if _permitida_o_nombre(host, puerto) else None
        if es_contabilidad(datos) and (not instancia or datos.get("instancia") == instancia):
            return encontrado(host, puerto, datos)
    if equipo:
        for uno in probar_equipo(equipo):
            if not instancia or uno["instancia"] == instancia:
                return uno
    hallados = buscar(instancia or None)
    if instancia:
        return hallados[0] if hallados else None
    return hallados[0] if len(hallados) == 1 else None     # sin instancia, solo si no hay duda


def recordar(settings, hallado: dict) -> bool:
    """Si el computador principal cambió de dirección (o faltaban su instancia o su nombre), lo guarda en el
    config.ini de la caja. True si escribió algo."""
    nuevos = {"principal": hallado.get("url", ""), "instancia": hallado.get("instancia", ""),
              "equipo": hallado.get("equipo", "")}
    actuales = {"principal": settings.principal, "instancia": settings.instancia_principal,
                "equipo": settings.equipo_principal}
    cambios = {k: v for k, v in nuevos.items() if v and v != actuales[k]}
    if not cambios or settings.archivo_config is None:
        return False
    try:
        escribir_valores({"puesto": cambios}, settings.archivo_config)
    except (OSError, ErrorDeConfiguracion) as e:
        log.warning("No se pudo guardar la dirección nueva del computador principal: %s", e)
        return False
    log.info("Computador principal actualizado en config.ini: %s", cambios)
    settings.principal = nuevos["principal"] or settings.principal
    settings.instancia_principal = nuevos["instancia"] or settings.instancia_principal
    settings.equipo_principal = nuevos["equipo"] or settings.equipo_principal
    return True


def probar_equipo(equipo: str) -> list[dict]:
    """Los puertos de Contabilidad de un computador por su nombre (lista vacía si el nombre no sirve)."""
    try:
        return probar(equipo)
    except ValueError:
        return []


def _permitida_o_nombre(host: str, puerto: int | None = None) -> bool:
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        return destinos_de_prueba() is None        # un nombre se pregunta solo en la red de verdad
    return _permitida(host, puerto)
