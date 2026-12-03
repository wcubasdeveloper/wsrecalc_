"""
Verificacion PREVIA (solo lectura, no modifica nada) a correr la correccion retroactiva.
Simula que pasaria si aplicamos la regla FECHA_REGISTRO<=07-jul como filtro de "programado", y
compara el KM resultante contra el Excel DATA PARA REVISION WILLIAM.xlsx (extraido 13-jul, ya
enviado/consolidado con las empresas) -- para confirmar si esa regla reproduce lo que el Excel
ya dice, o si hay que ajustar el corte.
"""
import openpyxl
import oracledb
import os
from collections import defaultdict

EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'
CORTE = "TO_DATE('2026-07-13 23:59:59','YYYY-MM-DD HH24:MI:SS')"

wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']
excel_agg = defaultdict(lambda: {'empresa': None, 'viajes': 0, 'km': 0.0})
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    ruc = row[3]
    if ruc is None:
        continue
    ruc = str(ruc).strip()
    empresa, km_subsidio = row[4], row[14]
    a = excel_agg[ruc]
    a['empresa'] = empresa
    a['viajes'] += 1
    a['km'] += float(km_subsidio) if km_subsidio is not None else 0.0

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# Simula el FLAG_PROGRAMADO con el corte del 07-jul, sobre la tabla base (no la vista), calculando
# el mismo KM_COMERCIALES_APROBADO que usa V_SICM_KM_SERVICIO_RECALC (tope largo de ruta + 2km).
cur.execute(f"""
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
          AND po.FECHA_REGISTRO <= {CORTE}
      )
    GROUP BY s.RUC_EMPRESA
""")
db_simulado = {}
for ruc, viajes, km in cur.fetchall():
    db_simulado[str(ruc).strip()] = {'viajes': viajes, 'km': float(km) if km else 0.0}

print(f"Excel: {len(excel_agg)} RUC | BD simulada (corte 07-jul): {len(db_simulado)} RUC\n")

rows = []
for ruc, e in excel_agg.items():
    d = db_simulado.get(ruc, {'viajes': 0, 'km': 0.0})
    diff_viajes = e['viajes'] - d['viajes']
    diff_km = round(e['km'] - d['km'], 2)
    rows.append((ruc, e['empresa'], e['viajes'], d['viajes'], diff_viajes, round(e['km'],2), round(d['km'],2), diff_km))

rows.sort(key=lambda r: abs(r[7]), reverse=True)
con_dif = [r for r in rows if abs(r[7]) > 0.5 or r[4] != 0]
print(f"Empresas donde el corte 07-jul NO reproduce el Excel: {len(con_dif)} de {len(rows)}\n")
for r in rows[:15]:
    ruc, emp, ve, vd, dv, ke, kd, dk = r
    print(f"  {ruc} | {(emp or '')[:42]:42s} | viajes E={ve:5d} sim={vd:5d} dif={dv:4d} | km E={ke:10.2f} sim={kd:10.2f} dif={dk:10.2f}")

cur.close(); con.close()
