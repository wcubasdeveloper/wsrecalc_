using Oracle.ManagedDataAccess.Client;
using Oracle.ManagedDataAccess.Types;
using System.Data;
using System.Globalization;

// ============================================================================
// RECALC-REPODOS - Segunda reposicion del Periodo 1 (13-jun al 02-jul 2026),
// carga extemporanea (CSV) para completar el resto del Periodo 1 (la primera
// reposicion, _recalcreposicion, cubrio 03-12 jun 2026). Proyecto NUEVO e
// independiente: NO toca _recalc/Program.cs ni _recalcreposicion/Program.cs.
//
// A diferencia de _recalcreposicion, este modulo NUNCA escribe en tablas
// oficiales (ni SICM_KM_SERVICIO_RECALC ni SICM_KM_SERVICIO_PRIMERO, ni ningun
// flag ahi) -- el Periodo 1 es SOLO LECTURA para este proceso. Todo el
// resultado vive en SICM_REPO2_CARGA / SICM_REPO2_VIAJE / SICM_REPO2_TRAZA.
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

const double BUFFER_M = 1000.0;     // corredor oficial: 1 km (identico a _recalc)
const double MIN_KM = 0.01;         // micro-movimiento (10 m)
const double CELL = 0.01;           // grilla ~1.1 km
const int SENTIDO_MUESTRA = 100;    // mayoria de las primeras tramas decide el sentido del viaje
const double SALTO_MAX_KM = 1.0;    // salto > 1 km entre puntos no cuenta (SALTO_DISTANCIA)
const double BUFFER_DESVIO_M = 500.0; // corredor de desvio autorizado, buffer mas estricto que la ruta oficial
// NOTA: a diferencia de _recalc, aqui NO existe gate DELAY_REGISTRO (la carga por CSV
// siempre se sube dias despues del track real; ese gate rechazaria todo).
// NOTA: a diferencia de _recalc, aqui NO se compacta (1 fila de CSV = 1 fila de traza SIEMPRE),
// para que el operador pueda ver punto por punto por que se conto o no cada trama.
DateTime RANGO_MIN = new DateTime(2026, 6, 13);
DateTime RANGO_MAX = new DateTime(2026, 7, 2); // inclusive
// Periodo de referencia para el tope de KM/dia por placa: TODO el Periodo 1 (03-jun a 02-jul),
// leido de SICM_KM_SERVICIO_PRIMERO (ver docs/implementacionreposicion2.md).
DateTime REF_MIN = new DateTime(2026, 6, 3);
DateTime REF_MAX = new DateTime(2026, 7, 2); // inclusive

string modo = null, csvPath = null, rucArg = null, usuario = null, env = "dev";
string idCargaArg = null, usuarioRevisor = null, decision = null, motivoArg = null;
string carpetaBase = null, soloRuc = null, carpetaEntrada = null, carpetaSalida = null;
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
    }
}

// modo prefiltrar: solo lee/escribe archivos en disco, NO toca Oracle -- se resuelve antes de abrir
// la conexion para no depender de --env ni de la disponibilidad de la BD.
if (modo == "prefiltrar") { ModoPrefiltrar(); return; }

string CS = env == "prod" ? CS_PROD : CS_DEV;
string envLabel = env == "prod" ? "PROD (172.18.0.156/ORCL)" : "DEV (10.100.104.87/ORCLATU)";

