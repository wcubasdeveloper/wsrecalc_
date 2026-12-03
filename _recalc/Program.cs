using Oracle.ManagedDataAccess.Client;
using System.Data;
using System.Globalization;

// ============================================================================
// RECALC - Reproceso KM Comercial (utilidad SUELTA, no toca el proyecto)
// Lee posteos crudos (SICM_VEHICULO_TRANSMISIONES) + geometria (via DB link),
// aplica el motor NUEVO (Haversine en corredor 1km, viaje=tsinitialtrip),
// y ESCRIBE SOLO en tablas copia _RECALC. NO modifica las tablas originales.
// ============================================================================

// Cadenas por ambiente. Default = PROD (no romper el procedimiento diario). Usar --env dev para desarrollo.
// Las cadenas reales se inyectan por variables de entorno (RECALC_CS_PROD / RECALC_CS_DEV).
// Los valores por defecto son solo plantillas con placeholders; reemplazar via entorno antes de ejecutar.
string CS_PROD = Environment.GetEnvironmentVariable("RECALC_CS_PROD")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_PROD__)(PORT=1521))(CONNECT_DATA=(SID=__SID_PROD__)));Pooling=false;Connection Timeout=60";
string CS_DEV  = Environment.GetEnvironmentVariable("RECALC_CS_DEV")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_DEV__)(PORT=1521))(CONNECT_DATA=(SID=__SID_DEV__)));Pooling=false;Connection Timeout=60";

const double BUFFER_M = 1000.0;   // corredor 1 km
const double MIN_KM = 0.01;       // micro-movimiento (10 m)
const double CELL = 0.01;         // grilla ~1.1 km
const double DELAY_MAX_MIN = 20.0; // delay maximo FECHA_HORA_TRACK -> FECHA_REGISTRO
const int SENTIDO_MUESTRA = 100;   // nro de primeras tramas para definir el SENTIDO de la cabecera (mayoria simple >50%, empate -> 1ra). YA NO filtra tramas.
const double SALTO_MAX_KM = 1.0;   // unico filtro de salto: si la distancia entre punto y punto supera 1 km, no cuenta (SALTO_DISTANCIA)

// DU N.° 007-2026 / META - Lima y Callao: Franja Horaria de Contabilizacion (03:00-23:59:59).
// Antes de esta fecha rige el regimen transitorio del DU 006 (sin franja), ya corrido 16->22-ago-2026.
TimeSpan FRANJA_INICIO = new TimeSpan(3, 0, 0);
TimeSpan FRANJA_FIN = new TimeSpan(23, 59, 59);
DateTime FECHA_INICIO_FRANJA_HORARIA = new DateTime(2026, 8, 23);

// --- args ---
string fecha = DateTime.Today.AddDays(-1).ToString("yyyy-MM-dd"); // por defecto: AYER
string rutaFilter = null;
bool createTables = false;
bool force = false;      // recalcular un dia que ya quedo en OK (BorrarDia lo elimina antes)
bool forceLock = false;  // destrabar un dia que quedo EN_PROCESO por una corrida muerta
string env = "prod"; // default: PROD
for (int i = 0; i < args.Length; i++)
{
    if (args[i] == "--fecha") fecha = args[++i];
    else if (args[i] == "--ruta") rutaFilter = args[++i];
    else if (args[i] == "--create-tables") createTables = true;
    else if (args[i] == "--env") env = args[++i].ToLowerInvariant();
    else if (args[i] == "--force") force = true;
    else if (args[i] == "--force-lock") { forceLock = true; force = true; }
}
string CS = env == "dev" ? CS_DEV : CS_PROD;
string envLabel = env == "dev" ? "DEV (10.100.104.87/ORCLATU)" : "PROD (172.18.0.156/ORCL)";
Console.WriteLine($"== RECALC env={envLabel} fecha={fecha} ruta={(rutaFilter ?? "TODAS")} createTables={createTables} ==");

using var con = new OracleConnection(CS);
con.Open();
Console.WriteLine($"Conectado a Oracle {envLabel} (solo lectura de origen + escritura a _RECALC).");

var fechaDate = DateTime.ParseExact(fecha, "yyyy-MM-dd", CultureInfo.InvariantCulture);

if (createTables) CrearTablasRecalc(con);

// Bitácora de carga + candado: marca EN_PROCESO y limpia las métricas del día (si la corrida falla
// queda EN_PROCESO/ERROR = señal de fallo, y sin números viejos que la hagan parecer buena).
// Si no se puede tomar el día, se ABORTA aquí -- antes de BorrarDia, que es lo que destruye el día.
string motivoNoTomado = CargaLogInicio(con, fechaDate, force, forceLock);
if (motivoNoTomado != null)
{
    Console.WriteLine($"\n== ABORTADO == {motivoNoTomado}");
    return 2;
}

// Variables que capturan las funciones internas o se usan tras el bucle: declaradas FUERA del try.
var geo = new Dictionary<string, Dictionary<long, List<(double lat, double lon)>>>();
var rutaRuc = new Dictionary<string, string>();   // ruta -> RUC empresa
var longitudRuta = new Dictionary<string, (double ida, double vuelta)>(); // ruta -> ficha tecnica (LONGITUD_IDA/VUELTA) congelada al momento del calculo
var programacion = new Dictionary<string, DateTime?>(); // placa -> FECHA_REGISTRO de PLACAS_OPERATIVAS (null = no programada)
var tarifas = new Dictionary<string, double>();     // TIPO_TRANSPORTE -> PAGO_POR_KM (SICM_TARIFAS_KILOMETRAJE, DU 007-2026)
var carroceria = new Dictionary<string, string>();  // placa -> CARROCERIA_SUBSIDIO (TM_VEHICULO@DBL_ORCLATU)
long idServicio = 0, idTraza = 0;
var svcBuf = new List<object[]>();
var trzBuf = new List<object[]>();
long totalPosts = 0, totalServ = 0, totalTrz = 0;
double kmGlobal = 0;
string curPlaca = null;
TripState st = null;

