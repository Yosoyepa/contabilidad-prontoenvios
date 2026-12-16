"""Edge sin ventana (headless) manejado por el protocolo DevTools, sin dependencias.

Basado en el cliente de las pruebas de Interacción (teclado y ratón reales). Cada Navegador usa su propio perfil
temporal dentro de la carpeta de trabajo del manual y su propio puerto de DevTools; cerrar() termina el proceso y
borra el perfil. Edge entra al grupo de procesos de la corrida (motor/procesos.py).

Además de Page y Runtime escucha Network y Log: anota las respuestas del programa con error (400 o más) y los
archivos que no cargaron (self.red), para que una pantalla rota no se capture como si estuviera bien. Los errores del
protocolo y de JavaScript salen como ErrorDeNavegador, con un mensaje en español.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import time
import urllib.request
from pathlib import Path

from . import procesos
from .rutas import ErrorDelManual, edge


class ErrorDeNavegador(ErrorDelManual):
    """Edge respondió con un error, no respondió a tiempo o se cerró."""


class WS:
    """WebSocket mínimo (cliente, texto) para hablar con DevTools."""

    def __init__(self, url: str):
        hostport, path = url[5:].split("/", 1)
        host, port = hostport.split(":")
        self.sock = socket.create_connection((host, int(port)))
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        head, self.buf = buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0] + b" ":
            raise ErrorDelManual("Edge no aceptó la conexión de DevTools.")
        self.parts: list[bytes] = []

    def send(self, text: str | bytes, opcode: int = 0x1) -> None:
        data = text.encode("utf-8") if isinstance(text, str) else text
        mask = os.urandom(4)
        n = len(data)
        if n < 126:
            header = struct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 65536:
            header = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            header = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        self.sock.sendall(header + mask + masked)

    def _parse(self):
        b = self.buf
        if len(b) < 2:
            return None
        n = b[1] & 0x7F
        pos = 2
        if n == 126:
            if len(b) < 4:
                return None
            n = struct.unpack("!H", b[2:4])[0]
            pos = 4
        elif n == 127:
            if len(b) < 10:
                return None
            n = struct.unpack("!Q", b[2:10])[0]
            pos = 10
        if b[1] & 0x80:
            pos += 4
        if len(b) < pos + n:
            return None
        payload = b[pos:pos + n]
        self.buf = b[pos + n:]
        return b[0] & 0x80, b[0] & 0x0F, payload

    def recv(self, timeout: float | None = None) -> str | None:
        fin_tiempo = None if timeout is None else time.time() + timeout
        while True:
            marco = self._parse()
            if marco is None:
                restante = None if fin_tiempo is None else fin_tiempo - time.time()
                if restante is not None and restante <= 0:
                    return None
                self.sock.settimeout(restante)
                try:
                    chunk = self.sock.recv(1 << 20)
                except (TimeoutError, socket.timeout):
                    return None
                if not chunk:
                    raise ConnectionError("websocket cerrado")
                self.buf += chunk
                continue
            fin, opcode, payload = marco
            if opcode == 0x8:
                raise ConnectionError("websocket cerrado por el navegador")
            if opcode == 0x9:
                self.send(payload, 0xA)
                continue
            if opcode == 0xA:
                continue
            self.parts.append(payload)
            if fin:
                texto = b"".join(self.parts).decode("utf-8")
                self.parts = []
                return texto

    def cerrar(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


VK = {"Enter": 13, "Tab": 9, "Escape": 27, "Backspace": 8, "Delete": 46, "ArrowLeft": 37, "ArrowUp": 38,
      "ArrowRight": 39, "ArrowDown": 40, "Home": 36, "End": 35, " ": 32,
      **{f"F{i}": 111 + i for i in range(1, 13)}}

# Cuenta los pedidos en curso (fetch y XMLHttpRequest) para saber cuándo la pantalla terminó de cargar sus datos.
VIGIA_DE_RED = r"""
(() => {
  if (window.__manualPendientes !== undefined) return;
  window.__manualPendientes = 0;
  const f = window.fetch;
  window.fetch = function () {
    window.__manualPendientes++;
    return f.apply(this, arguments).finally(() => { window.__manualPendientes--; });
  };
  const abrir = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    window.__manualPendientes++;
    this.addEventListener('loadend', () => { window.__manualPendientes--; }, { once: true });
    return abrir.apply(this, arguments);
  };
})();
"""


class Navegador:
    def __init__(self, puerto: int, perfil: Path, ancho: int = 1366, alto: int = 697, escala: float = 1.0,
                 trabajo: Path | None = None, sitio: str = ""):
        self.perfil = Path(perfil)
        shutil.rmtree(self.perfil, ignore_errors=True)
        self.perfil.mkdir(parents=True, exist_ok=True)
        self.puerto = puerto
        self.sitio = sitio                  # «http://127.0.0.1:8811»: de ahí se anotan los errores de red
        self.ancho, self.alto, self.escala = ancho, alto, escala
        if _puerto_ocupado(puerto):
            raise ErrorDelManual(f"El puerto {puerto} de DevTools ya está en uso: lo tiene {procesos.quien_usa(puerto)}."
                                 " Ciérrelo o cambie el puerto (variables MANUAL_DEVTOOLS_*).")
        args = [edge(), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                "--disable-extensions", "--hide-scrollbars", "--mute-audio", "--disable-sync",
                "--disable-background-networking", "--disable-component-update", "--lang=es",
                "--disable-features=Translate,msEdgeTranslate,msHubApps,AutofillServerCommunication",
                "--force-color-profile=srgb", f"--user-data-dir={self.perfil}", f"--window-size={ancho},{alto}",
                f"--remote-debugging-port={puerto}", "about:blank"]
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        procesos.anotar(self.proc, "Edge", puerto, Path(trabajo) if trabajo else self.perfil.parent)
        pagina = None
        for _ in range(200):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/json", timeout=2) as r:
                    tabs = json.load(r)
                pagina = next(t for t in tabs if t.get("type") == "page")
                break
            except Exception:
                time.sleep(0.15)
        if not pagina:
            self.cerrar()
            raise ErrorDelManual("Edge no abrió el puerto de DevTools.")
        self.ws = WS(pagina["webSocketDebuggerUrl"])
        self.id = 0
        self.respuestas: dict[int, dict] = {}
        self.consola: list[str] = []
        self.red: list[str] = []               # respuestas del programa con error y archivos que no cargaron
        self._pedidos: dict[str, str] = {}     # requestId -> url (para nombrar lo que no cargó)
        self.ll("Page.enable")
        self.ll("Runtime.enable")
        self.ll("Network.enable")
        self.ll("Log.enable")
        self.ll("Page.addScriptToEvaluateOnNewDocument", {"source": VIGIA_DE_RED})
        self.ll("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
        self.medidas(ancho, alto, escala)

    def medidas(self, ancho: int, alto: int, escala: float) -> None:
        self.ancho, self.alto, self.escala = ancho, alto, escala
        self.ll("Emulation.setDeviceMetricsOverride", {"width": ancho, "height": alto, "deviceScaleFactor": escala,
                                                       "mobile": False})

    # ------------------------------------------------------------ protocolo
    def ll(self, metodo: str, params: dict | None = None, espera: float = 60) -> dict:
        self.id += 1
        mid = self.id
        try:
            self.ws.send(json.dumps({"id": mid, "method": metodo, "params": params or {}}))
            fin = time.time() + espera
            while True:
                if mid in self.respuestas:
                    r = self.respuestas.pop(mid)
                    if "error" in r:
                        detalle = r["error"].get("message", r["error"]) if isinstance(r["error"], dict) else r["error"]
                        raise ErrorDeNavegador(f"Edge respondió con un error a «{metodo}»: {detalle}.")
                    return r.get("result", {})
                restante = fin - time.time()
                if restante <= 0:
                    raise ErrorDeNavegador(f"Edge no respondió a tiempo a «{metodo}» ({espera:.0f} s).")
                txt = self.ws.recv(restante)
                if txt is not None:
                    self._despachar(json.loads(txt))
        except (ConnectionError, OSError) as e:
            raise ErrorDeNavegador(f"Edge se cerró o dejó de responder ({e}).") from None

    def _despachar(self, msg: dict) -> None:
        if "id" in msg:
            self.respuestas[msg["id"]] = msg
            return
        metodo = msg.get("method")
        p = msg.get("params") or {}
        if metodo == "Network.requestWillBeSent":
            self._pedidos[p.get("requestId", "")] = (p.get("request") or {}).get("url", "")
        elif metodo == "Network.responseReceived":
            r = p.get("response") or {}
            url, estado = r.get("url", ""), int(r.get("status") or 0)
            if estado >= 400 and self._del_programa(url):
                self.red.append(f"{url[len(self.sitio):] or url} respondió {estado}")
        elif metodo == "Network.loadingFailed":
            url = self._pedidos.pop(p.get("requestId", ""), "")
            if not p.get("canceled") and self._del_programa(url):
                self.red.append(f"{url[len(self.sitio):] or url} no cargó ({p.get('errorText', '')})")
        elif metodo == "Network.loadingFinished":
            self._pedidos.pop(p.get("requestId", ""), None)
        elif metodo == "Log.entryAdded":
            e = p.get("entry") or {}
            if e.get("level") == "error" and e.get("source") != "network":
                self.consola.append("LOG: " + str(e.get("text", ""))[:300])
        elif metodo == "Page.javascriptDialogOpening":
            # Un cuadro nativo (alert, confirm) no debería aparecer en el programa: se cierra y se anota
            self.consola.append("DIALOGO NATIVO: " + msg["params"].get("message", ""))
            self.ws.send(json.dumps({"id": 10 ** 9, "method": "Page.handleJavaScriptDialog",
                                     "params": {"accept": False}}))
        elif metodo == "Runtime.consoleAPICalled":
            p = msg["params"]
            if p.get("type") in ("error", "warning", "assert"):
                self.consola.append(p["type"] + ": " + " ".join(
                    str(a.get("value", a.get("description", ""))) for a in p.get("args", [])))
        elif metodo == "Runtime.exceptionThrown":
            d = msg["params"]["exceptionDetails"]
            self.consola.append("EXCEPCION: " + str(d.get("exception", {}).get("description") or d.get("text")))

    def _del_programa(self, url: str) -> bool:
        return bool(self.sitio) and url.startswith(self.sitio) and "favicon" not in url

    def esperar(self, segundos: float) -> None:
        fin = time.time() + segundos
        try:
            while True:
                restante = fin - time.time()
                if restante <= 0:
                    return
                txt = self.ws.recv(restante)
                if txt is not None:
                    self._despachar(json.loads(txt))
        except (ConnectionError, OSError) as e:
            raise ErrorDeNavegador(f"Edge se cerró o dejó de responder ({e}).") from None

    # ------------------------------------------------------------ página
    def js(self, expresion: str, espera: float = 60):
        r = self.ll("Runtime.evaluate", {"expression": expresion, "returnByValue": True, "awaitPromise": True,
                                         "userGesture": True}, espera)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            detalle = str(d.get("exception", {}).get("description") or d.get("text")).splitlines()[0]
            raise ErrorDeNavegador(f"Error de JavaScript en la página: {detalle}")
        return r.get("result", {}).get("value")

    def estado_http(self) -> int:
        """Estado HTTP del documento cargado (200, 404…); 0 si no se sabe."""
        try:
            return int(self.js("(performance.getEntriesByType('navigation')[0] || {}).responseStatus || 0") or 0)
        except ErrorDeNavegador:
            return 0

    def ir(self, url: str, tiempo: float = 30) -> None:
        self.ll("Page.navigate", {"url": url})
        self.esperar(0.15)
        self.quieta(tiempo)

    def quieta(self, tiempo: float = 30, calma: float = 0.35) -> None:
        """Espera a que la página termine de cargar: documento completo, letras listas, Alpine iniciado y ningún
        pedido en curso durante `calma` segundos."""
        fin = time.time() + tiempo
        tranquila_desde = None
        while time.time() < fin:
            try:
                estado = self.js("""(() => ({
                  listo: document.readyState === 'complete',
                  letras: !document.fonts || document.fonts.status === 'loaded',
                  alpine: !document.querySelector('[x-data]') || !!(window.Alpine && document.querySelector('[x-data]')._x_dataStack),
                  pendientes: window.__manualPendientes || 0
                }))()""", espera=10)
            except ErrorDeNavegador:
                estado = None
            if estado and estado["listo"] and estado["letras"] and estado["alpine"] and not estado["pendientes"]:
                tranquila_desde = tranquila_desde or time.time()
                if time.time() - tranquila_desde >= calma:
                    return
            else:
                tranquila_desde = None
            self.esperar(0.08)
        raise ErrorDelManual("La página no terminó de cargar a tiempo: " + self.js("location.href"))

    def captura(self, ruta: Path, recorte: dict | None = None) -> None:
        params: dict = {"format": "png", "captureBeyondViewport": False}
        if recorte:
            params["clip"] = {"x": recorte["x"], "y": recorte["y"], "width": recorte["w"], "height": recorte["h"],
                              "scale": 1}
        r = self.ll("Page.captureScreenshot", params)
        Path(ruta).write_bytes(base64.b64decode(r["data"]))

    def pdf(self, ruta: Path, **opciones) -> None:
        params = {"printBackground": True, "preferCSSPageSize": True, "displayHeaderFooter": False,
                  "marginTop": 0, "marginBottom": 0, "marginLeft": 0, "marginRight": 0,
                  "transferMode": "ReturnAsBase64"}
        params.update(opciones)
        r = self.ll("Page.printToPDF", params, 300)
        Path(ruta).write_bytes(base64.b64decode(r["data"]))

    # ------------------------------------------------------------ teclado y ratón reales
    def tecla(self, key: str, modificadores: int = 0) -> None:
        params = {"key": key, "modifiers": modificadores}
        if len(key) == 1:
            params.update(code=("Digit" + key) if key.isdigit() else ("Key" + key.upper()) if key.isalpha() else "",
                          windowsVirtualKeyCode=ord(key.upper()) if key.isalnum() and key.isascii() else 0,
                          text=key, unmodifiedText=key)
        else:
            params.update(code=key, windowsVirtualKeyCode=VK.get(key, 0))
            if key == "Enter":
                params.update(text="\r", unmodifiedText="\r")
        self.ll("Input.dispatchKeyEvent", {"type": "keyDown", **params})
        params.pop("text", None)
        params.pop("unmodifiedText", None)
        self.ll("Input.dispatchKeyEvent", {"type": "keyUp", **params})

    def combo(self, key: str, ctrl: bool = False, shift: bool = False, alt: bool = False) -> None:
        mods = (2 if ctrl else 0) | (8 if shift else 0) | (1 if alt else 0)
        if len(key) == 1:
            params = {"key": key.lower() if not shift else key.upper(),
                      "code": ("Digit" + key) if key.isdigit() else "Key" + key.upper(),
                      "windowsVirtualKeyCode": ord(key.upper())}
        else:
            params = {"key": key, "code": key, "windowsVirtualKeyCode": VK.get(key, 0)}
        params["modifiers"] = mods
        orden = [("Control", 17, 2, ctrl), ("Shift", 16, 8, shift), ("Alt", 18, 1, alt)]
        actuales = 0
        for nombre, vk, bit, activo in orden:
            if activo:
                actuales |= bit
                self.ll("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": nombre, "code": nombre + "Left",
                                                   "windowsVirtualKeyCode": vk, "modifiers": actuales})
        self.ll("Input.dispatchKeyEvent", {"type": "rawKeyDown", **params})
        self.ll("Input.dispatchKeyEvent", {"type": "keyUp", **params})
        for nombre, vk, bit, activo in reversed(orden):
            if activo:
                actuales &= ~bit
                self.ll("Input.dispatchKeyEvent", {"type": "keyUp", "key": nombre, "code": nombre + "Left",
                                                   "windowsVirtualKeyCode": vk, "modifiers": actuales})

    def escribir(self, texto: str, pausa: float = 0.01) -> None:
        for c in texto:
            if c.isascii():
                self.tecla(c)
            else:   # letras con tilde y otros: como las manda el teclado (texto sin código de tecla)
                self.ll("Input.insertText", {"text": c})
            if pausa:
                time.sleep(pausa)

    def raton(self, tipo: str, x: float, y: float, clics: int = 1, botones: int = 1) -> None:
        self.ll("Input.dispatchMouseEvent", {"type": tipo, "x": x, "y": y, "button": "left", "buttons": botones,
                                             "clickCount": clics})

    def clic(self, x: float, y: float, doble: bool = False) -> None:
        self.raton("mouseMoved", x, y, 0, 0)
        self.raton("mousePressed", x, y, 1)
        self.raton("mouseReleased", x, y, 1, 0)
        if doble:
            time.sleep(0.06)
            self.raton("mousePressed", x, y, 2)
            self.raton("mouseReleased", x, y, 2, 0)

    def mover(self, x: float, y: float) -> None:
        self.raton("mouseMoved", x, y, 0, 0)

    def cerrar(self) -> None:
        try:
            self.ws.cerrar()
        except Exception:
            pass
        try:
            procesos.cerrar_arbol(self.proc.pid)
        except Exception:
            pass
        for _ in range(40):
            if self.proc.poll() is not None:
                break
            time.sleep(0.1)
        for _ in range(20):
            shutil.rmtree(self.perfil, ignore_errors=True)
            if not self.perfil.exists():
                break
            time.sleep(0.25)


def _puerto_ocupado(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", puerto)) == 0
