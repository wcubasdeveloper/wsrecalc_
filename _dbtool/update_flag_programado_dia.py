"""
UPDATE quirurgico (sin borrar/reinsertar filas, sin tocar ID_SERVICIO) de
FLAG_PROGRAMADO / FECHA_PROGRAMACION_REGISTRO para un dia especifico de
SICM_KM_SERVICIO_RECALC, consultando PLACAS_OPERATIVAS (solo lectura) tal como
esta AHORA. No toca SICM_KM_TRAZA_RECALC ni SICM_KM_OBSERVACION -- cero riesgo
de romper vinculos existentes.

Uso: python update_flag_programado_dia.py YYYY-MM-DD
"""
import oracledb, os, sys
from datetime import datetime

fecha_str = sys.argv[1] if len(sys.argv) > 1 else '2026-07-04'
fecha = datetime.strptime(fecha_str, '%Y-%m-%d')

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

print(f"=== Dia {fecha_str} ===")

# 1) Estado ANTES
cur.execute('''
    SELECT NVL(FLAG_PROGRAMADO,-1), COUNT(*) FROM SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO = :f GROUP BY NVL(FLAG_PROGRAMADO,-1)
''', f=fecha)
print("FLAG_PROGRAMADO antes:", cur.fetchall())

# 2) Leer programacion vigente HOY para esa FECHA_OPERATIVA (solo lectura, dblink)
cur.execute('''
    SELECT PLACA, MIN(FECHA_REGISTRO)
    FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU
    WHERE FECHA_OPERATIVA = :f
    GROUP BY PLACA
''', f=fecha)
prog = cur.fetchall()
print(f"Placas programadas encontradas en PLACAS_OPERATIVAS: {len(prog)}")

# 3) UPDATE por lotes -- SOLO estas 2 columnas, SOLO donde coincide PLACA+FECHA_SERVICIO
BATCH = 500
total_afectadas = 0
data = [(freg, str(placa).strip().upper(), fecha) for placa, freg in prog]
for i in range(0, len(data), BATCH):
    lote = data[i:i+BATCH]
    cur.executemany('''
        UPDATE SICM_KM_SERVICIO_RECALC
        SET FLAG_PROGRAMADO = 1, FECHA_PROGRAMACION_REGISTRO = :fr
        WHERE PLACA = :p AND FECHA_SERVICIO = :f
    ''', [{"fr": fr, "p": p, "f": f} for fr, p, f in lote])
    con.commit()
    total_afectadas += cur.rowcount

print(f"Filas actualizadas a FLAG_PROGRAMADO=1: {total_afectadas}")

# 4) Estado DESPUES
cur.execute('''
    SELECT NVL(FLAG_PROGRAMADO,-1), COUNT(*), COUNT(DISTINCT PLACA) FROM SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO = :f GROUP BY NVL(FLAG_PROGRAMADO,-1)
''', f=fecha)
print("FLAG_PROGRAMADO despues:", cur.fetchall())

cur.close(); con.close()
