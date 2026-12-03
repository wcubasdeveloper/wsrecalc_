import os, sys
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

B = os.path.dirname(os.path.abspath(__file__)); OUT = sys.argv[1]
rd = lambda n: pd.read_csv(os.path.join(B, n), sep="\t", dtype={"RUC": str})
mes, dia, per, mp, me, emp = rd("mes.csv"), rd("dia.csv"), rd("periodo.csv"), rd("mes_placa.csv"), rd("mes_empresa.csv"), rd("empresas.csv")
RAZ = dict(zip(emp.RUC, emp.RAZON))
NOM = {"2026-06": "Jun-2026", "2026-07": "Jul-2026", "2026-08": "Ago-2026", "2026-09": "Set-2026", "2026-10": "Oct-2026", "2026-11": "Nov-2026"}
RANGO = {"2026-06": "03/06 - 30/06", "2026-07": "01/07 - 31/07", "2026-08": "01/08 y 16/08 - 31/08 (sin viajes 02/08-15/08)",
         "2026-09": "01/09 - 30/09", "2026-10": "01/10 - 31/10", "2026-11": "01/11 - 13/11"}
CICLO = {"2026-06": "DU 006", "2026-07": "DU 006", "2026-08": "DU 006 / DU 007", "2026-09": "DU 007", "2026-10": "DU 007", "2026-11": "DU 007"}

dia["MES"] = dia.FECHA.str[:7]
prom = dia.groupby("MES").agg(VEH_DIA=("VEHICULOS", "mean"), VEH_MAX=("VEHICULOS", "max"), VIA_DIA=("VIAJES", "mean")).reset_index()
mes = mes.merge(prom, on="MES")
mes["VAR_VEH"] = mes.VEHICULOS.diff(); mes["VAR_PCT"] = mes.VEHICULOS.pct_change(); mes["VAR_DIA_PCT"] = mes.VEH_DIA.pct_change()

sets = {m: set(g.PLACA) for m, g in mp.groupby("MES")}
ms = sorted(sets); mov = []
for i, m in enumerate(ms):
    cur = sets[m]
    if i == 0:
        mov.append([NOM[m], len(cur), None, None, None, None, None]); continue
    prev = sets[ms[i - 1]]; vistos = set().union(*[sets[x] for x in ms[:i]])
    mov.append([NOM[m], len(cur), len(cur & prev), len(cur - prev), len(cur - vistos), len((cur - prev) & vistos), len(prev - cur)])

car = mp.pivot_table(index="MES", columns="CAR", values="PLACA", aggfunc="nunique", fill_value=0).reset_index()
carcols = [c for c in ["OMNIBUS", "MINIBUS", "MICROBUS"] if c in car] + [c for c in car.columns if c not in ("MES", "OMNIBUS", "MINIBUS", "MICROBUS")]

wb = Workbook()
H = PatternFill("solid", fgColor="1F4E78"); HF = Font(bold=True, color="FFFFFF"); T = Font(bold=True, size=14, color="1F4E78")
NOTE = Font(italic=True, color="595959")
thin = Side(style="thin", color="BFBFBF"); BD = Border(left=thin, right=thin, top=thin, bottom=thin)


def table(ws, r0, headers, rows, fmts=None, widths=None):
    for j, h in enumerate(headers, 1):
        c = ws.cell(r0, j, h); c.fill = H; c.font = HF; c.border = BD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r0].height = 32
    for i, row in enumerate(rows, 1):
        for j, v in enumerate(row, 1):
            if isinstance(v, float) and pd.isna(v): v = None
            c = ws.cell(r0 + i, j, v); c.border = BD
            if fmts and fmts[j - 1]: c.number_format = fmts[j - 1]
    if widths:
        for j, w in enumerate(widths, 1): ws.column_dimensions[get_column_letter(j)].width = w
    return r0 + len(rows)


def chart(ws, title, ytitle, cats, data, anchor, w=18, h=9, line=False, stacked=False, labels=True):
    ch = LineChart() if line else BarChart()
    if not line:
        ch.type = "col"; ch.gapWidth = 60
    if stacked:
        ch.grouping = "stacked"; ch.overlap = 100
    ch.title = title; ch.y_axis.title = ytitle; ch.width = w; ch.height = h; ch.legend.position = "b"
    for d in data: ch.add_data(d, titles_from_data=True)
    ch.set_categories(cats); ch.x_axis.delete = False; ch.y_axis.delete = False
    if labels:
        ch.dataLabels = DataLabelList(); ch.dataLabels.showVal = True
    if len(data) == 1: ch.legend = None
    ws.add_chart(ch, anchor)


