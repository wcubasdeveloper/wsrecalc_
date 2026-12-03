"""
Dentro del padron de Periodo 1 (03-jun al 02-jul-2026, RUC+RUTA+PLACA distintos,
10,451 combinaciones), busca combinaciones cuya (unica) evidencia de programacion
sea un registro tardio en PLACAS_OPERATIVAS (FECHA_REGISTRO muy posterior a
FECHA_OPERATIVA, o cercano/posterior a cuando se genero el Excel oficial 13-jul).
"""
import oracledb
import os
from datetime import datetime

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

FECHA_INI = datetime(2026, 6, 3)
FECHA_FIN = datetime(2026, 7, 2)

print("=== Padron Periodo 1: combinaciones RUC+RUTA+PLACA distintas ===")
cur.execute("""
    SELECT DISTINCT RUC_EMPRESA, CODIGO_RUTA, PLACA
    FROM V_SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO BETWEEN :fi AND :ff
""", fi=FECHA_INI, ff=FECHA_FIN)
padron = cur.fetchall()
print(f"  Total: {len(padron)}")

# Para cada placa del padron, traer el FECHA_REGISTRO minimo/maximo de PLACAS_OPERATIVAS
# que la respalda dentro del rango (solo lectura, dblink).
placas = sorted({p[2] for p in padron})
print(f"  Placas distintas: {len(placas)}")

BATCH = 900
reg_por_placa = {}
for i in range(0, len(placas), BATCH):
    lote = placas[i:i+BATCH]
    placeholders = ",".join(f"'{p}'" for p in lote)
    cur.execute(f"""
        SELECT PLACA, FECHA_OPERATIVA, MIN(FECHA_REGISTRO), MAX(FECHA_REGISTRO), COUNT(*)
        FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU
        WHERE PLACA IN ({placeholders})
          AND FECHA_OPERATIVA BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
        GROUP BY PLACA, FECHA_OPERATIVA
    """)
    for placa, fecha_op, freg_min, freg_max, n in cur.fetchall():
        reg_por_placa.setdefault(placa, []).append((fecha_op, freg_min, freg_max, n))

CORTE_EXCEL = datetime(2026, 7, 13, 23, 59, 59)

print("\n=== Combinaciones cuya (unica) programacion en el rango se registro TARDE (>= 07-jul) ===")
sospechosas = []
for ruc, ruta, placa in padron:
    regs = reg_por_placa.get(placa, [])
    if not regs:
        sospechosas.append((ruc, ruta, placa, None, None, "SIN_REGISTRO_PLACAS_OPERATIVAS"))
        continue
    # Si TODAS las fechas de registro (para cualquier dia operativo del rango) son tardias
    todas_tardias = all(freg_min and freg_min >= datetime(2026,7,7) for (_, freg_min, _, _) in regs)
    max_reg = max((freg_max for (_, _, freg_max, _) in regs if freg_max), default=None)
    if todas_tardias:
        dias_bien = sum(1 for (fop, _, _, _) in regs)
        sospechosas.append((ruc, ruta, placa, dias_bien, max_reg, "TODA_PROGRAMACION_TARDIA"))

print(f"Combinaciones sospechosas: {len(sospechosas)}")
for ruc, ruta, placa, dias, max_reg, motivo in sorted(sospechosas, key=lambda x: (x[4] or datetime.min), reverse=True)[:40]:
    cur.execute("SELECT RAZON_SOCIAL FROM TM_EMPRESA@DBL_ORCLATU WHERE RUC=:r", r=ruc)
    r = cur.fetchone()
    razon = r[0] if r else ''
    print(f"  {ruc} {razon[:35]:35s} ruta={ruta:6s} placa={placa:9s} dias_con_reg={dias} max_fecha_registro={max_reg} [{motivo}]")

cur.close(); con.close()
