using Domain.Common;
using Domain.Enums;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using System.DirectoryServices.Protocols;
using System.Net.WebSockets;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;

namespace Presentation.WebSocket.Helpers
{
    public static class WebSocketResponseHelper
    {
        private static readonly JsonSerializerOptions _options = new JsonSerializerOptions
        {
            Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
            WriteIndented = false
        };

        public static async Task<string> SendResponseAsync(
            System.Net.WebSockets.WebSocket ws,
            TrackErrorCode code,
            string? identifier,
            CancellationToken token,
            ILogger? logger = null,        // AGREGAR
            bool enableDebug = false)
        {
            var response = ApiResponse.FromErrorCode(code, identifier);
            var json = JsonSerializer.Serialize(response, _options);
            var bytes = Encoding.UTF8.GetBytes(json);

            // LOG: Antes de enviar
            if (enableDebug && logger != null)
                logger.LogInformation("5.- Enviando respuesta: {json}", json);

            try
            {
                await ws.SendAsync(bytes, WebSocketMessageType.Text, true, token);

                if (enableDebug && logger != null)
                    logger.LogInformation("6.- Respuesta enviada exitosamente");
            }
            catch (Exception ex)
            {
                if (enableDebug && logger != null)
                    logger.LogError("Error enviando respuesta: {error}", ex.Message);
            }


            return json; // Retornar para logging
        }


        public static async Task SendResponseAsync(
            System.Net.WebSockets.WebSocket ws,
            TrackErrorCode code,
            CancellationToken token,
            ILogger? logger = null,
            bool enableDebug = false)
        {
            var response = ApiResponse.FromErrorCode(code);
            var json = JsonSerializer.Serialize(response, _options); //con opciones
            var bytes = Encoding.UTF8.GetBytes(json);

            if (enableDebug && logger != null)
                logger.LogInformation("5.- Enviando respuesta: {json}", json);

            try
            {
                await ws.SendAsync(bytes, WebSocketMessageType.Text, true, token);
                if (enableDebug && logger != null)
                    logger.LogInformation("6.- Respuesta enviada exitosamente");
            }
            catch (Exception ex)
            {
                if (enableDebug && logger != null)
                    logger.LogError("Error enviando respuesta: {error}", ex.Message);
            }

        }

    }
}
