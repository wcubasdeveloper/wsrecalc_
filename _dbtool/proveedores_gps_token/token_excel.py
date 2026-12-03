"""Excel de proveedores GPS activos (GPS_EMP_TRANSPORTE_TOKEN, ID_ESTADO=1). No incluye el TOKEN."""
import os, sys, unicodedata
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

B = os.path.dirname(os.path.abspath(__file__)); OUT = sys.argv[1]
HOY = pd.Timestamp("2026-11-24")
t = pd.read_csv(os.path.join(B, "tokens.csv"), sep="\t", dtype=str, keep_default_na=False)
v = pd.read_csv(os.path.join(B, "ruc_viajes.csv"), sep="\t", dtype={"RUC": str})

def key(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()
    return " ".join(s.replace(".", " ").replace(",", " ").split())
MAPA = {  # clave normalizada -> proveedor unificado
    "ABEXA": "ABEXA", "ABEXA CLOUD": "ABEXA", "ABEXA CLOUD COMPANY SAC": "ABEXA",
    "CHALO": "CHALO MOBILITY", "CHALO MOBILITY": "CHALO MOBILITY",
    "TELEMATIX": "TELEMATIX", "TELEMATIX PERU SAC": "TELEMATIX",
    "TIDY": "TIDY COMPANY", "TIDY COMPANY SAC": "TIDY COMPANY",
    "MK CONSULTING": "MK CONSULTING", "MK CONSULTING IOT": "MK CONSULTING",
    "MS GLOBAL": "MS GLOBAL", "MSGLOBAL GPS EIRL": "MS GLOBAL",
    "SISTEMAS INTEGRALES Y DESARROLLO ELECTRONICO PARA TRANSPORTE S A C": "SISTEMAS INTEGRALES Y DESARROLLO ELECTRONICO PARA TRANSPORTE",
    "SISTEMAS INTEGRALES Y DESARROLLO ELECTRONICO PARA TRANSPORTE SAC": "SISTEMAS INTEGRALES Y DESARROLLO ELECTRONICO PARA TRANSPORTE",
    "SMART INDUSTRY SAC": "SMART INDUSTRY", "OP CAPITAL Y SOLUCIONES INTEGRALES SAC": "OP CAPITAL Y SOLUCIONES INTEGRALES",
    "TECNOLOGIA EN SEGURIDAD AUTOMOTRIZ": "TECNOLOGIA EN SEGURIDAD AUTOMOTRIZ",
    "NO PRECISA": "(NO PRECISA)", "": "(VACIO)",
}
t["PROVEEDOR"] = t.OPERADOR.map(lambda s: MAPA.get(key(s), key(s)))
t["FREG"] = pd.to_datetime(t.FECHA_REG); t["FVEN"] = pd.to_datetime(t.FECHA_VENCIMIENTO)
a = t[t.ID_ESTADO == "1"].copy()
a["DIAS_REST"] = (a.FVEN.dt.normalize() - HOY).dt.days
a["SITUACION"] = a.DIAS_REST.map(lambda d: "VENCIDO" if d < 0 else ("VENCE EN 30 DIAS O MENOS" if d <= 30 else "VIGENTE"))
a = a.merge(v.rename(columns={"VEHICULOS": "VEH_P3", "VIAJES": "VIA_P3", "ULTIMO_VIAJE": "ULT"}), on="RUC", how="left")
ntok = a.RUC.value_counts(); a["TOKENS_RUC"] = a.RUC.map(ntok)
nprov = a.groupby("RUC").PROVEEDOR.nunique(); a["PROV_RUC"] = a.RUC.map(nprov)

# proveedores
g = a.groupby("PROVEEDOR").agg(EMP=("RUC", "nunique"), TOK=("ID", "size"),
                               VIG=("SITUACION", lambda s: (s == "VIGENTE").sum()), POR=("SITUACION", lambda s: (s == "VENCE EN 30 DIAS O MENOS").sum()),
                               VEN=("SITUACION", lambda s: (s == "VENCIDO").sum()), FMIN=("FREG", "min"), FMAX=("FREG", "max"),
                               NOMBRES=("OPERADOR", lambda s: " | ".join(sorted(set(x.strip() for x in s))))).reset_index()
e1 = a.drop_duplicates(["PROVEEDOR", "RUC"])
act = e1[e1.VEH_P3.notna()].groupby("PROVEEDOR").agg(EMPV=("RUC", "nunique"), VEH=("VEH_P3", "sum")).reset_index()
excl = e1[(e1.PROV_RUC == 1) & e1.VEH_P3.notna()].groupby("PROVEEDOR").VEH_P3.sum().rename("VEHX").reset_index()
g = g.merge(act, on="PROVEEDOR", how="left").merge(excl, on="PROVEEDOR", how="left").fillna({"EMPV": 0, "VEH": 0, "VEHX": 0})
g = g.sort_values(["EMP", "VEH"], ascending=False).reset_index(drop=True)

wb = Workbook()
H = PatternFill("solid", fgColor="1F4E78"); HF = Font(bold=True, color="FFFFFF"); T = Font(bold=True, size=14, color="1F4E78")
NOTE = Font(italic=True, color="595959"); thin = Side(style="thin", color="BFBFBF"); BD = Border(left=thin, right=thin, top=thin, bottom=thin)
FILL = {"VENCIDO": PatternFill("solid", fgColor="F8CBAD"), "VENCE EN 30 DIAS O MENOS": PatternFill("solid", fgColor="FFF2CC")}
def table(ws, r0, hdr, rows, fm, wd, fillcol=None):
    for j, h in enumerate(hdr, 1):
        c = ws.cell(r0, j, h); c.fill = H; c.font = HF; c.border = BD; c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r0].height = 42
    for i, row in enumerate(rows, 1):
        for j, x in enumerate(row, 1):
            if isinstance(x, float) and pd.isna(x): x = None
            c = ws.cell(r0 + i, j, x); c.border = BD
            if fm[j - 1]: c.number_format = fm[j - 1]
            if fillcol is not None and row[fillcol] in FILL: c.fill = FILL[row[fillcol]]
    for j, w in enumerate(wd, 1): ws.column_dimensions[get_column_letter(j)].width = w
    ws.auto_filter.ref = f"A{r0}:{get_column_letter(len(hdr))}{r0 + len(rows)}"
    return r0 + len(rows)