using var con = new OracleConnection(CS);
con.Open();
Console.WriteLine($"== RECALC-REPODOS env={envLabel} modo={modo} ==");
Console.WriteLine("Conectado (solo lectura de padron/geometria/periodo1 + escritura SOLO en SICM_REPO2_*).");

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
// ProcesarArchivo las marca FUERA_RANGO_AUTORIZADO y nunca las guarda en SICM_REPO2_*). Los archivos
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
    var r = ProcesarArchivo(csvPath, rucArg, usuario);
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
        .Where(d => System.Text.RegularExpressions.Regex.IsMatch(d.Name, @"^\d+-\d{11}$"))
        .OrderBy(d => d.Name, StringComparer.Ordinal)
        .ToList();
    if (soloRuc != null) carpetas = carpetas.Where(d => d.Name.EndsWith("-" + soloRuc.Trim())).ToList();
    Console.WriteLine($"Empresas a procesar: {carpetas.Count} (carpeta base: {carpetaBase}).");

    int nFavorables = 0, nNoFavorables = 0;
    foreach (var carpeta in carpetas)
    {
        string ruc = carpeta.Name.Split('-').Last();

        // Idempotencia: si esta empresa ya tiene un resumen.md de una corrida anterior, se omite --
        // asi el lote se puede re-lanzar tal cual (ej. despues de un corte) sin reprocesar de nuevo
        // empresas ya resueltas (algunas tienen archivos multi-GB y tardan varios minutos).
        string resumenPath = Path.Combine(carpeta.FullName, "resumen.md");
        if (File.Exists(resumenPath))
        {
            Console.WriteLine($"\n=== {carpeta.Name} == OMITIDA (ya tiene resumen.md de una corrida anterior) ===");
            continue;
        }

        // resumen.md (escrito por una corrida anterior de este mismo modo) NO es data de la empresa --
        // si no se excluye, una segunda corrida sobre la misma carpeta lo toma como archivo a validar y
        // siempre falla.
        var archivos = Directory.GetFiles(carpeta.FullName)
            .Where(f => !string.Equals(Path.GetFileName(f), "resumen.md", StringComparison.OrdinalIgnoreCase))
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
        bool modoLiviano = totalBytesEmpresa > UMBRAL_LIVIANO_BYTES;
        if (modoLiviano)
            Console.WriteLine($"  Empresa grande ({totalBytesEmpresa / 1024 / 1024} MB acumulados > {UMBRAL_LIVIANO_BYTES / 1024 / 1024} MB): validacion en modo liviano (streaming, sin retener en memoria).");

        var archivosRechazados = new List<(string nombre, List<string> errores)>();
        var archivosValidos = new List<string>();
        var filasPorArchivo = new Dictionary<string, List<Fila>>();
        foreach (var a in archivos)
        {
            if (modoLiviano)
            {
                var (ok, errores) = ValidarArchivoLiviano(a);
                if (!ok) archivosRechazados.Add((Path.GetFileName(a), errores));
                else archivosValidos.Add(a);
            }
            else
            {
                var (ok, errores, filasArchivo) = ValidarArchivoMinimo(a);
                if (!ok) archivosRechazados.Add((Path.GetFileName(a), errores));
                else { archivosValidos.Add(a); filasPorArchivo[a] = filasArchivo; }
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

        Console.WriteLine("  Procesando archivo(s) valido(s)...");
        var resultados = new List<ResultadoCarga>();
        foreach (var a in archivosValidos)
        {
            Console.WriteLine($"  -- {Path.GetFileName(a)} --");
            resultados.Add(ProcesarArchivo(a, ruc, usuario, modoLiviano ? null : filasPorArchivo[a]));
        }
        EscribirResumen(carpeta.FullName, ruc, true, null, resultados, archivosRechazados.Count > 0 ? archivosRechazados : null);
        nFavorables++;
    }
    Console.WriteLine($"\n== FIN LOTE == empresas:{carpetas.Count} favorables:{nFavorables} noFavorables:{nNoFavorables}");
}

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
    bool ok = !filas.Any(f => f.ErrorFormato != null);
    return (ok, ok ? new List<string>() : errores, ok ? filas : null);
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

    bool ok = true, huboFilas = false;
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
            if (f.ErrorFormato != null)
            {
                ok = false;
                if (errores.Count < 5)
                    errores.Add($"fila {i}: {f.ErrorFormato} -- contenido: \"{linea.Substring(0, Math.Min(150, linea.Length))}\"");
            }
        }
    }
    if (!huboFilas) { errores.Add("CSV vacio (solo encabezado o nada)."); return (false, errores); }
    return (ok, ok ? new List<string>() : errores);
}