try
{
// Idempotencia por día: borrar lo del día antes de reinsertar (NO toca otros días)
BorrarDia(con, fechaDate);

// ============ 1) Cargar geometria a indice de grilla (ruta -> cellKey -> puntos) ============
{
    var sql = @"SELECT er.CODIGO_RUTA,
                       rec.NLATITUD, rec.NLONGITUD, er.RUC, er.LONGITUD_IDA, er.LONGITUD_VUELTA
                FROM TR_EMPRESA_RUTA@DBL_ORCLATU er
                JOIN TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec ON rec.ID_EMPRESA_RUTA = er.ID_EMPRESA_RUTA
                WHERE er.ID_ESTADO = 1 " + (rutaFilter != null ? "AND er.CODIGO_RUTA = :r" : "");
    using var cmd = new OracleCommand(sql, con) { BindByName = true };
    if (rutaFilter != null) cmd.Parameters.Add("r", OracleDbType.Varchar2).Value = rutaFilter;
    using var rd = cmd.ExecuteReader(CommandBehavior.SequentialAccess);
    long n = 0;
    while (rd.Read())
    {
        if (rd.IsDBNull(0) || rd.IsDBNull(1) || rd.IsDBNull(2)) continue;
        var ruta = rd.GetValue(0).ToString().Trim();
        double lat = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
        double lon = Convert.ToDouble(rd.GetValue(2), CultureInfo.InvariantCulture);
        if (!rutaRuc.ContainsKey(ruta) && !rd.IsDBNull(3)) rutaRuc[ruta] = rd.GetValue(3).ToString().Trim();
        if (!longitudRuta.ContainsKey(ruta))
        {
            double ida = rd.IsDBNull(4) ? 0 : Convert.ToDouble(rd.GetValue(4), CultureInfo.InvariantCulture);
            double vuelta = rd.IsDBNull(5) ? 0 : Convert.ToDouble(rd.GetValue(5), CultureInfo.InvariantCulture);
            longitudRuta[ruta] = (ida, vuelta);
        }
        if (!geo.TryGetValue(ruta, out var grid)) { grid = new(); geo[ruta] = grid; }
        long key = CellKey(lat, lon);
        if (!grid.TryGetValue(key, out var lst)) { lst = new(); grid[key] = lst; }
        lst.Add((lat, lon));
        if (++n % 500000 == 0) Console.WriteLine($"  geometria: {n} puntos...");
    }
    Console.WriteLine($"Geometria cargada: {geo.Count} rutas, {n} puntos. Ficha tecnica (longitud ida/vuelta) congelada para {longitudRuta.Count} rutas.");
}

// ============ 1b) Cargar programacion del dia (PLACAS_OPERATIVAS, schema SISSIT, solo lectura) ============
// Se congela AQUI el estado de programacion tal como esta en el momento de este calculo -- asi el KM
// oficial ya calculado no cambia despues solo porque alguien edite PLACAS_OPERATIVAS retroactivamente
// (ver _recalc/reglas.md seccion 8). Mismo criterio de match que usa hoy V_SICM_KM_SERVICIO_RECALC
// (PLACA + FECHA_OPERATIVA = FECHA_SERVICIO), mas el filtro ESTADO = 1 (solo registros vigentes/activos;
// descarta registros viejos o anulados que quedan en la tabla con ESTADO=0).
{
    var sql = @"SELECT PLACA, FECHA_REGISTRO FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU WHERE FECHA_OPERATIVA = :f AND ESTADO = '1'";
    using var cmd = new OracleCommand(sql, con) { BindByName = true };
    cmd.Parameters.Add("f", OracleDbType.Date).Value = fechaDate;
    using var rd = cmd.ExecuteReader();
    while (rd.Read())
    {
        if (rd.IsDBNull(0)) continue;
        var placa = rd.GetValue(0).ToString().Trim().ToUpperInvariant();
        DateTime? fechaRegistro = rd.IsDBNull(1) ? (DateTime?)null : rd.GetDateTime(1);
        programacion[placa] = fechaRegistro;
    }
    Console.WriteLine($"Programacion cargada (solo lectura, PLACAS_OPERATIVAS, fecha_operativa={fechaDate:yyyy-MM-dd}): {programacion.Count} placas programadas.");
}

// ============ 1c) Cargar tarifas y carroceria (DU N.° 007-2026 / META - Lima y Callao: monto por viaje) ============
// Tarifa por km segun tipo de carroceria del vehiculo; monto congelado AQUI (mismo criterio que la ficha
// tecnica de ruta en 1)) para que el monto ya calculado no cambie si luego editan la tarifa o la carroceria.
{
    using (var cmd = new OracleCommand("SELECT TIPO_TRANSPORTE, PAGO_POR_KM FROM SICM_TARIFAS_KILOMETRAJE WHERE ESTADO = 1", con))
    using (var rd = cmd.ExecuteReader())
    {
        while (rd.Read())
        {
            if (rd.IsDBNull(0) || rd.IsDBNull(1)) continue;
            tarifas[rd.GetValue(0).ToString().Trim().ToUpperInvariant()] = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
        }
    }
    using (var cmd = new OracleCommand("SELECT PLACA, CARROCERIA_SUBSIDIO FROM TM_VEHICULO@DBL_ORCLATU WHERE ID_ESTADO = 1", con))
    using (var rd = cmd.ExecuteReader())
    {
        while (rd.Read())
        {
            if (rd.IsDBNull(0) || rd.IsDBNull(1)) continue;
            var placa = rd.GetValue(0).ToString().Trim().ToUpperInvariant();
            carroceria[placa] = rd.GetValue(1).ToString().Trim().ToUpperInvariant();
        }
    }
    Console.WriteLine($"Tarifas cargadas: {tarifas.Count} tipos. Carroceria cargada: {carroceria.Count} placas.");
}

// ============ 2) Procesar posteos ============
// Continuar la secuencia de IDs desde lo ya cargado (para AGREGAR otro dia sin colisionar el PK)
using (var c1 = new OracleCommand("SELECT NVL(MAX(ID_SERVICIO),0) FROM SICM_KM_SERVICIO_RECALC", con)) idServicio = Convert.ToInt64(c1.ExecuteScalar());
using (var c2 = new OracleCommand("SELECT NVL(MAX(ID),0) FROM SICM_KM_TRAZA_RECALC", con)) idTraza = Convert.ToInt64(c2.ExecuteScalar());
Console.WriteLine($"IDs continuan desde: servicio={idServicio}, traza={idTraza}");

// OPCIÓN B: filtrar por FECHORA_INI_VIAJE (inicio de viaje), no por FECHA_HORA_TRACK.
// Así un viaje que cruza medianoche entra COMPLETO en la corrida de su día de inicio (no se parte).
{
    var sqlPosts = @"SELECT PLACA, IMEI_GPS, RUTA, SENTIDO, LATITUD, LONGITUD, VELOCIDAD,
                            FECHA_HORA_TRACK, FECHORA_INI_VIAJE, DNI_CONDUCTOR, FECHA_REGISTRO
                     FROM SICM_VEHICULO_TRANSMISIONES
                     WHERE FECHORA_INI_VIAJE >= TO_DATE(:f,'YYYY-MM-DD')
                       AND FECHORA_INI_VIAJE <  TO_DATE(:f,'YYYY-MM-DD') + 1 "
                  + (rutaFilter != null ? "AND RUTA = :r " : "")
                  + "ORDER BY PLACA, FECHA_HORA_TRACK";
    using var cmd = new OracleCommand(sqlPosts, con) { BindByName = true, FetchSize = 1 << 20 };
    cmd.Parameters.Add("f", OracleDbType.Varchar2).Value = fecha;
    if (rutaFilter != null) cmd.Parameters.Add("r", OracleDbType.Varchar2).Value = rutaFilter;
    using var rd = cmd.ExecuteReader(CommandBehavior.SequentialAccess);
    while (rd.Read())
    {
        var placa = rd.GetString(0)?.Trim();
        var imei = rd.IsDBNull(1) ? "" : rd.GetString(1).Trim();
        var ruta = rd.IsDBNull(2) ? null : rd.GetValue(2).ToString().Trim();
        var sentido = rd.IsDBNull(3) ? "" : rd.GetValue(3).ToString().Trim();
        double lat = Convert.ToDouble(rd.GetValue(4), CultureInfo.InvariantCulture);
        double lon = Convert.ToDouble(rd.GetValue(5), CultureInfo.InvariantCulture);
        double vel = rd.IsDBNull(6) ? 0 : Convert.ToDouble(rd.GetValue(6), CultureInfo.InvariantCulture);
        DateTime fhTrack = rd.GetDateTime(7);
        DateTime fhIni = rd.IsDBNull(8) ? fhTrack : rd.GetDateTime(8);
        var conductor = rd.IsDBNull(9) ? null : rd.GetString(9).Trim();
        DateTime? fhRegistro = rd.IsDBNull(10) ? (DateTime?)null : rd.GetDateTime(10);
        ProcesarFila(placa, imei, ruta, sentido, lat, lon, vel, fhTrack, fhIni, conductor, fhRegistro);
    }
}
if (st != null) EmitServicio(st);
FlushSvc(con, svcBuf, true); FlushTrz(con, trzBuf, true);

Console.WriteLine($"\n== FIN == posteos:{totalPosts:N0} servicios:{totalServ:N0} trazas:{totalTrz:N0} kmTotal:{kmGlobal:F1}");

// Bitácora de carga: marcar OK con métricas (cuadre 'S' garantizado por construcción)
CargaLogFin(con, fechaDate, "OK", totalPosts, totalServ, totalTrz, kmGlobal, "S", null);
Console.WriteLine("Bitácora SICM_KM_CARGA actualizada: OK");

// DU N.° 007-2026 / META - Lima y Callao: verificar si la bolsa del dia (solo viajes
// programados) alcanza contra el saldo disponible del presupuesto total. El dia queda
// completamente procesado igual -- solo se marca ESTADO='PENDIENTE' (en vez de 'OK') si
// no alcanza, para que quede visible que ese dia necesita prorrateo/revision manual.
VerificarPresupuestoDia(con, fechaDate);
}
catch (Exception ex)
{
    // Falla a mitad del proceso: marcar la carga ERROR con el detalle en MENSAJE (auditoria/diagnostico).
    Console.WriteLine("\n== ERROR == " + ex.Message);
    try { CargaLogFin(con, fechaDate, "ERROR", totalPosts, totalServ, totalTrz, kmGlobal, "N", ex.ToString()); } catch { }
    Environment.Exit(1);
}