ws = wb.active; ws.title = "PROVEEDORES"
ws["A1"] = f"Proveedores GPS activos – tokens con ID_ESTADO = 1 (al {HOY:%d/%m/%Y})"; ws["A1"].font = T
ws["A2"] = (f"{g.shape[0]} proveedores · {a.RUC.nunique()} empresas de transporte · {len(a)} tokens activos "
            f"({(a.SITUACION == 'VENCIDO').sum()} con fecha de vencimiento pasada).")
rows = [[i + 1, r.PROVEEDOR, r.EMP, r.TOK, r.VIG, r.POR, r.VEN, int(r.EMPV), int(r.VEH), int(r.VEHX), r.FMIN.to_pydatetime(), r.FMAX.to_pydatetime(), r.NOMBRES]
        for i, r in g.iterrows()]
end = table(ws, 4, ["N°", "Proveedor GPS (unificado)", "Empresas con token activo", "Tokens activos", "Vigentes", "Vencen en 30 días o menos", "Vencidos",
                    "Empresas con viajes en P3 DU 007", "Vehículos con viajes en P3 (empresas del proveedor)", "Vehículos de empresas con un solo proveedor",
                    "Primer token", "Último token", "Cómo está escrito en la tabla"], rows,
            ["0", None, "0", "0", "0", "0", "0", "0", "#,##0", "#,##0", "dd/mm/yyyy", "dd/mm/yyyy", None], [5, 40, 11, 9, 9, 11, 9, 12, 15, 15, 11, 11, 60])
c = ws.cell(end + 1, 2, "Total"); c.font = Font(bold=True)
for j, x in [(3, a.RUC.nunique()), (4, len(a)), (5, int((a.SITUACION == "VIGENTE").sum())), (6, int((a.SITUACION == "VENCE EN 30 DIAS O MENOS").sum())), (7, int((a.SITUACION == "VENCIDO").sum()))]:
    c = ws.cell(end + 1, j, int(x)); c.font = Font(bold=True)
ws.cell(end + 2, 2, "El total de empresas es de RUC distintos: una empresa con dos proveedores cuenta en ambos.").font = NOTE
ws.freeze_panes = "C5"
ch = BarChart(); ch.type = "bar"; ch.title = "Empresas de transporte con token activo por proveedor GPS"; ch.legend = None
ch.add_data(Reference(ws, min_col=3, min_row=4, max_row=end), titles_from_data=True); ch.set_categories(Reference(ws, min_col=2, min_row=5, max_row=end))
ch.y_axis.delete = False; ch.x_axis.delete = False; ch.x_axis.scaling.orientation = "maxMin"; ch.width = 22; ch.height = max(10, len(g) * 0.55)
ws.add_chart(ch, f"O4")

