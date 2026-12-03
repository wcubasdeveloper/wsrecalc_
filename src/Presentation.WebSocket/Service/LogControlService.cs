namespace Presentation.WebSocket.Service
{
    public class LogControlService
    {
        private bool _showTramaLogs = false; // Por defecto mostrar logs
        private readonly object _lock = new object();

        public bool ShowTramaLogs
        {
            get
            {
                lock (_lock)
                {
                    return _showTramaLogs;
                }
            }
            set
            {
                lock (_lock)
                {
                    _showTramaLogs = value;
                }
            }
        }

        public void EnableTramaLogs() => ShowTramaLogs = true;
        public void DisableTramaLogs() => ShowTramaLogs = false;

        public string GetStatus() => ShowTramaLogs ? "Habilitado" : "Deshabilitado";
    }
}
