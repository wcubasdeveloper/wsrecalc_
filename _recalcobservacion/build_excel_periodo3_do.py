# -*- coding: utf-8 -*-
"""
OBSERVACIONES_DO_DESDE_15oct2026.xlsx

Toma la salida de _recalcobservacion (modo reporte, solo lectura) y la organiza en
un Excel para decidir por partes: que aprobar, que rechazar y que revisar a mano.

El motor ya aplico sobre el CSV cargado por la empresa las reglas del subsidio
(corredor 1 km + desvios autorizados 500 m, REENTRADA, SALTO_DISTANCIA,
VELOCIDAD_CERO), sin el filtro de delay porque es data historica y la tabla del CSV
no tiene fecha de recepcion. El ajuste sugerido es KM validado (con tope en el largo
de la ruta + 2 km) menos KM_COMERCIALES_APROBADO, que es lo que efectivamente se paga.

Clasificacion:
  APROBAR   VEREDICTO = SUGIERE_APROBAR_AUMENTO y NO marcado como riesgoso
  RECHAZAR  ajuste = 0 (el KM verificado no supera el ya reconocido)
  AMBIGUO   traza insuficiente (<5 puntos) o riesgoso: al tope de la ruta, o el KM
            crudo del CSV supera 3x el largo de la ruta

Uso: python _recalcobservacion/build_excel_periodo2.py <reporte.txt>
"""
import csv
import sys
from collections import defaultdict
from datetime import date

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

SRC = sys.argv[1] if len(sys.argv) > 1 else '_recalcobservacion/reporte_p3_15oct.txt'
DEST = '_recalcobservacion/OBSERVACIONES_DO_DESDE_15oct2026.xlsx'
PERIODO = 'FECHA_SERVICIO >= 2026-10-15, AREA_RESPONSABLE = DO, CARGO_VIAJE_OBSERVADO = 1 (servicios del 15 al 20-oct)'

TARIFA = {'OMNIBUS': 0.5, 'MINIBUS': 0.4, 'MICROBUS': 0.3}


def num(v):
    try:
        return float(v) if v not in (None, '', '-') else 0.0
    except ValueError:
        return 0.0


# El reporte lo escribio la consola de Windows, no viene en UTF-8: se prueban codecs.
filas = None
for codec in ('utf-8', 'cp1252', 'cp850', 'latin-1'):
    try:
        with open(SRC, encoding=codec) as fh:
            # QUOTE_NONE: el motivo que escribe la empresa trae comillas sueltas y,
            # sin esto, el lector se come las lineas siguientes hasta cerrar la comilla.
            filas = list(csv.DictReader(fh, delimiter='|', quoting=csv.QUOTE_NONE))
        print(f'leido con {codec}')
        break
    except UnicodeDecodeError:
        continue
if filas is None:
    raise SystemExit('no se pudo decodificar el reporte')
print(f'filas leidas: {len(filas)}')

AERO = {l.strip().upper().replace('-', '') for l in open('_recalcobservacion/placas_aerodirecto_excluir.txt', encoding='utf-8') if l.strip()}
for f in filas:
    f['AERODIRECTO'] = 'SI' if f['PLACA'].strip().upper().replace('-', '') in AERO else ''