ws = wb.create_sheet("EMPRESAS_TOKEN"); ws["A1"] = "Empresas de transporte con token activo"; ws["A1"].font = T
a = a.sort_values(["PROVEEDOR", "EMPRESA"])
rows = [[r.PROVEEDOR, r.OPERADOR, r.RUC, r.EMPRESA, r.ID, r.FREG.to_pydatetime(), r.FVEN.to_pydatetime(), int(r.DIAS_VIGENCIA), int(r.DIAS_REST), r.SITUACION,
         int(r.TOKENS_RUC), None if pd.isna(r.VEH_P3) else int(r.VEH_P3), None if pd.isna(r.VIA_P3) else int(r.VIA_P3)] for r in a.itertuples()]
table(ws, 3, ["Proveedor GPS (unificado)", "Operador como está en la tabla", "RUC", "Empresa de transporte", "ID token", "Fecha registro", "Fecha vencimiento",
              "Días de vigencia", "Días restantes", "Situación", "Tokens activos de la empresa", "Vehículos con viajes P3", "Viajes P3"], rows,
      [None, None, None, None, "0", "dd/mm/yyyy", "dd/mm/yyyy", "0", "0", None, "0", "#,##0", "#,##0"], [34, 34, 13, 50, 8, 11, 11, 9, 9, 22, 10, 11, 11], fillcol=9)
ws.freeze_panes = "E4"

ws = wb.create_sheet("EMPRESAS_VARIOS_TOKENS"); ws["A1"] = "Empresas con más de un token activo"; ws["A1"].font = T
m = a[a.TOKENS_RUC > 1]
mm = m.groupby(["RUC", "EMPRESA"]).agg(N=("ID", "size"), NP=("PROVEEDOR", "nunique"), P=("PROVEEDOR", lambda s: " | ".join(sorted(set(s)))),
                                        IDS=("ID", lambda s: ", ".join(sorted(s, key=int))), V=("VEH_P3", "first")).reset_index().sort_values(["NP", "N"], ascending=False)
rows = [[r.RUC, r.EMPRESA, r.N, r.NP, "Distintos proveedores" if r.NP > 1 else "Mismo proveedor (token repetido)", r.P, r.IDS, None if pd.isna(r.V) else int(r.V)] for r in mm.itertuples()]
table(ws, 3, ["RUC", "Empresa", "Tokens activos", "Proveedores distintos", "Tipo", "Proveedores", "IDs de token", "Vehículos con viajes P3"], rows,
      [None, None, "0", "0", None, None, None, "#,##0"], [13, 50, 9, 11, 30, 50, 22, 11])

ws = wb.create_sheet("NOTAS"); ws.column_dimensions["A"].width = 130
notas = ["Notas",
         "• Fuente: GPS_EMP_TRANSPORTE_TOKEN con ID_ESTADO = 1. No se incluye la columna TOKEN porque es una credencial de acceso.",
         "• OPERADOR_TECNOLOGICO es texto libre: se unificaron variantes del mismo proveedor (mayúsculas, tildes, razón social). La columna original se conserva.",
         "• Situación según FECHA_VENCIMIENTO frente a la fecha del reporte. Hay tokens con ID_ESTADO = 1 pero vencidos (en rojo).",
         "• Vehículos/viajes P3: viajes válidos del subsidio del 15/10 al 13/11/2026 por RUC. Si una empresa tiene dos proveedores, sus vehículos se cuentan en ambos;",
         "  la columna 'Vehículos de empresas con un solo proveedor' evita esa doble cuenta.",
         "• Solo se consultó la base (SELECT); no se registró nada."]
for i, x in enumerate(notas, 1): ws.cell(i, 1, x).font = T if i == 1 else Font(size=11)
wb.save(OUT)
print("OK", OUT)
print(g[["PROVEEDOR", "EMP", "TOK", "VIG", "POR", "VEN", "EMPV", "VEH", "VEHX"]].to_string())
print("varios tokens", len(mm), "distintos proveedores", (mm.NP > 1).sum())
print("empresas activas P3 sin token activo:", len(set(v.RUC) - set(a.RUC)))
