"""
Analiza el Excel "Consolidado Cartas 51.xlsx" (KM_TOTAL por empresa, para las cartas
oficiales) comparando contra el calculo propio: SUM(V_SICM_KM_SERVICIO_RECALC, sin
viajes repuestos) + SUM(V_SICM_REPO_VIAJE) para el rango 03-jun al 02-jul-2026,
igual que hacen los dos stored procedures PKG_SICM_METRICAS_VIAJES.SP_GET_KM_SERVICIOS
y PKG_SICM_METRICAS_REPOSICION.SP_GET_KM_SERVICIOS.
"""
import openpyxl
import oracledb
import os
import re
from collections import defaultdict

# ---- 1) Leer RUC + estado de proceso desde RESUMEN_51_EMPRESAS.xlsx ----
wb2 = openpyxl.load_workbook(r'_recalcreposicion\RESUMEN_51_EMPRESAS.xlsx', read_only=True, data_only=True)
ws2 = wb2['Resumen Reposicion']
rucs_info = {}
for row in ws2.iter_rows(min_row=2, values_only=True):
    if row is None or row[2] is None:
        continue
    ruc = str(row[2]).strip()
    rucs_info[ruc] = {'flag': row[3], 'obs': row[4]}
print(f"RUC en RESUMEN_51_EMPRESAS: {len(rucs_info)}")

# ---- 2) Leer Consolidado Cartas 51 (EMPRESA + KM_TOTAL) ----
wb1 = openpyxl.load_workbook(r'_recalc\EXCEL_OBSERVADO\Consolidado Cartas 51.xlsx', read_only=True, data_only=True)
ws1 = wb1['CONSOLIDADO']
cartas = []
for row in ws1.iter_rows(min_row=2, values_only=True):
    if row is None or row[3] is None:
        continue
    empresa = str(row[3]).strip()
    km_total = row[6]
    if km_total is None:
        continue
    if isinstance(km_total, str):
        km_total = float(km_total.strip())
    cartas.append({'carta': row[1], 'empresa': empresa, 'km_total': float(km_total), 'grupo': row[7]})
