"""
SOLO LECTURA. Genera un Excel con el detalle completo de las 88 observaciones
huerfanas de SICM_KM_OBSERVACION, para revision manual: datos de la observacion,
y los candidatos de ID_SERVICIO nuevo encontrados via matching de traza
(SICM_KM_TRAZA_CORREGIDA vs SICM_KM_TRAZA_RECALC), con el conteo de puntos que
respalda a cada candidato.
"""
import oracledb, os
import openpyxl
from openpyxl.styles import Font, PatternFill

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# 1) Detalle de las 88 observaciones huerfanas
cur.execute('''
    SELECT o.ID_OBSERVACION, o.ID_SERVICIO, o.FECHA_OBSERVACION, o.MOTIVO_OBSERVACION,
           o.COMENTARIO_RESOLUCION_DO, o.COMENTARIO_RESOLUCION_DIR, o.AREA_RESPONSABLE,
           o.USUARIO_CREACION_OBS, o.KM_AJUSTADO, o.CARGO_VIAJE_OBSERVADO, o.ID_ESTADO
    FROM SICM_KM_OBSERVACION o
    WHERE NOT EXISTS (SELECT 1 FROM SICM_KM_SERVICIO_RECALC s WHERE s.ID_SERVICIO = o.ID_SERVICIO)
    ORDER BY o.ID_OBSERVACION
''')
obs_rows = cur.fetchall()
print(f"Observaciones huerfanas: {len(obs_rows)}")

# 2) Rango de fechas de trazas corregidas (para acotar el JOIN)
ids_sql = ",".join(str(r[0]) for r in obs_rows)
cur.execute(f'''
    SELECT MIN(TIMESTAMP), MAX(TIMESTAMP) FROM SICM_KM_TRAZA_CORREGIDA WHERE ID_OBSERVACION IN ({ids_sql})
''')
tmin, tmax = cur.fetchone()

# 3) Candidatos por observacion, CON detalle de placa/ruta/fecha_servicio del candidato
print("Buscando candidatos (JOIN acotado)...")
cur.execute(f'''
    SELECT tc.ID_OBSERVACION, tr.ID_SERVICIO, COUNT(*) PUNTOS
    FROM SICM_KM_TRAZA_CORREGIDA tc
    JOIN SICM_KM_TRAZA_RECALC tr
      ON tr.FECHA_HORA = tc.TIMESTAMP AND tr.LATITUD = tc.LATITUD AND tr.LONGITUD = tc.LONGITUD
     AND tr.FECHA_HORA BETWEEN :tmin - 1 AND :tmax + 1
    WHERE tc.ID_OBSERVACION IN ({ids_sql})
    GROUP BY tc.ID_OBSERVACION, tr.ID_SERVICIO
    ORDER BY tc.ID_OBSERVACION, PUNTOS DESC
''', tmin=tmin, tmax=tmax)
candidatos_raw = cur.fetchall()

candidatos_por_obs = {}
for id_obs, id_serv, puntos in candidatos_raw:
    candidatos_por_obs.setdefault(id_obs, []).append((id_serv, puntos))

# 4) Total de puntos corregidos por observacion (para calcular % de cobertura del candidato top)
cur.execute(f'''
    SELECT ID_OBSERVACION, COUNT(*) FROM SICM_KM_TRAZA_CORREGIDA
    WHERE ID_OBSERVACION IN ({ids_sql})
    GROUP BY ID_OBSERVACION
''')
total_puntos_por_obs = dict(cur.fetchall())

# 5) Detalle (PLACA, CODIGO_RUTA, FECHA_SERVICIO) del candidato top, para que la revision manual tenga contexto
top_ids = set()
for id_obs, cands in candidatos_por_obs.items():
    if cands:
        top_ids.add(cands[0][0])
