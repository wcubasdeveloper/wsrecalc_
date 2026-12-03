using Oracle.ManagedDataAccess.Client;
using System.Data;
using System.Globalization;

// ============================================================================
// RECALC-OBSERVACION - Prototipo de validacion automatica de observaciones de KM.
// SOLO LECTURA: no hace INSERT/UPDATE/DELETE en ninguna tabla. No llama a
// PKG_SICM_DO_APROBACION.SP_ACTUALIZAR_OBSERVACION. Es un motor de recomendacion:
// aplica al CSV cargado por la empresa (SICM_KM_TRAZA_CORREGIDA) el MISMO motor
// de reglas que usa _recalc (buffer 1km al corredor oficial + desvios autorizados
// 500m, SALTO_DISTANCIA, VELOCIDAD_CERO, REENTRADA), en vez del Haversine ingenuo
// que usa hoy SP_OBTENER_KILOMETRAJE_TRAZA, para sugerir un KM_AJUSTADO objetivo.
// ============================================================================

string CS_PROD = Environment.GetEnvironmentVariable("RECALC_CS_PROD")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_PROD__)(PORT=1521))(CONNECT_DATA=(SID=__SID_PROD__)));Pooling=false;Connection Timeout=60";
string CS_DEV = Environment.GetEnvironmentVariable("RECALC_CS_DEV")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_DEV__)(PORT=1521))(CONNECT_DATA=(SID=__SID_DEV__)));Pooling=false;Connection Timeout=60";

const double BUFFER_M = 1000.0;       // corredor oficial: 1 km (identico a _recalc)
const double BUFFER_DESVIO_M = 500.0; // desvio autorizado: 500 m (identico a _recalcreposicion)
const double MIN_KM = 0.01;
const double CELL = 0.01;
const double SALTO_MAX_KM = 1.0;
const int MIN_PUNTOS_CONFIABLE = 5;   // por debajo de esto, la traza CSV es insuficiente para confiar en el resultado
const int DECIMALES_KM = 3;           // precision del ajuste: se reconoce hasta el milesimo de km
const double UMBRAL_APROBACION_KM = 0.0; // se aprueba TODO aumento positivo, por minimo que sea: una diferencia
                                         // de centimetros igual es kilometraje que la empresa recorrio.

string env = "prod";
string fechaMax = "2026-07-02";
string fechaMin = null;            // limite inferior del periodo (opcional)
string areaResp = null;            // AREA_RESPONSABLE a filtrar (opcional)
string excluirPlacasPath = null;   // archivo con placas a excluir, una por linea
int? limit = null;
long? debugObs = null;
bool aprobarReal = false;
int? limitAprobar = null;
string aprobarListaPath = null;
string rechazarListaPath = null;
// Texto generico a pedido del usuario: sin cifras ni detalle tecnico, para que el
// comentario que queda en la observacion no exponga el calculo.
string ComentarioAprobacion(double km) => "Se aprueba la observación. Validada la información remitida por la empresa, corresponde reconocer kilometraje adicional conforme al lineamiento operativo.";
// El comentario distingue el motivo del reconocimiento, sin exponer cifras ni el calculo:
//   SUMAR_COMPLEMENTO -> el CSV cubre un tramo que el sistema no recibio en su momento
//   COMPARAR_TOTALES  -> el CSV acredita mas recorrido dentro de la ruta que el contabilizado
string ComentarioPorMotivo(string metodo) => metodo == "SUMAR_COMPLEMENTO"
    ? "Se aprueba la observación. La información remitida por la empresa acredita un tramo del recorrido que no fue recibido por el sistema en su oportunidad, por lo que corresponde reconocer el kilometraje conforme al lineamiento operativo."
    : "Se aprueba la observación. Validada la información remitida por la empresa, se verifica un mayor kilometraje recorrido dentro de la ruta autorizada respecto del contabilizado inicialmente, por lo que corresponde su reconocimiento conforme al lineamiento operativo.";
for (int i = 0; i < args.Length; i++)
{
    switch (args[i])
    {
        case "--env": env = args[++i].ToLowerInvariant(); break;
        case "--fecha-max": fechaMax = args[++i]; break;
        case "--fecha-min": fechaMin = args[++i]; break;
        case "--area": areaResp = args[++i]; break;
        case "--excluir-placas": excluirPlacasPath = args[++i]; break;
        case "--limit": limit = int.Parse(args[++i]); break;
        case "--debug-obs": debugObs = long.Parse(args[++i]); break;
        case "--aprobar-real": aprobarReal = true; break;
        case "--limit-aprobar": limitAprobar = int.Parse(args[++i]); break;
        case "--aprobar-lista": aprobarListaPath = args[++i]; break;
        case "--rechazar-lista": rechazarListaPath = args[++i]; break;
    }
}
string CS = env == "dev" ? CS_DEV : CS_PROD;
string envLabel = env == "dev" ? "DEV (10.100.104.87/ORCLATU)" : "PROD (172.18.0.156/ORCL)";

using var con = new OracleConnection(CS);
con.Open();
Console.Error.WriteLine($"== RECALC-OBSERVACION env={envLabel} ==");

