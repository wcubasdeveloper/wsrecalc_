#nullable enable
using System.Collections.Concurrent;
using System.Globalization;
using Oracle.ManagedDataAccess.Client;
using System.Data;

// ============================================================================
// WEB-VERIFICACION - Herramienta web para verificar EN VIVO, con el operador
// presente, por que una observacion de KM se aprueba o se rechaza.
// Busca por placa -> lista sus observaciones -> muestra en un mapa la traza
// oficial, el corredor autorizado, los desvios vigentes y (si existe) el CSV
// ya cargado -> permite subir un CSV nuevo ahi mismo y recalcula al vuelto
// con el MISMO motor de reglas de _recalc / _recalcobservacion.
// SOLO LECTURA sobre las tablas oficiales. No modifica SICM_KM_OBSERVACION.
// ============================================================================

const double BUFFER_M = 1000.0;
const double BUFFER_DESVIO_M = 500.0;
const double MIN_KM = 0.01;
const double CELL = 0.01;
const double SALTO_MAX_KM = 1.0;

string CS_PROD = Environment.GetEnvironmentVariable("RECALC_CS_PROD")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_PROD__)(PORT=1521))(CONNECT_DATA=(SID=__SID_PROD__)));Pooling=true;Min Pool Size=1;Max Pool Size=20;Connection Timeout=30";
string CS_DEV = Environment.GetEnvironmentVariable("RECALC_CS_DEV")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_DEV__)(PORT=1521))(CONNECT_DATA=(SID=__SID_DEV__)));Pooling=true;Min Pool Size=1;Max Pool Size=20;Connection Timeout=30";

string DefaultEnv = Environment.GetEnvironmentVariable("WEBVERIF_DEFAULT_ENV")?.ToLowerInvariant() ?? "dev";

OracleConnection AbrirConexion(string env)
{
    var cs = (env == "prod") ? CS_PROD : CS_DEV;
    var con = new OracleConnection(cs);
    con.Open();
    return con;
}

// ---- Caches en memoria (geometria de ruta y desvios no cambian seguido) ----
var cacheGeo = new ConcurrentDictionary<string, Dictionary<long, List<(double lat, double lon)>>>();
var cacheDesvios = new ConcurrentDictionary<string, Dictionary<string, Dictionary<long, List<(double lat, double lon)>>>>();

Dictionary<long, List<(double lat, double lon)>> ObtenerGeometria(OracleConnection con, string ruta)
{
    return cacheGeo.GetOrAdd(ruta, r =>
    {
        var grid = new Dictionary<long, List<(double lat, double lon)>>();
        var sql = @"SELECT rec.NLATITUD, rec.NLONGITUD
                     FROM TR_EMPRESA_RUTA@DBL_ORCLATU er
                     JOIN TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec ON rec.ID_EMPRESA_RUTA = er.ID_EMPRESA_RUTA
                     WHERE er.ID_ESTADO = 1 AND er.CODIGO_RUTA = :r";
        using var cmd = new OracleCommand(sql, con) { BindByName = true, FetchSize = 8 * 1024 * 1024 };
        cmd.Parameters.Add("r", OracleDbType.Varchar2).Value = r;
        using var rd = cmd.ExecuteReader();
        while (rd.Read())
        {
            if (rd.IsDBNull(0) || rd.IsDBNull(1)) continue;
            double lat = Convert.ToDouble(rd.GetValue(0), CultureInfo.InvariantCulture);
            double lon = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
            long key = CellKey(lat, lon);
            if (!grid.TryGetValue(key, out var lst)) { lst = new(); grid[key] = lst; }
            lst.Add((lat, lon));
        }
        return grid;
    });
}

