// ==== SIMULACION (copia de _recalcrepodosextra, 24-nov-2026) ====
// Rango 03-jun..12-jun-2026. NO escribe en la BD: InsertCarga/UpdateCargaFinal/InsertViaje/InsertTrazas
// y el cierre de carga estan desactivados (solo SELECT). El resumen va a resumen_03_12jun.md.
using Oracle.ManagedDataAccess.Client;
using Oracle.ManagedDataAccess.Types;
using System.Data;
using System.Globalization;

// ============================================================================
// RECALC-REPODOSEXTRA - Copia de _recalcrepodos con UNA sola diferencia de regla: el tope de KM/dia
// de cada vehiculo es el de SU RUTA (max KM/dia que alcanzo cualquier vehiculo de esa ruta en todo el
// Periodo 1, 03-jun a 02-jul, SICM_KM_SERVICIO_PRIMERO NRO_COPIA=1), no su historico propio -- asi una
// placa sin historial no queda en tope=0. Mismo rango a reponer (13-jun al 02-jul 2026), mismas reglas
// Caso 1 / Caso 2, el Periodo 1 sigue siendo SOLO LECTURA. SIMULACION: no escribe en ninguna tabla.
// ---------------------------------------------------------------------------------------------
// (Texto original de _recalcrepodos:)
// RECALC-REPODOS - Segunda reposicion del Periodo 1 (13-jun al 02-jul 2026),
// carga extemporanea (CSV) para completar el resto del Periodo 1 (la primera
// reposicion, _recalcreposicion, cubrio 03-12 jun 2026). Proyecto NUEVO e
// independiente: NO toca _recalc/Program.cs ni _recalcreposicion/Program.cs.
//
// A diferencia de _recalcreposicion, este modulo NUNCA escribe en tablas
// oficiales (ni SICM_KM_SERVICIO_RECALC ni SICM_KM_SERVICIO_PRIMERO, ni ningun
// flag ahi) -- el Periodo 1 es SOLO LECTURA para este proceso. Todo el
// resultado vive en SICM_REPO3_CARGA / SICM_REPO3_VIAJE / SICM_REPO3_TRAZA.
//
// Reglas nuevas frente a _recalcreposicion (ver docs/implementacionreposicion2.md):
//  - NO valida programacion (PLACAS_OPERATIVAS) -- desactivado a pedido explicito del usuario,
//    el link DBL_ORCLATU no es confiable en todos los ambientes para esta verificacion.
//  - Tope historico por placa se calcula sobre TODO el Periodo 1 (03-jun a
//    02-jul), leyendo de SICM_KM_SERVICIO_PRIMERO (NRO_COPIA=1) -- NO de
//    SICM_KM_SERVICIO_RECALC (que ya diverge de la tabla congelada) ni de la
//    vista. El Periodo 1 es SIEMPRE solo lectura (SELECT) para este proceso,
//    nunca se le hace UPDATE/INSERT/DELETE.
//  - Caso 1 (placa+dia SIN KM oficial): repone lo del CSV para ese dia, topado
//    al tope historico completo (ranking por KM), y lo que entra dentro del
//    tope queda AUTO-APROBADO (ESTADO_REVISION='APROBADO' directo, sin pasar
//    por --modo revisar). Lo que excede el tope queda NO_APLICA.
//  - Caso 2 (placa+dia CON KM oficial > 0, cualquier monto): solo se considera
//    lo que ocurre DESPUES del fin del ultimo viaje oficial de ese dia (ventana
//    horaria) -- lo anterior queda NO_APLICA (evita duplicar pago sobre tiempo
//    ya oficial). Todo lo posterior a la ventana queda PENDIENTE de revision
//    manual (un area humana lo aprueba/rechaza caso por caso); el tope ya NO
//    excluye nada automaticamente aqui, solo se guarda como dato de referencia
//    (FLAG_EXCEDE_TOPE) para quien revisa.
//  - Modo "lote": procesa todas las carpetas <orden>-<ruc> bajo --carpeta-base.
//    Por empresa, validacion todo-o-nada SIN auto-correccion (si un solo
//    archivo no cumple el formato minimo, no se procesa nada de esa empresa) y
//    se escribe un resumen.md en su carpeta con el resultado.
// ============================================================================

string CS_PROD = Environment.GetEnvironmentVariable("RECALC_CS_PROD")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_PROD__)(PORT=1521))(CONNECT_DATA=(SID=__SID_PROD__)));Pooling=false;Connection Timeout=60";
string CS_DEV = Environment.GetEnvironmentVariable("RECALC_CS_DEV")
    ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST_DEV__)(PORT=1521))(CONNECT_DATA=(SID=__SID_DEV__)));Pooling=false;Connection Timeout=60";

const string RESUMEN_SIM = "resumen_03_12jun.md";
long SIM_ID = 0;
const double BUFFER_M = 1000.0;     // corredor oficial: 1 km (identico a _recalc)
const double MIN_KM = 0.01;         // micro-movimiento (10 m)
const double CELL = 0.01;           // grilla ~1.1 km
const int SENTIDO_MUESTRA = 100;    // mayoria de las primeras tramas decide el sentido del viaje
const double SALTO_MAX_KM = 1.0;    // salto > 1 km entre puntos no cuenta (SALTO_DISTANCIA)
const double BUFFER_DESVIO_M = 500.0; // corredor de desvio autorizado, buffer mas estricto que la ruta oficial
string[] FORMATOS_FECHA = { "yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd'T'HH:mm:ss" }; // REPODOSEXTRA: acepta separador espacio o ISO T
// NOTA: a diferencia de _recalc, aqui NO existe gate DELAY_REGISTRO (la carga por CSV
// siempre se sube dias despues del track real; ese gate rechazaria todo).
// NOTA: a diferencia de _recalc, aqui NO se compacta (1 fila de CSV = 1 fila de traza SIEMPRE),
// para que el operador pueda ver punto por punto por que se conto o no cada trama.
DateTime RANGO_MIN = new DateTime(2026, 6, 3);   // SIMULACION
DateTime RANGO_MAX = new DateTime(2026, 6, 12); // SIMULACION, inclusive
// Periodo de referencia para el tope de KM/dia por placa: TODO el Periodo 1 (03-jun a 02-jul),
// leido de SICM_KM_SERVICIO_PRIMERO (ver docs/implementacionreposicion2.md).
DateTime REF_MIN = new DateTime(2026, 6, 3);
DateTime REF_MAX = new DateTime(2026, 7, 2); // inclusive

string modo = null, csvPath = null, rucArg = null, usuario = null, env = "dev";
string idCargaArg = null, usuarioRevisor = null, decision = null, motivoArg = null;
string carpetaBase = null, soloRuc = null, carpetaEntrada = null, carpetaSalida = null;
string placasExcluidasPath = null; // REPODOSEXTRA: --placas-excluidas <txt> (1 placa por linea)
List<string> excluirViajes = new(), excluirPlacas = new();
for (int i = 0; i < args.Length; i++)
{
    switch (args[i])
    {
        case "--modo": modo = args[++i]; break;
        case "--csv": csvPath = args[++i]; break;
        case "--ruc": rucArg = args[++i]; break;
        case "--usuario": usuario = args[++i]; break;
        case "--env": env = args[++i].ToLowerInvariant(); break;
        case "--id-carga": idCargaArg = args[++i]; break;
        case "--usuario-revisor": usuarioRevisor = args[++i]; break;
        case "--decision": decision = args[++i]; break;
        case "--motivo": motivoArg = args[++i]; break;
        case "--excluir-viajes": excluirViajes.AddRange(args[++i].Split(',', StringSplitOptions.RemoveEmptyEntries)); break;
        case "--excluir-placas": excluirPlacas.AddRange(args[++i].Split(',', StringSplitOptions.RemoveEmptyEntries).Select(p => Normaliza(p))); break;
        case "--carpeta-base": carpetaBase = args[++i]; break;
        case "--solo-ruc": soloRuc = args[++i]; break;
        case "--carpeta-entrada": carpetaEntrada = args[++i]; break;
        case "--carpeta-salida": carpetaSalida = args[++i]; break;
        case "--placas-excluidas": placasExcluidasPath = args[++i]; break;
    }
}

// REPODOSEXTRA: placas ya gestionadas para pago con el area SSTR-ATU -> su reposicion se rechaza siempre.
var placasGestionadasSstr = new HashSet<string>(StringComparer.Ordinal);
if (placasExcluidasPath != null)
{
    if (!File.Exists(placasExcluidasPath)) { Console.WriteLine($"No existe el archivo de placas excluidas: {placasExcluidasPath}"); Environment.Exit(1); }
    foreach (var l in File.ReadAllLines(placasExcluidasPath)) { var pl = Normaliza(l); if (!string.IsNullOrEmpty(pl)) placasGestionadasSstr.Add(pl); }
    Console.WriteLine($"Placas gestionadas con SSTR-ATU (se rechaza su reposicion): {placasGestionadasSstr.Count} -> {string.Join(",", placasGestionadasSstr.OrderBy(x => x))}");
}

// modo prefiltrar: solo lee/escribe archivos en disco, NO toca Oracle -- se resuelve antes de abrir
// la conexion para no depender de --env ni de la disponibilidad de la BD.
if (modo == "prefiltrar") { ModoPrefiltrar(); return; }

string CS = env == "prod" ? CS_PROD : CS_DEV;
string envLabel = env == "prod" ? "PROD (172.18.0.156/ORCL)" : "DEV (10.100.104.87/ORCLATU)";

using var con = new OracleConnection(CS);
con.Open();
Console.WriteLine($"== RECALC-REPODOSEXTRA env={envLabel} modo={modo} ==");
Console.WriteLine("Conectado (solo lectura de padron/geometria/periodo1 + escritura SOLO en SICM_REPO3_*).");

if (modo == "cargar") ModoCargar();
else if (modo == "revisar") ModoRevisar();
else if (modo == "lote") ModoLote();
else
{
    Console.WriteLine("Uso: --modo cargar --csv <archivo> --ruc <ruc> --usuario <usuario> [--env dev|prod]");
    Console.WriteLine("   o --modo revisar --id-carga <id> --usuario-revisor <u> --decision APROBADO|APROBADO_PARCIAL|RECHAZADO [--excluir-viajes id1,id2 --motivo <texto>] [--excluir-placas P1,P2 --motivo <texto>]");
    Console.WriteLine("   o --modo lote --carpeta-base <carpeta> --usuario <usuario> [--env dev|prod] [--solo-ruc <ruc>]");
    Console.WriteLine("   o --modo prefiltrar --carpeta-entrada <carpeta con .csv originales> --carpeta-salida <carpeta nueva>");
    Environment.Exit(1);
}