# RESUMEN_MES
ws = wb.active; ws.title = "RESUMEN_MES"
ws["A1"] = "Vehículos que transmitieron viajes del subsidio por mes – DU 006 a DU 007 (03/06/2026 al 13/11/2026)"; ws["A1"].font = T
ws["A2"] = "Fuente: data oficial de viajes (lógica de V_SICM_KM_SERVICIO_RECALC sin el corte al 20/10). Vehículo = placa con al menos 1 viaje válido en el mes."
rows = [[NOM[r.MES], CICLO[r.MES], RANGO[r.MES], r.DIAS, r.VEHICULOS, r.VAR_VEH, r.VAR_PCT, round(r.VEH_DIA), r.VAR_DIA_PCT, r.VEH_MAX,
         r.EMPRESAS, r.VIAJES, round(r.VIA_DIA), r.KM, r.MONTO + r.MONTOA] for r in mes.itertuples()]
end = table(ws, 4, ["Mes", "Ciclo", "Rango de fechas", "Días con viajes", "Vehículos que transmitieron", "Variación vs mes anterior", "Variación %",
                    "Promedio vehículos por día", "Variación % promedio diario", "Máximo vehículos en un día", "Empresas", "Viajes",
                    "Promedio viajes por día", "Km aprobados", "Monto aprobado S/"], rows,
            [None, None, None, "0", "#,##0", "+#,##0;-#,##0", "+0.0%;-0.0%", "#,##0", "+0.0%;-0.0%", "#,##0", "0", "#,##0", "#,##0", "#,##0.00", "#,##0.00"],
            [11, 15, 36, 7, 14, 13, 11, 13, 13, 13, 10, 13, 13, 15, 16])
tot = end + 1
vals = {1: "Total rango", 5: int(mp.PLACA.nunique()), 11: int(mp.RUC.nunique()), 12: int(mes.VIAJES.sum()), 14: float(mes.KM.sum()), 15: float((mes.MONTO + mes.MONTOA).sum())}
for j in range(1, 16):
    c = ws.cell(tot, j, vals.get(j)); c.font = Font(bold=True); c.border = BD
    c.number_format = {5: "#,##0", 12: "#,##0", 14: "#,##0.00", 15: "#,##0.00"}.get(j, "General")
ws.cell(tot + 1, 1, "El total de vehículos y empresas es de placas/RUC distintos en todo el rango, no la suma de los meses.").font = NOTE
ws.cell(tot + 2, 1, "Junio, agosto y noviembre son meses incompletos: para comparar use el promedio de vehículos por día o la hoja POR_PERIODO.").font = NOTE
cats = Reference(ws, min_col=1, min_row=5, max_row=end)
chart(ws, "Vehículos que transmitieron por mes", "Vehículos", cats, [Reference(ws, min_col=5, min_row=4, max_row=end)], f"A{tot+4}")
chart(ws, "Promedio de vehículos por día", "Vehículos/día", cats, [Reference(ws, min_col=8, min_row=4, max_row=end)], f"H{tot+4}", line=True)
chart(ws, "Viajes por mes", "Viajes", cats, [Reference(ws, min_col=12, min_row=4, max_row=end)], f"A{tot+23}")
chart(ws, "Empresas con viajes por mes", "Empresas", cats, [Reference(ws, min_col=11, min_row=4, max_row=end)], f"H{tot+23}")
ws.freeze_panes = "B5"

# POR_PERIODO
ws = wb.create_sheet("POR_PERIODO"); ws["A1"] = "Vehículos que transmitieron por periodo del subsidio"; ws["A1"].font = T
ws["A2"] = "Todos los periodos tienen 30 días: es la comparación más pareja."
pn = {"1": "DU 006 – Periodo 1", "2": "DU 006 – Periodo 2", "3": "DU 007 – Periodo 1", "4": "DU 007 – Periodo 2", "5": "DU 007 – Periodo 3"}
per["VEH_DIA"] = [dia[(dia.FECHA >= a[:10]) & (dia.FECHA <= b[:10])].VEHICULOS.mean() for a, b in zip(per.DESDE, per.HASTA)]
per["VAR"] = per.VEHICULOS.diff(); per["VARP"] = per.VEHICULOS.pct_change()
rows = [[pn[r.PERIODO[0]], pd.Timestamp(r.DESDE).strftime("%d/%m/%Y"), pd.Timestamp(r.HASTA).strftime("%d/%m/%Y"), r.DIAS, r.VEHICULOS, r.VAR, r.VARP,
         round(r.VEH_DIA), r.EMPRESAS, r.VIAJES, r.KM, r.MONTO] for r in per.itertuples()]
