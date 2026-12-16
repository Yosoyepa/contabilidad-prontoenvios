"""Importar Excel por la web: lo que la pantalla recibe al agregar un archivo (tipo, si ya se importo, fecha de guardado
o por que no se puede leer), la lista de una carpeta en el orden en que conviene importarla, la vista previa sin el
mensaje generico, el detalle de una importacion para «Deshacer» y «Ver movimientos», y el historial liviano.
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path

from test_importers import celdas_caja_completa, dia_simple, escribir_xlsx

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
REPORTE_CSV = ("Guía;Destino;Total;sender_name;reseiver_name;Fecha\n"
               "123456789012;BOGOTA;9.000;Notaría Segunda;Juan Pérez;2025-03-04\n"
               "123456789013;CALI;12.000;Notaría Segunda;Ana Gómez;2025-03-05\n")


def _subir(cliente, ruta: Path, tipo: str = XLSX):
    return cliente.post("/api/importar/subir", files={"archivo": (ruta.name, ruta.read_bytes(), tipo)})


def test_subir_dice_el_tipo_si_ya_se_importo_y_cuando_se_guardo(admin, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()},
                         modificado=datetime(2024, 10, 6, 1, 30))
    r = _subir(admin, ruta)
    assert r.status_code == 200, r.text
    f = r.json()
    assert (f["nombre"], f["plantilla"], f["ya_importado"], f["importacion_previa"], f["error"]) == (
        "caja.xlsx", "caja_diaria", False, None, None)
    # Excel guarda la hora universal: 1:30 a. m. del 6 de octubre es el 5 de octubre en la tarde en Colombia
    local = datetime(2024, 10, 6, 1, 30, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    assert f["libro_modificado"] == local.isoformat(timespec="minutes")
    assert f["tamano"] == ruta.stat().st_size and len(f["sha256"]) == 64

    res = admin.post("/api/importar/confirmar", json={"token": f["token"], "opciones": {}}).json()
    otra = _subir(admin, ruta).json()
    assert (otra["ya_importado"], otra["importacion_previa"]) == (True, res["importacion_id"])


def test_archivos_que_no_se_pueden_leer_dicen_por_que(admin, tmp_path):
    r = admin.post("/api/importar/subir", files={"archivo": ("viejo.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600,
                                                              "application/vnd.ms-excel")})
    assert r.status_code == 400 and "Guardar como" in r.json()["detail"] and "viejo.xls" in r.json()["detail"]

    # Un .xlsx con contrasena para abrirlo es un archivo compuesto de Office, no un zip
    protegido = tmp_path / "caja con clave.xlsx"
    protegido.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
    f = _subir(admin, protegido).json()
    assert f["plantilla"] is None and "contraseña" in f["error"]
    pv = admin.post("/api/importar/vista-previa", json={"token": f["token"], "opciones": {}})
    assert pv.status_code == 400 and "contraseña" in pv.json()["detail"]

    cortado = tmp_path / "cortado.xlsx"
    cortado.write_bytes(escribir_xlsx(tmp_path / "bien.xlsx", {"05-10-2024": celdas_caja_completa()}).read_bytes()[:300])
    f = _subir(admin, cortado).json()
    assert f["plantilla"] is None and "incompleto o dañado" in f["error"]

    otro = escribir_xlsx(tmp_path / "otro.xlsx", {"Hoja1": {"A1": "Producto", "B1": "Cantidad"}})
    f = _subir(admin, otro).json()
    assert (f["plantilla"], f["error"]) == (None, None)
    pv = admin.post("/api/importar/vista-previa", json={"token": f["token"], "opciones": {}})
    assert pv.status_code == 400 and pv.json()["detail"].startswith("No se reconoce el formato")


def test_desde_ruta_explica_si_falta_o_esta_ocupado(admin, tmp_path, monkeypatch):
    r = admin.post("/api/importar/desde-ruta", json={"ruta": str(tmp_path / "no_esta.xlsx")})
    assert r.status_code == 400 and "No se encontró el archivo «no_esta.xlsx»" in r.json()["detail"]

    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {"05-10-2024": celdas_caja_completa()})
    r = admin.post("/api/importar/desde-ruta", json={"ruta": f'"{ruta}"'})
    assert r.status_code == 200 and r.json()["plantilla"] == "caja_diaria"

    def ocupado(self):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(Path, "read_bytes", ocupado)
    r = admin.post("/api/importar/desde-ruta", json={"ruta": str(ruta)})
    assert r.status_code == 400
    assert r.json()["detail"].startswith("No se pudo abrir «caja.xlsx»: puede que Excel u otro programa lo tenga ocupado")


def _tocar(ruta: Path, cuando: datetime) -> Path:
    t = time.mktime(cuando.timetuple())
    os.utime(ruta, (t, t))
    return ruta


def test_carpeta_en_el_orden_en_que_conviene_importar(admin, tmp_path):
    carpeta = tmp_path / "libros"
    (carpeta / "2025").mkdir(parents=True)
    # El libro viejo tiene la fecha del archivo mas reciente (se copio despues), pero el libro dice cuando se guardo
    viejo = escribir_xlsx(carpeta / "caja agosto.xlsx", {"05-08-2025": dia_simple([(6110849100001, None, 1000, None, None)])},
                          modificado=datetime(2025, 8, 9, 17, 0))
    nuevo = escribir_xlsx(carpeta / "2025" / "caja septiembre.xlsx",
                          {"05-09-2025": dia_simple([(6110849100002, None, 2000, None, None)])},
                          modificado=datetime(2025, 9, 10, 17, 0))
    _tocar(viejo, datetime(2026, 1, 2, 9, 0))
    _tocar(nuevo, datetime(2025, 12, 1, 9, 0))
    r1 = carpeta / "report_1.csv"
    r1.write_text(REPORTE_CSV, encoding="utf-8")
    _tocar(r1, datetime(2025, 3, 6, 8, 0))
    r2 = carpeta / "report_2.csv"
    r2.write_text(REPORTE_CSV.replace("123456789012", "123456789014"), encoding="utf-8")
    _tocar(r2, datetime(2025, 3, 1, 8, 0))
    (carpeta / "viejo.xls").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
    (carpeta / "~$caja agosto.xlsx").write_bytes(b"bloqueo de Excel")
    (carpeta / "notas.txt").write_text("nada", encoding="utf-8")
    escribir_xlsx(carpeta / "inventario.xlsx", {"Hoja1": {"A1": "Producto"}})

    admin.post("/api/importar/confirmar", json={"token": _subir(admin, viejo).json()["token"], "opciones": {}})

    r = admin.post("/api/importar/carpeta", json={"ruta": str(carpeta), "subcarpetas": True})
    assert r.status_code == 200, r.text
    lista = r.json()
    assert [f["nombre"] for f in lista] == ["caja septiembre.xlsx", "caja agosto.xlsx", "report_2.csv", "report_1.csv",
                                            "inventario.xlsx", "viejo.xls"]
    por_nombre = {f["nombre"]: f for f in lista}
    assert por_nombre["caja agosto.xlsx"]["ya_importado"] is True
    assert por_nombre["caja septiembre.xlsx"]["ya_importado"] is False
    assert por_nombre["caja septiembre.xlsx"]["carpeta"].endswith("2025")
    assert por_nombre["caja agosto.xlsx"]["fecha"] == por_nombre["caja agosto.xlsx"]["libro_modificado"]
    assert por_nombre["report_1.csv"]["fecha"] == "2025-03-06T08:00"
    assert por_nombre["viejo.xls"]["error"].startswith("Los archivos .xls")
    assert (por_nombre["inventario.xlsx"]["plantilla"], por_nombre["inventario.xlsx"]["error"]) == (None, None)
    assert "sha256" not in por_nombre["report_1.csv"]

    sin_sub = admin.post("/api/importar/carpeta", json={"ruta": str(carpeta), "subcarpetas": False}).json()
    assert "caja septiembre.xlsx" not in {f["nombre"] for f in sin_sub}
    r = admin.post("/api/importar/carpeta", json={"ruta": str(tmp_path / "no_existe")})
    assert r.status_code == 400 and "Elegir carpeta" in r.json()["detail"]


def test_detalle_para_deshacer_y_ver_movimientos(admin, cajero, tmp_path):
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "05-10-2024": celdas_caja_completa(),
        "07-10-2024": dia_simple([(6110849200001, None, 3000, None, None)]),
    })
    res = admin.post("/api/importar/confirmar", json={"token": _subir(admin, ruta).json()["token"], "opciones": {}}).json()
    i = res["importacion_id"]
    d = admin.get(f"/api/importaciones/{i}")
    assert d.status_code == 200, d.text
    d = d.json()
    assert (d["archivo"], d["desde"], d["hasta"], d["dias"], d["movimientos"]) == (
        "caja.xlsx", "2024-10-05", "2024-10-07", 2, res["movimientos"])
    assert (d["cierres"], d["puede_deshacer"], d["deshecha"]) == (2, True, False)
    assert isinstance(d["advertencias"], list)
    assert admin.get("/api/importaciones/9999").status_code == 404
    assert cajero.get(f"/api/importaciones/{i}").status_code == 403

    hist = admin.get("/api/importaciones").json()
    assert hist[0]["id"] == i and "advertencias" not in hist[0]["resumen"] and "n_advertencias" in hist[0]
    assert "descartadas" not in hist[0]["resumen"] and hist[0]["resumen"]["desde"] == "2024-10-05"

    r = admin.post(f"/api/importaciones/{i}/deshacer")
    assert r.status_code == 200 and r.json()["movimientos"] == res["movimientos"]
    d = admin.get(f"/api/importaciones/{i}").json()
    assert (d["deshecha"], d["puede_deshacer"], d["movimientos"]) == (True, False, 0)


def test_historial_de_importaciones_viejas_trae_sus_fechas(admin, tmp_path):
    """Las importaciones de versiones anteriores no guardaron desde/hasta en el resumen: el historial los toma de sus
    movimientos, para «Qué trajo» y «Ver movimientos»."""
    import json
    import sqlite3
    ruta = escribir_xlsx(tmp_path / "caja.xlsx", {
        "05-10-2024": celdas_caja_completa(),
        "07-10-2024": dia_simple([(6110849300001, None, 3000, None, None)]),
    })
    i = admin.post("/api/importar/confirmar", json={"token": _subir(admin, ruta).json()["token"],
                                                    "opciones": {}}).json()["importacion_id"]
    c = sqlite3.connect(tmp_path / "datos" / "contabilidad.db")
    with c:
        r = json.loads(c.execute("SELECT resumen FROM importaciones WHERE id = ?", (i,)).fetchone()[0])
        del r["desde"], r["hasta"]
        c.execute("UPDATE importaciones SET resumen = ? WHERE id = ?", (json.dumps(r), i))
    c.close()
    h = admin.get("/api/importaciones").json()[0]
    assert (h["id"], h["resumen"]["desde"], h["resumen"]["hasta"]) == (i, "2024-10-05", "2024-10-07")
    assert "mov_desde" not in h and h["movimientos"] > 0


def test_reporte_en_el_historial_dice_sus_guias(admin, tmp_path):
    ruta = tmp_path / "report_9.csv"
    ruta.write_text(REPORTE_CSV, encoding="utf-8")
    f = _subir(admin, ruta, "text/csv").json()
    assert (f["plantilla"], f["libro_modificado"]) == ("reporte_plataforma", None)
    admin.post("/api/importar/confirmar", json={"token": f["token"], "opciones": {}})
    h = admin.get("/api/importaciones").json()[0]
    assert (h["plantilla"], h["resumen"]["guias_plataforma"], h["resumen"]["guias_nuevas"]) == ("reporte_plataforma", 2, 2)
