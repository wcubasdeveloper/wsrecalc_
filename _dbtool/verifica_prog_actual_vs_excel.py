"""
Compara Excel (KM.SUBSIDIO) vs SICM_KM_SERVICIO_RECALC FILTRANDO por programacion
tal como esta AHORA en PLACAS_OPERATIVAS (sin ningun corte de fecha -- el mismo
join en vivo que usa hoy V_SICM_KM_SERVICIO_RECALC), para:
  1) Ver a nivel RUC si coincide o no.
  2) Para las empresas que NO coinciden, bajar a nivel PLACA+FECHA_SERVICIO e
     identificar exactamente que viajes le faltan a la BD (estan en Excel pero
     no pasan el filtro de programacion actual) o le sobran.
"""
import openpyxl
import oracledb
import os
from collections import defaultdict
from datetime import datetime, date


def parse_fecha(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    if not s:
        return None
    for fmt in ('%d/%m/%Y', '%d/%m/%Y %H:%M', '%d/%m/%Y %H:%M:%S'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None

EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'

wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']

# Nivel RUC
excel_agg = defaultdict(lambda: {'empresa': None, 'viajes': 0, 'km': 0.0})
# Nivel PLACA+FECHA (F.INICIO) para el detalle
excel_det = defaultdict(lambda: {'viajes': 0, 'km': 0.0})

for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    placa, ruc = row[1], row[3]
    if ruc is None:
        continue
    ruc = str(ruc).strip()
    empresa, f_inicio, km_subsidio = row[4], row[6], row[14]
    a = excel_agg[ruc]
    a['empresa'] = empresa
    a['viajes'] += 1
    a['km'] += float(km_subsidio) if km_subsidio is not None else 0.0

    if placa is not None and f_inicio is not None:
        p = str(placa).strip().upper().replace('-', '')
        fkey = parse_fecha(f_inicio)
        if fkey is not None:
            key = (ruc, p, fkey)
            d = excel_det[key]
            d['viajes'] += 1
            d['km'] += float(km_subsidio) if km_subsidio is not None else 0.0

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# ---- Nivel RUC: con filtro de programacion ACTUAL (sin corte de fecha) ----
cur.execute("""
    SELECT s.RUC_EMPRESA,
           COUNT(*) VIAJES,
           SUM(CASE
                 WHEN s.KM_COMERCIALES > NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
                 THEN NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
                 ELSE s.KM_COMERCIALES
               END) KM_APROBADO
    FROM SICM_KM_SERVICIO_RECALC s
    JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.CODIGO_RUTA = s.CODIGO_RUTA
    WHERE s.FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
      AND NVL(s.TRAMAS_TOTAL,0) > 0
      AND EXISTS (
        SELECT 1 FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU po
        WHERE po.PLACA = s.PLACA AND po.FECHA_OPERATIVA = s.FECHA_SERVICIO
      )
    GROUP BY s.RUC_EMPRESA
""")
db_prog = {}
for ruc, viajes, km in cur.fetchall():
    db_prog[str(ruc).strip()] = {'viajes': viajes, 'km': float(km) if km else 0.0}

print(f"Excel: {len(excel_agg)} RUC | BD con programacion ACTUAL (sin corte): {len(db_prog)} RUC\n")

rows = []
for ruc, e in excel_agg.items():
    d = db_prog.get(ruc, {'viajes': 0, 'km': 0.0})
    diff_viajes = e['viajes'] - d['viajes']
    diff_km = round(e['km'] - d['km'], 2)
    rows.append((ruc, e['empresa'], e['viajes'], d['viajes'], diff_viajes, round(e['km'],2), round(d['km'],2), diff_km))

rows.sort(key=lambda r: abs(r[7]), reverse=True)
con_dif = [r for r in rows if abs(r[7]) > 0.5 or r[4] != 0]
print(f"=== NIVEL RUC ===")
print(f"Empresas donde la programacion ACTUAL (sin corte de fecha) NO reproduce el Excel: {len(con_dif)} de {len(rows)}\n")
for r in con_dif:
    ruc, emp, ve, vd, dv, ke, kd, dk = r
    print(f"  {ruc} | {(emp or '')[:42]:42s} | viajes E={ve:5d} bd={vd:5d} dif={dv:5d} | km E={ke:10.2f} bd={kd:10.2f} dif={dk:10.2f}")

# ---- Nivel detalle PLACA+FECHA para las empresas con diferencia ----
print(f"\n=== DETALLE: viajes que estan en el Excel pero la BD (con programacion actual) NO tiene o no coinciden en km ===\n")

rucs_con_dif = [r[0] for r in con_dif]
if rucs_con_dif:
    placeholders = ",".join(f"'{r}'" for r in rucs_con_dif)
    cur.execute(f"""
        SELECT s.RUC_EMPRESA, s.PLACA, s.FECHA_SERVICIO,
               COUNT(*) VIAJES,
               SUM(CASE
                     WHEN s.KM_COMERCIALES > NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
                     THEN NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
                     ELSE s.KM_COMERCIALES
                   END) KM_APROBADO,
               MAX(CASE WHEN EXISTS (
                     SELECT 1 FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU po
                     WHERE po.PLACA = s.PLACA AND po.FECHA_OPERATIVA = s.FECHA_SERVICIO
                   ) THEN 1 ELSE 0 END) TIENE_PROG
        FROM SICM_KM_SERVICIO_RECALC s
        JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.CODIGO_RUTA = s.CODIGO_RUTA
        WHERE s.FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
          AND NVL(s.TRAMAS_TOTAL,0) > 0
          AND s.RUC_EMPRESA IN ({placeholders})
        GROUP BY s.RUC_EMPRESA, s.PLACA, s.FECHA_SERVICIO
    """)
    db_det = {}
    for ruc, placa, fecha, viajes, km, tiene_prog in cur.fetchall():
        p = str(placa).strip().upper().replace('-', '')
        fkey = fecha.date() if hasattr(fecha, 'date') else fecha
        db_det[(str(ruc).strip(), p, fkey)] = {'viajes': viajes, 'km': float(km) if km else 0.0, 'prog': tiene_prog}

    for ruc in rucs_con_dif:
        emp = excel_agg[ruc]['empresa']
        keys_emp = [k for k in excel_det if k[0] == ruc]
        faltantes = []
        for key in keys_emp:
            _, placa, fecha = key
            e = excel_det[key]
            d = db_det.get(key)
            if d is None:
                faltantes.append((placa, fecha, e['viajes'], e['km'], 0, 0.0, 'SIN_FILA_BD'))
            elif d['prog'] == 0:
                faltantes.append((placa, fecha, e['viajes'], e['km'], d['viajes'], d['km'], 'SIN_PROGRAMACION'))
            elif round(d['km'] - e['km'], 1) != 0 or d['viajes'] != e['viajes']:
                faltantes.append((placa, fecha, e['viajes'], e['km'], d['viajes'], d['km'], 'DIFERENTE_KM'))
        if faltantes:
            print(f"--- {ruc} | {(emp or '')[:50]} | {len(faltantes)} placa+dia con diferencia ---")
            faltantes.sort(key=lambda x: abs(x[3] - x[5]), reverse=True)
            for placa, fecha, ve, ke, vd, kd, motivo in faltantes[:15]:
                print(f"    {placa:10s} {fecha} | E viajes={ve} km={ke:8.2f} | BD viajes={vd} km={kd:8.2f} | {motivo}")
            if len(faltantes) > 15:
                print(f"    ... y {len(faltantes)-15} mas")
            print()

cur.close(); con.close()