void EscribirResumen(string carpetaEmpresa, string ruc, bool favorable, List<string> erroresDetalle, List<ResultadoCarga> resultados, List<(string nombre, List<string> errores)> archivosRechazados)
{
    var sb = new System.Text.StringBuilder();
    sb.AppendLine($"# Resumen de procesamiento -- RUC {ruc}");
    sb.AppendLine();
    sb.AppendLine($"**Fecha de procesamiento**: {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
    sb.AppendLine($"**Resultado**: {(favorable ? "FAVORABLE" : "NO FAVORABLE")}");
    sb.AppendLine();
    if (!favorable)
    {
        sb.AppendLine("## Motivo de rechazo");
        sb.AppendLine();
        sb.AppendLine("Ningun archivo de esta empresa cumple el formato minimo (sin auto-correccion, ver regla de negocio) -- no se proceso nada.");
        sb.AppendLine();
        foreach (var e in erroresDetalle) sb.AppendLine($"- {e}");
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
        sb.AppendLine("## Archivos procesados");
        sb.AppendLine();
        sb.AppendLine("| Archivo | ID_CARGA | Filas CSV | Procesadas | Fuera de rango | Rechazo tecnico | Servicios | KM calculado | Auto-aprobados (Caso 1) | Pendientes revision (Caso 2) | No aplica |");
        sb.AppendLine("|---|---|---|---|---|---|---|---|---|---|---|");
        foreach (var r in resultados)
            sb.AppendLine($"| {r.Archivo} | {r.IdCarga} | {r.FilasCsvTotal} | {r.FilasProcesadas} | {r.FilasFueraRango} | {r.FilasRechazoTecnico} | {r.ServiciosTotal} | {r.KmCalculado:F2} | {r.ViajesAutoAprobados} | {r.ViajesPendientes} | {r.ViajesNoAplica} |");
        sb.AppendLine();
        sb.AppendLine("## Totales");
        sb.AppendLine();
        sb.AppendLine($"- KM calculado total: {resultados.Sum(x => x.KmCalculado):F2}");
        sb.AppendLine($"- Viajes auto-aprobados (Caso 1, dia sin KM oficial -- ya quedaron ESTADO_REVISION=APROBADO): {resultados.Sum(x => x.ViajesAutoAprobados)}");
        sb.AppendLine($"- Viajes pendientes de revision manual (Caso 2, dia con KM oficial > 0): {resultados.Sum(x => x.ViajesPendientes)}");
        sb.AppendLine();
        sb.AppendLine("## Nota: viajes que no aplican (NO se guardaron como viaje/traza en SICM_REPO2_*, solo esta nota agregada)");
        sb.AppendLine();
        sb.AppendLine($"- Excede el tope historico de la placa (Caso 1): {resultados.Sum(x => x.ViajesExcedeTope)} viajes, {resultados.Sum(x => x.KmExcedeTope):F2} km.");
        sb.AppendLine($"- Fuera de la ventana horaria (Caso 2): {resultados.Sum(x => x.ViajesFueraVentana)} viajes, {resultados.Sum(x => x.KmFueraVentana):F2} km.");
        sb.AppendLine();
        sb.AppendLine("**Que es la \"ventana horaria\" (Caso 2)**: cuando la placa ya tiene KM oficial ese dia en el Periodo 1, ");
        sb.AppendLine("solo se puede reponer lo que ocurre DESPUES de la hora en que termino el ULTIMO viaje oficial de ese dia ");
        sb.AppendLine("(columna \"Fin ultimo viaje oficial\" abajo) -- para no pagar dos veces el mismo tiempo. Todo viaje de la ");
        sb.AppendLine("reposicion que empieza ANTES de esa hora, ese dia, para esa placa, se descarta por completo (no se guarda).");
        sb.AppendLine();
        sb.AppendLine("**Que es \"excede el tope\" (Caso 1)**: cuando la placa NO tiene KM oficial ese dia, el limite es el maximo ");
        sb.AppendLine("de KM que esa placa recorrio en un solo dia en TODO el Periodo 1 (03-jun al 02-jul, columna \"Tope historico\" ");
        sb.AppendLine("abajo) -- lo que supera ese limite (ordenado de mayor a menor KM) se descarta.");

        var detalle = resultados.SelectMany(x => x.DetalleNoAplica).OrderBy(d => d.Placa).ThenBy(d => d.Dia).ToList();
        if (detalle.Count > 0)
        {
            sb.AppendLine();
            sb.AppendLine("| Placa | Dia | Motivo | Tope historico (km) | KM oficial del dia | Fin ultimo viaje oficial (corte de ventana) | Viajes descartados | KM descartado |");
            sb.AppendLine("|---|---|---|---|---|---|---|---|");
            foreach (var d in detalle)
            {
                string motivoTxt = d.Motivo == "EXCEDE_TOPE" ? "Excede tope (Caso 1)" : "Fuera de ventana horaria (Caso 2)";
                string cutoffTxt = d.Cutoff.HasValue ? d.Cutoff.Value.ToString("yyyy-MM-dd HH:mm:ss") : "N/A (Caso 1 no tiene ventana)";
                sb.AppendLine($"| {d.Placa} | {d.Dia:yyyy-MM-dd} | {motivoTxt} | {d.Tope:F2} | {d.Oficial:F2} | {cutoffTxt} | {d.Viajes} | {d.Km:F2} |");
            }
        }
    }
    File.WriteAllText(Path.Combine(carpetaEmpresa, "resumen.md"), sb.ToString(), System.Text.Encoding.UTF8);
    Console.WriteLine($"  resumen.md escrito en {carpetaEmpresa}");
}

// Nucleo del calculo para UN archivo (RUC dado). Reutilizable: --modo cargar lo llama una vez con los
// argumentos de linea de comandos (filasPrecalculadas=null, lee y parsea el archivo aqui mismo);
// --modo lote lo llama una vez por cada archivo de cada empresa, pasando las filas que ValidarArchivoMinimo
// ya parseo (evita leer/parsear el mismo archivo grande dos veces).
ResultadoCarga ProcesarArchivo(string csvPathP, string rucP, string usuarioP, List<Fila> filasPrecalculadas = null)
{
    var resultado = new ResultadoCarga { Archivo = Path.GetFileName(csvPathP) };
    if (!File.Exists(csvPathP)) { resultado.Errores.Add($"No existe el archivo: {csvPathP}"); return resultado; }

    List<Fila> filas;
    if (filasPrecalculadas != null)
    {
        filas = filasPrecalculadas;
        Console.WriteLine($"CSV ya parseado (validacion previa): {filas.Count} filas de datos (archivo: {Path.GetFileName(csvPathP)}).");
    }
    else
    {
        var lines = File.ReadAllLines(csvPathP, System.Text.Encoding.UTF8);
        if (lines.Length < 2) { resultado.Errores.Add("CSV vacio (solo encabezado o nada)."); return resultado; }
        filas = new List<Fila>();
        for (int i = 1; i < lines.Length; i++)
        {
            var linea = lines[i];
            if (string.IsNullOrWhiteSpace(linea)) continue;
            filas.Add(ParseFila(i + 1, linea));
        }
        Console.WriteLine($"CSV leido: {filas.Count} filas de datos (archivo: {Path.GetFileName(csvPathP)}).");
    }
    string hash = HashFile(csvPathP);

    // RUC solicitante (Paso previo a todo lo demas): la carga es de UN RUC. Si el CSV trae filas de
    // OTRO RUC (por error o intento de colar data ajena), se marcan pero NUNCA se procesan bajo esta carga.
    string rucSolicitante = rucP?.Trim();
    foreach (var f in filas.Where(f => f.ErrorFormato == null))
    {
        if (f.Ruc != rucSolicitante)
            f.ObsNoGuardado = $"RUC_NO_COINCIDE_SOLICITANTE (fila trae RUC={f.Ruc}, la carga es para RUC={rucSolicitante})";
    }

    // Rango autorizado: solo se PROCESAN filas 13-jun a 02-jul 2026; el resto se guarda igual, sin calcular.
    foreach (var f in filas.Where(f => f.ErrorFormato == null && f.ObsNoGuardado == null))
    {
        var fs = f.FechaIni.Value.Date;
        if (fs < RANGO_MIN || fs > RANGO_MAX) f.ObsNoGuardado = "FUERA_RANGO_AUTORIZADO (solo se repone 13-jun al 02-jul 2026)";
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

    // Desvios autorizados: buffer 500m, solo para las combinaciones ruta+dia presentes en filas validas.
    var combosDesvio = validas.Select(f => (f.Ruta, Dia: f.FechaIni.Value.Date)).Distinct().ToList();
    var desvios = CargarDesvios(con, combosDesvio);

    // Tope de KM/dia (historico, Periodo 1 completo) y KM oficial + ventana horaria del dia
    // -- ver docs/implementacionreposicion2.md. Todo esto es SOLO LECTURA sobre el Periodo 1.
    var placasPresentes = validas.Select(f => f.Placa).Distinct().ToList();
    var topes = CargarTopeKm(con, placasPresentes);
    var combosPlacaDia = validas.Select(f => (f.Placa, Dia: f.FechaIni.Value.Date)).Distinct().ToList();
    var kmOficialYVentana = CargarKmOficialYVentana(con, combosPlacaDia);

    // ---- Cabecera de carga (para tener ID_CARGA antes de insertar el resto) ----
    DateTime? fsMin = filas.Where(f => f.FechaIni.HasValue).Select(f => f.FechaIni.Value.Date).DefaultIfEmpty().Min();
    DateTime? fsMax = filas.Where(f => f.FechaIni.HasValue).Select(f => f.FechaIni.Value.Date).DefaultIfEmpty().Max();
    long idCarga = InsertCarga(con, rucP, Path.GetFileName(csvPathP), hash, usuarioP, fsMin, fsMax, filas.Count);
    resultado.IdCarga = idCarga;
    Console.WriteLine($"SICM_REPO2_CARGA creada: ID_CARGA={idCarga}.");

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
                var ordenados = trips.OrderByDescending(s => s.Km).ToList();
                var conservados = new List<TripState>();
                var excedentes = new List<TripState>();
                if (tope > 0)
                {
                    double acumulado = 0; bool corte = false;
                    foreach (var s in ordenados)
                    {
                        if (!corte) { conservados.Add(s); acumulado += s.Km; if (acumulado > tope) corte = true; }
                        else excedentes.Add(s);
                    }
                }
                else excedentes.AddRange(ordenados);

                foreach (var s in conservados)
                {
                    InsertarViajeCalculado(s, tope, oficial, cutoff, flagExcedeTope: 0, estado: "APROBADO",
                        obs: "AUTO_APROBADO_CASO1 (dia sin KM oficial en Periodo 1, dentro del tope historico de la placa)");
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
                // Caso 2 (dia CON KM oficial > 0): solo se considera lo posterior al cierre del ultimo viaje
                // oficial (ventana horaria) -- eso evita duplicar pago sobre tiempo ya oficial. TODO lo que
                // pasa esa ventana queda PENDIENTE para revision manual; el tope ya NO excluye nada por su
                // cuenta, solo se calcula FLAG_EXCEDE_TOPE como dato de referencia para quien revisa.
                var candidatos = trips.Where(s => s.HoraInicio >= cutoff.Value).OrderByDescending(s => s.Km).ToList();
                var fueraVentana = trips.Where(s => s.HoraInicio < cutoff.Value).ToList();
                double margenTope = Math.Max(0, tope - oficial); // el tope cubre el TOTAL del dia (oficial + repuesto)

                double acumuladoInformativo = 0;
                foreach (var s in candidatos)
                {
                    acumuladoInformativo += s.Km;
                    int excede = acumuladoInformativo > margenTope ? 1 : 0;
                    InsertarViajeCalculado(s, tope, oficial, cutoff, flagExcedeTope: excede, estado: "PENDIENTE",
                        obs: excede == 1
                            ? $"REVISAR_MANUAL (Caso 2: margen disponible={margenTope:F2} km/dia, este viaje hace superar el margen -- solo referencia, NO se excluyo automaticamente)"
                            : "REVISAR_MANUAL (Caso 2: dia con KM oficial > 0, requiere aprobacion del area)");
                    pendientes++;
                }
                // NO_APLICA (fuera de la ventana horaria, tiempo ya cubierto por el oficial): tampoco se
                // guarda viaje/traza -- mismo criterio que arriba, solo cuenta agregada para el resumen.md.
                foreach (var s in fueraVentana) { fueraVentanaCount++; fueraVentanaKm += s.Km; }
                if (fueraVentana.Count > 0)
                    detalleNoAplica.Add(new DetalleNoAplica
                    {
                        Placa = placa, Dia = dia, Motivo = "FUERA_VENTANA",
                        Tope = tope, Oficial = oficial, Cutoff = cutoff,
                        Viajes = fueraVentana.Count, Km = fueraVentana.Sum(s => s.Km)
                    });
            }

            serviciosTotal += trips.Count; kmTotal += trips.Sum(s => s.Km);
        }
        tripsPlacaActual.Clear();
    }

    void InsertarViajeCalculado(TripState s, double tope, double oficial, DateTime? cutoff, int flagExcedeTope, string estado, string obs)
    {
        int enRuta = s.Trazas.Count(t => (t[13] as string) == "RUTA");
        int enDesvio = s.Trazas.Count(t => (t[13] as string) == "DESVIO");
        int fuera = s.Trazas.Count - enRuta - enDesvio;
        int desc = s.Trazas.Count(t => (int)t[16] == 0);
        double pct = s.Trazas.Count > 0 ? Math.Round((double)(enRuta + enDesvio) / s.Trazas.Count * 100, 2) : 0;
        long idViaje = InsertViaje(con, idCarga, s, pct, enRuta, fuera, desc, enDesvio, tope, oficial, cutoff, flagExcedeTope, estado, obs, usuarioP);
        InsertTrazasDeViaje(con, idCarga, idViaje, s.Trazas);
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

    int filasFueraRango = filas.Count(f => f.ErrorFormato == null && f.ObsNoGuardado != null && f.ObsNoGuardado.StartsWith("FUERA_RANGO"));
    int filasRucAjeno = filas.Count(f => f.ErrorFormato == null && f.ObsNoGuardado != null && f.ObsNoGuardado.StartsWith("RUC_NO_COINCIDE"));
    int filasRechazoTecnico = filas.Count(f => f.ErrorFormato != null || (f.ObsNoGuardado != null && !f.ObsNoGuardado.StartsWith("FUERA_RANGO")));
    UpdateCargaFinal(con, idCarga, filas.Count, filas.Count, validas.Count, filasFueraRango, filasRechazoTecnico, serviciosTotal, kmTotal);

    int noAplicaTotal = excedeTopeCount + fueraVentanaCount;
    Console.WriteLine($"\n== FIN CARGA {idCarga} == filasCSV:{filas.Count} procesadas:{validas.Count} fueraRango:{filasFueraRango} rucAjeno:{filasRucAjeno} rechazoTecnico:{filasRechazoTecnico} servicios:{serviciosTotal} kmCalculado:{kmTotal:F2} autoAprobados:{autoAprobados} pendientes:{pendientes} noAplica:{noAplicaTotal} (excedeTope:{excedeTopeCount}/{excedeTopeKm:F2}km fueraVentana:{fueraVentanaCount}/{fueraVentanaKm:F2}km)");
    if (filasRucAjeno > 0) Console.WriteLine($"  AVISO: {filasRucAjeno} filas traian un RUC distinto al solicitante ({rucSolicitante}) -- marcadas en SICM_REPO2_TRAZA.OBS_NO_GUARDADO, NO procesadas.");
    Console.WriteLine("SICM_REPO2_CARGA actualizada: ESTADO=EN_REVISION.");

    resultado.FilasCsvTotal = filas.Count;
    resultado.FilasProcesadas = validas.Count;
    resultado.FilasFueraRango = filasFueraRango;
    resultado.FilasRechazoTecnico = filasRechazoTecnico;
    resultado.ServiciosTotal = serviciosTotal;
    resultado.KmCalculado = kmTotal;
    resultado.ViajesAutoAprobados = autoAprobados;
    resultado.ViajesPendientes = pendientes;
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
    var sql = $@"SELECT UPPER(REPLACE(PLACA,'-','')) PLACA, FECHA_SERVICIO, SUM(KM_COMERCIALES) KM, MAX(HORA_FIN) HORA_FIN_MAX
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
        DateTime? cutoff = rd.IsDBNull(3) ? (DateTime?)null : rd.GetDateTime(3);
        dict[(rd.GetString(0).Trim(), rd.GetDateTime(1).Date)] = (km, cutoff);
    }
    Console.WriteLine($"KM oficial + ventana horaria cargados (solo lectura, SICM_KM_SERVICIO_PRIMERO NRO_COPIA=1): {dict.Count} combinaciones placa+dia con KM > 0.");
    return dict;
}