end = table(ws, 4, ["Periodo", "Desde", "Hasta", "Días", "Vehículos que transmitieron", "Variación vs periodo anterior", "Variación %",
                    "Promedio vehículos por día", "Empresas", "Viajes", "Km aprobados", "Monto comercial S/"], rows,
            [None, None, None, "0", "#,##0", "+#,##0;-#,##0", "+0.0%;-0.0%", "#,##0", "0", "#,##0", "#,##0.00", "#,##0.00"],
            [22, 12, 12, 7, 14, 14, 11, 13, 10, 13, 15, 16])
cats = Reference(ws, min_col=1, min_row=5, max_row=end)
chart(ws, "Vehículos que transmitieron por periodo", "Vehículos", cats, [Reference(ws, min_col=5, min_row=4, max_row=end)], f"A{end+3}")
chart(ws, "Promedio de vehículos por día por periodo", "Vehículos/día", cats, [Reference(ws, min_col=8, min_row=4, max_row=end)], f"G{end+3}")

# ALTAS_BAJAS
ws = wb.create_sheet("ALTAS_BAJAS"); ws["A1"] = "Movimiento de vehículos mes a mes"; ws["A1"].font = T
end = table(ws, 3, ["Mes", "Vehículos del mes", "Siguen del mes anterior", "Entran (no estaban el mes anterior)", "De ellos: primera vez",
                    "De ellos: regresan", "Salen (estaban el mes anterior y ya no)"], mov, [None] + ["#,##0"] * 6, [11, 13, 14, 16, 13, 13, 18])
ws.cell(end + 2, 1, "Agosto tiene 17 días con viajes (del 02/08 al 15/08 no hubo subsidio) y noviembre 13: eso explica parte de las salidas y regresos.").font = NOTE
cats = Reference(ws, min_col=1, min_row=5, max_row=end)
chart(ws, "Vehículos que entran y salen por mes", "Vehículos", cats,
      [Reference(ws, min_col=4, min_row=3, max_row=end), Reference(ws, min_col=7, min_row=3, max_row=end)], f"A{end+4}", w=20)

# POR_CARROCERIA
ws = wb.create_sheet("POR_CARROCERIA"); ws["A1"] = "Vehículos que transmitieron por mes y carrocería"; ws["A1"].font = T
rows = [[NOM[r["MES"]]] + [int(r[c]) for c in carcols] + [int(sum(r[c] for c in carcols))] for _, r in car.iterrows()]
end = table(ws, 3, ["Mes"] + carcols + ["Total"], rows, [None] + ["#,##0"] * (len(carcols) + 1), [11] + [13] * (len(carcols) + 1))
ws.cell(end + 1, 1, "Se toma una carrocería por placa y mes.").font = NOTE
cats = Reference(ws, min_col=1, min_row=4, max_row=end)
chart(ws, "Vehículos por carrocería", "Vehículos", cats, [Reference(ws, min_col=j, min_row=3, max_row=end) for j in range(2, 2 + len(carcols))],
      f"A{end+3}", w=20, stacked=True, labels=False)

# POR_EMPRESA
ws = wb.create_sheet("POR_EMPRESA"); ws["A1"] = "Vehículos que transmitieron por empresa y mes"; ws["A1"].font = T
pv = me.pivot_table(index="RUC", columns="MES", values="VEHICULOS", aggfunc="sum", fill_value=0)
mcols = sorted(pv.columns); pv = pv[mcols]
pv = pv.loc[pv.max(1).sort_values(ascending=False).index]
vj = me.groupby("RUC").VIAJES.sum(); mo = me.groupby("RUC").MONTO.sum()
rows = [[ruc, RAZ.get(ruc, "")] + [int(r[m]) for m in mcols] + [int(r["2026-10"] - r["2026-07"]), int(vj[ruc]), float(mo[ruc])] for ruc, r in pv.iterrows()]
hdr = ["RUC", "Razón social"] + [NOM[m] for m in mcols] + ["Variación Jul→Oct (meses completos)", "Viajes total", "Monto comercial S/"]
end = table(ws, 3, hdr, rows, [None, None] + ["#,##0"] * len(mcols) + ["+#,##0;-#,##0;0", "#,##0", "#,##0.00"], [13, 48] + [10] * len(mcols) + [16, 13, 16])
ws.auto_filter.ref = f"A3:{get_column_letter(len(hdr))}{end}"; ws.freeze_panes = "C4"