// ---------- Modo aprobar-lista: aprueba EXACTAMENTE los IDs curados a mano (id,km por linea), sin recalcular nada ----------
if (aprobarListaPath != null)
{
    var lineasLista = File.ReadAllLines(aprobarListaPath).Where(l => !string.IsNullOrWhiteSpace(l)).ToList();
    Console.Error.WriteLine($"Aprobando lista curada: {lineasLista.Count} observaciones desde {aprobarListaPath}...");
    int okL = 0, errL = 0;
    foreach (var linea in lineasLista)
    {
        var partes = linea.Split(',');
        long idObs = long.Parse(partes[0].Trim());
        double kmAj = double.Parse(partes[1].Trim(), CultureInfo.InvariantCulture);
        string metodo = partes.Length > 2 ? partes[2].Trim() : null;
        try
        {
            using var cmd = new OracleCommand("PKG_SICM_DO_APROBACION.SP_ACTUALIZAR_OBSERVACION", con) { CommandType = CommandType.StoredProcedure };
            cmd.Parameters.Add("p_id_observacion", OracleDbType.Int64).Value = idObs;
            cmd.Parameters.Add("p_comentario_resolucion_do", OracleDbType.Varchar2).Value =
                metodo != null ? ComentarioPorMotivo(metodo) : ComentarioAprobacion(kmAj);
            cmd.Parameters.Add("p_km_ajustado", OracleDbType.Decimal).Value = kmAj;
            cmd.Parameters.Add("p_id_motivo_rechazo", OracleDbType.Int64).Value = DBNull.Value;
            cmd.Parameters.Add("p_usuario_do", OracleDbType.Varchar2).Value = DBNull.Value;
            cmd.ExecuteNonQuery();
            okL++;
            Console.WriteLine($"APROBADO|{idObs}|{kmAj:F2}");
        }
        catch (Exception ex)
        {
            errL++;
            Console.WriteLine($"ERROR|{idObs}|{kmAj:F2}|{ex.Message.Replace("|", "/").Replace("\n", " ").Replace("\r", " ")}");
        }
    }
    Console.Error.WriteLine($"== FIN APROBAR-LISTA == ok:{okL} error:{errL}");
    return;
}

// ---------- Modo rechazar-lista: rechaza EXACTAMENTE los IDs curados (id|motivo_id|comentario por linea, separador |) ----------
if (rechazarListaPath != null)
{
    var lineasR = File.ReadAllLines(rechazarListaPath, System.Text.Encoding.UTF8).Where(l => !string.IsNullOrWhiteSpace(l)).ToList();
    Console.Error.WriteLine($"Rechazando lista curada: {lineasR.Count} observaciones desde {rechazarListaPath}...");
    int okR = 0, errR = 0;
    foreach (var linea in lineasR)
    {
        var partes = linea.Split('|');
        long idObs = long.Parse(partes[0].Trim());
        int motivoId = int.Parse(partes[1].Trim());
        string comentario = partes[2];
        try
        {
            using var cmd = new OracleCommand("PKG_SICM_DO_APROBACION.SP_ACTUALIZAR_OBSERVACION", con) { CommandType = CommandType.StoredProcedure };
            cmd.Parameters.Add("p_id_observacion", OracleDbType.Int64).Value = idObs;
            cmd.Parameters.Add("p_comentario_resolucion_do", OracleDbType.Varchar2).Value = comentario;
            cmd.Parameters.Add("p_km_ajustado", OracleDbType.Decimal).Value = 0;
            cmd.Parameters.Add("p_id_motivo_rechazo", OracleDbType.Int64).Value = motivoId;
            cmd.Parameters.Add("p_usuario_do", OracleDbType.Varchar2).Value = DBNull.Value;
            cmd.ExecuteNonQuery();
            okR++;
            Console.WriteLine($"RECHAZADO|{idObs}|{motivoId}");
        }
        catch (Exception ex)
        {
            errR++;
            Console.WriteLine($"ERROR|{idObs}|{motivoId}|{ex.Message.Replace("|", "/").Replace("\n", " ").Replace("\r", " ")}");
        }
    }
    Console.Error.WriteLine($"== FIN RECHAZAR-LISTA == ok:{okR} error:{errR}");
    return;
}

// Placas excluidas por decision del area (p. ej. aerodirectos): nunca se evaluan.
var placasExcluidas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
if (excluirPlacasPath != null)
{
    foreach (var l in File.ReadAllLines(excluirPlacasPath))
    {
        var pl = l.Trim().ToUpperInvariant().Replace("-", "");
        if (pl.Length > 0) placasExcluidas.Add(pl);
    }
    Console.Error.WriteLine($"Placas excluidas: {placasExcluidas.Count} desde {excluirPlacasPath}");
}

