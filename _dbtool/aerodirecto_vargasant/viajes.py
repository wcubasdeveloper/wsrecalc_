"""Arma los viajes de los CSV de aerodirecto (solo lectura, sin BD). Salida: viajes.parquet/csv."""
import glob, os
import numpy as np, pandas as pd

B = os.path.dirname(os.path.abspath(__file__))
SRC = r"D:\ANALISIS_TRAMA_AERODIRECTO\Tramas Aerodirecto"
PLACAS = {"CWX625","CWZ090","CXA208","CXH243","CWZ092","CXC048","CWY069","CXG147","CXG607","CTX485","CTX307","CVH546","CVH019","CWZ123"}
RUTA_RUC = "20606259540"

def hav(lat1, lon1, lat2, lon2):
    r = np.pi / 180
    a = np.sin((lat2 - lat1) * r / 2) ** 2 + np.cos(lat1 * r) * np.cos(lat2 * r) * np.sin((lon2 - lon1) * r / 2) ** 2
    return 6371.0088 * 2 * np.arcsin(np.sqrt(a))

# --- geometria 1219 + desvios: grilla para distancia minima
class cKDTree:
    """Distancia minima a una nube de puntos (grilla de 1 km, solo cuenta hasta ~1 km)."""
    C = 1000.0
    def __init__(self, xy):
        self.cells = {}
        k = np.floor(xy / self.C).astype(np.int64)
        order = np.lexsort((k[:, 1], k[:, 0])); k, xy = k[order], xy[order]
        bounds = np.flatnonzero(np.any(np.diff(k, axis=0) != 0, axis=1)) + 1
        for a, b in zip(np.r_[0, bounds], np.r_[bounds, len(k)]):
            self.cells[(int(k[a, 0]), int(k[a, 1]))] = xy[a:b]
    def query(self, q):
        out = np.full(len(q), np.inf)
        k = np.floor(q / self.C).astype(np.int64)
        kk = k[:, 0] * 1_000_003 + k[:, 1]
        order = np.argsort(kk, kind="stable"); kk_s = kk[order]
        bounds = np.flatnonzero(np.diff(kk_s) != 0) + 1
        for a, b in zip(np.r_[0, bounds], np.r_[bounds, len(kk_s)]):
            idx = order[a:b]; cx, cy = int(k[idx[0], 0]), int(k[idx[0], 1])
            pts = [self.cells[(cx + i, cy + j)] for i in (-1, 0, 1) for j in (-1, 0, 1) if (cx + i, cy + j) in self.cells]
            if not pts: continue
            P = np.vstack(pts)
            for s in range(0, len(idx), 2000):
                sub = idx[s:s + 2000]
                dd = ((q[sub, None, :] - P[None, :, :]) ** 2).sum(-1)
                out[sub] = np.sqrt(dd.min(1))
        return out, None
def proj(lat, lon):  # metros aprox (equirectangular en Lima)
    return np.c_[np.asarray(lon) * 111320 * np.cos(np.radians(-12.05)), np.asarray(lat) * 110574]
g = pd.read_csv(os.path.join(B, "geo1219.csv")); d = pd.read_csv(os.path.join(B, "desvio1219.csv"))
def densify(df):
    out = []
    for _, grp in df.groupby(df.columns[0]):
        la, lo = grp["LAT"].to_numpy(), grp["LON"].to_numpy()
        for i in range(len(la) - 1):
            k = max(1, int(hav(la[i], lo[i], la[i+1], lo[i+1]) * 1000 / 20))
            t = np.linspace(0, 1, k, endpoint=False)
            out.append(np.c_[la[i] + (la[i+1]-la[i]) * t, lo[i] + (lo[i+1]-lo[i]) * t])
        out.append(np.c_[la[-1:], lo[-1:]])
    a = np.vstack(out); return a[:, 0], a[:, 1]
gl, go = densify(g.sort_values(["SENTIDO", "ORDEN"])); T_RUTA = cKDTree(proj(gl, go))
dl, do = densify(d); T_DESV = cKDTree(proj(dl, do))
gs = pd.read_csv(os.path.join(B, "geoSX.csv")); ds = pd.read_csv(os.path.join(B, "desvioSX.csv"))
sl, so = densify(gs.sort_values(["SENTIDO", "ORDEN"])); T_SX = cKDTree(proj(sl, so))
dsl, dso = densify(ds); T_DSX = cKDTree(proj(dsl, dso))

frames = []
for f in sorted(glob.glob(SRC + r"\*\*.csv")):
    df = pd.read_csv(f, sep="|", dtype={"RUC_EMPRESA": str, "PLACA": str, "IMEI": str, "CODIGO_RUTA": str, "SENTIDO": str, "NRO_DOC_CONDUCTOR": str},
                     usecols=["RUC_EMPRESA", "PLACA", "CODIGO_RUTA", "FECHORA_INI_VIAJE", "FECHA_HORA_TRACK", "LATITUD", "LONGITUD", "VELOCIDAD", "SENTIDO", "NRO_DOC_CONDUCTOR"])
    df["ARCHIVO"] = os.path.basename(f)
    df["SERVICIO"] = "QUILCA" if "quilca" in f.lower() else "SUR"
    frames.append(df); print(os.path.basename(f), len(df))
