"""
DRY-RUN (solo lectura, no modifica nada). Cuenta cuantas filas de
SICM_KM_SERVICIO_RECALC quedarian afectadas si marcamos FLAG_PROGRAMADO=1 para
toda combinacion (RUC, PLACA, FECHA_SERVICIO) presente en el Excel
DATA PARA REVISION WILLIAM.xlsx (03-jun al 02-jul-2026).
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

print(f"Combinaciones distintas (RUC, PLACA, FECHA) en el Excel: {len(combos)}")

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# Cuantas filas de SICM_KM_SERVICIO_RECALC matchean esas combinaciones (RUC+PLACA+FECHA),
# y de esas cuantas YA tienen FLAG_PROGRAMADO=1 vs =0 actualmente.
cur.execute("""
    SELECT NVL(FLAG_PROGRAMADO,0), COUNT(*)
    FROM SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
    GROUP BY NVL(FLAG_PROGRAMADO,0)
""")
print("\nEstado actual de FLAG_PROGRAMADO en TODO el rango (antes de marcar):")
for flag, n in cur.fetchall():
    print(f"  FLAG_PROGRAMADO={flag}: {n} filas")

# Contar filas totales que matchean combos del excel (por lotes, para no mandar un IN gigante)
combos_list = list(combos)
total_match = 0
BATCH = 900  # Oracle limita a 1000 elementos en IN con listas simples; usamos tabla temporal via UNION ALL en lotes
for i in range(0, len(combos_list), BATCH):
    lote = combos_list[i:i+BATCH]
    binds = {}
    union_parts = []
    for j, (ruc, placa, fecha) in enumerate(lote):
        union_parts.append(f"SELECT :ruc{j} r, :placa{j} p, :fecha{j} f FROM dual")
        binds[f"ruc{j}"] = ruc
        binds[f"placa{j}"] = placa
        binds[f"fecha{j}"] = fecha
    sql = f"""
        SELECT COUNT(*)
        FROM SICM_KM_SERVICIO_RECALC s
        JOIN ({' UNION ALL '.join(union_parts)}) c
          ON c.r = s.RUC_EMPRESA AND c.p = s.PLACA AND c.f = s.FECHA_SERVICIO
    """
    cur.execute(sql, binds)
    total_match += cur.fetchone()[0]

print(f"\nFilas de SICM_KM_SERVICIO_RECALC que quedarian con FLAG_PROGRAMADO=1 (matchean Excel): {total_match}")

cur.close(); con.close()
