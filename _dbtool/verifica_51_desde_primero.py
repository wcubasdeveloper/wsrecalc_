"""
Re-verifica las 51 empresas de Consolidado Cartas 51.xlsx, pero ahora leyendo la
parte oficial desde la tabla YA CONGELADA SICM_KM_SERVICIO_PRIMERO (en vez de la
vista en vivo), para confirmar que la carga recien hecha reproduce exactamente las
mismas 5 observaciones que ya habiamos encontrado (LIMA SUR, JOSE OLAYA, NUEVO
HORIZONTE, TRANSLIMA, STA CATALINA).
"""
import openpyxl
import oracledb
import os
import re
from collections import defaultdict

wb2 = openpyxl.load_workbook(r'_recalcreposicion\RESUMEN_51_EMPRESAS.xlsx', read_only=True, data_only=True)
ws2 = wb2['Resumen Reposicion']
rucs_info = {}
for row in ws2.iter_rows(min_row=2, values_only=True):
    if row is None or row[2] is None:
        continue
    ruc = str(row[2]).strip()
    rucs_info[ruc] = {'flag': row[3], 'obs': row[4]}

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
    cartas.append({'carta': row[1], 'empresa': empresa, 'km_total': float(km_total)})

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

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

for c in cartas:
    key = norm(c['empresa'])
    ruc = nombre_norm_to_ruc.get(key)
    if ruc is None:
        candidatos = [k for k, v in nombre_norm_to_ruc.items() if key in k or k in key]
        ruc = nombre_norm_to_ruc[candidatos[0]] if candidatos else None
    c['ruc'] = ruc

resultados = []
for c in cartas:
    ruc = c['ruc']
    if ruc is None:
        continue
    # Oficial: leido de la tabla YA CONGELADA (no la vista en vivo)
    cur.execute("""
        SELECT NVL(SUM(KM_COMERCIALES_APROBADO),0), NVL(SUM(KM_ADICIONAL_APROBADO),0), COUNT(*)
        FROM SICM_KM_SERVICIO_PRIMERO
        WHERE RUC_EMPRESA = :ruc
    """, ruc=ruc)
    km_aprobado, km_ajustado, n_oficial = cur.fetchone()
    km_oficial = float(km_aprobado) + float(km_ajustado)

    # Reposicion: sigue en vivo (todavia no congelada)
    cur.execute("""
        SELECT NVL(SUM(KM_COMERCIALES_APROBADO),0), COUNT(*)
        FROM V_SICM_REPO_VIAJE
        WHERE RUC_EMPRESA = :ruc
          AND FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
    """, ruc=ruc)
    km_repo, n_repo = cur.fetchone()

    km_calc = float(km_oficial) + float(km_repo)
    diff = round(c['km_total'] - km_calc, 2)
    resultados.append({
        'ruc': ruc, 'empresa': c['empresa'],
        'km_oficial': float(km_oficial), 'km_repo': float(km_repo), 'km_calc': km_calc,
        'km_carta': c['km_total'], 'diff': diff,
        'flag_proceso': rucs_info.get(ruc, {}).get('flag'),
    })

resultados.sort(key=lambda r: abs(r['diff']), reverse=True)
print(f"{'RUC':13s} {'Empresa':38s} {'KM Oficial(congelado)':>22s} {'KM Repo':>12s} {'KM Calc':>13s} {'KM Excel':>13s} {'Diff':>12s} {'Flag':>5s}")
n_ok = 0
for r in resultados:
    marca = 'OK' if abs(r['diff']) < 1 else ''
    if marca == 'OK':
        n_ok += 1
    print(f"{r['ruc']:13s} {r['empresa'][:38]:38s} {r['km_oficial']:22,.2f} {r['km_repo']:12,.2f} {r['km_calc']:13,.2f} {r['km_carta']:13,.2f} {r['diff']:12,.2f} {str(r['flag_proceso']):>5s} {marca}")

print(f"\nCoinciden exacto (diff<1km): {n_ok} de {len(resultados)}")

cur.close(); con.close()
