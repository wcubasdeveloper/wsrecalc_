"""Clasifica viajes aerodirecto contra la ruta 1219-SX, cruza con lo pagado y genera Excel + resumen.md (sin escribir en BD)."""
import json, os
import numpy as np, pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

B = os.path.dirname(os.path.abspath(__file__))
OUTDIR = r"D:\ANALISIS_TRAMA_AERODIRECTO"
XLSX = os.path.join(OUTDIR, "VIAJES_VALIDOS_AERODIRECTO_VARGASANT_DU007_P1_P2.xlsx")
MD = os.path.join(OUTDIR, "resumen.md")
FICHA = {"IDA": 16.81, "VUELTA": 15.83}          # TR_EMPRESA_RUTA 1219-SX (ID_EMPRESA_RUTA 939)
TARIFA = {"OMNIBUS": 0.50, "MINIBUS": 0.40, "MICROBUS": 0.30}
st = json.load(open(os.path.join(B, "stats.json"), encoding="utf-8"))

def hav(lat1, lon1, lat2, lon2):
    r = np.pi / 180
    a = np.sin((lat2 - lat1) * r / 2) ** 2 + np.cos(lat1 * r) * np.cos(lat2 * r) * np.sin((lon2 - lon1) * r / 2) ** 2
    return 6371.0088 * 2 * np.arcsin(np.sqrt(a))

TERM = {"AEROPUERTO": (-12.0335, -77.1140), "SUR": (-12.0730, -77.0520), "QUILCA": (-12.0385, -77.0990)}
# Sur: zona de 1,5 km alrededor de los extremos de la 1219-SX (y del paradero del aeropuerto). Quilca: 600 m (sus terminales distan ~2 km).
ZONAS = {"SUR": {"AEROPUERTO": [(-12.0335, -77.1140), (-12.0415, -77.1052), (-12.0416, -77.1107)], "SUR": [(-12.0721, -77.0514)]},
         "QUILCA": {"AEROPUERTO": [(-12.0335, -77.1140)], "QUILCA": [(-12.0385, -77.0990)]}}
RADIO = {"SUR": 1.5, "QUILCA": 0.6}
def terminal(lat, lon, srv):
    out = np.full(len(lat), "", dtype=object)
    for n, pts in ZONAS[srv].items():
        for la, lo in pts: out[(out == "") & (hav(lat, lon, la, lo) <= RADIO[srv])] = n
    return out

v = pd.read_pickle(os.path.join(B, "viajes.pkl")).sort_values(["PLACA", "T_INI"]).reset_index(drop=True)
v["TERM_INI"] = ""; v["TERM_FIN"] = ""
for srv in ("SUR", "QUILCA"):
    m = v.SERVICIO == srv
    v.loc[m, "TERM_INI"] = terminal(v.loc[m, "LAT_INI"].to_numpy(), v.loc[m, "LON_INI"].to_numpy(), srv)
    v.loc[m, "TERM_FIN"] = terminal(v.loc[m, "LAT_FIN"].to_numpy(), v.loc[m, "LON_FIN"].to_numpy(), srv)
v["PERIODO"] = np.where((v.FECHA >= "2026-08-16") & (v.FECHA <= "2026-09-14"), "P1",
                np.where((v.FECHA >= "2026-09-15") & (v.FECHA <= "2026-10-14"), "P2", "FUERA"))
# sentido de la 1219-SX: IDA = Sur -> aeropuerto, VUELTA = aeropuerto -> Sur. Si no se reconoce el terminal, por la posicion final.
d_fin_sur = hav(v.LAT_FIN, v.LON_FIN, *TERM["SUR"]); d_ini_sur = hav(v.LAT_INI, v.LON_INI, *TERM["SUR"])
v["SENTIDO_SX"] = np.where(d_fin_sur < d_ini_sur, "VUELTA", "IDA")
v["FICHA_SX"] = v.SENTIDO_SX.map(FICHA)
prev_fin = v.groupby("PLACA").T_FIN.shift(); next_ini = v.groupby("PLACA").T_INI.shift(-1)
v["SOLAPE"] = (v.T_INI < prev_fin) | (v.T_FIN > next_ini)

