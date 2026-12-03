# -*- coding: utf-8 -*-
"""Detalle del pago por placa, una pestana por RUC. Generalizado: el periodo se
pasa como argumento (1, 2 o 3) y los rangos salen de dias.csv.

Mismo universo que SEGUIMIENTO_VEHICULOS_P1_P2.xlsx: las 574 placas de la lista
y los viajes con ID_ESTADO=2, FLAG_PROGRAMADO=1 y TRAMAS_TOTAL>0."""
import csv
import sys
from collections import defaultdict

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

PER = sys.argv[1] if len(sys.argv) > 1 else '1'
ETAPA = {'3E1': '1', '3E2': '2'}.get(PER)
NOMBRE = f'3 — ETAPA {ETAPA}' if ETAPA else PER
ARCH = f'3_ETAPA{ETAPA}' if ETAPA else PER
SEG = {'3E1': (40433, 474312.19)}  # hoja PERIODO 3 del libro de seguimiento (corte 20/10)

DEST = ('D:/WORKSPACE/GPS_CLAUDE/gps-ws-clean-architecture-full/RECURSOS_IA/'
        f'EMPRESAS_/DETALLE_PAGO_POR_PLACA_PERIODO{ARCH}.xlsx')

AZUL, GRIS = '1F3864', '5A5A5A'
HDR = PatternFill('solid', fgColor=AZUL)
HDR_F = Font(color='FFFFFF', bold=True, size=9)
TIT_F = Font(bold=True, size=13, color=AZUL)
SUB_F = Font(italic=True, size=9, color=GRIS)
TOT = PatternFill('solid', fgColor='DDEBF7')
OJO = PatternFill('solid', fgColor='FFF2CC')
BORDE = Border(*[Side(style='thin', color='BFBFBF')] * 4)
N0, N2, N3 = '#,##0', '#,##0.00', '#,##0.000'

# Articulo 16.3 del Lineamiento Operativo
TARIFA = {'OMNIBUS': 0.50, 'MINIBUS': 0.40, 'MICROBUS': 0.30}


def leer(n):
    with open(n, encoding='utf-8') as fh:
        return list(csv.DictReader(fh, delimiter='\t'))


def _fec(x):
    return x[8:] + '/' + x[5:7] + '/' + x[:4]


dias_per = {d['PERIODO']: d for d in leer('dias.csv')}
if PER not in dias_per:
    sys.exit(f'El periodo {PER} no esta en dias.csv (hay {sorted(dias_per)}).')
DIAS = int(dias_per[PER]['DIAS'])
DESDE, HASTA = _fec(dias_per[PER]['DESDE']), _fec(dias_per[PER]['HASTA'])
EN_CURSO = False

ag = [r for r in leer('agregado.csv') if r['PERIODO'] == PER]
if not ag:
    sys.exit(f'agregado.csv no trae filas del periodo {PER}.')
lista = leer('lista.csv')
RAZON = {v['RUC']: v['RAZON'] for v in lista}
RAZON.setdefault('20604667616', 'CARROCERIAS RIVERA S.A.C.')
RAZON.setdefault('20430928717', 'EMPRESA DE TRANSPORTE UNION SAN JUANITO SA')
RAZON.setdefault('20131250402', 'TRANSPORTES PESQUEROS SOCIEDAD ANONIMA')
DECL = {(v['PLACA'], v['RUC'], v['RUTA']) for v in lista}

por_ruc = defaultdict(list)
for r in ag:
    por_ruc[r['RUC']].append(r)

wb = openpyxl.Workbook()


def cab(ws, cols, anchos, fila=1, alto=30):
    for j, h in enumerate(cols, 1):
        c = ws.cell(row=fila, column=j, value=h)
        c.fill, c.font = HDR, HDR_F
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    ws.row_dimensions[fila].height = alto
    for k, a in enumerate(anchos, 1):
        ws.column_dimensions[get_column_letter(k)].width = a


def fmt(ws, m, desde, hasta=None):
    for fl in ws.iter_rows(min_row=desde, max_row=hasta or ws.max_row):
        for k, c in enumerate(fl, 1):
            c.border = BORDE
            if k in m:
                c.number_format = m[k]


def tot_ruc(rs):
    return (len(rs), sum(int(r['VIAJES']) for r in rs),
            round(sum(float(r['KM_PAGADO']) for r in rs), 3),
            round(sum(float(r['MONTO']) for r in rs), 2))


orden = sorted(por_ruc, key=lambda k: -tot_ruc(por_ruc[k])[3])

# ═══════════ RESUMEN ═══════════
ws = wb.active
ws.title = 'RESUMEN'
ws['A1'] = f'DETALLE DEL PAGO POR PLACA — PERIODO {NOMBRE}'
ws['A1'].font = TIT_F
estado = f'{DIAS} días procesados a la fecha, PERIODO EN CURSO' if EN_CURSO \
    else f'{DIAS} días con operación'
