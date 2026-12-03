import re
import pandas as pd
from ev_common import _read_text

# Parseo manual (todo como texto) para no perder ceros a la izquierda en IMEI
lines = _read_text('_out_habilitados_20166324221.txt').splitlines()
rows, cols, capture = [], None, False
for ln in lines:
    if ' | ' in ln and cols is None and 'EMPRESA' in ln and 'PLACA' in ln:
        cols = [c.strip() for c in ln.split(' | ')]
        continue
    if cols is not None:
        if re.match(r'^\(\d+ filas\)', ln.strip()):
            break
        if ' | ' in ln:
            rows.append([c.strip() for c in ln.split(' | ')])

df = pd.DataFrame(rows, columns=cols).replace('<null>', '')
df.columns = ['EMPRESA', 'RUC', 'PLACA', 'IMEI', 'RUTA', 'SENTIDO IDA', 'SENTIDO VUELTA']

out = 'EMPRESA_RUC_PLACA_IMEI_20166324221_PROD_HABILITADOS.xlsx'
with pd.ExcelWriter(out, engine='openpyxl') as w:
    df.to_excel(w, sheet_name='EMPRESA-RUC-PLACA-IMEI', index=False)
    ws = w.sheets['EMPRESA-RUC-PLACA-IMEI']
    for col_cells in ws.columns:
        width = max(len(str(c.value)) for c in col_cells if c.value is not None)
        ws.column_dimensions[col_cells[0].column_letter].width = min(width + 2, 90)

print(f'OK: {out} ({len(df)} filas)')
print(f"  con IMEI: {(df['IMEI'] != '').sum()} | sin IMEI: {(df['IMEI'] == '').sum()}")