# ---------------- clasificacion ----------------
for f in filas:
    km_ruta = num(f['KM_RUTA_SENTIDO'])
    km_val = num(f['KM_COMERCIALES_CSV_VALIDADO'])
    km_crudo = num(f['KM_CARGADO_CSV_ACTUAL_INGENUO'])
    ajuste = num(f['KM_AJUSTADO_SUGERIDO'])
    ver = f['VEREDICTO_SUGERIDO']

    # mismos criterios de riesgo que aplica el motor antes de aprobar en automatico
    al_tope = km_val >= (km_ruta + 2 - 0.05)
    divergencia = km_ruta > 0 and (km_crudo / km_ruta) > 3.0
    riesgos = []
    if al_tope:
        riesgos.append('AL_TOPE')
    if divergencia:
        riesgos.append('DIVERGENCIA_EXTREMA')
    f['RIESGO'] = ' + '.join(riesgos)

    # Regla previa a todo: si no hay kilometraje que reconocer, se rechaza.
    # El motor sugiere aprobar cualquier aumento positivo, pero al redondear a
    # milesimos un aumento microscopico queda en 0.000: aprobar eso es aprobar nada.
    if ajuste <= 0:
        f['CLASIFICACION'] = 'RECHAZAR'
        f['SUBMOTIVO'] = ('traza insuficiente y sin kilometraje que reconocer'
                          if ver == 'REVISAR_TRAZA_INSUFICIENTE'
                          else 'el kilometraje verificado no supera el ya reconocido')
    elif ver == 'REVISAR_TRAZA_INSUFICIENTE':
        f['CLASIFICACION'] = 'REVISION_MANUAL'
        f['SUBMOTIVO'] = 'traza insuficiente (menos de 5 puntos en el CSV)'
    elif ver == 'SUGIERE_APROBAR_AUMENTO' and riesgos:
        f['CLASIFICACION'] = 'REVISION_MANUAL'
        f['SUBMOTIVO'] = ('el KM validado llega al tope del largo de la ruta' if al_tope and not divergencia
                          else 'el KM crudo del CSV supera 3 veces el largo de la ruta' if divergencia and not al_tope
                          else 'llega al tope de la ruta y el KM crudo supera 3 veces su largo')
    elif ver == 'SUGIERE_APROBAR_AUMENTO':
        f['CLASIFICACION'] = 'APROBAR'
        f['SUBMOTIVO'] = ''
    else:
        f['CLASIFICACION'] = 'RECHAZAR'
        f['SUBMOTIVO'] = 'el kilometraje verificado no supera el ya reconocido'

    f['AJUSTE_KM'] = round(ajuste, 2)
    f['MONTO_SOLES'] = round(ajuste * TARIFA.get(f['CARROCERIA_SUBSIDIO'], 0), 2)

# ---------------- hojas ----------------
HDR = PatternFill('solid', fgColor='1F3864')
HDR_FONT = Font(color='FFFFFF', bold=True)
VERDE = PatternFill('solid', fgColor='E2EFDA')
ROJO = PatternFill('solid', fgColor='FCE4E4')
AMBAR = PatternFill('solid', fgColor='FFF2CC')

COLS_DET = [
    ('ID_OBSERVACION', 'ID_OBSERVACION'), ('ID_SERVICIO', 'ID_SERVICIO'),
    ('RUC_EMPRESA', 'RUC'), ('CODIGO_RUTA', 'RUTA'), ('SENTIDO', 'SENTIDO'),
    ('PLACA', 'PLACA'), ('FECHA_SERVICIO', 'FECHA'), ('CARROCERIA_SUBSIDIO', 'CARROCERIA'),
    ('KM_RUTA_SENTIDO', 'KM_LARGO_RUTA'), ('KM_APROBADO_ORIGINAL', 'KM_YA_PAGADO'),
    ('CANT_PUNTOS_CSV', 'PUNTOS_CSV'), ('KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_CSV_CRUDO'),
    ('KM_COMERCIALES_CSV_VALIDADO', 'KM_CSV_VALIDADO'),
    ('PCT_PUNTOS_DENTRO_BUFFER', 'PCT_DENTRO_CORREDOR'), ('CANT_SALTOS_DISTANCIA', 'SALTOS'),
    ('AJUSTE_KM', 'AJUSTE_KM'), ('MONTO_SOLES', 'MONTO_S/'),
    ('METODO_CALCULO', 'METODO'), ('PCT_SOLAPAMIENTO_CSV_VS_OFICIAL', 'PCT_SOLAPAMIENTO'),
    ('RIESGO', 'RIESGO'), ('SUBMOTIVO', 'SUBMOTIVO'), ('AERODIRECTO', 'PLACA_AERODIRECTO'),
    ('MOTIVO_OBSERVACION_EMPRESA', 'MOTIVO_QUE_ALEGA_LA_EMPRESA'),
]
NUMERICAS = {'KM_LARGO_RUTA', 'KM_YA_PAGADO', 'KM_CSV_CRUDO', 'KM_CSV_VALIDADO',
             'PCT_DENTRO_CORREDOR', 'AJUSTE_KM', 'MONTO_S/', 'PCT_SOLAPAMIENTO'}
ENTEROS = {'PUNTOS_CSV', 'SALTOS'}


