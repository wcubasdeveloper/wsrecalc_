# -*- coding: utf-8 -*-
"""
RUC 20194541008 / ruta 1185: IMEIs nuevos para 18 placas + Excel v2 + SQL (NO se ejecuta).

Los IMEI son sinteticos (prefijo 996, 15 digitos). Cada candidato se verifica contra TODAS las
tablas de la BD con columna IMEI/IMEI_GPS/SIMEI (esquema SISSUBSIDIO y la tabla del link ATU),
salvo las tres de volumen masivo (SICM_VEHICULO_TRANSMISIONES, SICM_KM_TRAZA_RECALC,
SICM_HEADWAY_EVENTO_DETALLE), cuyos IMEI provienen de los equipos que transmiten y quedan
registrados en SICM_RECEPCION_RESUMEN y SICM_BITACORA_TRANSMISION, que si se revisan completas.
Solo SELECT.
"""
import os, random, sys
from datetime import date
import oracledb, openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

RUC, RUTA, ID_ER = "20194541008", "1185", 810
PLACAS = ["D5Y793", "AYV707", "A8R749", "AKS790", "AVH939", "F6T485", "AKT708", "F6U139", "AWG946",
          "AMJ930", "AMZ721", "ANR781", "APC843", "APJ782", "AYU764", "AYV883", "B7Y781", "F8L947"]
B = os.path.dirname(os.path.abspath(__file__))
DBT = os.path.dirname(B)
HOY = date.today().strftime("%d/%m/%Y")
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor(); cur.arraysize = 5000
IN = ",".join(f"'{p}'" for p in PLACAS)

# ---------- datos ----------
cur.execute("""SELECT TE.RAZON_SOCIAL, TER.ITINERARIO_IDA, TER.ITINERARIO_VUELTA FROM TR_EMPRESA_RUTA@DBL_ORCLATU TER
               JOIN TM_EMPRESA@DBL_ORCLATU TE ON TE.RUC = TER.RUC WHERE TER.ID_EMPRESA_RUTA = :i""", i=ID_ER)
EMPRESA, IT_IDA, IT_VTA = [(x.read() if hasattr(x, "read") else x) or "" for x in cur.fetchone()]
cur.execute(f"""SELECT vm.ID_VEHICULO_MONITOREO, vm.PLACA, vm.RUC, vm.IMEI, vm.ID_ESTADO, g.ID_UNIDAD_GPS, g.IMEI, g.ID_ESTADO
                FROM SICM_VEHICULO_MONITOREO vm LEFT JOIN SICM_UNIDAD_GPS g ON g.ID_VEHICULO_MONITOREO = vm.ID_VEHICULO_MONITOREO
               WHERE vm.PLACA IN ({IN})""")
fila = {}
for r in cur:
    assert r[1] not in fila, f"placa con mas de una fila: {r[1]}"
    fila[r[1]] = dict(ID_VM=r[0], RUC=r[2], IMEI_VM=r[3], EST_VM=r[4], ID_GPS=r[5], IMEI_GPS=r[6], EST_GPS=r[7])
cur.execute("""SELECT SNOMSENTIDO, NORDEN, NLATITUD, NLONGITUD FROM TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU
                WHERE ID_EMPRESA_RUTA = :i ORDER BY SNOMSENTIDO, NORDEN""", i=ID_ER)
poli = cur.fetchall()
print("empresa:", EMPRESA, "| filas monitoreo:", len(fila), "| puntos polilinea:", len(poli))

