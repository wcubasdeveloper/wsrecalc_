namespace Application.Abstractions;

/// <summary>
/// Bitácora de conexiones WebSocket (conciliación: ¿el proveedor se conectó? ¿token válido?).
/// No bloqueante (cola interna + escritor en background).
/// </summary>
public interface IConexionLogService
{
    void RegistrarConexion(string clientId, string ip, string? ruc, string? operador,
                           bool tokenValido, string? motivoRechazo, string? rutasToken);

    void RegistrarDesconexion(string clientId, long tramasRecibidas);
}
