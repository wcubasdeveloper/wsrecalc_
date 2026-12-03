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

b = parse_blocks('_dbtool/resumen_subsidio_03al28.out')
emp, tot, dia = b[0], b[1], b[2]
emp = emp.rename(columns={'RUC_EMPRESA': 'RUC'})
emp['KM'] = pd.to_numeric(emp['KM'], errors='coerce')
emp['VEHICULOS'] = pd.to_numeric(emp['VEHICULOS'], errors='coerce')
km_total = emp['KM'].sum()
emp['PARTICIPACION_%'] = (emp['KM'] / km_total * 100).round(2)
emp = emp.sort_values('KM', ascending=False)

kpi = pd.DataFrame({
    'INDICADOR': ['Periodo', 'Empresas acogidas', 'Vehiculos acogidos', 'Rutas',
                  'Servicios (viajes)', 'KM oficial de subsidio (aprobado)', 'Base de calculo'],
    'VALOR': ['03/06/2026 al 28/06/2026 (26 dias)',
              int(tot['EMPRESAS'].iloc[0]), int(tot['VEHICULOS'].iloc[0]), int(tot['RUTAS'].iloc[0]),
              int(tot['SERVICIOS'].iloc[0]), float(tot['KM_TOTAL'].iloc[0]),
              'V_SICM_KM_SERVICIO_RECALC (KM_COMERCIALES_APROBADO, vehiculos programados)']
})

dest = 'recursos/RESUMEN_EJECUTIVO_SUBSIDIO_03al28jun.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    kpi.to_excel(xw, index=False, sheet_name='RESUMEN_EJECUTIVO')
    emp.to_excel(xw, index=False, sheet_name='POR_EMPRESA')
    dia.to_excel(xw, index=False, sheet_name='POR_DIA')
print('guardado', dest)
print('empresas:', len(emp), '| KM total:', round(km_total, 2))
print('\nTOP 12 empresas por KM:')
print(emp.head(12)[['RUC', 'RAZON_SOCIAL', 'VEHICULOS', 'KM', 'PARTICIPACION_%']].to_string(index=False))
print('\nAnomalia 0-km (revisar):')
print(emp[emp['KM'] == 0][['RUC', 'RAZON_SOCIAL', 'VEHICULOS', 'SERVICIOS', 'KM']].to_string(index=False))
