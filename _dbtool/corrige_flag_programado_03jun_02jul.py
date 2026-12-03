"""
Correccion retroactiva de FLAG_PROGRAMADO / FECHA_PROGRAMACION_REGISTRO en
SICM_KM_SERVICIO_RECALC para el rango 03-jun al 02-jul-2026.

Congela el estado de programacion (PLACAS_OPERATIVAS, schema SISSIT, solo lectura) usando el
corte legitimo del 07-jul-2026 23:59:59 (fecha en que debio cerrarse la habilitacion retroactiva).
Cualquier fila de PLACAS_OPERATIVAS registrada DESPUES de ese corte (ej. las del 14/07 encontradas
en AMANCAES/CHABAQUITO) queda excluida -- esas placas+dia quedan con FLAG_PROGRAMADO=0 (el default
que ya trae la columna via ALTER TABLE), reflejando que no deberian haber contado como programadas
dentro del plazo autorizado.

NO toca el schema SISSIT (solo lectura via DBL_ORCLATU). Solo escribe en nuestra tabla
SICM_KM_SERVICIO_RECALC (schema SISSUBSIDIO).

Uso: setear RECALC_CS_PROD (o RECALC_CS_DEV) en el entorno antes de correr.
    python corrige_flag_programado_03jun_02jul.py --env prod   (o --env dev)
"""
import oracledb
import os
import sys
from datetime import datetime

RANGO_MIN = datetime(2026, 6, 3)
RANGO_MAX = datetime(2026, 7, 2)
CORTE_REGISTRO = datetime(2026, 7, 7, 23, 59, 59)  # plazo legitimo de cierre (martes 07-jul)

env = "prod"
for i, a in enumerate(sys.argv):
    if a == "--env" and i + 1 < len(sys.argv):
        env = sys.argv[i + 1].lower()

cs_var = "RECALC_CS_DEV" if env == "dev" else "RECALC_CS_PROD"
cs = os.environ[cs_var]
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']
pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]

print(f"Conectando a {env.upper()} ...")
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# ---- 1) Traer TODA la programacion vigente dentro de plazo para el rango, en una sola consulta ----
print(f"Leyendo PLACAS_OPERATIVAS (solo lectura) para {RANGO_MIN.date()}..{RANGO_MAX.date()}, corte={CORTE_REGISTRO} ...")
cur.execute("""
    SELECT PLACA, FECHA_OPERATIVA, MIN(FECHA_REGISTRO) FECHA_REGISTRO
    FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU
    WHERE FECHA_OPERATIVA BETWEEN :fmin AND :fmax
      AND FECHA_REGISTRO <= :corte
    GROUP BY PLACA, FECHA_OPERATIVA
""", fmin=RANGO_MIN, fmax=RANGO_MAX, corte=CORTE_REGISTRO)
rows = cur.fetchall()
print(f"  {len(rows)} combinaciones placa+dia con programacion DENTRO de plazo.")

# ---- 2) UPDATE local (nuestra tabla) en lotes, por placa+dia ----
update_sql = """
    UPDATE SICM_KM_SERVICIO_RECALC
    SET FLAG_PROGRAMADO = 1, FECHA_PROGRAMACION_REGISTRO = :fr
    WHERE UPPER(REPLACE(PLACA,'-','')) = :p AND FECHA_SERVICIO = :f
"""
BATCH = 500
total_filas_afectadas = 0
data = [(fr, str(placa).strip().upper().replace('-', ''), fecha_op) for placa, fecha_op, fr in rows]

for i in range(0, len(data), BATCH):
    lote = data[i:i + BATCH]
    cur.executemany(update_sql, [{"fr": fr, "p": p, "f": f} for fr, p, f in lote])
    con.commit()
    total_filas_afectadas += cur.rowcount
    print(f"  lote {i}-{i+len(lote)} / {len(data)} combos procesados, filas afectadas acumuladas={total_filas_afectadas}")

print(f"\nOK. Total filas de SICM_KM_SERVICIO_RECALC actualizadas con FLAG_PROGRAMADO=1: {total_filas_afectadas}")

# ---- 3) Resumen de verificacion ----
cur.execute("""
    SELECT FLAG_PROGRAMADO, COUNT(*), COUNT(DISTINCT PLACA)
    FROM SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO BETWEEN :fmin AND :fmax
    GROUP BY FLAG_PROGRAMADO
""", fmin=RANGO_MIN, fmax=RANGO_MAX)
print("\nResumen final FLAG_PROGRAMADO en el rango:")
for flag, n, placas in cur.fetchall():
    print(f"  FLAG_PROGRAMADO={flag}: {n} servicios, {placas} placas distintas")

cur.close()
con.close()
