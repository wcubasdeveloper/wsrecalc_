"""
1) Fija ID_SERVICIO para las 11 observaciones ambiguas: candidato de mayor cobertura,
   EXCEPTO ID_OBSERVACION=30629 que se fuerza a ID_SERVICIO=25525549 (decision manual).
2) Para las 86 observaciones ya resueltas (75 + 11), separa por KM_AJUSTADO:
   - Con KM_AJUSTADO != 0/NULL: suma ese valor a KM_ADICIONAL_APROBADO del servicio,
     y cambia FLAG_ESTADO de PROCESADO a CORREGIDO.
   - Sin KM_AJUSTADO (NULL o 0): cambia FLAG_ESTADO de PROCESADO a OBSERVADO.
   SOLO toca estos 86 ID_SERVICIO -- ningun otro.
"""
import oracledb, os

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# ---- 1) Resolver las 11 ambiguas ----
AMBIGUAS_TOP = {
    5854: 25774275,
    7441: 25774317,
    10442: 25776408,
    10481: 25776405,
    18525: 25774244,
    20881: 25767747,
    20964: 25767793,
    21041: 25767853,
    21161: 25767861,
    30408: 25765596,
    30629: 25525549,  # override manual, NO es el de mayor cobertura (ese era 25525548)
}

print("=== Actualizando ID_SERVICIO de las 11 observaciones ambiguas ===")
for id_obs, id_serv in AMBIGUAS_TOP.items():
    cur.execute('UPDATE SICM_KM_OBSERVACION SET ID_SERVICIO = :s WHERE ID_OBSERVACION = :o',
                s=id_serv, o=id_obs)
con.commit()
print(f"OK, {len(AMBIGUAS_TOP)} filas actualizadas.")

cur.execute('''
    SELECT COUNT(*) FROM SICM_KM_OBSERVACION o
    WHERE NOT EXISTS (SELECT 1 FROM SICM_KM_SERVICIO_RECALC s WHERE s.ID_SERVICIO = o.ID_SERVICIO)
''')
print("Huerfanas restantes en todo el sistema (deberian ser las 2 sin match: 8082, 29565):", cur.fetchone())

# ---- 2) Traer las 86 observaciones (las que originalmente eran huerfanas: 75 unicas + 11 ambiguas) ----
todos_id_obs = list(AMBIGUAS_TOP.keys())
# Traemos tambien las 75 que ya se corrigieron antes: son las que YA NO estan huerfanas pero fueron
# parte del set original de 88 (excluyendo las 2 sin match: 8082, 29565).
cur.execute('''
    SELECT ID_OBSERVACION FROM SICM_KM_OBSERVACION
    WHERE ID_OBSERVACION NOT IN (8082, 29565)
      AND ID_OBSERVACION IN (
        SELECT ID_OBSERVACION FROM SICM_KM_TRAZA_CORREGIDA GROUP BY ID_OBSERVACION
      )
''')
# Filtro mas preciso: usamos la lista original de 88 menos las 2 sin match = 86
cur.execute('''
    SELECT ID_OBSERVACION, ID_SERVICIO, KM_AJUSTADO
    FROM SICM_KM_OBSERVACION
    WHERE ID_OBSERVACION IN (
        5652,5653,5678,5679,5680,5854,5857,5859,5860,7421,7441,7461,8022,8042,8062,
        10442,10481,10503,13922,13923,13926,13928,13943,15641,15701,15721,15741,
        16762,16781,16783,18525,18545,18582,19941,19963,19984,19987,20064,20083,
        20101,20121,20641,20661,20701,20781,20801,20821,20881,20964,21041,21141,
        21161,21181,21222,21242,21261,21281,21302,23989,24004,24041,24081,24141,
        24222,24246,24284,24345,24362,24424,24481,24521,30390,30396,30402,30408,
        30415,30417,30424,30430,30436,30440,30444,30445,30499,30509,30629
    )
''')
obs_86 = cur.fetchall()
print(f"\nTotal observaciones a procesar (deberian ser 86): {len(obs_86)}")

con_ajuste = [(o, s, k) for o, s, k in obs_86 if k is not None and float(k) != 0]
sin_ajuste = [(o, s, k) for o, s, k in obs_86 if not (k is not None and float(k) != 0)]
print(f"Con KM_AJUSTADO (-> CORREGIDO): {len(con_ajuste)}")
print(f"Sin KM_AJUSTADO (-> OBSERVADO): {len(sin_ajuste)}")

ids_con = sorted({s for _, s, _ in con_ajuste})
ids_sin = sorted({s for _, s, _ in sin_ajuste})
print(f"ID_SERVICIO distintos con ajuste: {len(ids_con)}")
print(f"ID_SERVICIO distintos sin ajuste: {len(ids_sin)}")

# Chequeo: algun ID_SERVICIO se repite entre ambos grupos? (no deberia)
overlap = set(ids_con) & set(ids_sin)
if overlap:
    print("ALERTA: hay ID_SERVICIO en ambos grupos:", overlap)

# ---- 3) Estado actual de FLAG_ESTADO para estos 86 servicios ----
todos_ids = sorted({s for _, s, _ in obs_86})
ids_str = ",".join(str(i) for i in todos_ids)
cur.execute(f'''
    SELECT FLAG_ESTADO, COUNT(*) FROM SICM_KM_SERVICIO_RECALC
    WHERE ID_SERVICIO IN ({ids_str})
    GROUP BY FLAG_ESTADO
''')
print("\nFLAG_ESTADO actual de los 86 servicios (antes de tocar nada):")
for r in cur.fetchall(): print(' ', r)

cur.close(); con.close()
