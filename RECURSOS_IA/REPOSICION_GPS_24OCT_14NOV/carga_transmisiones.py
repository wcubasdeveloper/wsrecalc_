"""Carga un CSV de reposición GPS (por defecto en SICM_VEHICULO_TRANSMISIONES_MUESTRA; otra: --tabla) con ORIGEN='WebSocket 5.0'.

Uso:
    python carga_transmisiones.py <ruta_csv>              -> solo valida y cuenta (no inserta)
    python carga_transmisiones.py <ruta_csv> --ejecutar   -> valida e inserta

El RUC se toma del nombre del archivo (<RUC>_REPOSICION_GPS_...csv) y el padrón de
PADRON_POR_EMPRESA/PADRON_<RUC>.xlsx junto a este script (o --padron <ruta>).
Conexión: variables ORA_USER, ORA_PWD, ORA_HOST, ORA_SID; la clave se pide por consola si falta.
"""
import sys, os, collections, getpass
from datetime import datetime
import oracledb, openpyxl

TABLAS_PERMITIDAS = ("SICM_VEHICULO_TRANSMISIONES_MUESTRA", "SICM_VEHICULO_TRANSMISIONES")
TABLA = sys.argv[sys.argv.index("--tabla") + 1].upper() if "--tabla" in sys.argv else TABLAS_PERMITIDAS[0]
if TABLA not in TABLAS_PERMITIDAS:
    sys.exit(f"--tabla debe ser una de: {', '.join(TABLAS_PERMITIDAS)}")
_valores_opcion = {sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a in ("--tabla", "--padron")}
args = [a for a in sys.argv[1:] if not a.startswith("--") and a not in _valores_opcion]
if not args:
    print(__doc__); sys.exit(1)
CSV = args[0]
if not os.path.isfile(CSV):
    sys.exit(f"No existe el archivo: {CSV}")
RUC = os.path.basename(CSV).split("_")[0]
if not (RUC.isdigit() and len(RUC) == 11):
    sys.exit(f"El nombre del archivo debe empezar con el RUC (<RUC>_REPOSICION_GPS_...csv): {os.path.basename(CSV)}")
PADRON = (sys.argv[sys.argv.index("--padron") + 1] if "--padron" in sys.argv
          else os.path.join(os.path.dirname(os.path.abspath(__file__)), "PADRON_POR_EMPRESA", f"PADRON_{RUC}.xlsx"))
if not os.path.isfile(PADRON):
    sys.exit(f"No existe el padrón de la empresa: {PADRON}")
EJECUTAR = "--ejecutar" in sys.argv
ORIGEN = "WebSocket 5.0"
INI, FIN = datetime(2026, 10, 24), datetime(2026, 11, 14, 23, 59, 59)
print(f"Tabla destino: {TABLA}\nArchivo: {CSV}\nRUC: {RUC}\nPadrón: {PADRON}\nModo: {'CARGA (--ejecutar)' if EJECUTAR else 'SOLO VALIDACION'}")

padron = {}
for r in openpyxl.load_workbook(PADRON, read_only=True).active.iter_rows(min_row=6, values_only=True):
    if r[0] and r[1]: padron[str(r[1])] = (str(r[2]), str(r[3]))

filas, rech = [], collections.Counter()
vistos = set()
with open(CSV, encoding="utf-8") as fh:
    hdr = fh.readline().strip().lstrip("﻿")
    if hdr != "RUC_EMPRESA|PLACA|IMEI|CODIGO_RUTA|FECHORA_INI_VIAJE|FECHA_HORA_TRACK|LATITUD|LONGITUD|VELOCIDAD|SENTIDO|NRO_DOC_CONDUCTOR":
        sys.exit(f"Cabecera inválida. Se encontró:\n  {hdr}")
    for line in fh:
        p = [x.strip() for x in line.rstrip("\r\n").split("|")]
        if len(p) != 11: rech["columnas"] += 1; continue
        ruc, placa, imei, ruta, fini, fts, lat, lon, vel, sent, doc = p
        if ruc != RUC: rech["ruc_ajeno"] += 1; continue
        if placa not in padron: rech["placa_fuera_padron"] += 1; continue
        if imei != padron[placa][0]: rech["imei_no_corresponde"] += 1; continue
        try:
            ts = datetime.strptime(fts, "%Y-%m-%d %H:%M:%S")
            ini = datetime.strptime(fini, "%Y-%m-%d %H:%M:%S")
            lat, lon, vel = float(lat), float(lon), float(vel)
        except ValueError:
            rech["formato"] += 1; continue
        if not (INI <= ts <= FIN): rech["fuera_rango"] += 1; continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180): rech["coordenadas"] += 1; continue
        if (placa, ts) in vistos: rech["duplicado_en_archivo"] += 1; continue
        vistos.add((placa, ts))
        filas.append([placa, lat, lon, vel, imei, ts, ruta, sent, ini, doc or None])

