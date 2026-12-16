"""Corre el programa de contabilidad para las capturas del manual, en un proceso aparte.

    python.exe -I servidor_programa.py <carpeta_de_datos> <puerto> [<carpeta_del_programa>]

- Usa SOLO la carpeta de datos que recibe (la de muestra, que el taller crea y borra); nunca la carpeta «datos»
  del programa. La misma carpeta queda en CONTABILIDAD_DATOS para todo lo que la lea.
- La carpeta del programa (la que tiene app\\) llega como tercer argumento (motor/programa.py la pasa siempre); sin
  él, es la que está tres carpetas arriba de este archivo.
- Atiende solo en 127.0.0.1.
- En este proceso, y solo aquí, se anulan las funciones que abrirían ventanas de Windows (Explorador, cuadros de
  elegir carpeta o archivo): «¿Olvidó la contraseña?» y los demás flujos se pueden capturar sin abrir nada en la
  pantalla. El nombre del computador es el de muestra (CONTABILIDAD-1). El programa no se modifica.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PROGRAMA = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROGRAMA))
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


def main() -> int:
    datos = Path(sys.argv[1]).resolve()
    puerto = int(sys.argv[2])
    os.environ["CONTABILIDAD_DATOS"] = str(datos)

    import uvicorn

    from app.config import Settings
    from app.main import create_app
    from app.services import escritorio

    def sin_ventana(*_args, **_kwargs):
        return None

    for nombre in ("abrir_carpeta", "mostrar_archivo", "elegir_carpeta", "elegir_archivo"):
        if hasattr(escritorio, nombre):
            setattr(escritorio, nombre, sin_ventana)
    os.startfile = sin_ventana  # type: ignore[attr-defined]  # red de seguridad: nada abre ventanas
    # El nombre de este computador no sale en ninguna figura: /salud (lo que ve una caja al buscar al principal, LEEME
    # 4.7) dice el del computador principal de muestra
    import socket

    socket.gethostname = lambda: "CONTABILIDAD-1"

    app = create_app(Settings(data_dir=datos, host="127.0.0.1", puerto=puerto, abrir_navegador=False))
    print(f"listo {puerto}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=puerto, log_level="warning", access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
