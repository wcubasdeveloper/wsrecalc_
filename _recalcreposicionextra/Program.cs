using Oracle.ManagedDataAccess.Client;
using Oracle.ManagedDataAccess.Types;
using System.Data;
using System.Globalization;

// ============================================================================
// RECALC-REPOSICION-EXTRA - Copia de _recalcreposicion para analizar casos
// NUEVOS de reposicion de algunas empresas y ajustar reglas, sin tocar el
// motor original ni lo ya procesado.
//
// PERIODO DE ANALISIS: 03 al 12 de junio de 2026 (RANGO_MIN / RANGO_MAX).
//
// Hereda de _recalcreposicion: buffer 1 km al corredor oficial, 500 m a los
// desvios autorizados, SALTO_DISTANCIA > 1 km, VELOCIDAD_CERO, REENTRADA,
// sin gate DELAY_REGISTRO y sin compactacion de trazas.
//
// NO toca _recalc/Program.cs ni _recalcreposicion/Program.cs.
// NO escribe en tablas oficiales (SICM_KM_*): las lee y nada mas.
// A diferencia de _recalcreposicion, NO marca FLAG_VIAJE_REPUESTO.
//
// REGLA DE REPOSICION (distinta a la del motor original): se repone SOLO EL
// FALTANTE del dia. Para cada placa+dia del rango se compara lo que el SICM ya
// contabilizo contra el tope diario de esa placa. Si lo contabilizado alcanza
// el 90% del tope se asume que el dia ya se capturo y no se repone nada; si no,
// el faltante (tope - contabilizado) es lo maximo que pueden aportar los viajes
// del CSV, tomados por ranking de KM.
//
// Escribe SOLO en sus tablas propias: SICM_REPOEXTRA_CARGA /
// SICM_REPOEXTRA_VIAJE / SICM_REPOEXTRA_TRAZA, creadas en PROD el 20/10/2026
// como espejo de las de la reposicion 1 (ver _dbtool/ddl_reposicion_extra.sql).
// Nada de lo que calcule aqui se mezcla con las 58 cargas de aquella.
// ============================================================================

string CS_PROD = Environment.GetEnvironmentVariable("RECALC_CS_PROD")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_PROD__)(PORT=1521))(CONNECT_DATA=(SID=__SID_PROD__)));Pooling=false;Connection Timeout=60";
string CS_DEV = Environment.GetEnvironmentVariable("RECALC_CS_DEV")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_DEV__)(PORT=1521))(CONNECT_DATA=(SID=__SID_DEV__)));Pooling=false;Connection Timeout=60";

const double BUFFER_M = 1000.0;     // corredor oficial: 1 km (identico a _recalc)
const double MIN_KM = 0.01;         // micro-movimiento (10 m)
const double CELL = 0.01;           // grilla ~1.1 km
const int SENTIDO_MUESTRA = 100;    // mayoria de las primeras tramas decide el sentido del viaje
const double SALTO_MAX_KM = 1.0;    // salto > 1 km entre puntos no cuenta (SALTO_DISTANCIA)
const double TOLERANCIA_FICHA_KM = 2.0;  // desvio eventual admitido sobre la ficha tecnica
const double PCT_DIA_YA_CUBIERTO = 0.90; // si lo ya contabilizado alcanza este % del tope
                                         // diario, se asume que el dia ya se capturo
const double BUFFER_DESVIO_M = 500.0; // Fase 2: corredor de desvio autorizado, buffer mas estricto que la ruta oficial
// NOTA: a diferencia de _recalc, aqui NO existe gate DELAY_REGISTRO (la carga por CSV
// siempre se sube dias despues del track real; ese gate rechazaria todo).
// NOTA: a diferencia de _recalc, aqui NO se compacta (1 fila de CSV = 1 fila de traza SIEMPRE),
// para que el operador pueda ver punto por punto por que se conto o no cada trama.
DateTime RANGO_MIN = new DateTime(2026, 6, 3);
DateTime RANGO_MAX = new DateTime(2026, 6, 12); // inclusive
// Periodo de referencia para el tope de viajes/vueltas por placa (ver docs/implementacionreposicion.md).
DateTime REF_MIN = new DateTime(2026, 6, 13);
DateTime REF_MAX = new DateTime(2026, 7, 2); // inclusive

string modo = null, csvPath = null, rucArg = null, usuario = null, env = "dev";
string idCargaArg = null, usuarioRevisor = null, decision = null, motivoArg = null;
// Modo lote: recorre una carpeta con una subcarpeta por RUC, carga todos sus CSV y
// deja un resumen.md dentro de cada carpeta de RUC. enLote evita que un archivo
// malo corte la corrida completa; ultimoResumen es el canal de vuelta de ModoCargar.
string carpetaArg = null;
bool enLote = false;
ResumenCarga ultimoResumen = null;
List<string> excluirViajes = new(), excluirPlacas = new();
for (int i = 0; i < args.Length; i++)
{
    switch (args[i])
    {
        case "--modo": modo = args[++i]; break;
        case "--csv": csvPath = args[++i]; break;
        case "--carpeta": carpetaArg = args[++i]; break;
        case "--ruc": rucArg = args[++i]; break;
        case "--usuario": usuario = args[++i]; break;
        case "--env": env = args[++i].ToLowerInvariant(); break;
        case "--id-carga": idCargaArg = args[++i]; break;
        case "--usuario-revisor": usuarioRevisor = args[++i]; break;
        case "--decision": decision = args[++i]; break;
        case "--motivo": motivoArg = args[++i]; break;
        case "--excluir-viajes": excluirViajes.AddRange(args[++i].Split(',', StringSplitOptions.RemoveEmptyEntries)); break;
        case "--excluir-placas": excluirPlacas.AddRange(args[++i].Split(',', StringSplitOptions.RemoveEmptyEntries).Select(p => Normaliza(p))); break;
    }
}
string CS = env == "prod" ? CS_PROD : CS_DEV;
string envLabel = env == "prod" ? "PROD (172.18.0.156/ORCL)" : "DEV (10.100.104.87/ORCLATU)";

// Mapa de columnas del archivo en curso: nombre normalizado -> indice.
// Se arma con la cabecera; si el archivo no la trae, queda el orden fijo de 11.
Dictionary<string, int> mapaCols = null;

string LimpiarCampo(string v) => v == null ? "" : v.Trim().Trim('"').Trim();

// Nombres aceptados para cada campo logico. El exportador tracking_atu llama
// RUTA a lo que el instructivo llama CODIGO_RUTA, de ahi los sinonimos.
var SINONIMOS = new Dictionary<string, string[]>()
{
    ["RUC"]       = new[] { "RUC_EMPRESA", "RUC" },
    ["PLACA"]     = new[] { "PLACA" },
    ["IMEI"]      = new[] { "IMEI", "IMEI_DISPOSITIVO" },
    ["RUTA"]      = new[] { "CODIGO_RUTA", "RUTA", "RUTA_DE_SERVICIO" },
    ["FECHA_INI"] = new[] { "FECHORA_INI_VIAJE", "FECHA_HORA_INICIO_VIAJE", "FECHA_INICIO_VIAJE" },
    ["FECHA_TRK"] = new[] { "FECHA_HORA_TRACK", "FECHA_HORA", "FECHAHORA" },
    ["LATITUD"]   = new[] { "LATITUD", "LAT" },
    ["LONGITUD"]  = new[] { "LONGITUD", "LON", "LNG" },
    ["VELOCIDAD"] = new[] { "VELOCIDAD", "VEL" },
    ["SENTIDO"]   = new[] { "SENTIDO", "SENTIDO_DEL_VIAJE" },
    ["CONDUCTOR"] = new[] { "NRO_DOC_CONDUCTOR", "DNI_CONDUCTOR", "CONDUCTOR" },
};

// Formatos de fecha admitidos, en orden de preferencia.
string[] FORMATOS_FECHA = {
    "yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd HH:mm", "yyyy-MM-ddTHH:mm:ss",
    "dd/MM/yyyy HH:mm:ss", "dd/MM/yyyy HH:mm",
    "M/d/yyyy H:mm:ss", "M/d/yyyy H:mm",
    "M/d/yyyy h:mm:ss tt", "M/d/yyyy h:mm tt",
};

// Ficha tecnica por ruta, congelada al momento del calculo (misma fuente que _recalc).
var longitudRuta = new Dictionary<string, (double ida, double vuelta)>();

// Tarifa por km segun tipo de carroceria, y carroceria por placa. Igual que en
// _recalc: se congelan AQUI para que el monto ya calculado no cambie si despues
// editan la tarifa o la carroceria del vehiculo.
var tarifas = new Dictionary<string, double>();      // TIPO_TRANSPORTE -> PAGO_POR_KM
var carroceria = new Dictionary<string, string>();   // PLACA -> CARROCERIA_SUBSIDIO

using var con = new OracleConnection(CS);
con.Open();
Console.WriteLine($"== RECALC-REPOSICION env={envLabel} modo={modo} ==");
Console.WriteLine("Conectado (solo lectura de padron/geometria + escritura SOLO en SICM_REPOEXTRA_*).");

CargarTarifasYCarroceria(con);

if (modo == "cargar") ModoCargar();
else if (modo == "lote") ModoLote();
else if (modo == "revisar") ModoRevisar();
else { Console.WriteLine("Uso: --modo cargar --csv <archivo> --ruc <ruc> --usuario <usuario> [--env dev|prod]");
       Console.WriteLine("   o --modo lote --carpeta <dir base> --usuario <usuario> [--env dev|prod]  (una subcarpeta por RUC; escribe resumen.md en cada una)"); Console.WriteLine("   o --modo revisar --id-carga <id> --usuario-revisor <u> --decision APROBADO|APROBADO_PARCIAL|RECHAZADO [--excluir-viajes id1,id2 --motivo <texto>] [--excluir-placas P1,P2 --motivo <texto>]"); Environment.Exit(1); }

// Tarifa por km (DU N.o 007-2026) y carroceria del vehiculo, ambas solo lectura.
// Mismas fuentes y mismo criterio de normalizacion que _recalc.
void CargarTarifasYCarroceria(OracleConnection c)
{
    using (var cmd = new OracleCommand(
        "SELECT TIPO_TRANSPORTE, PAGO_POR_KM FROM SICM_TARIFAS_KILOMETRAJE WHERE ESTADO = 1", c))
    using (var rd = cmd.ExecuteReader())
        while (rd.Read())
            if (!rd.IsDBNull(0) && !rd.IsDBNull(1))
                tarifas[rd.GetValue(0).ToString().Trim().ToUpperInvariant()] =
                    Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);

    using (var cmd = new OracleCommand(
        "SELECT PLACA, CARROCERIA_SUBSIDIO FROM TM_VEHICULO@DBL_ORCLATU WHERE ID_ESTADO = 1", c))
    using (var rd = cmd.ExecuteReader())
        while (rd.Read())
        {
            if (rd.IsDBNull(0) || rd.IsDBNull(1)) continue;
            var placa = Normaliza(rd.GetValue(0).ToString());
            if (!carroceria.ContainsKey(placa))
                carroceria[placa] = rd.GetValue(1).ToString().Trim().ToUpperInvariant();
        }
    Console.WriteLine($"Tarifas cargadas: {tarifas.Count} tipos. Carroceria cargada: {carroceria.Count} placas.");
}