Dictionary<string, Dictionary<long, List<(double lat, double lon)>>> ObtenerDesvios(OracleConnection con, string ruta, DateTime dia)
{
    var cacheKey = $"{ruta}|{dia:yyyy-MM-dd}";
    return cacheDesvios.GetOrAdd(cacheKey, _ =>
    {
        var porSentido = new Dictionary<string, Dictionary<long, List<(double lat, double lon)>>>();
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
        using var cmd = new OracleCommand(sql, con) { BindByName = true, FetchSize = 8 * 1024 * 1024 };
        cmd.Parameters.Add("f", OracleDbType.Date).Value = dia;
        cmd.Parameters.Add("r", OracleDbType.Varchar2).Value = ruta;
        using var rd = cmd.ExecuteReader();
        while (rd.Read())
        {
            if (rd.IsDBNull(0) || rd.IsDBNull(1) || rd.IsDBNull(2)) continue;
            var sentido = rd.GetString(0).Trim();
            double lat = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
            double lon = Convert.ToDouble(rd.GetValue(2), CultureInfo.InvariantCulture);
            if (!porSentido.TryGetValue(sentido, out var grid)) { grid = new(); porSentido[sentido] = grid; }
            long key = CellKey(lat, lon);
            if (!grid.TryGetValue(key, out var lst)) { lst = new(); grid[key] = lst; }
            lst.Add((lat, lon));
        }
        return porSentido;
    });
}