# ---------- candidatos + verificacion ----------
rnd = random.SystemRandom()
cand = sorted({"996" + "".join(str(rnd.randint(0, 9)) for _ in range(12)) for _ in range(60)})
lista = ",".join(f"'{c}'" for c in cand)
TABLAS = [("SICM_VEHICULO_MONITOREO", "IMEI"), ("SICM_UNIDAD_GPS", "IMEI"), ("SICM_UNIDAD_GPS_HST", "IMEI"),
          ("SICM_RECEPCION_RESUMEN", "IMEI"), ("SICM_BITACORA_TRANSMISION", "IMEI"), ("SICM_KM_SERVICIO", "IMEI"),
          ("SICM_KM_SERVICIO_PRIMERO", "IMEI"), ("SICM_KM_SERVICIO_RECALC", "IMEI"), ("SICM_KM_SERVICIO_RECALC_BKREASIG", "IMEI"),
          ("SICM_KM_TRAZA", "IMEI"), ("SICM_VIAJE", "IMEI"), ("GPS_ALERTA_PARADA", "IMEI"),
          ("SICM_VEHICULO_TRANSMISIONES_MUESTRA", "IMEI_GPS"),
          ("SICM_REPO_VIAJE", "IMEI"), ("SICM_REPO_TRAZA", "IMEI"), ("SICM_REPO2_VIAJE", "IMEI"), ("SICM_REPO2_TRAZA", "IMEI"),
          ("SICM_REPO3_VIAJE", "IMEI"), ("SICM_REPO3_TRAZA", "IMEI"), ("SICM_REPOEXTRA_VIAJE", "IMEI"), ("SICM_REPOEXTRA_TRAZA", "IMEI"),
          ("SISINC.CGC_TM_UBICACION_INCIDENCIA@DBL_ORCLATU", "IMEI")]
cur.execute("SELECT table_name FROM user_tab_columns WHERE column_name='SIMEI'")
TABLAS += [(t, "SIMEI") for (t,) in cur.fetchall()]
choque = set()
for t, c in TABLAS:
    cur.execute(f"SELECT DISTINCT TRIM({c}) FROM {t} WHERE TRIM({c}) IN ({lista})")
    hit = {x for (x,) in cur.fetchall()}
    choque |= hit
    print(f"   verificado {t:48s} coincidencias: {len(hit)}", flush=True)
libres = [c for c in cand if c not in choque]
assert len(libres) >= len(PLACAS), "no alcanzan los candidatos libres"
rnd.shuffle(libres)
NUEVO = dict(zip(PLACAS, libres))
assert len(set(NUEVO.values())) == len(PLACAS)
print(f"candidatos {len(cand)} | con choque {len(choque)} | asignados {len(NUEVO)} | tablas revisadas {len(TABLAS)}")

# ---------- clasificacion ----------
def tipo(p):
    f = fila.get(p)
    if f is None: return "ALTA"
    if f["RUC"] != RUC: return "OTRO_RUC"
    return "REASIGNA"
MARCA = {"ALTA": f"NUEVO - alta {HOY}", "REASIGNA": f"NUEVO - reasignado {HOY}",
         "OTRO_RUC": "NUEVO - fila registrada con RUC {r}; se traslada a " + RUC}

# ---------- excel ----------
HDR, HF, AM = PatternFill("solid", fgColor="1F3864"), Font(color="FFFFFF", bold=True), PatternFill("solid", fgColor="FFF2CC")
wb = openpyxl.Workbook(); ws = wb.active; ws.title = "EMPRESA-RUC-PLACA-IMEI"
COLS = ["EMPRESA", "RUC", "PLACA", "IMEI", "RUTA", "SENTIDO IDA", "SENTIDO VUELTA", "ORIGEN_IMEI"]
ws.append(COLS)
for c in ws[1]: c.fill, c.font, c.alignment = HDR, HF, Alignment(horizontal="center", vertical="center", wrap_text=True)
for p in sorted(PLACAS):
    t = tipo(p)
    ws.append([EMPRESA, RUC, p, NUEVO[p], RUTA, IT_IDA, IT_VTA, MARCA[t].format(r=fila.get(p, {}).get("RUC"))])
for f in ws.iter_rows(min_row=2):
    f[3].number_format = "@"; f[3].fill = AM
for i, col in enumerate(COLS, 1):
    ancho = max(len(col) + 2, max((len(str(c.value or "")) for c in ws[get_column_letter(i)]), default=10) + 2)
    ws.column_dimensions[get_column_letter(i)].width = min(ancho, 60)
ws.freeze_panes = "A2"; ws.auto_filter.ref = f"A1:H{ws.max_row}"
SN = {"A": "IDA", "B": "VUELTA"}
for sent in ("IDA", "VUELTA"):
    h = wb.create_sheet(f"POLILINEA_{sent}")
    h.append(["RUTA", "SENTIDO", "ORDEN", "LATITUD", "LONGITUD"])
    for c in h[1]: c.fill, c.font, c.alignment = HDR, HF, Alignment(horizontal="center")
    for s, o, la, lo in poli:
        if SN.get((s or "").strip().upper(), (s or "").strip().upper()) == sent:
            h.append([RUTA, sent, int(o or 0), float(la), float(lo)])
    for col, a in (("A", 10), ("B", 10), ("C", 10), ("D", 16), ("E", 16)): h.column_dimensions[col].width = a
    h.freeze_panes = "A2"
    for f in h.iter_rows(min_row=2): f[3].number_format = f[4].number_format = "0.000000"
    print(f"   POLILINEA_{sent}: {h.max_row - 1} puntos")
