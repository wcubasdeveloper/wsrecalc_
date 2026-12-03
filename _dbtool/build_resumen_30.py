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
            for c in df.columns:
                conv = pd.to_numeric(df[c], errors='coerce')
                if conv.notna().mean() > 0.8:
                    df[c] = conv
            blocks.append(df); i = k
        i += 1
    return blocks

b = parse_blocks('_dbtool/resumen_subsidio_03al30.out')
emp, tot, dia, carr, placa = b[0], b[1], b[2], b[3], b[4]
emp = emp.rename(columns={'RUC_EMPRESA': 'RUC'})
emp['KM'] = pd.to_numeric(emp['KM'], errors='coerce')
km_total = emp['KM'].sum()
emp['PARTICIPACION_%'] = (emp['KM'] / km_total * 100).round(2)
emp = emp.sort_values('KM', ascending=False)

# razon por RUC para el detalle de placa
razon_map = dict(zip(emp['RUC'].astype(str), emp['RAZON_SOCIAL']))
placa = placa.rename(columns={'RUC_EMPRESA': 'RUC'})
placa['RAZON_SOCIAL'] = placa['RUC'].astype(str).map(razon_map)
placa['KM'] = pd.to_numeric(placa['KM'], errors='coerce')
placa = placa[['PLACA', 'RUC', 'RAZON_SOCIAL', 'CARROCERIA_SUBSIDIO', 'CODIGO_RUTA', 'SERVICIOS', 'KM']].sort_values('KM', ascending=False)

kpi = pd.DataFrame({
    'INDICADOR': ['Periodo', 'Empresas acogidas', 'Vehiculos acogidos', 'Rutas',
                  'Servicios (viajes)', 'KM oficial de subsidio (KM_COMERCIALES_APROBADO)', 'Fuente'],
    'VALOR': ['03/06/2026 al 30/06/2026 (28 dias)',
              int(tot['EMPRESAS'].iloc[0]), int(tot['VEHICULOS'].iloc[0]), int(tot['RUTAS'].iloc[0]),
              int(tot['SERVICIOS'].iloc[0]), float(tot['KM_TOTAL'].iloc[0]),
              'V_SICM_KM_SERVICIO_RECALC (columna KM_COMERCIALES_APROBADO)']
})

dest = 'recursos/RESUMEN_EJECUTIVO_SUBSIDIO_03al30jun.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    kpi.to_excel(xw, index=False, sheet_name='RESUMEN_EJECUTIVO')
    emp.to_excel(xw, index=False, sheet_name='POR_EMPRESA')
    carr.to_excel(xw, index=False, sheet_name='POR_TIPOLOGIA')
    dia.to_excel(xw, index=False, sheet_name='POR_DIA')
    placa.to_excel(xw, index=False, sheet_name='DETALLE_POR_PLACA')
print('guardado', dest)
print('empresas:', len(emp), '| placas:', len(placa), '| KM total:', round(km_total, 2))
print('\nTipologia (carroceria):')
print(carr.to_string(index=False))
