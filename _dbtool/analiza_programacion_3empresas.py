import openpyxl
import oracledb
import os
from collections import defaultdict

RUCS = ['20126076101', '20135037967', '20536007785']
EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'

wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']
excel_pf = defaultdict(lambda: defaultdict(int))
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    ruc = row[3]
    if ruc is None or str(ruc).strip() not in RUCS:
        continue
    ruc = str(ruc).strip()
    placa = str(row[1]).strip().upper().replace('-', '')
    fecha = str(row[6]).strip()
    excel_pf[ruc][(placa, fecha)] += 1

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

for ruc in RUCS:
    cur.execute("""
        SELECT PLACA, FECHA_SERVICIO, COUNT(*) VIAJES
        FROM V_SICM_KM_SERVICIO_RECALC
        WHERE RUC_EMPRESA = :ruc
          AND FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
        GROUP BY PLACA, FECHA_SERVICIO
    """, ruc=ruc)
    db_pf = {}
    for placa, fecha, viajes in cur.fetchall():
        p = str(placa).strip().upper().replace('-', '')
        f = fecha.strftime('%d/%m/%Y')
        db_pf[(p, f)] = viajes

    dif_combos = []
    for k, v in db_pf.items():
        ev = excel_pf[ruc].get(k, 0)
        if v != ev:
            dif_combos.append((k[0], k[1], ev, v))

    print(f"\n=== RUC {ruc}: {len(dif_combos)} combos placa+fecha con diferencia ===")

    # Para cada combo con diferencia, revisar PLACAS_OPERATIVAS: cuando se registro la programacion
    # vs para que fecha operativa fue, y si esa fecha_registro cae fuera del plazo esperado (07-jul)
    tarde = 0
    a_tiempo = 0
    sin_programacion = 0
    for placa, fecha_str, ev, dbv in dif_combos[:80]:  # limitar por tiempo
        d, m, y = fecha_str.split('/')
        fecha_op = f"{y}-{m}-{d}"
        cur.execute("""
            SELECT FECHA_OPERATIVA, FECHA_REGISTRO FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU
            WHERE PLACA = :p AND FECHA_OPERATIVA = TO_DATE(:f,'YYYY-MM-DD')
        """, p=placa, f=fecha_op)
        r = cur.fetchone()
        if r is None:
            sin_programacion += 1
            continue
        fecha_operativa, fecha_registro = r
        if fecha_registro is None:
            continue
        dias_delay = (fecha_registro.date() - fecha_operativa.date()).days
        if dias_delay > 5:  # registrado varios dias despues de la fecha operativa = sospechoso
            tarde += 1
            if tarde <= 8:
                print(f"  TARDE: PLACA={placa} FECHA_OPERATIVA={fecha_operativa.date()} FECHA_REGISTRO={fecha_registro} (delay={dias_delay}d) excel={ev} bd={dbv}")
        else:
            a_tiempo += 1

    print(f"  Resumen (de los primeros {min(80,len(dif_combos))} combos revisados): registrados TARDE(>5d)={tarde}, a tiempo={a_tiempo}, sin registro en PLACAS_OPERATIVAS={sin_programacion}")

cur.close(); con.close()
