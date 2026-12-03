"""Excel mes a mes de transmisiones GPS (SICM_VEHICULO_TRANSMISIONES) desde el inicio del sistema."""
import os, re, sys, glob, calendar
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

B = os.path.dirname(os.path.abspath(__file__)); OUT = sys.argv[1]
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Set", "Oct", "Nov", "Dic"]
PLACA_OK = re.compile(r"^[A-Z0-9]{6}$")

dias, sets, setsok = [], {}, {}
for f in sorted(glob.glob(os.path.join(B, "gps_dias", "*.tsv"))):
    dia = os.path.basename(f)[:-4]
    if dia == "ANTES_2025": continue
    df = pd.read_csv(f, sep="\t", header=None, names=["PLACA", "N"], dtype={"PLACA": str}, keep_default_na=False)
    df["PLACA"] = df.PLACA.str.strip().str.upper().str.replace("-", "", regex=False)
    df = df.groupby("PLACA", as_index=False).N.sum()
    ok = df.PLACA.str.match(PLACA_OK)
    m = dia[:7]
    sets.setdefault(m, set()).update(df.PLACA); setsok.setdefault(m, set()).update(df.PLACA[ok])
    dias.append({"DIA": dia, "MES": m, "PLACAS": int(ok.sum()), "TRAMAS": int(df.N[ok].sum()), "TRAMAS_TODAS": int(df.N.sum()), "PLACAS_RARAS": int((~ok).sum())})
dd = pd.DataFrame(dias)
g = dd.groupby("MES").agg(DIAS=("DIA", "size"), TRAMAS=("TRAMAS", "sum"), TRAMAS_TODAS=("TRAMAS_TODAS", "sum"),
                          PROM=("PLACAS", "mean"), MAX=("PLACAS", "max"), MIN=("PLACAS", "min")).reset_index()
g["VEH"] = g.MES.map(lambda m: len(setsok[m])); g["RARAS"] = g.MES.map(lambda m: len(sets[m]) - len(setsok[m]))
g["TRAMAS_DIA"] = g.TRAMAS / g.DIAS; g["TRAMAS_VEH_DIA"] = g.TRAMAS / dd.groupby("MES").PLACAS.sum().values
g["DIAS_MES"] = g.MES.map(lambda m: calendar.monthrange(int(m[:4]), int(m[5:]))[1])
g["NOM"] = g.MES.map(lambda m: f"{MESES[int(m[5:]) - 1]}-{m[:4]}")
g["VAR"] = g.VEH.diff(); g["VARP"] = g.VEH.pct_change(); g["VARPD"] = g.PROM.pct_change()
# entradas / salidas
ms = list(g.MES); ent, sal, nue = [None], [None], [None]; vistos = set(setsok[ms[0]])
for i in range(1, len(ms)):
    a, b = setsok[ms[i - 1]], setsok[ms[i]]
    ent.append(len(b - a)); sal.append(len(a - b)); nue.append(len(b - vistos)); vistos |= b
g["ENT"], g["SAL"], g["NUE"] = ent, sal, nue
# comparacion con vehiculos con viajes de subsidio (Excel anterior)
sub = pd.read_csv(os.path.join(B, "mes.csv"), sep="\t")[["MES", "VEHICULOS"]].rename(columns={"VEHICULOS": "SUB"})
g = g.merge(sub, on="MES", how="left")
total_veh = len(set().union(*setsok.values()))
hoy_mes = max(ms)

wb = Workbook()
H = PatternFill("solid", fgColor="1F4E78"); HF = Font(bold=True, color="FFFFFF"); T = Font(bold=True, size=14, color="1F4E78")
NOTE = Font(italic=True, color="595959"); thin = Side(style="thin", color="BFBFBF"); BD = Border(left=thin, right=thin, top=thin, bottom=thin)
ws = wb.active; ws.title = "MES_A_MES"
ws["A1"] = f"Evolución de las transmisiones GPS por mes – desde el inicio del sistema ({g.NOM.iloc[0]}) hasta {dd.DIA.max()[8:10]}/{dd.DIA.max()[5:7]}/{dd.DIA.max()[:4]}"; ws["A1"].font = T
ws["A2"] = "Fuente: SICM_VEHICULO_TRANSMISIONES (todas las tramas recibidas). Vehículo = placa que envió al menos una trama en el mes."
hdr = ["Mes", "Días con tramas", "Días del mes", "Vehículos que transmitieron", "Variación vs mes anterior", "Variación %",
       "Promedio vehículos por día", "Variación % promedio diario", "Máximo vehículos en un día", "Mínimo vehículos en un día",
       "Tramas recibidas", "Promedio tramas por día", "Promedio tramas por vehículo y día",
       "Vehículos que entran", "De ellos: primera vez", "Vehículos que salen", "Vehículos con viajes de subsidio", "% con viajes de subsidio"]
