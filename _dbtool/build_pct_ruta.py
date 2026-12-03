import re
import pandas as pd

def parse_blocks(path):
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    blocks, i = [], 0
    while i < len(lines):
        if set(lines[i].strip()) == {'-'} and len(lines[i].strip()) >= 20:
            hdr, j = None, i - 1
            while j >= 0:
                if lines[j].strip():
                    hdr = lines[j]; break
                j -= 1
            cols = [c.strip() for c in hdr.split(' | ')] if ' | ' in hdr else [hdr.strip()]
            rows, k = [], i + 1
            while k < len(lines):
                if re.match(r'^\(\d+ filas\)', lines[k].strip()):
                    break
                if lines[k].strip():
                    rows.append([c.strip() for c in lines[k].split(' | ')] if ' | ' in lines[k] else [lines[k].strip()])
                k += 1
            blocks.append(pd.DataFrame(rows, columns=cols)); i = k
        i += 1
    return blocks

b = parse_blocks('_dbtool/pct_prog_ruta.out')
flota, prog, kmr = b[0], b[1], b[2]
flota['FLOTA_AUTORIDAD'] = pd.to_numeric(flota['FLOTA_AUTORIDAD'], errors='coerce')
prog['PROGRAMADOS'] = pd.to_numeric(prog['PROGRAMADOS'], errors='coerce')
km_rutas = set(kmr['CODIGO_RUTA'].astype(str))

# Universo COMPLETO de rutas activas segun autoridad (TM_VEHICULO/TR_EMPRESA_RUTA/TM_TARJETA_CIRCULACION),
# no solo las que ya tienen KM en el periodo.
flota['TIENE_KM'] = flota['CODIGO_RUTA'].astype(str).isin(km_rutas).map({True: 'SI', False: 'NO'})

dias = [f'2026-06-{d:02d}' for d in range(3, 31)] + ['2026-07-01']
fmap = dict(zip(flota['CODIGO_RUTA'], flota['FLOTA_AUTORIDAD']))
rmap = dict(zip(flota['CODIGO_RUTA'], flota['RAZON']))
rucmap = dict(zip(flota['CODIGO_RUTA'], flota['RUC']))
kmmap = dict(zip(flota['CODIGO_RUTA'], flota['TIENE_KM']))
pmap = {(r.CODIGO_RUTA, r.DIA): r.PROGRAMADOS for r in prog.itertuples(index=False)}

det = []
for ruta in flota['CODIGO_RUTA']:
    fl = fmap.get(ruta, 0)
    for d in dias:
        pr = pmap.get((ruta, d), 0)
        pct = round(pr / fl * 100, 1) if fl else None
        det.append([ruta, rucmap.get(ruta), rmap.get(ruta), kmmap.get(ruta), fl, d, pr, pct])
det = pd.DataFrame(det, columns=['CODIGO_RUTA', 'RUC', 'RAZON', 'TIENE_KM', 'FLOTA_AUTORIDAD', 'DIA', 'PROGRAMADOS', 'PCT_PROGRAMADO'])

piv = det.pivot_table(index=['CODIGO_RUTA', 'RUC', 'RAZON', 'TIENE_KM', 'FLOTA_AUTORIDAD'], columns='DIA', values='PCT_PROGRAMADO', aggfunc='first').reset_index()
prom = det.groupby('CODIGO_RUTA')['PCT_PROGRAMADO'].mean().round(1)
piv['PROM_%'] = piv['CODIGO_RUTA'].map(prom)
piv = piv.sort_values('PROM_%', ascending=False)

# Resumen de cumplimiento: cuantas rutas (empresas) caen en cada banda de % programacion promedio
def banda(p):
    if pd.isna(p) or p == 0:
        return '0% (no programo nada)'
    if p < 50:
        return '1-49%'
    if p < 90:
        return '50-89%'
    return '90-100%'

resumen_rows = []
piv_bandas = piv[['CODIGO_RUTA', 'RAZON', 'TIENE_KM', 'PROM_%']].copy()
piv_bandas['BANDA'] = piv_bandas['PROM_%'].apply(banda)
total_rutas = len(piv_bandas)
for tiene_km, grp in piv_bandas.groupby('TIENE_KM'):
    for banda_nombre in ['0% (no programo nada)', '1-49%', '50-89%', '90-100%']:
        n = (grp['BANDA'] == banda_nombre).sum()
        resumen_rows.append([tiene_km, banda_nombre, n, round(n / len(grp) * 100, 1) if len(grp) else 0, len(grp)])
resumen = pd.DataFrame(resumen_rows, columns=['TIENE_KM_EN_PERIODO', 'BANDA_PROGRAMACION', 'N_RUTAS', 'PCT_DENTRO_DEL_GRUPO', 'TOTAL_RUTAS_GRUPO'])

total_general = pd.DataFrame([{
    'UNIVERSO': 'TOTAL RUTAS ACTIVAS (autoridad TM_VEHICULO)', 'N': total_rutas
}, {
    'UNIVERSO': 'RUTAS CON KM EN EL PERIODO (03 jun-01 jul)', 'N': int((piv_bandas['TIENE_KM'] == 'SI').sum())
}, {
    'UNIVERSO': 'RUTAS SIN KM EN EL PERIODO', 'N': int((piv_bandas['TIENE_KM'] == 'NO').sum())
}, {
    'UNIVERSO': 'RUTAS QUE NUNCA PROGRAMARON (0% todos los dias)', 'N': int((piv_bandas['BANDA'] == '0% (no programo nada)').sum())
}, {
    'UNIVERSO': 'RUTAS CON PROGRAMACION >=90% PROMEDIO', 'N': int((piv_bandas['BANDA'] == '90-100%').sum())
}])

import sys
dest = sys.argv[1] if len(sys.argv) > 1 else 'recursos/CUADRE_PROGRAMACION_SUBSIDIO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl', mode='a', if_sheet_exists='replace') as xw:
    piv.to_excel(xw, index=False, sheet_name='E_PCT_PROG_RUTA_MATRIZ')
    det.to_excel(xw, index=False, sheet_name='E_PCT_PROG_RUTA_DETALLE')
    resumen.to_excel(xw, index=False, sheet_name='F_RESUMEN_CUMPLIMIENTO')
    total_general.to_excel(xw, index=False, sheet_name='F_RESUMEN_TOTALES')

import openpyxl
wb2 = openpyxl.load_workbook(dest)
for s in ['E_PCT_PROG_RUTA_MATRIZ', 'E_PCT_PROG_RUTA_DETALLE', 'F_RESUMEN_CUMPLIMIENTO']:
    wb2[s].sheet_properties.tabColor = 'FFFF00'
wb2.save(dest)

print('agregado | rutas TOTAL (universo autoridad):', total_rutas, '| rutas con KM:', len(km_rutas), '| filas detalle:', len(det))
print('Control >100%:', int((det['PCT_PROGRAMADO'].dropna() > 100).sum()), 'celdas (debe ser 0)')
print('\nResumen bandas de cumplimiento:')
print(resumen.to_string(index=False))
print('\nTop 6 rutas por % prog:')
print(piv[['CODIGO_RUTA','RAZON','TIENE_KM','FLOTA_AUTORIDAD','PROM_%']].head(6).to_string(index=False))
print('\nBottom 6 rutas por % prog (con KM):')
print(piv[piv['TIENE_KM']=='SI'][['CODIGO_RUTA','RAZON','FLOTA_AUTORIDAD','PROM_%']].tail(6).to_string(index=False))
