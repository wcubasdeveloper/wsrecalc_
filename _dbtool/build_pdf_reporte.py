# -*- coding: utf-8 -*-
import pandas as pd
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak

XLS = 'recursos/REPORTE_EJECUTIVO_KM_03al22jun.xlsx'
emp = pd.read_excel(XLS, sheet_name='RESUMEN_POR_EMPRESA')
dia = pd.read_excel(XLS, sheet_name='TOTAL_POR_DIA')

styles = getSampleStyleSheet()
h1 = ParagraphStyle('h1', parent=styles['Title'], fontSize=15, spaceAfter=4)
sub = ParagraphStyle('sub', parent=styles['Normal'], fontSize=9, textColor=colors.grey, spaceAfter=8)
cell = ParagraphStyle('cell', parent=styles['Normal'], fontSize=7, leading=8)
cellb = ParagraphStyle('cellb', parent=styles['Normal'], fontSize=7, leading=8, fontName='Helvetica-Bold')

def money(x):
    return f"{x:,.2f}"

HEADER_BG = colors.HexColor('#1F4E78')
ALT_BG = colors.HexColor('#EAF1FB')

def style_table(t, ncols, total_row=False):
    cmds = [
        ('BACKGROUND', (0, 0), (-1, 0), HEADER_BG),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 8),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#B8C4D9')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, ALT_BG]),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]
    if total_row:
        cmds += [
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#D6E4F0')),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('LINEABOVE', (0, -1), (-1, -1), 0.8, HEADER_BG),
        ]
    t.setStyle(TableStyle(cmds))

elems = []

# ---- Pagina 1+: RESUMEN POR EMPRESA ----
elems.append(Paragraph('Reporte Ejecutivo de Subsidio — KM por Empresa', h1))
elems.append(Paragraph('Periodo 03 al 22 de junio de 2026 · KM oficial de subsidio (aprobado, vehiculos programados)', sub))

data = [['#', 'RUC', 'Razon Social', 'KM Total', 'Part. %']]
for i, r in enumerate(emp.itertuples(index=False), 1):
    data.append([str(i),
                 Paragraph(str(r.RUC), cell),
                 Paragraph(str(r.RAZON_SOCIAL), cell),
                 money(r.KM_TOTAL_03_22),
                 f"{r._3:.2f}" if hasattr(r, '_3') else money(0)])
# fila total
tot_km = emp['KM_TOTAL_03_22'].sum()
data.append(['', '', Paragraph('TOTAL GENERAL', cellb), money(tot_km), '100.00'])

t = Table(data, colWidths=[18, 80, 300, 95, 55], repeatRows=1)
style_table(t, 5, total_row=True)
# alinear numericos a la derecha
t.setStyle(TableStyle([('ALIGN', (3, 1), (4, -1), 'RIGHT'), ('ALIGN', (0, 1), (0, -1), 'CENTER')]))
elems.append(t)

# ---- Pagina nueva: TOTAL POR DIA ----
elems.append(PageBreak())
elems.append(Paragraph('Reporte Ejecutivo de Subsidio — KM por Dia', h1))
elems.append(Paragraph('Periodo 03 al 22 de junio de 2026 · KM oficial de subsidio (aprobado, vehiculos programados)', sub))

d2 = [['Dia', 'KM Total', 'N° Empresas']]
for r in dia.itertuples(index=False):
    d2.append([str(r.DIA), money(r.KM_TOTAL), str(int(r.EMPRESAS))])
d2.append(['TOTAL', money(dia['KM_TOTAL'].sum()), ''])
t2 = Table(d2, colWidths=[120, 140, 110], repeatRows=1)
style_table(t2, 3, total_row=True)
t2.setStyle(TableStyle([('ALIGN', (1, 1), (1, -1), 'RIGHT'), ('ALIGN', (2, 1), (2, -1), 'CENTER'),
                        ('ALIGN', (0, 0), (-1, 0), 'CENTER')]))
elems.append(t2)

dest = 'recursos/REPORTE_EJECUTIVO_KM_03al22jun.pdf'
doc = SimpleDocTemplate(dest, pagesize=landscape(A4),
                        leftMargin=15 * mm, rightMargin=15 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                        title='Reporte Ejecutivo KM Subsidio 03-22 jun 2026')
doc.build(elems)
print('PDF generado:', dest, '| empresas:', len(emp), '| dias:', len(dia))
