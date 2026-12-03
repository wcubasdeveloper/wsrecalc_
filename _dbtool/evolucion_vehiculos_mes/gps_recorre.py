"""Recorre SICM_VEHICULO_TRANSMISIONES particion por particion (dia) usando el indice LOCAL
IDX_VEHICULO_TRANSMISIONES (PLACA, FECHA_HORA_TRACK) con INDEX_FFS. Solo SELECT.
Guarda por dia: placa|tramas en gps_dias/<YYYY-MM-DD>.tsv. Reanudable."""
import os, time, datetime as dt, oracledb
B = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(B, "gps_dias"); os.makedirs(D, exist_ok=True)
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor(); cur.arraysize = 20000
T = "SICM_VEHICULO_TRANSMISIONES"
cur.execute("SELECT partition_name, high_value FROM user_tab_partitions WHERE table_name=:t ORDER BY partition_position", t=T)
parts = []
for name, hv in cur.fetchall():
    hi = dt.datetime.strptime(hv.split("'")[1].strip()[:10], "%Y-%m-%d")
    dia = "ANTES_2025" if name == "P_OLD_DATA" else (hi - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    parts.append((name, dia))
hoy = dt.date.today().strftime("%Y-%m-%d")
t00 = time.time(); n = 0
for name, dia in parts:
    out = os.path.join(D, dia + ".tsv")
    if dia >= hoy or os.path.exists(out): continue   # hoy esta incompleto
    t0 = time.time()
    cur.execute(f"SELECT /*+ INDEX_FFS(t IDX_VEHICULO_TRANSMISIONES) */ PLACA, COUNT(*) FROM {T} PARTITION ({name}) t GROUP BY PLACA")
    rows = cur.fetchall()
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for p, c in rows: f.write(f"{p}\t{c}\n")
    os.replace(tmp, out); n += 1
    print(f"{dia} {name} placas={len(rows)} tramas={sum(c for _, c in rows)} {time.time()-t0:.1f}s total={(time.time()-t00)/60:.1f}min", flush=True)
print("FIN", n, "particiones", f"{(time.time()-t00)/60:.1f} min", flush=True)
