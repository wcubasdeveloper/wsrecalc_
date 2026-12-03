SELECT object_name, object_type, status, last_ddl_time FROM user_objects WHERE object_name = 'V_SICM_KM_SERVICIO_RECALC'
;;
SELECT object_name, object_type, status FROM user_objects WHERE status = 'INVALID'