# DIARIO
ws = wb.create_sheet("DIARIO"); ws["A1"] = "Vehículos que transmitieron por día"; ws["A1"].font = T
cyc = lambda f: "DU 006 P1" if f < "2026-07-03" else "DU 006 P2" if f < "2026-08-16" else "DU 007 P1" if f < "2026-09-15" else "DU 007 P2" if f < "2026-10-15" else "DU 007 P3"
rows = [[pd.Timestamp(r.FECHA).to_pydatetime(), cyc(r.FECHA), r.VEHICULOS, r.EMPRESAS, r.VIAJES, r.KM, r.MONTO] for r in dia.itertuples()]
end = table(ws, 3, ["Fecha", "Periodo", "Vehículos", "Empresas", "Viajes", "Km aprobados", "Monto comercial S/"], rows,
            ["dd/mm/yyyy", None, "#,##0", "0", "#,##0", "#,##0.00", "#,##0.00"], [12, 12, 11, 10, 11, 15, 16])
ch = LineChart(); ch.title = "Vehículos que transmitieron por día"; ch.y_axis.title = "Vehículos"; ch.width = 30; ch.height = 11
ch.add_data(Reference(ws, min_col=3, min_row=3, max_row=end), titles_from_data=True)
ch.set_categories(Reference(ws, min_col=1, min_row=4, max_row=end))
ch.x_axis.number_format = "dd/mm"; ch.x_axis.delete = False; ch.y_axis.delete = False; ch.legend = None
ws.add_chart(ch, "I3"); ws.freeze_panes = "A4"

# DETALLE_PLACA_MES
ws = wb.create_sheet("DETALLE_PLACA_MES")
mp["RAZON"] = mp.RUC.map(RAZ).fillna(""); mp = mp.sort_values(["PLACA", "MES"])
rows = [[r.PLACA, r.RUC, r.RAZON, NOM[r.MES], r.CAR, r.DIAS, r.VIAJES, r.KM, r.MONTO + r.MONTOA] for r in mp.itertuples()]
end = table(ws, 1, ["Placa", "RUC", "Razón social", "Mes", "Carrocería", "Días con viajes", "Viajes", "Km aprobados", "Monto aprobado S/"], rows,
            [None, None, None, None, None, "0", "#,##0", "#,##0.00", "#,##0.00"], [10, 13, 44, 10, 11, 9, 9, 13, 14])
ws.auto_filter.ref = f"A1:I{end}"; ws.freeze_panes = "A2"

# NOTAS
ws = wb.create_sheet("NOTAS"); ws.column_dimensions["A"].width = 125
notas = ["Fuentes y criterios",
         "• DU 006 Periodo 1 (03/06–02/07): tabla SICM_KM_SERVICIO_PRIMERO, igual que la rama 1 de la vista oficial.",
         "• Desde el 03/07: SICM_KM_SERVICIO_RECALC con los filtros de la vista oficial (ID_ESTADO = 2, al menos 1 trama, FLAG_PROGRAMADO = 1).",
         "• Se quitó el corte de la vista al 20/10/2026 y se tomó hasta el 13/11/2026 (fin del Periodo 3 del DU 007).",
         "• Vehículo que transmitió = placa con al menos un viaje válido en el mes, periodo o día.",
         "• DU 006 Periodo 2 terminó el 01/08; del 02/08 al 15/08 no hubo viajes de subsidio. Agosto tiene 17 días con viajes y noviembre 13.",
         "• Por eso se incluye el promedio de vehículos por día y la hoja POR_PERIODO (todos de 30 días), que son las comparaciones parejas.",
         "• Monto = comercial + adicional aprobado. No incluye reposiciones ni reconsideraciones cargadas en otras tablas.",
         "• Solo se consultó la base (SELECT); no se registró nada."]
for i, t in enumerate(notas, 1):
    ws.cell(i, 1, t).font = T if i == 1 else Font(size=11)
wb.save(OUT); print("OK", OUT)
