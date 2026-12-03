SELECT sid, serial#, username, status, event, seconds_in_wait, blocking_session, sql_id, last_call_et, logon_time
FROM v$session
WHERE username = 'SISSUBSIDIO'
ORDER BY logon_time DESC
