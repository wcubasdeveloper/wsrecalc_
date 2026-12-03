"""
Detalle de viajes de TODOS los vehiculos GPS, SOLO ventana horaria 07:00-08:00 del 01-jul-2026 (PROD),
reconstruidos desde SICM_VEHICULO_TRANSMISIONES agrupando por PLACA+FECHORA_INI_VIAJE.

Ajustes pedidos respecto a la version anterior (VIAJES_TODOS_VEHICULOS_01jul2026_v2.xlsx):
  1) Ventana horaria: solo tramas con FECHA_HORA_TRACK en [07:00:00, 08:00:00) del 01-jul-2026.
  2) PROYECCION a la ruta oficial (snapping): cada punto se proyecta al punto mas cercano de la
     geometria real de su ruta (misma fuente que _recalc: TR_EMPRESA_RUTA_RECORRIDO). Si la
     distancia de proyeccion es > 500m, el punto se considera fuera de ruta y el viaje se CORTA
     ahi -- se recalculan HORA_FIN / DIFERENCIA TIEMPO (Horas) / TRAMAS_GPS solo hasta el punto
     valido anterior. Si es <= 500m, se usa el punto proyectado (snapped) en vez del crudo para
     el calculo de distancia entre tramas consecutivas -- esto elimina el "ruido" de zigzag
     perpendicular a la ruta que antes inflaba el KM.
  3) Filtro de paradas: se agrupan tramas consecutivas en "clusters" mientras se mantengan a <=20m
     de un punto ancla; si un cluster dura >=30 minutos, se considera vehiculo detenido y su
     desplazamiento interno (ruido de triangulacion en un mismo lugar) NO se suma a la distancia.
  4) Se mantienen los filtros de la v2: piso de 100m por segmento (ruido) y techo de 1km (salto
     imposible) sobre la distancia entre puntos consecutivos (ya snapped).

Fuente: 100% solo lectura (SICM_VEHICULO_TRANSMISIONES + TR_EMPRESA_RUTA/TR_EMPRESA_RUTA_RECORRIDO
via DBL_ORCLATU, misma fuente que _recalc). No escribe nada en la BD.
"""
import oracledb, os, math, time
import numpy as np
import pandas as pd
from collections import defaultdict

t0 = time.time()
CELL = 0.01               # ~1.1 km, misma grilla que _recalc
BUFFER_PROYECCION_M = 500.0
PISO_RUIDO_M = 100.0
TECHO_SALTO_M = 1000.0
DWELL_RADIO_M = 20.0
DWELL_MIN_MINUTOS = 30.0

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
cur.arraysize = 10000
cur.prefetchrows = 10000

FMIN_TS = "2026-07-01 07:00:00"
FMAX_TS = "2026-07-01 08:00:00"

# ---------- 1) rutas activas en la ventana ----------
cur.execute(f"""
    SELECT DISTINCT RUTA FROM SICM_VEHICULO_TRANSMISIONES
    WHERE FECHA_HORA_TRACK >= TO_TIMESTAMP('{FMIN_TS}','YYYY-MM-DD HH24:MI:SS')
      AND FECHA_HORA_TRACK < TO_TIMESTAMP('{FMAX_TS}','YYYY-MM-DD HH24:MI:SS')
      AND RUTA IS NOT NULL
""")
rutas = [r[0].strip() for r in cur.fetchall() if r[0]]
print(f"Rutas activas en la ventana: {len(rutas)}", flush=True)

# ---------- 2) geometria de esas rutas (misma fuente que _recalc) ----------
def cell_key(lat, lon):
    cx = math.floor(lat / CELL)
    cy = math.floor(lon / CELL)
    return (cx, cy)

geo_raw = defaultdict(lambda: defaultdict(list))  # geo_raw[ruta][cellkey] = [(lat,lon), ...]
CHUNK = 200
n_puntos = 0
for i in range(0, len(rutas), CHUNK):
    chunk = rutas[i:i+CHUNK]
    binds = {f"r{j}": v for j, v in enumerate(chunk)}
    in_clause = ",".join(f":r{j}" for j in range(len(chunk)))
    cur.execute(f"""
        SELECT er.CODIGO_RUTA, rec.NLATITUD, rec.NLONGITUD
        FROM TR_EMPRESA_RUTA@DBL_ORCLATU er
        JOIN TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec ON rec.ID_EMPRESA_RUTA = er.ID_EMPRESA_RUTA
        WHERE er.ID_ESTADO = 1 AND er.CODIGO_RUTA IN ({in_clause})
    """, binds)
    for ruta, lat, lon in cur.fetchall():
        if lat is None or lon is None:
            continue
        ruta = ruta.strip()
        lat = float(lat); lon = float(lon)
        geo_raw[ruta][cell_key(lat, lon)].append((lat, lon))
        n_puntos += 1