// ================================================================ MODO CARGAR
void ModoCargar()
{
    if (csvPath == null || rucArg == null || usuario == null) { Console.WriteLine("Faltan --csv/--ruc/--usuario"); Environment.Exit(1); return; }
    if (!File.Exists(csvPath)) { Console.WriteLine($"No existe el archivo: {csvPath}"); Environment.Exit(1); return; }
    ultimoResumen = null;
    Console.WriteLine($"\n-- Archivo: {Path.GetFileName(csvPath)} (RUC {rucArg}) --");

    var lines = File.ReadAllLines(csvPath, System.Text.Encoding.UTF8);
    // Si la primera linea es cabecera, se usa para ubicar las columnas por nombre
    // y se excluye del procesamiento.
    int desdeLinea = 0;
    mapaCols = null;
    if (lines.Length > 0)
    {
        var m0 = LeerCabecera(lines[0]);
        if (m0 != null) { mapaCols = m0; desdeLinea = 1; }
    }
    Console.WriteLine(mapaCols != null
        ? $"Cabecera detectada: {mapaCols.Count} columnas ubicadas por nombre."
        : "Sin cabecera: se asume el orden fijo de 11 columnas del instructivo.");
    if (lines.Length <= desdeLinea)
    {
        Console.WriteLine("CSV vacio (solo encabezado o nada).");
        if (enLote) { ultimoResumen = new ResumenCarga { Ruc = rucArg, Archivo = Path.GetFileName(csvPath), Error = "CSV vacio (solo encabezado o nada)" }; return; }
        Environment.Exit(1); return;
    }

    string hash = Hash(File.ReadAllBytes(csvPath));

    // El lote es re-ejecutable: si este mismo archivo (RUC + nombre + hash) ya tiene
    // una carga, no se vuelve a insertar. Se reportan las cifras de la carga existente
    // para que el resumen.md del RUC siga cuadrando con el total de archivos.
    if (enLote)
    {
        var yaCargado = LeerCargaExistente(con, rucArg, Path.GetFileName(csvPath), hash);
        if (yaCargado != null)
        {
            Console.WriteLine($"Ya cargado antes: ID_CARGA={yaCargado.IdCarga}. Se omite para no duplicar.");
            ultimoResumen = yaCargado;
            return;
        }
    }

    var filas = new List<Fila>();
    for (int i = desdeLinea; i < lines.Length; i++)
    {
        var linea = lines[i];
        if (string.IsNullOrWhiteSpace(linea)) continue;
        filas.Add(ParseFila(i + 1, linea));
    }
    Console.WriteLine($"CSV leido: {filas.Count} filas de datos (archivo: {Path.GetFileName(csvPath)}, hash={hash.Substring(0, 12)}...).");

    // RUC solicitante (Paso previo a todo lo demas): la carpeta/carga es de UN RUC (--ruc). Si el CSV
    // trae filas de OTRO RUC (por error o intento de colar data ajena -- "vivos"), se marcan pero NUNCA
    // se procesan bajo esta carga, aunque esa fila sea data real y valida para su propio RUC/padron.
    string rucSolicitante = rucArg?.Trim();
    foreach (var f in filas.Where(f => f.ErrorFormato == null))
    {
        if (f.Ruc != rucSolicitante)
            f.ObsNoGuardado = $"RUC_NO_COINCIDE_SOLICITANTE (fila trae RUC={f.Ruc}, la carga es para RUC={rucSolicitante})";
    }

    // Rango autorizado: solo se PROCESAN filas 03-12 jun 2026; el resto se guarda igual, sin calcular.
    foreach (var f in filas.Where(f => f.ErrorFormato == null && f.ObsNoGuardado == null))
    {
        var fs = f.FechaIni.Value.Date;
        if (fs < RANGO_MIN || fs > RANGO_MAX) f.ObsNoGuardado = "FUERA_RANGO_AUTORIZADO (solo se repone 03-12 jun 2026)";
    }

    // Pertenencia: placa debe pertenecer al RUC+ruta segun el padron autoritativo (igual criterio que el WebSocket).
    var rucs = filas.Where(f => f.ErrorFormato == null && f.ObsNoGuardado == null).Select(f => f.Ruc).Distinct().ToList();
    var padron = CargarPadron(con, rucs);
    foreach (var f in filas.Where(f => f.ErrorFormato == null && f.ObsNoGuardado == null))
    {
        if (!padron.Contains((f.Ruc, f.Placa, f.Ruta)))
            f.ObsNoGuardado = "FUERA_DE_PADRON (placa/ruta no corresponde al RUC segun TM_VEHICULO/TR_EMPRESA_RUTA)";
    }

    var validas = filas.Where(f => f.ErrorFormato == null && f.ObsNoGuardado == null).ToList();
    Console.WriteLine($"Filas validas para calculo: {validas.Count} / {filas.Count}.");

    // Geometria: solo las rutas presentes en filas validas (igual fuente que _recalc, solo lectura).
    var rutasPresentes = validas.Select(f => f.Ruta).Distinct().ToList();
    var geo = CargarGeometria(con, rutasPresentes);

    // Desvios autorizados (Fase 2): buffer 500m, solo para las combinaciones ruta+dia presentes en filas validas.
    var combosDesvio = validas.Select(f => (f.Ruta, Dia: f.FechaIni.Value.Date)).Distinct().ToList();
    var desvios = CargarDesvios(con, combosDesvio);

    // Tope de viajes (Paso 0) y KM oficial del dia (Paso 3) -- ver docs/implementacionreposicion.md.
    var placasPresentes = validas.Select(f => f.Placa).Distinct().ToList();
    var topes = CargarTopeKm(con, placasPresentes);
    var combosPlacaDia = validas.Select(f => (f.Placa, Dia: f.FechaIni.Value.Date)).Distinct().ToList();
    var kmOficialDia = CargarKmOficialDiaVista(con, combosPlacaDia);

    // ---- Cabecera de carga (para tener ID_CARGA antes de insertar el resto) ----
    DateTime? fsMin = filas.Where(f => f.FechaIni.HasValue).Select(f => f.FechaIni.Value.Date).DefaultIfEmpty().Min();
    DateTime? fsMax = filas.Where(f => f.FechaIni.HasValue).Select(f => f.FechaIni.Value.Date).DefaultIfEmpty().Max();
    long idCarga = InsertCarga(con, rucArg, Path.GetFileName(csvPath), hash, usuario, fsMin, fsMax, filas.Count);
    Console.WriteLine($"SICM_REPOEXTRA_CARGA creada: ID_CARGA={idCarga}.");

    // ---- Procesar filas validas agrupando por (PLACA, FECHORA_INI_VIAJE), igual criterio que _recalc ----
    // Nota: las filas rechazadas (formato/rango/padron/RUC ajeno) NO se insertan en SICM_REPOEXTRA_TRAZA --
    // solo se cuentan (FILAS_FUERA_RANGO/FILAS_RECHAZO_TECNICO en SICM_REPOEXTRA_CARGA y el detalle en el
    // resumen de la carga) para no sobrecargar la base con millones de filas que nunca se van a usar.
    var porPlaca = validas.OrderBy(f => f.Placa, StringComparer.Ordinal).ThenBy(f => f.FechaTrack).ToList();

    string curPlaca = null; TripState st = null;
    long serviciosTotal = 0; double kmTotal = 0;
    long viajesValidos = 0; double kmValido = 0;   // lo efectivamente reponible
    int diasSinTopeNiFicha = 0;
    var viajesInsertados = new List<long>();
    var tripsPlacaActual = new List<TripState>();
    var combosRepuestos = new List<(string placa, DateTime dia)>();
    int diasYaCubiertos = 0;   // placa+dia descartados por haber alcanzado el umbral

    // Paso 1-2: agrupa los viajes calculados de la placa actual por dia (FECHA_SERVICIO = HoraInicio.Date),
    // aplica el tope (Paso 2, ranking por KM) y la comparacion contra KM oficial (Paso 3-4), y recien ahi
    // inserta viajes+trazas. Nada se inserta en streaming: hace falta ver TODOS los viajes de la placa+dia
    // juntos antes de decidir cuales cuentan.
    // Techo de un viaje segun su ficha tecnica: longitud de la ruta en ese sentido
    // mas la tolerancia por desvio eventual. 0 si la ruta no tiene ficha cargada.
    double TopeFicha(TripState s)
    {
        if (!longitudRuta.TryGetValue(s.Ruta, out var l)) return 0;
        double largo = s.Sentido == "I" ? l.ida : l.vuelta;
        return largo > 0 ? largo + TOLERANCIA_FICHA_KM : 0;
    }

    void FinalizarPlaca()
    {
        if (tripsPlacaActual.Count == 0) return;
        string placa = tripsPlacaActual[0].Placa;
        double tope = topes.TryGetValue(placa, out var t) ? t : 0.0;
        foreach (var grupoDia in tripsPlacaActual.GroupBy(s => s.HoraInicio.Date))
        {
            DateTime dia = grupoDia.Key;
            var trips = grupoDia.ToList();
            double oficial = kmOficialDia.TryGetValue((placa, dia), out var km) ? km : 0.0;

            // Se repone SOLO EL FALTANTE del dia. El tope diario de la placa es el techo;
            // lo que el SICM ya contabilizo ese dia se descuenta de ese techo, y el hueco
            // resultante es lo maximo que pueden aportar los viajes del CSV.
            //   tope 350, oficial 1   -> reponible 349
            //   tope 350, oficial 320 -> ya alcanzo el 90%: no se repone nada
            var ordenados = trips.OrderByDescending(s => s.Km).ToList();
            var conservados = new List<TripState>();
            var excedentes = new List<TripState>();
            double reponible = 0;
            bool diaYaCubierto = false;
            string obsGlobal = null;

            // De donde sale el techo del dia, en orden de preferencia:
            //   1) el historial de la placa (TOPE_KM_PLACA del periodo de referencia)
            //   2) si no tiene historial, la ficha tecnica de los viajes de ese dia
            //      (longitud de la ruta en su sentido + tolerancia por desvio eventual)
            bool porFicha = false;
            if (tope <= 0)
            {
                tope = ordenados.Sum(TopeFicha);
                porFicha = tope > 0;
            }

            if (tope <= 0)
            {
                // ni historial ni ficha tecnica: no hay con que medir, no se repone nada
                excedentes.AddRange(ordenados);
                diasSinTopeNiFicha++;
                obsGlobal = "SIN_TOPE_NI_FICHA (la placa no tiene historial y la ruta no tiene "
                          + "longitud cargada en la ficha tecnica)";
            }
            else if (oficial >= tope * PCT_DIA_YA_CUBIERTO)
            {
                // el dia ya se capturo: no falta nada por reponer
                diaYaCubierto = true;
                excedentes.AddRange(ordenados);
                obsGlobal = $"DIA_YA_CUBIERTO (contabilizado={oficial:F2} km alcanza el "
                          + $"{oficial / tope * 100:F1}% del tope diario={tope:F2} km"
                          + (porFicha ? ", techo por ficha tecnica)" : ", techo por historial)");
            }
            else
            {
                reponible = tope - oficial;
                // Ranking por KM: se van tomando viajes mientras quepan en el hueco. El viaje que
                // lo cruza entra COMPLETO, para que un dia no quede en cero solo porque su viaje
                // mas grande ya excedia el faltante; de ahi en adelante son excedente.
                double acumulado = 0; bool corte = false;
                foreach (var s in ordenados)
                {
                    if (!corte) { conservados.Add(s); acumulado += s.Km; if (acumulado >= reponible) corte = true; }
                    else excedentes.Add(s);
                }
            }
            double kmCapped = conservados.Sum(s => s.Km);
            bool considerar = conservados.Count > 0;

            foreach (var s in conservados)
                InsertarViajeCalculado(s, tope, oficial, flagExcedeTope: 0, flagValido: true,
                    obs: (oficial > 0
                        ? $"REPONE_FALTANTE (contabilizado={oficial:F2}, tope dia={tope:F2}, faltante={reponible:F2} km"
                        : $"SIN_KM_CONTABILIZADO (tope dia={tope:F2} km, se repone hasta ese techo")
                        + (porFicha ? ", techo por FICHA TECNICA)" : ", techo por historial)"));
            foreach (var s in excedentes)
                InsertarViajeCalculado(s, tope, oficial, flagExcedeTope: 1, flagValido: false,
                    obs: obsGlobal ?? $"EXCEDE_FALTANTE_DIA (faltante={reponible:F2} km ya cubierto por viajes de mayor KM)");

            serviciosTotal += trips.Count; kmTotal += trips.Sum(s => s.Km);
            if (diaYaCubierto) diasYaCubiertos++;
            if (considerar && oficial > 0) combosRepuestos.Add((placa, dia));
        }
        tripsPlacaActual.Clear();
    }

    void InsertarViajeCalculado(TripState s, double tope, double oficial, int flagExcedeTope, bool flagValido, string obs)
    {
        int enRuta = s.Trazas.Count(t => (t[13] as string) == "RUTA");
        int enDesvio = s.Trazas.Count(t => (t[13] as string) == "DESVIO");
        int fuera = s.Trazas.Count - enRuta - enDesvio;
        int desc = s.Trazas.Count(t => (int)t[16] == 0);
        double pct = s.Trazas.Count > 0 ? Math.Round((double)(enRuta + enDesvio) / s.Trazas.Count * 100, 2) : 0;
        long idViaje = InsertViaje(con, idCarga, s, pct, enRuta, fuera, desc, enDesvio, tope, oficial, flagExcedeTope, flagValido, obs);
        InsertTrazasDeViaje(con, idCarga, idViaje, s.Trazas);
        viajesInsertados.Add(idViaje);
        if (flagValido) { viajesValidos++; kmValido += s.Km; }
    }

    void Emitir(TripState s)
    {
        if (!s.SentidoDecidido) DecidirSentidoYClasificar(s, desvios);
        if (s.Tramas <= 1)
        {
            // No forma un viaje contabilizable, pero SI se guardan sus trazas (ID_VIAJE queda NULL).
            InsertTrazasSinViaje(con, idCarga, s.Trazas);
            return;
        }
        tripsPlacaActual.Add(s);
    }

    foreach (var f in porPlaca)
    {
        if (f.Placa != curPlaca) { if (st != null) Emitir(st); FinalizarPlaca(); curPlaca = f.Placa; st = null; }
        long tsIni = new DateTimeOffset(DateTime.SpecifyKind(f.FechaIni.Value, DateTimeKind.Local)).ToUnixTimeMilliseconds();
        if (st != null)
        {
            if (tsIni < st.TsIni) continue;
            if (tsIni > st.TsIni) { Emitir(st); st = null; }
        }
        double dist = MinDistCorredor(geo, f.Ruta, f.Lat.Value, f.Lon.Value);
        bool dentroRuta = dist <= BUFFER_M;
        if (st == null)
        {
            st = new TripState { Placa = f.Placa, Imei = f.Imei, Ruta = f.Ruta, Ruc = f.Ruc, Conductor = f.Conductor,
                SentidoPrimera = f.Sentido, Sentido = f.Sentido, TsIni = tsIni, HoraInicio = f.FechaIni.Value, Pending = new() };
            AddPending(st, f, dentroRuta, dist);
            continue;
        }
        if (!st.SentidoDecidido)
        {
            AddPending(st, f, dentroRuta, dist);
            if (st.Pending.Count >= SENTIDO_MUESTRA) DecidirSentidoYClasificar(st, desvios);
            continue;
        }
        ClasificarTrama(st, f, dentroRuta, dist, desvios);
    }
    if (st != null) Emitir(st);
    FinalizarPlaca();
    // No se marca nada en la tabla oficial: SICM_KM_SERVICIO_RECALC es solo consulta.
    // combosRepuestos queda como dato informativo de la corrida.

    int filasFueraRango = filas.Count(f => f.ErrorFormato == null && f.ObsNoGuardado != null && f.ObsNoGuardado.StartsWith("FUERA_RANGO"));
    int filasRucAjeno = filas.Count(f => f.ErrorFormato == null && f.ObsNoGuardado != null && f.ObsNoGuardado.StartsWith("RUC_NO_COINCIDE"));
    int filasRechazoTecnico = filas.Count(f => f.ErrorFormato != null || (f.ObsNoGuardado != null && !f.ObsNoGuardado.StartsWith("FUERA_RANGO")));
    UpdateCargaFinal(con, idCarga, filas.Count, filas.Count, validas.Count, filasFueraRango, filasRechazoTecnico, serviciosTotal, kmTotal);

    // Resumen de la carga: alimenta el resumen.md del lote y deja constancia de lo que
    // se llego a procesar y lo que no, agrupado por motivo.
    var rsm = new ResumenCarga
    {
        Ruc = rucArg, Archivo = Path.GetFileName(csvPath), Hash = hash, IdCarga = idCarga,
        FilasCsv = filas.Count, Procesadas = validas.Count,
        FueraRango = filasFueraRango, RucAjeno = filasRucAjeno,
        SinFechaIni = filas.Count(x => x.ObsNoGuardado != null && x.ObsNoGuardado.StartsWith("SIN_FECHA_INICIO_VIAJE")),
        FueraPadron = filas.Count(x => x.ObsNoGuardado != null && x.ObsNoGuardado.StartsWith("FUERA_DE_PADRON")),
        ErrorFormatoCnt = filas.Count(x => x.ErrorFormato != null),
        Servicios = serviciosTotal, ViajesValidos = viajesValidos,
        KmCalculado = kmTotal, KmValido = kmValido,
        DiasYaCubiertos = diasYaCubiertos, DiasSinTopeNiFicha = diasSinTopeNiFicha,
        DiasConFaltanteRepuesto = combosRepuestos.Distinct().Count(),
        Placas = validas.Select(x => x.Placa).Distinct().OrderBy(x => x, StringComparer.Ordinal).ToList(),
        Rutas = validas.Select(x => x.Ruta).Distinct().OrderBy(x => x, StringComparer.Ordinal).ToList(),
        Dias = validas.Select(x => x.FechaIni.Value.ToString("dd/MM")).Distinct().OrderBy(x => x, StringComparer.Ordinal).ToList(),
    };
    foreach (var g in filas.Where(x => x.ErrorFormato != null)
                           .GroupBy(x => "FORMATO_" + x.ErrorFormato.Split(':')[0].Split(' ')[0].Trim()))
        rsm.MotivosRechazo[g.Key] = g.Count();
    foreach (var g in filas.Where(x => x.ErrorFormato == null && x.ObsNoGuardado != null)
                           .GroupBy(x => x.ObsNoGuardado.Split(' ')[0]))
        rsm.MotivosRechazo[g.Key] = g.Count();
    ultimoResumen = rsm;

    Console.WriteLine($"\n== FIN CARGA {idCarga} == filasCSV:{filas.Count} procesadas:{validas.Count} fueraRango:{filasFueraRango} rucAjeno:{filasRucAjeno} rechazoTecnico:{filasRechazoTecnico} servicios:{serviciosTotal} kmCalculado:{kmTotal:F2} diasConFaltanteRepuesto:{combosRepuestos.Distinct().Count()} diasYaCubiertos:{diasYaCubiertos}");
    if (filasRucAjeno > 0) Console.WriteLine($"  AVISO: {filasRucAjeno} filas traian un RUC distinto al solicitante ({rucSolicitante}) -- marcadas en SICM_REPOEXTRA_TRAZA.OBS_NO_GUARDADO, NO procesadas.");
    Console.WriteLine("SICM_REPOEXTRA_CARGA actualizada: ESTADO=EN_REVISION.");
}

