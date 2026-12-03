using Oracle.ManagedDataAccess.Client;
using System.Text;

// Default = PROD. El archivo local ".env" (gitignored, en este mismo directorio) tiene PRIORIDAD MAXIMA
// -- es un override explicito y deliberado (ej. para apuntar a dev sin pasar ninguna credencial en el
// comando), y no debe perder contra un DBTOOL_CS que ya este seteado de forma persistente en el entorno
// (ej. variable de usuario de Windows) apuntando a otro ambiente por defecto -- eso ya causo una corrida
// accidental contra PROD cuando la intencion era DEV.
var envFile = Path.Combine(AppContext.BaseDirectory, "..", "..", "..", ".env");
var cs = (File.Exists(envFile) ? File.ReadAllText(envFile).Trim() : null)
         ?? Environment.GetEnvironmentVariable("DBTOOL_CS")
         ?? "User Id=__USER__;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST__)(PORT=1521))(CONNECT_DATA=(SID=__SID__)));Pooling=false;Connection Timeout=30";
Console.WriteLine("Data Source: " + (cs.Contains("172.18.0.156") ? "PROD (172.18.0.156/ORCL)" : cs.Contains("10.100.104.87") ? "DEV (10.100.104.87/ORCLATU)" : "OTRO"));

// SQL viene de un archivo pasado como argumento (cada sentencia separada por una línea ";;")
var sqlFile = args.Length > 0 ? args[0] : "query.sql";
var script = File.ReadAllText(sqlFile, Encoding.UTF8);
var statements = script.Split(";;", StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);

using var conn = new OracleConnection(cs);
conn.Open();

foreach (var sql in statements)
{
    if (string.IsNullOrWhiteSpace(sql)) continue;
    Console.WriteLine(new string('=', 90));
    Console.WriteLine(sql.Length > 200 ? sql.Substring(0, 200) + "..." : sql);
    Console.WriteLine(new string('=', 90));
    try
    {
        using var cmd = new OracleCommand(sql, conn) { BindByName = true };
        var head = sql.TrimStart().ToUpperInvariant();
        if (!head.StartsWith("SELECT") && !head.StartsWith("WITH"))
        {
            // DDL/DML
            int aff = cmd.ExecuteNonQuery();
            Console.WriteLine($"OK (ExecuteNonQuery, filas afectadas: {aff})");
            Console.WriteLine();
            continue;
        }
        using var r = cmd.ExecuteReader();
        var cols = new string[r.FieldCount];
        for (int i = 0; i < r.FieldCount; i++) cols[i] = r.GetName(i);
        Console.WriteLine(string.Join(" | ", cols));
        Console.WriteLine(new string('-', 90));
        int n = 0;
        while (r.Read())
        {
            var vals = new string[r.FieldCount];
            for (int i = 0; i < r.FieldCount; i++)
            {
                var v = r.IsDBNull(i) ? "<null>" : r.GetValue(i)?.ToString();
                vals[i] = v?.Length > 2000 ? v.Substring(0, 2000) : v;
            }
            Console.WriteLine(string.Join(" | ", vals));
            n++;
        }
        Console.WriteLine($"({n} filas)");
    }
    catch (Exception ex)
    {
        Console.WriteLine("ERROR: " + ex.Message);
    }
    Console.WriteLine();
}
conn.Close();
