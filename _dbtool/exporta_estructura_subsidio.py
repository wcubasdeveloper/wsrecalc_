"""
Exporta a un .sql la estructura (DDL) de las tablas/vistas/paquetes relevantes al
sistema de subsidio (schema SISSUBSIDIO), usando DBMS_METADATA. Excluye a proposito
las tablas de repositorio del Data Modeler (DMRS_*), tablas temporales/backup (TT_*,
TMP_*, *_BAK) y modulos ajenos al subsidio (alertas, fiscalizacion, etc.) que
tambien viven en el mismo schema.
"""
import oracledb, os

TABLAS = [
    'SICM_KM_CARGA', 'SICM_KM_OBSERVACION', 'SICM_KM_OBSERVACION_MOTIVO',
    'SICM_KM_SERVICIO', 'SICM_KM_SERVICIO_PRIMERO', 'SICM_KM_SERVICIO_RECALC',
    'SICM_KM_SERVICIO_RECALC_BKREASIG', 'SICM_KM_TRAZA', 'SICM_KM_TRAZA_CORREGIDA',
    'SICM_KM_TRAZA_RECALC', 'SICM_REPO_CARGA', 'SICM_REPO_TRAZA', 'SICM_REPO_VIAJE',
    'SICM_TARIFAS_KILOMETRAJE', 'SICM_VEHICULO_TRANSMISIONES', 'TM_EMPRESA',
    'TM_SUBSIDIO', 'TM_SUBSIDIODETALLE', 'TM_SUBSIDIODISTRIBUCION',
    'TM_SUBSIDIOFORMULA', 'TM_SUBSIDIOFORMULADISTRIBUCION', 'TM_TICKET_SUBSIDIO',
    'TM_TICKET_SUBSIDIO_LOG', 'TM_UNIDAD_SUBSIDIO', 'TM_UNIDAD_SUBSIDIO_HIS',
]
VISTAS = [
    'V_SICM_KM_SERVICIO_RECALC', 'V_SICM_REPO_VIAJE',
    'V_SUBSIDIO_REPORTE_01', 'V_SUBSIDIO_REPORTE_02', 'V_SUBSIDIO_REPORTE_03',
    'V_SUBSIDIO_REPORTE_04', 'V_SUBSIDIO_REPORTE_04_V2', 'V_SUBSIDIO_REPORTE_05_V2',
    'V_SUBSIDIO_REPORTE_06',
]
PAQUETES = [
    'PKG_SICM_METRICAS_VIAJES', 'PKG_SICM_METRICAS_REPOSICION',
    'PKG_SICM_MATRIZ_SERVICIOS', 'PKG_SICM_MATRIZ_REPOSICION',
]

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

cur.execute("BEGIN DBMS_METADATA.SET_TRANSFORM_PARAM(DBMS_METADATA.SESSION_TRANSFORM, 'SQLTERMINATOR', true); END;")
cur.execute("BEGIN DBMS_METADATA.SET_TRANSFORM_PARAM(DBMS_METADATA.SESSION_TRANSFORM, 'STORAGE', false); END;")
cur.execute("BEGIN DBMS_METADATA.SET_TRANSFORM_PARAM(DBMS_METADATA.SESSION_TRANSFORM, 'TABLESPACE', false); END;")
cur.execute("BEGIN DBMS_METADATA.SET_TRANSFORM_PARAM(DBMS_METADATA.SESSION_TRANSFORM, 'SEGMENT_ATTRIBUTES', false); END;")

out = []
out.append("-- ============================================================================")
out.append("-- Estructura de base de datos - Sistema de Subsidio (schema SISSUBSIDIO)")
out.append(f"-- Exportado el {os.popen('echo %date% %time%').read().strip() if os.name=='nt' else ''}")
out.append("-- Incluye: tablas KM/reposicion/observacion/carga, tablas TM_SUBSIDIO*, vistas")
out.append("-- de reporte de subsidio, y los paquetes que exponen los datos a los reportes.")
out.append("-- NO incluye: repositorio del Data Modeler (DMRS_*), tablas temporales/backup")
out.append("-- (TT_*, TMP_*, *_BAK) ni modulos ajenos al subsidio (alertas, fiscalizacion, etc).")
out.append("-- ============================================================================\n")

print("=== Tablas ===")
for t in TABLAS:
    try:
        cur.execute("SELECT DBMS_METADATA.GET_DDL('TABLE', :n) FROM DUAL", n=t)
        ddl = cur.fetchone()[0]
        ddl_text = ddl.read() if hasattr(ddl, 'read') else ddl
        out.append(f"-- ---------------------------------------------------------------------------\n-- TABLA: {t}\n-- ---------------------------------------------------------------------------")
        out.append(ddl_text)
        out.append("")
        print(f"  OK {t}")
    except Exception as e:
        print(f"  ERROR {t}: {e}")
        out.append(f"-- ERROR obteniendo DDL de {t}: {e}\n")

print("=== Indices ===")
for t in TABLAS:
    try:
        cur.execute("""
            SELECT DBMS_METADATA.GET_DDL('INDEX', INDEX_NAME) FROM USER_INDEXES
            WHERE TABLE_NAME = :n
        """, n=t)
        rows = cur.fetchall()
        if rows:
            out.append(f"-- Indices de {t}")
            for (ddl,) in rows:
                ddl_text = ddl.read() if hasattr(ddl, 'read') else ddl
                out.append(ddl_text)
            out.append("")
        print(f"  OK {t} ({len(rows)} indices)")
    except Exception as e:
        print(f"  ERROR indices {t}: {e}")

print("=== Vistas ===")
for v in VISTAS:
    try:
        cur.execute("SELECT DBMS_METADATA.GET_DDL('VIEW', :n) FROM DUAL", n=v)
        ddl = cur.fetchone()[0]
        ddl_text = ddl.read() if hasattr(ddl, 'read') else ddl
        out.append(f"-- ---------------------------------------------------------------------------\n-- VISTA: {v}\n-- ---------------------------------------------------------------------------")
        out.append(ddl_text)
        out.append("")
        print(f"  OK {v}")
    except Exception as e:
        print(f"  ERROR {v}: {e}")
        out.append(f"-- ERROR obteniendo DDL de {v}: {e}\n")

print("=== Paquetes (spec + body) ===")
for p in PAQUETES:
    for tipo, label in [('PACKAGE_SPEC', 'SPEC'), ('PACKAGE_BODY', 'BODY')]:
        try:
            cur.execute("SELECT DBMS_METADATA.GET_DDL(:t, :n) FROM DUAL", t=tipo, n=p)
            ddl = cur.fetchone()[0]
            ddl_text = ddl.read() if hasattr(ddl, 'read') else ddl
            out.append(f"-- ---------------------------------------------------------------------------\n-- PAQUETE {label}: {p}\n-- ---------------------------------------------------------------------------")
            out.append(ddl_text)
            out.append("")
            print(f"  OK {p} ({label})")
        except Exception as e:
            print(f"  ERROR {p} {label}: {e}")

out_path = r'_dbtool\ESTRUCTURA_BD_SUBSIDIO.sql'
with open(out_path, 'w', encoding='utf-8') as f:
    f.write("\n".join(out))
print(f"\nGuardado en: {out_path}")

cur.close(); con.close()