void AddPending(TripState st, Fila f, bool dentro, double dist)
{
    st.Pending.Add((f, dentro, dist));
    if (f.Sentido == "I") st.CntI++; else if (f.Sentido == "V") st.CntV++;
}
void DecidirSentidoYClasificar(TripState st, DesviosIndex desvios)
{
    if (st.SentidoDecidido) return;
    st.Sentido = st.CntV > st.CntI ? "V" : (st.CntI > st.CntV ? "I" : st.SentidoPrimera);
    st.SentidoDecidido = true;
    foreach (var p in st.Pending) ClasificarTrama(st, p.f, p.dentro, p.dist, desvios);
    st.Pending = null;
}
void ClasificarTrama(TripState st, Fila f, bool dentroRuta, double dist, DesviosIndex desvios)
{
    // El corredor oficial (1km) manda primero; si no matchea, se prueba el corredor de desvio
    // autorizado vigente ese dia/ruta/sentido (500m). st.Sentido ya esta decidido en este punto.
    bool dentro = dentroRuta; string origen = dentroRuta ? "RUTA" : null;
    if (!dentro)
    {
        double distDesvio = MinDistDesvio(desvios, st.Ruta, st.Sentido, f.FechaIni.Value.Date, f.Lat.Value, f.Lon.Value);
        if (distDesvio <= BUFFER_DESVIO_M) { dentro = true; origen = "DESVIO"; }
    }
    if (st.Trazas.Count == 0)
    {
        st.Tramas++;
        st.HoraUltima = f.FechaTrack.Value; st.UltLat = f.Lat.Value; st.UltLon = f.Lon.Value; st.UltDentro = dentro;
        AddTraza(st, f, dentro, dist, 0, false, dentro ? "INICIO_VIAJE" : "INICIO_FUERA_BUFFER", origen);
        return;
    }
    st.Tramas++;
    double hav = Haversine(st.UltLat, st.UltLon, f.Lat.Value, f.Lon.Value);
    double kmTramo = 0; bool contab = false; string motivo;
    if (!dentro) motivo = "FUERA_BUFFER";
    else if (!st.UltDentro) motivo = "REENTRADA";
    else if (hav > SALTO_MAX_KM) motivo = "SALTO_DISTANCIA";
    else if (hav < MIN_KM && f.Vel.GetValueOrDefault() == 0) motivo = "VELOCIDAD_CERO";
    else { kmTramo = hav; contab = true; motivo = null; }
    if (contab) st.Km += kmTramo;
    st.KmHav += hav;
    st.HoraUltima = f.FechaTrack.Value; st.UltLat = f.Lat.Value; st.UltLon = f.Lon.Value; st.UltDentro = dentro;
    AddTraza(st, f, dentro, dist, kmTramo, contab, motivo, origen);
}
void AddTraza(TripState s, Fila f, bool dentro, double dist, double kmTramo, bool contab, string motivo, string origen)
{
    // Indices (0-based): 0 NroFila,1 Ruc,2 Placa,3 Imei,4 Ruta,5 Sentido,6 FechaTrack,7 FechaIni,
    // 8 Lat,9 Lon,10 Vel,11 DentroBuffer,12 Distancia,13 OrigenMatch,14 KmTramo,15 KmAcumulado,16 Contabilizado,17 MotivoDescarte
    s.Trazas.Add(new object[]{
        f.NroFila, f.Ruc, f.Placa, f.Imei, f.Ruta, s.Sentido, f.FechaTrack.Value, f.FechaIni.Value,
        Math.Round(f.Lat.Value,6), Math.Round(f.Lon.Value,6), Math.Round(f.Vel.GetValueOrDefault(),1),
        dentro?1:0, Math.Round(Math.Min(dist,999999.99),2), (object)origen ?? DBNull.Value,
        Math.Round(kmTramo,5), Math.Round(s.Km,3), contab?1:0, (object)motivo ?? DBNull.Value
    });
}

