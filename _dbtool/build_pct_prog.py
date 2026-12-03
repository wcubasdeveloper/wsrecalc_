import re
import pandas as pd

def parse_blocks(path):
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    blocks, i = [], 0
    while i < len(lines):
        if set(lines[i].strip()) == {'-'} and len(lines[i].strip()) >= 20:
            hdr, j = None, i - 1
            while j >= 0:
                if lines[j].strip() and ' | ' in lines[j]:
                    hdr = lines[j]; break
                j -= 1
            cols = [c.strip() for c in hdr.split(' | ')]
            rows, k = [], i + 1
            while k < len(lines):
                if re.match(r'^\(\d+ filas\)', lines[k].strip()):
                    break
                if ' | ' in lines[k]:
                    rows.append([c.strip() for c in lines[k].split(' | ')])
                k += 1
            df = pd.DataFrame(rows, columns=cols)
            blocks.append(df); i = k
        i += 1
    return blocks

emp = parse_blocks('_dbtool/pct_prog_dia_empresa.out')[0]
prog = parse_blocks('_dbtool/prog_dia.out')[0]
emp['FLOTA_AUTORIDAD'] = pd.to_numeric(emp['FLOTA_AUTORIDAD'], errors='coerce')
prog['PROGRAMADOS'] = pd.to_numeric(prog['PROGRAMADOS'], errors='coerce')

dias = [f'2026-06-{d:02d}' for d in range(3, 31)]
flota_map = dict(zip(emp['RUC'], emp['FLOTA_AUTORIDAD']))
razon_map = dict(zip(emp['RUC'], emp['RAZON']))
prog_map = {(r.RUC, r.DIA): r.PROGRAMADOS for r in prog.itertuples(index=False)}

detalle = []
for ruc in emp['RUC']:
    flota = flota_map.get(ruc, 0)
    for d in dias:
        pr = prog_map.get((ruc, d), 0)
        pct = round(pr / flota * 100, 1) if flota else None
        detalle.append([ruc, razon_map.get(ruc), flota, d, pr, pct])
det = pd.DataFrame(detalle, columns=['RUC', 'RAZON', 'FLOTA_AUTORIDAD', 'DIA', 'PROGRAMADOS', 'PCT_PROGRAMADO'])

piv = det.pivot_table(index=['RUC', 'RAZON', 'FLOTA_AUTORIDAD'], columns='DIA', values='PCT_PROGRAMADO', aggfunc='first').reset_index()
prom = det.groupby('RUC')['PCT_PROGRAMADO'].mean().round(1)
piv['PROM_%'] = piv['RUC'].map(prom)
piv = piv.sort_values('PROM_%', ascending=False)

dest = 'recursos/CUADRE_PROGRAMACION_SUBSIDIO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl', mode='a', if_sheet_exists='replace') as xw:
    piv.to_excel(xw, index=False, sheet_name='D_PCT_PROG_MATRIZ')
    det.to_excel(xw, index=False, sheet_name='D_PCT_PROG_DETALLE')
print('agregado a', dest, '| empresas:', len(emp), '| filas detalle:', len(det))
print('\nPromedio % programacion por empresa (top 6 y bottom 6):')
show = piv[['RUC', 'RAZON', 'FLOTA_AUTORIDAD', 'PROM_%']]
print(show.head(6).to_string(index=False))
print('...')
print(show.tail(6).to_string(index=False))
