"""Instalador (instalador/, docs/INSTALADOR.md): el paquete que arma construir.py, el motor (instalar, actualizar,
cambiar opciones, desinstalar), lo que toca de Windows y la página del instalador.

Todo con CONTABILIDAD_PRUEBA=<carpeta temporal>: la instalación, el Escritorio, el menú Inicio y la carpeta local quedan
dentro de ella; la entrada de «Aplicaciones instaladas» va a una clave de prueba (HKCU\\Software\\ContabilidadEU-pruebas)
que se borra al terminar, y el permiso de Windows se simula (permiso.json). Se instala un programa de mentira, chico;
solo las pruebas del paquete usan el programa de verdad. La búsqueda en la red se limita a 127.0.0.1.
"""
from __future__ import annotations

import contextlib
import http.client
import http.server
import json
import re
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest

from app import __version__, ventana
from app.config import CONFIG_POR_DEFECTO, cargar_settings, escribir_valores
from instalador import construir, motor, sistema

RAIZ = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------------------------------------------------
# Un computador de prueba y un paquete de mentira
# ---------------------------------------------------------------------------------------------------------------------
def hacer_origen(carpeta: Path, version: str) -> Path:
    """La carpeta «programa» de un paquete de mentira (lo mínimo que copia el instalador)."""
    (carpeta / "app").mkdir(parents=True)
    (carpeta / "app" / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    (carpeta / "app" / "main.py").write_text("# programa de prueba\n", encoding="utf-8")
    python = carpeta / "runtime" / "python"
    python.mkdir(parents=True)
    (python / "pythonw.exe").write_bytes(b"MZ de prueba")
    (python / "python.exe").write_bytes(b"MZ de prueba")
    (carpeta / "lanzador").mkdir()
    shutil.copy2(RAIZ / "lanzador" / "contabilidad.ico", carpeta / "lanzador" / "contabilidad.ico")
    (carpeta / "instalador").mkdir()
    (carpeta / "instalador" / "version.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    (carpeta / "instalador" / "instalar.py").write_text("# instalador de prueba\n", encoding="utf-8")
    (carpeta / "docs").mkdir()
    (carpeta / "docs" / "Manual de uso.pdf").write_bytes(b"%PDF-1.4 de prueba")
    (carpeta / "run.py").write_text("# run de prueba\n", encoding="utf-8")
    (carpeta / "config.ini").write_text(CONFIG_POR_DEFECTO, encoding="utf-8")
    return carpeta


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Un computador de prueba: nada toca el Escritorio, el menú Inicio, el registro ni el Firewall de verdad."""
    raiz = tmp_path / "pc"
    monkeypatch.setenv("CONTABILIDAD_PRUEBA", str(raiz))
    monkeypatch.delenv("CONTABILIDAD_PRUEBA_PERMISO", raising=False)
    monkeypatch.delenv("CONTABILIDAD_DATOS", raising=False)
    monkeypatch.setenv("CONTABILIDAD_RED_PRUEBA", f"127.0.0.1:{puerto_cerrado()}")
    assert sistema.clave_registro().startswith(sistema.RAIZ_PRUEBAS + "\\")
    yield raiz
    sistema.borrar_registro()
    assert sistema.leer_registro() is None


@pytest.fixture
def origen(tmp_path):
    return hacer_origen(tmp_path / "paquete-1.1.0" / "programa", "1.1.0")


def destino_de(pc: Path) -> Path:
    return pc / "Programs" / "Contabilidad"


def pythonw_de(destino: Path) -> Path:
    return sistema.real(destino) / "runtime" / "python" / "pythonw.exe"


def puerto_cerrado() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PRINCIPAL = {"modo": "principal", "cajas": True}
SOLO_ESTE = {"modo": "principal", "cajas": False}
CAJA = {"modo": "caja", "principal": {"url": "192.168.40.87", "instancia": "abc123", "equipo": "PRINCIPAL-1"}}


# ---------------------------------------------------------------------------------------------------------------------
# Lo que toca de Windows, en pruebas
# ---------------------------------------------------------------------------------------------------------------------
def test_en_pruebas_nada_toca_el_sistema(pc):
    assert sistema.carpeta_destino() == pc / "Programs" / "Contabilidad"
    assert ventana.carpeta_escritorio() == pc / "Escritorio" and ventana.carpeta_menu_inicio() == pc / "Menu Inicio"
    assert ventana.carpeta_local() == pc / "Local" / "ContabilidadEU"
    assert sistema.clave_registro().endswith("\\" + sistema.CLAVE_APP)
    assert not sistema.clave_registro().startswith(sistema.RAIZ_DESINSTALAR)


def test_estado_del_permiso_simulado(pc, tmp_path):
    d = destino_de(pc)
    assert sistema.estado_permiso(d) == {
        "consultado": True, "regla": False, "de_esta_copia": False, "publicas": ["Red de prueba"], "listo": False,
        "redes": [{"nombre": "Red de prueba", "categoria": "Public", "interfaz": "Ethernet"}]}
    assert sistema.dar_permiso(d) == "si"
    e = sistema.estado_permiso(d)
    assert e["listo"] is True and e["de_esta_copia"] is True and e["publicas"] == []
    assert sistema.estado_permiso(tmp_path / "otra")["de_esta_copia"] is False    # la regla es para el pythonw.exe de d
    assert sistema.quitar_permiso() == "si" and sistema.estado_permiso(d)["regla"] is False


def test_versiones(origen):
    assert sistema.version_en(origen) == "1.1.0" and motor.version_del_paquete(origen) == "1.1.0"
    assert sistema.version_en(origen.parent) == ""
    assert sistema.comparar_versiones("1.0.0", "1.1.0") == -1
    assert sistema.comparar_versiones("1.1", "1.1.0") == 0
    assert sistema.comparar_versiones("1.10.0", "1.9.9") == 1


# ---------------------------------------------------------------------------------------------------------------------
# Instalar
# ---------------------------------------------------------------------------------------------------------------------
def test_instalar_el_computador_principal_con_cajas(pc, origen):
    etapas = []
    r = motor.instalar(PRINCIPAL, lambda etapa, *a, **k: etapas.append(etapa), carpeta_origen=origen)
    d = destino_de(pc)
    assert r["operacion"] == "instalar" and r["version"] == "1.1.0" and r["modo"] == "principal" and r["cajas"] is True
    for nombre in ("run.py", "config.ini", "app/__init__.py", "runtime/python/pythonw.exe", "lanzador/contabilidad.ico",
                   "instalador/version.json", "docs/Manual de uso.pdf"):
        assert (d / nombre).is_file(), nombre
    assert not (d / "datos").exists()                        # los datos los crea el programa al abrirse
    assert not d.with_name("Contabilidad.nuevo").exists() and not d.with_name("Contabilidad.anterior").exists()
    s = cargar_settings(d / "config.ini", base_dir=d)
    assert s.host == "0.0.0.0" and s.puerto == 8765 and not s.es_puesto
    assert "; 127.0.0.1 = solo este computador." in (d / "config.ini").read_text(encoding="utf-8")
    # Accesos directos (Escritorio y menú Inicio) que abren la copia instalada con su propio pythonw.exe
    lnks = [pc / "Escritorio" / "Contabilidad.lnk", pc / "Menu Inicio" / "Contabilidad.lnk"]
    assert sorted(r["accesos"]) == sorted(map(str, lnks))
    for lnk in lnks:
        info = ventana.leer_acceso_directo(lnk)
        assert info == {"destino": str(pythonw_de(d)), "argumentos": f'"{sistema.real(d) / "run.py"}" --ventana',
                        "descripcion": ventana.DESCRIPCION}
    # Entrada de «Aplicaciones instaladas» (clave de prueba)
    reg = sistema.leer_registro()
    real = sistema.real(d)
    assert reg["DisplayName"] == "Contabilidad" and reg["DisplayVersion"] == "1.1.0"
    assert reg["Publisher"] == "EU Logística del Sur" and reg["InstallLocation"] == str(real)
    assert reg["DisplayIcon"] == str(real / "lanzador" / "contabilidad.ico")
    assert reg["UninstallString"] == f'"{pythonw_de(d)}" -I "{real / "instalador" / "instalar.py"}" --desinstalar'
    assert reg["NoModify"] == 1 and reg["NoRepair"] == 1 and reg["EstimatedSize"] >= 1
    assert re.fullmatch(r"\d{8}", reg["InstallDate"])
    # Permiso de Windows (simulado): la regla para el pythonw.exe instalado y la red como Privada
    assert r["permiso"] == "si" and r["listo"] is True and r["publicas"] == []
    simulado = json.loads((pc / "permiso.json").read_text(encoding="utf-8"))
    assert simulado["regla"] is True and simulado["programa"] == str(pythonw_de(d))
    assert [x["categoria"] for x in simulado["redes"]] == ["Private"]
    assert etapas[0] == "preparar" and "copiar" in etapas and "permiso" in etapas and etapas[-1] == "listo"


def test_instalar_una_caja(pc, origen):
    r = motor.instalar(CAJA, carpeta_origen=origen)
    d = destino_de(pc)
    s = cargar_settings(d / "config.ini", base_dir=d)
    assert s.es_puesto and s.principal == "http://192.168.40.87:8765/"
    assert s.instancia_principal == "abc123" and s.equipo_principal == "PRINCIPAL-1"
    assert s.host == "127.0.0.1"                              # la caja no atiende a la red
    assert r["modo"] == "caja" and r["cajas"] is False and r["principal"] == "http://192.168.40.87:8765/"
    assert r["equipo_principal"] == "PRINCIPAL-1" and r["permiso"] == "no hacía falta"
    assert not (pc / "permiso.json").exists()
    assert motor.instalada()["modo"] == "caja"


@pytest.mark.parametrize("respuesta", ["no", "error"])
def test_sin_el_permiso_de_windows_el_programa_no_atiende_a_la_red(pc, origen, monkeypatch, respuesta):
    """R1-02: sin el permiso, host = 127.0.0.1 (así no sale el aviso del Firewall al abrir el programa)."""
    monkeypatch.setenv("CONTABILIDAD_PRUEBA_PERMISO", respuesta)
    r = motor.instalar(PRINCIPAL, carpeta_origen=origen)
    d = destino_de(pc)
    assert r["permiso"] == respuesta and r["listo"] is False
    assert cargar_settings(d / "config.ini", base_dir=d).host == "127.0.0.1"
    assert r["cajas"] is False and r["pidio_cajas"] is True and r["modo"] == "principal"
    assert sistema.estado_permiso(d)["regla"] is False
    # Después, con «Cambiar opciones», el permiso se da y recién entonces atiende a la red
    monkeypatch.setenv("CONTABILIDAD_PRUEBA_PERMISO", "si")
    r = motor.cambiar(PRINCIPAL)
    assert r["permiso"] == "si" and r["listo"] is True and r["cajas"] is True
    assert cargar_settings(d / "config.ini", base_dir=d).host == "0.0.0.0"


def test_si_quitaron_la_regla_y_windows_no_la_vuelve_a_dar(pc, origen, monkeypatch):
    motor.instalar(PRINCIPAL, carpeta_origen=origen)
    d = destino_de(pc)
    assert cargar_settings(d / "config.ini", base_dir=d).host == "0.0.0.0"
    (pc / "permiso.json").unlink()                                        # alguien quitó la regla del Firewall
    monkeypatch.setenv("CONTABILIDAD_PRUEBA_PERMISO", "no")
    r = motor.cambiar(PRINCIPAL)
    assert r["permiso"] == "no" and r["cajas"] is False and r["pidio_cajas"] is True
    assert cargar_settings(d / "config.ini", base_dir=d).host == "127.0.0.1"


def test_cambiar_sin_cambios_no_toca_el_host(pc, origen, monkeypatch):
    motor.instalar(PRINCIPAL, carpeta_origen=origen)
    d = destino_de(pc)
    escritos = []
    original = motor.escribir_valores
    monkeypatch.setattr(motor, "escribir_valores", lambda valores, archivo: escritos.append(valores) or
                        original(valores, archivo))
    assert motor.cambiar(PRINCIPAL)["permiso"] == "ya"
    assert all("servidor" not in v for v in escritos)                   # nunca pasó por 127.0.0.1
    assert cargar_settings(d / "config.ini", base_dir=d).host == "0.0.0.0"


@pytest.mark.parametrize("opciones, texto", [
    ({}, "principal o una caja"),
    ({"modo": "otro"}, "principal o una caja"),
    ({"modo": "caja"}, "Falta el computador principal"),
    ({"modo": "caja", "principal": {"url": "dos palabras"}}, "Falta el computador principal"),
])
def test_opciones_que_no_sirven(opciones, texto):
    with pytest.raises(motor.ErrorDeInstalacion, match=texto):
        motor.validar_opciones(opciones)


def test_opciones_que_sirven():
    assert motor.validar_opciones({"modo": "principal", "cajas": 1}) == {"modo": "principal", "cajas": True,
                                                                          "principal": None}
    o = motor.validar_opciones({"modo": "caja", "cajas": True, "principal": {"url": "http://PC-1:8770/",
                                                                             "instancia": "x" * 100}})
    assert o == {"modo": "caja", "cajas": False, "principal": {"url": "http://PC-1:8770/", "instancia": "x" * 64,
                                                               "equipo": ""}}


def test_un_acceso_directo_ajeno_no_se_toca(pc, origen):
    ajeno = pc / "Escritorio" / "Contabilidad.lnk"
    assert ventana.crear_acceso_directo(ajeno, Path(r"C:\Windows\notepad.exe"), "", Path(r"C:\Windows"),
                                        Path("no-hay.ico"), "Otro programa", "Otro.Programa")
    r = motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    alterno = pc / "Escritorio" / sistema.ACCESO_ALTERNO
    assert ventana.leer_acceso_directo(ajeno)["descripcion"] == "Otro programa"
    assert str(alterno) in r["accesos"] and ventana.leer_acceso_directo(alterno)["descripcion"] == ventana.DESCRIPCION
    motor.desinstalar()
    assert ajeno.exists() and not alterno.exists()


def test_el_acceso_directo_de_otra_copia_pasa_a_la_instalada(pc, origen, tmp_path):
    otra = tmp_path / "Contabilidad Madre"
    lnk = pc / "Escritorio" / "Contabilidad.lnk"
    assert ventana.crear_acceso_directo(lnk, otra / "runtime" / "python" / "pythonw.exe", f'"{otra / "run.py"}" --ventana',
                                        otra, Path("no-hay.ico"), ventana.DESCRIPCION, ventana.ID_APP)
    motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    assert ventana.copia_que_abre(ventana.leer_acceso_directo(lnk)) == sistema.real(destino_de(pc))


def test_se_reconoce_la_instalacion_sin_la_entrada_de_windows(pc, origen):
    assert motor.instalada() is None
    motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    assert motor.instalada()["registrada"] is True
    sistema.borrar_registro()
    info = motor.instalada()
    assert info["registrada"] is False and Path(info["carpeta"]) == destino_de(pc) and info["version"] == "1.1.0"


# ---------------------------------------------------------------------------------------------------------------------
# Actualizar y reparar
# ---------------------------------------------------------------------------------------------------------------------
def test_actualizar_conserva_datos_configuracion_y_lo_demas(pc, origen, tmp_path):
    motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    d = destino_de(pc)
    (d / "app" / "viejo.py").write_text("# solo en la 1.1.0\n", encoding="utf-8")
    (d / "datos" / "adjuntos").mkdir(parents=True)
    (d / "datos" / "contabilidad.db").write_bytes(b"libros de la oficina")
    (d / "datos" / "adjuntos" / "factura.pdf").write_bytes(b"%PDF")
    (d / "notas.txt").write_text("de la persona", encoding="utf-8")
    escribir_valores({"servidor": {"puerto": "8790"}}, d / "config.ini")
    with open(d / "config.ini", "a", encoding="utf-8") as f:
        f.write("; anotación de la oficina\n")
    config_antes = (d / "config.ini").read_bytes()
    nuevo = hacer_origen(tmp_path / "paquete-1.2.0" / "programa", "1.2.0")
    r = motor.instalar(None, destino=d, carpeta_origen=nuevo)
    assert r["operacion"] == "actualizar" and r["version"] == "1.2.0" and r["tiene_datos"] is True
    assert sistema.version_en(d) == "1.2.0" and not (d / "app" / "viejo.py").exists()
    assert (d / "config.ini").read_bytes() == config_antes
    assert (d / "datos" / "contabilidad.db").read_bytes() == b"libros de la oficina"
    assert (d / "datos" / "adjuntos" / "factura.pdf").exists() and (d / "notas.txt").exists()
    assert not d.with_name("Contabilidad.nuevo").exists() and not d.with_name("Contabilidad.anterior").exists()
    assert sistema.leer_registro()["DisplayVersion"] == "1.2.0"


def test_actualizar_no_pide_permisos(pc, origen, monkeypatch):
    motor.instalar(PRINCIPAL, carpeta_origen=origen)
    d = destino_de(pc)
    monkeypatch.setattr(sistema, "dar_permiso", lambda *a, **k: pytest.fail("al actualizar no se pide permiso"))
    r = motor.instalar(None, destino=d, carpeta_origen=origen)          # reparar: misma versión
    assert r["permiso"] == "ya" and r["listo"] is True
    (pc / "permiso.json").unlink()                                       # alguien quitó la regla
    r = motor.instalar(None, destino=d, carpeta_origen=origen)
    assert r["permiso"] == "falta" and r["listo"] is False


def test_si_un_archivo_esta_en_uso_todo_queda_como_estaba(pc, origen, tmp_path, monkeypatch):
    motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    d = destino_de(pc)
    (d / "datos").mkdir()
    (d / "datos" / "contabilidad.db").write_bytes(b"libros")
    nuevo = hacer_origen(tmp_path / "paquete-1.2.0" / "programa", "1.2.0")
    mover = motor._mover

    def en_uso(de, a):
        if Path(de).parent.name == "Contabilidad.nuevo" and Path(de).name == "lanzador":
            raise PermissionError("en uso")
        mover(de, a)

    monkeypatch.setattr(motor, "_mover", en_uso)
    with pytest.raises(motor.ErrorDeInstalacion, match="en uso") as error:
        motor.instalar(None, destino=d, carpeta_origen=nuevo)
    assert error.value.estado == motor.COMO_ESTABA                       # la pantalla dice que quedó como estaba
    assert sistema.version_en(d) == "1.1.0"
    for nombre in motor.ELEMENTOS:
        assert (d / nombre).exists(), nombre
    assert (d / "datos" / "contabilidad.db").read_bytes() == b"libros"
    assert not d.with_name("Contabilidad.nuevo").exists() and not d.with_name("Contabilidad.anterior").exists()


def test_nada_se_hace_con_el_programa_abierto(pc, origen, monkeypatch):
    motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    monkeypatch.setattr(sistema, "programa_abierto", lambda destino: True)
    for hacer in (lambda: motor.instalar(None, destino=destino_de(pc), carpeta_origen=origen),
                  lambda: motor.cambiar(PRINCIPAL), lambda: motor.desinstalar()):
        with pytest.raises(motor.ErrorDeInstalacion, match="Ciérrela") as error:
            hacer()
        assert error.value.estado == motor.NADA
    assert motor.instalada() is not None


# ---------------------------------------------------------------------------------------------------------------------
# Si algo falla al copiar: la causa de verdad y cómo quedó el computador (H1, R1-03, H5, R1-10)
# ---------------------------------------------------------------------------------------------------------------------
def test_instalar_desde_una_carpeta_muy_adentro(pc, tmp_path):
    """El paquete puede estar en una carpeta honda: archivos de más de 260 caracteres (sin rutas largas en Windows)."""
    origen = hacer_origen(tmp_path / ("p" * 60) / ("q" * 60) / "programa", "1.1.0")
    hondo = origen / "runtime" / "python" / "Lib" / "site-packages" / ("libreria-" * 6 + "1.0.dist-info") / "sboms"
    assert motor.largo(hondo).startswith("\\\\?\\")
    os_hondo = motor.largo(hondo)
    import os
    os.makedirs(os_hondo)
    archivo = os.path.join(os_hondo, "componente-con-un-nombre-bastante-largo.cyclonedx.json")
    with open(archivo, "w", encoding="utf-8") as f:
        f.write("{}")
    assert len(motor.sin_prefijo(archivo)) > 260
    r = motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    relativo = motor.sin_prefijo(archivo)[len(str(origen)) + 1:]
    assert os.path.isfile(motor.largo(destino_de(pc) / relativo)) and r["operacion"] == "instalar"
    assert not destino_de(pc).with_name("Contabilidad.nuevo").exists()
    motor.desinstalar()                                                  # también se borra lo hondo
    assert not destino_de(pc).exists()


def _falla(tipo, codigo_windows, archivo, numero=None):
    """Un OSError como los de Windows (con winerror) o como los de open() (solo errno)."""
    if codigo_windows is None:
        return tipo(numero or 0, "falla de prueba", str(archivo))
    return tipo(numero or 0, "falla de prueba", str(archivo), codigo_windows)


@pytest.mark.parametrize("tipo, codigo, numero, en_paquete, largo, esperado", [
    (PermissionError, 5, None, False, False, "Windows no dejó escribir en"),
    (PermissionError, None, 13, False, False, "Windows no dejó escribir en"),
    (PermissionError, 5, None, True, False, "Windows no dejó leer los archivos del instalador"),
    (FileNotFoundError, 206, None, False, False, "carpeta muy adentro"),
    (FileNotFoundError, 3, None, True, True, "carpeta muy adentro"),
    (FileNotFoundError, None, 2, True, True, "carpeta muy adentro"),
    (PermissionError, 32, None, True, False, "en uso"),
    (OSError, 112, None, False, False, "No hay espacio suficiente"),
    (OSError, None, 28, False, False, "No hay espacio suficiente"),
    (FileNotFoundError, 2, None, True, False, "le falta el archivo «app\\main.py»"),
    (OSError, 21, None, True, False, "se haya retirado la memoria"),
    (OSError, 87, None, False, False, "No se pudieron copiar los archivos del programa"),
])
def test_cada_falla_al_copiar_dice_su_causa(pc, origen, monkeypatch, tipo, codigo, numero, en_paquete, largo,
                                            esperado):
    d = destino_de(pc)
    if en_paquete:
        archivo = origen / "app" / ("x" * 240 if largo else "main.py")
    else:
        archivo = d.with_name("Contabilidad.nuevo") / "app" / "main.py"

    def copiar(lista, nuevo, avance):
        nuevo.mkdir(parents=True)                                        # alcanzó a empezar
        raise _falla(tipo, codigo, motor.largo(archivo), numero)

    monkeypatch.setattr(motor, "copiar", copiar)
    with pytest.raises(motor.ErrorDeInstalacion) as error:
        motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    texto = str(error.value)
    assert esperado in texto, texto
    assert "\\\\?\\" not in texto and "WinError" not in texto and "Errno" not in texto
    if "espacio" not in esperado:
        assert "espacio" not in texto
    assert error.value.estado == motor.NADA                              # no se cambió nada
    assert not d.exists() and not d.with_name("Contabilidad.nuevo").exists()
    assert sistema.leer_registro() is None and not list((pc / "Escritorio").glob("*.lnk"))


def test_sin_permiso_para_crear_la_carpeta(pc, origen, monkeypatch):
    """H1: la carpeta Programs no deja escribir (el error sale al crear Contabilidad.nuevo)."""
    import os
    crear = os.makedirs

    def sin_permiso(ruta, *a, **k):
        if "Contabilidad.nuevo" in str(ruta):
            raise PermissionError(13, "Acceso denegado", str(ruta), 5)
        return crear(ruta, *a, **k)

    monkeypatch.setattr(motor.os, "makedirs", sin_permiso)
    with pytest.raises(motor.ErrorDeInstalacion) as error:
        motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    assert str(error.value).startswith(f"Windows no dejó escribir en «{pc / 'Programs'}»")
    assert error.value.estado == motor.NADA


def test_si_no_se_puede_guardar_la_configuracion_quedo_a_medias(pc, origen, monkeypatch):
    def no_se_puede(valores, archivo):
        raise PermissionError(13, "en uso", str(archivo), 32)

    monkeypatch.setattr(motor, "escribir_valores", no_se_puede)
    with pytest.raises(motor.ErrorDeInstalacion, match="No se pudo guardar la configuración") as error:
        motor.instalar(CAJA, carpeta_origen=origen)
    assert error.value.estado == motor.PARCIAL                           # el programa ya estaba en su carpeta
    with pytest.raises(motor.ErrorDeInstalacion) as error:               # cambiar opciones lo escribe de una vez
        motor.cambiar(CAJA, destino=destino_de(pc))
    assert error.value.estado == motor.NADA


# ---------------------------------------------------------------------------------------------------------------------
# Otra copia con datos y los nombres de los accesos directos (R1-01, R1-09)
# ---------------------------------------------------------------------------------------------------------------------
def otra_copia(carpeta: Path, lnk: Path, config: str | None = None, con_datos: bool = True) -> Path:
    """Una copia del programa como «Contabilidad Madre», con su acceso directo «Contabilidad» (de mentira)."""
    carpeta.mkdir(parents=True)
    (carpeta / "run.py").write_text("# otra copia\n", encoding="utf-8")
    if config is not None:
        (carpeta / "config.ini").write_text(config, encoding="utf-8")
    if con_datos:
        datos = sistema.datos_de_copia(carpeta) or carpeta / "datos"
        datos.mkdir(parents=True, exist_ok=True)
        (datos / "contabilidad.db").write_bytes(b"libros de la otra copia")
    assert ventana.crear_acceso_directo(lnk, carpeta / "runtime" / "python" / "pythonw.exe",
                                        f'"{carpeta / "run.py"}" --ventana', carpeta, Path("no-hay.ico"),
                                        ventana.DESCRIPCION, ventana.ID_APP)
    return carpeta


def test_se_avisa_de_otra_copia_con_datos(pc, origen, tmp_path):
    otra = otra_copia(tmp_path / "Contabilidad Madre", pc / "Escritorio" / "Contabilidad.lnk")
    d = destino_de(pc)
    esperado = [{"carpeta": str(otra), "datos": str(otra / "datos")}]
    assert sistema.otras_copias(d) == esperado
    r = motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    assert r["otras_copias"] == esperado and r["tiene_datos"] is False
    assert ventana.copia_que_abre(ventana.leer_acceso_directo(pc / "Escritorio" / "Contabilidad.lnk")) == \
        sistema.real(d)                                                  # el acceso pasó a la copia instalada
    assert sistema.otras_copias(d) == []                                 # y ya no hay otra
    assert (otra / "datos" / "contabilidad.db").read_bytes() == b"libros de la otra copia"   # intactos


def test_otras_copias_que_no_cuentan(pc, tmp_path):
    d = destino_de(pc)
    otra_copia(tmp_path / "sin datos", pc / "Escritorio" / "Contabilidad.lnk", con_datos=False)
    otra_copia(tmp_path / "una caja", pc / "Menu Inicio" / "Contabilidad.lnk",
               config="[puesto]\nprincipal = 192.168.40.87\n")
    assert sistema.otras_copias(d) == []
    (pc / "Menu Inicio" / "Contabilidad.lnk").unlink()
    afuera = tmp_path / "datos afuera"
    otra = otra_copia(tmp_path / "con carpeta propia", pc / "Menu Inicio" / "Contabilidad.lnk",
                      config=f"[datos]\ncarpeta = {afuera}\n")
    assert sistema.otras_copias(d) == [{"carpeta": str(otra), "datos": str(afuera)}]
    assert not (otra / "config.ini").read_text(encoding="utf-8").count("[servidor]")   # su config.ini no se tocó


def test_el_final_nombra_los_accesos_que_se_crearon(pc, origen):
    ajeno = pc / "Escritorio" / "Contabilidad.lnk"
    assert ventana.crear_acceso_directo(ajeno, Path(r"C:\Windows\notepad.exe"), "", Path(r"C:\Windows"),
                                        Path("no-hay.ico"), "Otro programa", "Otro.Programa")
    r = motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    assert r["accesos_lugares"] == [{"lugar": "escritorio", "nombre": "Contabilidad (EU Logística del Sur)"},
                                    {"lugar": "inicio", "nombre": "Contabilidad"}]
    r = motor.cambiar(SOLO_ESTE)                                         # cambiar dice los que ya están
    assert sorted(a["nombre"] for a in r["accesos_lugares"]) == ["Contabilidad", "Contabilidad (EU Logística del Sur)"]


# ---------------------------------------------------------------------------------------------------------------------
# PowerShell: rutas con comillas (R1-18)
# ---------------------------------------------------------------------------------------------------------------------
def test_las_rutas_con_comillas_llegan_tal_cual_a_powershell():
    casos = ["C:\\Users\\D'Angelo\\Contabilidad", "C:\\Users\\D\u2019Angelo\\x", "C:\\Users\\D\u2018Angelo\\x",
             "C:\\a\u201ab\u201bc''\u2019\u2019d", "C:\\Users\\Ñandú $env:USERNAME `n \"x\" $(1+1)"]
    script = "\n".join(f"Write-Output ((({sistema._texto_ps(c)}).ToCharArray() | ForEach-Object {{ [int]$_ }}) "
                       "-join ',')" for c in casos)
    codigo, salida = sistema.ejecutar_powershell(script)
    assert codigo == 0, salida
    assert salida.split() == [",".join(str(ord(ch)) for ch in c) for c in casos]


# ---------------------------------------------------------------------------------------------------------------------
# Cambiar opciones
# ---------------------------------------------------------------------------------------------------------------------
def test_cambiar_de_principal_a_caja_y_volver(pc, origen):
    motor.instalar(PRINCIPAL, carpeta_origen=origen)
    d = destino_de(pc)
    escribir_valores({"servidor": {"puerto": "8790"}}, d / "config.ini")
    r = motor.cambiar({"modo": "caja", "principal": {"url": "192.168.40.87:8770", "instancia": "abc", "equipo": "PC-1"}})
    s = cargar_settings(d / "config.ini", base_dir=d)
    assert s.es_puesto and s.principal == "http://192.168.40.87:8770/" and s.host == "127.0.0.1" and s.puerto == 8790
    assert r["operacion"] == "cambiar" and r["modo"] == "caja" and r["permiso"] == "quitado"
    assert sistema.estado_permiso(d)["regla"] is False
    r = motor.cambiar(PRINCIPAL)
    s = cargar_settings(d / "config.ini", base_dir=d)
    assert not s.es_puesto and s.host == "0.0.0.0" and s.instancia_principal == "" and s.puerto == 8790
    assert r["permiso"] == "si" and r["listo"] is True
    assert motor.cambiar(PRINCIPAL)["permiso"] == "ya"                    # ya estaba: no se pide otra vez
    r = motor.cambiar(SOLO_ESTE)
    assert r["permiso"] == "quitado" and cargar_settings(d / "config.ini", base_dir=d).host == "127.0.0.1"
    assert "; 127.0.0.1 = solo este computador." in (d / "config.ini").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------------------
# Desinstalar
# ---------------------------------------------------------------------------------------------------------------------
def test_desinstalar_conserva_los_datos(pc, origen):
    motor.instalar(PRINCIPAL, carpeta_origen=origen)
    d = destino_de(pc)
    (d / "datos").mkdir()
    (d / "datos" / "contabilidad.db").write_bytes(b"libros")
    local = ventana.carpeta_local()
    huella = sistema.ident(d)
    (local / f"ventana-{huella}").mkdir()
    (local / f"ventana-{huella}.pid").write_text("123", encoding="ascii")
    assert (local / f"accesos-{huella}.txt").exists()
    r = motor.desinstalar()
    assert r["operacion"] == "desinstalar" and r["permiso"] == "quitado" and r["pendientes"] == []
    assert r["tiene_datos"] is True and r["quedan_datos"] is True and Path(r["datos"]) == d / "datos"
    assert sorted(p.name for p in d.iterdir()) == ["datos"]
    assert (d / "datos" / "contabilidad.db").read_bytes() == b"libros"
    assert list((pc / "Escritorio").glob("*.lnk")) == [] and list((pc / "Menu Inicio").glob("*.lnk")) == []
    assert sistema.leer_registro() is None and motor.instalada() is None
    assert not (local / f"ventana-{huella}").exists() and not (local / f"accesos-{huella}.txt").exists()
    assert sistema.estado_permiso(d)["regla"] is False


def test_desinstalar_una_caja_no_deja_nada(pc, origen):
    motor.instalar(CAJA, carpeta_origen=origen)
    r = motor.desinstalar()
    assert r["permiso"] == "no hacía falta" and r["tiene_datos"] is False and r["quedan_datos"] is False
    assert not destino_de(pc).exists()
    with pytest.raises(motor.ErrorDeInstalacion, match="no está instalada"):
        motor.desinstalar()


# ---------------------------------------------------------------------------------------------------------------------
# El paquete (construir.py, con el programa de verdad)
# ---------------------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def paquete(tmp_path_factory):
    return construir.construir(tmp_path_factory.mktemp("paquete") / "Instalador de Contabilidad")


def test_el_paquete_tiene_lo_que_hace_falta(paquete):
    assert sorted(p.name for p in paquete.iterdir()) == ["Instalar Contabilidad.cmd", "programa"]
    cmd = (paquete / "Instalar Contabilidad.cmd").read_bytes()
    assert cmd == construir.CMD.encode("ascii") and cmd.endswith(b"\r\n") and b"\n" not in cmd.replace(b"\r\n", b"")
    assert b'start "" "%~dp0programa\\runtime\\python\\pythonw.exe" -I -B "%~dp0programa\\instalador\\instalar.py"' in cmd
    p = paquete / "programa"
    assert sorted(x.name for x in p.iterdir()) == ["app", "config.ini", "docs", "instalador", "lanzador", "run.py",
                                                   "runtime"]
    assert (p / "config.ini").read_text(encoding="utf-8") == CONFIG_POR_DEFECTO
    assert json.loads((p / "instalador" / "version.json").read_text(encoding="utf-8"))["version"] == __version__
    assert sorted(x.name for x in (p / "instalador").iterdir()) == ["__init__.py", "instalar.py", "interfaz", "motor.py",
                                                                    "sistema.py", "version.json"]
    assert sorted(x.name for x in (p / "instalador" / "interfaz").iterdir()) == ["index.html", "instalador.css",
                                                                                 "instalador.js"]
    assert [x.name for x in (p / "docs").iterdir()] == ["Manual de uso.pdf"]
    assert [x.name for x in (p / "lanzador").iterdir()] == ["contabilidad.ico"]
    assert (p / "runtime" / "python" / "pythonw.exe").is_file() and (p / "app" / "red.py").is_file()


def test_el_paquete_no_lleva_datos_pruebas_ni_restos(paquete):
    p = paquete / "programa"
    todo = [x.relative_to(paquete).as_posix().lower() for x in paquete.rglob("*")]
    assert not [x for x in todo if "__pycache__" in x or x.endswith((".pyc", ".pyo"))]
    for nombre in ("datos", "tests", "conftest.py", "pytest.ini", "requirements.txt", "README.md", "Contabilidad.exe"):
        assert not (p / nombre).exists(), nombre
    sitio = {x.name.lower() for x in (p / "runtime" / "python" / "Lib" / "site-packages").iterdir()}
    assert not {"pytest", "_pytest", "pip", "httpx", "pluggy", "iniconfig"} & sitio
    assert {"fastapi", "uvicorn", "jinja2", "starlette"} <= sitio
    assert not (p / "runtime" / "python" / "Scripts").exists()


def test_las_librerias_de_pruebas_no_van():
    fuera = construir.distribuciones_de_pruebas()
    assert {"pytest", "pip", "httpx"} <= set(fuera)
    assert not {"fastapi", "uvicorn", "jinja2", "starlette"} & set(fuera)


def test_construir_no_borra_carpetas_ajenas(tmp_path):
    raiz = tmp_path / "programa"
    (raiz / "datos").mkdir(parents=True)
    (raiz / "datos" / "contabilidad.db").write_bytes(b"libros")
    otra = tmp_path / "otra"
    otra.mkdir()
    (otra / "importante.txt").write_text("no se borra", encoding="utf-8")
    for salida in (raiz, tmp_path, raiz / "datos", raiz / "app" / "x", otra):
        with pytest.raises(SystemExit):
            construir.construir(salida, raiz=raiz, verificar=False)
    assert (raiz / "datos" / "contabilidad.db").exists() and (otra / "importante.txt").exists()
    construir.revisar_salida(tmp_path / "nueva", raiz)                     # una carpeta nueva sí sirve


# ---------------------------------------------------------------------------------------------------------------------
# La página del instalador (servidor en 127.0.0.1, con el programa de mentira)
# ---------------------------------------------------------------------------------------------------------------------
class _Salud(http.server.BaseHTTPRequestHandler):
    respuesta: dict = {}

    def do_GET(self):  # noqa: N802
        cuerpo = json.dumps(self.respuesta).encode()
        self.send_response(200 if self.path == "/salud" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


class _Servidor(http.server.ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


@contextlib.contextmanager
def principal_falso(instancia: str = "aaa"):
    respuesta = {"app": "contabilidad", "version": "1.1.0", "instancia": instancia, "equipo": "PRINCIPAL-1", "red": True}
    srv = _Servidor(("127.0.0.1", 0), type("Manejador", (_Salud,), {"respuesta": respuesta}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.fixture
def ui(pc, origen, monkeypatch):
    from instalador import instalar

    monkeypatch.setattr(motor, "origen", lambda: origen)
    inst = instalar.Instalador(desinstalar=False)
    srv = instalar.Servidor(("127.0.0.1", 0), inst)
    inst.puerto = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield inst
    srv.shutdown()
    srv.server_close()
    if inst.hilo is not None:
        inst.hilo.join(60)


def pedir(inst, metodo: str, ruta: str, datos=None, clave=True, host: str | None = None):
    conexion = http.client.HTTPConnection("127.0.0.1", inst.puerto, timeout=60)
    try:
        cabeceras = {"Host": host or f"127.0.0.1:{inst.puerto}"}
        if clave:
            cabeceras["X-Clave"] = inst.clave if clave is True else clave
        cuerpo = json.dumps(datos).encode() if datos is not None else None
        if cuerpo is not None:
            cabeceras["Content-Type"] = "application/json"
        conexion.request(metodo, ruta, body=cuerpo, headers=cabeceras)
        r = conexion.getresponse()
        contenido = r.read()
        if (r.getheader("Content-Type") or "").startswith("application/json"):
            return r.status, json.loads(contenido)
        return r.status, contenido
    finally:
        conexion.close()


def test_la_pagina_solo_atiende_a_su_ventana(ui):
    estado, html = pedir(ui, "GET", "/", clave=False)
    assert estado == 200 and f'<meta name="clave" content="{ui.clave}">' in html.decode("utf-8")
    assert pedir(ui, "GET", "/", clave=False, host="otro.sitio")[0] == 400           # otro nombre en Host
    assert pedir(ui, "GET", "/api/estado", clave=False)[0] == 403
    assert pedir(ui, "GET", "/api/estado", clave="no-es-la-clave")[0] == 403
    assert pedir(ui, "POST", "/api/salir", clave=False)[0] == 403
    assert pedir(ui, "POST", "/api/salir", host="otro.sitio")[0] == 403
    assert not ui.salir.is_set()
    for ruta in ("/interfaz/../instalar.py", "/interfaz/..%2finstalar.py", "/static/../../run.py",
                 "/static/css/../../../run.py", "/run.py", "/config.ini"):
        assert pedir(ui, "GET", ruta, clave=False)[0] == 404, ruta
    assert pedir(ui, "GET", "/static/css/sistema.css", clave=False)[0] == 200
    assert pedir(ui, "GET", "/interfaz/instalador.js", clave=False)[0] == 200
    assert pedir(ui, "POST", "/api/salir") == (200, {"ok": True}) and ui.salir.is_set()


def test_estado_y_permiso_desde_la_pagina(ui, pc):
    estado, e = pedir(ui, "GET", "/api/estado")
    assert estado == 200 and e["version"] == "1.1.0" and e["instalada"] is None and e["desinstalar"] is False
    assert Path(e["destino"]) == destino_de(pc) and e["prueba"] is True and e["equipo"]["equipo"]
    assert pedir(ui, "GET", "/api/permiso")[1] == {"cargado": False}
    _, p = pedir(ui, "POST", "/api/permiso")
    assert p["cargado"] is True and p["publicas"] == ["Red de prueba"] and p["listo"] is False


def esperar_fin(ui) -> dict:
    fin = time.monotonic() + 60
    while time.monotonic() < fin:
        _, a = pedir(ui, "GET", "/api/avance")
        if a.get("terminado"):
            return a
        time.sleep(0.1)
    raise AssertionError("el instalador no terminó")


def test_instalar_desde_la_pagina(ui, pc):
    assert pedir(ui, "POST", "/api/iniciar", {"operacion": "borrar-todo"})[1] == {"error": "Operación desconocida."}
    assert pedir(ui, "POST", "/api/iniciar", {"operacion": "instalar", "opciones": {"modo": "caja"}})[1] == {"ok": True}
    a = esperar_fin(ui)
    assert "Falta el computador principal" in a["error"] and a["resultado"] is None
    assert pedir(ui, "POST", "/api/iniciar", {"operacion": "instalar", "opciones": PRINCIPAL})[1] == {"ok": True}
    a = esperar_fin(ui)
    assert a["error"] == "" and a["porcentaje"] == 100
    assert a["resultado"]["permiso"] == "si" and a["resultado"]["cajas"] is True
    assert {"copiar", "archivos", "configuracion", "accesos", "registro", "permiso", "listo"} <= set(a["etapas"])
    _, e = pedir(ui, "GET", "/api/estado")
    assert e["instalada"]["modo"] == "principal" and e["comparacion"] == 0 and e["abierto"] is False
    assert pedir(ui, "GET", "/api/abierto")[1] == {"abierto": False, "otras": []}
    assert pedir(ui, "POST", "/api/iniciar", {"operacion": "desinstalar"})[1] == {"ok": True}
    a = esperar_fin(ui)
    assert a["error"] == "" and a["resultado"]["permiso"] == "quitado" and motor.instalada() is None


def test_buscar_y_probar_desde_la_pagina(ui, monkeypatch):
    with principal_falso("aaa") as p:
        monkeypatch.setenv("CONTABILIDAD_RED_PRUEBA", f"127.0.0.1:{p}")
        _, r = pedir(ui, "POST", "/api/buscar")
        # Con la red de prueba, 127.0.0.1 hace de otro computador de la oficina: no es «este» (H4)
        assert [(h["url"], h["instancia"], h["este"]) for h in r["hallados"]] == [(f"http://127.0.0.1:{p}/", "aaa", False)]
        _, r = pedir(ui, "POST", "/api/probar", {"texto": f"127.0.0.1:{p}"})
        assert r["url"] == f"http://127.0.0.1:{p}/" and [h["instancia"] for h in r["hallados"]] == ["aaa"]
    cerrado = puerto_cerrado()
    monkeypatch.setenv("CONTABILIDAD_RED_PRUEBA", f"127.0.0.1:{cerrado}")
    assert pedir(ui, "POST", "/api/probar", {"texto": f"127.0.0.1:{cerrado}"})[1] == {
        "hallados": [], "url": f"http://127.0.0.1:{cerrado}/"}
    for texto in ("dos palabras", ""):
        assert "Escriba el nombre del computador principal" in pedir(ui, "POST", "/api/probar", {"texto": texto})[1]["error"]


INTERFAZ = Path(construir.__file__).resolve().parent / "interfaz"


def test_la_interfaz_no_esconde_el_foco():
    """R1-12: ningún contorno de foco quitado (INTERFAZ.md §9) ni títulos que reciben el foco sin verse."""
    css = (INTERFAZ / "instalador.css").read_text(encoding="utf-8")
    html = (INTERFAZ / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"outline\s*:\s*(none|0)\b", css)
    assert 'tabindex="-1"' not in html
    # «Cierre Contabilidad»: su botón es el principal del pie (Enter lo usa)
    cerrar = html.split('data-pantalla="cerrar"', 1)[1].split("</section>", 1)[0]
    pie = cerrar.split('<footer class="panel-pie">', 1)[1]
    assert 'class="btn btn-primario" @click="cerrarPrograma()"' in pie


def test_la_interfaz_dice_lo_que_paso():
    """H4, H5, R1-06, R1-08: textos que confundían y errores del navegador en inglés."""
    html = (INTERFAZ / "index.html").read_text(encoding="utf-8")
    js = (INTERFAZ / "instalador.js").read_text(encoding="utf-8")
    assert "No se cambió nada más de lo que se alcanzó a hacer" not in html
    assert "La caja trabaja con la contabilidad de este computador" not in html
    assert "e.message" not in js                     # nunca se muestra el error del navegador («Failed to fetch»)
    confirmar = html.split('data-pantalla="confirmar"', 1)[1].split("</section>", 1)[0]
    assert '<p class="ruta"' in confirmar             # las rutas de los avisos parten en varias líneas


def test_la_pagina_no_se_deja_enmarcar(ui):
    """R1-17: ninguna otra página puede poner la del instalador dentro de un marco."""
    for ruta in ("/", "/interfaz/instalador.js"):
        conexion = http.client.HTTPConnection("127.0.0.1", ui.puerto, timeout=30)
        try:
            conexion.request("GET", ruta, headers={"Host": f"127.0.0.1:{ui.puerto}"})
            r = conexion.getresponse()
            r.read()
            assert r.status == 200
            assert r.getheader("X-Frame-Options") == "DENY"
            assert r.getheader("Content-Security-Policy") == "frame-ancestors 'none'"
        finally:
            conexion.close()


def test_el_avance_trae_lo_necesario_para_retomar(ui):
    """R1-11: si la página se vuelve a cargar a mitad de un trabajo, el avance dice qué se hacía y con qué opciones."""
    assert pedir(ui, "GET", "/api/avance")[1] == {}
    assert pedir(ui, "POST", "/api/iniciar", {"operacion": "instalar", "opciones": {"modo": "caja"}})[1] == {"ok": True}
    a = esperar_fin(ui)
    assert a["operacion"] == "instalar" and a["opciones"] == {"modo": "caja"} and a["estado_error"] == motor.NADA
    assert pedir(ui, "POST", "/api/iniciar", {"operacion": "instalar", "opciones": SOLO_ESTE})[1] == {"ok": True}
    a = esperar_fin(ui)
    assert a["operacion"] == "instalar" and a["opciones"] == SOLO_ESTE and a["reparar"] is False
    assert a["error"] == "" and a["estado_error"] == ""
    assert pedir(ui, "POST", "/api/iniciar", {"operacion": "actualizar"})[1] == {"ok": True}
    a = esperar_fin(ui)
    assert a["operacion"] == "actualizar" and a["reparar"] is True and a["opciones"] is None    # misma versión


def test_el_estado_avisa_de_otra_copia_con_datos(ui, pc, tmp_path):
    """R1-01: la pantalla de confirmar puede avisar antes de instalar."""
    otra = otra_copia(tmp_path / "Contabilidad Madre", pc / "Escritorio" / "Contabilidad.lnk")
    _, e = pedir(ui, "GET", "/api/estado")
    assert e["otras_copias"] == [{"carpeta": str(otra), "datos": str(otra / "datos")}]


def test_sin_edge_abrir_contabilidad_tambien_cierra_el_cuadro(pc, origen, monkeypatch):
    """H3: sin Edge ni Chrome, el instalador queda en el navegador predeterminado con un cuadro de Windows que hace de
    «Cerrar». «Abrir Contabilidad» (o «Cancelar») en la página termina el instalador sin esperar a ese cuadro."""
    from instalador import instalar

    motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    monkeypatch.setattr(motor, "origen", lambda: origen)
    monkeypatch.setattr(instalar, "configurar_registro", lambda: None)
    monkeypatch.setattr(instalar, "abrir_ventana", lambda url, perfil: None)          # ni Edge ni Chrome
    abiertas, abrio, mostrados = [], [], []
    monkeypatch.setattr(instalar.os, "startfile", lambda url: abiertas.append(url))
    monkeypatch.setattr(sistema, "abrir_programa", lambda carpeta: abrio.append(Path(carpeta)))
    cuadro_cerrado = threading.Event()

    def aviso(texto, icono=0):                                           # el cuadro: espera a que lo cierren
        mostrados.append(texto)
        cuadro_cerrado.wait(30)

    monkeypatch.setattr(ventana, "aviso", aviso)
    monkeypatch.setattr(instalar, "cuadros_del_hilo", lambda hilo: [] if cuadro_cerrado.is_set() else [4242],
                        raising=False)
    monkeypatch.setattr(ventana, "PostMessageW",
                        lambda h, mensaje, w, l: h == 4242 and mensaje == ventana.WM_CLOSE and cuadro_cerrado.set())
    servidores, salida = [], []

    class Registrado(instalar.Servidor):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            servidores.append(self)

    monkeypatch.setattr(instalar, "Servidor", Registrado)
    hilo = threading.Thread(target=lambda: salida.append(instalar.main([])), daemon=True)
    hilo.start()
    fin = time.monotonic() + 30
    while not (servidores and mostrados) and time.monotonic() < fin:
        time.sleep(0.05)
    assert servidores and mostrados, "el instalador no abrió"
    inst = servidores[0].instalador
    assert abiertas == [f"http://127.0.0.1:{inst.puerto}/"]
    assert "haga clic en Aceptar para cerrarlo" in mostrados[0]      # «pulse» no es la voz del programa
    assert pedir(inst, "POST", "/api/abrir") == (200, {"ok": True})
    hilo.join(10)
    esperaba_el_cuadro = hilo.is_alive()
    cuadro_cerrado.set()
    hilo.join(40)
    assert not esperaba_el_cuadro, "«Abrir Contabilidad» esperó a que se pulsara Aceptar en el cuadro"
    assert salida == [0] and abrio == [Path(motor.instalada()["carpeta"])]


# ---------------------------------------------------------------------------------------------------------------------
# Ronda 2 de pruebas (R2-01, H1-H7, R2-02..R2-07)
# ---------------------------------------------------------------------------------------------------------------------
def test_en_pruebas_abrir_contabilidad_no_abre_nada(pc, origen, monkeypatch):
    """R2-01: con CONTABILIDAD_PRUEBA, «Abrir Contabilidad» no lanza el programa instalado (atendería en 0.0.0.0:8765,
    el puerto del programa de la oficina, y abriría su ventana): deja constancia en <prueba>\\abierto.json."""
    motor.instalar(PRINCIPAL, carpeta_origen=origen)
    d = destino_de(pc)
    lanzados = []
    monkeypatch.setattr(sistema.subprocess, "Popen", lambda *a, **k: lanzados.append(a))
    assert sistema.abrir_programa(d) is True
    assert lanzados == []
    constancia = json.loads((pc / "abierto.json").read_text(encoding="utf-8"))
    assert constancia["carpeta"] == str(sistema.real(d))
    assert constancia["comando"] == [str(pythonw_de(d)), str(sistema.real(d) / "run.py"), "--ventana"]


def test_el_servidor_del_instalador_no_rechaza_la_carga_de_la_pagina(pc):
    """H1: la página pide varios archivos a la vez. Con la cola de 5 de http.server, las conexiones que llegaban
    mientras el servidor estaba ocupado se rechazaban y la ventana quedaba en blanco."""
    from instalador import instalar

    srv = instalar.Servidor(("127.0.0.1", 0), instalar.Instalador(desinstalar=False))   # sin atender: todo a la cola
    conexiones, rechazadas = [], 0
    try:
        for _ in range(16):
            c = socket.socket()
            c.settimeout(0.3)
            try:
                c.connect(srv.server_address)
            except OSError:
                rechazadas += 1
            conexiones.append(c)
    finally:
        for c in conexiones:
            c.close()
        srv.server_close()
    assert rechazadas == 0


def test_la_pagina_se_recupera_si_no_llego_un_archivo():
    """H1: si un archivo de la página no llega, se vuelve a cargar sola (unas pocas veces) y, si aun así falta, se ve
    un aviso que no depende de Alpine ni de instalador.css (la raíz lleva x-cloak: sin Alpine no se vería nada)."""
    html = (INTERFAZ / "index.html").read_text(encoding="utf-8")
    cabeza = html.split("</head>", 1)[0]
    guion = cabeza.split("<script>", 1)[1].split("</script>", 1)[0]
    assert cabeza.index("<script>") < cabeza.index('<link rel="stylesheet"')      # antes de pedir los archivos
    assert "addEventListener('error'" in guion and "location.reload()" in guion and "window.Alpine" in guion
    aviso = html.split('id="sin-cargar"', 1)[1].split("</div>", 1)[0]
    assert "display: none" in aviso and "No se pudo abrir el instalador" in aviso
    assert html.index('id="sin-cargar"') < html.index('x-cloak')                   # fuera de la raíz de Alpine


def _carpeta_de_largo(base: Path, largo: int) -> Path:
    """Una carpeta (que se crea) cuya ruta mide exactamente `largo` caracteres."""
    import os

    falta = largo - len(str(base))
    partes = []
    while falta > 0:                                   # cada tramo suma su largo y una «\»
        tramo = min(falta - 1, 60)
        if falta - (tramo + 1) == 1:
            tramo -= 1
        partes.append("c" * tramo)
        falta -= tramo + 1
    carpeta = base.joinpath(*partes)
    assert len(str(carpeta)) == largo, (len(str(carpeta)), largo)
    os.makedirs(motor.largo(carpeta), exist_ok=True)
    return carpeta


def test_el_cmd_avisa_si_la_carpeta_queda_muy_adentro(tmp_path):
    """H2: desde una carpeta muy honda, pythonw.exe no arranca (o no alcanza a abrir la página) y el doble clic no
    hacía nada. El .cmd mide su carpeta y, si pasa de LARGO_MAXIMO, muestra un cuadro que pide copiarla más arriba.
    Se prueba el .cmd de verdad con cmd.exe, con lo que lanzaría cambiado por un eco (no se abre nada)."""
    import base64
    import subprocess

    lanza = 'start "" "%~dp0programa\\runtime\\python\\pythonw.exe"'
    avisa = 'start "" "%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"'
    assert construir.CMD.count(lanza) == 1 and construir.CMD.count(avisa) == 1
    eco = construir.CMD.replace(lanza, 'echo ARRANCA "%~dp0programa\\runtime\\python\\pythonw.exe"')
    eco = eco.replace(avisa, "echo AVISO")
    base = tmp_path / "x & y"                                              # también con «&» en la ruta
    for largo, esperado in ((len(str(base)) + 1, "ARRANCA"), (construir.LARGO_MAXIMO, "ARRANCA"),
                            (construir.LARGO_MAXIMO + 1, "AVISO"), (construir.LARGO_MAXIMO + 25, "AVISO")):
        carpeta = _carpeta_de_largo(base, largo - 1)                       # %~dp0 = carpeta + «\»
        cmd = carpeta / construir.CMD_NOMBRE
        with open(motor.largo(cmd), "wb") as f:
            f.write(eco.encode("ascii"))
        r = subprocess.run(f'cmd.exe /d /s /c ""{cmd}""', capture_output=True, timeout=30)
        salida = r.stdout.decode("cp850", "replace")
        assert esperado in salida and ("ARRANCA" in salida) != ("AVISO" in salida), (largo, salida)
        if esperado == "ARRANCA":
            assert f'"{carpeta}\\programa\\runtime\\python\\pythonw.exe"' in salida
    # El cuadro: el texto va codificado (el .cmd queda en ASCII aunque lleve tildes)
    codificado = construir.CMD.split("-EncodedCommand ", 1)[1].split()[0]
    script = base64.b64decode(codificado).decode("utf-16-le")
    assert construir.AVISO_MUY_ADENTRO in script and "MessageBox" in script
    assert "Copie la carpeta «Instalador de Contabilidad» al Escritorio" in construir.AVISO_MUY_ADENTRO


def test_lo_que_abre_el_instalador_cabe_con_el_largo_maximo():
    """H2: con la carpeta del paquete en el LARGO_MAXIMO, todo lo que el instalador abre (pythonw.exe, la página, sus
    archivos, el logo y las letras) queda en 259 caracteres o menos."""
    html = (INTERFAZ / "index.html").read_text(encoding="utf-8")
    css = (RAIZ / "app" / "static" / "css" / "sistema.css").read_text(encoding="utf-8")
    pedidos = re.findall(r'(?:src|href)="/(static/[^"]+|interfaz/[^"]+)"', html)
    pedidos += ["static/fonts/" + f for f in re.findall(r'url\("\.\./fonts/([^"]+)"\)', css)]
    relativos = [("app/" + p if p.startswith("static/") else "instalador/" + p) for p in pedidos]
    relativos += ["runtime/python/pythonw.exe", "instalador/version.json", "instalador/interfaz/index.html"]
    relativos += [f"runtime/python/{p.name}" for p in (RAIZ / "runtime" / "python").iterdir() if p.is_file()]
    relativos += [f"{c}/{p.name}" for c in ("app", "instalador") for p in (RAIZ / c).glob("*.py")]
    hondo = max(relativos, key=len)
    assert len(pedidos) >= 6 and any("alpine" in p for p in pedidos)
    assert construir.LARGO_MAXIMO + len("programa\\") + len(hondo) <= 259, hondo


def test_una_caja_no_puede_ser_su_propio_principal(ui, pc, origen, monkeypatch):
    """H4: al cambiar el computador principal a caja, la búsqueda lo encontraba a él mismo y lo dejaba elegido; al
    guardar, el programa ya no abría. La búsqueda lo marca «propia» (la página no lo muestra) y el motor no lo acepta."""
    from app.config import Settings

    motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    d = destino_de(pc)
    propia = Settings(data_dir=d / "datos").identificador
    assert motor.instancia_de(d / "datos") == propia
    with principal_falso(propia) as p, principal_falso("otra") as q:
        monkeypatch.setenv("CONTABILIDAD_RED_PRUEBA", f"127.0.0.1:{p},127.0.0.1:{q}")
        _, r = pedir(ui, "POST", "/api/buscar")
        assert [(h["puerto"], h["propia"], h["este"]) for h in r["hallados"]] == [(p, True, True), (q, False, False)]
        _, r = pedir(ui, "POST", "/api/probar", {"texto": f"127.0.0.1:{p}"})
        assert [h["propia"] for h in r["hallados"]] == [True]
        # Sin la red de prueba, lo que responde en 127.0.0.1 o en una IP de este computador es «este» (otra copia)
        from app import red

        monkeypatch.setattr(red, "destinos_de_prueba", lambda: None)
        monkeypatch.setattr(red, "buscar", lambda *a, **k: [red.encontrado("127.0.0.1", q, {"instancia": "otra"})])
        _, r = pedir(ui, "POST", "/api/buscar")
        assert [(h["propia"], h["este"]) for h in r["hallados"]] == [(False, True)]
    caja = {"modo": "caja", "principal": {"url": f"http://127.0.0.1:{p}/", "instancia": propia, "equipo": "PC"}}
    with pytest.raises(motor.ErrorDeInstalacion, match="este mismo computador"):
        motor.cambiar(caja)
    assert motor.instalada()["modo"] == "principal"


def test_antes_de_instalar_se_cierra_la_otra_copia_abierta(ui, pc, tmp_path, monkeypatch):
    """R2-03: la otra copia con datos (la que abre hoy el acceso directo) suele estar abierta todo el día. La página
    pregunta si está abierta y no instala hasta que se cierre; «Cerrar Contabilidad» también la cierra a ella."""
    otra = otra_copia(tmp_path / "Contabilidad Madre", pc / "Escritorio" / "Contabilidad.lnk")
    assert pedir(ui, "GET", "/api/abierto")[1] == {"abierto": False, "otras": []}
    candado = ventana.CreateMutexW(None, False, f"Local\\ContabilidadEU-{sistema.ident(otra)}")   # «abierta»
    try:
        assert pedir(ui, "GET", "/api/abierto")[1] == {"abierto": False, "otras": [str(otra)]}
        cerradas = []
        monkeypatch.setattr(sistema, "cerrar_programa", lambda carpeta: cerradas.append(Path(carpeta)) or False)
        assert pedir(ui, "POST", "/api/cerrar-programa")[1] == {"ok": False}        # sin ventana: la página lo dice
        assert cerradas == [otra]
    finally:
        ventana.CloseHandle(candado)
    assert pedir(ui, "GET", "/api/abierto")[1] == {"abierto": False, "otras": []}
    js = (INTERFAZ / "instalador.js").read_text(encoding="utf-8")
    assert "hayQueCerrar(await this.api('GET', 'abierto'))" in js
    assert "cierre la otra copia de Contabilidad y, antes de abrir esta, copie" in js


def test_cerrar_contabilidad_cancela_su_cuadro(pc, origen, monkeypatch):
    """H6: una caja que no encuentra el computador principal espera en su cuadro «Reintentar / Cancelar», sin ventana:
    «Cerrar Contabilidad» no hacía nada. Ahora pulsa «Cancelar» en los cuadros de esa copia (su pythonw.exe). Aquí el
    cuadro es una ventana #32770 fuera de la pantalla, de un proceso hijo."""
    import subprocess
    import sys

    motor.instalar(CAJA, carpeta_origen=origen)
    d = destino_de(pc)
    guion = (
        "import ctypes, sys\n"
        "from ctypes import wintypes as w\n"
        "u = ctypes.WinDLL('user32')\n"
        "u.CreateWindowExW.restype = w.HWND\n"
        "u.CreateWindowExW.argtypes = (w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,"
        " ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)\n"
        "h = u.CreateWindowExW(0x80, '#32770', 'Contabilidad', 0x90000000, -32000, -32000, 10, 10, None, None, None, None)\n"
        "print(h, flush=True)\n"
        "m = w.MSG()\n"
        "while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:\n"
        "    if m.message == 0x0111 and m.wParam == 2:\n"
        "        sys.exit(2)\n"
        "    u.DispatchMessageW(ctypes.byref(m))\n"
    )
    hijo = subprocess.Popen([sys.executable, "-I", "-B", "-c", guion], stdout=subprocess.PIPE)
    try:
        assert int(hijo.stdout.readline().strip() or 0)
        assert sistema.imagen_de(hijo.pid).lower() == sys.executable.lower()
        assert len(sistema.cuadros_de(lambda pid: pid == hijo.pid)) == 1
        # Solo los procesos de esa copia (aquí, el hijo hace de su pythonw.exe)
        monkeypatch.setattr(sistema, "imagen_de", lambda pid: str(pythonw_de(d)) if pid == hijo.pid else "")
        assert sistema.cerrar_programa(d) is True
        assert hijo.wait(10) == 2
    finally:
        if hijo.poll() is None:
            hijo.kill()
    js = (INTERFAZ / "instalador.js").read_text(encoding="utf-8")
    assert "this.cerrando.sinVentana = !!r && r.ok === false" in js


def test_si_un_archivo_del_programa_esta_en_uso_no_pide_cerrar_contabilidad(pc, origen, tmp_path, monkeypatch):
    """R2-07: Contabilidad ya está cerrada (se revisó antes de empezar): el mensaje no pide cerrarla otra vez."""
    motor.instalar(SOLO_ESTE, carpeta_origen=origen)
    d = destino_de(pc)
    nuevo = hacer_origen(tmp_path / "paquete-1.2.0" / "programa", "1.2.0")
    mover = motor._mover

    def en_uso(de, a):
        if Path(de).parent.name == "Contabilidad.nuevo" and Path(de).name == "app":
            raise PermissionError(13, "en uso", str(de), 32)
        mover(de, a)

    monkeypatch.setattr(motor, "_mover", en_uso)
    with pytest.raises(motor.ErrorDeInstalacion) as error:
        motor.instalar(None, destino=d, carpeta_origen=nuevo)
    assert str(error.value) == motor.EN_USO_PROGRAMA and "Cierre Contabilidad" not in str(error.value)
    assert "antivirus" in str(error.value) and error.value.estado == motor.COMO_ESTABA


def test_la_interfaz_de_la_ronda_2():
    """Textos y reglas de la página: R2-02/H8 (rutas partidas en las «\\»), H3 (el aviso del permiso primero), H4,
    H7, R2-04, R2-05 y R2-06."""
    html = (INTERFAZ / "index.html").read_text(encoding="utf-8")
    js = (INTERFAZ / "instalador.js").read_text(encoding="utf-8")
    # R2-02/H8: ninguna ruta va con x-text (no tendría dónde partirse); conCortes pone <wbr> tras cada «\»
    for etiqueta in re.findall(r"<(?:dd|p)\b[^>]*class=\"ruta\"[^>]*>", html):
        assert "x-text" not in etiqueta and "conCortes(" in etiqueta, etiqueta
    assert "conCortes(t) { return escapar(t).replace(/\\\\/g, '\\\\<wbr>'); }" in js
    # H3: el aviso del permiso va primero; la versión ya no ocupa un renglón en «Todo listo para instalar»
    assert "const orden = (a) => (a.accion ? 0 : a.tipo === 'alerta' ? 1 : 2);" in js
    assert "['Versión', this.info.version]" not in js
    # H4: lo propio no se muestra ni se elige solo; lo de este computador no queda elegido sin que la persona lo marque
    assert "!h.propia && !vistos.has(h.url)" in js and "otros.length === 1 && !otros[0].este" in js
    assert "Solo se encontró este mismo computador" in html
    # H7: sin versión, sin «con Contabilidad .»
    assert "(h.version ? ', con Contabilidad ' + h.version : '')" in js
    # R2-04, R2-05, R2-06
    assert "'Las redes ' + n.slice(0, -1).join(', ') + ' y '" in js and "x-text=\"textoPublicas()\"" in html
    assert "p.redes.flatMap((r) => r.ips || [])" in js
    assert "se da en ese computador: abra allí este instalador y elija «Cambiar opciones»" in html