long CellKey(double lat, double lon)
{
    long cx = (long)Math.Floor(lat / CELL) + 1000000;
    long cy = (long)Math.Floor(lon / CELL) + 1000000;
    return cx * 4000000L + cy;
}
double Haversine(double la1, double lo1, double la2, double lo2)
{
    const double R = 6371.0, D = Math.PI / 180.0;
    double dla = (la2 - la1) * D, dlo = (lo2 - lo1) * D;
    double a = Math.Sin(dla / 2) * Math.Sin(dla / 2) + Math.Cos(la1 * D) * Math.Cos(la2 * D) * Math.Sin(dlo / 2) * Math.Sin(dlo / 2);
    return R * 2 * Math.Asin(Math.Sqrt(a));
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
(bool dentro, string origen, double dist) ClasificaBuffer(Dictionary<long, List<(double lat, double lon)>> geo,
    Dictionary<string, Dictionary<long, List<(double lat, double lon)>>> desvios, string sentido, double lat, double lon)
{
    double distRuta = MinDistGrid(geo, lat, lon);
    if (distRuta <= BUFFER_M) return (true, "RUTA", distRuta);
    if (desvios != null && desvios.TryGetValue(sentido, out var gridDesvio))
    {
        double distDesvio = MinDistGrid(gridDesvio, lat, lon);
        if (distDesvio <= BUFFER_DESVIO_M) return (true, "DESVIO", distDesvio);
    }
    return (false, "FUERA", distRuta);
}

// ---- Motor de clasificacion punto a punto (identico criterio a _recalcobservacion) ----
List<Dictionary<string, object>> ClasificarPuntos(List<(DateTime ts, double lat, double lon, double vel)> puntos,
    Dictionary<long, List<(double lat, double lon)>> geo, Dictionary<string, Dictionary<long, List<(double lat, double lon)>>> desvios, string sentido,
    out double kmValidado, out double kmIngenuo, out int cantSaltos, out int puntosDentro)
{
    var filas = new List<Dictionary<string, object>>();
    kmValidado = 0; kmIngenuo = 0; cantSaltos = 0; puntosDentro = 0;
    if (puntos.Count == 0) return filas;

    var (d0, o0, dist0) = ClasificaBuffer(geo, desvios, sentido, puntos[0].lat, puntos[0].lon);
    if (d0) puntosDentro++;
    double ultLat = puntos[0].lat, ultLon = puntos[0].lon; bool ultDentro = d0;
    filas.Add(new() { ["idx"] = 0, ["ts"] = puntos[0].ts, ["lat"] = puntos[0].lat, ["lon"] = puntos[0].lon, ["vel"] = puntos[0].vel,
        ["dentro"] = d0, ["origen"] = d0 ? o0 : "FUERA", ["dist_m"] = Math.Round(dist0, 1), ["hav_km"] = 0.0, ["motivo"] = "INICIO_VIAJE", ["km_acum"] = 0.0 });

    for (int i = 1; i < puntos.Count; i++)
    {
        var p = puntos[i];
        var (dentro, origen, dist) = ClasificaBuffer(geo, desvios, sentido, p.lat, p.lon);
        if (dentro) puntosDentro++;
        double hav = Haversine(ultLat, ultLon, p.lat, p.lon);
        kmIngenuo += hav;
        string motivo; bool contab = false;
        if (!dentro) motivo = "FUERA_BUFFER";
        else if (!ultDentro) motivo = "REENTRADA";
        else if (hav > SALTO_MAX_KM) { motivo = "SALTO_DISTANCIA"; cantSaltos++; }
        else if (hav < MIN_KM && p.vel == 0) motivo = "VELOCIDAD_CERO";
        else { motivo = "-"; contab = true; }
        if (contab) kmValidado += hav;
        filas.Add(new() { ["idx"] = i, ["ts"] = p.ts, ["lat"] = p.lat, ["lon"] = p.lon, ["vel"] = p.vel,
            ["dentro"] = dentro, ["origen"] = dentro ? origen : "FUERA", ["dist_m"] = Math.Round(dist, 1), ["hav_km"] = Math.Round(hav, 4),
            ["motivo"] = motivo, ["km_acum"] = Math.Round(kmValidado, 3) });
        ultLat = p.lat; ultLon = p.lon; ultDentro = dentro;
    }
    return filas;
}

object CalcularAjuste(double kmValidado, double kmRutaSentido, double kmAprobadoOriginal, DateTime csvMin, DateTime csvMax, DateTime? oficialInicio, DateTime? oficialFin)
{
    double pctSolapamiento = 0;
    if (oficialInicio.HasValue && oficialFin.HasValue && csvMax > csvMin)
    {
        DateTime ovStart = csvMin > oficialInicio.Value ? csvMin : oficialInicio.Value;
        DateTime ovEnd = csvMax < oficialFin.Value ? csvMax : oficialFin.Value;
        double overlapSec = Math.Max(0, (ovEnd - ovStart).TotalSeconds);
        double csvDurSec = Math.Max(1, (csvMax - csvMin).TotalSeconds);
        pctSolapamiento = Math.Round(overlapSec / csvDurSec * 100, 1);
    }
    bool esComplemento = pctSolapamiento < 50.0;
    string metodo; double kmValidadoFinal, kmAjustado;
    if (esComplemento)
    {
        metodo = "SUMAR_COMPLEMENTO";
        double totalNuevo = kmAprobadoOriginal + kmValidado;
        kmValidadoFinal = Math.Min(totalNuevo, kmRutaSentido + 2);
        kmAjustado = Math.Round(Math.Max(0, kmValidadoFinal - kmAprobadoOriginal), 2);
    }
    else
    {
        metodo = "COMPARAR_TOTALES";
        kmValidadoFinal = Math.Min(kmValidado, kmRutaSentido + 2);
        kmAjustado = Math.Round(Math.Max(0, kmValidadoFinal - kmAprobadoOriginal), 2);
    }
    string veredicto = kmAjustado > 0.5 ? "SUGIERE_APROBAR_AUMENTO" : "SIN_SUSTENTO_SUFICIENTE";
    return new { metodo, pctSolapamiento, kmValidadoFinal = Math.Round(kmValidadoFinal, 2), kmAjustado, veredicto };
}

// ============================================================================
var builder = WebApplication.CreateBuilder(args);
builder.Services.AddCors(o => o.AddDefaultPolicy(p => p.AllowAnyOrigin().AllowAnyMethod().AllowAnyHeader()));
var app = builder.Build();
app.UseCors();
app.UseDefaultFiles();
app.UseStaticFiles();

// ---- GET /api/placa/{placa}/observaciones ----
app.MapGet("/api/placa/{placa}/observaciones", (string placa, string? env) =>
{
    var envUse = string.IsNullOrEmpty(env) ? DefaultEnv : env;
    using var con = AbrirConexion(envUse);
    var sql = @"SELECT sko.ID_OBSERVACION, sko.ID_SERVICIO, sko.MOTIVO_OBSERVACION, sko.FLAG_ESTADO, sko.ID_MOTIVO_RECHAZO,
                       sko.COMENTARIO_RESOLUCION_DO, sko.KM_AJUSTADO,
                       v.RUC_EMPRESA, v.CODIGO_RUTA, v.SENTIDO, v.PLACA, TO_CHAR(v.FECHA_SERVICIO,'YYYY-MM-DD') FECHA_SERVICIO,
                       v.KM_RUTA_SENTIDO, v.KM_COMERCIALES, v.KM_COMERCIALES_APROBADO, v.CARROCERIA_SUBSIDIO,
                       (SELECT COUNT(*) FROM SICM_KM_TRAZA_CORREGIDA t WHERE t.ID_OBSERVACION = sko.ID_OBSERVACION) PUNTOS_CSV_CARGADOS
                FROM SICM_KM_OBSERVACION sko
                JOIN V_SICM_KM_SERVICIO_RECALC v ON v.ID_SERVICIO = sko.ID_SERVICIO
                WHERE UPPER(REPLACE(v.PLACA,'-','')) = :placa
                ORDER BY v.FECHA_SERVICIO DESC";
    using var cmd = new OracleCommand(sql, con) { BindByName = true };
    cmd.Parameters.Add("placa", OracleDbType.Varchar2).Value = placa.Trim().ToUpperInvariant().Replace("-", "");
    using var rd = cmd.ExecuteReader();
    var lista = new List<object>();
    while (rd.Read())
    {
        lista.Add(new
        {
            idObservacion = rd.GetInt64(0),
            idServicio = rd.GetInt64(1),
            motivoObservacion = rd.IsDBNull(2) ? "" : rd.GetString(2),
            flagEstado = rd.IsDBNull(3) ? "" : rd.GetString(3),
            idMotivoRechazo = rd.IsDBNull(4) ? (int?)null : rd.GetInt32(4),
            comentarioResolucion = rd.IsDBNull(5) ? "" : rd.GetString(5),
            kmAjustado = rd.IsDBNull(6) ? (double?)null : Convert.ToDouble(rd.GetValue(6)),
            rucEmpresa = rd.IsDBNull(7) ? "" : rd.GetString(7).Trim(),
            codigoRuta = rd.IsDBNull(8) ? "" : rd.GetValue(8).ToString().Trim(),
            sentido = rd.IsDBNull(9) ? "" : rd.GetValue(9).ToString().Trim(),
            placa = rd.IsDBNull(10) ? "" : rd.GetString(10).Trim(),
            fechaServicio = rd.GetString(11),
            kmRutaSentido = Convert.ToDouble(rd.GetValue(12)),
            kmComerciales = Convert.ToDouble(rd.GetValue(13)),
            kmAprobado = Convert.ToDouble(rd.GetValue(14)),
            carroceria = rd.IsDBNull(15) ? "" : rd.GetString(15),
            puntosCsvCargados = Convert.ToInt32(rd.GetValue(16)),
        });
    }
    return Results.Ok(lista);
});

// ---- GET /api/observacion/{id}/detalle ----
app.MapGet("/api/observacion/{id:long}/detalle", (long id, string? env) =>
{
    var envUse = string.IsNullOrEmpty(env) ? DefaultEnv : env;
    using var con = AbrirConexion(envUse);

    // cabecera
    var sqlCab = @"SELECT sko.ID_SERVICIO, sko.MOTIVO_OBSERVACION, sko.FLAG_ESTADO,
                          v.RUC_EMPRESA, v.CODIGO_RUTA, v.SENTIDO, v.PLACA, TO_CHAR(v.FECHA_SERVICIO,'YYYY-MM-DD') FECHA_SERVICIO,
                          v.HORA_INICIO, v.HORA_FIN, v.KM_RUTA_SENTIDO, v.KM_COMERCIALES, v.KM_COMERCIALES_APROBADO, v.CARROCERIA_SUBSIDIO
                   FROM SICM_KM_OBSERVACION sko
                   JOIN V_SICM_KM_SERVICIO_RECALC v ON v.ID_SERVICIO = sko.ID_SERVICIO
                   WHERE sko.ID_OBSERVACION = :id";
    var sw = System.Diagnostics.Stopwatch.StartNew();
    long idServicio; string ruta, sentido; DateTime fechaServicio; DateTime? horaInicio, horaFin;
    double kmRutaSentido, kmComerciales, kmAprobado; string carroceria, motivoObs, flagEstado, rucEmpresa, placa;
    using (var cmd = new OracleCommand(sqlCab, con) { BindByName = true })
    {
        cmd.Parameters.Add("id", OracleDbType.Int64).Value = id;
        using var rd = cmd.ExecuteReader();
        if (!rd.Read()) return Results.NotFound(new { error = "Observacion no encontrada" });
        idServicio = rd.GetInt64(0);
        motivoObs = rd.IsDBNull(1) ? "" : rd.GetString(1);
        flagEstado = rd.IsDBNull(2) ? "" : rd.GetString(2);
        rucEmpresa = rd.IsDBNull(3) ? "" : rd.GetString(3).Trim();
        ruta = rd.IsDBNull(4) ? "" : rd.GetValue(4).ToString().Trim();
        sentido = rd.IsDBNull(5) ? "" : rd.GetValue(5).ToString().Trim();
        placa = rd.IsDBNull(6) ? "" : rd.GetString(6).Trim();
        fechaServicio = DateTime.ParseExact(rd.GetString(7), "yyyy-MM-dd", CultureInfo.InvariantCulture);
        horaInicio = rd.IsDBNull(8) ? (DateTime?)null : rd.GetDateTime(8);
        horaFin = rd.IsDBNull(9) ? (DateTime?)null : rd.GetDateTime(9);
        kmRutaSentido = Convert.ToDouble(rd.GetValue(10));
        kmComerciales = Convert.ToDouble(rd.GetValue(11));
        kmAprobado = Convert.ToDouble(rd.GetValue(12));
        carroceria = rd.IsDBNull(13) ? "" : rd.GetString(13);
    }
    Console.Error.WriteLine($"[TIMING] cabecera: {sw.ElapsedMilliseconds}ms");
    sw.Restart();

    // traza oficial (filtrada por ID_SERVICIO). Hint forzado: USER_TABLES.NUM_ROWS quedo en 0 para esta
    // tabla (stats de tabla desactualizadas, aunque las del indice si son correctas), por lo que el
    // optimizador cree que esta vacia y hace FULL SCAN (108s) en vez de usar IDX_KM_TRZ_SERVICIO_R.
    var oficialPuntos = new List<object>();
    DateTime? oficialMin = null, oficialMax = null;
    using (var cmd = new OracleCommand(@"SELECT /*+ INDEX(t IDX_KM_TRZ_SERVICIO_R) */ FECHA_HORA, LATITUD, LONGITUD, VELOCIDAD, CONTABILIZADO, MOTIVO_DESCARTE
                                          FROM SICM_KM_TRAZA_RECALC t WHERE ID_SERVICIO = :id ORDER BY FECHA_HORA", con) { BindByName = true })
    {
        cmd.Parameters.Add("id", OracleDbType.Int64).Value = idServicio;
        using var rd = cmd.ExecuteReader();
        while (rd.Read())
        {
            var ts = rd.GetDateTime(0);
            oficialMin ??= ts; oficialMax = ts;
            oficialPuntos.Add(new
            {
                ts,
                lat = Convert.ToDouble(rd.GetValue(1)),
                lon = Convert.ToDouble(rd.GetValue(2)),
                vel = rd.IsDBNull(3) ? 0 : Convert.ToDouble(rd.GetValue(3)),
                contabilizado = !rd.IsDBNull(4) && Convert.ToInt32(rd.GetValue(4)) == 1,
                motivo = rd.IsDBNull(5) ? null : rd.GetString(5),
            });
        }
    }

    Console.Error.WriteLine($"[TIMING] traza oficial ({oficialPuntos.Count} pts): {sw.ElapsedMilliseconds}ms");
    sw.Restart();

    // geometria + desvios (cacheados)
    var geo = ObtenerGeometria(con, ruta);
    Console.Error.WriteLine($"[TIMING] geometria ruta ({geo.Values.Sum(l => l.Count)} pts): {sw.ElapsedMilliseconds}ms");
    sw.Restart();
    var desvios = ObtenerDesvios(con, ruta, fechaServicio);
    Console.Error.WriteLine($"[TIMING] desvios: {sw.ElapsedMilliseconds}ms");
    sw.Restart();
    // Para el mapa solo se manda una muestra (el calculo de buffer en el backend SI usa la geometria completa via 'geo'/'desvios').
    var rutaPuntosTodos = geo.Values.SelectMany(l => l).Select(p => new { lat = p.lat, lon = p.lon }).ToList();
    var desviosPuntosTodos = desvios.SelectMany(kv => kv.Value.Values.SelectMany(l => l).Select(p => new { sentido = kv.Key, lat = p.lat, lon = p.lon })).ToList();
    const int MAX_PUNTOS_MAPA = 1500;
    var pasoRuta = Math.Max(1, rutaPuntosTodos.Count / MAX_PUNTOS_MAPA);
    var rutaPuntos = rutaPuntosTodos.Where((_, i) => i % pasoRuta == 0).ToList();
    var pasoDesvios = Math.Max(1, desviosPuntosTodos.Count / MAX_PUNTOS_MAPA);
    var desviosPuntos = desviosPuntosTodos.Where((_, i) => i % pasoDesvios == 0).ToList();
    Console.Error.WriteLine($"[TIMING] muestreo mapa: {sw.ElapsedMilliseconds}ms");
    sw.Restart();

    // CSV ya cargado (si existe)
    var csvPuntos = new List<(DateTime ts, double lat, double lon, double vel)>();
    using (var cmd = new OracleCommand(@"SELECT TIMESTAMP, LATITUD, LONGITUD, VELOCIDAD FROM SICM_KM_TRAZA_CORREGIDA
                                          WHERE ID_OBSERVACION = :id ORDER BY TIMESTAMP", con) { BindByName = true })
    {
        cmd.Parameters.Add("id", OracleDbType.Int64).Value = id;
        using var rd = cmd.ExecuteReader();
        while (rd.Read())
            csvPuntos.Add((rd.GetDateTime(0), Convert.ToDouble(rd.GetValue(1)), Convert.ToDouble(rd.GetValue(2)), rd.IsDBNull(3) ? 0 : Convert.ToDouble(rd.GetValue(3))));
    }
    Console.Error.WriteLine($"[TIMING] csv puntos ({csvPuntos.Count} pts): {sw.ElapsedMilliseconds}ms");
    sw.Restart();

    object csvResultado = null;
    List<Dictionary<string, object>> csvClasificado = null;
    if (csvPuntos.Count > 0)
    {
        csvClasificado = ClasificarPuntos(csvPuntos, geo, desvios, sentido, out double kmValidado, out double kmIngenuo, out int cantSaltos, out int puntosDentro);
        var ajuste = CalcularAjuste(kmValidado, kmRutaSentido, kmAprobado, csvPuntos[0].ts, csvPuntos[^1].ts, oficialMin, oficialMax);
        csvResultado = new
        {
            cantPuntos = csvPuntos.Count,
            kmIngenuo = Math.Round(kmIngenuo, 2),
            kmValidadoBruto = Math.Round(kmValidado, 2),
            cantSaltos,
            pctPuntosDentro = Math.Round((double)puntosDentro / csvPuntos.Count * 100, 1),
            ajuste,
        };
    }
    Console.Error.WriteLine($"[TIMING] clasificacion csv: {sw.ElapsedMilliseconds}ms");
    sw.Restart();

    return Results.Ok(new
    {
        idObservacion = id,
        idServicio,
        motivoObs,
        flagEstado,
        rucEmpresa,
        codigoRuta = ruta,
        sentido,
        placa,
        fechaServicio = fechaServicio.ToString("yyyy-MM-dd"),
        horaInicio,
        horaFin,
        kmRutaSentido,
        kmComerciales,
        kmAprobado,
        carroceria,
        oficialPuntos,
        rutaPuntos,
        desviosPuntos,
        csvPuntos = csvClasificado,
        csvResultado,
    });
});

// ---- POST /api/observacion/{id}/verificar-csv ----
app.MapPost("/api/observacion/{id:long}/verificar-csv", async (long id, HttpRequest req, string? env) =>
{
    if (!req.HasFormContentType) return Results.BadRequest(new { error = "Se espera multipart/form-data con un archivo 'csv'." });
    var form = await req.ReadFormAsync();
    var file = form.Files["csv"];
    if (file == null || file.Length == 0) return Results.BadRequest(new { error = "Falta el archivo 'csv'." });

    var envUse = string.IsNullOrEmpty(env) ? DefaultEnv : env;
    using var con = AbrirConexion(envUse);

    var sqlCab = @"SELECT sko.ID_SERVICIO, v.CODIGO_RUTA, v.SENTIDO, TO_CHAR(v.FECHA_SERVICIO,'YYYY-MM-DD') FECHA_SERVICIO,
                          v.HORA_INICIO, v.HORA_FIN, v.KM_RUTA_SENTIDO, v.KM_COMERCIALES_APROBADO
                   FROM SICM_KM_OBSERVACION sko
                   JOIN V_SICM_KM_SERVICIO_RECALC v ON v.ID_SERVICIO = sko.ID_SERVICIO
                   WHERE sko.ID_OBSERVACION = :id";
    long idServicio; string ruta, sentido; DateTime fechaServicio; DateTime? horaInicio, horaFin; double kmRutaSentido, kmAprobado;
    using (var cmd = new OracleCommand(sqlCab, con) { BindByName = true })
    {
        cmd.Parameters.Add("id", OracleDbType.Int64).Value = id;
        using var rd = cmd.ExecuteReader();
        if (!rd.Read()) return Results.NotFound(new { error = "Observacion no encontrada" });
        idServicio = rd.GetInt64(0);
        ruta = rd.IsDBNull(1) ? "" : rd.GetValue(1).ToString().Trim();
        sentido = rd.IsDBNull(2) ? "" : rd.GetValue(2).ToString().Trim();
        fechaServicio = DateTime.ParseExact(rd.GetString(3), "yyyy-MM-dd", CultureInfo.InvariantCulture);
        horaInicio = rd.IsDBNull(4) ? (DateTime?)null : rd.GetDateTime(4);
        horaFin = rd.IsDBNull(5) ? (DateTime?)null : rd.GetDateTime(5);
        kmRutaSentido = Convert.ToDouble(rd.GetValue(6));
        kmAprobado = Convert.ToDouble(rd.GetValue(7));
    }

    // ---- Parseo del CSV subido. Formato esperado (con encabezado, separador coma):
    // LATITUD,LONGITUD,TIMESTAMP,VELOCIDAD
    // -12.045612,-77.031233,2026-06-20 19:31:05,12.4
    var puntos = new List<(DateTime ts, double lat, double lon, double vel)>();
    var erroresParseo = new List<string>();
    using (var stream = file.OpenReadStream())
    using (var reader = new StreamReader(stream))
    {
        string linea; int nroFila = 0; bool primeraEsHeader = true;
        while ((linea = await reader.ReadLineAsync()) != null)
        {
            nroFila++;
            if (string.IsNullOrWhiteSpace(linea)) continue;
            var partes = linea.Split(new[] { ',', ';', '|' });
            if (nroFila == 1 && primeraEsHeader && !double.TryParse(partes[0], NumberStyles.Any, CultureInfo.InvariantCulture, out _))
                continue; // fila de encabezado, se salta
            if (partes.Length < 4) { erroresParseo.Add($"Fila {nroFila}: se esperaban 4 columnas (LATITUD,LONGITUD,TIMESTAMP,VELOCIDAD), se encontraron {partes.Length}."); continue; }
            try
            {
                double lat = double.Parse(partes[0].Trim(), CultureInfo.InvariantCulture);
                double lon = double.Parse(partes[1].Trim(), CultureInfo.InvariantCulture);
                DateTime ts = DateTime.Parse(partes[2].Trim(), CultureInfo.InvariantCulture);
                double vel = double.Parse(partes[3].Trim(), CultureInfo.InvariantCulture);
                puntos.Add((ts, lat, lon, vel));
            }
            catch (Exception ex) { erroresParseo.Add($"Fila {nroFila}: {ex.Message}"); }
        }
    }
    puntos = puntos.OrderBy(p => p.ts).ToList();

    if (puntos.Count == 0)
        return Results.BadRequest(new { error = "No se pudo leer ningun punto valido del CSV.", erroresParseo });

    var geo = ObtenerGeometria(con, ruta);
    var desvios = ObtenerDesvios(con, ruta, fechaServicio);
    var clasificado = ClasificarPuntos(puntos, geo, desvios, sentido, out double kmValidado, out double kmIngenuo, out int cantSaltos, out int puntosDentro);
    var ajuste = CalcularAjuste(kmValidado, kmRutaSentido, kmAprobado, puntos[0].ts, puntos[^1].ts, horaInicio, horaFin);

    return Results.Ok(new
    {
        cantPuntos = puntos.Count,
        erroresParseo,
        kmIngenuo = Math.Round(kmIngenuo, 2),
        kmValidadoBruto = Math.Round(kmValidado, 2),
        cantSaltos,
        pctPuntosDentro = Math.Round((double)puntosDentro / puntos.Count * 100, 1),
        ajuste,
        csvPuntos = clasificado,
    });
});

app.Run();
