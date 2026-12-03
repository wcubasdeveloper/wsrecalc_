"""Tablas con columnas tipo IMEI (local y en DBL_ORCLATU) y su tamano. Solo SELECT."""
import os, oracledb
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor()
cur.execute("""SELECT c.owner, c.table_name, c.column_name, c.data_type, t.num_rows
                 FROM all_tab_columns c LEFT JOIN all_tables t ON t.owner=c.owner AND t.table_name=c.table_name
                WHERE c.column_name LIKE '%IMEI%' AND c.owner NOT IN ('SYS','SYSTEM') ORDER BY 1,2""")
for r in cur: print("LOCAL", r)
cur.execute("""SELECT c.owner, c.table_name, c.column_name, c.data_type FROM all_tab_columns@DBL_ORCLATU c
                WHERE c.column_name LIKE '%IMEI%' AND c.owner NOT IN ('SYS','SYSTEM') ORDER BY 1,2""")
for r in cur: print("ATU", r)