double Haversine(double la1, double lo1, double la2, double lo2)
{
    const double R = 6371.0, D = Math.PI / 180.0;
    double dla = (la2 - la1) * D, dlo = (lo2 - lo1) * D;
    double a = Math.Sin(dla/2)*Math.Sin(dla/2) + Math.Cos(la1*D)*Math.Cos(la2*D)*Math.Sin(dlo/2)*Math.Sin(dlo/2);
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
double MinDistDesvio(DesviosIndex desvios, string ruta, string sentido, DateTime dia, double lat, double lon)
{
    if (!desvios.Data.TryGetValue((ruta, dia), out var porSentido)) return double.MaxValue;
    if (!porSentido.TryGetValue(sentido, out var grid)) return double.MaxValue;
    return MinDistGrid(grid, lat, lon);
}

Dictionary<string, Dictionary<long, List<(double lat, double lon)>>> CargarGeometria(OracleConnection c, List<string> rutas)
{
    var geo = new Dictionary<string, Dictionary<long, List<(double lat, double lon)>>>();
    if (rutas.Count == 0) return geo;
    var inClause = string.Join(",", rutas.Select((r, i) => $":r{i}"));
    var sql = $@"SELECT er.CODIGO_RUTA, rec.NLATITUD, rec.NLONGITUD,
                        er.LONGITUD_IDA, er.LONGITUD_VUELTA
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
        if (!longitudRuta.ContainsKey(ruta))
        {
            double li = rd.IsDBNull(3) ? 0 : Convert.ToDouble(rd.GetValue(3), CultureInfo.InvariantCulture);
            double lv = rd.IsDBNull(4) ? 0 : Convert.ToDouble(rd.GetValue(4), CultureInfo.InvariantCulture);
            longitudRuta[ruta] = (li, lv);
        }
        if (!geo.TryGetValue(ruta, out var grid)) { grid = new(); geo[ruta] = grid; }
        long key = CellKey(lat, lon);
        if (!grid.TryGetValue(key, out var lst)) { lst = new(); grid[key] = lst; }
        lst.Add((lat, lon));
        n++;
    }
    Console.WriteLine($"Geometria cargada (solo lectura, misma fuente que _recalc): {geo.Count} rutas, {n} puntos. "
                    + $"Ficha tecnica (longitud ida/vuelta) congelada para {longitudRuta.Count} rutas.");
    return geo;
}

// Fase 2: desvios autorizados. Replica el mismo criterio que UP_API_DESVIOS_MAPA_X_RUTA
// (version vigente por ID_DESVIO_RUTA+CODIGO_SENTIDO+CODIGO_TIPO_TRAZO, ESTADO_REGISTRO='1',
// vigente por fecha), pero como SELECT de solo lectura (no se invoca el procedure).
// Se consulta 1 vez por cada combinacion (ruta, dia) presente en las filas validas del CSV.
DesviosIndex CargarDesvios(OracleConnection c, List<(string ruta, DateTime dia)> combos)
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
    foreach (var (ruta, dia) in combos)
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
    Console.WriteLine($"Desvios autorizados (solo lectura, buffer {BUFFER_DESVIO_M:F0}m): {idx.Data.Count} combinaciones ruta+dia con desvio vigente, {totalPuntos} puntos.");
    return idx;
}

HashSet<(string ruc, string placa, string ruta)> CargarPadron(OracleConnection c, List<string> rucs)
{
    var set = new HashSet<(string, string, string)>();
    if (rucs.Count == 0) return set;
    var inClause = string.Join(",", rucs.Select((r, i) => $":u{i}"));
    var sql = $@"SELECT ter.RUC, UPPER(REPLACE(tv.PLACA,'-','')) PLACA, ter.CODIGO_RUTA
                 FROM TM_VEHICULO@DBL_ORCLATU tv
                 JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.ID_EMPRESA_RUTA = tv.ID_EMPRESA_RUTA AND ter.ID_ESTADO=1
                 JOIN TM_TARJETA_CIRCULACION@DBL_ORCLATU ttc ON ttc.ID_VEHICULO = tv.ID_VEHICULO AND ttc.ID_ESTADO IN (1,4)
                 WHERE tv.ID_ESTADO=1 AND ter.RUC IN ({inClause})";
    using var cmd = new OracleCommand(sql, c) { BindByName = true };
    for (int i = 0; i < rucs.Count; i++) cmd.Parameters.Add($"u{i}", OracleDbType.Varchar2).Value = rucs[i];
    using var rd = cmd.ExecuteReader();
    while (rd.Read()) set.Add((rd.GetString(0).Trim(), rd.GetString(1).Trim(), rd.GetString(2).Trim()));
    Console.WriteLine($"Padron cargado (solo lectura, mismo criterio que WebSocket): {set.Count} combinaciones RUC+placa+ruta.");
    return set;
}

// Tope de KM por placa (Paso 0): MAX del KM_COMERCIALES acumulado en un mismo FECHA_SERVICIO,
// dentro del periodo de referencia REF_MIN-REF_MAX (13jun-02jul). Se usa KM (no cantidad de viajes)
// porque contar viajes es enganoso: tanto en el historico como en el CSV puede haber micro-viajes /
// fragmentacion de GPS que inflan el conteo sin representar recorrido real -- el KM del dia es la
// medida directa de "cuanto es fisicamente plausible que recorra este vehiculo en un dia". Fuente:
// tabla base SICM_KM_SERVICIO_RECALC (no la vista) -- cuenta todo lo transmitido realmente, sin
// filtrar por si estaba programada. Placas sin ningun viaje en el periodo de referencia quedan con
// tope=0 (no hay historial para justificar ningun KM) -- se registra un aviso por consola.
Dictionary<string, double> CargarTopeKm(OracleConnection c, List<string> placas)
{
    var dict = new Dictionary<string, double>();
    if (placas.Count == 0) return dict;
    var inClause = string.Join(",", placas.Select((p, i) => $":p{i}"));
    var sql = $@"SELECT PLACA, MAX(KM_DIA) FROM (
                    SELECT UPPER(REPLACE(PLACA,'-','')) PLACA, FECHA_SERVICIO, SUM(KM_COMERCIALES) KM_DIA
                    FROM SICM_KM_SERVICIO_RECALC
                    WHERE FECHA_SERVICIO BETWEEN :fmin AND :fmax AND UPPER(REPLACE(PLACA,'-','')) IN ({inClause})
                    GROUP BY UPPER(REPLACE(PLACA,'-','')), FECHA_SERVICIO
                 ) GROUP BY PLACA";
    using var cmd = new OracleCommand(sql, c) { BindByName = true };
    cmd.Parameters.Add("fmin", OracleDbType.Date).Value = REF_MIN;
    cmd.Parameters.Add("fmax", OracleDbType.Date).Value = REF_MAX;
    for (int i = 0; i < placas.Count; i++) cmd.Parameters.Add($"p{i}", OracleDbType.Varchar2).Value = placas[i];
    using var rd = cmd.ExecuteReader();
    while (rd.Read()) dict[rd.GetString(0).Trim()] = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
    foreach (var p in placas) if (!dict.ContainsKey(p))
    {
        dict[p] = 0;
        Console.WriteLine($"  AVISO: placa {p} sin historial de viajes en el periodo de referencia {REF_MIN:yyyy-MM-dd}..{REF_MAX:yyyy-MM-dd} -> tope=0 km.");
    }
    Console.WriteLine($"Tope de KM/dia cargado (solo lectura, SICM_KM_SERVICIO_RECALC, periodo {REF_MIN:yyyy-MM-dd}..{REF_MAX:yyyy-MM-dd}): {dict.Count} placas.");
    return dict;
}

// KM oficial del dia (Paso 3): SUM(KM_COMERCIALES_APROBADO) de la vista oficial V_SICM_KM_SERVICIO_RECALC
// por placa+dia (el KM realmente tope-ado a largo de ruta + 2km, que es lo que se paga hoy). Si la vista
// no devuelve fila para una combinacion (placa no programada ese dia, o sin transmision), se asume 0 --
// mismo tratamiento que un 0 explicito (ver docs/implementacionreposicion.md).
Dictionary<(string placa, DateTime dia), double> CargarKmOficialDiaVista(OracleConnection c, List<(string placa, DateTime dia)> combos)
{
    var dict = new Dictionary<(string, DateTime), double>();
    if (combos.Count == 0) return dict;
    var placas = combos.Select(x => x.placa).Distinct().ToList();
    var inClause = string.Join(",", placas.Select((p, i) => $":p{i}"));
    var sql = $@"SELECT UPPER(REPLACE(PLACA,'-','')) PLACA, FECHA_SERVICIO, SUM(KM_COMERCIALES_APROBADO) KM
                 FROM V_SICM_KM_SERVICIO_RECALC
                 WHERE FECHA_SERVICIO BETWEEN :fmin AND :fmax AND UPPER(REPLACE(PLACA,'-','')) IN ({inClause})
                 GROUP BY UPPER(REPLACE(PLACA,'-','')), FECHA_SERVICIO";
    using var cmd = new OracleCommand(sql, c) { BindByName = true };
    cmd.Parameters.Add("fmin", OracleDbType.Date).Value = RANGO_MIN;
    cmd.Parameters.Add("fmax", OracleDbType.Date).Value = RANGO_MAX;
    for (int i = 0; i < placas.Count; i++) cmd.Parameters.Add($"p{i}", OracleDbType.Varchar2).Value = placas[i];
    using var rd = cmd.ExecuteReader();
    while (rd.Read())
    {
        if (rd.IsDBNull(2)) continue;
        dict[(rd.GetString(0).Trim(), rd.GetDateTime(1).Date)] = Convert.ToDouble(rd.GetValue(2), CultureInfo.InvariantCulture);
    }
    Console.WriteLine($"KM oficial del dia cargado (solo lectura, V_SICM_KM_SERVICIO_RECALC): {dict.Count} combinaciones placa+dia con KM > 0.");
    return dict;
}

