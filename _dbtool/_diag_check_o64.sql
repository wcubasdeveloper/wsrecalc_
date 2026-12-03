SELECT COUNT(*) FROM SICM_REPO_CARGA WHERE RUC_EMPRESA = '20537552329'
;;
SELECT o.object_name, l.session_id, s.status
FROM v$locked_object l, dba_objects o, v$session s
WHERE l.object_id = o.object_id AND l.session_id = s.sid
AND o.object_name IN ('SICM_REPO_CARGA','SICM_REPO_VIAJE','SICM_REPO_TRAZA','SICM_KM_SERVICIO_RECALC')
