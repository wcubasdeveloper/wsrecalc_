"""
Corrige FLAG_PROGRAMADO / FECHA_PROGRAMACION_REGISTRO en SICM_KM_SERVICIO_RECALC
(03-jun al 02-jul-2026) usando como referencia el Excel oficial YA ENVIADO
"DATA PARA REVISION WILLIAM.xlsx" en vez de un corte de fecha sobre PLACAS_OPERATIVAS.

Logica: para cada combinacion (RUC, PLACA, FECHA_SERVICIO) presente en el Excel,
marca FLAG_PROGRAMADO=1 en todas las filas de SICM_KM_SERVICIO_RECALC que matcheen.
FECHA_PROGRAMACION_REGISTRO se llena con el FECHA_REGISTRO real de
PLACAS_OPERATIVAS@DBL_ORCLATU si existe esa placa+dia (solo lectura); si no existe
ninguna fila alli, queda NULL (el flag=1 se sostiene solo en "estaba en el Excel
ya enviado").

Lo que NO esta en el Excel queda sin tocar (FLAG_PROGRAMADO=0, el default).

NO toca el schema SISSIT (solo lectura via DBL_ORCLATU). Solo escribe en
SICM_KM_SERVICIO_RECALC (schema SISSUBSIDIO).

Uso: setear RECALC_CS_PROD en el entorno antes de correr.
    python marca_flag_programado_desde_excel.py
"""
import openpyxl
import oracledb
import os
from datetime import datetime, date

EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'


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


print("Leyendo Excel...")
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']
combos = set()
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    placa, ruc, f_inicio = row[1], row[3], row[6]
    if ruc is None or placa is None or f_inicio is None:
        continue
    ruc = str(ruc).strip()
    p = str(placa).strip().upper().replace('-', '')
    fkey = parse_fecha(f_inicio)
    if fkey is None:
        continue
    combos.add((ruc, p, fkey))
print(f"  {len(combos)} combinaciones (RUC, PLACA, FECHA) distintas en el Excel.")

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
print("Conectando a PROD...")
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# ---- 1) Traer FECHA_REGISTRO real (solo lectura) para las placas+dia del Excel que si tienen fila en PLACAS_OPERATIVAS ----
print("Leyendo PLACAS_OPERATIVAS (solo lectura) para el rango 03-jun al 02-jul...")
cur.execute("""
    SELECT PLACA, FECHA_OPERATIVA, MIN(FECHA_REGISTRO)
    FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU
    WHERE FECHA_OPERATIVA BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
    GROUP BY PLACA, FECHA_OPERATIVA
""")
fecha_reg_map = {}
for placa, fecha_op, fecha_reg in cur.fetchall():
    p = str(placa).strip().upper().replace('-', '')
    fkey = fecha_op.date() if hasattr(fecha_op, 'date') else fecha_op
    fecha_reg_map[(p, fkey)] = fecha_reg
print(f"  {len(fecha_reg_map)} combinaciones placa+dia con registro en PLACAS_OPERATIVAS.")

# ---- 2) Armar data para el UPDATE: (fecha_registro_o_null, ruc, placa, fecha) ----
data = []
for ruc, placa, fecha in combos:
    fr = fecha_reg_map.get((placa, fecha))
    data.append({"fr": fr, "ruc": ruc, "p": placa, "f": fecha})

update_sql = """
    UPDATE SICM_KM_SERVICIO_RECALC
    SET FLAG_PROGRAMADO = 1, FECHA_PROGRAMACION_REGISTRO = :fr
    WHERE RUC_EMPRESA = :ruc AND PLACA = :p AND FECHA_SERVICIO = :f
"""
BATCH = 500
total_filas_afectadas = 0
print(f"\nActualizando {len(data)} combinaciones en lotes de {BATCH}...")
for i in range(0, len(data), BATCH):
    lote = data[i:i + BATCH]
    cur.executemany(update_sql, lote)
    con.commit()
    total_filas_afectadas += cur.rowcount
    if (i // BATCH) % 20 == 0:
        print(f"  lote {i}-{i+len(lote)} / {len(data)} combos procesados, filas afectadas acumuladas={total_filas_afectadas}")

print(f"\nOK. Total filas de SICM_KM_SERVICIO_RECALC actualizadas con FLAG_PROGRAMADO=1: {total_filas_afectadas}")

# ---- 3) Resumen final ----
cur.execute("""
    SELECT NVL(FLAG_PROGRAMADO,0), COUNT(*), COUNT(DISTINCT PLACA)
    FROM SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
    GROUP BY NVL(FLAG_PROGRAMADO,0)
""")
print("\nResumen final FLAG_PROGRAMADO en el rango:")
for flag, n, placas in cur.fetchall():
    print(f"  FLAG_PROGRAMADO={flag}: {n} servicios, {placas} placas distintas")

cur.close()
con.close()