print(f"Empresas en Consolidado Cartas 51: {len(cartas)}")

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# ---- 3) RAZON_SOCIAL por RUC, para matchear nombre del Consolidado -> RUC ----
def norm(s):
    s = s.upper()
    s = re.sub(r'[^A-Z0-9 ]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

ruc_to_nombre = {}
for ruc in rucs_info:
    cur.execute("SELECT RAZON_SOCIAL FROM TM_EMPRESA@DBL_ORCLATU WHERE RUC = :r", r=ruc)
    r = cur.fetchone()
    if r:
        ruc_to_nombre[ruc] = r[0]

nombre_norm_to_ruc = {norm(v): k for k, v in ruc_to_nombre.items()}

# match cartas -> ruc
sin_match = []
for c in cartas:
    key = norm(c['empresa'])
    ruc = nombre_norm_to_ruc.get(key)
    if ruc is None:
        # intento parcial: buscar si el nombre normalizado esta contenido
        candidatos = [k for k, v in nombre_norm_to_ruc.items() if key in k or k in key]
        ruc = nombre_norm_to_ruc[candidatos[0]] if candidatos else None
    c['ruc'] = ruc
    if ruc is None:
        sin_match.append(c['empresa'])

print(f"Empresas del Consolidado SIN match de RUC: {len(sin_match)}")
for e in sin_match:
    print("  ", e)

# ---- 4) Calcular KM propio: oficial (sin repuestos) + reposicion, rango 03-jun/02-jul ----
FECHA_INI = "TO_DATE('2026-06-03','YYYY-MM-DD')"
FECHA_FIN = "TO_DATE('2026-07-02','YYYY-MM-DD')"

resultados = []
for c in cartas:
    ruc = c['ruc']
    if ruc is None:
        continue
    # Reproduce EXACTO lo que hace PKG_SICM_METRICAS_VIAJES.SP_GET_KM_SERVICIOS: consulta
    # la VISTA V_SICM_KM_SERVICIO_RECALC (con su JOIN en vivo a PLACAS_OPERATIVAS), no la
    # tabla base.
    cur.execute(f"""
        SELECT NVL(SUM(s.KM_COMERCIALES_APROBADO),0), NVL(SUM(s.KM_ADICIONAL_APROBADO),0), COUNT(*)
        FROM V_SICM_KM_SERVICIO_RECALC s
        WHERE s.RUC_EMPRESA = :ruc
          AND s.FECHA_SERVICIO BETWEEN {FECHA_INI} AND {FECHA_FIN}
          AND s.ES_VIAJE_REPUESTO <> 1
    """, ruc=ruc)
    km_aprobado, km_ajustado, n_oficial = cur.fetchone()
    km_oficial = float(km_aprobado) + float(km_ajustado)

    # Reproduce EXACTO lo que hace PKG_SICM_METRICAS_REPOSICION.SP_GET_KM_SERVICIOS: consulta
    # la VISTA V_SICM_REPO_VIAJE.
    cur.execute(f"""
        SELECT NVL(SUM(v.KM_COMERCIALES_APROBADO),0), COUNT(*)
        FROM V_SICM_REPO_VIAJE v
        WHERE v.RUC_EMPRESA = :ruc
          AND v.FECHA_SERVICIO BETWEEN {FECHA_INI} AND {FECHA_FIN}
    """, ruc=ruc)
    km_repo, n_repo = cur.fetchone()

    km_calc = float(km_oficial) + float(km_repo)
    diff = round(c['km_total'] - km_calc, 2)
    resultados.append({
        'ruc': ruc, 'empresa': c['empresa'], 'carta': c['carta'],
        'km_aprobado': float(km_aprobado), 'km_ajustado': float(km_ajustado),
        'km_matriz_servicios': float(km_oficial), 'km_matriz_reposicion': float(km_repo),
        'km_total_debido': km_calc, 'km_excel': c['km_total'], 'diff': diff,
        'flag_proceso': rucs_info.get(ruc, {}).get('flag'),
    })

resultados.sort(key=lambda r: abs(r['diff']), reverse=True)

print(f"\n{'RUC':13s} {'Empresa':38s} {'Aprobado':>12s} {'Ajustado':>10s} {'MatrizServ':>13s} {'MatrizRepo':>12s} {'TotalDebido':>13s} {'KM Excel':>13s} {'Diff':>12s} {'Flag':>5s}")
n_ok = 0
for r in resultados:
    marca = 'OK' if abs(r['diff']) < 1 else ''
    if marca == 'OK':
        n_ok += 1
    print(f"{r['ruc']:13s} {r['empresa'][:38]:38s} {r['km_aprobado']:12,.2f} {r['km_ajustado']:10,.2f} {r['km_matriz_servicios']:13,.2f} {r['km_matriz_reposicion']:12,.2f} {r['km_total_debido']:13,.2f} {r['km_excel']:13,.2f} {r['diff']:12,.2f} {str(r['flag_proceso']):>5s} {marca}")

print(f"\nCoinciden exacto (diff<1km): {n_ok} de {len(resultados)}")

# ---- Exportar a Excel para revision detallada ----
import openpyxl as oxl
from openpyxl.styles import Font, PatternFill
wb_out = oxl.Workbook()
wso = wb_out.active
wso.title = "Detalle 51 empresas"
headers = ['RUC', 'Empresa', 'N Carta', 'Flag Proceso Repo',
           'KM Aprobado (matriz serv.)', 'KM Ajustado (matriz serv.)', 'KM Matriz Servicios (total)',
           'KM Matriz Reposicion', 'KM Total Debido', 'KM Excel (carta)', 'Diferencia']
wso.append(headers)
for cell in wso[1]:
    cell.font = Font(bold=True)
for r in resultados:
    wso.append([
        r['ruc'], r['empresa'], r['carta'], r['flag_proceso'],
        round(r['km_aprobado'], 2), round(r['km_ajustado'], 2), round(r['km_matriz_servicios'], 2),
        round(r['km_matriz_reposicion'], 2), round(r['km_total_debido'], 2), round(r['km_excel'], 2), r['diff']
    ])
    if abs(r['diff']) >= 1:
        for cell in wso[wso.max_row]:
            cell.fill = PatternFill(start_color='FFF2CC', end_color='FFF2CC', fill_type='solid')
for col in wso.columns:
    maxlen = max(len(str(c.value)) if c.value is not None else 0 for c in col)
    wso.column_dimensions[col[0].column_letter].width = min(maxlen + 2, 45)
out_path = r'_recalc\EXCEL_OBSERVADO\DETALLE_51_EMPRESAS_MATRIZ.xlsx'
wb_out.save(out_path)
print(f"\nExcel de detalle guardado en: {out_path}")

cur.close(); con.close()