// ================================================================ MODO PREFILTRAR (archivos consolidados enormes)
// Companion de --modo lote para empresas cuyos CSV son demasiado grandes para el enfoque actual
// (ValidarArchivoMinimo/ProcesarArchivo cargan el archivo entero en memoria via File.ReadAllLines +
// List<Fila> -- para un solo archivo de varios GB eso puede acercarse o superar la RAM disponible y
// el proceso se cuelga por presion de memoria/paginacion, no por error de codigo). Este modo NO toca
// Oracle ni valida nada: solo lee cada CSV LINEA POR LINEA (memoria constante) y lo reparte en:
//  - un archivo por dia dentro de la ventana de reposicion (13-jun a 02-jul), y
//  - un archivo "_otros.csv" con toda fila que no tenga 11 columnas o cuya fecha no parsee -- esas
//    filas NO se descartan (se preservan intactas) para que --modo lote las siga viendo y el
//    validador de cero tolerancia las siga pudiendo rechazar si de verdad estan mal formadas.
// Las filas bien formadas pero fuera de la ventana 13-jun..02-jul SI se descartan aqui (igual que hoy
// ProcesarArchivo las marca FUERA_RANGO_AUTORIZADO y nunca las guarda en SICM_REPO3_*). Los archivos
// ORIGINALES nunca se tocan -- todo se escribe en --carpeta-salida.
void ModoPrefiltrar()
{
    if (carpetaEntrada == null || carpetaSalida == null) { Console.WriteLine("Faltan --carpeta-entrada/--carpeta-salida"); Environment.Exit(1); return; }
    if (!Directory.Exists(carpetaEntrada)) { Console.WriteLine($"No existe la carpeta de entrada: {carpetaEntrada}"); Environment.Exit(1); return; }
    Directory.CreateDirectory(carpetaSalida);

    var archivos = Directory.GetFiles(carpetaEntrada, "*.csv").OrderBy(f => f, StringComparer.Ordinal).ToList();
    if (archivos.Count == 0) { Console.WriteLine("No hay archivos .csv en la carpeta de entrada."); Environment.Exit(1); return; }
    Console.WriteLine($"Prefiltrando {archivos.Count} archivo(s) de {carpetaEntrada} hacia {carpetaSalida} (ventana {RANGO_MIN:yyyy-MM-dd}..{RANGO_MAX:yyyy-MM-dd}).");

    foreach (var archivo in archivos)
    {
        string baseName = Path.GetFileNameWithoutExtension(archivo);
        Console.WriteLine($"\n-- {Path.GetFileName(archivo)} --");
        var writers = new Dictionary<string, StreamWriter>();
        string header;
        long total = 0, dentro = 0, fueraRango = 0, otros = 0;

        StreamWriter GetWriter(string key)
        {
            if (!writers.TryGetValue(key, out var w))
            {
                string path = Path.Combine(carpetaSalida, $"{baseName}_{key}.csv");
                w = new StreamWriter(path, false, System.Text.Encoding.UTF8);
                w.WriteLine(header);
                writers[key] = w;
            }
            return w;
        }

        using (var reader = new StreamReader(archivo, System.Text.Encoding.UTF8))
        {
            header = reader.ReadLine();
            if (header == null) { Console.WriteLine("  archivo vacio, se omite."); continue; }
            string linea;
            while ((linea = reader.ReadLine()) != null)
            {
                if (string.IsNullOrWhiteSpace(linea)) continue;
                total++;
                var partes = linea.Split('|');
                bool esOtros = true;
                if (partes.Length == 11 &&
                    DateTime.TryParseExact(partes[4].Trim(), "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture, DateTimeStyles.None, out var fecha))
                {
                    esOtros = false;
                    var dia = fecha.Date;
                    if (dia < RANGO_MIN || dia > RANGO_MAX) fueraRango++;
                    else { dentro++; GetWriter(dia.ToString("yyyy-MM-dd")).WriteLine(linea); }
                }
                if (esOtros) { otros++; GetWriter("otros").WriteLine(linea); }
                if (total % 2_000_000 == 0) Console.WriteLine($"  ... {total} filas leidas");
            }
        }
        foreach (var w in writers.Values) { w.Flush(); w.Dispose(); }
        Console.WriteLine($"  total:{total} dentroVentana:{dentro} descartadasFueraRango:{fueraRango} otros(preservadas_sin_filtrar):{otros} -> {writers.Count} archivo(s) de salida.");
    }
    Console.WriteLine("\n== FIN PREFILTRADO ==");
}

// ================================================================ MODO CARGAR (un solo archivo)
void ModoCargar()
{
    if (csvPath == null || rucArg == null || usuario == null) { Console.WriteLine("Faltan --csv/--ruc/--usuario"); Environment.Exit(1); return; }
    var r = ProcesarArchivo(csvPath, rucArg, usuario, null, CargarYaRepuesto(con, rucArg));
    if (r.Errores.Count > 0)
    {
        foreach (var e in r.Errores) Console.WriteLine(e);
        Environment.Exit(1);
    }
}

// ================================================================ MODO LOTE (todas las empresas)
// Recorre --carpeta-base, procesa cada subcarpeta "<orden>-<ruc>" (ej. 070-20121952140). La validacion
// todo-o-nada es POR ARCHIVO, no por empresa: cada archivo de la carpeta se valida independientemente
// (sin auto-correccion); el que no cumple el formato minimo se descarta (no se procesa, queda anotado en
// el resumen con su motivo), pero los demas archivos de la misma empresa que SI pasan se procesan
// igual con normalidad. La empresa queda NO FAVORABLE unicamente si NINGUNO de sus archivos pasa (o la
// carpeta esta vacia) -- si al menos uno se procesa, queda FAVORABLE con una nota de los descartados.
void ModoLote()
{
    if (carpetaBase == null || usuario == null) { Console.WriteLine("Faltan --carpeta-base/--usuario"); Environment.Exit(1); return; }
    if (!Directory.Exists(carpetaBase)) { Console.WriteLine($"No existe la carpeta base: {carpetaBase}"); Environment.Exit(1); return; }

    var carpetas = Directory.GetDirectories(carpetaBase)
        .Select(d => new DirectoryInfo(d))
        // REPODOSEXTRA: carpetas "<RUC>_<RAZON>" (ej. 20139392923_EMPRESA_DE_TRANSPORTES_SENOR_DEL_MAR); se acepta tambien el formato anterior "<orden>-<ruc>".
        .Where(d => System.Text.RegularExpressions.Regex.IsMatch(d.Name, @"^\d{11}_") || System.Text.RegularExpressions.Regex.IsMatch(d.Name, @"^\d+-\d{11}$"))
        .OrderBy(d => d.Name, StringComparer.Ordinal)
        .ToList();
    if (soloRuc != null) carpetas = carpetas.Where(d => RucDeCarpeta(d.Name) == soloRuc.Trim()).ToList();
    Console.WriteLine($"Empresas a procesar: {carpetas.Count} (carpeta base: {carpetaBase}).");

    int nFavorables = 0, nNoFavorables = 0;
    foreach (var carpeta in carpetas)
    {
        string ruc = RucDeCarpeta(carpeta.Name);

        // Idempotencia: si esta empresa ya tiene un resumen.md de una corrida anterior, se omite --
        // asi el lote se puede re-lanzar tal cual (ej. despues de un corte) sin reprocesar de nuevo
        // empresas ya resueltas (algunas tienen archivos multi-GB y tardan varios minutos).
        string resumenPath = Path.Combine(carpeta.FullName, RESUMEN_SIM);
        if (File.Exists(resumenPath))
        {
            Console.WriteLine($"\n=== {carpeta.Name} == OMITIDA (ya tiene resumen.md de una corrida anterior) ===");
            continue;
        }

        // resumen.md (escrito por una corrida anterior de este mismo modo) NO es data de la empresa --
        // si no se excluye, una segunda corrida sobre la misma carpeta lo toma como archivo a validar y
        // siempre falla.
        var archivos = Directory.GetFiles(carpeta.FullName, "*", SearchOption.AllDirectories) // REPODOSEXTRA: incluye subcarpetas
            .Where(f => !f.EndsWith(".md", StringComparison.OrdinalIgnoreCase))
            .OrderBy(f => f, StringComparer.Ordinal).ToList();
        Console.WriteLine($"\n=== {carpeta.Name} ({archivos.Count} archivo(s)) ===");

        if (archivos.Count == 0)
        {
            Console.WriteLine("  RECHAZADO: la carpeta no tiene ningun archivo.");
            EscribirResumen(carpeta.FullName, ruc, false, new List<string> { "La carpeta no tiene ningun archivo." }, null, null);
            nNoFavorables++;
            continue;
        }

        // Se parsea cada archivo UNA sola vez aqui (no dos): el resultado (filas ya parseadas) se
        // reutiliza directo en ProcesarArchivo si todo pasa la validacion, en vez de volver a leer y
        // parsear el archivo desde disco. Para archivos grandes (cientos de MB+) esto es la diferencia
        // entre procesar en minutos u horas. PERO esto retiene en RAM el parseo de TODOS los archivos
        // de la empresa a la vez (por la regla todo-o-nada) -- para una empresa cuyo total acumulado es
        // multi-GB (ej. Huascar, 3 archivos ~6GB), eso se acerca o supera la RAM disponible y el proceso
        // se cuelga por presion de memoria/paginacion (no por error de codigo -- asi se detecto esto).
        // Por eso, si el total acumulado de la empresa supera UMBRAL_LIVIANO_BYTES, se usa en cambio un
        // modo liviano: valida cada archivo en streaming SIN retener las filas parseadas (memoria
        // constante, no crece con el tamano del archivo), y en el procesamiento posterior cada archivo
        // se vuelve a leer/parsear individualmente (double-parse solo para este caso), de modo que el
        // pico de memoria queda acotado al archivo mas grande de la empresa, no a la suma de todos.
        const long UMBRAL_LIVIANO_BYTES = 1_500_000_000L; // 1.5 GB acumulados por empresa
        long totalBytesEmpresa = archivos.Sum(a => new FileInfo(a).Length);
        bool modoLiviano = true; // REPODOSEXTRA (memoria): siempre streaming, nunca se retienen las filas de todos los archivos
        if (modoLiviano)
            Console.WriteLine($"  Empresa grande ({totalBytesEmpresa / 1024 / 1024} MB acumulados > {UMBRAL_LIVIANO_BYTES / 1024 / 1024} MB): validacion en modo liviano (streaming, sin retener en memoria).");

        var archivosRechazados = new List<(string nombre, List<string> errores)>();
        var archivosValidos = new List<string>();
        var filasPorArchivo = new Dictionary<string, List<Fila>>();
        var avisosArchivo = new Dictionary<string, List<string>>();
        foreach (var a in archivos)
        {
            if (modoLiviano)
            {
                var (ok, errores) = ValidarArchivoLiviano(a);
                if (!ok) archivosRechazados.Add((Path.GetFileName(a), errores));
                else { archivosValidos.Add(a); if (errores.Count > 0) avisosArchivo[Path.GetFileName(a)] = errores; }
            }
            else
            {
                var (ok, errores, filasArchivo) = ValidarArchivoMinimo(a);
                if (!ok) archivosRechazados.Add((Path.GetFileName(a), errores));
                else { archivosValidos.Add(a); filasPorArchivo[a] = filasArchivo; if (errores.Count > 0) avisosArchivo[Path.GetFileName(a)] = errores; }
            }
        }

        if (archivosValidos.Count == 0)
        {
            Console.WriteLine($"  RECHAZADO: ningun archivo de esta empresa cumple el formato minimo -- no se procesa nada.");
            var detalle = archivosRechazados.SelectMany(x => x.errores.Select(e => $"{x.nombre} -- {e}")).ToList();
            EscribirResumen(carpeta.FullName, ruc, false, detalle, null, null);
            nNoFavorables++;
            continue;
        }

        if (archivosRechazados.Count > 0)
            Console.WriteLine($"  {archivosRechazados.Count} de {archivos.Count} archivo(s) NO cumplen el formato minimo -- se descartan (no se procesan), pero se sigue con los {archivosValidos.Count} restantes.");

        // REPODOSEXTRA: el archivo mas grande (ej. el consolidado) va primero; los individuales que repitan
        // placa+dia ya repuesto se rechazan por DUPLICADO_YA_REPUESTO. Tambien se cargan las placa+dia que esta
        // empresa ya tiene registradas en SICM_REPO3_VIAJE de corridas anteriores.
        archivosValidos = archivosValidos.OrderByDescending(a => new FileInfo(a).Length).ThenBy(a => a, StringComparer.Ordinal).ToList();
        var yaRepuesto = CargarYaRepuesto(con, ruc);
        Console.WriteLine("  Procesando archivo(s) valido(s)...");
        var resultados = new List<ResultadoCarga>();
        foreach (var a in archivosValidos)
        {
            Console.WriteLine($"  -- {Path.GetFileName(a)} --");
            var rc = ProcesarArchivo(a, ruc, usuario, modoLiviano ? null : filasPorArchivo[a], yaRepuesto);
            if (avisosArchivo.TryGetValue(Path.GetFileName(a), out var av)) rc.Avisos.AddRange(av);
            resultados.Add(rc);
            filasPorArchivo.Remove(a); // libera memoria del archivo ya procesado
            GC.Collect(); GC.WaitForPendingFinalizers(); GC.Collect();
            Console.WriteLine($"  [memoria] proceso: {System.Diagnostics.Process.GetCurrentProcess().WorkingSet64 / 1024 / 1024} MB tras {Path.GetFileName(a)}");
        }
        // REPODOSEXTRA: si ningun archivo llego a insertar datos (sin datos suficientes), la empresa queda NO FAVORABLE
        // -- igual se deja el resumen.md con el detalle de por que.
        bool algunoInsertado = resultados.Any(r => r.IdCarga > 0);
        if (algunoInsertado) nFavorables++; else nNoFavorables++;
        EscribirResumen(carpeta.FullName, ruc, algunoInsertado,
            algunoInsertado ? null : resultados.SelectMany(r => r.Errores.Select(e => $"{r.Archivo} -- {e}")).ToList(),
            resultados, archivosRechazados.Count > 0 ? archivosRechazados : null);
    }
    Console.WriteLine($"\n== FIN LOTE == empresas:{carpetas.Count} favorables:{nFavorables} noFavorables:{nNoFavorables}");
}

// REPODOSEXTRA: placa+dia que este RUC ya tiene registrados en SICM_REPO3_VIAJE (corridas anteriores).
Dictionary<(string placa, DateTime dia), string> CargarYaRepuesto(OracleConnection c, string ruc)
{
    var d = new Dictionary<(string, DateTime), string>();
    using var cmd = new OracleCommand(@"SELECT v.PLACA, v.FECHA_SERVICIO, MIN(ca.ARCHIVO) FROM SICM_REPO3_VIAJE v
        JOIN SICM_REPO3_CARGA ca ON ca.ID_CARGA = v.ID_CARGA WHERE v.RUC_EMPRESA = :r GROUP BY v.PLACA, v.FECHA_SERVICIO", c) { BindByName = true };
    cmd.Parameters.Add("r", OracleDbType.Varchar2).Value = ruc?.Trim();
    using var rd = cmd.ExecuteReader();
    while (rd.Read()) d[(rd.GetString(0).Trim(), rd.GetDateTime(1).Date)] = $"corrida anterior ({rd.GetString(2)})";
    if (d.Count > 0) Console.WriteLine($"  Anti-duplicado: {d.Count} placa+dia de este RUC ya registrados en SICM_REPO3_VIAJE.");
    return d;
}

string RucDeCarpeta(string nombre) => System.Text.RegularExpressions.Regex.IsMatch(nombre, @"^\d{11}_") ? nombre.Substring(0, 11) : nombre.Split('-').Last();

// Validacion todo-o-nada de un archivo, SIN auto-correccion (ej. bytes nulos como el caso San Felipe
// NO se limpian aqui -- si el parseo de fecha falla por eso, el archivo simplemente no pasa). Reutiliza
// ParseFila (el mismo parser real) para que "pasa la validacion" y "se puede procesar" sean exactamente
// el mismo criterio -- cero tolerancia: una sola fila de datos mal formada rechaza el archivo completo.
// Devuelve tambien las filas YA parseadas (si paso) para que ProcesarArchivo no tenga que releer y
// re-parsear el archivo desde disco una segunda vez -- en archivos grandes (cientos de MB) parsear dos
// veces duplicaba el tiempo de procesamiento.
(bool ok, List<string> errores, List<Fila> filas) ValidarArchivoMinimo(string csvPathP)
{
    var errores = new List<string>();
    if (!File.Exists(csvPathP)) { errores.Add("No existe el archivo."); return (false, errores, null); }

    using (var fs = File.OpenRead(csvPathP))
    {
        var firma = new byte[4];
        int leido = fs.Read(firma, 0, 4);
        if (leido == 4 && firma[0] == 0x50 && firma[1] == 0x4B && firma[2] == 0x03 && firma[3] == 0x04)
        {
            errores.Add("El archivo es un binario (.xlsx/.zip comprimido), no un CSV de texto plano.");
            return (false, errores, null);
        }
    }

    var lines = File.ReadAllLines(csvPathP, System.Text.Encoding.UTF8);
    if (lines.Length < 2) { errores.Add("CSV vacio (solo encabezado o nada)."); return (false, errores, null); }

    var filas = new List<Fila>(lines.Length - 1);
    for (int i = 1; i < lines.Length; i++)
    {
        var linea = lines[i];
        if (string.IsNullOrWhiteSpace(linea)) continue;
        var f = ParseFila(i + 1, linea);
        filas.Add(f);
        if (f.ErrorFormato != null && errores.Count < 5)
            errores.Add($"fila {i + 1}: {f.ErrorFormato} -- contenido: \"{linea.Substring(0, Math.Min(150, linea.Length))}\"");
    }
    // REPODOSEXTRA: TOLERANTE. Una fila mal formada (ej. caracter basura en un viaje) NO rechaza el archivo:
    // se salta (queda como rechazo tecnico, ver ProcesarArchivo) y se sigue con las demas, por si la data
    // siguiente vino corregida. El archivo solo se rechaza si NINGUNA fila cumple el formato (no es el formato
    // esperado o no trae datos). Los errores encontrados (hasta 5 ejemplos) se reportan igual en el resumen.md.
    int nBuenas = filas.Count(f => f.ErrorFormato == null);
    if (nBuenas == 0)
    {
        if (filas.Count == 0) errores.Add("CSV vacio (solo encabezado o nada).");
        errores.Insert(0, $"ninguna de las {filas.Count} filas cumple el formato (11 columnas separadas por '|', fechas yyyy-MM-dd HH:mm:ss o yyyy-MM-ddTHH:mm:ss, coordenadas validas).");
        return (false, errores, null);
    }
    int nMalas = filas.Count - nBuenas;
    if (nMalas > 0) errores.Insert(0, $"AVISO (no bloquea): {nMalas} de {filas.Count} filas no cumplen el formato y se saltaron; se procesan las {nBuenas} restantes.");
    return (true, errores, filas);
}

// Misma validacion todo-o-nada que ValidarArchivoMinimo (mismo ParseFila, mismo criterio de cero
// tolerancia), pero en streaming (StreamReader linea por linea) y SIN retener las filas parseadas --
// cada Fila se descarta apenas se revisa. Memoria constante, no crece con el tamano del archivo. Se usa
// para empresas cuyo total acumulado es muy grande (ver UMBRAL_LIVIANO_BYTES en ModoLote): a cambio de
// volver a leer/parsear el archivo una segunda vez durante el procesamiento (si la empresa pasa la
// validacion), el pico de memoria queda acotado a UN archivo a la vez, no a la suma de todos.
(bool ok, List<string> errores) ValidarArchivoLiviano(string csvPathP)
{
    var errores = new List<string>();
    if (!File.Exists(csvPathP)) { errores.Add("No existe el archivo."); return (false, errores); }

    using (var fs = File.OpenRead(csvPathP))
    {
        var firma = new byte[4];
        int leido = fs.Read(firma, 0, 4);
        if (leido == 4 && firma[0] == 0x50 && firma[1] == 0x4B && firma[2] == 0x03 && firma[3] == 0x04)
        {
            errores.Add("El archivo es un binario (.xlsx/.zip comprimido), no un CSV de texto plano.");
            return (false, errores);
        }
    }

    bool huboFilas = false; long nBuenasL = 0, nMalasL = 0;
    using (var reader = new StreamReader(csvPathP, System.Text.Encoding.UTF8))
    {
        string header = reader.ReadLine();
        if (header == null) { errores.Add("CSV vacio (solo encabezado o nada)."); return (false, errores); }
        int i = 1;
        string linea;
        while ((linea = reader.ReadLine()) != null)
        {
            i++;
            if (string.IsNullOrWhiteSpace(linea)) continue;
            huboFilas = true;
            var f = ParseFila(i, linea);
            if (f.ErrorFormato == null) nBuenasL++;
            else
            {
                nMalasL++;
                if (errores.Count < 5)
                    errores.Add($"fila {i}: {f.ErrorFormato} -- contenido: \"{linea.Substring(0, Math.Min(150, linea.Length))}\"");
            }
        }
    }
    if (!huboFilas) { errores.Add("CSV vacio (solo encabezado o nada)."); return (false, errores); }
    // REPODOSEXTRA: TOLERANTE (mismo criterio que ValidarArchivoMinimo).
    if (nBuenasL == 0) { errores.Insert(0, $"ninguna de las {nMalasL} filas cumple el formato (11 columnas separadas por '|', fechas yyyy-MM-dd HH:mm:ss o yyyy-MM-ddTHH:mm:ss, coordenadas validas)."); return (false, errores); }
    if (nMalasL > 0) errores.Insert(0, $"AVISO (no bloquea): {nMalasL} de {nBuenasL + nMalasL} filas no cumplen el formato y se saltaron; se procesan las {nBuenasL} restantes.");
    return (true, errores);
}

// REPODOSEXTRA: seccion con las reglas propias de esta reposicion (limpieza de caracteres, duplicados, placas SSTR).
void AgregarReglasExtra(System.Text.StringBuilder sb, List<ResultadoCarga> resultados)
{
    if (resultados == null || resultados.Count == 0) return;
    sb.AppendLine("## Reglas de esta reposicion (duplicados, placas SSTR-ATU, caracteres especiales)");
    sb.AppendLine();
    sb.AppendLine("| Archivo | Orden | Filas con caracteres especiales limpiados | Filas duplicadas (placa+dia ya repuesto) | Ya repuesto en | Filas de placas gestionadas SSTR-ATU | Placas SSTR detectadas |");
    sb.AppendLine("|---|---|---|---|---|---|---|");
    int orden = 0;
    foreach (var r in resultados)
        sb.AppendLine($"| {r.Archivo} | {++orden} | {r.FilasLimpiadas} | {r.FilasDuplicadas} | {(r.OrigenDuplicados.Count > 0 ? string.Join(", ", r.OrigenDuplicados) : "-")} | {r.FilasPlacaSstr} | {(r.PlacasSstrDetectadas.Count > 0 ? string.Join(", ", r.PlacasSstrDetectadas) : "-")} |");
    sb.AppendLine();
    sb.AppendLine("- Los archivos se procesan de mayor a menor tamano (el consolidado primero). Si una placa+dia ya fue repuesta por un archivo anterior ");
    sb.AppendLine("  (o por una corrida anterior), sus filas en los archivos siguientes se rechazan como duplicado -- no se paga dos veces.");
    sb.AppendLine("- Las placas gestionadas para pago con el area SSTR-ATU se rechazan siempre (no se repone nada de ellas).");
    sb.AppendLine("- Los caracteres especiales invisibles (bytes nulos, BOM, control) se quitan antes de validar el formato.");
    sb.AppendLine();
}

void EscribirResumen(string carpetaEmpresa, string ruc, bool favorable, List<string> erroresDetalle, List<ResultadoCarga> resultados, List<(string nombre, List<string> errores)> archivosRechazados)
{
    var sb = new System.Text.StringBuilder();
    sb.AppendLine($"# Resumen de procesamiento -- RUC {ruc}");
    sb.AppendLine();
    sb.AppendLine($"**Fecha de procesamiento**: {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
    sb.AppendLine($"**Resultado**: {(favorable ? "FAVORABLE" : "NO FAVORABLE")}");
    sb.AppendLine();
    sb.AppendLine("**SIMULACION -- rango 03/06/2026 al 12/06/2026. No se guardo nada en la base de datos (ni SICM_REPO3_* ni tablas oficiales); solo consultas.** ");
    sb.AppendLine("Mismas reglas que la reposicion de las 10 empresas (13/06-02/07): tope por ruta del Periodo 1, regla 2 del Caso 2, ficha + 2 km, placas SSTR-ATU excluidas. ");
    sb.AppendLine("La columna ID_CARGA es un correlativo de simulacion, no existe en la base.");
    sb.AppendLine();
    if (!favorable)
    {
        sb.AppendLine("## Motivo de rechazo");
        sb.AppendLine();
        sb.AppendLine("Ningun archivo de esta empresa cumple el formato, o no hay datos suficientes para procesar (ninguna fila valida del RUC, dentro del rango, ");
        sb.AppendLine("del padron y que forme al menos un viaje reponible) -- no se inserto nada en SICM_REPO3_*.");
        sb.AppendLine();
        foreach (var e in erroresDetalle) sb.AppendLine($"- {e}");
        if (resultados != null && archivosRechazados != null)
            foreach (var (nombre, errores) in archivosRechazados)
                foreach (var e in errores) sb.AppendLine($"- {nombre} -- {e}");
        if (resultados != null && resultados.Count > 0)
        {
            sb.AppendLine();
            AgregarReglasExtra(sb, resultados);
            sb.AppendLine("| Archivo | Filas CSV | Filas validas para calculo | Fuera de rango | Rechazo tecnico |");
            sb.AppendLine("|---|---|---|---|---|");
            foreach (var r in resultados) sb.AppendLine($"| {r.Archivo} | {r.FilasCsvTotal} | {r.FilasProcesadas} | {r.FilasFueraRango} | {r.FilasRechazoTecnico} |");
        }
    }
    else
    {
        if (archivosRechazados != null && archivosRechazados.Count > 0)
        {
            sb.AppendLine("## Archivos descartados (no cumplen el formato minimo -- NO se procesaron, sin auto-correccion)");
            sb.AppendLine();
            sb.AppendLine("La validacion todo-o-nada es POR ARCHIVO: estos archivos se descartaron individualmente, pero no ");
            sb.AppendLine("impidieron procesar los demas archivos validos de esta misma empresa (ver tabla de abajo).");
            sb.AppendLine();
            foreach (var (nombre, errores) in archivosRechazados)
                foreach (var e in errores)
                    sb.AppendLine($"- {nombre} -- {e}");
            sb.AppendLine();
        }
        var conAvisos = resultados.Where(r => r.Avisos.Count > 0 || r.IdCarga <= 0).ToList();
        if (conAvisos.Count > 0)
        {
            sb.AppendLine("## Avisos por archivo (filas saltadas por formato / archivos sin datos suficientes)");
            sb.AppendLine();
            sb.AppendLine("Las filas mal formadas NO detienen el archivo: se saltan y se procesa el resto. Un archivo sin datos ");
            sb.AppendLine("suficientes (ID_CARGA = -) no inserto nada en SICM_REPO3_*.");
            sb.AppendLine();
            foreach (var r in conAvisos)
            {
                foreach (var e in r.Avisos) sb.AppendLine($"- {r.Archivo} -- {e}");
                if (r.IdCarga <= 0) foreach (var e in r.Errores) sb.AppendLine($"- {r.Archivo} -- NO SE INSERTO: {e}");
            }
            sb.AppendLine();
        }
        AgregarReglasExtra(sb, resultados);
        sb.AppendLine("## Archivos procesados");
        sb.AppendLine();
        sb.AppendLine("| Archivo | ID_CARGA | Filas CSV | Procesadas | Fuera de rango | Rechazo tecnico | Servicios | KM calculado | Caso 1 aprobados | Caso 2 aprobados | Caso 2 parciales | Caso 2 sin saldo | Caso 1 excede tope | KM total aprobado |");
        sb.AppendLine("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|");
        foreach (var r in resultados)
            sb.AppendLine($"| {r.Archivo} | {(r.IdCarga > 0 ? r.IdCarga.ToString() : "-")} | {r.FilasCsvTotal} | {r.FilasProcesadas} | {r.FilasFueraRango} | {r.FilasRechazoTecnico} | {r.ServiciosTotal} | {r.KmCalculado:F2} | {r.ViajesAutoAprobados} | {r.Caso2Aprob} | {r.Caso2Recorte} | {r.Caso2Rech} | {r.ViajesExcedeTope} | {r.KmAprobadoTotal:F2} |");
        sb.AppendLine();
        sb.AppendLine("## Totales");
        sb.AppendLine();
        sb.AppendLine($"- KM calculado total: {resultados.Sum(x => x.KmCalculado):F2}");
        sb.AppendLine($"- KM total aprobado (lo que se reconoce): {resultados.Sum(x => x.KmAprobadoTotal):F2}");
        sb.AppendLine($"- Caso 1 (dia sin km pagado): {resultados.Sum(x => x.ViajesAutoAprobados)} viajes aprobados hasta el tope de la ruta.");
        sb.AppendLine($"- Caso 2 (dia con km pagado): km repuesto {resultados.Sum(x => x.Caso2Repuesto):F2} - km ya pagado {resultados.Sum(x => x.Caso2Pagado):F2} -> reconocido {resultados.Sum(x => x.Caso2Km):F2} km " +
            $"({resultados.Sum(x => x.Caso2Aprob)} viajes completos, {resultados.Sum(x => x.Caso2Recorte)} parciales, {resultados.Sum(x => x.Caso2Rech)} sin saldo).");
        sb.AppendLine();
        sb.AppendLine("## Nota: viajes que no aplican (NO se guardaron como viaje/traza en SICM_REPO3_*, solo esta nota agregada)");
        sb.AppendLine();
        sb.AppendLine($"- Excede el tope de la ruta (Caso 1): {resultados.Sum(x => x.ViajesExcedeTope)} viajes, {resultados.Sum(x => x.KmExcedeTope):F2} km.");
        sb.AppendLine();
        sb.AppendLine("**Regla del Caso 2 (dia con km ya pagado)**: se considera el km repuesto del dia (todos los viajes del archivo, ");
        sb.AppendLine("cada uno con maximo ficha tecnica del sentido + 2 km) menos el km ya pagado (KM_COMERCIALES_APROBADO del Periodo 1), ");
        sb.AppendLine("sin que lo pagado mas lo repuesto supere el tope maximo de km por dia de la ruta. El saldo se asigna a los viajes en orden de hora; ");
        sb.AppendLine("el viaje que completa el saldo queda aprobado parcial y los siguientes quedan sin saldo (RECHAZADO, km 0). Todos se guardan con su traza.");
        sb.AppendLine();
        sb.AppendLine("**Que es \"excede el tope\" (Caso 1)**: cuando la placa NO tiene KM oficial ese dia, el limite es el maximo ");
        sb.AppendLine("de KM que CUALQUIER vehiculo de SU RUTA recorrio en un solo dia en TODO el Periodo 1 (03-jun al 02-jul, columna \"Tope historico\" ");
        sb.AppendLine("abajo) -- lo que supera ese limite (ordenado de mayor a menor KM) se descarta.");

        var detalle = resultados.SelectMany(x => x.DetalleNoAplica).OrderBy(d => d.Placa).ThenBy(d => d.Dia).ToList();
        if (detalle.Count > 0)
        {
            sb.AppendLine();
            sb.AppendLine("| Placa | Dia | Motivo | Tope historico (km) | KM pagado del dia | Corte | Viajes descartados | KM descartado |");
            sb.AppendLine("|---|---|---|---|---|---|---|---|");
            foreach (var d in detalle)
            {
                string motivoTxt = d.Motivo == "EXCEDE_TOPE" ? "Excede tope (Caso 1)" : "Fuera de ventana horaria (Caso 2)";
                string cutoffTxt = d.Cutoff.HasValue ? d.Cutoff.Value.ToString("yyyy-MM-dd HH:mm:ss") : "N/A (Caso 1 no tiene ventana)";
                sb.AppendLine($"| {d.Placa} | {d.Dia:yyyy-MM-dd} | {motivoTxt} | {d.Tope:F2} | {d.Oficial:F2} | {cutoffTxt} | {d.Viajes} | {d.Km:F2} |");
            }
        }
    }
    File.WriteAllText(Path.Combine(carpetaEmpresa, RESUMEN_SIM), sb.ToString(), System.Text.Encoding.UTF8);
    Console.WriteLine($"  resumen.md escrito en {carpetaEmpresa}");
}

// Nucleo del calculo para UN archivo (RUC dado). Reutilizable: --modo cargar lo llama una vez con los
// argumentos de linea de comandos (filasPrecalculadas=null, lee y parsea el archivo aqui mismo);
// --modo lote lo llama una vez por cada archivo de cada empresa, pasando las filas que ValidarArchivoMinimo
// ya parseo (evita leer/parsear el mismo archivo grande dos veces).
ResultadoCarga ProcesarArchivo(string csvPathP, string rucP, string usuarioP, List<Fila> filasPrecalculadas = null,
    Dictionary<(string placa, DateTime dia), string> yaRepuesto = null)
{
    var resultado = new ResultadoCarga { Archivo = Path.GetFileName(csvPathP) };
    if (!File.Exists(csvPathP)) { resultado.Errores.Add($"No existe el archivo: {csvPathP}"); return resultado; }

    // REPODOSEXTRA (memoria): lectura en STREAMING. Ya no se carga el archivo entero (File.ReadAllLines duplicaba
    // en RAM un CSV de 500+ MB). Cada fila se parsea y, si no aplica (formato, RUC ajeno, fuera de rango, placa
    // gestionada SSTR), solo se CUENTA y se descarta en el momento -- en memoria quedan solo las filas candidatas,
    // con sus strings repetidos (RUC/placa/IMEI/ruta/sentido/conductor) internados para no duplicarlos por fila.
    string rucSolicitante = rucP?.Trim();
    var filas = new List<Fila>();
    long totalFilas = 0; int nErrFormato = 0, nRucAjeno = 0, nFueraRango = 0, nSstr = 0, nLimpiadas = 0;
    var placasSstrVistas = new HashSet<string>();
    DateTime? fsMin = null, fsMax = null;
    var intern = new Dictionary<string, string>(StringComparer.Ordinal);
    string I(string x) { if (x == null) return null; if (intern.TryGetValue(x, out var y)) return y; intern[x] = x; return x; }
    void Considerar(Fila f)
    {
        totalFilas++;
        if (f.Limpiada) nLimpiadas++;
        if (f.ErrorFormato != null) { nErrFormato++; return; }
        var d = f.FechaIni.Value.Date;
        if (fsMin == null || d < fsMin) fsMin = d;
        if (fsMax == null || d > fsMax) fsMax = d;
        if (f.Ruc != rucSolicitante) { nRucAjeno++; return; }                       // RUC_NO_COINCIDE_SOLICITANTE
        if (d < RANGO_MIN || d > RANGO_MAX) { nFueraRango++; return; }               // FUERA_RANGO_AUTORIZADO (13-jun al 02-jul)
        if (placasGestionadasSstr.Contains(f.Placa)) { nSstr++; placasSstrVistas.Add(f.Placa); return; } // PLACA_GESTIONADA_SSTR
        f.Ruc = I(f.Ruc); f.Placa = I(f.Placa); f.Imei = I(f.Imei); f.Ruta = I(f.Ruta); f.Sentido = I(f.Sentido); f.Conductor = I(f.Conductor);
        filas.Add(f);
    }
    if (filasPrecalculadas != null) { foreach (var f in filasPrecalculadas) Considerar(f); }
    else
    {
        using var reader = new StreamReader(csvPathP, System.Text.Encoding.UTF8);
        string header = reader.ReadLine();
        if (header == null) { resultado.Errores.Add("CSV vacio (solo encabezado o nada)."); return resultado; }
        int nro = 1; string linea;
        while ((linea = reader.ReadLine()) != null)
        {
            nro++;
            if (string.IsNullOrWhiteSpace(linea)) continue;
            Considerar(ParseFila(nro, linea));
        }
    }
    intern = null;
    Console.WriteLine($"CSV leido en streaming: {totalFilas} filas (archivo: {Path.GetFileName(csvPathP)}); candidatas en memoria: {filas.Count} " +
        $"(formato invalido {nErrFormato}, RUC ajeno {nRucAjeno}, fuera de rango {nFueraRango}, placa SSTR {nSstr}, con caracteres limpiados {nLimpiadas}).");
    string hash = HashFile(csvPathP);

    // Padron (igual criterio que el WebSocket). REPODOSEXTRA: si el RUC tiene UNA sola ruta en el padron y la fila trae
    // un codigo de ruta que no es de ese RUC (ej. Varant manda "A"/"B" en vez de 1351), se asume su unica ruta.
    var padron = CargarPadron(con, new List<string> { rucSolicitante });
    var rutasRuc = padron.Where(x => x.ruc == rucSolicitante).Select(x => x.ruta).Distinct().ToList();
    int nRutaAsumida = 0; var rutasOriginalesAsumidas = new HashSet<string>();
    if (rutasRuc.Count == 1)
    {
        string unica = rutasRuc[0];
        foreach (var f in filas) if (f.Ruta != unica) { rutasOriginalesAsumidas.Add(f.Ruta); f.Ruta = unica; nRutaAsumida++; }
        if (nRutaAsumida > 0)
        {
            string av = $"AVISO: {nRutaAsumida} filas traian ruta ({string.Join(",", rutasOriginalesAsumidas.OrderBy(x => x))}) que no es del RUC; se asumio su unica ruta del padron {unica}.";
            resultado.Avisos.Add(av); Console.WriteLine("  " + av);
        }
    }
    int nFueraPadron = 0;
    foreach (var f in filas)
        if (!padron.Contains((f.Ruc, f.Placa, f.Ruta))) { f.ObsNoGuardado = "FUERA_DE_PADRON"; nFueraPadron++; }

    // REPODOSEXTRA: anti-duplicado. Si la placa+dia ya se repuso (en un archivo anterior de esta corrida, o en una
    // corrida anterior ya registrada en SICM_REPO3_VIAJE), las filas de este archivo para esa placa+dia se rechazan.
    int nDup = 0; var origenesDup = new HashSet<string>();
    if (yaRepuesto != null)
        foreach (var f in filas)
            if (f.ObsNoGuardado == null && yaRepuesto.TryGetValue((f.Placa, f.FechaIni.Value.Date), out var origen))
            { f.ObsNoGuardado = "DUPLICADO_YA_REPUESTO"; nDup++; origenesDup.Add(origen); }

    var validas = filas.Where(f => f.ObsNoGuardado == null).ToList();
    filas = null; // libera las candidatas rechazadas
    Console.WriteLine($"Filas validas para calculo: {validas.Count} / {totalFilas} (fuera de padron {nFueraPadron}, duplicado ya repuesto {nDup}).");

    int filasFueraRango = nFueraRango, filasRucAjeno = nRucAjeno, filasDuplicadas = nDup, filasPlacaSstr = nSstr;
    int filasRechazoTecnico = nErrFormato + nRucAjeno + nFueraPadron;
    int totalFilasInt = (int)Math.Min(int.MaxValue, totalFilas);
    resultado.FilasDuplicadas = filasDuplicadas;
    resultado.FilasPlacaSstr = filasPlacaSstr;
    resultado.FilasLimpiadas = nLimpiadas;
    resultado.PlacasSstrDetectadas = placasSstrVistas.OrderBy(x => x).ToList();
    resultado.OrigenDuplicados = origenesDup.OrderBy(x => x).ToList();
    // Todo lo que este archivo cubre (placa+dia con filas validas) queda reservado: los archivos siguientes no lo repiten.
    if (yaRepuesto != null)
        foreach (var k in validas.Select(f => (f.Placa, f.FechaIni.Value.Date)).Distinct())
            yaRepuesto.TryAdd(k, Path.GetFileName(csvPathP));
    resultado.FilasCsvTotal = totalFilasInt;
    resultado.FilasProcesadas = validas.Count;
    resultado.FilasFueraRango = filasFueraRango;
    resultado.FilasRechazoTecnico = filasRechazoTecnico;

    // REPODOSEXTRA: sin datos suficientes -> no se procesa ni se inserta nada (ni cabecera de carga).
    if (validas.Count == 0)
    {
        resultado.Errores.Add($"SIN_DATOS_SUFICIENTES: ninguna fila valida para calculo (de {totalFilas}: fuera de rango {filasFueraRango}, duplicado ya repuesto {filasDuplicadas}, placa gestionada SSTR {filasPlacaSstr}, RUC ajeno {filasRucAjeno}, rechazo tecnico/padron {filasRechazoTecnico}).");
        Console.WriteLine($"  SIN DATOS SUFICIENTES -- no se inserta nada. {resultado.Errores.Last()}");
        return resultado;
    }

    // Geometria: solo las rutas presentes en filas validas (igual fuente que _recalc, solo lectura).
    var rutasPresentes = validas.Select(f => f.Ruta).Distinct().ToList();
    var geo = CargarGeometria(con, rutasPresentes);

    // Desvios autorizados: buffer 500m, solo para las combinaciones ruta+dia presentes en filas validas.
    var combosDesvio = validas.Select(f => (f.Ruta, Dia: f.FechaIni.Value.Date)).Distinct().ToList();
    var desvios = CargarDesvios(con, combosDesvio);

    // Tope de KM/dia (historico, Periodo 1 completo) y KM oficial + ventana horaria del dia
    // -- ver docs/implementacionreposicion2.md. Todo esto es SOLO LECTURA sobre el Periodo 1.
    // REPODOSEXTRA: el tope NO es el historico propio de la placa, es el de su RUTA (max KM/dia que
    // alcanzo CUALQUIER vehiculo de esa ruta en el Periodo 1). Asi una placa sin historial propio no
    // queda en tope=0. Se sigue indexando por placa para no tocar el resto del flujo.
    var topes = CargarTopeKmPorRuta(con, validas);
    var combosPlacaDia = validas.Select(f => (f.Placa, Dia: f.FechaIni.Value.Date)).Distinct().ToList();
    var kmOficialYVentana = CargarKmOficialYVentana(con, combosPlacaDia);
    var fichaRuta = CargarFichaRuta(con, rutasPresentes);
    var carroceriaPlaca = CargarCarroceria(con, validas.Select(f => f.Placa).Distinct().ToList());
    double KmFicha(TripState s)
    {
        fichaRuta.TryGetValue(s.Ruta, out var fr);
        double kr = s.Sentido == "I" ? fr.ida : fr.vuelta;
        return Math.Round(s.Km, 3) > kr + 2 ? Math.Round(kr + 2, 2) : Math.Round(s.Km, 3);
    }
    double KmRutaSentido(TripState s) { fichaRuta.TryGetValue(s.Ruta, out var fr); return s.Sentido == "I" ? fr.ida : fr.vuelta; }
    double kmAprobadoTotal = 0; int caso2Aprob = 0, caso2Recorte = 0, caso2Rech = 0; double caso2Km = 0, caso2Repuesto = 0, caso2Pagado = 0;

    // ---- Cabecera de carga (para tener ID_CARGA antes de insertar el resto) ----
    // REPODOSEXTRA: la cabecera se crea recien cuando hay el PRIMER viaje a insertar (APROBADO o PENDIENTE).
    // Si el archivo no produce ningun viaje reponible, no se inserta nada en SICM_REPO3_*.
    long idCarga = 0;
    var trazasSinViajeBuffer = new List<object[]>();
    long EnsureCarga()
    {
        if (idCarga > 0) return idCarga;
        idCarga = InsertCarga(con, rucP, Path.GetFileName(csvPathP), hash, usuarioP, fsMin, fsMax, totalFilasInt);
        resultado.IdCarga = idCarga;
        Console.WriteLine($"SICM_REPO3_CARGA creada: ID_CARGA={idCarga}.");
        return idCarga;
    }

    // ---- Procesar filas validas agrupando por (PLACA, FECHORA_INI_VIAJE), igual criterio que _recalc ----
    var porPlaca = validas.OrderBy(f => f.Placa, StringComparer.Ordinal).ThenBy(f => f.FechaTrack).ToList();

    string curPlaca = null; TripState st = null;
    long serviciosTotal = 0; double kmTotal = 0;
    int autoAprobados = 0, pendientes = 0;
    // NO_APLICA no se guarda como viaje/traza (a pedido del usuario: es data que nunca va a pasar) --
    // solo se cuenta y suma el KM, con detalle por PLACA+DIA (incluyendo la hora de corte exacta de la
    // ventana horaria), para reportarlo como nota en el resumen.md.
    int excedeTopeCount = 0; double excedeTopeKm = 0;
    int fueraVentanaCount = 0; double fueraVentanaKm = 0;
    var detalleNoAplica = new List<DetalleNoAplica>();
    var tripsPlacaActual = new List<TripState>();

    // Paso 1-2: agrupa los viajes calculados de la placa actual por dia (FECHA_SERVICIO = HoraInicio.Date),
    // aplica la regla de Caso 1 / Caso 2, y recien ahi inserta viajes+trazas. Nada se inserta en streaming:
    // hace falta ver TODOS los viajes de la placa+dia juntos antes de decidir.
    void FinalizarPlaca()
    {
        if (tripsPlacaActual.Count == 0) return;
        string placa = tripsPlacaActual[0].Placa;
        double tope = topes.TryGetValue(placa, out var t) ? t : 0.0;
        foreach (var grupoDia in tripsPlacaActual.GroupBy(s => s.HoraInicio.Date))
        {
            DateTime dia = grupoDia.Key;
            var trips = grupoDia.ToList();

            double oficial = 0; DateTime? cutoff = null;
            if (kmOficialYVentana.TryGetValue((placa, dia), out var ov)) { oficial = ov.km; cutoff = ov.cutoff; }
            bool casoUno = oficial <= 0 || cutoff == null;

            if (casoUno)
            {
                // Caso 1 (dia SIN KM oficial): corte por tope via ranking de mayor a menor KM -- lo que
                // entra dentro del tope queda AUTO-APROBADO (no pasa por revision manual). Lo que excede
                // el tope queda NO_APLICA.
                var ordenados = trips.OrderByDescending(s => KmFicha(s)).ToList();
                var conservados = new List<TripState>();
                var excedentes = new List<TripState>();
                if (tope > 0)
                {
                    double acumulado = 0; bool corte = false;
                    foreach (var s in ordenados)
                    {
                        if (!corte) { conservados.Add(s); acumulado += KmFicha(s); if (acumulado > tope) corte = true; }
                        else excedentes.Add(s);
                    }
                }
                else excedentes.AddRange(ordenados);

                foreach (var s in conservados)
                {
                    InsertarViajeCalculado(s, tope, oficial, null, flagExcedeTope: 0, estado: "APROBADO",
                        obs: "AUTO_APROBADO_CASO1 (dia sin KM pagado en Periodo 1, dentro del tope de la ruta)",
                        kmAprobado: KmFicha(s), motivo: null, revisor: "SISTEMA (auto Caso1)");
                    autoAprobados++;
                }
                // NO_APLICA (excede el tope historico): NO se inserta viaje ni traza -- no aporta nada
                // aprobable, guardar el detalle punto-a-punto seria data que nunca se va a usar. Solo se
                // cuenta y se suma el KM para dejarlo como nota agregada en el resumen.md.
                foreach (var s in excedentes) { excedeTopeCount++; excedeTopeKm += s.Km; }
                if (excedentes.Count > 0)
                    detalleNoAplica.Add(new DetalleNoAplica
                    {
                        Placa = placa, Dia = dia, Motivo = "EXCEDE_TOPE",
                        Tope = tope, Oficial = oficial, Cutoff = null,
                        Viajes = excedentes.Count, Km = excedentes.Sum(s => s.Km)
                    });
            }
            else
            {
                // Caso 2 / REGLA 2 (20-nov, reemplaza a la ventana horaria): el dia ya tiene km pagado (P).
                // km a reconocer del dia = max(0, min(R, tope) - P), con R = suma del km de TODOS los viajes del CSV
                // de ese dia (cada viaje ya recortado a ficha+2). Ese saldo se reparte en orden de HORA de inicio:
                // cada viaje toma su km completo mientras alcance, el que cruza queda recortado al saldo y los
                // siguientes quedan con 0 (RECHAZADO, km del dia ya cubierto). Todos se guardan con su traza.
                var enOrden = trips.OrderBy(s => s.HoraInicio).ToList();
                double R = enOrden.Sum(s => KmFicha(s));
                double reconocer = Math.Max(0, Math.Min(R, tope) - oficial);
                double saldo = Math.Round(reconocer, 3);
                caso2Repuesto += R; caso2Pagado += oficial; caso2Km += reconocer;
                foreach (var s in enOrden)
                {
                    double kf = KmFicha(s);
                    if (saldo > 0.0005 && kf <= saldo + 0.0005)
                    {
                        InsertarViajeCalculado(s, tope, oficial, null, 0, "APROBADO",
                            "AUTO_APROBADO_CASO2 (dia con km pagado: km repuesto del dia menos km pagado, dentro del tope de la ruta)",
                            kf, null, "SISTEMA (auto Caso2)");
                        saldo = Math.Round(saldo - kf, 3); caso2Aprob++;
                    }
                    else if (saldo > 0.0005)
                    {
                        InsertarViajeCalculado(s, tope, oficial, null, 1, "APROBADO",
                            "AUTO_APROBADO_CASO2_PARCIAL (el viaje completa el km a reconocer del dia; se reconoce solo el saldo)",
                            Math.Round(saldo, 2), "Aprobado parcial: se reconoce solo el saldo entre el km repuesto del dia y el km ya pagado, sin superar el tope de la ruta", "SISTEMA (auto Caso2)");
                        saldo = 0; caso2Recorte++;
                    }
                    else
                    {
                        InsertarViajeCalculado(s, tope, oficial, null, 1, "RECHAZADO",
                            "CASO2_SIN_SALDO (el km del dia ya esta cubierto por lo pagado o por el tope de la ruta)",
                            0, "El km del dia ya se encuentra cubierto por el km pagado o por el tope maximo de la ruta", "SISTEMA (auto Caso2)");
                        caso2Rech++;
                    }
                    pendientes++;
                }
            }

            serviciosTotal += trips.Count; kmTotal += trips.Sum(s => s.Km);
        }
        tripsPlacaActual.Clear();
    }

    void InsertarViajeCalculado(TripState s, double tope, double oficial, DateTime? cutoff, int flagExcedeTope, string estado, string obs,
        double kmAprobado, string motivo, string revisor)
    {
        int enRuta = s.Trazas.Count(t => (t[13] as string) == "RUTA");
        int enDesvio = s.Trazas.Count(t => (t[13] as string) == "DESVIO");
        int fuera = s.Trazas.Count - enRuta - enDesvio;
        int desc = s.Trazas.Count(t => (int)t[16] == 0);
        double pct = s.Trazas.Count > 0 ? Math.Round((double)(enRuta + enDesvio) / s.Trazas.Count * 100, 2) : 0;
        EnsureCarga();
        carroceriaPlaca.TryGetValue(s.Placa, out var carr);
        if (estado == "APROBADO") kmAprobadoTotal += kmAprobado;
        long idViaje = InsertViaje(con, idCarga, s, pct, enRuta, fuera, desc, enDesvio, tope, oficial, cutoff, flagExcedeTope, estado, obs, usuarioP,
            kmAprobado, KmRutaSentido(s), carr, motivo, revisor);
        InsertTrazasDeViaje(con, idCarga, idViaje, s.Trazas);
    }

    void Emitir(TripState s)
    {
        if (!s.SentidoDecidido) DecidirSentidoYClasificar(s, desvios);
        if (s.Tramas <= 1)
        {
            // No forma un viaje contabilizable, pero SI se guardan sus trazas (ID_VIAJE queda NULL).
            // (se difiere: solo se insertan si la carga llega a crearse por tener al menos un viaje reponible)
            trazasSinViajeBuffer.AddRange(s.Trazas);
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

    int noAplicaPrevio = excedeTopeCount + fueraVentanaCount;
    if (idCarga == 0)
    {
        resultado.Errores.Add($"SIN_DATOS_SUFICIENTES: {validas.Count} filas validas pero ningun viaje reponible (servicios calculados {serviciosTotal}, no aplica {noAplicaPrevio}: excede tope {excedeTopeCount}, fuera de ventana {fueraVentanaCount}; o solo viajes de 1 trama).");
        Console.WriteLine($"  SIN DATOS SUFICIENTES -- no se inserta nada. {resultado.Errores.Last()}");
        resultado.ServiciosTotal = serviciosTotal; resultado.KmCalculado = kmTotal;
        resultado.ViajesNoAplica = noAplicaPrevio;
        resultado.ViajesExcedeTope = excedeTopeCount; resultado.KmExcedeTope = excedeTopeKm;
        resultado.ViajesFueraVentana = fueraVentanaCount; resultado.KmFueraVentana = fueraVentanaKm;
        resultado.DetalleNoAplica = detalleNoAplica;
        return resultado;
    }
    if (trazasSinViajeBuffer.Count > 0) InsertTrazasSinViaje(con, idCarga, trazasSinViajeBuffer);
    UpdateCargaFinal(con, idCarga, totalFilasInt, totalFilasInt, validas.Count, filasFueraRango, filasRechazoTecnico, serviciosTotal, kmTotal);
    if (false) // SIMULACION: cierre de carga desactivado
    using (var cmdC = new OracleCommand(@"UPDATE SICM_REPO3_CARGA SET KM_TOTAL_APROBADO=:1, ESTADO=:2, USUARIO_REVISOR='SISTEMA', FECHA_REVISION=SYSTIMESTAMP,
        OBSERVACION_REVISOR=:3 WHERE ID_CARGA=:4", con) { BindByName = false })
    {
        bool parcial = caso2Rech > 0 || caso2Recorte > 0;
        cmdC.Parameters.Add(":1", OracleDbType.Decimal).Value = Math.Round(kmAprobadoTotal, 3);
        cmdC.Parameters.Add(":2", OracleDbType.Varchar2).Value = parcial ? "APROBADO_PARCIAL" : "APROBADO";
        cmdC.Parameters.Add(":3", OracleDbType.Varchar2).Value = parcial ? (object)"Aprobado parcial: en dias con km pagado solo se reconoce el km repuesto menos el km pagado, sin superar el tope de la ruta" : DBNull.Value;
        cmdC.Parameters.Add(":4", OracleDbType.Int64).Value = idCarga;
        cmdC.ExecuteNonQuery();
        new OracleCommand("COMMIT", con).ExecuteNonQuery();
    }

    int noAplicaTotal = excedeTopeCount + fueraVentanaCount;
    Console.WriteLine($"\n== FIN CARGA {idCarga} == filasCSV:{totalFilas} procesadas:{validas.Count} fueraRango:{filasFueraRango} rucAjeno:{filasRucAjeno} rechazoTecnico:{filasRechazoTecnico} servicios:{serviciosTotal} kmCalculado:{kmTotal:F2} caso1Aprobados:{autoAprobados} caso2(aprob:{caso2Aprob} parcial:{caso2Recorte} sinSaldo:{caso2Rech} repuesto:{caso2Repuesto:F2} pagado:{caso2Pagado:F2} reconocido:{caso2Km:F2}) noAplicaCaso1:{excedeTopeCount}/{excedeTopeKm:F2}km kmTotalAprobado:{kmAprobadoTotal:F2}");
    if (filasRucAjeno > 0) Console.WriteLine($"  AVISO: {filasRucAjeno} filas traian un RUC distinto al solicitante ({rucSolicitante}) -- marcadas en SICM_REPO3_TRAZA.OBS_NO_GUARDADO, NO procesadas.");
    Console.WriteLine($"SICM_REPO3_CARGA {idCarga} cerrada: KM_TOTAL_APROBADO={kmAprobadoTotal:F2}.");

    resultado.FilasCsvTotal = totalFilasInt;
    resultado.FilasProcesadas = validas.Count;
    resultado.FilasFueraRango = filasFueraRango;
    resultado.FilasRechazoTecnico = filasRechazoTecnico;
    resultado.ServiciosTotal = serviciosTotal;
    resultado.KmCalculado = kmTotal;
    resultado.ViajesAutoAprobados = autoAprobados;
    resultado.ViajesPendientes = pendientes;
    resultado.Caso2Aprob = caso2Aprob; resultado.Caso2Recorte = caso2Recorte; resultado.Caso2Rech = caso2Rech;
    resultado.Caso2Repuesto = caso2Repuesto; resultado.Caso2Pagado = caso2Pagado; resultado.Caso2Km = caso2Km; resultado.KmAprobadoTotal = kmAprobadoTotal;
    resultado.ViajesNoAplica = noAplicaTotal;
    resultado.ViajesExcedeTope = excedeTopeCount;
    resultado.KmExcedeTope = excedeTopeKm;
    resultado.ViajesFueraVentana = fueraVentanaCount;
    resultado.KmFueraVentana = fueraVentanaKm;
    resultado.DetalleNoAplica = detalleNoAplica;
    return resultado;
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
        if (!geo.TryGetValue(ruta, out var grid)) { grid = new(); geo[ruta] = grid; }
        long key = CellKey(lat, lon);
        if (!grid.TryGetValue(key, out var lst)) { lst = new(); grid[key] = lst; }
        lst.Add((lat, lon));
        n++;
    }
    Console.WriteLine($"Geometria cargada (solo lectura, misma fuente que _recalc): {geo.Count} rutas, {n} puntos.");
    return geo;
}

// Desvios autorizados. Replica el mismo criterio que UP_API_DESVIOS_MAPA_X_RUTA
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

// Tope de KM por placa: MAX del KM_COMERCIALES acumulado en un mismo FECHA_SERVICIO, dentro de
// TODO el Periodo 1 (REF_MIN-REF_MAX = 03-jun a 02-jul). Se usa KM (no cantidad de viajes) porque
// contar viajes es enganoso: puede haber micro-viajes / fragmentacion de GPS que inflan el conteo
// sin representar recorrido real -- el KM del dia es la medida directa de "cuanto es fisicamente
// plausible que recorra este vehiculo en un dia". Fuente: SICM_KM_SERVICIO_PRIMERO (NRO_COPIA=1,
// para no contar los duplicados que reproducen a proposito el bug del Excel original) -- NO
// SICM_KM_SERVICIO_RECALC, que ya diverge de la tabla congelada del Periodo 1 (verificado: la base
// tiene mas filas/KM que SICM_KM_SERVICIO_PRIMERO para este rango). Placas sin ningun viaje en el
// periodo quedan con tope=0 (no hay historial para justificar ningun KM) -- se avisa por consola.
// REPODOSEXTRA: tope por RUTA con KM_COMERCIALES_APROBADO (lo pagado, ya topado a largo+2km por viaje; el KM crudo
// inflaba rutas por viajes sin cerrar, ej. 1280: 624 km crudo vs 279 aprobado). Para cada ruta: MAX sobre (placa, dia) del KM
// acumulado por placa en ese dia y esa ruta, en TODO el Periodo 1 (03-jun a 02-jul), de SICM_KM_SERVICIO_PRIMERO
// (NRO_COPIA=1), SOLO LECTURA. Cada placa recibe el tope de su ruta (si en el CSV aparece en mas de una ruta,
// el mayor de ellas). Ruta sin ningun viaje en el Periodo 1 -> tope=0 (se avisa por consola).
Dictionary<string, double> CargarTopeKmPorRuta(OracleConnection c, List<Fila> validasP)
{
    var dict = new Dictionary<string, double>();
    var rutas = validasP.Select(f => f.Ruta).Distinct().ToList();
    if (rutas.Count == 0) return dict;
    var topeRuta = new Dictionary<string, double>();
    var inClause = string.Join(",", rutas.Select((r, i) => $":r{i}"));
    var sql = $@"SELECT CODIGO_RUTA, MAX(KM_DIA) FROM (
                    SELECT TRIM(CODIGO_RUTA) CODIGO_RUTA, UPPER(REPLACE(PLACA,'-','')) PLACA, FECHA_SERVICIO, SUM(NVL(KM_COMERCIALES_APROBADO,0)) KM_DIA
                    FROM SICM_KM_SERVICIO_PRIMERO
                    WHERE NRO_COPIA = 1 AND FECHA_SERVICIO BETWEEN :fmin AND :fmax AND TRIM(CODIGO_RUTA) IN ({inClause})
                    GROUP BY TRIM(CODIGO_RUTA), UPPER(REPLACE(PLACA,'-','')), FECHA_SERVICIO
                 ) GROUP BY CODIGO_RUTA";
    using (var cmd = new OracleCommand(sql, c) { BindByName = true })
    {
        cmd.Parameters.Add("fmin", OracleDbType.Date).Value = REF_MIN;
        cmd.Parameters.Add("fmax", OracleDbType.Date).Value = REF_MAX;
        for (int i = 0; i < rutas.Count; i++) cmd.Parameters.Add($"r{i}", OracleDbType.Varchar2).Value = rutas[i];
        using var rd = cmd.ExecuteReader();
        while (rd.Read()) if (!rd.IsDBNull(1)) topeRuta[rd.GetValue(0).ToString().Trim()] = Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
    }
    foreach (var r in rutas)
    {
        if (!topeRuta.ContainsKey(r)) { topeRuta[r] = 0; Console.WriteLine($"  AVISO: ruta {r} sin viajes en el Periodo 1 ({REF_MIN:yyyy-MM-dd}..{REF_MAX:yyyy-MM-dd}) -> tope=0 km."); }
        else Console.WriteLine($"  Tope ruta {r}: {topeRuta[r]:F2} km/dia.");
    }
    foreach (var g in validasP.GroupBy(f => f.Placa))
        dict[g.Key] = g.Select(f => f.Ruta).Distinct().Max(r => topeRuta[r]);
    Console.WriteLine($"Tope de KM/dia POR RUTA cargado (solo lectura, SICM_KM_SERVICIO_PRIMERO NRO_COPIA=1, periodo {REF_MIN:yyyy-MM-dd}..{REF_MAX:yyyy-MM-dd}): {topeRuta.Count} rutas, {dict.Count} placas.");
    return dict;
}

// (Original de _recalcrepodos, tope propio por placa -- se conserva sin uso como referencia.)
Dictionary<string, double> CargarTopeKm(OracleConnection c, List<string> placas)
{
    var dict = new Dictionary<string, double>();
    if (placas.Count == 0) return dict;
    var inClause = string.Join(",", placas.Select((p, i) => $":p{i}"));
    var sql = $@"SELECT PLACA, MAX(KM_DIA) FROM (
                    SELECT UPPER(REPLACE(PLACA,'-','')) PLACA, FECHA_SERVICIO, SUM(KM_COMERCIALES) KM_DIA
                    FROM SICM_KM_SERVICIO_PRIMERO
                    WHERE NRO_COPIA = 1 AND FECHA_SERVICIO BETWEEN :fmin AND :fmax AND UPPER(REPLACE(PLACA,'-','')) IN ({inClause})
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
        Console.WriteLine($"  AVISO: placa {p} sin historial de viajes en el Periodo 1 ({REF_MIN:yyyy-MM-dd}..{REF_MAX:yyyy-MM-dd}) -> tope=0 km.");
    }
    Console.WriteLine($"Tope de KM/dia cargado (solo lectura, SICM_KM_SERVICIO_PRIMERO NRO_COPIA=1, periodo {REF_MIN:yyyy-MM-dd}..{REF_MAX:yyyy-MM-dd}): {dict.Count} placas.");
    return dict;
}

// KM oficial del dia + ventana horaria (Caso 1 vs Caso 2): por cada (placa, dia) con KM oficial > 0
// dentro del rango de esta reposicion (13-jun a 02-jul), devuelve el KM oficial total del dia y el
// MAX(HORA_FIN) de esos viajes oficiales (el corte de ventana: solo se repone lo que ocurre despues).
// Fuente: SICM_KM_SERVICIO_PRIMERO (NRO_COPIA=1) directo -- misma tabla que el tope, por coherencia
// (la vista V_SICM_KM_SERVICIO_RECALC para estas fechas lee de la misma tabla via su Rama 1, pero se
// consulta la tabla base directamente para no depender de la definicion de la vista).
Dictionary<(string placa, DateTime dia), (double km, DateTime? cutoff)> CargarKmOficialYVentana(OracleConnection c, List<(string placa, DateTime dia)> combos)
{
    var dict = new Dictionary<(string, DateTime), (double, DateTime?)>();
    if (combos.Count == 0) return dict;
    var placas = combos.Select(x => x.placa).Distinct().ToList();
    var inClause = string.Join(",", placas.Select((p, i) => $":p{i}"));
    // REGLA 2 (20-nov): el km YA PAGADO del dia es el KM_COMERCIALES_APROBADO (lo efectivamente reconocido).
    var sql = $@"SELECT UPPER(REPLACE(PLACA,'-','')) PLACA, FECHA_SERVICIO, SUM(NVL(KM_COMERCIALES_APROBADO,0)) KM, MAX(HORA_FIN) HORA_FIN_MAX
                 FROM SICM_KM_SERVICIO_PRIMERO
                 WHERE NRO_COPIA = 1 AND FECHA_SERVICIO BETWEEN :fmin AND :fmax AND UPPER(REPLACE(PLACA,'-','')) IN ({inClause})
                 GROUP BY UPPER(REPLACE(PLACA,'-','')), FECHA_SERVICIO";
    using var cmd = new OracleCommand(sql, c) { BindByName = true };
    cmd.Parameters.Add("fmin", OracleDbType.Date).Value = RANGO_MIN;
    cmd.Parameters.Add("fmax", OracleDbType.Date).Value = RANGO_MAX;
    for (int i = 0; i < placas.Count; i++) cmd.Parameters.Add($"p{i}", OracleDbType.Varchar2).Value = placas[i];
    using var rd = cmd.ExecuteReader();
    while (rd.Read())
    {
        if (rd.IsDBNull(2)) continue;
        double km = Convert.ToDouble(rd.GetValue(2), CultureInfo.InvariantCulture);
        if (km <= 0) continue; // sin km pagado -> Caso 1
        DateTime? cutoff = rd.IsDBNull(3) ? (DateTime?)null : rd.GetDateTime(3);
        dict[(rd.GetString(0).Trim(), rd.GetDateTime(1).Date)] = (km, cutoff);
    }
    Console.WriteLine($"KM oficial + ventana horaria cargados (solo lectura, SICM_KM_SERVICIO_PRIMERO NRO_COPIA=1): {dict.Count} combinaciones placa+dia con KM pagado (KM_COMERCIALES_APROBADO) > 0.");
    return dict;
}

// REGLA 2: ficha tecnica (LONGITUD_IDA/VUELTA) por ruta -- mismo origen que _recalc. KM aprobado de cada viaje
// = KM calculado, salvo que supere ficha del sentido + 2 km (entonces ficha + 2).
Dictionary<string, (double ida, double vuelta)> CargarFichaRuta(OracleConnection c, List<string> rutas)
{
    var d = new Dictionary<string, (double, double)>();
    using var cmd = new OracleCommand("SELECT TRIM(CODIGO_RUTA), MAX(LONGITUD_IDA), MAX(LONGITUD_VUELTA) FROM TR_EMPRESA_RUTA@DBL_ORCLATU WHERE ID_ESTADO = 1 GROUP BY TRIM(CODIGO_RUTA)", c);
    using var rd = cmd.ExecuteReader();
    var set = new HashSet<string>(rutas);
    while (rd.Read())
    {
        if (rd.IsDBNull(0)) continue;
        var r = rd.GetString(0);
        if (!set.Contains(r)) continue;
        double ida = rd.IsDBNull(1) ? 0 : Convert.ToDouble(rd.GetValue(1), CultureInfo.InvariantCulture);
        double vue = rd.IsDBNull(2) ? 0 : Convert.ToDouble(rd.GetValue(2), CultureInfo.InvariantCulture);
        d[r] = (ida, vue);
    }
    foreach (var r in rutas) Console.WriteLine(d.TryGetValue(r, out var f) ? $"  Ficha ruta {r}: ida {f.Item1:F2} / vuelta {f.Item2:F2} km." : $"  AVISO: ruta {r} sin ficha tecnica -> km aprobado = 2 km por viaje como maximo.");
    return d;
}
Dictionary<string, string> CargarCarroceria(OracleConnection c, List<string> placas)
{
    var d = new Dictionary<string, string>();
    var set = new HashSet<string>(placas);
    using var cmd = new OracleCommand("SELECT UPPER(TRIM(PLACA)), MAX(UPPER(TRIM(CARROCERIA_SUBSIDIO))) FROM TM_VEHICULO@DBL_ORCLATU WHERE ID_ESTADO = 1 GROUP BY UPPER(TRIM(PLACA))", c);
    using var rd = cmd.ExecuteReader();
    while (rd.Read())
    {
        if (rd.IsDBNull(0) || rd.IsDBNull(1)) continue;
        var pl = rd.GetString(0);
        if (set.Contains(pl)) d[pl] = rd.GetString(1);
    }
    return d;
}

long InsertCarga(OracleConnection c, string ruc, string archivo, string hash, string usuario, DateTime? fsMin, DateTime? fsMax, int filasCsvTotal)
{
    return ++SIM_ID; // SIMULACION: no se inserta
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPO3_CARGA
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
    return; // SIMULACION
    using var cmd = new OracleCommand(@"UPDATE SICM_REPO3_CARGA SET FILAS_GUARDADAS=:1, FILAS_PROCESADAS=:2,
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
// ESTADO_REVISION viene decidido por el llamador (ver FinalizarPlaca):
//  - 'APROBADO' (Caso 1, dentro del tope): auto-aprobado, no pasa por --modo revisar. Se deja constancia
//    de que fue automatico via USUARIO_REVISOR/FECHA_REVISION.
//  - 'PENDIENTE' (Caso 2): requiere revision manual (el area lo aprueba/rechaza caso por caso).
//  - 'NO_APLICA' (excede tope en Caso 1, o fuera de ventana horaria en Caso 2): descartado, --modo
//    revisar lo ignora (solo toca 'PENDIENTE') y KM_TOTAL_APROBADO (suma solo 'APROBADO') nunca lo incluye.
long InsertViaje(OracleConnection c, long idCarga, TripState s, double pct, int enRuta, int fuera, int desc, int enDesvio,
    double topeKmPlaca, double kmOficialDia, DateTime? horaCorteVentana, int flagExcedeTope, string estadoRevision, string observacionAutomatica, string usuarioP,
    double kmAprobado, double kmRutaSentido, string carroceria, string motivoExclusion, string revisor)
{
    return 0; // SIMULACION: no se inserta
    int flagValidoReposicion = estadoRevision != "NO_APLICA" ? 1 : 0;
    bool autoAprobado = estadoRevision == "APROBADO";
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPO3_VIAJE
        (ID_CARGA,PLACA,IMEI,CODIGO_RUTA,SENTIDO,RUC_EMPRESA,TSINITIALTRIP,FECHA_SERVICIO,HORA_INICIO,HORA_FIN,
         KM_COMERCIALES,KM_TOTALES_HAVERSINE,TRAMAS_TOTAL,TRAMAS_EN_RUTA,TRAMAS_FUERA_RUTA,TRAMAS_DESCARTADAS,
         PORCENTAJE_EN_RUTA,TRAMAS_EN_DESVIO,RESULTADO_SERVICIO,
         TOPE_KM_PLACA,KM_OFICIAL_DIA,HORA_CORTE_VENTANA,FLAG_EXCEDE_TOPE,FLAG_VALIDO_REPOSICION,OBSERVACION_AUTOMATICA,ESTADO_REVISION,
         USUARIO_REVISOR,FECHA_REVISION,KM_COMERCIALES_APROBADO,KM_RUTA_SENTIDO,CARROCERIA_SUBSIDIO,MOTIVO_EXCLUSION)
        VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11,:12,:13,:14,:15,:16,:17,:18,'REPOSICION',
         :19,:20,:21,:22,:23,:24,:25,:26,:27,:28,:29,:30,:31) RETURNING ID_VIAJE INTO :id", c) { BindByName = false };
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
    cmd.Parameters.Add(":21", OracleDbType.Date).Value = (object)horaCorteVentana ?? DBNull.Value;
    cmd.Parameters.Add(":22", OracleDbType.Int32).Value = flagExcedeTope;
    cmd.Parameters.Add(":23", OracleDbType.Int32).Value = flagValidoReposicion;
    cmd.Parameters.Add(":24", OracleDbType.Varchar2).Value = (object)observacionAutomatica ?? DBNull.Value;
    cmd.Parameters.Add(":25", OracleDbType.Varchar2).Value = estadoRevision;
    cmd.Parameters.Add(":26", OracleDbType.Varchar2).Value = (object)revisor ?? DBNull.Value;
    cmd.Parameters.Add(":27", OracleDbType.Date).Value = revisor != null ? (object)DateTime.Now : DBNull.Value;
    cmd.Parameters.Add(":28", OracleDbType.Decimal).Value = Math.Round(kmAprobado, 3);
    cmd.Parameters.Add(":29", OracleDbType.Decimal).Value = Math.Round(kmRutaSentido, 3);
    cmd.Parameters.Add(":30", OracleDbType.Varchar2).Value = (object)carroceria ?? DBNull.Value;
    cmd.Parameters.Add(":31", OracleDbType.Varchar2).Value = (object)motivoExclusion ?? DBNull.Value;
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
    return; // SIMULACION
    if (buf.Count == 0) return;
    int n = buf.Count;
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPO3_TRAZA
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

// ================================================================ MODO REVISAR
void ModoRevisar()
{
    Console.WriteLine("SIMULACION: modo revisar deshabilitado."); Environment.Exit(1);
    if (idCargaArg == null || usuarioRevisor == null || decision == null) { Console.WriteLine("Faltan --id-carga/--usuario-revisor/--decision"); Environment.Exit(1); return; }
    long idCarga = long.Parse(idCargaArg);

    if (excluirViajes.Count > 0)
    {
        var inClause = string.Join(",", excluirViajes.Select((v, i) => $":v{i}"));
        using var cmd = new OracleCommand($@"UPDATE SICM_REPO3_VIAJE SET ESTADO_REVISION='EXCLUIDO', MOTIVO_EXCLUSION=:m,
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
        using var cmd = new OracleCommand($@"UPDATE SICM_REPO3_VIAJE SET ESTADO_REVISION='EXCLUIDO', MOTIVO_EXCLUSION=:m,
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
    using (var cmd = new OracleCommand(@"UPDATE SICM_REPO3_VIAJE SET ESTADO_REVISION='APROBADO', USUARIO_REVISOR=:u, FECHA_REVISION=SYSTIMESTAMP
        WHERE ID_CARGA=:c AND ESTADO_REVISION='PENDIENTE'", con) { BindByName = true })
    {
        cmd.Parameters.Add("u", OracleDbType.Varchar2).Value = usuarioRevisor;
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        cmd.ExecuteNonQuery();
        new OracleCommand("COMMIT", con).ExecuteNonQuery();
    }
    // NOTA: a diferencia de _recalcreposicion, aqui NO hay ningun flag en tabla oficial que revertir
    // si la carga se rechaza -- este modulo nunca escribio fuera de SICM_REPO3_*.
    double kmAprobado;
    using (var cmd = new OracleCommand("SELECT NVL(SUM(KM_COMERCIALES),0) FROM SICM_REPO3_VIAJE WHERE ID_CARGA=:c AND ESTADO_REVISION='APROBADO'", con) { BindByName = true })
    {
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        kmAprobado = Convert.ToDouble(cmd.ExecuteScalar(), CultureInfo.InvariantCulture);
    }
    using (var cmd = new OracleCommand(@"UPDATE SICM_REPO3_CARGA SET ESTADO=:e, USUARIO_REVISOR=:u, FECHA_REVISION=SYSTIMESTAMP,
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
    Console.WriteLine($"SICM_REPO3_CARGA {idCarga} -> ESTADO={decision}, KM_TOTAL_APROBADO={kmAprobado:F2}.");
}

// ================================================================ PARSEO CSV
string Normaliza(string placa) => placa?.Trim().ToUpperInvariant().Replace("-", "");
// Streaming (FileStream), no File.ReadAllBytes -- ese revienta con IOException en archivos >2GB
// (nos paso con los CSV grandes de Huascar). SHA256.ComputeHash(Stream) no tiene ese limite.
string HashFile(string path) { using var sha = System.Security.Cryptography.SHA256.Create(); using var fs = File.OpenRead(path); return Convert.ToHexString(sha.ComputeHash(fs)).ToLowerInvariant(); }
string MapSentido(string s) => s?.Trim() switch { "0" => "I", "1" => "V", "I" => "I", "V" => "V", _ => s?.Trim() ?? "" };

// REPODOSEXTRA: quita caracteres especiales invisibles (bytes nulos \0, BOM, y otros de control salvo TAB)
// que algunos sistemas GPS dejan alrededor de los campos -- ej. Genesis / Rivera: "|\02026-06-20 17:06:26\0|".
// No altera ningun caracter visible; si despues de limpiar la fila no cumple el formato, se salta igual.
string LimpiarCaracteres(string linea, out bool limpiada)
{
    limpiada = false;
    bool hay = false;
    foreach (var ch in linea) if ((ch < ' ' && ch != '\t') || ch == '\uFEFF') { hay = true; break; }
    if (!hay) return linea;
    var sbl = new System.Text.StringBuilder(linea.Length);
    foreach (var ch in linea) if (!((ch < ' ' && ch != '\t') || ch == '\uFEFF')) sbl.Append(ch);
    limpiada = true;
    return sbl.ToString();
}

Fila ParseFila(int nroFila, string linea)
{
    var f = new Fila { NroFila = nroFila };
    linea = LimpiarCaracteres(linea, out f.Limpiada);
    var partes = linea.Split('|');
    if (partes.Length != 11) { f.ErrorFormato = $"columnas_invalidas: se esperaban 11, se encontraron {partes.Length}"; return f; }
    try
    {
        f.Ruc = partes[0].Trim();
        f.Placa = Normaliza(partes[1]);
        f.Imei = partes[2].Trim();
        f.Ruta = partes[3].Trim();
        // REPODOSEXTRA: se acepta tambien el separador ISO 'T' (yyyy-MM-ddTHH:mm:ss, ej. Nueva Era): solo cambia el formato, no la data.
        f.FechaIni = DateTime.ParseExact(partes[4].Trim(), FORMATOS_FECHA, CultureInfo.InvariantCulture, DateTimeStyles.None);
        f.FechaTrack = DateTime.ParseExact(partes[5].Trim(), FORMATOS_FECHA, CultureInfo.InvariantCulture, DateTimeStyles.None);
        double lat = double.Parse(partes[6].Trim(), CultureInfo.InvariantCulture);
        double lon = double.Parse(partes[7].Trim(), CultureInfo.InvariantCulture);
        if (lat < -90 || lat > 90 || lon < -180 || lon > 180) { f.ErrorFormato = "coordenadas_fuera_de_rango"; return f; }
        f.Lat = lat; f.Lon = lon;
        f.Vel = string.IsNullOrWhiteSpace(partes[8]) ? 0 : double.Parse(partes[8].Trim(), CultureInfo.InvariantCulture);
        f.Sentido = MapSentido(partes[9]);
        f.Conductor = partes[10].Trim();
        if (string.IsNullOrEmpty(f.Ruc) || string.IsNullOrEmpty(f.Placa) || string.IsNullOrEmpty(f.Ruta))
            { f.ErrorFormato = "campo_obligatorio_vacio (RUC/PLACA/RUTA)"; return f; }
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
    public string ObsNoGuardado;   // fuera de rango, fuera de padron, o sin programacion (fila bien formada, pero no se procesa)
    public bool Limpiada;          // REPODOSEXTRA: se le quitaron caracteres especiales (\0, BOM, control)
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
class ResultadoCarga
{
    public string Archivo;
    public long IdCarga;
    public int FilasCsvTotal, FilasProcesadas, FilasFueraRango, FilasRechazoTecnico;
    public long ServiciosTotal;
    public double KmCalculado;
    public int ViajesAutoAprobados, ViajesPendientes, ViajesNoAplica;
    public int Caso2Aprob, Caso2Recorte, Caso2Rech; public double Caso2Repuesto, Caso2Pagado, Caso2Km, KmAprobadoTotal; // REGLA 2
    // Desglose de NO_APLICA (no se guardan como viaje/traza, solo como nota agregada aqui):
    public int ViajesExcedeTope; public double KmExcedeTope;
    public int ViajesFueraVentana; public double KmFueraVentana;
    public List<DetalleNoAplica> DetalleNoAplica = new();
    public List<string> Errores = new();
    public List<string> Avisos = new();   // REPODOSEXTRA: filas saltadas por formato (no bloquean)
    public int FilasDuplicadas, FilasPlacaSstr, FilasLimpiadas; // REPODOSEXTRA
    public List<string> PlacasSstrDetectadas = new(), OrigenDuplicados = new();
}
// Detalle por PLACA+DIA de lo que quedo NO_APLICA (no se guarda viaje/traza, solo esta fila resumen).
// EXCEDE_TOPE: Cutoff siempre null (Caso 1 no tiene ventana horaria, solo tope). FUERA_VENTANA: Cutoff
// es la hora exacta de fin del ultimo viaje oficial de ese dia -- eso ES la "ventana horaria": todo lo
// que ocurre ANTES de esa hora, ese dia, para esa placa, se considera ya cubierto por el KM oficial.
class DetalleNoAplica
{
    public string Placa; public DateTime Dia; public string Motivo;
    public double Tope; public double Oficial; public DateTime? Cutoff;
    public int Viajes; public double Km;
}
