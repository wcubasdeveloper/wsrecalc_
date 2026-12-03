"""
1) Recalcula los candidatos (mismo criterio ya usado) para las 88 observaciones huerfanas.
2) Para las que tienen EXACTAMENTE 1 candidato: UPDATE SICM_KM_OBSERVACION SET ID_SERVICIO = candidato.
3) Para las que tienen >1 candidato (ambiguas): genera un Excel nuevo, solo con esas, para
   analisis manual (mismo formato que el anterior).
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
ids_sql = ",".join(str(r[0]) for r in obs_rows)

cur.execute(f'''
    SELECT MIN(TIMESTAMP), MAX(TIMESTAMP) FROM SICM_KM_TRAZA_CORREGIDA WHERE ID_OBSERVACION IN ({ids_sql})
''')
tmin, tmax = cur.fetchone()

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

cur.execute(f'''
    SELECT ID_OBSERVACION, COUNT(*) FROM SICM_KM_TRAZA_CORREGIDA
    WHERE ID_OBSERVACION IN ({ids_sql})
    GROUP BY ID_OBSERVACION
''')
total_puntos_por_obs = dict(cur.fetchall())

unicos = []     # (id_obs, id_serv_nuevo)
ambiguos = []    # id_obs
sin_match = []
for id_obs, *_ in obs_rows:
    cands = candidatos_por_obs.get(id_obs, [])
    if len(cands) == 1:
        unicos.append((id_obs, cands[0][0]))
    elif len(cands) > 1:
        ambiguos.append(id_obs)
    else:
        sin_match.append(id_obs)

print(f"Unicos (a corregir): {len(unicos)}")
print(f"Ambiguos (a excel): {len(ambiguos)}")
print(f"Sin match: {len(sin_match)} -> {sin_match}")

# ---- 1) UPDATE de los unicos ----
print("\n=== Aplicando UPDATE a SICM_KM_OBSERVACION para los unicos ===")
for id_obs, id_serv_nuevo in unicos:
    cur.execute('''
        UPDATE SICM_KM_OBSERVACION SET ID_SERVICIO = :nuevo WHERE ID_OBSERVACION = :ido
    ''', nuevo=id_serv_nuevo, ido=id_obs)
con.commit()
print(f"OK. {len(unicos)} filas actualizadas.")

# Verificacion
cur.execute('''
    SELECT COUNT(*) FROM SICM_KM_OBSERVACION o
    WHERE NOT EXISTS (SELECT 1 FROM SICM_KM_SERVICIO_RECALC s WHERE s.ID_SERVICIO = o.ID_SERVICIO)
''')
print("Huerfanas restantes en TODO el sistema:", cur.fetchone())

# ---- 2) Excel con las 11 ambiguas ----
top_ids = set()
for id_obs in ambiguos:
    cands = candidatos_por_obs.get(id_obs, [])
    for c in cands:
        top_ids.add(c[0])
detalle_servicio = {}
if top_ids:
    ids_str = ",".join(str(i) for i in top_ids)
    cur.execute(f'''
        SELECT ID_SERVICIO, PLACA, CODIGO_RUTA, RUC_EMPRESA, FECHA_SERVICIO, SENTIDO, HORA_INICIO, HORA_FIN, KM_COMERCIALES
        FROM SICM_KM_SERVICIO_RECALC WHERE ID_SERVICIO IN ({ids_str})
    ''')
    for r in cur.fetchall():
        detalle_servicio[r[0]] = r

obs_by_id = {r[0]: r for r in obs_rows}

wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Ambiguas (11)"
headers = ['ID_OBSERVACION', 'ID_SERVICIO_VIEJO', 'FECHA_OBSERVACION', 'AREA_RESPONSABLE', 'EMPRESA',
           'MOTIVO_OBSERVACION', 'KM_AJUSTADO', 'CARGO_VIAJE_OBSERVADO', 'TOTAL_PUNTOS_CORREGIDOS',
           'ID_SERVICIO_candidato', 'PUNTOS_candidato', '% cobertura',
           'PLACA', 'CODIGO_RUTA', 'RUC_EMPRESA', 'FECHA_SERVICIO', 'SENTIDO', 'HORA_INICIO', 'HORA_FIN', 'KM_COMERCIALES']
ws.append(headers)
for cell in ws[1]:
    cell.font = Font(bold=True)

fill_top = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
fill_otro = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')

for id_obs in ambiguos:
    row = obs_by_id[id_obs]
    _, id_serv_viejo, fecha_obs, motivo, coment_do, coment_dir, area, empresa, km_aj, cargo, estado = row
    cands = candidatos_por_obs.get(id_obs, [])
    total_pts = total_puntos_por_obs.get(id_obs, 0)
    for i, (id_cand, pts) in enumerate(cands):
        det = detalle_servicio.get(id_cand)
        pct = round(100 * pts / total_pts, 1) if total_pts else 0
        ws.append([
            id_obs if i == 0 else None, id_serv_viejo if i == 0 else None,
            fecha_obs if i == 0 else None, area if i == 0 else None, empresa if i == 0 else None,
            motivo if i == 0 else None, km_aj if i == 0 else None, cargo if i == 0 else None,
            total_pts if i == 0 else None,
            id_cand, pts, pct,
            det[1] if det else None, det[2] if det else None, det[3] if det else None,
            det[4] if det else None, det[5] if det else None, det[6] if det else None,
            det[7] if det else None, det[8] if det else None,
        ])
        for cell in ws[ws.max_row]:
            cell.fill = fill_top if i == 0 else fill_otro

for col in ws.columns:
    maxlen = max((len(str(c.value)) if c.value is not None else 0) for c in col)
    ws.column_dimensions[col[0].column_letter].width = min(maxlen + 2, 40)
ws.freeze_panes = "A2"

out_path = r'_recalc\EXCEL_OBSERVADO\OBSERVACIONES_AMBIGUAS_11_REVISION.xlsx'
wb.save(out_path)
print(f"\nExcel de ambiguas guardado en: {out_path}")

cur.close(); con.close()