def hoja(wb, titulo, datos, primera=False):
    ws = wb.active if primera else wb.create_sheet()
    ws.title = titulo
    ws.append([n for _, n in COLS_DET])
    for c in ws[1]:
        c.fill, c.font = HDR, HDR_FONT
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    for f in datos:
        fila = []
        for k, n in COLS_DET:
            v = f.get(k, '')
            if n in NUMERICAS:
                v = round(num(v), 2)
            elif n in ENTEROS:
                v = int(num(v))
            fila.append(v)
        ws.append(fila)
    anchos = {'ID_OBSERVACION': 15, 'ID_SERVICIO': 13, 'RUC': 13, 'RUTA': 8, 'SENTIDO': 8,
              'PLACA': 9, 'FECHA': 11, 'CARROCERIA': 12, 'MOTIVO_QUE_ALEGA_LA_EMPRESA': 55,
              'SUBMOTIVO': 42, 'METODO': 20, 'RIESGO': 22}
    for i, (_, n) in enumerate(COLS_DET, 1):
        ws.column_dimensions[get_column_letter(i)].width = anchos.get(n, 15)
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    return ws


wb = openpyxl.Workbook()

grupos = defaultdict(list)
for f in filas:
    grupos[f['CLASIFICACION']].append(f)

# --- RESUMEN ---
ws = wb.active
ws.title = 'RESUMEN'
ws.append(['OBSERVACIONES DO PENDIENTES - DESDE 15-OCT-2026'])
ws['A1'].font = Font(bold=True, size=14)
ws.append([])
ws.append(['Periodo', PERIODO])
ws.append(['Generado', f'{date.today():%Y-%m-%d}'])
ws.append(['Motor', '_recalcobservacion (modo reporte, solo lectura)'])
ws.append([])
ws.append(['CLASIFICACION', 'OBSERVACIONES', 'AJUSTE_KM', 'MONTO_S/'])
for c in ws[7]:
    c.fill, c.font = HDR, HDR_FONT
orden = ['APROBAR', 'RECHAZAR', 'REVISION_MANUAL']
for g in orden:
    d = grupos.get(g, [])
    ws.append([g, len(d), round(sum(f['AJUSTE_KM'] for f in d), 2),
               round(sum(f['MONTO_SOLES'] for f in d), 2)])
ws.append(['TOTAL', len(filas), round(sum(f['AJUSTE_KM'] for f in filas), 2),
           round(sum(f['MONTO_SOLES'] for f in filas), 2)])
for r in ws.iter_rows(min_row=8, max_row=8 + len(orden)):
    if r[0].value == 'APROBAR':
        for c in r:
            c.fill = VERDE
    elif r[0].value == 'RECHAZAR':
        for c in r:
            c.fill = ROJO
    elif r[0].value == 'REVISION_MANUAL':
        for c in r:
            c.fill = AMBAR
ws[f'A{8 + len(orden)}'].font = Font(bold=True)

ws.append([])
ws.append(['DETALLE DE REVISION MANUAL'])
ws[f'A{ws.max_row}'].font = Font(bold=True)
ws.append(['SUBMOTIVO', 'OBSERVACIONES', 'AJUSTE_KM_EN_JUEGO'])
for c in ws[ws.max_row]:
    c.fill, c.font = HDR, HDR_FONT
sub = defaultdict(list)
for f in grupos.get('REVISION_MANUAL', []):
    sub[f['SUBMOTIVO']].append(f)
for k, v in sorted(sub.items(), key=lambda kv: -len(kv[1])):
    ws.append([k, len(v), round(sum(x['AJUSTE_KM'] for x in v), 2)])

ws.append([])
ws.append(['POR EMPRESA'])
ws[f'A{ws.max_row}'].font = Font(bold=True)
ws.append(['RUC', 'OBS_TOTAL', 'APROBAR', 'RECHAZAR', 'REVISION_MANUAL', 'AJUSTE_KM_APROBAR', 'MONTO_S/_APROBAR'])
for c in ws[ws.max_row]:
    c.fill, c.font = HDR, HDR_FONT
por_ruc = defaultdict(list)
for f in filas:
    por_ruc[f['RUC_EMPRESA']].append(f)
for ruc, d in sorted(por_ruc.items(),
                     key=lambda kv: -sum(x['MONTO_SOLES'] for x in kv[1] if x['CLASIFICACION'] == 'APROBAR')):
    ap = [x for x in d if x['CLASIFICACION'] == 'APROBAR']
    ws.append([ruc, len(d), len(ap),
               sum(1 for x in d if x['CLASIFICACION'] == 'RECHAZAR'),
               sum(1 for x in d if x['CLASIFICACION'] == 'REVISION_MANUAL'),
               round(sum(x['AJUSTE_KM'] for x in ap), 2),
               round(sum(x['MONTO_SOLES'] for x in ap), 2)])