long InsertCarga(OracleConnection c, string ruc, string archivo, string hash, string usuario, DateTime? fsMin, DateTime? fsMax, int filasCsvTotal)
{
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPO2_CARGA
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
    using var cmd = new OracleCommand(@"UPDATE SICM_REPO2_CARGA SET FILAS_GUARDADAS=:1, FILAS_PROCESADAS=:2,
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
    double topeKmPlaca, double kmOficialDia, DateTime? horaCorteVentana, int flagExcedeTope, string estadoRevision, string observacionAutomatica, string usuarioP)
{
    int flagValidoReposicion = estadoRevision != "NO_APLICA" ? 1 : 0;
    bool autoAprobado = estadoRevision == "APROBADO";
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPO2_VIAJE
        (ID_CARGA,PLACA,IMEI,CODIGO_RUTA,SENTIDO,RUC_EMPRESA,TSINITIALTRIP,FECHA_SERVICIO,HORA_INICIO,HORA_FIN,
         KM_COMERCIALES,KM_TOTALES_HAVERSINE,TRAMAS_TOTAL,TRAMAS_EN_RUTA,TRAMAS_FUERA_RUTA,TRAMAS_DESCARTADAS,
         PORCENTAJE_EN_RUTA,TRAMAS_EN_DESVIO,RESULTADO_SERVICIO,
         TOPE_KM_PLACA,KM_OFICIAL_DIA,HORA_CORTE_VENTANA,FLAG_EXCEDE_TOPE,FLAG_VALIDO_REPOSICION,OBSERVACION_AUTOMATICA,ESTADO_REVISION,
         USUARIO_REVISOR,FECHA_REVISION)
        VALUES (:1,:2,:3,:4,:5,:6,:7,:8,:9,:10,:11,:12,:13,:14,:15,:16,:17,:18,'REPOSICION',
         :19,:20,:21,:22,:23,:24,:25,:26,:27) RETURNING ID_VIAJE INTO :id", c) { BindByName = false };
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
    cmd.Parameters.Add(":26", OracleDbType.Varchar2).Value = autoAprobado ? (object)"SISTEMA (auto Caso1)" : DBNull.Value;
    cmd.Parameters.Add(":27", OracleDbType.Date).Value = autoAprobado ? (object)DateTime.Now : DBNull.Value;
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
    using var cmd = new OracleCommand(@"INSERT INTO SICM_REPO2_TRAZA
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
    if (idCargaArg == null || usuarioRevisor == null || decision == null) { Console.WriteLine("Faltan --id-carga/--usuario-revisor/--decision"); Environment.Exit(1); return; }
    long idCarga = long.Parse(idCargaArg);

    if (excluirViajes.Count > 0)
    {
        var inClause = string.Join(",", excluirViajes.Select((v, i) => $":v{i}"));
        using var cmd = new OracleCommand($@"UPDATE SICM_REPO2_VIAJE SET ESTADO_REVISION='EXCLUIDO', MOTIVO_EXCLUSION=:m,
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
        using var cmd = new OracleCommand($@"UPDATE SICM_REPO2_VIAJE SET ESTADO_REVISION='EXCLUIDO', MOTIVO_EXCLUSION=:m,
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
    using (var cmd = new OracleCommand(@"UPDATE SICM_REPO2_VIAJE SET ESTADO_REVISION='APROBADO', USUARIO_REVISOR=:u, FECHA_REVISION=SYSTIMESTAMP
        WHERE ID_CARGA=:c AND ESTADO_REVISION='PENDIENTE'", con) { BindByName = true })
    {
        cmd.Parameters.Add("u", OracleDbType.Varchar2).Value = usuarioRevisor;
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        cmd.ExecuteNonQuery();
        new OracleCommand("COMMIT", con).ExecuteNonQuery();
    }
    // NOTA: a diferencia de _recalcreposicion, aqui NO hay ningun flag en tabla oficial que revertir
    // si la carga se rechaza -- este modulo nunca escribio fuera de SICM_REPO2_*.
    double kmAprobado;
    using (var cmd = new OracleCommand("SELECT NVL(SUM(KM_COMERCIALES),0) FROM SICM_REPO2_VIAJE WHERE ID_CARGA=:c AND ESTADO_REVISION='APROBADO'", con) { BindByName = true })
    {
        cmd.Parameters.Add("c", OracleDbType.Int64).Value = idCarga;
        kmAprobado = Convert.ToDouble(cmd.ExecuteScalar(), CultureInfo.InvariantCulture);
    }
    using (var cmd = new OracleCommand(@"UPDATE SICM_REPO2_CARGA SET ESTADO=:e, USUARIO_REVISOR=:u, FECHA_REVISION=SYSTIMESTAMP,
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
    Console.WriteLine($"SICM_REPO2_CARGA {idCarga} -> ESTADO={decision}, KM_TOTAL_APROBADO={kmAprobado:F2}.");
}

// ================================================================ PARSEO CSV
string Normaliza(string placa) => placa?.Trim().ToUpperInvariant().Replace("-", "");
// Streaming (FileStream), no File.ReadAllBytes -- ese revienta con IOException en archivos >2GB
// (nos paso con los CSV grandes de Huascar). SHA256.ComputeHash(Stream) no tiene ese limite.
string HashFile(string path) { using var sha = System.Security.Cryptography.SHA256.Create(); using var fs = File.OpenRead(path); return Convert.ToHexString(sha.ComputeHash(fs)).ToLowerInvariant(); }
string MapSentido(string s) => s?.Trim() switch { "0" => "I", "1" => "V", "I" => "I", "V" => "V", _ => s?.Trim() ?? "" };

Fila ParseFila(int nroFila, string linea)
{
    var f = new Fila { NroFila = nroFila };
    var partes = linea.Split('|');
    if (partes.Length != 11) { f.ErrorFormato = $"columnas_invalidas: se esperaban 11, se encontraron {partes.Length}"; return f; }
    try
    {
        f.Ruc = partes[0].Trim();
        f.Placa = Normaliza(partes[1]);
        f.Imei = partes[2].Trim();
        f.Ruta = partes[3].Trim();
        f.FechaIni = DateTime.ParseExact(partes[4].Trim(), "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
        f.FechaTrack = DateTime.ParseExact(partes[5].Trim(), "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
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
    // Desglose de NO_APLICA (no se guardan como viaje/traza, solo como nota agregada aqui):
    public int ViajesExcedeTope; public double KmExcedeTope;
    public int ViajesFueraVentana; public double KmFueraVentana;
    public List<DetalleNoAplica> DetalleNoAplica = new();
    public List<string> Errores = new();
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