// ---------- 1) Cabecera de observaciones pendientes ----------
var obs = new List<Obs>();
{
    var sql = $@"SELECT sko.ID_OBSERVACION, sko.ID_SERVICIO, sko.MOTIVO_OBSERVACION,
                        v.RUC_EMPRESA, v.CODIGO_RUTA, v.SENTIDO, v.PLACA, TO_CHAR(v.FECHA_SERVICIO,'YYYY-MM-DD') FECHA_SERVICIO,
                        v.KM_COMERCIALES, v.KM_RUTA_SENTIDO, v.KM_COMERCIALES_APROBADO, v.CARROCERIA_SUBSIDIO,
                        v.HORA_INICIO, v.HORA_FIN
                 FROM SICM_KM_OBSERVACION sko
                 INNER JOIN V_SICM_KM_SERVICIO_RECALC v ON v.ID_SERVICIO = sko.ID_SERVICIO
                 WHERE sko.FLAG_ESTADO = 'PENDIENTE'
                   AND sko.ID_MOTIVO_RECHAZO IS NULL
                   AND sko.CARGO_VIAJE_OBSERVADO = 1
                   AND v.FECHA_SERVICIO <= TO_DATE(:fmax,'YYYY-MM-DD')"
                 + (fechaMin != null ? " AND v.FECHA_SERVICIO >= TO_DATE(:fmin,'YYYY-MM-DD')" : "")
                 + (areaResp != null ? " AND sko.AREA_RESPONSABLE = :area" : "")
                 + " ORDER BY sko.ID_OBSERVACION"
                 + (limit.HasValue ? " FETCH FIRST :lim ROWS ONLY" : "");
    using var cmd = new OracleCommand(sql, con) { BindByName = true };
    cmd.Parameters.Add("fmax", OracleDbType.Varchar2).Value = fechaMax;
    if (fechaMin != null) cmd.Parameters.Add("fmin", OracleDbType.Varchar2).Value = fechaMin;
    if (areaResp != null) cmd.Parameters.Add("area", OracleDbType.Varchar2).Value = areaResp;
    if (limit.HasValue) cmd.Parameters.Add("lim", OracleDbType.Int32).Value = limit.Value;
    using var rd = cmd.ExecuteReader(CommandBehavior.SequentialAccess);
    int omitidasPorPlaca = 0;
    while (rd.Read())
    {
        if (placasExcluidas.Count > 0)
        {
            var pl = (rd.IsDBNull(6) ? "" : rd.GetString(6).Trim()).ToUpperInvariant().Replace("-", "");
            if (placasExcluidas.Contains(pl)) { omitidasPorPlaca++; continue; }
        }
        obs.Add(new Obs
        {
            IdObservacion = rd.GetInt64(0),
            IdServicio = rd.GetInt64(1),
            MotivoObservacion = rd.IsDBNull(2) ? "" : rd.GetString(2),
            RucEmpresa = rd.IsDBNull(3) ? "" : rd.GetString(3).Trim(),
            CodigoRuta = rd.IsDBNull(4) ? "" : rd.GetValue(4).ToString().Trim(),
            Sentido = rd.IsDBNull(5) ? "" : rd.GetValue(5).ToString().Trim(),
            Placa = rd.IsDBNull(6) ? "" : rd.GetString(6).Trim(),
            FechaServicio = rd.GetString(7),
            KmComercialesOriginal = rd.IsDBNull(8) ? 0 : Convert.ToDouble(rd.GetValue(8), CultureInfo.InvariantCulture),
            KmRutaSentido = rd.IsDBNull(9) ? 0 : Convert.ToDouble(rd.GetValue(9), CultureInfo.InvariantCulture),
            KmAprobadoOriginal = rd.IsDBNull(10) ? 0 : Convert.ToDouble(rd.GetValue(10), CultureInfo.InvariantCulture),
            Carroceria = rd.IsDBNull(11) ? "" : rd.GetString(11).Trim(),
            OficialInicio = rd.IsDBNull(12) ? (DateTime?)null : rd.GetDateTime(12),
            OficialFin = rd.IsDBNull(13) ? (DateTime?)null : rd.GetDateTime(13),
        });
    }
    if (omitidasPorPlaca > 0)
        Console.Error.WriteLine($"Omitidas por placa excluida: {omitidasPorPlaca}.");
}
Console.Error.WriteLine($"Observaciones pendientes cargadas: {obs.Count}.");