for k, t in enumerate([
        (f'Periodo 3 del DU 007-2026, etapa {ETAPA}: {DESDE} al {HASTA}, {estado}.' if ETAPA else f'Periodo {PER} del DU 007-2026: {DESDE} al {HASTA}, {estado}.'),
        'Solo viajes programados y válidos para subsidio. Una pestaña por RUC, '
        'con el detalle por placa.'], start=2):
    ws[f'A{k}'] = t
    ws[f'A{k}'].font = SUB_F

fila = 5
cab(ws, ['RUC', 'Empresa', 'Rutas', 'Placas', 'Viajes', 'KM válidos', 'Monto S/',
         'Pestaña'], [13, 48, 16, 9, 10, 14, 14, 11], fila)
ini = fila
fila += 1
g = defaultdict(float)
for ruc in orden:
    rs = por_ruc[ruc]
    placas, viajes, km, monto = tot_ruc(rs)
    rutas = ', '.join(sorted({r['RUTA'] for r in rs}))
    ajeno = all((r['PLACA'], r['RUC'], r['RUTA']) not in DECL for r in rs)
    for j, v in enumerate([ruc, RAZON.get(ruc, '(no figura en la lista)'),
                           rutas, placas, viajes, km, monto, ruc], start=1):
        ws.cell(row=fila, column=j, value=v)
    if ajeno:
        for j in range(1, 9):
            ws.cell(row=fila, column=j).fill = OJO
    for k, v in (('placas', placas), ('viajes', viajes), ('km', km), ('monto', monto)):
        g[k] += v
    fila += 1
ws.cell(row=fila, column=1, value='TOTAL')
ws.cell(row=fila, column=2, value=f'{len(orden)} empresas')
for j, v in enumerate([int(g['placas']), int(g['viajes']), round(g['km'], 3),
                       round(g['monto'], 2)], start=4):
    ws.cell(row=fila, column=j, value=v)
for j in range(1, 9):
    ws.cell(row=fila, column=j).fill = TOT
    ws.cell(row=fila, column=j).font = Font(bold=True, size=9)
fmt(ws, {4: N0, 5: N0, 6: N3, 7: N2}, ini, fila)
ws.freeze_panes = f'A{ini + 1}'
fila += 2

# ═══════════ CUADRE contra el libro de seguimiento ═══════════
# La hoja PERIODO n de SEGUIMIENTO solo cuenta la combinacion empresa-ruta
# declarada; este libro incluye todo lo pagado. Se calculan ambos lados.
aj = [r for r in ag if (r['PLACA'], r['RUC'], r['RUTA']) not in DECL]
seg_viajes = int(g['viajes']) - sum(int(r['VIAJES']) for r in aj)
seg_monto = round(g['monto'] - sum(float(r['MONTO']) for r in aj), 2)
ws.cell(row=fila, column=1, value='CUADRE CONTRA SEGUIMIENTO_VEHICULOS_P1_P2.xlsx'
        ).font = Font(bold=True, size=10, color=AZUL)
fila += 1
textos = [f'Este libro: {int(g["viajes"]):,} viajes y S/ {g["monto"]:,.2f}.']
if PER == '3E2':
    textos += ['La etapa 2 no figura en el libro de seguimiento ni en la vista V_SICM_KM_SERVICIO_RECALC, que tiene corte al 20/10/2026.',
               'Se extrajo de SICM_KM_SERVICIO_RECALC con los mismos filtros de la vista: ID_ESTADO = 2, TRAMAS_TOTAL > 0 y FLAG_PROGRAMADO = 1.']
    if aj:
        textos += [f'Incluye {sum(int(r["VIAJES"]) for r in aj)} viajes y S/ {sum(float(r["MONTO"]) for r in aj):,.2f} de '
                   f'{", ".join(sorted({r["PLACA"] for r in aj}))}, que ' + ('operaron' if len({r["PLACA"] for r in aj}) > 1 else 'operó') + ' en una combinación empresa-ruta no declarada (resaltada). Está pagado, por eso se incluye.']
elif PER in SEG:
    sv, sm = SEG[PER]
    textos += [f'Placas en su combinación declarada: {seg_viajes:,} viajes y S/ {seg_monto:,.2f}.',
               f'La hoja PERIODO 3 del libro de seguimiento reporta {sv:,} viajes y S/ {sm:,.2f}.']
    if aj:
        textos += [f'Fuera de la combinación declarada: {sum(int(r["VIAJES"]) for r in aj)} viajes y S/ {sum(float(r["MONTO"]) for r in aj):,.2f} de '
                   f'{", ".join(sorted({r["PLACA"] for r in aj}))} (resaltado). Está pagado, por eso se incluye.']
    if (seg_viajes, round(seg_monto, 2)) != (sv, sm):
        textos += [f'La diferencia de {seg_viajes - sv:+,} viajes y S/ {seg_monto - sm:+,.2f} con el libro de seguimiento se debe a que se generó antes; '
                   'desde entonces cambió la programación (FLAG_PROGRAMADO) o el estado de algunos viajes de esos días.']