// NOTA: la version original tenia aqui MarcarFlagRepuesto(), que hacia UPDATE sobre
// SICM_KM_SERVICIO_RECALC.FLAG_VIAJE_REPUESTO. Se elimino a proposito: este motor no
// escribe en tablas oficiales, solo las consulta.

long InsertCarga(OracleConnection c, string ruc, string archivo, string hash, string usuario, DateTime? fsMin, DateTime? fsMax, int filasCsvTotal)
{
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPOEXTRA_CARGA
        (RUC_EMPRESA,ARCHIVO,HASH_ARCHIVO,USUARIO_CARGA,FECHA_SERVICIO_MIN,FECHA_SERVICIO_MAX,FILAS_CSV_TOTAL,ESTADO)
        VALUES (:1,:2,:3,:4,:5,:6,:7,'CARGADO') RETURNING ID_CARGA INTO :id", c) { BindByName = false };
    cmd.Parameters.Add(":1", OracleDbType.Varchar2).Value = ruc;
    cmd.Parameters.Add(":2", OracleDbType.Varchar2).Value = archivo;
    cmd.Parameters.Add(":3", OracleDbType.Varchar2).Value = hash;
    cmd.Parameters.Add(":4", OracleDbType.Varchar2).Value = usuario;
    cmd.Parameters.Add(":5", OracleDbType.Date).Value = (object)fsMin ?? DBNull.Value;
    cmd.Parameters.Add(":6", OracleDbType.Date).Value = (object)fsMax ?? DBNull.Value;
    cmd.Parameters.Add(":7", OracleDbType.Int32).Value = filasCsvTotal;
    var outp = new OracleParameter(":id", OracleDbType.Int64, ParameterDirection.Output);
    cmd.Parameters.Add(outp);
    cmd.ExecuteNonQuery();
    new OracleCommand("COMMIT", c).ExecuteNonQuery();
    return Convert.ToInt64(((OracleDecimal)outp.Value).Value);
}
void UpdateCargaFinal(OracleConnection c, long idCarga, int filasTotal, int filasGuardadas, int filasProcesadas, int filasFueraRango, int filasRechazoTecnico, long serviciosTotal, double kmTotal)
{
    using var cmd = new OracleCommand(@"UPDATE SICM_REPOEXTRA_CARGA SET FILAS_GUARDADAS=:1, FILAS_PROCESADAS=:2,
        FILAS_FUERA_RANGO=:3, FILAS_RECHAZO_TECNICO=:4, SERVICIOS_TOTAL=:5, KM_TOTAL_CALCULADO=:6, ESTADO='EN_REVISION'
        WHERE ID_CARGA=:7", c) { BindByName = false };
    cmd.Parameters.Add(":1", OracleDbType.Int32).Value = filasGuardadas;
    cmd.Parameters.Add(":2", OracleDbType.Int32).Value = filasProcesadas;
    cmd.Parameters.Add(":3", OracleDbType.Int32).Value = filasFueraRango;
    cmd.Parameters.Add(":4", OracleDbType.Int32).Value = filasRechazoTecnico;
    cmd.Parameters.Add(":5", OracleDbType.Int64).Value = serviciosTotal;
    cmd.Parameters.Add(":6", OracleDbType.Decimal).Value = Math.Round(kmTotal, 3);
    cmd.Parameters.Add(":7", OracleDbType.Int64).Value = idCarga;
    cmd.ExecuteNonQuery();
    new OracleCommand("COMMIT", c).ExecuteNonQuery();
}
// ESTADO_REVISION inicial: 'PENDIENTE' si el viaje quedo valido para reposicion (entra al flujo normal
// de --modo revisar), 'NO_APLICA' si fue automaticamente descartado (excedente de tope o no supera el
// KM oficial) -- asi el --modo revisar (que solo toca ESTADO_REVISION='PENDIENTE') lo ignora sin cambios,
// y KM_TOTAL_APROBADO (suma solo 'APROBADO') nunca lo incluye.
long InsertViaje(OracleConnection c, long idCarga, TripState s, double pct, int enRuta, int fuera, int desc, int enDesvio,
    double topeKmPlaca, double kmOficialDia, int flagExcedeTope, bool flagValidoReposicion, string observacionAutomatica)
{
    string estadoInicial = flagValidoReposicion ? "PENDIENTE" : "NO_APLICA";
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPOEXTRA_VIAJE
        (ID_CARGA,PLACA,IMEI,CODIGO_RUTA,SENTIDO,RUC_EMPRESA,TSINITIALTRIP,FECHA_SERVICIO,HORA_INICIO,HORA_FIN,
         KM_COMERCIALES,KM_TOTALES_HAVERSINE,TRAMAS_TOTAL,TRAMAS_EN_RUTA,TRAMAS_FUERA_RUTA,TRAMAS_DESCARTADAS,
         PORCENTAJE_EN_RUTA,TRAMAS_EN_DESVIO,RESULTADO_SERVICIO,
         TOPE_KM_PLACA,KM_OFICIAL_DIA,FLAG_EXCEDE_TOPE,FLAG_VALIDO_REPOSICION,OBSERVACION_AUTOMATICA,ESTADO_REVISION,
         KM_RUTA_SENTIDO,KM_COMERCIALES_APROBADO,CARROCERIA_SUBSIDIO,MONTO_COMERCIAL_APROBADO)
        VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11,:12,:13,:14,:15,:16,:17,:18,'REPOSICION',
         :19,:20,:21,:22,:23,:24,:25,:26,:27,:28) RETURNING ID_VIAJE INTO :id", c) { BindByName = false };
    cmd.Parameters.Add(":1", OracleDbType.Int64).Value = idCarga;
    cmd.Parameters.Add(":2", OracleDbType.Varchar2).Value = s.Placa;
    cmd.Parameters.Add(":3", OracleDbType.Varchar2).Value = (object)s.Imei ?? DBNull.Value;
    cmd.Parameters.Add(":4", OracleDbType.Varchar2).Value = s.Ruta;
    cmd.Parameters.Add(":5", OracleDbType.Varchar2).Value = s.Sentido;
    cmd.Parameters.Add(":6", OracleDbType.Varchar2).Value = s.Ruc;
    cmd.Parameters.Add(":7", OracleDbType.Int64).Value = s.TsIni;
    cmd.Parameters.Add(":8", OracleDbType.Date).Value = s.HoraInicio.Date;
    cmd.Parameters.Add(":9", OracleDbType.Date).Value = s.HoraInicio;
    cmd.Parameters.Add(":10", OracleDbType.Date).Value = s.HoraUltima;
    cmd.Parameters.Add(":11", OracleDbType.Decimal).Value = Math.Round(s.Km, 3);
    cmd.Parameters.Add(":12", OracleDbType.Decimal).Value = Math.Round(s.KmHav, 3);
    cmd.Parameters.Add(":13", OracleDbType.Int32).Value = s.Tramas;
    cmd.Parameters.Add(":14", OracleDbType.Int32).Value = enRuta;
    cmd.Parameters.Add(":15", OracleDbType.Int32).Value = fuera;
    cmd.Parameters.Add(":16", OracleDbType.Int32).Value = desc;
    cmd.Parameters.Add(":17", OracleDbType.Decimal).Value = pct;
    cmd.Parameters.Add(":18", OracleDbType.Int32).Value = enDesvio;
    cmd.Parameters.Add(":19", OracleDbType.Decimal).Value = Math.Round(topeKmPlaca, 3);
    cmd.Parameters.Add(":20", OracleDbType.Decimal).Value = Math.Round(kmOficialDia, 3);
    cmd.Parameters.Add(":21", OracleDbType.Int32).Value = flagExcedeTope;
    cmd.Parameters.Add(":22", OracleDbType.Int32).Value = flagValidoReposicion ? 1 : 0;
    cmd.Parameters.Add(":23", OracleDbType.Varchar2).Value = (object)observacionAutomatica ?? DBNull.Value;
    cmd.Parameters.Add(":24", OracleDbType.Varchar2).Value = estadoInicial;

    // Ficha tecnica del sentido recorrido, KM topeado a ficha + 2 y monto por tarifa de
    // carroceria -- identico a _recalc. El monto queda NULL si el vehiculo no tiene
    // carroceria reconocida: no se inventa una tarifa por defecto (NULL != 0 soles).
    longitudRuta.TryGetValue(s.Ruta, out var fichaRuta);
    double kmRutaSentido = s.Sentido == "I" ? fichaRuta.ida : fichaRuta.vuelta;
    double kmAprobado = Math.Round(s.Km, 3) > kmRutaSentido + TOLERANCIA_FICHA_KM
        ? Math.Round(kmRutaSentido + TOLERANCIA_FICHA_KM, 2)
        : Math.Round(s.Km, 3);
    object tipoCarroceria = carroceria.TryGetValue(s.Placa.ToUpperInvariant(), out var tc) ? tc : null;
    object montoAprobado = (tipoCarroceria != null && tarifas.TryGetValue((string)tipoCarroceria, out var pagoPorKm))
        ? Math.Round(kmAprobado * pagoPorKm, 2)
        : (object)DBNull.Value;
    cmd.Parameters.Add(":25", OracleDbType.Decimal).Value = Math.Round(kmRutaSentido, 3);
    cmd.Parameters.Add(":26", OracleDbType.Decimal).Value = kmAprobado;
    cmd.Parameters.Add(":27", OracleDbType.Varchar2).Value = tipoCarroceria ?? DBNull.Value;
    cmd.Parameters.Add(":28", OracleDbType.Decimal).Value = montoAprobado;

    var outp = new OracleParameter(":id", OracleDbType.Int64, ParameterDirection.Output);
    cmd.Parameters.Add(outp);
    cmd.ExecuteNonQuery();
    new OracleCommand("COMMIT", c).ExecuteNonQuery();
    return Convert.ToInt64(((OracleDecimal)outp.Value).Value);
}
void InsertTrazasDeViaje(OracleConnection c, long idCarga, long idViaje, List<object[]> trazas) => InsertTrazasBulk(c, trazas.Select(t => AjustaTraza(t, idCarga, idViaje, null)).ToList());
void InsertTrazasSinViaje(OracleConnection c, long idCarga, List<object[]> trazas) => InsertTrazasBulk(c, trazas.Select(t => AjustaTraza(t, idCarga, null, null)).ToList());
object[] AjustaTraza(object[] t, long idCarga, long? idViaje, string obs) => new object[]{
    idCarga, (object)idViaje ?? DBNull.Value, t[0], t[1], t[2], t[3], t[4], t[5], t[6], t[7], t[8], t[9], t[10], t[11], t[12], t[13], t[14], t[15], t[16], t[17], (object)obs ?? DBNull.Value
};
// Chunkeado: un solo ArrayBindCount gigante (CSVs grandes con casi todo rechazado pueden pasar
// el millon de filas) dispara ORA-03146 (buffer invalido) en ODP.NET. Se inserta en lotes.
const int TRAZA_BATCH = 20000;
void InsertTrazasBulk(OracleConnection c, List<object[]> buf)
{
    for (int off = 0; off < buf.Count; off += TRAZA_BATCH)
        InsertTrazasBulkLote(c, buf.GetRange(off, Math.Min(TRAZA_BATCH, buf.Count - off)));
}
void InsertTrazasBulkLote(OracleConnection c, List<object[]> buf)
{
    if (buf.Count == 0) return;
    int n = buf.Count;
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPOEXTRA_TRAZA
        (ID_CARGA,ID_VIAJE,NRO_FILA_CSV,RUC_EMPRESA,PLACA,IMEI,CODIGO_RUTA,SENTIDO,FECHA_HORA,FECHORA_INI_VIAJE,
         LATITUD,LONGITUD,VELOCIDAD,DENTRO_BUFFER,DISTANCIA_RUTA,ORIGEN_MATCH,KM_TRAMO,KM_ACUMULADO,CONTABILIZADO,MOTIVO_DESCARTE,OBS_NO_GUARDADO)
        VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11,:12,:13,:14,:15,:16,:17,:18,:19,:20,:21)", c) { BindByName = false, ArrayBindCount = n };
    cmd.Parameters.Add(":1", OracleDbType.Int64, Col(buf,0), ParameterDirection.Input);
    cmd.Parameters.Add(":2", OracleDbType.Int64, Col(buf,1), ParameterDirection.Input);
    cmd.Parameters.Add(":3", OracleDbType.Int32, Col(buf,2), ParameterDirection.Input);
    cmd.Parameters.Add(":4", OracleDbType.Varchar2, Col(buf,3), ParameterDirection.Input);
    cmd.Parameters.Add(":5", OracleDbType.Varchar2, Col(buf,4), ParameterDirection.Input);
    cmd.Parameters.Add(":6", OracleDbType.Varchar2, Col(buf,5), ParameterDirection.Input);
    cmd.Parameters.Add(":7", OracleDbType.Varchar2, Col(buf,6), ParameterDirection.Input);
    cmd.Parameters.Add(":8", OracleDbType.Varchar2, Col(buf,7), ParameterDirection.Input);
    cmd.Parameters.Add(":9", OracleDbType.Date, Col(buf,8), ParameterDirection.Input);
    cmd.Parameters.Add(":10", OracleDbType.Date, Col(buf,9), ParameterDirection.Input);
    cmd.Parameters.Add(":11", OracleDbType.Decimal, Col(buf,10), ParameterDirection.Input);
    cmd.Parameters.Add(":12", OracleDbType.Decimal, Col(buf,11), ParameterDirection.Input);
    cmd.Parameters.Add(":13", OracleDbType.Decimal, Col(buf,12), ParameterDirection.Input);
    cmd.Parameters.Add(":14", OracleDbType.Int32, Col(buf,13), ParameterDirection.Input);
    cmd.Parameters.Add(":15", OracleDbType.Decimal, Col(buf,14), ParameterDirection.Input);
    cmd.Parameters.Add(":16", OracleDbType.Varchar2, Col(buf,15), ParameterDirection.Input);
    cmd.Parameters.Add(":17", OracleDbType.Decimal, Col(buf,16), ParameterDirection.Input);
    cmd.Parameters.Add(":18", OracleDbType.Decimal, Col(buf,17), ParameterDirection.Input);
    cmd.Parameters.Add(":19", OracleDbType.Int32, Col(buf,18), ParameterDirection.Input);
    cmd.Parameters.Add(":20", OracleDbType.Varchar2, Col(buf,19), ParameterDirection.Input);
    cmd.Parameters.Add(":21", OracleDbType.Varchar2, Col(buf,20), ParameterDirection.Input);
    cmd.ExecuteNonQuery();
    new OracleCommand("COMMIT", c).ExecuteNonQuery();
}
object[] Col(List<object[]> buf, int idx) { var a = new object[buf.Count]; for (int i = 0; i < buf.Count; i++) a[i] = buf[i][idx]; return a; }

