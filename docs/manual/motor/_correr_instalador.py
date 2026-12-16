"""Corre el instalador de Contabilidad para una figura del manual (lo abre motor\\instalador_muestra.py; LEEME, 4.7).

    python -I -B _correr_instalador.py <carpeta del programa> <control.json>

Corre instalador\\instalar.py de las fuentes del programa con sus variables de prueba (docs\\INSTALADOR.md: todo queda en
CONTABILIDAD_PRUEBA, dentro de la corrida) y, antes, le cambia a este proceso (nunca al programa ni al instalador en
disco):
- el computador: su nombre (socket.gethostname) y su dirección (app.red.direcciones_locales) son los de muestra;
- la red: nada sale de este computador. La dirección del principal de muestra va al programa de la corrida
  (127.0.0.1), cualquier otra dirección que no sea 127.0.0.1 se rechaza en el acto y no se pregunta ningún nombre;
- lo que se copia: sin docs\\ (allí está la corrida) y con el config.ini de fábrica (app.config.CONFIG_POR_DEFECTO), no
  el del programa;
- lo que se muestra: las carpetas de la prueba salen como en un computador de verdad (C:\\Users\\marta\\...);
- las pausas: a mitad de la copia o en el permiso de Windows, el instalador espera (<señales>\\<pausa>.en-pausa) hasta
  que el motor capture y cree <señales>\\<pausa>.seguir;
- «Abrir Contabilidad» no abre el programa instalado.
"""
from __future__ import annotations

import ipaddress
import json
import os
import socket
import sys
import time
from pathlib import Path


def _cargar(control: Path) -> dict:
    return json.loads(control.read_text(encoding="utf-8"))


def _esperar_senal(senales: Path, nombre: str, espera: float = 180.0) -> None:
    """Avisa que llegó a la pausa y espera a que el motor diga que siga (o a que pase `espera`)."""
    (senales / f"{nombre}.en-pausa").write_text("1", encoding="ascii")
    fin = time.monotonic() + espera
    while time.monotonic() < fin and not (senales / f"{nombre}.seguir").exists():
        time.sleep(0.1)


def _red_cerrada(mapa: dict[tuple[str, int], tuple[str, int]]) -> None:
    """Las conexiones de este proceso: la del principal de muestra va al programa de la corrida; 127.0.0.1 queda igual;
    cualquier otra va a un puerto cerrado de 127.0.0.1 (se rechaza en el acto, como un equipo sin el programa)."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    cerrado = ("127.0.0.1", s.getsockname()[1])
    s.close()

    def destino(direccion):
        if not isinstance(direccion, tuple) or len(direccion) < 2:
            return direccion
        ip, puerto = str(direccion[0]), int(direccion[1])
        if (ip, puerto) in mapa:
            return mapa[(ip, puerto)]
        if ip in ("127.0.0.1", "localhost"):
            return direccion
        return cerrado

    conectar, conectar_ex = socket.socket.connect, socket.socket.connect_ex
    socket.socket.connect = lambda self, direccion: conectar(self, destino(direccion))
    socket.socket.connect_ex = lambda self, direccion: conectar_ex(self, destino(direccion))
    preguntar = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):
        texto = host.decode() if isinstance(host, bytes) else str(host or "")
        try:
            ipaddress.ip_address(texto)
        except ValueError:
            if texto.lower() not in ("localhost", ""):
                raise socket.gaierror(socket.EAI_NONAME, "nombre no permitido en las capturas del manual")
        return preguntar(host, *args, **kwargs)

    socket.getaddrinfo = getaddrinfo


def main(argv: list[str]) -> int:
    programa, control = Path(argv[0]), Path(argv[1])
    datos = _cargar(control)
    senales = Path(datos["senales"])
    senales.mkdir(parents=True, exist_ok=True)

    # El computador de muestra y la red cerrada, antes de cargar el programa
    socket.gethostname = lambda: datos["equipo"]
    mapa = {(p["ip"], int(p["puerto"])): ("127.0.0.1", int(p["hacia"])) for p in datos.get("principales", [])}
    _red_cerrada(mapa)
    sys.path.insert(0, str(programa))
    from app import red
    from app.config import CONFIG_POR_DEFECTO

    red.direcciones_locales = lambda: [(datos["ip"], "255.255.255.0")]
    from instalador import instalar, motor, sistema

    (senales / "huella.txt").write_text(sistema._huella(str(sistema.prueba())), encoding="ascii")
    # «Abrir Contabilidad» no abre el programa instalado (no se deja nada corriendo en las capturas)
    sistema.abrir_programa = lambda *_a, **_k: False

    # Lo que se copia: sin docs\ y con el config.ini de fábrica
    motor.ELEMENTOS = tuple(e for e in motor.ELEMENTOS if e != "docs")
    fabrica = senales.parent / "config-de-fabrica.ini"
    fabrica.write_text(CONFIG_POR_DEFECTO, encoding="utf-8")
    archivos_del_paquete = motor.archivos_del_paquete

    def archivos(carpeta, con_config):
        lista = archivos_del_paquete(carpeta, False)
        if con_config:
            lista.append((fabrica, Path(motor.CONFIG), fabrica.stat().st_size))
        return lista

    motor.archivos_del_paquete = archivos

    # Las pausas para las capturas
    pausa = datos.get("pausar")
    if pausa == "copia":
        copiar = motor.copiar

        def copiar_con_pausa(lista, destino, avance):
            detenido = [False]

            def avance2(etapa, texto, hecho=0, total=0):
                avance(etapa, texto, hecho, total)
                if not detenido[0] and total and hecho >= total * float(datos.get("fraccion", 0.4)):
                    detenido[0] = True
                    _esperar_senal(senales, "copia")

            return copiar(lista, destino, avance2)

        motor.copiar = copiar_con_pausa
    elif pausa == "permiso":
        dar_permiso = sistema.dar_permiso

        def dar_permiso_con_pausa(*args, **kwargs):
            _esperar_senal(senales, "permiso")
            return dar_permiso(*args, **kwargs)

        sistema.dar_permiso = dar_permiso_con_pausa

    # Lo que se muestra: las carpetas de la prueba como en un computador de verdad
    reemplazos = [(str(a), str(b)) for a, b in datos.get("reemplazos", [])]
    enviar_json = instalar.Manejador._json

    def _json(self, respuesta, codigo: int = 200):
        texto = json.dumps(respuesta, ensure_ascii=False)
        for real, muestra in reemplazos:
            texto = texto.replace(json.dumps(real, ensure_ascii=False)[1:-1],
                                  json.dumps(muestra, ensure_ascii=False)[1:-1])
        return enviar_json(self, json.loads(texto), codigo)

    instalar.Manejador._json = _json
    return instalar.main([])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
