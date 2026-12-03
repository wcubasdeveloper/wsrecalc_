import pandas as pd

lines = open('_dbtool/reporte_ejec_empresa_dia.out', encoding='utf-8', errors='replace').read().splitlines()
start = None
for i, ln in enumerate(lines):
    if ln.startswith('DIA | RUC_EMPRESA'):
        start = i + 2
        break
rows = []
for ln in lines[start:]:
    if ln.strip().startswith('(') and 'filas' in ln:
        break
    if ' | ' not in ln:
        continue
    p = [x.strip() for x in ln.split(' | ')]
    if len(p) < 4:
        continue
    dia, ruc, razon, km = p[0], p[1], p[2], p[3]
    try:
        km = float(km)
    except ValueError:
        continue
    rows.append((dia, ruc, razon, km))

df = pd.DataFrame(rows, columns=['DIA', 'RUC', 'RAZON_SOCIAL', 'KM'])
print('filas detalle:', len(df), '| empresas:', df['RUC'].nunique(), '| dias:', df['DIA'].nunique())

# Pivot empresa x dia
piv = df.pivot_table(index=['RUC', 'RAZON_SOCIAL'], columns='DIA', values='KM', aggfunc='sum', fill_value=0)
piv['TOTAL_KM'] = piv.sum(axis=1)
piv = piv.sort_values('TOTAL_KM', ascending=False).round(2)
piv = piv.reset_index()

# Totales por dia
tot_dia = df.groupby('DIA')['KM'].sum().round(2).reset_index().rename(columns={'KM': 'KM_TOTAL'})
tot_dia['EMPRESAS'] = df.groupby('DIA')['RUC'].nunique().values

# Total por empresa (resumen)
tot_emp = (df.groupby(['RUC', 'RAZON_SOCIAL'])['KM'].sum().round(2)
           .sort_values(ascending=False).reset_index().rename(columns={'KM': 'KM_TOTAL_03_22'}))
tot_emp['PARTICIPACION_%'] = (tot_emp['KM_TOTAL_03_22'] / tot_emp['KM_TOTAL_03_22'].sum() * 100).round(2)

dest = 'recursos/REPORTE_EJECUTIVO_KM_03al22jun.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    tot_emp.to_excel(xw, index=False, sheet_name='RESUMEN_POR_EMPRESA')
    piv.to_excel(xw, index=False, sheet_name='EMPRESA_x_DIA')
    tot_dia.to_excel(xw, index=False, sheet_name='TOTAL_POR_DIA')
    df.sort_values(['DIA', 'KM'], ascending=[True, False]).to_excel(xw, index=False, sheet_name='DETALLE')
print('guardado', dest)

print('\n=== KM total del periodo 03-22:', round(df['KM'].sum(), 2), '===')
print('\n--- TOP 12 empresas por KM total ---')
print(tot_emp.head(12).to_string(index=False))
print('\n--- KM total por dia ---')
print(tot_dia.to_string(index=False))
