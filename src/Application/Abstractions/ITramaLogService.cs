using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions
{
    public interface ITramaLogService
    {
        Task LogTramaAsync(string clientId, string clientIP, string incomingMessage,
                          string outgoingResponse, string status, bool success);

        Task LogInvalidImeiAsync(string message, string invalidImeisList);
        Task LogInvalidImeiAsync(string message, Dictionary<string, List<string>> invalidImeisByOperator);

        Task LogPlacaNoCoincideAsync(string message, Dictionary<string, List<string>> placaNoCoincideByOperator);

    }
}