LIM = {"SUR": dict(km=(12, 25), dur=(20, 150), dest="SUR"), "QUILCA": dict(km=(2.5, 8), dur=(5, 60), dest="QUILCA")}
def motivos(r):
    m, L = [], LIM[r.SERVICIO]
    if r.PERIODO == "FUERA": m.append("Fuera de los periodos 1 y 2 del DU 007")
    if {r.TERM_INI, r.TERM_FIN} != {"AEROPUERTO", L["dest"]}:
        m.append(f"No une el aeropuerto con el terminal {L['dest'].lower()} (viaje incompleto o de posicionamiento)")
    if not (L["km"][0] <= r.KM_SX <= L["km"][1]): m.append(f"Km fuera de lo esperado ({L['km'][0]} a {L['km'][1]} km)")
    if not (L["dur"][0] <= r.DUR_MIN <= L["dur"][1]): m.append(f"Duracion fuera de lo esperado ({L['dur'][0]} a {L['dur'][1]} min)")
    if r.PCT_SX < 0.8: m.append("Menos del 80% de las tramas dentro del corredor de la ruta 1219-SX")
    if r.GAP_MAX > 15: m.append("Pausa de transmision mayor a 15 min")
    if r.SALTOS > 0: m.append("Salto de posicion mayor a 1 km")
    if r.VEL_MAX > 100: m.append("Velocidad mayor a 100 km/h")
    if r.SOLAPE: m.append("Se superpone con otro viaje del mismo vehiculo")
    return "; ".join(m)
v["MOTIVO"] = v.apply(motivos, axis=1); v["VALIDO"] = v.MOTIVO.eq("")

# --- lo ya pagado (SICM, viajes de la misma placa que se cruzan en el tiempo)
o = pd.read_csv(os.path.join(B, "oficial.csv"))
o.columns = ["ID_SERVICIO", "PLACA", "FECHA", "HI", "HF", "SENTIDO", "ID_ESTADO", "PROG", "KM", "KM_APROB", "MONTO", "TRAMAS", "PCT_RUTA", "RESULTADO", "CARROCERIA"]
o["HI"] = pd.to_datetime(o.HI); o["HF"] = pd.to_datetime(o.HF); o["FECHA"] = pd.to_datetime(o.FECHA)
o["PAGADO"] = (o.ID_ESTADO == 2) & (o.PROG == 1)
o["PERIODO"] = np.where(o.FECHA <= "2026-09-14", "P1", "P2")
carr = o.groupby("PLACA").CARROCERIA.agg(lambda s: s.dropna().mode().iat[0] if s.notna().any() else None).to_dict()
v["CARROCERIA"] = v.PLACA.map(carr); v["TARIFA"] = v.CARROCERIA.map(TARIFA)
# cada viaje SICM se asigna a UN solo viaje del CSV: el de mayor superposicion en el tiempo (evita restar dos veces lo pagado)
og = {p: g for p, g in o.groupby("PLACA")}; mejor = {}
for idx, r in zip(v.index, v.itertuples()):
    g = og.get(r.PLACA)
    if g is None: continue
    x = g[(g.HI < r.T_FIN) & (g.HF > r.T_INI)]
    for sid, hi, hf in zip(x.ID_SERVICIO, x.HI, x.HF):
        ov = (min(hf, r.T_FIN) - max(hi, r.T_INI)).total_seconds()
        if sid not in mejor or ov > mejor[sid][1]: mejor[sid] = (idx, ov)