return 0;

// ---------------- helpers ----------------
// Procesa una fila de posteo ya extraida del DataReader. Separada del bucle de lectura solo por
// claridad: la logica de negocio es exactamente la que estaba en linea dentro del while.
void ProcesarFila(string placa, string imei, string ruta, string sentido, double lat, double lon, double vel,
    DateTime fhTrack, DateTime fhIni, string conductor, DateTime? fhRegistro)
{
    totalPosts++;
    if (string.IsNullOrEmpty(ruta)) return;

    // cambio de placa -> cerrar viaje anterior
    if (placa != curPlaca)
    {
        if (st != null) EmitServicio(st);
        curPlaca = placa; st = null;
    }

    long tsIni = new DateTimeOffset(DateTime.SpecifyKind(fhIni, DateTimeKind.Local)).ToUnixTimeMilliseconds();

    // control de viaje por tsinitialtrip (monotono)
    if (st != null)
    {
        if (tsIni < st.TsIni) return;             // trama vieja -> ignorar
        if (tsIni > st.TsIni) { EmitServicio(st); st = null; } // viaje nuevo
    }

    double dist = MinDistCorredor(geo, ruta, lat, lon);
    bool dentro = dist <= BUFFER_M;

    if (st == null)
    {
        // primera trama del viaje: NO se clasifica aun; el sentido del viaje se decide
        // con la mayoria de las primeras SENTIDO_MUESTRA tramas (empate -> 1ra trama).
        st = new TripState
        {
            IdServicio = ++idServicio, Placa = placa, Imei = imei, Ruta = ruta,
            SentidoPrimera = MapSentido(sentido), Sentido = MapSentido(sentido),
            Conductor = conductor, TsIni = tsIni, HoraInicio = fhIni,
            Pending = new()
        };
        AddPending(st, fhTrack, lat, lon, vel, dentro, dist, fhRegistro, MapSentido(sentido));
        return;
    }

    if (!st.SentidoDecidido)
    {
        // Aun juntando las primeras SENTIDO_MUESTRA tramas para decidir el sentido del viaje
        AddPending(st, fhTrack, lat, lon, vel, dentro, dist, fhRegistro, MapSentido(sentido));
        if (st.Pending.Count >= SENTIDO_MUESTRA) DecidirSentidoYClasificar(st);
        return;
    }

    // Sentido ya decidido -> clasificar la trama directamente
    ClasificarTrama(st, fhTrack, lat, lon, vel, dentro, dist, fhRegistro, MapSentido(sentido));

    if (totalPosts % 200000 == 0)
        Console.WriteLine($"  posteos: {totalPosts:N0} | servicios: {totalServ:N0} | trazas: {totalTrz:N0}");
}

