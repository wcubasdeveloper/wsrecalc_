"""
Aplica los cambios finales, SOLO sobre los 86 ID_SERVICIO ligados a las 86
observaciones ya resueltas (75 unicas + 11 ambiguas):
  - Con KM_AJUSTADO: KM_ADICIONAL_APROBADO += KM_AJUSTADO, FLAG_ESTADO PROCESADO -> CORREGIDO
  - Sin KM_AJUSTADO: FLAG_ESTADO PROCESADO -> OBSERVADO
"""
import oracledb, os

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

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
assert len(obs_86) == 86, f"Se esperaban 86, se obtuvieron {len(obs_86)}"

con_ajuste = [(o, s, float(k)) for o, s, k in obs_86 if k is not None and float(k) != 0]
sin_ajuste = [(o, s, k) for o, s, k in obs_86 if not (k is not None and float(k) != 0)]

print(f"Con ajuste: {len(con_ajuste)} | Sin ajuste: {len(sin_ajuste)}")

# ---- Grupo CORREGIDO: sumar KM_AJUSTADO a KM_ADICIONAL_APROBADO, cambiar estado ----
print("\n=== Aplicando grupo CORREGIDO ===")
n_corregido = 0
for id_obs, id_serv, km_aj in con_ajuste:
    cur.execute('''
        UPDATE SICM_KM_SERVICIO_RECALC
        SET KM_ADICIONAL_APROBADO = NVL(KM_ADICIONAL_APROBADO,0) + :km,
            FLAG_ESTADO = 'CORREGIDO'
        WHERE ID_SERVICIO = :id AND FLAG_ESTADO = 'PROCESADO'
    ''', km=km_aj, id=id_serv)
    n_corregido += cur.rowcount
con.commit()
print(f"Filas actualizadas a CORREGIDO: {n_corregido} (esperado {len(con_ajuste)})")

# ---- Grupo OBSERVADO: solo cambiar estado ----
print("\n=== Aplicando grupo OBSERVADO ===")
n_observado = 0
for id_obs, id_serv, km_aj in sin_ajuste:
    cur.execute('''
        UPDATE SICM_KM_SERVICIO_RECALC
        SET FLAG_ESTADO = 'OBSERVADO'
        WHERE ID_SERVICIO = :id AND FLAG_ESTADO = 'PROCESADO'
    ''', id=id_serv)
    n_observado += cur.rowcount
con.commit()
print(f"Filas actualizadas a OBSERVADO: {n_observado} (esperado {len(sin_ajuste)})")

# ---- Verificacion final ----
ids_todos = ",".join(str(s) for _, s, _ in obs_86)
cur.execute(f'''
    SELECT FLAG_ESTADO, COUNT(*) FROM SICM_KM_SERVICIO_RECALC
    WHERE ID_SERVICIO IN ({ids_todos})
    GROUP BY FLAG_ESTADO
''')
print("\nFLAG_ESTADO final de los 86 servicios:")
for r in cur.fetchall(): print(' ', r)

cur.execute(f'''
    SELECT COUNT(*), SUM(KM_ADICIONAL_APROBADO) FROM SICM_KM_SERVICIO_RECALC
    WHERE ID_SERVICIO IN ({",".join(str(s) for _, s, _ in con_ajuste)})
''')
print("Servicios CORREGIDO -- count, suma KM_ADICIONAL_APROBADO:", cur.fetchone())

# ---- Verificacion de blindaje: confirmar que NO se toco ningun otro servicio ----
cur.execute('''
    SELECT COUNT(*) FROM SICM_KM_SERVICIO_RECALC WHERE FLAG_ESTADO IN ('CORREGIDO','OBSERVADO')
''')
print("Total de servicios en TODO el sistema con estado CORREGIDO u OBSERVADO (debe ser 86):", cur.fetchone())

cur.close(); con.close()