// Busca una carga previa del mismo archivo (RUC + nombre + hash) y reconstruye su
// resumen desde la base, para que una re-corrida del lote no duplique nada ni
// pierda las cifras de lo que ya estaba cargado.
ResumenCarga LeerCargaExistente(OracleConnection con, string ruc, string archivo, string hash)
{
    using var cmd = con.CreateCommand();
    cmd.CommandText = @"SELECT ID_CARGA, FILAS_CSV_TOTAL, FILAS_PROCESADAS, FILAS_FUERA_RANGO,
                               FILAS_RECHAZO_TECNICO, SERVICIOS_TOTAL, KM_TOTAL_CALCULADO
                          FROM SICM_REPOEXTRA_CARGA
                         WHERE RUC_EMPRESA = :ruc AND ARCHIVO = :arch AND HASH_ARCHIVO = :hash
                         ORDER BY ID_CARGA DESC FETCH FIRST 1 ROWS ONLY";
    cmd.Parameters.Add("ruc", OracleDbType.Varchar2).Value = ruc;
    cmd.Parameters.Add("arch", OracleDbType.Varchar2).Value = archivo;
    cmd.Parameters.Add("hash", OracleDbType.Varchar2).Value = hash;
    ResumenCarga r = null;
    using (var rd = cmd.ExecuteReader())
    {
        if (!rd.Read()) return null;
        r = new ResumenCarga
        {
            Ruc = ruc, Archivo = archivo, Hash = hash, YaCargado = true,
            IdCarga = Convert.ToInt64(rd.GetValue(0)),
            FilasCsv = rd.IsDBNull(1) ? 0 : Convert.ToInt32(rd.GetValue(1)),
            Procesadas = rd.IsDBNull(2) ? 0 : Convert.ToInt32(rd.GetValue(2)),
            FueraRango = rd.IsDBNull(3) ? 0 : Convert.ToInt32(rd.GetValue(3)),
            ErrorFormatoCnt = rd.IsDBNull(4) ? 0 : Convert.ToInt32(rd.GetValue(4)),
            Servicios = rd.IsDBNull(5) ? 0 : Convert.ToInt64(rd.GetValue(5)),
            KmCalculado = rd.IsDBNull(6) ? 0 : Convert.ToDouble(rd.GetValue(6)),
        };
    }
    // Los viajes validos y las placas/rutas/dias se releen del detalle ya guardado.
    using var cmd2 = con.CreateCommand();
    cmd2.CommandText = @"SELECT COUNT(*), NVL(SUM(KM_COMERCIALES),0)
                           FROM SICM_REPOEXTRA_VIAJE
                          WHERE ID_CARGA = :id AND FLAG_VALIDO_REPOSICION = 1";
    cmd2.Parameters.Add("id", OracleDbType.Int64).Value = r.IdCarga;
    using (var rd2 = cmd2.ExecuteReader())
        if (rd2.Read()) { r.ViajesValidos = Convert.ToInt64(rd2.GetValue(0)); r.KmValido = Convert.ToDouble(rd2.GetValue(1)); }

    using var cmd3 = con.CreateCommand();
    cmd3.CommandText = @"SELECT DISTINCT PLACA, CODIGO_RUTA, TO_CHAR(FECHA_SERVICIO,'DD/MM')
                           FROM SICM_REPOEXTRA_VIAJE WHERE ID_CARGA = :id";
    cmd3.Parameters.Add("id", OracleDbType.Int64).Value = r.IdCarga;
    using (var rd3 = cmd3.ExecuteReader())
        while (rd3.Read())
        {
            if (!r.Placas.Contains(rd3.GetString(0))) r.Placas.Add(rd3.GetString(0));
            if (!r.Rutas.Contains(rd3.GetString(1))) r.Rutas.Add(rd3.GetString(1));
            if (!r.Dias.Contains(rd3.GetString(2))) r.Dias.Add(rd3.GetString(2));
        }
    return r;
}

