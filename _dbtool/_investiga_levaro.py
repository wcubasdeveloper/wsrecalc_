"""
Investiga la diferencia de KM en LEVARO S.A.C. (RUC 20457920050) entre el Excel
y la tabla congelada SICM_KM_SERVICIO_PRIMERO, bajando a nivel placa+dia y luego
a nivel viaje individual para encontrar la causa exacta.
"""
import openpyxl
import oracledb
import os
from datetime import datetime, date
from collections import defaultdict

RUC = '20457920050'

def parse_fecha(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ('%d/%m/%Y', '%d/%m/%Y %H:%M', '%d/%m/%Y %H:%M:%S'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None

EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']
excel_det = defaultdict(lambda: {'viajes': 0, 'km': 0.0})
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    placa, ruc, f_inicio, km_subsidio = row[1], row[3], row[6], row[14]
    if ruc is None or str(ruc).strip() != RUC or placa is None or f_inicio is None:
        continue
    p = str(placa).strip().upper().replace('-', '')
    fkey = parse_fecha(f_inicio)
    if fkey is None:
        continue
    d = excel_det[(p, fkey)]
    d['viajes'] += 1
    d['km'] += float(km_subsidio) if km_subsidio is not None else 0.0

print(f"Excel: {len(excel_det)} combinaciones placa+dia para RUC {RUC}")

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

cur.execute("""
    SELECT PLACA, FECHA_SERVICIO, COUNT(*), SUM(KM_COMERCIALES_APROBADO)
    FROM SICM_KM_SERVICIO_PRIMERO
    WHERE RUC_EMPRESA = :r
    GROUP BY PLACA, FECHA_SERVICIO
""", r=RUC)
db_det = {}
for placa, fecha, viajes, km in cur.fetchall():
    p = str(placa).strip().upper().replace('-', '')
    fkey = fecha.date() if hasattr(fecha, 'date') else fecha
    db_det[(p, fkey)] = {'viajes': viajes, 'km': float(km) if km else 0.0}

print(f"Tabla: {len(db_det)} combinaciones placa+dia para RUC {RUC}\n")

keys = set(excel_det) | set(db_det)
difs = []
for k in keys:
    e = excel_det.get(k, {'viajes': 0, 'km': 0.0})
    d = db_det.get(k, {'viajes': 0, 'km': 0.0})
    dk = round(e['km'] - d['km'], 2)
    if abs(dk) > 0.01 or e['viajes'] != d['viajes']:
        difs.append((k[0], k[1], e['viajes'], d['viajes'], e['km'], d['km'], dk))

difs.sort(key=lambda x: abs(x[6]), reverse=True)
print(f"Placa+dia con diferencia: {len(difs)}\n")
suma_dif = 0
for placa, fecha, ve, vd, ke, kd, dk in difs[:30]:
    suma_dif += dk
    print(f"  {placa:10s} {fecha} | E viajes={ve} km={ke:9.3f} | Tabla viajes={vd} km={kd:9.3f} | dif={dk:9.3f}")
print(f"\n(mostrando primeros 30, suma de esos 30: {suma_dif:.2f})")
print(f"Suma TOTAL de diferencias en todos los combos: {sum(x[6] for x in difs):.2f}")

# Si hay pocos combos, bajamos a detalle de viaje individual para el primero
if difs:
    placa0, fecha0 = difs[0][0], difs[0][1]
    print(f"\n=== Detalle viaje-por-viaje: {placa0} {fecha0} ===")
    print("--- Filas en tabla SICM_KM_SERVICIO_PRIMERO ---")
    cur.execute("""
        SELECT ID_SERVICIO, SENTIDO, HORA_INICIO, HORA_FIN, KM_COMERCIALES, KM_RUTA_SENTIDO, KM_COMERCIALES_APROBADO, NRO_COPIA
        FROM SICM_KM_SERVICIO_PRIMERO
        WHERE RUC_EMPRESA = :r AND PLACA = :p AND FECHA_SERVICIO = :f
        ORDER BY HORA_INICIO
    """, r=RUC, p=placa0, f=fecha0)
    for row in cur.fetchall():
        print(" ", row)

    print("\n--- Filas en el Excel ---")
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row is None:
            continue
        placa, ruc, f_inicio = row[1], row[3], row[6]
        if ruc is None or str(ruc).strip() != RUC or placa is None:
            continue
        p = str(placa).strip().upper().replace('-', '')
        if p != placa0:
            continue
        fkey = parse_fecha(f_inicio)
        if fkey != fecha0:
            continue
        print(" ", row)

cur.close(); con.close()