// ---------- 2) Trazas CSV de esas observaciones (SICM_KM_TRAZA_CORREGIDA, carga completa, agrupado en memoria) ----------
var trazasPorObs = new Dictionary<long, List<(DateTime ts, double lat, double lon, double vel)>>();
{
    using var cmd = new OracleCommand(@"SELECT ID_OBSERVACION, LATITUD, LONGITUD, TIMESTAMP, VELOCIDAD
                                         FROM SICM_KM_TRAZA_CORREGIDA ORDER BY ID_OBSERVACION, TIMESTAMP", con) { FetchSize = 1 << 20 };
    using var rd = cmd.ExecuteReader(CommandBehavior.SequentialAccess);
    long n = 0;
    while (rd.Read())
    {
        long idObs = rd.GetInt64(0);
        double lat = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
        double lon = Convert.ToDouble(rd.GetValue(2), CultureInfo.InvariantCulture);
        DateTime ts = rd.GetDateTime(3);
        double vel = rd.IsDBNull(4) ? 0 : Convert.ToDouble(rd.GetValue(4), CultureInfo.InvariantCulture);
        if (!trazasPorObs.TryGetValue(idObs, out var lst)) { lst = new(); trazasPorObs[idObs] = lst; }
        lst.Add((ts, lat, lon, vel));
        n++;
    }
    Console.Error.WriteLine($"SICM_KM_TRAZA_CORREGIDA cargada: {n} puntos en {trazasPorObs.Count} observaciones.");
}

// ---------- 3) Geometria del corredor oficial (solo rutas presentes en las observaciones) ----------
var rutasPresentes = obs.Select(o => o.CodigoRuta).Where(r => !string.IsNullOrEmpty(r)).Distinct().ToList();
var geo = CargarGeometria(con, rutasPresentes);

// ---------- 4) Desvios autorizados (solo combos ruta+dia presentes) ----------
var combos = obs.Select(o => (o.CodigoRuta, Dia: DateTime.ParseExact(o.FechaServicio, "yyyy-MM-dd", CultureInfo.InvariantCulture)))
                .Where(c => !string.IsNullOrEmpty(c.CodigoRuta)).Distinct().ToList();
var desvios = CargarDesvios(con, combos);

// ---------- DEBUG: dump punto por punto de UNA observacion (--debug-obs <id>) ----------
if (debugObs.HasValue)
{
    var o = obs.FirstOrDefault(x => x.IdObservacion == debugObs.Value);
    if (o == null) { Console.WriteLine($"Observacion {debugObs} no esta en el universo evaluado (no PENDIENTE / no CARGO_VIAJE_OBSERVADO / fuera de fechaMax)."); return; }
    if (!trazasPorObs.TryGetValue(o.IdObservacion, out var puntosDbg) || puntosDbg.Count == 0) { Console.WriteLine("Sin traza CSV cargada."); return; }
    var diaDbg = DateTime.ParseExact(o.FechaServicio, "yyyy-MM-dd", CultureInfo.InvariantCulture);
    Console.WriteLine($"== DEBUG observacion {o.IdObservacion} == ruta={o.CodigoRuta} sentido={o.Sentido} placa={o.Placa} fecha={o.FechaServicio}");
    Console.WriteLine($"KM_RUTA_SENTIDO={o.KmRutaSentido:F2} KM_APROBADO_ORIGINAL={o.KmAprobadoOriginal:F2} puntosCSV={puntosDbg.Count}");
    Console.WriteLine("IDX|TIMESTAMP|LAT|LON|VEL|DIST_M|DENTRO|HAV_KM|MOTIVO|KM_ACUM");
    double dLat = puntosDbg[0].lat, dLon = puntosDbg[0].lon;
    double distIni = MinDistCorredor(geo, o.CodigoRuta, dLat, dLon);
    bool dDentro = distIni <= BUFFER_M; string origenIni = "RUTA";
    if (!dDentro) { double dd = MinDistDesvio(desvios, o.CodigoRuta, o.Sentido, diaDbg, dLat, dLon); if (dd <= BUFFER_DESVIO_M) { dDentro = true; origenIni = "DESVIO"; distIni = dd; } }
    double kmAcumDbg = 0;
    Console.WriteLine($"0|{puntosDbg[0].ts:yyyy-MM-dd HH:mm:ss}|{dLat:F6}|{dLon:F6}|{puntosDbg[0].vel:F1}|{(dDentro ? distIni : distIni):F0}|{(dDentro ? origenIni : "FUERA")}|0.000|INICIO_VIAJE|0.000");
    for (int i = 1; i < puntosDbg.Count; i++)
    {
        var p = puntosDbg[i];
        double distR = MinDistCorredor(geo, o.CodigoRuta, p.lat, p.lon);
        bool dentro = distR <= BUFFER_M; string origen = "RUTA"; double distShow = distR;
        if (!dentro) { double dd = MinDistDesvio(desvios, o.CodigoRuta, o.Sentido, diaDbg, p.lat, p.lon); if (dd <= BUFFER_DESVIO_M) { dentro = true; origen = "DESVIO"; distShow = dd; } }
        double hav = Haversine(dLat, dLon, p.lat, p.lon);
        string motivo;
        bool contab = false;
        if (!dentro) motivo = "FUERA_BUFFER";
        else if (!dDentro) motivo = "REENTRADA";
        else if (hav > SALTO_MAX_KM) motivo = "SALTO_DISTANCIA";
        else if (hav < MIN_KM && p.vel == 0) motivo = "VELOCIDAD_CERO";
        else { motivo = "-"; contab = true; }
        if (contab) kmAcumDbg += hav;
        Console.WriteLine($"{i}|{p.ts:yyyy-MM-dd HH:mm:ss}|{p.lat:F6}|{p.lon:F6}|{p.vel:F1}|{distShow:F0}|{(dentro ? origen : "FUERA")}|{hav:F4}|{motivo}|{kmAcumDbg:F3}");
        dLat = p.lat; dLon = p.lon; dDentro = dentro;
    }
    double capDbg = Math.Min(kmAcumDbg, o.KmRutaSentido + 2);
    Console.WriteLine($"\nKM_VALIDADO_SIN_TOPE={kmAcumDbg:F3} KM_VALIDADO_CON_TOPE={capDbg:F3} KM_AJUSTADO_SUGERIDO={Math.Max(0, capDbg - o.KmAprobadoOriginal):F3}");
    return;
}

// ---------- 5) Calculo por observacion ----------
Console.WriteLine("ID_OBSERVACION|ID_SERVICIO|RUC_EMPRESA|CODIGO_RUTA|SENTIDO|PLACA|FECHA_SERVICIO|CARROCERIA_SUBSIDIO|" +
                   "KM_RUTA_SENTIDO|KM_COMERCIALES_ORIGINAL|KM_APROBADO_ORIGINAL|CANT_PUNTOS_CSV|" +
                   "KM_CARGADO_CSV_ACTUAL_INGENUO|KM_COMERCIALES_CSV_VALIDADO|PCT_PUNTOS_DENTRO_BUFFER|CANT_SALTOS_DISTANCIA|" +
                   "KM_AJUSTADO_SUGERIDO|MONTO_SUGERIDO_SOLES|VEREDICTO_SUGERIDO|METODO_CALCULO|PCT_SOLAPAMIENTO_CSV_VS_OFICIAL|MOTIVO_OBSERVACION_EMPRESA");

int nSinTraza = 0, nInsuficiente = 0, nSugiereAumento = 0, nSinSustento = 0;
var candidatosAprobacion = new List<(long IdObservacion, double KmAjustado, bool Riesgoso, string MotivoRiesgo)>();
foreach (var o in obs)
{
    if (!trazasPorObs.TryGetValue(o.IdObservacion, out var puntos) || puntos.Count == 0)
    {
        nSinTraza++;
        EmitirFila(o, 0, 0, 0, 0, 0, "SIN_TRAZA_CSV_CARGADA", metodoCalculo: "N/A", pctSolapamiento: 0);
        continue;
    }

    // Metodo actual (ingenuo): suma Haversine de TODOS los puntos consecutivos, sin filtro (replica SP_OBTENER_KILOMETRAJE_TRAZA).
    double kmIngenuo = 0;
    for (int i = 1; i < puntos.Count; i++)
        kmIngenuo += Haversine(puntos[i - 1].lat, puntos[i - 1].lon, puntos[i].lat, puntos[i].lon);

    // Metodo nuevo (motor _recalc): corredor 1km + desvio 500m, SALTO_DISTANCIA/VELOCIDAD_CERO/REENTRADA, sentido FIJO (el del despacho real).
    double ultLat = puntos[0].lat, ultLon = puntos[0].lon;
    bool ultDentro = DentroDeCorredorODesvio(geo, desvios, o.CodigoRuta, o.Sentido, DateTime.ParseExact(o.FechaServicio, "yyyy-MM-dd", CultureInfo.InvariantCulture), ultLat, ultLon);
    double kmValidado = 0;
    int puntosDentro = ultDentro ? 1 : 0;
    int cantSaltos = 0;
    for (int i = 1; i < puntos.Count; i++)
    {
        var p = puntos[i];
        bool dentro = DentroDeCorredorODesvio(geo, desvios, o.CodigoRuta, o.Sentido, DateTime.ParseExact(o.FechaServicio, "yyyy-MM-dd", CultureInfo.InvariantCulture), p.lat, p.lon);
        if (dentro) puntosDentro++;
        double hav = Haversine(ultLat, ultLon, p.lat, p.lon);
        bool contab = false;
        if (!dentro) { /* FUERA_BUFFER */ }
        else if (!ultDentro) { /* REENTRADA */ }
        else if (hav > SALTO_MAX_KM) { cantSaltos++; /* SALTO_DISTANCIA */ }
        else if (hav < MIN_KM && p.vel == 0) { /* VELOCIDAD_CERO */ }
        else { contab = true; }
        if (contab) kmValidado += hav;
        ultLat = p.lat; ultLon = p.lon; ultDentro = dentro;
    }

    double pctDentro = puntos.Count > 0 ? Math.Round((double)puntosDentro / puntos.Count * 100, 1) : 0;

    // ---- Caso A vs Caso B: el CSV, es una RE-TRANSMISION de un tramo YA cubierto (comparar totales),
    // o es un COMPLEMENTO de un tramo que la oficial NO cubre (sumar, no restar)?
    // Se decide por cuanto se solapa la ventana de tiempo del CSV con la ventana [HORA_INICIO,HORA_FIN] oficial.
    DateTime csvMin = puntos[0].ts, csvMax = puntos[puntos.Count - 1].ts;
    double pctSolapamiento = 0;
    string metodoCalculo;
    double kmValidadoCapped, kmAjustadoSugerido;
    if (o.OficialInicio.HasValue && o.OficialFin.HasValue && csvMax > csvMin)
    {
        DateTime ovStart = csvMin > o.OficialInicio.Value ? csvMin : o.OficialInicio.Value;
        DateTime ovEnd = csvMax < o.OficialFin.Value ? csvMax : o.OficialFin.Value;
        double overlapSec = Math.Max(0, (ovEnd - ovStart).TotalSeconds);
        double csvDurSec = Math.Max(1, (csvMax - csvMin).TotalSeconds);
        pctSolapamiento = Math.Round(overlapSec / csvDurSec * 100, 1);
    }
    bool esComplemento = pctSolapamiento < 50.0;
    if (esComplemento)
    {
        // Caso A: el CSV cubre mayormente una ventana que la oficial NO tiene -> SUMAR sobre lo ya aprobado.
        metodoCalculo = "SUMAR_COMPLEMENTO";
        double totalNuevo = o.KmAprobadoOriginal + kmValidado;
        double totalNuevoCapped = Math.Min(totalNuevo, o.KmRutaSentido + 2);
        kmValidadoCapped = totalNuevoCapped;
        kmAjustadoSugerido = Math.Round(Math.Max(0, totalNuevoCapped - o.KmAprobadoOriginal), DECIMALES_KM);
    }
    else
    {
        // Caso B: el CSV mayormente re-transmite una ventana YA cubierta -> COMPARAR totales (metodo original).
        metodoCalculo = "COMPARAR_TOTALES";
        kmValidadoCapped = Math.Min(kmValidado, o.KmRutaSentido + 2);
        kmAjustadoSugerido = Math.Round(Math.Max(0, kmValidadoCapped - o.KmAprobadoOriginal), DECIMALES_KM);
    }

    string veredicto;
    if (puntos.Count < MIN_PUNTOS_CONFIABLE) { veredicto = "REVISAR_TRAZA_INSUFICIENTE"; nInsuficiente++; }
    else if (kmAjustadoSugerido > UMBRAL_APROBACION_KM) { veredicto = "SUGIERE_APROBAR_AUMENTO"; nSugiereAumento++; }
    else { veredicto = "SIN_SUSTENTO_SUFICIENTE"; nSinSustento++; }

    double factor = o.Carroceria switch { "MINIBUS" => 0.4, "MICROBUS" => 0.3, "OMNIBUS" => 0.5, _ => 0 };
    double montoSugerido = Math.Round(kmAjustadoSugerido * factor, 2);

    EmitirFila(o, puntos.Count, kmIngenuo, kmValidadoCapped, pctDentro, cantSaltos, veredicto, kmAjustadoSugerido, montoSugerido, metodoCalculo, pctSolapamiento);

    if (veredicto == "SUGIERE_APROBAR_AUMENTO")
    {
        bool alTope = kmValidadoCapped >= (o.KmRutaSentido + 2 - 0.05);
        bool divergenciaExtrema = o.KmRutaSentido > 0 && (kmIngenuo / o.KmRutaSentido) > 3.0;
        bool riesgoso = alTope || divergenciaExtrema;
        string motivoRiesgo = alTope && divergenciaExtrema ? "AL_TOPE+DIVERGENCIA_EXTREMA" : alTope ? "AL_TOPE" : divergenciaExtrema ? "DIVERGENCIA_EXTREMA_METODO_CRUDO" : "";
        candidatosAprobacion.Add((o.IdObservacion, kmAjustadoSugerido, riesgoso, motivoRiesgo));
    }
}

Console.Error.WriteLine($"\n== FIN == observaciones:{obs.Count} sinTraza:{nSinTraza} trazaInsuficiente:{nInsuficiente} sugiereAumento:{nSugiereAumento} sinSustento:{nSinSustento}");

// ---------- 6) Aprobacion real (opcional, --aprobar-real) ----------
if (aprobarReal)
{
    var elegibles = candidatosAprobacion.Where(c => !c.Riesgoso).ToList();
    var omitidos = candidatosAprobacion.Where(c => c.Riesgoso).ToList();
    Console.Error.WriteLine($"\n== APROBACION REAL == elegibles:{elegibles.Count} omitidos_por_riesgo:{omitidos.Count}");
    foreach (var om in omitidos) Console.Error.WriteLine($"  OMITIDO id={om.IdObservacion} km={om.KmAjustado:F2} motivo={om.MotivoRiesgo}");

    var aEjecutar = limitAprobar.HasValue ? elegibles.Take(limitAprobar.Value).ToList() : elegibles;
    Console.Error.WriteLine($"Ejecutando SP_ACTUALIZAR_OBSERVACION sobre {aEjecutar.Count} observaciones" + (limitAprobar.HasValue ? $" (limitado con --limit-aprobar {limitAprobar.Value})" : "") + "...");

    int okCount = 0, errCount = 0;
    foreach (var c in aEjecutar)
    {
        try
        {
            using var cmd = new OracleCommand("PKG_SICM_DO_APROBACION.SP_ACTUALIZAR_OBSERVACION", con) { CommandType = CommandType.StoredProcedure };
            cmd.Parameters.Add("p_id_observacion", OracleDbType.Int64).Value = c.IdObservacion;
            cmd.Parameters.Add("p_comentario_resolucion_do", OracleDbType.Varchar2).Value = ComentarioAprobacion(c.KmAjustado);
            cmd.Parameters.Add("p_km_ajustado", OracleDbType.Decimal).Value = c.KmAjustado;
            cmd.Parameters.Add("p_id_motivo_rechazo", OracleDbType.Int64).Value = DBNull.Value;
            cmd.Parameters.Add("p_usuario_do", OracleDbType.Varchar2).Value = DBNull.Value;
            cmd.ExecuteNonQuery();
            okCount++;
            Console.WriteLine($"APROBADO|{c.IdObservacion}|{c.KmAjustado:F2}");
        }
        catch (Exception ex)
        {
            errCount++;
            Console.WriteLine($"ERROR|{c.IdObservacion}|{c.KmAjustado:F2}|{ex.Message.Replace("|", "/").Replace("\n", " ").Replace("\r", " ")}");
        }
    }
    Console.Error.WriteLine($"== FIN APROBACION == ok:{okCount} error:{errCount} omitidosPorRiesgo:{omitidos.Count}" + (limitAprobar.HasValue ? $" pendientesDeCorrer:{elegibles.Count - aEjecutar.Count}" : ""));
}

// ---------------- helpers ----------------
void EmitirFila(Obs o, int cantPuntos, double kmIngenuo, double kmValidado, double pctDentro, int cantSaltos, string veredicto, double kmAjustado = 0, double monto = 0, string metodoCalculo = "N/A", double pctSolapamiento = 0)
{
    Console.WriteLine(string.Join("|", new[]{
        o.IdObservacion.ToString(), o.IdServicio.ToString(), o.RucEmpresa, o.CodigoRuta, o.Sentido, o.Placa, o.FechaServicio, o.Carroceria,
        o.KmRutaSentido.ToString("F2", CultureInfo.InvariantCulture), o.KmComercialesOriginal.ToString("F2", CultureInfo.InvariantCulture), o.KmAprobadoOriginal.ToString("F2", CultureInfo.InvariantCulture),
        cantPuntos.ToString(), kmIngenuo.ToString("F2", CultureInfo.InvariantCulture), kmValidado.ToString("F2", CultureInfo.InvariantCulture),
        pctDentro.ToString("F1", CultureInfo.InvariantCulture), cantSaltos.ToString(),
        kmAjustado.ToString("F2", CultureInfo.InvariantCulture), monto.ToString("F2", CultureInfo.InvariantCulture), veredicto,
        metodoCalculo, pctSolapamiento.ToString("F1", CultureInfo.InvariantCulture),
        (o.MotivoObservacion ?? "").Replace("|", "/").Replace("\r", " ").Replace("\n", " ")
    }));
}

bool DentroDeCorredorODesvio(Dictionary<string, Dictionary<long, List<(double lat, double lon)>>> g, DesviosIndex dv, string ruta, string sentido, DateTime dia, double lat, double lon)
{
    double distRuta = MinDistCorredor(g, ruta, lat, lon);
    if (distRuta <= BUFFER_M) return true;
    double distDesvio = MinDistDesvio(dv, ruta, sentido, dia, lat, lon);
    return distDesvio <= BUFFER_DESVIO_M;
}

double Haversine(double la1, double lo1, double la2, double lo2)
{
    const double R = 6371.0, D = Math.PI / 180.0;
    double dla = (la2 - la1) * D, dlo = (lo2 - lo1) * D;
    double a = Math.Sin(dla / 2) * Math.Sin(dla / 2) + Math.Cos(la1 * D) * Math.Cos(la2 * D) * Math.Sin(dlo / 2) * Math.Sin(dlo / 2);
    return R * 2 * Math.Asin(Math.Sqrt(a));
}
long CellKey(double lat, double lon)
{
    long cx = (long)Math.Floor(lat / CELL) + 1000000;
    long cy = (long)Math.Floor(lon / CELL) + 1000000;
    return cx * 4000000L + cy;
}
double MinDistGrid(Dictionary<long, List<(double lat, double lon)>> grid, double lat, double lon)
{
    if (grid == null) return double.MaxValue;
    long bcx = (long)Math.Floor(lat / CELL), bcy = (long)Math.Floor(lon / CELL);
    double min = double.MaxValue;
    for (long dx = -1; dx <= 1; dx++)
        for (long dy = -1; dy <= 1; dy++)
        {
            long key = (bcx + dx + 1000000) * 4000000L + (bcy + dy + 1000000);
            if (!grid.TryGetValue(key, out var lst)) continue;
            foreach (var p in lst) { double d = Haversine(lat, lon, p.lat, p.lon) * 1000.0; if (d < min) min = d; }
        }
    return min;
}
double MinDistCorredor(Dictionary<string, Dictionary<long, List<(double lat, double lon)>>> g, string ruta, double lat, double lon)
{
    if (!g.TryGetValue(ruta, out var grid)) return double.MaxValue;
    return MinDistGrid(grid, lat, lon);
}
double MinDistDesvio(DesviosIndex dv, string ruta, string sentido, DateTime dia, double lat, double lon)
{
    if (!dv.Data.TryGetValue((ruta, dia), out var porSentido)) return double.MaxValue;
    if (!porSentido.TryGetValue(sentido, out var grid)) return double.MaxValue;
    return MinDistGrid(grid, lat, lon);
}

Dictionary<string, Dictionary<long, List<(double lat, double lon)>>> CargarGeometria(OracleConnection c, List<string> rutas)
{
    var geoLocal = new Dictionary<string, Dictionary<long, List<(double lat, double lon)>>>();
    if (rutas.Count == 0) return geoLocal;
    var inClause = string.Join(",", rutas.Select((r, i) => $":r{i}"));
    var sql = $@"SELECT er.CODIGO_RUTA, rec.NLATITUD, rec.NLONGITUD
                 FROM TR_EMPRESA_RUTA@DBL_ORCLATU er
                 JOIN TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec ON rec.ID_EMPRESA_RUTA = er.ID_EMPRESA_RUTA
                 WHERE er.ID_ESTADO = 1 AND er.CODIGO_RUTA IN ({inClause})";
    using var cmd = new OracleCommand(sql, c) { BindByName = true };
    for (int i = 0; i < rutas.Count; i++) cmd.Parameters.Add($"r{i}", OracleDbType.Varchar2).Value = rutas[i];
    using var rd = cmd.ExecuteReader();
    long n = 0;
    while (rd.Read())
    {
        if (rd.IsDBNull(0) || rd.IsDBNull(1) || rd.IsDBNull(2)) continue;
        var ruta = rd.GetValue(0).ToString().Trim();
        double lat = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
        double lon = Convert.ToDouble(rd.GetValue(2), CultureInfo.InvariantCulture);
        if (!geoLocal.TryGetValue(ruta, out var grid)) { grid = new(); geoLocal[ruta] = grid; }
        long key = CellKey(lat, lon);
        if (!grid.TryGetValue(key, out var lst)) { lst = new(); grid[key] = lst; }
        lst.Add((lat, lon));
        n++;
    }
    Console.Error.WriteLine($"Geometria cargada (solo lectura): {geoLocal.Count} rutas, {n} puntos.");
    return geoLocal;
}

DesviosIndex CargarDesvios(OracleConnection c, List<(string CodigoRuta, DateTime Dia)> combosArg)
{
    var idx = new DesviosIndex();
    long totalPuntos = 0;
    var sql = @"WITH VERSION_VALIDA AS (
                    SELECT C.ID_DESVIO_RUTA, C.CODIGO_SENTIDO, C.CODIGO_TIPO_TRAZO, MAX(C.NRO_VERSION) AS NRO_VERSION_VALIDA
                    FROM TM_DESVIO_RUTA_COORDENADA@DBL_ORCLATU C
                    WHERE TRUNC(C.FECHA_CREA) <= :f
                      AND (C.ESTADO_VERSION = 'A' OR TRUNC(C.FECHA_MODIFICA) >= :f)
                    GROUP BY C.ID_DESVIO_RUTA, C.CODIGO_SENTIDO, C.CODIGO_TIPO_TRAZO
                )
                SELECT C.CODIGO_SENTIDO, C.LATITUD, C.LONGITUD
                FROM TM_DESVIO_RUTA@DBL_ORCLATU DR
                JOIN VERSION_VALIDA VV ON VV.ID_DESVIO_RUTA = DR.ID_DESVIO_RUTA
                JOIN TM_DESVIO_RUTA_COORDENADA@DBL_ORCLATU C
                  ON C.ID_DESVIO_RUTA = VV.ID_DESVIO_RUTA AND C.CODIGO_SENTIDO = VV.CODIGO_SENTIDO
                 AND C.CODIGO_TIPO_TRAZO = VV.CODIGO_TIPO_TRAZO AND C.NRO_VERSION = VV.NRO_VERSION_VALIDA
                WHERE DR.CODIGO_RUTA = :r
                  AND DR.ESTADO_REGISTRO = '1'
                  AND TRUNC(DR.FECHA_INICIO) <= :f
                  AND (DR.FECHA_FIN IS NULL OR TRUNC(DR.FECHA_FIN) >= :f)";
    foreach (var (ruta, dia) in combosArg)
    {
        using var cmd = new OracleCommand(sql, c) { BindByName = true };
        cmd.Parameters.Add("f", OracleDbType.Date).Value = dia;
        cmd.Parameters.Add("r", OracleDbType.Varchar2).Value = ruta;
        using var rd = cmd.ExecuteReader();
        while (rd.Read())
        {
            if (rd.IsDBNull(0) || rd.IsDBNull(1) || rd.IsDBNull(2)) continue;
            var sentido = rd.GetString(0).Trim();
            double lat = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
            double lon = Convert.ToDouble(rd.GetValue(2), CultureInfo.InvariantCulture);
            if (!idx.Data.TryGetValue((ruta, dia), out var porSentido)) { porSentido = new(); idx.Data[(ruta, dia)] = porSentido; }
            if (!porSentido.TryGetValue(sentido, out var grid)) { grid = new(); porSentido[sentido] = grid; }
            long key = CellKey(lat, lon);
            if (!grid.TryGetValue(key, out var lst)) { lst = new(); grid[key] = lst; }
            lst.Add((lat, lon));
            totalPuntos++;
        }
    }
    Console.Error.WriteLine($"Desvios autorizados cargados (solo lectura): {idx.Data.Count} combinaciones ruta+dia, {totalPuntos} puntos.");
    return idx;
}

class Obs
{
    public long IdObservacion, IdServicio;
    public string MotivoObservacion, RucEmpresa, CodigoRuta, Sentido, Placa, FechaServicio, Carroceria;
    public double KmComercialesOriginal, KmRutaSentido, KmAprobadoOriginal;
    public DateTime? OficialInicio, OficialFin;
}
class DesviosIndex
{
    public Dictionary<(string ruta, DateTime dia), Dictionary<string, Dictionary<long, List<(double lat, double lon)>>>> Data = new();
}