// Bitácora + CANDADO de corrida. Devuelve null si tomó el día, o el motivo por el que NO debe seguir.
//
// Por qué existe el candado (incidente 2026-09-08, día 07-set): dos instancias de _recalc corrieron
// a la vez sobre el mismo día. Los IDs se asignan con SELECT MAX(...)+1 en memoria (no con secuencia),
// así que la segunda reventó con ORA-00001 (PK_KM_SERVICIO_RECALC) y dejó un log con "== ERROR ==",
// mientras la otra terminaba OK 11 minutos después. Ese log hizo reprocesar un día que estaba bien, y
// como BorrarDia borra el día entero antes de recalcular, cada reproceso fallido dejó el día VACÍO.
//
// Por qué se limpian las métricas: el MERGE anterior solo reseteaba ESTADO/FECHA_INICIO/FECHA_FIN/
// MENSAJE, dejando POSTEOS/SERVICIOS/TRAZAS/KM_TOTAL/CUADRA de la corrida anterior. Resultado: el día
// quedaba vacío en las tablas pero la bitácora seguía mostrando KM_TOTAL y CUADRA='S' de la corrida
// buena -- un día sin una sola fila que se leía como correcto.
string CargaLogInicio(OracleConnection c, DateTime dia, bool force, bool forceLock)
{
    // 1) Asegurar que exista la fila del día. Se inserta con FECHA_INICIO NULL a propósito: así el
    //    candado de abajo la reconoce como libre y la toma en el mismo arranque.
    using (var ins = new OracleCommand(@"MERGE INTO SICM_KM_CARGA t
        USING (SELECT :d DIA FROM dual) s ON (t.DIA = s.DIA)
        WHEN NOT MATCHED THEN INSERT (DIA,ESTADO) VALUES (:d,'EN_PROCESO')", c)
    { BindByName = true })
    { ins.Parameters.Add("d", OracleDbType.Date).Value = dia; ins.ExecuteNonQuery(); }

    // 2) Candado: UPDATE condicional. Es atómico (bloqueo de fila de Oracle), así que si dos
    //    instancias compiten por el mismo día, exactamente una afecta 1 fila y la otra afecta 0.
    //    - Día EN_PROCESO reciente  -> hay otra corrida viva: no se toma (salvo --force-lock).
    //    - Día ya en OK             -> no se toma (salvo --force), para no destruir un día bueno.
    //    Ventana de 6 h: una corrida normal tarda ~1-2 h; pasada la ventana se asume proceso muerto.
    string cond = forceLock
        ? "1=1"
        : "(FECHA_INICIO IS NULL OR ESTADO <> 'EN_PROCESO' OR FECHA_INICIO < SYSTIMESTAMP - INTERVAL '6' HOUR)";
    string sql = @"UPDATE SICM_KM_CARGA
        SET ESTADO='EN_PROCESO', FECHA_INICIO=SYSTIMESTAMP, FECHA_FIN=NULL, MENSAJE=NULL,
            POSTEOS=NULL, SERVICIOS=NULL, TRAZAS=NULL, KM_TOTAL=NULL, CUADRA=NULL,
            FLAG_PRESUPUESTO_ALCANZA=NULL
        WHERE DIA=:d AND " + cond
        // 'PENDIENTE' (presupuesto que no alcanza, ver VerificarPresupuestoDia) es un dia COMPLETAMENTE
        // calculado, solo marcado para revision manual -- se protege igual que 'OK'.
        + (force ? "" : " AND NVL(ESTADO,'X') NOT IN ('OK','PENDIENTE')");
    int filas;
    using (var up = new OracleCommand(sql, c) { BindByName = true })
    {
        up.Parameters.Add("d", OracleDbType.Date).Value = dia;
        filas = up.ExecuteNonQuery();
    }
    using (var cm = new OracleCommand("COMMIT", c)) cm.ExecuteNonQuery();
    if (filas == 1) return null;

    // 3) No se pudo tomar el día: leer el estado real para explicar por qué, con el dato accionable.
    // Nota: SICM_KM_CARGA en PROD no tiene las columnas INTENTOS/USUARIO/HOST que sí están en el DDL
    // de DEV (_dbtool/create_carga_dev.sql) -- por eso aquí no se leen ni se escriben.
    using (var q = new OracleCommand(@"SELECT ESTADO, FECHA_INICIO,
               ROUND((CAST(SYSTIMESTAMP AS DATE) - CAST(FECHA_INICIO AS DATE)) * 24, 1) HORAS
        FROM SICM_KM_CARGA WHERE DIA=:d", c) { BindByName = true })
    {
        q.Parameters.Add("d", OracleDbType.Date).Value = dia;
        using var rd = q.ExecuteReader();
        if (!rd.Read()) return "no se pudo leer SICM_KM_CARGA para el día.";
        string est = rd.IsDBNull(0) ? "?" : rd.GetString(0);
        string ini = rd.IsDBNull(1) ? "?" : rd.GetDateTime(1).ToString("yyyy-MM-dd HH:mm:ss");
        string hrs = rd.IsDBNull(2) ? "?" : rd.GetValue(2).ToString();

        if (est == "OK" || est == "PENDIENTE")
            return $"el día ya está calculado (ESTADO={est}, desde {ini}). NO se borró nada.\n"
                 + $"   Si de verdad quieres recalcularlo (BorrarDia elimina el día entero antes), repite con --force.";
        return $"hay otra corrida EN_PROCESO sobre este mismo día. NO se borró nada.\n"
             + $"   Arrancó {ini} (hace {hrs} h).\n"
             + $"   Si esa corrida murió y quieres destrabar el día, repite con --force-lock.\n"
             + $"   OJO: no uses --force-lock si esa corrida sigue viva -- dos instancias sobre el mismo\n"
             + $"   día chocan en el PK (los IDs salen de MAX(...)+1, no de una secuencia).";
    }
}
void CargaLogFin(OracleConnection c, DateTime dia, string estado, long posteos, long serv, long trz, double km, string cuadra, string mensaje)
{
    using var cmd = new OracleCommand(@"UPDATE SICM_KM_CARGA SET ESTADO=:e, FECHA_FIN=SYSTIMESTAMP,
        POSTEOS=:p, SERVICIOS=:s, TRAZAS=:t, KM_TOTAL=:km, CUADRA=:cu, MENSAJE=:m WHERE DIA=:d", c)
    { BindByName = true };
    cmd.Parameters.Add("e", OracleDbType.Varchar2).Value = estado;
    cmd.Parameters.Add("p", OracleDbType.Int64).Value = posteos;
    cmd.Parameters.Add("s", OracleDbType.Int64).Value = serv;
    cmd.Parameters.Add("t", OracleDbType.Int64).Value = trz;
    cmd.Parameters.Add("km", OracleDbType.Decimal).Value = Math.Round(km, 2);
    cmd.Parameters.Add("cu", OracleDbType.Varchar2).Value = (object)cuadra ?? DBNull.Value;
    cmd.Parameters.Add("m", OracleDbType.Varchar2).Value = mensaje == null ? (object)DBNull.Value : (mensaje.Length > 500 ? mensaje.Substring(0, 500) : mensaje);
    cmd.Parameters.Add("d", OracleDbType.Date).Value = dia;
    cmd.ExecuteNonQuery();
    using var cm = new OracleCommand("COMMIT", c); cm.ExecuteNonQuery();
}
void VerificarPresupuestoDia(OracleConnection c, DateTime dia)
{
    // Monto ejecutado ACUMULADO desde el inicio del ciclo DU 007-2026 (16-ago-2026) hasta el
    // dia recien procesado (incluido) -- consulta tal cual la definio el usuario, no un calculo
    // por dia: solo viajes validos, programados y con tramas reales cuentan contra el presupuesto.
    double montoEjecutado;
    using (var cmd = new OracleCommand(@"SELECT NVL(SUM(MONTO_COMERCIAL_APROBADO + MONTO_ADICIONAL_APROBADO),0) AS MONTO_A_PAGAR
        FROM SICM_KM_SERVICIO_RECALC
        WHERE FECHA_SERVICIO >= TO_DATE('16/08/2026','DD/MM/YYYY')
          AND NVL(TRAMAS_TOTAL,0) > 0
          AND FLAG_PROGRAMADO = 1
          AND ID_ESTADO = 2", c))
    { montoEjecutado = Convert.ToDouble(cmd.ExecuteScalar(), CultureInfo.InvariantCulture); }

    // Presupuesto total: la fila mas reciente de SICM_META_PRESUPUESTO (permite ampliar el
    // presupuesto en el futuro con un INSERT nuevo, sin tener que hacer UPDATE).
    double montoTotal = 0;
    using (var cmd = new OracleCommand("SELECT MONTO_TOTAL FROM SICM_META_PRESUPUESTO ORDER BY ID_PRESUPUESTO DESC FETCH FIRST 1 ROW ONLY", c))
    { var r = cmd.ExecuteScalar(); montoTotal = r == null ? 0 : Convert.ToDouble(r, CultureInfo.InvariantCulture); }

    bool alcanza = montoEjecutado <= montoTotal;

    using (var cmd = new OracleCommand("UPDATE SICM_KM_CARGA SET FLAG_PRESUPUESTO_ALCANZA = :f WHERE DIA = :d", c) { BindByName = true })
    {
        cmd.Parameters.Add("f", OracleDbType.Int32).Value = alcanza ? 1 : 0;
        cmd.Parameters.Add("d", OracleDbType.Date).Value = dia;
        cmd.ExecuteNonQuery();
    }

    if (!alcanza)
    {
        string msg = $"Presupuesto DU 007-2026: ejecutado acumulado S/ {montoEjecutado:N2} supera el total asignado S/ {montoTotal:N2}. Requiere prorrateo/revision.";
        using var cmd = new OracleCommand("UPDATE SICM_KM_CARGA SET ESTADO='PENDIENTE', MENSAJE=:m WHERE DIA=:d", c) { BindByName = true };
        cmd.Parameters.Add("m", OracleDbType.Varchar2).Value = msg.Length > 500 ? msg.Substring(0, 500) : msg;
        cmd.Parameters.Add("d", OracleDbType.Date).Value = dia;
        cmd.ExecuteNonQuery();
        Console.WriteLine($"AVISO: {msg} -> ESTADO=PENDIENTE");
    }
    using (var cm = new OracleCommand("COMMIT", c)) cm.ExecuteNonQuery();
    Console.WriteLine($"Presupuesto DU 007-2026: ejecutado=S/{montoEjecutado:N2} total=S/{montoTotal:N2} -> {(alcanza ? "OK (FLAG_PRESUPUESTO_ALCANZA=1)" : "PENDIENTE (FLAG_PRESUPUESTO_ALCANZA=0)")}");
}
void BorrarDia(OracleConnection c, DateTime dia)
{
    // Si el dia no tiene servicios no hay nada que borrar: se evita el DELETE de trazas, que por
    // estadisticas desactualizadas de SICM_KM_TRAZA_RECALC (num_rows=0) recorre la tabla completa
    // (~434 GB, ~29 min) aunque no borre ninguna fila. Medido en PROD el 16-nov-2026.
    int serviciosDia;
    using (var q = new OracleCommand("SELECT COUNT(*) FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO = :d", c) { BindByName = true })
    { q.Parameters.Add("d", OracleDbType.Date).Value = dia; serviciosDia = Convert.ToInt32(q.ExecuteScalar()); }
    if (serviciosDia == 0)
    {
        Console.WriteLine($"Día {dia:yyyy-MM-dd} sin servicios en _RECALC: nada que borrar.");
        return;
    }
    using (var d1 = new OracleCommand(@"DELETE FROM SICM_KM_TRAZA_RECALC WHERE ID_SERVICIO IN
        (SELECT ID_SERVICIO FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO = :d)", c) { BindByName = true })
    { d1.Parameters.Add("d", OracleDbType.Date).Value = dia; d1.ExecuteNonQuery(); }
    using (var d2 = new OracleCommand("DELETE FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO = :d", c) { BindByName = true })
    { d2.Parameters.Add("d", OracleDbType.Date).Value = dia; d2.ExecuteNonQuery(); }
    using var cm = new OracleCommand("COMMIT", c); cm.ExecuteNonQuery();
    Console.WriteLine($"Día {dia:yyyy-MM-dd} borrado de _RECALC (idempotente).");
}
void EmitServicio(TripState s)
{
    // Viaje con < SENTIDO_MUESTRA tramas: aun no se decidio el sentido -> decidir y clasificar lo pendiente.
    if (!s.SentidoDecidido) DecidirSentidoYClasificar(s);

    // OPCION 2: descartar viajes basura de 1 trama / 0 km (churn de tsinitialtrip)
    if (s.Tramas <= 1) return;

    totalServ++; kmGlobal += s.Km; totalTrz += s.Trazas.Count;
    // Contadores de cabecera = sobre las FILAS reales del detalle (post-compactacion) para que cabecera == detalle.
    int filas = s.Trazas.Count, enRuta = 0, fuera = 0, desc = 0;
    foreach (var r in s.Trazas)
    {
        if ((int)r[10] == 1) enRuta++; else fuera++;   // [10] DENTRO_BUFFER
        if ((int)r[14] == 0) desc++;                   // [14] CONTABILIZADO
    }
    double pct = filas > 0 ? Math.Round((double)enRuta / filas * 100, 2) : 0;
    object ruc = rutaRuc.TryGetValue(s.Ruta, out var rr) ? rr : (object)DBNull.Value;
    bool tieneProgramacion = programacion.TryGetValue(s.Placa.ToUpperInvariant(), out var fechaRegProg);
    // Ficha tecnica (largo de ruta) congelada AQUI, al momento del calculo -- ver reglas.md seccion 9.
    // Evita que un cambio posterior en TR_EMPRESA_RUTA (otro sistema, via dblink) altere el KM ya calculado.
    longitudRuta.TryGetValue(s.Ruta, out var longitudes);
    double kmRutaSentido = s.Sentido == "I" ? longitudes.ida : longitudes.vuelta;
    double kmComercialesAprobado = Math.Round(s.Km,3) > kmRutaSentido + 2
        ? Math.Round(kmRutaSentido + 2, 2)
        : Math.Round(s.Km,3);
    // DU N.° 007-2026 / META - Lima y Callao: monto reconocido por viaje = km aprobado x tarifa
    // segun carroceria del vehiculo. NULL si el vehiculo no tiene carroceria reconocida (no se
    // inventa una tarifa por defecto) -- distinto de 0, que significaria "cero soles".
    object montoComercialAprobado = (carroceria.TryGetValue(s.Placa.ToUpperInvariant(), out var tipoCarroceria)
            && tarifas.TryGetValue(tipoCarroceria, out var pagoPorKm))
        ? Math.Round(kmComercialesAprobado * pagoPorKm, 2)
        : (object)DBNull.Value;
    // DU N.° 007-2026 / META - Lima y Callao: viaje 100% antes de la Franja Horaria (03:00) ->
    // se guarda igual (auditoria) pero con ID_ESTADO=0, para que los reportes que filtran
    // ID_ESTADO=2 dejen de contarlo como servicio valido. No aplica en regimen transitorio
    // (antes de FECHA_INICIO_FRANJA_HORARIA) ni a viajes con algo de recorrido dentro de franja.
    bool aplicaFranjaDia = fechaDate >= FECHA_INICIO_FRANJA_HORARIA;
    int idEstado = (aplicaFranjaDia && s.HoraInicio.TimeOfDay < FRANJA_INICIO && s.HoraUltima.TimeOfDay < FRANJA_INICIO)
        ? 0 : 2;
    svcBuf.Add(new object[]{
        s.IdServicio, s.Placa, s.Imei, s.Ruta, s.Sentido, ruc,
        (object)s.Conductor ?? DBNull.Value, s.TsIni, s.HoraInicio.Date, s.HoraInicio, s.HoraUltima,
        Math.Round(s.Km,3), Math.Round(s.KmHav,3), pct, filas, enRuta, fuera, desc, s.Tramas,
        tieneProgramacion ? 1 : 0, (object)fechaRegProg ?? DBNull.Value,
        longitudes.ida, longitudes.vuelta, kmComercialesAprobado, idEstado, montoComercialAprobado,
        (object)tipoCarroceria ?? DBNull.Value
    });
    trzBuf.AddRange(s.Trazas);
    // FK traza->servicio: insertar SIEMPRE servicios (padre) antes que trazas (hijo)
    if (svcBuf.Count >= 1000 || trzBuf.Count >= 5000)
    {
        FlushSvc(con, svcBuf, false);
        FlushTrz(con, trzBuf, false);
    }
}
// Bufferea una trama mientras se decide el sentido del viaje (primeras SENTIDO_MUESTRA) y cuenta I/V.
void AddPending(TripState st, DateTime fh, double lat, double lon, double vel, bool dentro, double dist, DateTime? fhReg, string sentMapped)
{
    st.Pending.Add((fh, lat, lon, vel, dentro, dist, fhReg, sentMapped));
    if (sentMapped == "I") st.CntI++;
    else if (sentMapped == "V") st.CntV++;
}

// Decide el sentido del viaje por mayoria simple (>50%) de las primeras tramas; empate -> sentido de la 1ra.
// Luego clasifica todas las tramas bufferadas en orden.
void DecidirSentidoYClasificar(TripState st)
{
    if (st.SentidoDecidido) return;
    st.Sentido = st.CntV > st.CntI ? "V" : (st.CntI > st.CntV ? "I" : st.SentidoPrimera);
    st.SentidoDecidido = true;
    foreach (var p in st.Pending)
        ClasificarTrama(st, p.fh, p.lat, p.lon, p.vel, p.dentro, p.dist, p.fhReg, p.sent);
    st.Pending = null; // liberar memoria
}

// Clasifica UNA trama (usa st.Sentido ya decidido). La 1ra fila del viaje es el ancla (INICIO_VIAJE).
void ClasificarTrama(TripState st, DateTime fhTrack, double lat, double lon, double vel, bool dentro, double dist, DateTime? fhRegistro, string sentMapped)
{
    // DU N.° 007-2026 / META - Lima y Callao: Franja Horaria de Contabilizacion (03:00-23:59:59).
    // Antes de FECHA_INICIO_FRANJA_HORARIA (regimen transitorio DU 006) no se aplica -> dentroFranja
    // queda siempre true y este bloque no afecta nada de lo ya corrido 16->22-ago-2026.
    bool aplicaFranja = fechaDate >= FECHA_INICIO_FRANJA_HORARIA;
    // Debe ser el MISMO dia calendario que se esta procesando (no solo la hora del reloj):
    // sin esto, una trama de un dia posterior con hora "de dia" (ej. 10am del dia siguiente)
    // pasaria el filtro solo por casualidad horaria, violando el corte por dia calendario.
    bool dentroFranja = !aplicaFranja
        || (fhTrack.Date == fechaDate.Date && fhTrack.TimeOfDay >= FRANJA_INICIO && fhTrack.TimeOfDay <= FRANJA_FIN);

    // Ancla: primera fila del viaje (aun no hay trazas escritas)
    if (st.Trazas.Count == 0)
    {
        st.Tramas++;
        st.HoraUltima = fhTrack; st.UltLat = lat; st.UltLon = lon; st.UltDentro = dentro; st.UltEnFranja = dentroFranja;
        string motivoInicio = !dentroFranja ? "INICIO_FUERA_FRANJA_HORARIA" : (dentro ? "INICIO_VIAJE" : "INICIO_FUERA_BUFFER");
        AddTraza(st, fhTrack, lat, lon, vel, dentro, dist, 0, false, motivoInicio, fhRegistro, sentMapped);
        return;
    }

    double delayMin = fhRegistro.HasValue ? (fhRegistro.Value - fhTrack).TotalMinutes : 0;
    bool sameInstant = (fhTrack == st.HoraUltima);                   // mismo instante GPS reenviado (duplicado)

    st.Tramas++;                                                     // todo posteo cuenta (POSTEOS_TOTAL / conciliacion)
    double hav = Haversine(st.UltLat, st.UltLon, lat, lon);          // movimiento desde la ultima fila escrita

    // Reglas FLEXIBILIZADAS: ya NO existe GAP de tiempo (5 min) ni salto dinamico por velocidad.
    // El cambio de sentido tampoco descarta (se contabiliza; el sentido solo define la cabecera).
    // Unico filtro de salto: la distancia entre punto y punto no debe superar SALTO_MAX_KM (1 km).
    double kmTramo = 0; bool contab = false; string motivo = null;
    if      (delayMin > DELAY_MAX_MIN)   { motivo = "DELAY_REGISTRO";  }
    else if (!dentroFranja)              { motivo = "FUERA_FRANJA_HORARIA"; } // DU 007-2026: fuera de 03:00-23:59
    else if (!st.UltEnFranja)            { motivo = "REENTRADA_FRANJA"; }     // primer tramo de vuelta a la franja: no se acredita
    else if (!dentro)                    { motivo = "FUERA_BUFFER";    }
    else if (!st.UltDentro)              { motivo = "REENTRADA";       }
    else if (hav > SALTO_MAX_KM)         { motivo = "SALTO_DISTANCIA"; } // salto: > 1 km entre puntos
    else if (hav < MIN_KM && vel == 0)   { motivo = "VELOCIDAD_CERO";  }
    else                                 { kmTramo = hav; contab = true; }

    // compactacion (reduce ruido SIN tocar el KM)
    bool compactable = motivo == "VELOCIDAD_CERO" || motivo == "FUERA_BUFFER" || motivo == "FUERA_FRANJA_HORARIA";
    bool mergeParada = compactable && motivo == st.LastRowMotivo && hav < MIN_KM;
    if ((sameInstant || mergeParada) && st.Trazas.Count > 0)
    {
        var last = st.Trazas[st.Trazas.Count - 1];
        last[19] = (int)last[19] + 1;     // TRAMAS_AGRUPADAS++
        last[20] = fhTrack;               // FECHA_HORA_FIN
        st.HoraUltima = fhTrack;
        return;
    }

    if (contab) st.Km += kmTramo;
    st.KmHav += hav;
    st.HoraUltima = fhTrack; st.UltLat = lat; st.UltLon = lon; st.UltDentro = dentro; st.UltEnFranja = dentroFranja;
    st.LastRowMotivo = contab ? null : motivo;
    AddTraza(st, fhTrack, lat, lon, vel, dentro, dist, kmTramo, contab, motivo, fhRegistro, sentMapped);
}

void AddTraza(TripState s, DateTime fh, double lat, double lon, double vel, bool dentro, double dist, double kmTramo, bool contab, string motivo, DateTime? fhRecepcion, string sentidoTrama)
{
    double distStore = Math.Round(Math.Min(dist, 999999.99), 2);   // cap NUMBER(8,2)
    double velStore = Math.Round(Math.Min(Math.Max(vel, 0), 9999.9), 1); // cap NUMBER(5,1)
    s.Trazas.Add(new object[]{
        ++idTraza, s.IdServicio, s.Placa, s.Imei, s.Ruta, s.Sentido, fh,
        Math.Round(lat,7), Math.Round(lon,7), velStore,
        dentro?1:0, distStore, Math.Round(kmTramo,5), Math.Round(s.Km,3),
        contab?1:0, (object)motivo ?? DBNull.Value, s.TsIni,
        fhRecepcion.HasValue ? (object)fhRecepcion.Value : DBNull.Value,  // [17] FECHA_HORA_RECEPCION_TRAMA (respaldo del delay)
        (object)sentidoTrama ?? DBNull.Value,  // [18] SENTIDO_TRAMA (sentido real reportado por la trama; vs SENTIDO=despacho)
        1,                                     // [19] TRAMAS_AGRUPADAS (posteos que resume esta fila; sube al compactar)
        (object)fh                             // [20] FECHA_HORA_FIN (= track; se extiende al compactar paradas)
    });
}

string MapSentido(string s) => s switch { "0" => "I", "1" => "V", _ => s ?? "" };

long CellKey(double lat, double lon)
{
    long cx = (long)Math.Floor(lat / CELL) + 1000000;
    long cy = (long)Math.Floor(lon / CELL) + 1000000;
    return cx * 4000000L + cy;
}
double MinDistCorredor(Dictionary<string, Dictionary<long, List<(double lat, double lon)>>> g, string ruta, double lat, double lon)
{
    if (!g.TryGetValue(ruta, out var grid)) return double.MaxValue;
    long bcx = (long)Math.Floor(lat / CELL), bcy = (long)Math.Floor(lon / CELL);
    double min = double.MaxValue;
    for (long dx = -1; dx <= 1; dx++)
        for (long dy = -1; dy <= 1; dy++)
        {
            long key = (bcx + dx + 1000000) * 4000000L + (bcy + dy + 1000000);
            if (!grid.TryGetValue(key, out var lst)) continue;
            foreach (var p in lst)
            {
                double d = Haversine(lat, lon, p.lat, p.lon) * 1000.0;
                if (d < min) min = d;
            }
        }
    return min;
}
double Haversine(double la1, double lo1, double la2, double lo2)
{
    const double R = 6371.0, D = Math.PI / 180.0;
    double dla = (la2 - la1) * D, dlo = (lo2 - lo1) * D;
    double a = Math.Sin(dla/2)*Math.Sin(dla/2) + Math.Cos(la1*D)*Math.Cos(la2*D)*Math.Sin(dlo/2)*Math.Sin(dlo/2);
    return R * 2 * Math.Asin(Math.Sqrt(a));
}

void CrearTablasRecalc(OracleConnection c)
{
    foreach (var t in new[] { "SICM_KM_SERVICIO", "SICM_KM_TRAZA" })
    {
        var rt = t + "_RECALC";
        bool exists;
        using (var ck = new OracleCommand("SELECT COUNT(*) FROM user_tables WHERE table_name=:t", c))
        { ck.Parameters.Add("t", OracleDbType.Varchar2).Value = rt; exists = Convert.ToInt32(ck.ExecuteScalar()) > 0; }
        if (exists) { Console.WriteLine($"  {rt} ya existe."); continue; }
        using var cr = new OracleCommand($"CREATE TABLE {rt} AS SELECT * FROM {t} WHERE 1=0", c);
        cr.ExecuteNonQuery();
        Console.WriteLine($"  {rt} creada (estructura copiada, sin datos).");
    }
}

void FlushSvc(OracleConnection c, List<object[]> buf, bool final)
{
    if (buf.Count == 0) return;
    int n = buf.Count;
    using var cmd = new OracleCommand(@"INSERT INTO SICM_KM_SERVICIO_RECALC
        (ID_SERVICIO,PLACA,IMEI,CODIGO_RUTA,SENTIDO,RUC_EMPRESA,DNI_CONDUCTOR,TSINITIALTRIP,
         FECHA_SERVICIO,HORA_INICIO,HORA_FIN,KM_COMERCIALES,KM_TOTALES_HAVERSINE,PORCENTAJE_EN_RUTA,
         TRAMAS_TOTAL,TRAMAS_EN_RUTA,TRAMAS_FUERA_RUTA,TRAMAS_DESCARTADAS,POSTEOS_TOTAL,ID_ESTADO,RESULTADO_SERVICIO,
         SENTIDO_CORREGIDO,FECHA_REGISTRO,FLAG_PROGRAMADO,FECHA_PROGRAMACION_REGISTRO,
         LONGITUD_IDA_REGISTRO,LONGITUD_VUELTA_REGISTRO,KM_COMERCIALES_APROBADO,MONTO_COMERCIAL_APROBADO,
         CARROCERIA_SUBSIDIO_REGISTRO)
        VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11,:12,:13,:14,:15,:16,:17,:18,:19,:25,'RECALC',0,SYSTIMESTAMP,:20,:21,:22,:23,:24,:26,:27)", c)
    { BindByName = false, ArrayBindCount = n };
    cmd.Parameters.Add(":1", OracleDbType.Int64, Col(buf,0), ParameterDirection.Input);
    cmd.Parameters.Add(":2", OracleDbType.Varchar2, Col(buf,1), ParameterDirection.Input);
    cmd.Parameters.Add(":3", OracleDbType.Varchar2, Col(buf,2), ParameterDirection.Input);
    cmd.Parameters.Add(":4", OracleDbType.Varchar2, Col(buf,3), ParameterDirection.Input);
    cmd.Parameters.Add(":5", OracleDbType.Varchar2, Col(buf,4), ParameterDirection.Input);
    cmd.Parameters.Add(":6", OracleDbType.Varchar2, Col(buf,5), ParameterDirection.Input);
    cmd.Parameters.Add(":7", OracleDbType.Varchar2, Col(buf,6), ParameterDirection.Input);
    cmd.Parameters.Add(":8", OracleDbType.Int64, Col(buf,7), ParameterDirection.Input);
    cmd.Parameters.Add(":9", OracleDbType.Date, Col(buf,8), ParameterDirection.Input);
    cmd.Parameters.Add(":10", OracleDbType.Date, Col(buf,9), ParameterDirection.Input);
    cmd.Parameters.Add(":11", OracleDbType.Date, Col(buf,10), ParameterDirection.Input);
    cmd.Parameters.Add(":12", OracleDbType.Decimal, Col(buf,11), ParameterDirection.Input);
    cmd.Parameters.Add(":13", OracleDbType.Decimal, Col(buf,12), ParameterDirection.Input);
    cmd.Parameters.Add(":14", OracleDbType.Decimal, Col(buf,13), ParameterDirection.Input);
    cmd.Parameters.Add(":15", OracleDbType.Int32, Col(buf,14), ParameterDirection.Input);
    cmd.Parameters.Add(":16", OracleDbType.Int32, Col(buf,15), ParameterDirection.Input);
    cmd.Parameters.Add(":17", OracleDbType.Int32, Col(buf,16), ParameterDirection.Input);
    cmd.Parameters.Add(":18", OracleDbType.Int32, Col(buf,17), ParameterDirection.Input);
    cmd.Parameters.Add(":19", OracleDbType.Int32, Col(buf,18), ParameterDirection.Input);
    // NOTA: BindByName=false -> el orden de Add() debe coincidir con el orden de APARICION
    // de los ":N" en el texto del SQL (no con el numero literal). :25 (ID_ESTADO) aparece en
    // el SQL justo despues de :19 (antes de los literales 'RECALC',0,SYSTIMESTAMP), por eso
    // su Add() va aqui y no al final.
    cmd.Parameters.Add(":25", OracleDbType.Int32, Col(buf,24), ParameterDirection.Input);
    cmd.Parameters.Add(":20", OracleDbType.Int32, Col(buf,19), ParameterDirection.Input);
    cmd.Parameters.Add(":21", OracleDbType.Date, Col(buf,20), ParameterDirection.Input);
    cmd.Parameters.Add(":22", OracleDbType.Decimal, Col(buf,21), ParameterDirection.Input);
    cmd.Parameters.Add(":23", OracleDbType.Decimal, Col(buf,22), ParameterDirection.Input);
    cmd.Parameters.Add(":24", OracleDbType.Decimal, Col(buf,23), ParameterDirection.Input);
    cmd.Parameters.Add(":26", OracleDbType.Decimal, Col(buf,25), ParameterDirection.Input);
    cmd.Parameters.Add(":27", OracleDbType.Varchar2, Col(buf,26), ParameterDirection.Input);
    cmd.ExecuteNonQuery();
    using (var cm = new OracleCommand("COMMIT", c)) cm.ExecuteNonQuery();
    buf.Clear();
}
void FlushTrz(OracleConnection c, List<object[]> buf, bool final)
{
    if (buf.Count == 0) return;
    int n = buf.Count;
    using var cmd = new OracleCommand(@"INSERT INTO SICM_KM_TRAZA_RECALC
        (ID,ID_SERVICIO,PLACA,IMEI,CODIGO_RUTA,SENTIDO,FECHA_HORA,LATITUD,LONGITUD,VELOCIDAD,
         DENTRO_BUFFER,DISTANCIA_RUTA,FRACCION_RUTA,KM_TRAMO,KM_ACUMULADO,CONTABILIZADO,MOTIVO_DESCARTE,TSINITIALTRIP,
         FECHA_HORA_RECEPCION_TRAMA,SENTIDO_TRAMA,TRAMAS_AGRUPADAS,FECHA_HORA_FIN,FECHA_REGISTRO)
        VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11,:12,0,:13,:14,:15,:16,:17,:18,:19,:20,:21,SYSTIMESTAMP)", c)
    { BindByName = false, ArrayBindCount = n };
    cmd.Parameters.Add(":1", OracleDbType.Int64, Col(buf,0), ParameterDirection.Input);
    cmd.Parameters.Add(":2", OracleDbType.Int64, Col(buf,1), ParameterDirection.Input);
    cmd.Parameters.Add(":3", OracleDbType.Varchar2, Col(buf,2), ParameterDirection.Input);
    cmd.Parameters.Add(":4", OracleDbType.Varchar2, Col(buf,3), ParameterDirection.Input);
    cmd.Parameters.Add(":5", OracleDbType.Varchar2, Col(buf,4), ParameterDirection.Input);
    cmd.Parameters.Add(":6", OracleDbType.Varchar2, Col(buf,5), ParameterDirection.Input);
    cmd.Parameters.Add(":7", OracleDbType.Date, Col(buf,6), ParameterDirection.Input);
    cmd.Parameters.Add(":8", OracleDbType.Decimal, Col(buf,7), ParameterDirection.Input);
    cmd.Parameters.Add(":9", OracleDbType.Decimal, Col(buf,8), ParameterDirection.Input);
    cmd.Parameters.Add(":10", OracleDbType.Decimal, Col(buf,9), ParameterDirection.Input);
    cmd.Parameters.Add(":11", OracleDbType.Int32, Col(buf,10), ParameterDirection.Input);
    cmd.Parameters.Add(":12", OracleDbType.Decimal, Col(buf,11), ParameterDirection.Input);
    cmd.Parameters.Add(":13", OracleDbType.Decimal, Col(buf,12), ParameterDirection.Input);
    cmd.Parameters.Add(":14", OracleDbType.Decimal, Col(buf,13), ParameterDirection.Input);
    cmd.Parameters.Add(":15", OracleDbType.Int32, Col(buf,14), ParameterDirection.Input);
    cmd.Parameters.Add(":16", OracleDbType.Varchar2, Col(buf,15), ParameterDirection.Input);
    cmd.Parameters.Add(":17", OracleDbType.Int64, Col(buf,16), ParameterDirection.Input);
    cmd.Parameters.Add(":18", OracleDbType.Date, Col(buf,17), ParameterDirection.Input);
    cmd.Parameters.Add(":19", OracleDbType.Varchar2, Col(buf,18), ParameterDirection.Input);
    cmd.Parameters.Add(":20", OracleDbType.Int32, Col(buf,19), ParameterDirection.Input);
    cmd.Parameters.Add(":21", OracleDbType.Date, Col(buf,20), ParameterDirection.Input);
    cmd.ExecuteNonQuery();
    using (var cm = new OracleCommand("COMMIT", c)) cm.ExecuteNonQuery();
    buf.Clear();
}
object[] Col(List<object[]> buf, int idx)
{
    var a = new object[buf.Count];
    for (int i = 0; i < buf.Count; i++) a[i] = buf[i][idx];
    return a;
}

class TripState
{
    public long IdServicio; public string Placa, Imei, Ruta, Sentido, Conductor;
    public long TsIni; public DateTime HoraInicio, HoraUltima;
    public double UltLat, UltLon; public bool UltDentro;
    public bool UltEnFranja = true;   // DU 007-2026: franja horaria (ver ClasificarTrama)
    public double Km, KmHav; public int Tramas, EnRuta, Fuera, Desc;
    public string LastRowMotivo;   // motivo de la ultima fila escrita (null si fue contabilizada) -> para compactar paradas
    // Decision diferida del sentido del viaje (mayoria de las primeras SENTIDO_MUESTRA tramas)
    public string SentidoPrimera;  // sentido de la 1ra trama (desempate)
    public bool SentidoDecidido;
    public int CntI, CntV;         // conteo de sentido en las primeras tramas
    public List<(DateTime fh, double lat, double lon, double vel, bool dentro, double dist, DateTime? fhReg, string sent)> Pending;
    public List<object[]> Trazas = new();   // trazas bufferadas del viaje (se descartan si Tramas<=1)
}
