using System.Collections.Concurrent;

namespace Presentation.WebSocket.Managers
{
    using System.Collections.Concurrent;
    using System.Net.WebSockets;


    public sealed class WebSocketConnectionManager
    {
        private readonly ConcurrentDictionary<string, (WebSocket Socket, DateTime ConnectedAt, string Ip)> _sockets = new();

        public void AddSocket(string clientId, WebSocket socket, string ip)
        {
            _sockets.TryAdd(clientId, (socket, DateTime.UtcNow.AddHours(-5), ip));
        }

        public void RemoveSocket(string clientId)
        {
            _sockets.TryRemove(clientId, out _);
        }

        public int Count => _sockets.Count;

        public IEnumerable<object> GetClients()
        {
            return _sockets.Select(kvp => new
            {
                ClientId = kvp.Key,
                kvp.Value.Ip,
                ConnectedAt = kvp.Value.ConnectedAt
            });
        }
    }
}