# convertir listas a arrays numpy (una vez) -- permite vectorizar la busqueda de vecino mas cercano
# en vez de un loop en Python punto por punto (esto es lo que hacia lento el calculo antes).
geo = {ruta: {ck: np.array(pts, dtype=np.float64) for ck, pts in cells.items()}
       for ruta, cells in geo_raw.items()}
del geo_raw
print(f"Geometria cargada: {len(geo)} rutas con puntos, {n_puntos} puntos totales. ({time.time()-t0:.0f}s)", flush=True)

D2R = math.pi / 180.0
R_TIERRA = 6371000.0

def nearest_route_point(ruta, lat, lon):
    grid = geo.get(ruta)
    if not grid:
        return None, None, float('inf')
    bcx, bcy = math.floor(lat / CELL), math.floor(lon / CELL)
    arrs = [grid[k] for k in ((bcx+dx, bcy+dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)) if k in grid]
    if not arrs:
        return None, None, float('inf')
    pts = arrs[0] if len(arrs) == 1 else np.concatenate(arrs, axis=0)
    la2 = pts[:, 0]; lo2 = pts[:, 1]
    la1r = lat * D2R
    dla = (la2 - lat) * D2R
    dlo = (lo2 - lon) * D2R
    a = np.sin(dla * 0.5) ** 2 + math.cos(la1r) * np.cos(la2 * D2R) * np.sin(dlo * 0.5) ** 2
    dist = R_TIERRA * 2.0 * np.arcsin(np.sqrt(a))
    idx = int(np.argmin(dist))
    return float(la2[idx]), float(lo2[idx]), float(dist[idx])

def haversine_m(la1, lo1, la2, lo2):
    dla = (la2 - la1) * D2R
    dlo = (lo2 - lo1) * D2R
    a = math.sin(dla/2)**2 + math.cos(la1*D2R)*math.cos(la2*D2R)*math.sin(dlo/2)**2
    return R_TIERRA * 2 * math.asin(math.sqrt(a))

# ---------- 3) tramas crudas en la ventana ----------
# Sin ORDER BY en SQL (evita un sort server-side caro sobre ~1.5M filas) -- se ordena en Python
# despues de traer todo, que para este volumen es trivial (sub-segundo).
cur.execute(f"""
    SELECT PLACA, RUTA, FECHORA_INI_VIAJE, FECHA_HORA_TRACK, LATITUD, LONGITUD
    FROM SICM_VEHICULO_TRANSMISIONES
    WHERE FECHA_HORA_TRACK >= TO_TIMESTAMP('{FMIN_TS}','YYYY-MM-DD HH24:MI:SS')
      AND FECHA_HORA_TRACK < TO_TIMESTAMP('{FMAX_TS}','YYYY-MM-DD HH24:MI:SS')
""")
rows = []
while True:
    chunk = cur.fetchmany(50000)
    if not chunk:
        break
    rows.extend(chunk)
    print(f"  tramas leidas: {len(rows)} ({time.time()-t0:.0f}s)", flush=True)
print(f"Tramas leidas TOTAL: {len(rows)}. Ordenando... ({time.time()-t0:.0f}s)", flush=True)
rows.sort(key=lambda r: (r[0] or '', r[2], r[3]))
print(f"Ordenado. ({time.time()-t0:.0f}s)", flush=True)
cur.close(); con.close()

# ---------- 4) procesar por (PLACA, FECHORA_INI_VIAJE) ----------
resultados = []
cur_key = None
grupo = []