asig = {}
for sid, (idx, _) in mejor.items(): asig.setdefault(idx, []).append(sid)
oi = o.set_index("ID_SERVICIO"); usados = set(mejor)
ids, kmp, mp, nof = [], [], [], []
for idx in v.index:
    s = asig.get(idx, []); x = oi.loc[s] if s else oi.iloc[0:0]; xp = x[x.PAGADO]
    ids.append(", ".join(str(i) for i in s)); nof.append(len(s)); kmp.append(float(xp.KM_APROB.sum())); mp.append(float(xp.MONTO.sum()))
v["OFICIAL_IDS"] = ids; v["OFICIAL_N"] = nof; v["KM_PAGADO"] = kmp; v["MONTO_PAGADO"] = mp
v["KM_VALIDO"] = np.where(v.VALIDO, np.minimum(v.KM_SX, v.FICHA_SX + 2), 0).round(3)
v["TOPE"] = np.where(v.VALIDO & (v.KM_SX > v.FICHA_SX + 2), "Si", "")
v["KM_ADICIONAL"] = np.maximum(0, v.KM_VALIDO - v.KM_PAGADO).round(3)
v["MONTO_ADICIONAL"] = (v.KM_ADICIONAL * v.TARIFA).round(2)
o["CRUZA_CSV"] = o.ID_SERVICIO.isin(usados)

vp = v[v.PERIODO != "FUERA"]
def resum(df, by):
    d = df.assign(KM_PAG_V=np.where(df.VALIDO, df.KM_PAGADO, 0), MON_PAG_V=np.where(df.VALIDO, df.MONTO_PAGADO, 0),
                  MONTO_VALIDO=(df.KM_VALIDO * df.TARIFA))
    return d.groupby(by).agg(VIAJES_CSV=("KM", "size"), VALIDOS=("VALIDO", "sum"), KM_VALIDO=("KM_VALIDO", "sum"), MONTO_VALIDO=("MONTO_VALIDO", "sum"),
                             KM_PAGADO=("KM_PAG_V", "sum"), MONTO_PAGADO=("MON_PAG_V", "sum"),
                             KM_ADICIONAL=("KM_ADICIONAL", "sum"), MONTO_ADICIONAL=("MONTO_ADICIONAL", "sum")).round(2).reset_index()
r_per = resum(vp, ["PERIODO", "SERVICIO"]); r_placa = resum(vp[vp.SERVICIO == "SUR"], ["PERIODO", "PLACA"])
r_placa_q = resum(vp[vp.SERVICIO == "QUILCA"], ["PERIODO", "PLACA"])
of_tot = o[o.PAGADO].groupby("PERIODO").agg(VIAJES=("KM", "size"), KM_PAGADO=("KM_APROB", "sum"), MONTO=("MONTO", "sum"),
                                            SIN_CSV=("CRUZA_CSV", lambda s: int((~s).sum()))).round(2)
mot = {s: vp[(~vp.VALIDO) & (vp.SERVICIO == s)].MOTIVO.str.split("; ").explode().value_counts() for s in ("SUR", "QUILCA")}
fuera = v[v.PERIODO == "FUERA"]; med = vp.groupby("SERVICIO").KM_SX.median()
print(r_per.to_string()); print(of_tot.to_string()); [print(s, m.to_string()) for s, m in mot.items()]; print("fuera", len(fuera), "carr", carr)

# ================= EXCEL =================
HDR = Font(bold=True, color="FFFFFF", size=9); FILL = PatternFill("solid", fgColor="1F3864")
T = Font(bold=True, size=13, color="1F3864"); S = Font(size=9, italic=True, color="5A5A5A"); BOLD = Font(bold=True, size=9)
def cabecera(ws, row):
    for c in ws[row]: c.font = HDR; c.fill = FILL; c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[row].height = 42
