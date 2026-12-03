import re
import pandas as pd
from openpyxl.worksheet.table import Table, TableStyleInfo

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
            df = pd.DataFrame(rows, columns=cols)
            for c in df.columns:
                conv = pd.to_numeric(df[c], errors='coerce')
                if conv.notna().mean() > 0.8:
                    df[c] = conv
            blocks.append(df); i = k
        i += 1
    return blocks

b = parse_blocks('_dbtool/casuisticas_operadores.out')
op_sin_prog, det_sin_prog, op_multiviaje, det_multiviaje = b

op_sin_prog = op_sin_prog.sort_values('KM_SIN_PROGRAMACION', ascending=False)
det_sin_prog = det_sin_prog.sort_values('KM', ascending=False)
op_multiviaje = op_multiviaje.sort_values('KM_PERDIDO_TOTAL', ascending=False)
det_multiviaje = det_multiviaje.sort_values('KM_PERDIDO', ascending=False)

resumen = pd.DataFrame([{
    'CASUISTICA': 'Operadores SIN programacion pero CON km real (filtrados por la vista)',
    'OPERADORES_AFECTADOS': len(op_sin_prog), 'PLACAS_AFECTADAS': det_sin_prog['PLACA'].nunique(),
    'KM_AFECTADO': round(op_sin_prog['KM_SIN_PROGRAMACION'].sum(), 2)
}, {
    'CASUISTICA': 'Operadores con mal despacho (1 despacho = varios viajes, tope ruta+2km aplicado)',
    'OPERADORES_AFECTADOS': len(op_multiviaje), 'PLACAS_AFECTADAS': det_multiviaje['PLACA'].nunique(),
    'KM_AFECTADO': round(op_multiviaje['KM_PERDIDO_TOTAL'].sum(), 2)
}])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN',
    'OPERADORES_SIN_PROG_CON_KM', 'DETALLE_SIN_PROG_CON_KM',
    'OPERADORES_DESPACHO_MULTIVIAJE', 'DETALLE_DESPACHO_MULTIVIAJE'],
    'DESCRIPCION': [
    'Comparativo de las 2 casuisticas: cuantos operadores (empresas de transporte) y cuanto KM afectado en cada una. Periodo 03 jun - 01 jul 2026 (dias cargados y validados en PROD).',
    'Operadores que TIENEN km real calculado (SICM_KM_SERVICIO_RECALC) pero NO tienen programacion (VEHICULOS.PLACAS_OPERATIVAS) ese dia -> la vista V_SICM_KM_SERVICIO_RECALC los filtra por su INNER JOIN obligatorio a programacion, mostrando 0 km aunque el vehiculo transmitio y el km es real.',
    'Detalle por placa/ruta de la casuistica anterior: dias con km sin programacion, servicios, km.',
    'Operadores con casos de "1 despacho = varios viajes": el motor no corta el viaje (no hay timeout), entonces un solo servicio cubre mas de lo que le corresponde a la ruta por sentido. La vista aplica el tope LARGO_RUTA_SENTIDO + 2 km (regla de V_SICM_KM_SERVICIO_RECALC) y se pierde el resto del km real recorrido.',
    'Detalle por servicio (1 fila = 1 viaje afectado) de la casuistica anterior. Es una Tabla de Excel: usa el filtro de columnas (incl. FECHA_SERVICIO) para acotar a cualquier rango o placa/ruta especifica.'
    ]})

dest = '_recalc/documentos/CASUISTICAS_OPERADORES_KM_SUBSIDIO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    op_sin_prog.to_excel(xw, index=False, sheet_name='OPERADORES_SIN_PROG_CON_KM')
    det_sin_prog.to_excel(xw, index=False, sheet_name='DETALLE_SIN_PROG_CON_KM')
    op_multiviaje.to_excel(xw, index=False, sheet_name='OPERADORES_DESPACHO_MULTIVIAJE')
    det_multiviaje.to_excel(xw, index=False, sheet_name='DETALLE_DESPACHO_MULTIVIAJE')

import openpyxl
wb = openpyxl.load_workbook(dest)
for sheet, df in [('DETALLE_SIN_PROG_CON_KM', det_sin_prog), ('DETALLE_DESPACHO_MULTIVIAJE', det_multiviaje)]:
    ws = wb[sheet]
    nrows, ncols = df.shape
    last_col = openpyxl.utils.get_column_letter(ncols)
    tbl = Table(displayName=f'TBL_{sheet}', ref=f'A1:{last_col}{nrows+1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)
wb.save(dest)

print('creado', dest)
print(resumen.to_string(index=False))
print('\nTop 8 operadores SIN programacion con KM:')
print(op_sin_prog[['RUC_EMPRESA','OPERADOR','PLACAS','KM_SIN_PROGRAMACION']].head(8).to_string(index=False))
print('\nTop 8 operadores con mal despacho (1 despacho = varios viajes):')
print(op_multiviaje[['RUC_EMPRESA','OPERADOR','PLACAS_AFECTADAS','KM_PERDIDO_TOTAL']].head(8).to_string(index=False))