ws.column_dimensions['A'].width = 46
for col in 'BCDEFG':
    ws.column_dimensions[col].width = 18

# --- hojas de detalle ---
for g in orden:
    hoja(wb, g, sorted(grupos.get(g, []), key=lambda f: -f['MONTO_SOLES']))

# --- muestra para verificar a mano ---
muestra = []
for g in orden:
    d = sorted(grupos.get(g, []), key=lambda f: -f['MONTO_SOLES'])
    muestra += d[:10] + d[len(d) // 2:len(d) // 2 + 5] + d[-5:] if len(d) > 20 else d
hoja(wb, 'VERIFICAR_A_MANO', muestra)

# --- LEEME ---
ws = wb.create_sheet('LEEME')
for fila in [
    ['COMO SE CALCULO'],
    [],
    ['', 'Se aplicaron al CSV que cargo la empresa las mismas reglas del subsidio que usa _recalc,'],
    ['', 'con dos diferencias: se omite el filtro de delay (es data historica y la tabla del CSV no'],
    ['', 'tiene fecha de recepcion) y el corredor se amplia con los desvios autorizados.'],
    [],
    ['Corredor', 'ruta autorizada 1,000 m  +  desvios autorizados 500 m'],
    ['', 'Los desvios se toman con la version vigente A LA FECHA DEL VIAJE, no la de hoy.'],
    ['Reglas', 'FUERA_BUFFER, REENTRADA, SALTO_DISTANCIA (>1 km), VELOCIDAD_CERO (<10 m y vel=0)'],
    ['Tope', 'el KM validado no puede exceder el largo de la ruta + 2 km'],
    ['Ajuste', 'KM validado (con tope) - KM_COMERCIALES_APROBADO, con piso en 0'],
    ['', 'KM_COMERCIALES_APROBADO es lo que efectivamente se paga.'],
    ['Metodo', 'SUMAR_COMPLEMENTO si el CSV cubre una ventana que la traza oficial no tiene'],
    ['', '(solapamiento < 50%); COMPARAR_TOTALES si re-transmite lo ya cubierto.'],
    [],
    ['CLASIFICACION'],
    ['APROBAR', 'el ajuste es mayor que 0 y no hay senales de riesgo'],
    ['RECHAZAR', 'el ajuste es exactamente 0: el kilometraje verificado no supera el ya reconocido,'],
    ['', 'o la traza no alcanza para reconocer nada. No hay kilometraje que aprobar.'],
    ['REVISION_MANUAL', 'traza con menos de 5 puntos, o el KM validado llega al tope del largo de la ruta,'],
    ['', 'o el KM crudo del CSV supera 3 veces el largo de la ruta -> revision manual'],
    [],
    ['COLUMNAS UTILES PARA VERIFICAR A MANO'],
    ['PCT_DENTRO_CORREDOR', 'que porcentaje de los puntos del CSV cayo dentro del corredor'],
    ['SALTOS', 'cuantos tramos se descartaron por superar 1 km entre puntos consecutivos'],
    ['KM_CSV_CRUDO', 'suma Haversine sin reglas (lo que devuelve hoy SP_OBTENER_KILOMETRAJE_TRAZA)'],
    ['KM_CSV_VALIDADO', 'lo mismo pero despues de aplicar las reglas'],
    ['PCT_SOLAPAMIENTO', 'cuanto del CSV cae dentro de la ventana horaria del viaje oficial'],
    [],
    ['NADA DE ESTO SE EJECUTO EN LA BASE DE DATOS: el motor corrio en modo reporte.'],
]:
    ws.append(fila)
ws['A1'].font = Font(bold=True, size=13)
for celda in ('A16', 'A22'):
    ws[celda].font = Font(bold=True)
ws.column_dimensions['A'].width = 24
ws.column_dimensions['B'].width = 92

wb.save(DEST)
print(f'OK -> {DEST}')
for g in orden:
    d = grupos.get(g, [])
    print(f'   {g:<9} {len(d):>6} obs   {sum(f["AJUSTE_KM"] for f in d):>12,.2f} km   S/{sum(f["MONTO_SOLES"] for f in d):>12,.2f}')