def hoja(wb, nom, df, anchos=None):
    ws = wb.create_sheet(nom); ws.append(list(df.columns)); cabecera(ws, 1)
    for row in df.itertuples(index=False):
        ws.append([x.to_pydatetime() if isinstance(x, pd.Timestamp) else (None if isinstance(x, float) and np.isnan(x) else x) for x in row])
    for i, h in enumerate(df.columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = (anchos or {}).get(h, max(10, min(26, len(str(h)) + 2)))
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if hasattr(c.value, "hour"): c.number_format = "yyyy-mm-dd hh:mm:ss"
            elif hasattr(c.value, "year"): c.number_format = "yyyy-mm-dd"
            elif isinstance(c.value, float): c.number_format = "#,##0.00"
    ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
    return ws
COLS = {"PERIODO": "Periodo", "SERVICIO": "Servicio", "PLACA": "Placa", "CARROCERIA": "Carroceria", "TARIFA": "Tarifa S/ km", "FECHA": "Fecha",
        "INI_VIAJE": "Inicio viaje (CSV)", "T_INI": "Primera trama", "T_FIN": "Ultima trama", "DUR_MIN": "Duracion (min)",
        "TERM_INI": "Terminal origen", "TERM_FIN": "Terminal destino", "SENTIDO_SX": "Sentido 1219-SX", "FICHA_SX": "Ficha 1219-SX (km)", "TRAMAS": "Tramas",
        "KM": "Km recorrido GPS", "KM_SX": "Km en corredor 1219-SX", "PCT_SX": "% tramas en corredor 1219-SX", "PCT_TRAZO_SX": "% tramas sobre el trazo 1219-SX",
        "KM_VALIDO": "Km valido (tope ficha+2)", "TOPE": "Recortado por tope", "GAP_MAX": "Pausa max. (min)", "VEL_MAX": "Vel. max.",
        "OFICIAL_N": "Viajes SICM a la misma hora", "OFICIAL_IDS": "ID_SERVICIO SICM", "KM_PAGADO": "Km ya pagado (ruta 1219)", "MONTO_PAGADO": "Monto ya pagado S/",
        "KM_ADICIONAL": "Km adicional", "MONTO_ADICIONAL": "Monto adicional S/", "CONDUCTOR": "DNI conductor", "ARCHIVO": "Archivo", "MOTIVO": "Motivo de no validez"}
def tabla(df, motivo=False):
    d = df[[c for c in COLS if c != "MOTIVO" or motivo]].copy()
    d["FECHA"] = d.FECHA.dt.date
    for c in ("DUR_MIN", "GAP_MAX"): d[c] = d[c].round(1)
    for c in ("KM", "KM_SX"): d[c] = d[c].round(3)
    for c in ("PCT_SX", "PCT_TRAZO_SX"): d[c] = (d[c] * 100).round(1)
    if motivo: d = d.drop(columns=["KM_VALIDO", "TOPE", "KM_ADICIONAL", "MONTO_ADICIONAL"])
    return d.rename(columns=COLS)
W = {"ID_SERVICIO SICM": 30, "Archivo": 30, "Inicio viaje (CSV)": 19, "Primera trama": 19, "Ultima trama": 19, "Motivo de no validez": 75}

wb = Workbook(); ws = wb.active; ws.title = "RESUMEN"
for t, f in [("VIAJES AERODIRECTO - VARGASANT S.A.C. - RUTA 1219-SX - DU 007 PERIODOS 1 Y 2", T),
             ("Periodo 1: 16/08/2026 al 14/09/2026. Periodo 2: 15/09/2026 al 14/10/2026.", S),
             ("Km calculados sobre la ruta 1219-SX (aerodirecto, ID_EMPRESA_RUTA 939, ficha 16,81 km ida / 15,83 km vuelta), aunque los vehiculos no esten amarrados a ella en SICM.", S),
             ("Analisis de las tramas entregadas por la empresa. No se registro nada en la base de datos.", S),
             ("Placas evaluadas (14): CWX625, CWZ090, CXA208, CXH243, CWZ092, CXC048, CWY069, CXG147, CXG607, CTX485, CTX307, CVH546, CVH019, CWZ123.", S), ("", None)]:
    ws.append([t]); ws.cell(ws.max_row, 1).font = f or Font()
ws.append(["Resultado por periodo y servicio"]); ws.cell(ws.max_row, 1).font = Font(bold=True)
ws.append(["Periodo", "Servicio", "Viajes en CSV", "Viajes validos", "Km validos (1219-SX)", "Monto valido S/", "Km ya pagado en esos viajes (1219)",
           "Monto ya pagado S/", "Km adicional", "Monto adicional S/"]); cabecera(ws, ws.max_row); h1 = ws.max_row
for r in r_per.itertuples(index=False): ws.append(list(r))
for srv in ("SUR", "QUILCA"):
    tt = r_per[r_per.SERVICIO == srv].drop(columns=["PERIODO", "SERVICIO"]).sum()
    ws.append([f"TOTAL {srv}", ""] + [round(float(x), 2) for x in tt])
    for c in ws[ws.max_row]: c.font = BOLD
for row in ws.iter_rows(min_row=h1 + 1, max_row=ws.max_row):
    for c in row[4:]: c.number_format = "#,##0.00"
ws.append([]); ws.append(["Lo que SICM ya pago a estas 14 placas (viajes validos y programados, calculados como ruta 1219)"]); ws.cell(ws.max_row, 1).font = Font(bold=True)
ws.append(["Periodo", "Viajes pagados", "Km pagado", "Monto S/", "Pagados sin viaje del CSV a la misma hora"]); cabecera(ws, ws.max_row)
for per, r in of_tot.iterrows(): ws.append([per, int(r.VIAJES), float(r.KM_PAGADO), float(r.MONTO), int(r.SIN_CSV)])
ws.append([])
for t in ["CRITERIOS DE VIAJE VALIDO (todos deben cumplirse):",
          "1. Placa de la lista y viaje iniciado dentro del periodo 1 o 2 del DU 007.",
          "2. Viaje completo: une el aeropuerto con el terminal del servicio (Sur: 1,5 km de los extremos de la 1219-SX; Quilca: 600 m).",
          "3. Km esperado: Sur 12 a 25 km, Quilca 2,5 a 8 km. Duracion: Sur 20 a 150 min, Quilca 5 a 60 min.",
          "4. Al menos 80% de las tramas dentro del corredor de la ruta 1219-SX (1 km del trazo o 500 m del desvio autorizado vigente).",
          "5. Transmision continua: sin pausas mayores a 15 min ni saltos de posicion mayores a 1 km; velocidad maxima 100 km/h.",
          "6. No se superpone con otro viaje del mismo vehiculo. Las tramas repetidas en dos archivos se cuentan una sola vez.",
          "",
          "CALCULO DEL KM:",
          "- Km valido = km recorrido dentro del corredor de la 1219-SX (mismo criterio del motor: no cuentan saltos > 1 km), con tope de ficha + 2 km segun sentido.",
          "- Km adicional = km valido - km ya pagado por SICM en los viajes de la misma placa que se cruzan en el tiempo (pagados como ruta 1219).",
          "- El monto usa la tarifa de la carroceria registrada en SICM; es referencial.",
          "",
          "OBSERVACIONES:",
          "- La ruta 1219-SX corresponde al aerodirecto Sur (aeropuerto - terminal Sur). Las 14 placas no estan amarradas a ella en SICM.",
          "- El aerodirecto Quilca no tiene ruta propia en la base. Queda dentro del corredor de 1 km de la 1219-SX, pero solo recorre un tramo corto",
          "  y va por fuera del trazo en parte del recorrido. Se presenta aparte (hoja QUILCA) para que el area decida si se reconoce.",
          "- El RUC de los archivos (20614562871) no corresponde a VARGASANT S.A.C. (20606259540), titular de la ruta 1219 y 1219-SX."]:
    ws.append([t]); ws.cell(ws.max_row, 1).font = Font(bold=t.endswith(":"), size=9)
ws.column_dimensions["A"].width = 13; ws.column_dimensions["B"].width = 11
for i in range(3, 11): ws.column_dimensions[get_column_letter(i)].width = 16
RP = {"PERIODO": "Periodo", "PLACA": "Placa", "VIAJES_CSV": "Viajes en CSV", "VALIDOS": "Viajes validos", "KM_VALIDO": "Km validos (1219-SX)",
      "MONTO_VALIDO": "Monto valido S/", "KM_PAGADO": "Km ya pagado (1219)", "MONTO_PAGADO": "Monto ya pagado S/", "KM_ADICIONAL": "Km adicional", "MONTO_ADICIONAL": "Monto adicional S/"}
hoja(wb, "SUR_POR_PLACA", r_placa.rename(columns=RP))
hoja(wb, "SUR_VIAJES_VALIDOS", tabla(vp[(vp.SERVICIO == "SUR") & vp.VALIDO]), W)
hoja(wb, "QUILCA_POR_PLACA", r_placa_q.rename(columns=RP))
hoja(wb, "QUILCA_VIAJES_VALIDOS", tabla(vp[(vp.SERVICIO == "QUILCA") & vp.VALIDO]), W)
hoja(wb, "VIAJES_NO_VALIDOS", tabla(v[~v.VALIDO], motivo=True), W)
ofx = o[o.PAGADO & ~o.CRUZA_CSV][["ID_SERVICIO", "PLACA", "FECHA", "HI", "HF", "SENTIDO", "KM", "KM_APROB", "MONTO", "PCT_RUTA"]]
hoja(wb, "SICM_PAGADOS_SIN_CSV", ofx.rename(columns={"HI": "Hora inicio", "HF": "Hora fin", "KM": "Km calculado", "KM_APROB": "Km pagado", "MONTO": "Monto S/", "PCT_RUTA": "% en ruta 1219"}),
     {"Hora inicio": 19, "Hora fin": 19})
wb.save(XLSX); print("OK", XLSX)

# ================= resumen.md =================
def f2(x): return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
def f0(x): return f"{int(x):,}".replace(",", ".")
md = ["# Aerodirecto VARGASANT – km sobre la ruta 1219-SX (DU 007, periodos 1 y 2)", "",
      "Análisis de las tramas entregadas por la empresa (`Tramas Aerodirecto`). **No se registró nada en la base de datos**: solo se consultó (SELECT) la ruta 1219-SX y lo ya pagado en SICM.", "",
      "## Archivos recibidos", "",
      f"- {f0(st['filas_csv'])} tramas en 4 archivos (Sur y Quilca; agosto-setiembre y setiembre-octubre). Las 14 placas de la lista, código de ruta 1219.",
      f"- {f0(st['duplicadas_placa_hora'])} tramas repetidas entre archivos (misma placa y hora): se contaron una sola vez.",
      f"- {f0(len(v))} viajes armados por `FECHORA_INI_VIAJE`; {f0(len(fuera))} empiezan fuera de los periodos (14-15/08 o 15/10) y no se evalúan.",
      "- **El RUC de los archivos es 20614562871, no el de VARGASANT S.A.C. (20606259540)**, titular de las rutas 1219 y 1219-SX.", "",
      "## Ruta usada: 1219-SX", "",
      "- En la base existe la ruta **1219-SX** de VARGASANT (ID_EMPRESA_RUTA 939, vigente): ficha 16,81 km ida / 15,83 km vuelta, del terminal Sur a la zona del aeropuerto, con un desvío autorizado vigente.",
      "- Las 14 placas **no están amarradas** a la 1219-SX en SICM: sus viajes se calcularon y pagaron como ruta 1219 (33,22 km), donde el aerodirecto solo coincide en parte. Por eso SICM les pagó en promedio 8,6 km por viaje en P1 y 6 km en P2.",
      f"- **Sur**: el 94 % de las tramas va sobre el trazo de la 1219-SX. Mediana {f2(med.get('SUR', 0))} km por viaje.",
      f"- **Quilca**: no tiene ruta propia. Cae dentro del corredor de 1 km de la 1219-SX, pero recorre solo un tramo corto (mediana {f2(med.get('QUILCA', 0))} km) y en parte va fuera del trazo. Se presenta aparte.", "",
      "## Criterios de viaje válido", "",
      "1. Placa de la lista y viaje iniciado en el periodo 1 (16/08–14/09) o 2 (15/09–14/10).",
      "2. Viaje completo: une el aeropuerto con el terminal del servicio (Sur: 1,5 km de los extremos de la 1219-SX; Quilca: 600 m).",
      "3. Km esperado: Sur 12–25 km, Quilca 2,5–8 km. Duración: Sur 20–150 min, Quilca 5–60 min.",
      "4. Al menos 80 % de las tramas dentro del corredor de la 1219-SX (1 km del trazo o 500 m del desvío).",
      "5. Transmisión continua: sin pausas > 15 min ni saltos > 1 km; velocidad ≤ 100 km/h.",
      "6. Sin superposición con otro viaje del mismo vehículo.", "",
      "**Km válido** = km dentro del corredor de la 1219-SX, con tope de ficha + 2 km según sentido. **Km adicional** = km válido − km ya pagado por SICM en los viajes de la misma placa y hora.", "",
      "## Resultado", "",
      "| Periodo | Servicio | Viajes CSV | Válidos | Km válidos (1219-SX) | Monto válido S/ | Km ya pagado | Monto pagado S/ | Km adicional | Monto adicional S/ |",
      "|---|---|---|---|---|---|---|---|---|---|"]
for r in r_per.itertuples(index=False):
    md.append(f"| {r.PERIODO} | {r.SERVICIO} | {f0(r.VIAJES_CSV)} | {f0(r.VALIDOS)} | {f2(r.KM_VALIDO)} | {f2(r.MONTO_VALIDO)} | {f2(r.KM_PAGADO)} | {f2(r.MONTO_PAGADO)} | {f2(r.KM_ADICIONAL)} | {f2(r.MONTO_ADICIONAL)} |")
for srv in ("SUR", "QUILCA"):
    tt = r_per[r_per.SERVICIO == srv].drop(columns=["PERIODO", "SERVICIO"]).sum()
    md.append(f"| **Total {srv}** | | **{f0(tt.VIAJES_CSV)}** | **{f0(tt.VALIDOS)}** | **{f2(tt.KM_VALIDO)}** | **{f2(tt.MONTO_VALIDO)}** | **{f2(tt.KM_PAGADO)}** | **{f2(tt.MONTO_PAGADO)}** | **{f2(tt.KM_ADICIONAL)}** | **{f2(tt.MONTO_ADICIONAL)}** |")
md += ["", "El monto es referencial (tarifa de la carrocería registrada en SICM).", "",
       "## Lo ya pagado por SICM a estas placas (como ruta 1219)", "", "| Periodo | Viajes pagados | Km pagado | Monto S/ | Pagados sin viaje del CSV a la misma hora |", "|---|---|---|---|---|"]
for per, r in of_tot.iterrows(): md.append(f"| {per} | {f0(r.VIAJES)} | {f2(r.KM_PAGADO)} | {f2(r.MONTO)} | {f0(r.SIN_CSV)} |")
for srv, m in mot.items():
    md += ["", f"## Motivos de los viajes {srv} no válidos (dentro de los periodos)", "", "| Motivo | Viajes |", "|---|---|"]
    for k, n in m.items(): md.append(f"| {k} | {f0(n)} |")
md += ["", "Un viaje puede tener más de un motivo.", "", "## Archivo generado", "",
       f"`{os.path.basename(XLSX)}`: RESUMEN, SUR_POR_PLACA, SUR_VIAJES_VALIDOS, QUILCA_POR_PLACA, QUILCA_VIAJES_VALIDOS, VIAJES_NO_VALIDOS (con motivo) y SICM_PAGADOS_SIN_CSV.", ""]
open(MD, "w", encoding="utf-8").write("\n".join(md)); print("OK", MD)
