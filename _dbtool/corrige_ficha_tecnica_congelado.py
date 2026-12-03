"""
Corrige SICM_KM_SERVICIO_PRIMERO para las 8 rutas cuya ficha tecnica (LONGITUD_IDA/
LONGITUD_VUELTA en TR_EMPRESA_RUTA) cambio despues de que se genero el Excel oficial
(13-jul). Recalcula KM_RUTA_SENTIDO y KM_COMERCIALES_APROBADO usando la ficha tecnica
HISTORICA (la que aparece en el Excel, columna KM.AUTORIZADO/FICHA TECNICA), no la
actual (que ya cambio en el otro sistema).

Paso 1: matchear filas del Excel (RUC+PLACA+FECHA+HORA_INICIO) contra
SICM_KM_SERVICIO_PRIMERO para descubrir, por (CODIGO_RUTA, SENTIDO), cual era la
ficha tecnica historica.
Paso 2: UPDATE de KM_RUTA_SENTIDO/KM_COMERCIALES_APROBADO para esas 8 rutas.
"""
import openpyxl
import oracledb
import os
from datetime import datetime, date
from collections import defaultdict, Counter

RUTAS_AFECTADAS = ('1069', '1075', '1218', '1223', '1285', '1353', '1374', '1395')

def parse_fecha(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ('%d/%m/%Y',):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None

EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']

excel_rows = []
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    placa, ruc, ruta, f_ini, h_ini, ficha = row[1], row[3], row[5], row[6], row[7], row[13]
    if ruta is None or str(ruta).strip() not in RUTAS_AFECTADAS:
        continue
    if placa is None or f_ini is None or h_ini is None or ficha is None:
        continue
    fkey = parse_fecha(f_ini)
    if fkey is None:
        continue
    p = str(placa).strip().upper().replace('-', '')
    excel_rows.append({
        'placa': p, 'fecha': fkey, 'hora': str(h_ini).strip(),
        'ruta': str(ruta).strip(), 'ficha': round(float(ficha), 2),
    })

print(f"Filas Excel en rutas afectadas: {len(excel_rows)}")

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# Traer del a tabla congelada: PLACA, FECHA_SERVICIO, HORA_INICIO (HH:MI), CODIGO_RUTA, SENTIDO
placeholders = ",".join(f"'{r}'" for r in RUTAS_AFECTADAS)
cur.execute(f"""
    SELECT PLACA, FECHA_SERVICIO, TO_CHAR(HORA_INICIO,'HH24:MI:SS'), CODIGO_RUTA, SENTIDO
    FROM SICM_KM_SERVICIO_PRIMERO
    WHERE CODIGO_RUTA IN ({placeholders})
""")
tabla_idx = defaultdict(list)
for placa, fecha, hora, ruta, sentido in cur.fetchall():
    p = str(placa).strip().upper().replace('-', '')
    fkey = fecha.date() if hasattr(fecha, 'date') else fecha
    tabla_idx[(p, fkey, hora)].append((ruta, sentido))

# Matchear
votos = defaultdict(Counter)  # (ruta, sentido) -> Counter(ficha_value -> count)
sin_match = 0
for e in excel_rows:
    candidatos = tabla_idx.get((e['placa'], e['fecha'], e['hora']))
    if not candidatos:
        sin_match += 1
        continue
    for ruta, sentido in candidatos:
        votos[(ruta, sentido)][e['ficha']] += 1

print(f"Filas Excel sin match exacto de horario en la tabla: {sin_match} de {len(excel_rows)}")

ficha_historica = {}
print(f"\n{'Ruta':6s} {'Sentido':8s} {'Ficha detectada':>16s} {'Votos':>8s} {'Total':>8s}")
for (ruta, sentido), counter in sorted(votos.items()):
    ficha_val, n = counter.most_common(1)[0]
    total = sum(counter.values())
    ficha_historica[(ruta, sentido)] = ficha_val
    print(f"{ruta:6s} {sentido:8s} {ficha_val:16.2f} {n:8d} {total:8d}  {dict(counter) if len(counter)>1 else ''}")

# ---- UPDATE la tabla congelada con la ficha tecnica historica ----
print("\n=== Aplicando UPDATE a SICM_KM_SERVICIO_PRIMERO ===")
total_filas = 0
for (ruta, sentido), ficha_val in ficha_historica.items():
    cur.execute("""
        UPDATE SICM_KM_SERVICIO_PRIMERO
        SET KM_RUTA_SENTIDO = :fv,
            KM_COMERCIALES_APROBADO = CASE
                WHEN KM_COMERCIALES > :fv2 + 2 THEN ROUND(:fv3 + 2, 2)
                ELSE KM_COMERCIALES
            END
        WHERE CODIGO_RUTA = :ruta AND SENTIDO = :sentido
    """, fv=ficha_val, fv2=ficha_val, fv3=ficha_val, ruta=ruta, sentido=sentido)
    n = cur.rowcount
    total_filas += n
    print(f"  Ruta {ruta} Sentido {sentido}: ficha={ficha_val} -> {n} filas actualizadas")

con.commit()
print(f"\nTotal filas actualizadas: {total_filas}")

cur.close(); con.close()
