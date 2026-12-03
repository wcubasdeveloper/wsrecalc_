SELECT o.object_name, l.session_id, s.serial#, s.status, s.event, s.seconds_in_wait, s.logon_time, s.last_call_et,
       DECODE(l.locked_mode,0,'none',1,'null',2,'row-S',3,'row-X',4,'share',5,'S/row-X',6,'exclusive') lock_mode
FROM v$locked_object l, dba_objects o, v$session s
WHERE l.object_id = o.object_id
AND o.object_name IN ('SICM_KM_SERVICIO_RECALC','SICM_KM_TRAZA_RECALC','SICM_KM_CARGA')
AND l.session_id = s.sid