// ================================================================== MODO LOTE
// Recorre una carpeta base donde cada subcarpeta es un RUC (sus CSV pueden estar
// sueltos o dentro de subcarpetas por ruta) y procesa TODOS sus archivos con la
// misma logica de --modo cargar: cada archivo es su propia SICM_REPOEXTRA_CARGA.
// Un archivo que falle no corta el lote: se anota y se sigue con el siguiente.
// Al terminar cada RUC escribe resumen.md en su carpeta.
void ModoLote()
{
    if (carpetaArg == null || usuario == null) { Console.WriteLine("Faltan --carpeta/--usuario"); Environment.Exit(1); return; }
    if (!Directory.Exists(carpetaArg)) { Console.WriteLine($"No existe la carpeta: {carpetaArg}"); Environment.Exit(1); return; }
    enLote = true;

    // Una subcarpeta por RUC. Si la carpeta base trae los CSV directamente, se
    // trata ella misma como la carpeta del RUC (--ruc o el nombre de la carpeta).
    var carpetas = Directory.GetDirectories(carpetaArg)
        .Where(d => Directory.GetFiles(d, "*.csv", SearchOption.AllDirectories).Length > 0)
        .OrderBy(d => d, StringComparer.Ordinal).ToList();
    if (carpetas.Count == 0 && Directory.GetFiles(carpetaArg, "*.csv", SearchOption.AllDirectories).Length > 0)
        carpetas.Add(carpetaArg);
    if (carpetas.Count == 0) { Console.WriteLine("La carpeta no contiene ningun CSV."); Environment.Exit(1); return; }

    Console.WriteLine($"Lote: {carpetas.Count} carpeta(s) de RUC bajo {carpetaArg}");
    var global = new List<ResumenCarga>();
    string rucCli = rucArg;

    foreach (var dir in carpetas)
    {
        string ruc = Path.GetFileName(dir.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
        if (!(ruc.Length == 11 && ruc.All(char.IsDigit)) && !string.IsNullOrWhiteSpace(rucCli)) ruc = rucCli.Trim();
        var archivos = Directory.GetFiles(dir, "*.csv", SearchOption.AllDirectories)
            .OrderBy(a => a, StringComparer.Ordinal).ToList();

        Console.WriteLine($"{Environment.NewLine}######## RUC {ruc} -- {archivos.Count} archivo(s) ########");
        var delRuc = new List<ResumenCarga>();
        foreach (var a in archivos)
        {
            csvPath = a; rucArg = ruc; ultimoResumen = null;
            try { ModoCargar(); }
            catch (Exception ex)
            {
                // Se registra el archivo como no procesado y el lote continua: la idea es
                // quedarse con todo lo que SI se pudo contabilizar.
                Console.WriteLine($"  ERROR procesando {Path.GetFileName(a)}: {ex.Message}");
                ultimoResumen = new ResumenCarga { Ruc = ruc, Archivo = Path.GetFileName(a), Error = ex.Message };
            }
            if (ultimoResumen == null)
                ultimoResumen = new ResumenCarga { Ruc = ruc, Archivo = Path.GetFileName(a), Error = "no genero resumen (revisar log)" };
            delRuc.Add(ultimoResumen);
        }
        EscribirResumenMd(dir, ruc, delRuc);
        global.AddRange(delRuc);
    }

    Console.WriteLine($"{Environment.NewLine}======== FIN LOTE ========");
    Console.WriteLine($"archivos:{global.Count}  conError:{global.Count(x => x.Error != null)}  " +
                      $"filasCSV:{global.Sum(x => (long)x.FilasCsv):N0}  procesadas:{global.Sum(x => (long)x.Procesadas):N0}  " +
                      $"viajes:{global.Sum(x => x.Servicios):N0}  viajesValidos:{global.Sum(x => x.ViajesValidos):N0}  " +
                      $"kmValido:{global.Sum(x => x.KmValido):N2}");
}

// Escribe el resumen.md de un RUC: una fila por archivo, el total, el desglose de
// por que no se proceso cada fila y las cargas generadas, para poder auditar la
// corrida sin entrar a la base.
void EscribirResumenMd(string dir, string ruc, List<ResumenCarga> rs)
{
    var ci = CultureInfo.InvariantCulture;
    var sb = new System.Text.StringBuilder();
    sb.AppendLine($"# Reposicion extra DU 006 -- RUC {ruc}");
    sb.AppendLine();
    sb.AppendLine($"- **Motor:** `_recalcreposicionextra` (`--modo lote`), base {(env == "prod" ? "PROD" : "DEV")}");
    sb.AppendLine($"- **Rango autorizado de reposicion:** {RANGO_MIN:dd/MM/yyyy} al {RANGO_MAX:dd/MM/yyyy}");
    sb.AppendLine($"- **Procesado el:** {DateTime.Now:dd/MM/yyyy HH:mm} por `{usuario}`");
    sb.AppendLine($"- **Carpeta:** `{dir}`");
    sb.AppendLine($"- **Archivos encontrados:** {rs.Count}");
    sb.AppendLine();
    sb.AppendLine("Los viajes ya contabilizados en `SICM_KM_SERVICIO_RECALC` se usan **solo como consulta**:");
    sb.AppendLine("esta corrida no actualiza ninguna tabla oficial ni toca nada de lo ya pagado. Todo lo");
    sb.AppendLine("calculado queda en `SICM_REPOEXTRA_CARGA` / `SICM_REPOEXTRA_VIAJE` / `SICM_REPOEXTRA_TRAZA`.");
    sb.AppendLine();

    // ---- Tabla por archivo ----
    sb.AppendLine("## Detalle por archivo");
    sb.AppendLine();
    sb.AppendLine("| Archivo | ID_CARGA | Filas CSV | Procesadas | % | Viajes | Viajes validos | KM reponible |");
    sb.AppendLine("|---|---:|---:|---:|---:|---:|---:|---:|");
    foreach (var r in rs)
    {
        if (r.Error != null)
        {
            sb.AppendLine($"| `{r.Archivo}` | -- | -- | -- | -- | -- | -- | NO PROCESADO: {r.Error} |");
            continue;
        }
        double pct = r.FilasCsv > 0 ? 100.0 * r.Procesadas / r.FilasCsv : 0;
        sb.AppendLine($"| `{r.Archivo}`{(r.YaCargado ? " *(ya cargado)*" : "")} | {r.IdCarga} | {r.FilasCsv.ToString("N0", ci)} | {r.Procesadas.ToString("N0", ci)} | " +
                      $"{pct.ToString("F2", ci)}% | {r.Servicios.ToString("N0", ci)} | {r.ViajesValidos.ToString("N0", ci)} | " +
                      $"{r.KmValido.ToString("N2", ci)} |");
    }
    var ok = rs.Where(x => x.Error == null).ToList();
    double pctT = ok.Sum(x => (long)x.FilasCsv) > 0
        ? 100.0 * ok.Sum(x => (long)x.Procesadas) / ok.Sum(x => (long)x.FilasCsv) : 0;
    sb.AppendLine($"| **TOTAL** | | **{ok.Sum(x => (long)x.FilasCsv).ToString("N0", ci)}** | " +
                  $"**{ok.Sum(x => (long)x.Procesadas).ToString("N0", ci)}** | **{pctT.ToString("F2", ci)}%** | " +
                  $"**{ok.Sum(x => x.Servicios).ToString("N0", ci)}** | **{ok.Sum(x => x.ViajesValidos).ToString("N0", ci)}** | " +
                  $"**{ok.Sum(x => x.KmValido).ToString("N2", ci)}** |");
    sb.AppendLine();

    // ---- Que NO se proceso y por que ----
    sb.AppendLine("## Filas no procesadas, por motivo");
    sb.AppendLine();
    var motivos = new Dictionary<string, int>();
    foreach (var r in ok)
        foreach (var kv in r.MotivosRechazo)
            motivos[kv.Key] = (motivos.TryGetValue(kv.Key, out var v) ? v : 0) + kv.Value;
    if (motivos.Count == 0) sb.AppendLine("Todas las filas de todos los archivos pudieron procesarse.");
    else
    {
        sb.AppendLine("| Motivo | Filas | Que significa |");
        sb.AppendLine("|---|---:|---|");
        foreach (var kv in motivos.OrderByDescending(k => k.Value))
            sb.AppendLine($"| `{kv.Key}` | {kv.Value.ToString("N0", ci)} | {ExplicaMotivo(kv.Key)} |");
    }
    sb.AppendLine();

    // ---- Resultado del calculo ----
    sb.AppendLine("## Resultado del calculo");
    sb.AppendLine();
    sb.AppendLine($"- **Placas distintas con data utilizable:** {ok.SelectMany(x => x.Placas).Distinct().Count()}");
    sb.AppendLine($"- **Rutas:** {string.Join(", ", ok.SelectMany(x => x.Rutas).Distinct().OrderBy(x => x, StringComparer.Ordinal))}");
    sb.AppendLine($"- **Dias con data dentro del rango:** {string.Join(", ", ok.SelectMany(x => x.Dias).Distinct().OrderBy(x => x, StringComparer.Ordinal))}");
    sb.AppendLine($"- **Viajes armados:** {ok.Sum(x => x.Servicios).ToString("N0", ci)} (KM Haversine contabilizado: {ok.Sum(x => x.KmCalculado).ToString("N2", ci)})");
    sb.AppendLine($"- **Viajes validos para reposicion:** {ok.Sum(x => x.ViajesValidos).ToString("N0", ci)} -> **{ok.Sum(x => x.KmValido).ToString("N2", ci)} km reponibles**");
    sb.AppendLine($"- **Placa+dia descartados por DIA_YA_CUBIERTO:** {ok.Sum(x => x.DiasYaCubiertos).ToString("N0", ci)} (lo contabilizado ya alcanza el {(PCT_DIA_YA_CUBIERTO * 100).ToString("F0", ci)}% del tope diario)");
    sb.AppendLine($"- **Placa+dia sin tope ni ficha tecnica:** {ok.Sum(x => x.DiasSinTopeNiFicha).ToString("N0", ci)}");
    sb.AppendLine($"- **Placa+dia que ya tenian KM contabilizados y se les repuso el hueco:** {ok.Sum(x => x.DiasConFaltanteRepuesto).ToString("N0", ci)}");
    sb.AppendLine($"  (los dias sin ningun KM contabilizado NO entran en ese conteo: se reponen hasta el techo");
    sb.AppendLine($"  y salen como `SIN_KM_CONTABILIZADO`. El desglose exacto por motivo esta en");
    sb.AppendLine($"  `SICM_REPOEXTRA_VIAJE.OBSERVACION_AUTOMATICA`.)");
    sb.AppendLine();

    sb.AppendLine("## Regla aplicada");
    sb.AppendLine();
    sb.AppendLine("Por cada **placa + dia** del rango:");
    sb.AppendLine();
    sb.AppendLine("1. Se lee el **techo del dia**: el tope historico de la placa; si no tiene historial, la");
    sb.AppendLine($"   longitud de ruta de la ficha tecnica de sus viajes mas {TOLERANCIA_FICHA_KM.ToString("F0", ci)} km de tolerancia por desvio.");
    sb.AppendLine("2. Se consulta (solo lectura) lo **ya contabilizado** ese dia en `SICM_KM_SERVICIO_RECALC`.");
    sb.AppendLine($"3. Si lo contabilizado alcanza el {(PCT_DIA_YA_CUBIERTO * 100).ToString("F0", ci)}% del techo, el dia se considera capturado y **no se repone nada**.");
    sb.AppendLine("4. Si no, el **faltante** (techo - contabilizado) es el maximo reponible. Los viajes del CSV");
    sb.AppendLine("   entran por ranking de KM descendente hasta llenar ese faltante; el viaje que lo cruza");
    sb.AppendLine("   entra completo y el resto queda como excedente.");
    sb.AppendLine();
    sb.AppendLine("Filtros de trama heredados: buffer de 1 km al corredor oficial, 500 m a los desvios");
    sb.AppendLine("autorizados vigentes ese dia, `SALTO_DISTANCIA` > 1 km, `VELOCIDAD_CERO`, `REENTRADA`.");
    sb.AppendLine("Una fila de CSV = una fila de traza, sin compactar, para poder auditar punto por punto.");
    sb.AppendLine();

    if (ok.Count > 0)
    {
        sb.AppendLine("## Cargas generadas");
        sb.AppendLine();
        sb.AppendLine("```sql");
        sb.AppendLine($"SELECT * FROM SICM_REPOEXTRA_CARGA WHERE ID_CARGA IN ({string.Join(", ", ok.Select(x => x.IdCarga))});");
        sb.AppendLine("```");
        sb.AppendLine();
    }

    string path = Path.Combine(dir, "resumen.md");
    File.WriteAllText(path, sb.ToString(), new System.Text.UTF8Encoding(false));
    Console.WriteLine($"  resumen.md escrito: {path}");
}

string ExplicaMotivo(string clave)
{
    if (clave.StartsWith("SIN_FECHA_INICIO_VIAJE")) return "la fila no trae FECHORA_INI_VIAJE, que es la identidad del viaje: no se puede agrupar y no se inventa";
    if (clave.StartsWith("FUERA_RANGO")) return $"el track es de un dia fuera del rango autorizado ({RANGO_MIN:dd/MM} al {RANGO_MAX:dd/MM})";
    if (clave.StartsWith("FUERA_DE_PADRON")) return "la placa/ruta no corresponde al RUC segun TM_VEHICULO / TR_EMPRESA_RUTA";
    if (clave.StartsWith("RUC_NO_COINCIDE")) return "la fila trae un RUC distinto al de la carpeta que se esta cargando";
    if (clave.StartsWith("FORMATO_campo_obligatorio_vacio")) return "falta RUC, PLACA o RUTA en la fila";
    if (clave.StartsWith("FORMATO_fecha_track_invalida")) return "FECHA_HORA_TRACK vacia o con un formato no reconocido";
    if (clave.StartsWith("FORMATO_coordenadas")) return "latitud/longitud vacias, no numericas o fuera del rango valido";
    if (clave.StartsWith("FORMATO_columnas_invalidas")) return "la fila no tiene la cantidad de columnas esperada";
    if (clave.StartsWith("FORMATO_")) return "la fila no se pudo interpretar";
    return "ver OBS_NO_GUARDADO en SICM_REPOEXTRA_TRAZA";
}

// ================================================================ MODO REVISAR
void ModoRevisar()
{
    if (idCargaArg == null || usuarioRevisor == null || decision == null) { Console.WriteLine("Faltan --id-carga/--usuario-revisor/--decision"); Environment.Exit(1); return; }
    long idCarga = long.Parse(idCargaArg);

    if (excluirViajes.Count > 0)
    {
        var inClause = string.Join(",", excluirViajes.Select((v, i) => $":v{i}"));
        using var cmd = new OracleCommand($@"UPDATE SICM_REPOEXTRA_VIAJE SET ESTADO_REVISION='EXCLUIDO', MOTIVO_EXCLUSION=:m,
            USUARIO_REVISOR=:u, FECHA_REVISION=SYSTIMESTAMP WHERE ID_CARGA=:c AND ID_VIAJE IN ({inClause})", con) { BindByName = true };
        cmd.Parameters.Add("m", OracleDbType.Varchar2).Value = motivoArg ?? "Excluido por Direccion de Operaciones";
        cmd.Parameters.Add("u", OracleDbType.Varchar2).Value = usuarioRevisor;
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        for (int i = 0; i < excluirViajes.Count; i++) cmd.Parameters.Add($"v{i}", OracleDbType.Int64).Value = long.Parse(excluirViajes[i]);
        int nAfectados = cmd.ExecuteNonQuery();
        new OracleCommand("COMMIT", con).ExecuteNonQuery();
        Console.WriteLine($"Viajes excluidos: {nAfectados}.");
    }
    if (excluirPlacas.Count > 0)
    {
        var inClause = string.Join(",", excluirPlacas.Select((v, i) => $":p{i}"));
        using var cmd = new OracleCommand($@"UPDATE SICM_REPOEXTRA_VIAJE SET ESTADO_REVISION='EXCLUIDO', MOTIVO_EXCLUSION=:m,
            USUARIO_REVISOR=:u, FECHA_REVISION=SYSTIMESTAMP WHERE ID_CARGA=:c AND PLACA IN ({inClause})", con) { BindByName = true };
        cmd.Parameters.Add("m", OracleDbType.Varchar2).Value = motivoArg ?? "Placa excluida por Direccion de Operaciones";
        cmd.Parameters.Add("u", OracleDbType.Varchar2).Value = usuarioRevisor;
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        for (int i = 0; i < excluirPlacas.Count; i++) cmd.Parameters.Add($"p{i}", OracleDbType.Varchar2).Value = excluirPlacas[i];
        int nAfectados = cmd.ExecuteNonQuery();
        new OracleCommand("COMMIT", con).ExecuteNonQuery();
        Console.WriteLine($"Viajes excluidos por placa: {nAfectados}.");
    }
    // El resto de viajes PENDIENTE pasan a APROBADO (todo lo que no se exclu explicitamente se aprueba).
    using (var cmd = new OracleCommand(@"UPDATE SICM_REPOEXTRA_VIAJE SET ESTADO_REVISION='APROBADO', USUARIO_REVISOR=:u, FECHA_REVISION=SYSTIMESTAMP
        WHERE ID_CARGA=:c AND ESTADO_REVISION='PENDIENTE'", con) { BindByName = true })
    {
        cmd.Parameters.Add("u", OracleDbType.Varchar2).Value = usuarioRevisor;
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        cmd.ExecuteNonQuery();
        new OracleCommand("COMMIT", con).ExecuteNonQuery();
    }
    // Ya no hay nada que revertir en la tabla oficial: este motor nunca la escribe.
    // Rechazar una carga solo cambia el estado dentro de SICM_REPOEXTRA_*.
    double kmAprobado;
    using (var cmd = new OracleCommand("SELECT NVL(SUM(KM_COMERCIALES),0) FROM SICM_REPOEXTRA_VIAJE WHERE ID_CARGA=:c AND ESTADO_REVISION='APROBADO'", con) { BindByName = true })
    {
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        kmAprobado = Convert.ToDouble(cmd.ExecuteScalar(), CultureInfo.InvariantCulture);
    }
    using (var cmd = new OracleCommand(@"UPDATE SICM_REPOEXTRA_CARGA SET ESTADO=:e, USUARIO_REVISOR=:u, FECHA_REVISION=SYSTIMESTAMP,
        OBSERVACION_REVISOR=:o, KM_TOTAL_APROBADO=:km WHERE ID_CARGA=:c", con) { BindByName = true })
    {
        cmd.Parameters.Add("e", OracleDbType.Varchar2).Value = decision;
        cmd.Parameters.Add("u", OracleDbType.Varchar2).Value = usuarioRevisor;
        cmd.Parameters.Add("o", OracleDbType.Varchar2).Value = (object)motivoArg ?? DBNull.Value;
        cmd.Parameters.Add("km", OracleDbType.Decimal).Value = Math.Round(kmAprobado, 3);
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        cmd.ExecuteNonQuery();
        new OracleCommand("COMMIT", con).ExecuteNonQuery();
    }
    Console.WriteLine($"SICM_REPOEXTRA_CARGA {idCarga} -> ESTADO={decision}, KM_TOTAL_APROBADO={kmAprobado:F2}.");
}

// ================================================================ PARSEO CSV
string Normaliza(string placa) => placa?.Trim().ToUpperInvariant().Replace("-", "");
string Hash(byte[] bytes) { using var sha = System.Security.Cryptography.SHA256.Create(); return Convert.ToHexString(sha.ComputeHash(bytes)).ToLowerInvariant(); }
string MapSentido(string s) => s?.Trim() switch { "0" => "I", "1" => "V", "I" => "I", "V" => "V", _ => s?.Trim() ?? "" };

// Devuelve el mapa si la linea es una cabecera reconocible; null si no lo es.
Dictionary<string, int> LeerCabecera(string linea)
{
    var partes = linea.Split('|').Select(x => LimpiarCampo(x).ToUpperInvariant().Replace(' ', '_')).ToList();
    var m = new Dictionary<string, int>();
    foreach (var (campo, nombres) in SINONIMOS)
    {
        int i = partes.FindIndex(x => nombres.Contains(x));
        if (i >= 0) m[campo] = i;
    }
    // minimo indispensable para siquiera intentar leer el archivo
    foreach (var req in new[] { "RUC", "PLACA", "RUTA", "FECHA_TRK", "LATITUD", "LONGITUD" })
        if (!m.ContainsKey(req)) return null;
    return m;
}

bool TryFecha(string v, out DateTime d)
{
    d = default;
    v = LimpiarCampo(v);
    if (v.Length == 0) return false;
    return DateTime.TryParseExact(v, FORMATOS_FECHA, CultureInfo.InvariantCulture,
                                  DateTimeStyles.None, out d)
        || DateTime.TryParse(v, CultureInfo.InvariantCulture, DateTimeStyles.None, out d);
}

Fila ParseFila(int nroFila, string linea)
{
    var f = new Fila { NroFila = nroFila };
    var partes = linea.Split('|');
    var m = mapaCols;
    if (m == null)
    {
        // sin cabecera: se mantiene el orden fijo de 11 columnas del instructivo
        if (partes.Length != 11)
            { f.ErrorFormato = $"columnas_invalidas: se esperaban 11, se encontraron {partes.Length}"; return f; }
        m = new Dictionary<string, int> { ["RUC"]=0, ["PLACA"]=1, ["IMEI"]=2, ["RUTA"]=3,
            ["FECHA_INI"]=4, ["FECHA_TRK"]=5, ["LATITUD"]=6, ["LONGITUD"]=7,
            ["VELOCIDAD"]=8, ["SENTIDO"]=9, ["CONDUCTOR"]=10 };
    }
    string Campo(string k) => m.TryGetValue(k, out var i) && i < partes.Length ? LimpiarCampo(partes[i]) : "";

    try
    {
        f.Ruc = Campo("RUC");
        f.Placa = Normaliza(Campo("PLACA"));
        f.Imei = Campo("IMEI");
        f.Ruta = Campo("RUTA");
        if (string.IsNullOrEmpty(f.Ruc) || string.IsNullOrEmpty(f.Placa) || string.IsNullOrEmpty(f.Ruta))
            { f.ErrorFormato = "campo_obligatorio_vacio (RUC/PLACA/RUTA)"; return f; }

        if (!TryFecha(Campo("FECHA_TRK"), out var ft))
            { f.ErrorFormato = $"fecha_track_invalida ('{Campo("FECHA_TRK")}')"; return f; }
        f.FechaTrack = ft;

        if (!double.TryParse(Campo("LATITUD"), NumberStyles.Float, CultureInfo.InvariantCulture, out var lat) ||
            !double.TryParse(Campo("LONGITUD"), NumberStyles.Float, CultureInfo.InvariantCulture, out var lon))
            { f.ErrorFormato = "coordenadas_invalidas"; return f; }
        if (lat < -90 || lat > 90 || lon < -180 || lon > 180)
            { f.ErrorFormato = "coordenadas_fuera_de_rango"; return f; }
        f.Lat = lat; f.Lon = lon;

        f.Vel = double.TryParse(Campo("VELOCIDAD"), NumberStyles.Float, CultureInfo.InvariantCulture, out var vel) ? vel : 0;
        f.Sentido = MapSentido(Campo("SENTIDO"));
        f.Conductor = Campo("CONDUCTOR");

        // La fecha de inicio de viaje es la identidad del viaje: sin ella no hay forma
        // de agrupar las tramas y NO se inventa. La fila se descarta y se sigue con el
        // resto del archivo, contandola aparte para el resumen.
        if (!TryFecha(Campo("FECHA_INI"), out var fi))
            { f.ObsNoGuardado = "SIN_FECHA_INICIO_VIAJE (la fila no permite armar el viaje)"; return f; }
        f.FechaIni = fi;
    }
    catch (Exception ex) { f.ErrorFormato = $"formato_invalido: {ex.Message}"; }
    return f;
}

class Fila
{
    public int NroFila;
    public string Ruc, Placa, Imei, Ruta, Sentido, Conductor;
    public DateTime? FechaIni, FechaTrack;
    public double? Lat, Lon, Vel;
    public string ErrorFormato;    // fallo de formato/estructura (no se pudo ni interpretar la fila)
    public string ObsNoGuardado;   // fuera de rango o fuera de padron (fila bien formada, pero no se procesa)
}
class TripState
{
    public string Placa, Imei, Ruta, Ruc, Sentido, Conductor;
    public long TsIni; public DateTime HoraInicio, HoraUltima;
    public double UltLat, UltLon; public bool UltDentro;
    public double Km, KmHav; public int Tramas;
    public string SentidoPrimera; public bool SentidoDecidido; public int CntI, CntV;
    public List<(Fila f, bool dentro, double dist)> Pending;
    public List<object[]> Trazas = new();
}
class DesviosIndex
{
    public Dictionary<(string ruta, DateTime dia), Dictionary<string, Dictionary<long, List<(double lat, double lon)>>>> Data = new();
}

// Resultado de procesar UN archivo CSV, para armar el resumen.md del lote.
class ResumenCarga
{
    public string Ruc, Archivo, Hash, Error;
    public bool YaCargado;   // la carga ya existia: las cifras se leyeron de la base
    public long IdCarga;
    public int FilasCsv, Procesadas, FueraRango, RucAjeno, SinFechaIni, FueraPadron, ErrorFormatoCnt;
    public long Servicios, ViajesValidos;
    public double KmCalculado, KmValido;
    public int DiasYaCubiertos, DiasSinTopeNiFicha, DiasConFaltanteRepuesto;
    public List<string> Placas = new(), Rutas = new(), Dias = new();
    public Dictionary<string, int> MotivosRechazo = new();
}