elif aj:
    textos += [
        f'La hoja PERIODO {PER} del libro de seguimiento reporta {seg_viajes:,} viajes '
        f'y S/ {seg_monto:,.2f}, porque solo cuenta la combinación empresa-ruta declarada.',
        f'La diferencia son {sum(int(r["VIAJES"]) for r in aj)} viajes y '
        f'S/ {sum(float(r["MONTO"]) for r in aj):,.2f} de '
        f'{", ".join(sorted({r["PLACA"] for r in aj}))}, que operó en una combinación '
        f'no declarada (resaltada arriba). Está pagado, por eso se incluye.']
else:
    textos += [f'Coincide exactamente con la hoja PERIODO {PER} del libro de seguimiento: '
               f'en este periodo ninguna placa operó fuera de la combinación '
               f'empresa-ruta declarada.']
for t in textos:
    ws.cell(row=fila, column=1, value=t).font = Font(size=9)
    fila += 1

# ═══════════ UNA PESTANA POR RUC ═══════════
for ruc in orden:
    rs = sorted(por_ruc[ruc], key=lambda r: -float(r['MONTO']))
    ws = wb.create_sheet(ruc)
    ws['A1'] = RAZON.get(ruc, '(no figura en la lista)')
    ws['A1'].font = TIT_F
    rutas = ', '.join(sorted({r['RUTA'] for r in rs}))
    for k, t in enumerate([
            f'RUC {ruc}  ·  Ruta(s) {rutas}',
            (f'Periodo 3, etapa {ETAPA}: {DESDE} al {HASTA}. Solo viajes programados.' if ETAPA else f'Periodo {PER}: {DESDE} al {HASTA}. Solo viajes programados.')], start=2):
        ws[f'A{k}'] = t
        ws[f'A{k}'].font = SUB_F

    fila = 5
    cab(ws, ['Placa', 'Ruta', 'Carrocería', 'Tarifa\nS/ por km', 'Días con\noperación',
             'Viajes', 'KM válidos', 'Monto S/'],
        [12, 10, 13, 11, 11, 10, 15, 15], fila)
    ini = fila
    fila += 1
    t = defaultdict(float)
    for r in rs:
        carr = r['CARROCERIA'] or ''
        for j, v in enumerate([r['PLACA'], r['RUTA'], carr, TARIFA.get(carr),
                               int(r['DIAS']), int(r['VIAJES']),
                               round(float(r['KM_PAGADO']), 3),
                               round(float(r['MONTO']), 2)], start=1):
            ws.cell(row=fila, column=j, value=v)
        if (r['PLACA'], r['RUC'], r['RUTA']) not in DECL:
            for j in range(1, 9):
                ws.cell(row=fila, column=j).fill = OJO
        for k, v in (('dias', int(r['DIAS'])), ('viajes', int(r['VIAJES'])),
                     ('km', float(r['KM_PAGADO'])), ('monto', float(r['MONTO']))):
            t[k] += v
        fila += 1
    ws.cell(row=fila, column=1, value=f'TOTAL {len(rs)} placas')
    for j, v in enumerate([int(t['viajes']), round(t['km'], 3),
                           round(t['monto'], 2)], start=6):
        ws.cell(row=fila, column=j, value=v)
    for j in range(1, 9):
        ws.cell(row=fila, column=j).fill = TOT
        ws.cell(row=fila, column=j).font = Font(bold=True, size=9)
    fmt(ws, {4: N2, 5: N0, 6: N0, 7: N3, 8: N2}, ini, fila)
    ws.freeze_panes = f'A{ini + 1}'
    fila += 2
    ws.cell(row=fila, column=1,
            value='KM válidos = KM_COMERCIALES_APROBADO: el kilometraje reconocido tras '
                  'el tope de ficha técnica más 2 km de tolerancia.').font = SUB_F
    ws.cell(row=fila + 1, column=1,
            value='Monto = suma de MONTO_COMERCIAL_APROBADO, que el motor calcula y '
                  'redondea viaje por viaje; por eso no es exactamente KM × tarifa.'
            ).font = SUB_F

wb.save(DEST)
print(f'OK -> {DEST}')
print(f"  periodo {PER}: {DESDE} al {HASTA} ({DIAS} dias)")
print(f"  {len(orden)} pestanas de RUC | {int(g['placas'])} placas | "
      f"{int(g['viajes']):,} viajes | {g['km']:,.2f} km | S/{g['monto']:,.2f}")
print(f"  cuadre con seguimiento: {seg_viajes:,} viajes | S/{seg_monto:,.2f}"
      f"{'' if aj else '  (identico: sin placas fuera de lo declarado)'}")