df = pd.concat(frames, ignore_index=True); del frames
tot = len(df)
df["PLACA"] = df["PLACA"].str.strip().str.upper().str.replace("-", "")
df["T"] = pd.to_datetime(df["FECHA_HORA_TRACK"], errors="coerce"); df["TI"] = pd.to_datetime(df["FECHORA_INI_VIAJE"], errors="coerce")
stats = {"filas_csv": tot, "ruc_distintos": df["RUC_EMPRESA"].value_counts().to_dict(), "rutas": df["CODIGO_RUTA"].value_counts().to_dict(),
         "placas_csv": sorted(df["PLACA"].unique()), "fecha_invalida": int(df["T"].isna().sum() + df["TI"].isna().sum())}
df = df.dropna(subset=["T", "TI", "LATITUD", "LONGITUD"])
stats["fuera_lista"] = int((~df["PLACA"].isin(PLACAS)).sum())
df = df[df["PLACA"].isin(PLACAS)]
n0 = len(df); df = df.drop_duplicates(subset=["PLACA", "T"]); stats["duplicadas_placa_hora"] = n0 - len(df)
stats["coord_cero"] = int(((df["LATITUD"] == 0) | (df["LONGITUD"] == 0)).sum()); df = df[(df["LATITUD"] != 0) & (df["LONGITUD"] != 0)]
df = df.sort_values(["PLACA", "TI", "T"]).reset_index(drop=True)

# distancia a ruta / desvio
xy = proj(df["LATITUD"].to_numpy(), df["LONGITUD"].to_numpy())
df["D_RUTA"] = T_RUTA.query(xy)[0]; df["D_DESV"] = T_DESV.query(xy)[0]
df["EN_CORREDOR"] = (df["D_RUTA"] <= 1000) | (df["D_DESV"] <= 500)
df["EN_TRAZO"] = df["D_RUTA"] <= 100  # pegado al trazo oficial
df["D_SX"] = T_SX.query(xy)[0]; df["D_DSX"] = T_DSX.query(xy)[0]
df["EN_CORR_SX"] = (df["D_SX"] <= 1000) | (df["D_DSX"] <= 500)
df["EN_TRAZO_SX"] = (df["D_SX"] <= 150) | (df["D_DSX"] <= 150)
del xy

key = (df["PLACA"] + "|" + df["TI"].astype(str))
df["K"] = key
same = df["K"].eq(df["K"].shift())
seg = hav(df["LATITUD"].shift(), df["LONGITUD"].shift(), df["LATITUD"], df["LONGITUD"]).where(same, 0).fillna(0)
gap = (df["T"] - df["T"].shift()).dt.total_seconds().where(same, 0).fillna(0) / 60
df["SEG"] = seg; df["GAP"] = gap
ok = (seg <= 1.0) & (seg >= 0.01)
df["SEG_OK"] = seg.where(ok, 0)
df["SEG_CORR"] = df["SEG_OK"].where(df["EN_CORREDOR"] & df["EN_CORREDOR"].shift().fillna(False) & same, 0)
df["SEG_CORR_SX"] = df["SEG_OK"].where(df["EN_CORR_SX"] & df["EN_CORR_SX"].shift().astype(bool) & same, 0)
df["SALTO"] = (seg > 1.0) & same

agg = df.groupby("K").agg(
    PLACA=("PLACA", "first"), RUC=("RUC_EMPRESA", "first"), RUTA=("CODIGO_RUTA", "first"), SERVICIO=("SERVICIO", "first"), ARCHIVO=("ARCHIVO", "first"),
    INI_VIAJE=("TI", "first"), T_INI=("T", "min"), T_FIN=("T", "max"), TRAMAS=("T", "size"),
    LAT_INI=("LATITUD", "first"), LON_INI=("LONGITUD", "first"), LAT_FIN=("LATITUD", "last"), LON_FIN=("LONGITUD", "last"),
    SENTIDO=("SENTIDO", lambda s: s.mode().iat[0]), CONDUCTOR=("NRO_DOC_CONDUCTOR", "first"),
    KM=("SEG_OK", "sum"), KM_CORREDOR=("SEG_CORR", "sum"), SALTOS=("SALTO", "sum"), GAP_MAX=("GAP", "max"),
    KM_SX=("SEG_CORR_SX", "sum"), PCT_SX=("EN_CORR_SX", "mean"), PCT_TRAZO_SX=("EN_TRAZO_SX", "mean"),
    PCT_CORREDOR=("EN_CORREDOR", "mean"), PCT_TRAZO=("EN_TRAZO", "mean"), VEL_MAX=("VELOCIDAD", "max"),
    PCT_VEL0=("VELOCIDAD", lambda s: (s == 0).mean()), D_RUTA_MAX=("D_RUTA", "max")).reset_index(drop=True)
agg["DUR_MIN"] = (agg["T_FIN"] - agg["T_INI"]).dt.total_seconds() / 60
agg["KM_RECTA"] = hav(agg["LAT_INI"], agg["LON_INI"], agg["LAT_FIN"], agg["LON_FIN"])
agg["FECHA"] = agg["INI_VIAJE"].dt.normalize()
agg.to_pickle(os.path.join(B, "viajes.pkl"))
# puntos por viaje submuestreados para dibujar extremos
pd.Series(stats).to_json(os.path.join(B, "stats.json"), force_ascii=False, default_handler=str)
print(stats)
print(agg.describe(include="all").T.to_string())