if not filas:
    sys.exit(f"Ninguna fila válida. Rechazos: {dict(rech)}")

# Señal de tramas remuestreadas/generadas: un GPS real no reporta a intervalos perfectos.
srt = sorted(filas, key=lambda f: (f[0], f[5]))
pares = [(a, b) for a, b in zip(srt, srt[1:]) if a[0] == b[0] and a[8] == b[8]]
pct60 = 100 * sum(1 for a, b in pares if (b[5] - a[5]).total_seconds() == 60) / max(len(pares), 1)
pct00 = 100 * sum(1 for f in filas if f[5].second == 0) / len(filas)
if pct60 > 95 or pct00 > 95:
    print(f"\n*** ADVERTENCIA: {pct60:.1f}% de las tramas están a 60 s exactos y {pct00:.1f}% tienen segundos :00.")
    print("*** Ese patrón no corresponde a tramas GPS crudas (el instructivo no admite puntos interpolados o generados).\n")
del srt, pares

def env(k, prompt, secreto=False):
    v = os.environ.get(k)
    if v: return v
    return getpass.getpass(prompt) if secreto else input(prompt)

dsn = oracledb.makedsn(env("ORA_HOST", "Host Oracle: "), 1521, sid=env("ORA_SID", "SID: "))
con = oracledb.connect(user=env("ORA_USER", "Usuario: "), password=env("ORA_PWD", "Clave: ", True), dsn=dsn)
cur = con.cursor()
cur.execute("SELECT SYS_CONTEXT('USERENV','DB_NAME'), SYS_CONTEXT('USERENV','SERVER_HOST') FROM dual")
BD = cur.fetchone()
print("Conectado a:", BD)

# Deduplicar contra lo ya existente en la tabla (misma placa + misma FECHA_HORA_TRACK)
placas = sorted({f[0] for f in filas})
binds = {f"p{i}": p for i, p in enumerate(placas)}
cur.execute(f"SELECT PLACA, FECHA_HORA_TRACK FROM {TABLA} WHERE PLACA IN ({','.join(':'+k for k in binds)}) "
            "AND FECHA_HORA_TRACK >= :ini AND FECHA_HORA_TRACK < :fin", {**binds, "ini": INI, "fin": datetime(2026, 11, 15)})
existentes = {(r[0], r[1].replace(microsecond=0)) for r in cur}
nuevas = [f for f in filas if (f[0], f[5]) not in existentes]
rech["ya_existe_en_tabla"] = len(filas) - len(nuevas)

print("Filas válidas:", len(filas), "| a insertar:", len(nuevas), "| omitidas/rechazadas:", dict(+rech))

if not EJECUTAR:
    print("SOLO VALIDACION: no se insertó nada. Para cargar, repita el comando agregando --ejecutar."); sys.exit(0)
if not nuevas:
    print("No hay filas nuevas que insertar."); sys.exit(0)
if input(f"\nSe insertarán {len(nuevas):,} filas en {BD[0]}@{BD[1]} en la tabla {TABLA} con ORIGEN='{ORIGEN}'. Escriba SI para continuar: ").strip().upper() != "SI":
    print("Cancelado. No se insertó nada."); sys.exit(0)

sql = (f"INSERT INTO {TABLA} (PLACA, LATITUD, LONGITUD, VELOCIDAD, IMEI_GPS, FECHA_HORA_TRACK, "
       "FECHA_REGISTRO, RUTA, SENTIDO, FECHORA_INI_VIAJE, DNI_CONDUCTOR, ORIGEN) "
       f"VALUES (:1, :2, :3, :4, :5, :6, SYSTIMESTAMP, :7, :8, :9, :10, '{ORIGEN}')")
try:
    for i in range(0, len(nuevas), 5000):
        cur.executemany(sql, nuevas[i:i+5000])
    con.commit()
    print("COMMIT OK. Insertadas:", len(nuevas))
except Exception as e:
    con.rollback(); print("ERROR, ROLLBACK:", e); sys.exit(1)

cur.execute("SELECT PLACA, COUNT(*), TO_CHAR(MIN(FECHA_HORA_TRACK),'YYYY-MM-DD HH24:MI'), TO_CHAR(MAX(FECHA_HORA_TRACK),'YYYY-MM-DD HH24:MI'), "
            "COUNT(DISTINCT TRUNC(FECHA_HORA_TRACK)), COUNT(DISTINCT FECHORA_INI_VIAJE) FROM " + TABLA + " "
            f"WHERE ORIGEN = :o AND PLACA IN ({','.join(':'+k for k in binds)}) AND FECHA_HORA_TRACK >= :ini AND FECHA_HORA_TRACK < :fin GROUP BY PLACA ORDER BY 1",
            {"o": ORIGEN, **binds, "ini": INI, "fin": datetime(2026, 11, 15)})
print("VERIFICACION EN BD (PLACA, TRAMAS, DESDE, HASTA, DIAS, VIAJES):")
for r in cur: print("  ", r)
