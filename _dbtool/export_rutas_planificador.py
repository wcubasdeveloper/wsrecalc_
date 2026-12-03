"""
Exporta a CSV la informacion de rutas AUTORIZADAS y HABILITADAS (PRODUCCION) para un
planificador de rutas: geometria oficial (ficha tecnica, TR_EMPRESA_RUTA_RECORRIDO) +
metadata de cada ruta (TR_EMPRESA_RUTA).

Filtro "autorizada y habilitada": ID_ESTADO = 1 (vigente) AND ID_ESTADO_RUTA = 1 (ACTIVA,
segun catalogo TB_ESTADO_RUTA) -- mas estricto que el ID_ESTADO=1 que usa _recalc para la
ficha tecnica, porque ese solo filtra la relacion empresa-ruta, no el estado de la ruta en si.

IMPORTANTE (fix 2026-07-26): TR_EMPRESA_RUTA_RECORRIDO puede tener puntos de MAS DE UNA
NRO_VERSION_RUTA para el mismo ID_EMPRESA_RUTA (56 de 454 rutas, ~7%, verificado en PROD)
-- geometria vieja que quedo sin depurar al versionarse la ruta. Sin filtrar por version se
mezclan dos trazos fisicos distintos bajo el mismo CODIGO_RUTA+SENTIDO (o quedan puntos
exactamente duplicados). Se filtra `rec.NRO_VERSION_RUTA = er.NRO_VERSION_RUTA` (la version
vigente del maestro) -- verificado que las 454 rutas con geometria SI tienen al menos una
fila que matchea esa version (el filtro no deja ninguna ruta sin puntos).

Genera 2 archivos (relacionables por CODIGO_RUTA + ID_EMPRESA_RUTA), en vez de uno solo
denormalizado, porque el detalle de puntos son ~6.7M filas y repetir ahi los datos de
empresa/distrito infla el archivo sin necesidad:
  - recursos/rutas_maestro_planificador.csv  (1 fila por ruta)
  - recursos/rutas_puntos_planificador.csv   (1 fila por punto del recorrido, ordenado
    por CODIGO_RUTA, SENTIDO, ORDEN -- listo para armar la polilinea en orden)

Solo lectura contra PROD (via dblink DBL_ORCLATU), no modifica nada.
"""
import csv
import os
import oracledb

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']
pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
cur.arraysize = 5000

OUT_DIR = os.path.join(os.path.dirname(__file__), '..', 'recursos')
MAESTRO_PATH = os.path.join(OUT_DIR, 'rutas_maestro_planificador.csv')
PUNTOS_PATH = os.path.join(OUT_DIR, 'rutas_puntos_planificador.csv')

# ---------------------------------------------------------------------------
# 1) Maestro de rutas (1 fila por ruta autorizada y habilitada)
# ---------------------------------------------------------------------------
print("=== Exportando maestro de rutas ===")
cur.execute("""
    SELECT
        er.CODIGO_RUTA,
        er.RUC,
        er.EMPRESA,
        er.DISTRITO_ORIGEN,
        er.DISTRITO_DESTINO,
        er.PARADERO_INICIAL,
        er.LATITUD_PARADERO_INICIAL,
        er.LONGITUD_PARADERO_INICIAL,
        er.PARADERO_FINAL,
        er.LATITUD_PARADERO_FINAL,
        er.LONGITUD_PARADERO_FINAL,
        er.LONGITUD_IDA,
        er.LONGITUD_VUELTA,
        er.LONGITUD_TOTAL,
        er.TIPO_RUTA,
        er.NRO_RESOLUCION,
        er.FECHA_RESOLUCION,
        er.ID_EMPRESA_RUTA,
        er.NRO_VERSION_RUTA,
        (SELECT COUNT(*) FROM TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec
         WHERE rec.ID_EMPRESA_RUTA = er.ID_EMPRESA_RUTA AND rec.NRO_VERSION_RUTA = er.NRO_VERSION_RUTA
           AND rec.SSENTIDO = 'A') AS PUNTOS_IDA,
        (SELECT COUNT(*) FROM TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec
         WHERE rec.ID_EMPRESA_RUTA = er.ID_EMPRESA_RUTA AND rec.NRO_VERSION_RUTA = er.NRO_VERSION_RUTA
           AND rec.SSENTIDO = 'B') AS PUNTOS_VUELTA
    FROM TR_EMPRESA_RUTA@DBL_ORCLATU er
    WHERE er.ID_ESTADO = 1 AND er.ID_ESTADO_RUTA = 1
    ORDER BY er.CODIGO_RUTA
""")
header = [d[0] for d in cur.description]
n_maestro = 0
n_sin_geometria = 0
with open(MAESTRO_PATH, 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.writer(f, delimiter=';')
    w.writerow(header)
    while True:
        rows = cur.fetchmany()
        if not rows:
            break
        for row in rows:
            w.writerow(row)
            n_maestro += 1
            if row[header.index('PUNTOS_IDA')] == 0 and row[header.index('PUNTOS_VUELTA')] == 0:
                n_sin_geometria += 1
print(f"  Rutas exportadas: {n_maestro}")
print(f"  Rutas SIN geometria (0 puntos ida y 0 vuelta): {n_sin_geometria}")
print(f"  Guardado en: {MAESTRO_PATH}")

# ---------------------------------------------------------------------------
# 2) Detalle de puntos del recorrido (solo de las rutas autorizadas/habilitadas)
# ---------------------------------------------------------------------------
print("\n=== Exportando puntos de recorrido ===")
cur.execute("""
    SELECT
        er.CODIGO_RUTA,
        er.ID_EMPRESA_RUTA,
        rec.SSENTIDO,
        rec.SNOMSENTIDO,
        rec.NORDEN,
        rec.NLATITUD,
        rec.NLONGITUD
    FROM TR_EMPRESA_RUTA@DBL_ORCLATU er
    JOIN TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec ON rec.ID_EMPRESA_RUTA = er.ID_EMPRESA_RUTA
        AND rec.NRO_VERSION_RUTA = er.NRO_VERSION_RUTA
    WHERE er.ID_ESTADO = 1 AND er.ID_ESTADO_RUTA = 1
    ORDER BY er.CODIGO_RUTA, rec.SSENTIDO, rec.NORDEN
""")
header2 = ['CODIGO_RUTA', 'ID_EMPRESA_RUTA', 'SENTIDO', 'NOMBRE_SENTIDO', 'ORDEN', 'LATITUD', 'LONGITUD']
n_puntos = 0
with open(PUNTOS_PATH, 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.writer(f, delimiter=';')
    w.writerow(header2)
    while True:
        rows = cur.fetchmany()
        if not rows:
            break
        w.writerows(rows)
        n_puntos += len(rows)
        if n_puntos % 500000 < cur.arraysize:
            print(f"  {n_puntos:,} puntos escritos...")
print(f"  Puntos exportados: {n_puntos:,}")
print(f"  Guardado en: {PUNTOS_PATH}")

cur.close()
con.close()
print("\nOK.")