detalle_servicio = {}
if top_ids:
    ids_str = ",".join(str(i) for i in top_ids)
    cur.execute(f'''
        SELECT ID_SERVICIO, PLACA, CODIGO_RUTA, RUC_EMPRESA, FECHA_SERVICIO, SENTIDO
        FROM SICM_KM_SERVICIO_RECALC WHERE ID_SERVICIO IN ({ids_str})
    ''')
    for r in cur.fetchall():
        detalle_servicio[r[0]] = r

# ---- Armar Excel ----
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Observaciones huerfanas"
headers = ['ID_OBSERVACION', 'ID_SERVICIO_VIEJO (huerfano)', 'FECHA_OBSERVACION', 'AREA_RESPONSABLE',
           'EMPRESA (USUARIO_CREACION_OBS)', 'MOTIVO_OBSERVACION', 'COMENTARIO_RESOLUCION_DO',
           'COMENTARIO_RESOLUCION_DIR', 'KM_AJUSTADO', 'CARGO_VIAJE_OBSERVADO', 'ID_ESTADO',
           'TOTAL_PUNTOS_TRAZA_CORREGIDA', 'CANDIDATOS (ID_SERVICIO:puntos)', 'N_CANDIDATOS',
           'ID_SERVICIO_SUGERIDO (mayor puntos)', 'PUNTOS_CANDIDATO_TOP', '% COBERTURA CANDIDATO TOP',
           'CONFIANZA', 'PLACA_SUGERIDA', 'CODIGO_RUTA_SUGERIDO', 'RUC_EMPRESA_SUGERIDO',
           'FECHA_SERVICIO_SUGERIDA', 'SENTIDO_SUGERIDO']
ws.append(headers)
for cell in ws[1]:
    cell.font = Font(bold=True)

fill_alta = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
fill_media = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid')
fill_baja = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')

for id_obs, id_serv_viejo, fecha_obs, motivo, coment_do, coment_dir, area, empresa, km_aj, cargo, estado in obs_rows:
    cands = candidatos_por_obs.get(id_obs, [])
    total_pts = total_puntos_por_obs.get(id_obs, 0)
    cands_str = "; ".join(f"{c[0]}:{c[1]}" for c in cands) if cands else "SIN CANDIDATO"
    n_cands = len(cands)
    if cands:
        top_id, top_pts = cands[0]
        pct = round(100 * top_pts / total_pts, 1) if total_pts else 0
        if n_cands == 1:
            confianza = "ALTA (unico)"
            fill = fill_alta
        elif pct >= 80:
            confianza = "ALTA (dominante)"
            fill = fill_alta
        elif pct >= 60:
            confianza = "MEDIA"
            fill = fill_media
        else:
            confianza = "BAJA - revisar"
            fill = fill_baja
        det = detalle_servicio.get(top_id)
        placa = det[1] if det else None
        ruta = det[2] if det else None
        ruc = det[3] if det else None
        fecha_serv = det[4] if det else None
        sentido = det[5] if det else None
    else:
        top_id = top_pts = pct = None
        confianza = "SIN MATCH"
        fill = fill_baja
        placa = ruta = ruc = fecha_serv = sentido = None

    ws.append([id_obs, id_serv_viejo, fecha_obs, area, empresa, motivo, coment_do, coment_dir,
               km_aj, cargo, estado, total_pts, cands_str, n_cands, top_id, top_pts, pct, confianza,
               placa, ruta, ruc, fecha_serv, sentido])
    for cell in ws[ws.max_row]:
        cell.fill = fill

for col in ws.columns:
    maxlen = max((len(str(c.value)) if c.value is not None else 0) for c in col)
    ws.column_dimensions[col[0].column_letter].width = min(maxlen + 2, 45)
ws.freeze_panes = "A2"

out_path = r'_recalc\EXCEL_OBSERVADO\OBSERVACIONES_HUERFANAS_88_REVISION.xlsx'
wb.save(out_path)
print(f"Guardado en: {out_path}")

cur.close(); con.close()