XLS = os.path.join(DBT, f"EMPRESA_RUC_PLACA_IMEI_{RUC}_RUTA{RUTA}_PROD_HABILITADOS_v2.xlsx")
wb.save(XLS); print("OK ->", XLS)

# ---------- SQL (NO se ejecuta) ----------
SQL = os.path.join(B, f"actualiza_imeis_{RUC}.sql")
with open(SQL, "w", encoding="utf-8") as fh:
    fh.write(f"-- IMEIs nuevos para 18 placas del RUC {RUC} ({EMPRESA}) - ruta {RUTA}\n")
    fh.write(f"-- Generado {date.today():%Y-%m-%d}. IMEI sinteticos (996 + 12 digitos) verificados contra {len(TABLAS)} tablas con columna IMEI.\n")
    fh.write("-- Columnas de trazabilidad sin tocar. Ejecutar en una transaccion y revisar antes del COMMIT.\n\n")
    for p in sorted(PLACAS):
        t, n, f = tipo(p), NUEVO[p], fila.get(p)
        if t == "ALTA":
            fh.write(f"-- {p}  (sin fila)  ->  {n}\n")
            fh.write("INSERT INTO SICM_VEHICULO_MONITOREO (ID_VEHICULO_MONITOREO, IMEI, PLACA, RUC, ID_ESTADO, FECHA_REGISTRO)\n")
            fh.write(f"  VALUES (SEQ_SICM_VEHICULO_MONITOREO.NEXTVAL, '{n}', '{p}', '{RUC}', 1, SYSDATE);\n")
            fh.write("INSERT INTO SICM_UNIDAD_GPS (ID_UNIDAD_GPS, ID_VEHICULO_MONITOREO, IMEI, ID_ESTADO, FECHA_CREACION)\n")
            fh.write(f"  VALUES (SEQ_SICM_UNIDAD_GPS.NEXTVAL, (SELECT ID_VEHICULO_MONITOREO FROM SICM_VEHICULO_MONITOREO WHERE PLACA = '{p}' AND IMEI = '{n}'),\n")
            fh.write(f"          '{n}', 1, SYSDATE);\n\n")
        else:
            set_ruc = f", RUC = '{RUC}'" if t == "OTRO_RUC" else ""
            fh.write(f"-- {p}  {f['IMEI_VM']} (RUC {f['RUC']})  ->  {n}{'   [TRASLADO DE RUC]' if set_ruc else ''}\n")
            fh.write(f"UPDATE SICM_VEHICULO_MONITOREO SET IMEI = '{n}'{set_ruc}, ID_ESTADO = 1\n")
            fh.write(f" WHERE ID_VEHICULO_MONITOREO = {f['ID_VM']} AND PLACA = '{p}' AND IMEI = '{f['IMEI_VM']}';\n")
            fh.write(f"UPDATE SICM_UNIDAD_GPS SET IMEI = '{n}', ID_ESTADO = 1\n")
            fh.write(f" WHERE ID_UNIDAD_GPS = {f['ID_GPS']} AND IMEI = '{f['IMEI_GPS']}';\n\n")
    fh.write("-- Verificacion antes del COMMIT:\n")
    fh.write(f"-- SELECT vm.PLACA, vm.RUC, vm.IMEI, g.IMEI, vm.ID_ESTADO, g.ID_ESTADO FROM SICM_VEHICULO_MONITOREO vm\n"
             f"--   JOIN SICM_UNIDAD_GPS g ON g.ID_VEHICULO_MONITOREO = vm.ID_VEHICULO_MONITOREO WHERE vm.PLACA IN ({IN});  -- 18 filas\n")
    fh.write("-- COMMIT;\n")
print("OK ->", SQL)
for p in sorted(PLACAS):
    f = fila.get(p) or {}
    print(f"   {p}  {tipo(p):9s} {f.get('RUC','-'):12s} {f.get('IMEI_VM','-'):16s} -> {NUEVO[p]}")