def procesa_grupo(placa, fecha_ini, pts):
    """pts: lista de dict con placa, ruta, fecha_ini, ts (datetime), lat, lon (crudos), en orden temporal."""
    if len(pts) == 0:
        return None

    # a) proyeccion + corte a 500m
    snapped = []  # (ts, lat, lon, fue_proyectado)
    cortado = False
    for p in pts:
        slat, slon, dist = nearest_route_point(p['ruta'], p['lat'], p['lon'])
        if slat is None or dist > BUFFER_PROYECCION_M:
            cortado = True
            break
        snapped.append((p['ts'], slat, slon, dist > 0.5))  # >0.5m = se movio al proyectar
    if len(snapped) == 0:
        return None

    # b) deteccion de clusters de parada (>=20m ancla, >=30min)
    clusters = []  # lista de (idx_ini, idx_fin) INCLUSIVE, marca si es dwell
    ci = 0
    n = len(snapped)
    cluster_bounds = []
    start = 0
    anchor_lat, anchor_lon = snapped[0][1], snapped[0][2]
    for i in range(1, n):
        _, lat, lon, _ = snapped[i]
        if haversine_m(anchor_lat, anchor_lon, lat, lon) > DWELL_RADIO_M:
            cluster_bounds.append((start, i - 1))
            start = i
            anchor_lat, anchor_lon = lat, lon
    cluster_bounds.append((start, n - 1))

    dwell_idx = set()
    minutos_detenido = 0.0
    for (a, b) in cluster_bounds:
        if a == b:
            continue
        dur_min = (snapped[b][0] - snapped[a][0]).total_seconds() / 60.0
        if dur_min >= DWELL_MIN_MINUTOS:
            minutos_detenido += dur_min
            for k in range(a, b + 1):
                dwell_idx.add(k)

    # c) distancia entre consecutivos (snapped), saltando pares dentro del mismo cluster de dwell,
    #    con piso 100m / techo 1km
    km_total = 0.0
    tramas_contadas = 1
    saltos_descartados = 0
    ruido_descartado = 0
    proyecciones = sum(1 for s in snapped if s[3])
    for i in range(1, n):
        tramas_contadas += 1
        if (i - 1) in dwell_idx and i in dwell_idx:
            continue  # ambos puntos dentro del mismo periodo de parada confirmada -- no suma
        d = haversine_m(snapped[i-1][1], snapped[i-1][2], snapped[i][1], snapped[i][2])
        if d < PISO_RUIDO_M:
            ruido_descartado += 1
            continue
        if d > TECHO_SALTO_M:
            saltos_descartados += 1
            continue
        km_total += d / 1000.0

    hora_inicio = snapped[0][0]
    hora_fin = snapped[-1][0]
    return dict(
        PLACA=placa, FECHORA_INI_VIAJE=fecha_ini, HORA_INICIO=hora_inicio, HORA_FIN=hora_fin,
        KM_TOTAL=km_total, TRAMAS=tramas_contadas, SALTOS_DESCARTADOS=saltos_descartados,
        RUIDO_DESCARTADO=ruido_descartado, PROYECCIONES_APLICADAS=proyecciones,
        CORTADO_POR_500M=cortado, MINUTOS_DETENIDO=round(minutos_detenido, 1),
        TRAMAS_ORIGINALES=len(pts),
    )

for idx, r in enumerate(rows):
    if idx and idx % 200000 == 0:
        print(f"  procesadas {idx}/{len(rows)} tramas, {len(resultados)} viajes hasta ahora ({time.time()-t0:.0f}s)", flush=True)
    placa, ruta, fecha_ini, ts, lat, lon = r
    if lat is None or lon is None or ruta is None:
        continue
    key = (placa, fecha_ini)
    if key != cur_key:
        if cur_key is not None:
            res = procesa_grupo(cur_key[0], cur_key[1], grupo)
            if res:
                resultados.append(res)
        cur_key = key
        grupo = []
    grupo.append(dict(ruta=ruta.strip(), ts=ts, lat=float(lat), lon=float(lon)))
if cur_key is not None:
    res = procesa_grupo(cur_key[0], cur_key[1], grupo)
    if res:
        resultados.append(res)

print(f"Grupos (viajes) procesados: {len(resultados)}. ({time.time()-t0:.0f}s)", flush=True)

df = pd.DataFrame(resultados)
df.to_csv('_dbtool/_tmp_viajes_01jul_0708_snap.csv', index=False)
print(f"CSV intermedio guardado. ({time.time()-t0:.0f}s)", flush=True)