fm = [None, "0", "0", "#,##0", "+#,##0;-#,##0", "+0.0%;-0.0%", "#,##0", "+0.0%;-0.0%", "#,##0", "#,##0", "#,##0", "#,##0", "#,##0",
      "#,##0", "#,##0", "#,##0", "#,##0", "0.0%"]
r0 = 4
for j, h in enumerate(hdr, 1):
    c = ws.cell(r0, j, h); c.fill = H; c.font = HF; c.border = BD; c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
ws.row_dimensions[r0].height = 45
for i, r in enumerate(g.itertuples(), 1):
    vals = [r.NOM, r.DIAS, r.DIAS_MES, r.VEH, r.VAR, r.VARP, round(r.PROM), r.VARPD, r.MAX, r.MIN, r.TRAMAS, round(r.TRAMAS_DIA), round(r.TRAMAS_VEH_DIA),
            r.ENT, r.NUE, r.SAL, None if pd.isna(r.SUB) else int(r.SUB), None if pd.isna(r.SUB) else r.SUB / r.VEH]
    for j, v in enumerate(vals, 1):
        if isinstance(v, float) and pd.isna(v): v = None
        c = ws.cell(r0 + i, j, v); c.border = BD
        if fm[j - 1]: c.number_format = fm[j - 1]
        if r.DIAS < r.DIAS_MES * 0.8: c.fill = PatternFill("solid", fgColor="FFF2CC")
end = r0 + len(g)
for j, w in enumerate([11, 9, 8, 13, 12, 10, 12, 12, 12, 12, 15, 13, 13, 11, 11, 11, 13, 11], 1): ws.column_dimensions[get_column_letter(j)].width = w
c = ws.cell(end + 1, 1, "Total"); c.font = Font(bold=True)
for j, v, f in [(2, int(g.DIAS.sum()), "0"), (4, total_veh, "#,##0"), (11, int(g.TRAMAS.sum()), "#,##0")]:
    c = ws.cell(end + 1, j, v); c.number_format = f; c.font = Font(bold=True)
notas = ["De enero 2025 a enero 2026 son pruebas o piloto (1 a 372 vehículos, con meses sin tramas: feb, mar, may, jun y nov de 2025). La operación masiva empieza en febrero 2026.",
         "Filas en amarillo: meses con menos del 80% de días con tramas (inicio del sistema o mes en curso); compare con el promedio de vehículos por día.",
         "El total de vehículos es de placas distintas en todo el rango, no la suma de los meses.",
         f"{hoy_mes[5:]}/{hoy_mes[:4]} llega hasta ayer; el día de hoy no se incluye porque sigue recibiendo tramas.",
         "Vehículos con viajes de subsidio: placas con al menos un viaje válido (Excel EVOLUCION_VEHICULOS_TRANSMITIERON_DU006_DU007).",
         f"Se excluyeron placas con formato no válido (no 6 caracteres alfanuméricos): {int(g.RARAS.sum())} registros placa-mes; sus tramas no se suman.",
         "Solo se consultó la base (SELECT, partición por partición); no se registró nada."]
for k, t in enumerate(notas): ws.cell(end + 3 + k, 1, t).font = NOTE
cats = Reference(ws, min_col=1, min_row=r0 + 1, max_row=end)
def chart(title, ytitle, cols, anchor, line=False, labels=True, w=24, h=10):
    ch = LineChart() if line else BarChart()
    if not line: ch.type = "col"; ch.gapWidth = 50
    ch.title = title; ch.y_axis.title = ytitle; ch.width = w; ch.height = h
    for col in cols: ch.add_data(Reference(ws, min_col=col, min_row=r0, max_row=end), titles_from_data=True)
    ch.set_categories(cats); ch.x_axis.delete = False; ch.y_axis.delete = False
    if labels: ch.dataLabels = DataLabelList(); ch.dataLabels.showVal = True
    if len(cols) == 1: ch.legend = None
    else: ch.legend.position = "b"
    ws.add_chart(ch, anchor)
a = end + 10
chart("Vehículos que transmitieron GPS por mes", "Vehículos", [4], f"A{a}")
chart("Promedio de vehículos que transmiten por día", "Vehículos/día", [7], f"J{a}", line=True)
chart("Tramas GPS recibidas por mes", "Tramas", [11], f"A{a+21}", labels=False)
chart("Vehículos que transmiten vs vehículos con viajes de subsidio", "Vehículos", [4, 17], f"J{a+21}", labels=False)
chart("Vehículos que entran y salen por mes", "Vehículos", [14, 16], f"A{a+42}", labels=False)
ws.freeze_panes = "B5"
wb.save(OUT); print("OK", OUT); print(g[["NOM", "DIAS", "VEH", "PROM", "MAX", "TRAMAS", "ENT", "SAL", "SUB", "RARAS"]].to_string())
