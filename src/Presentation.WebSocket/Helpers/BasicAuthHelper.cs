using System.Security.Cryptography;
using System.Text;

namespace Presentation.WebSocket.Helpers;

public static class BasicAuthHelper
{
    /// <summary>Valida el header "Authorization: Basic base64(usuario:password)" contra las credenciales configuradas.</summary>
    public static bool IsAuthorized(HttpRequest request, string expectedUsername, string expectedPassword)
    {
        if (string.IsNullOrEmpty(expectedUsername) || string.IsNullOrEmpty(expectedPassword))
            return false;

        if (!request.Headers.TryGetValue("Authorization", out var header))
            return false;

        var value = header.ToString();
        if (!value.StartsWith("Basic ", StringComparison.OrdinalIgnoreCase))
            return false;

        string decoded;
        try
        {
            var bytes = Convert.FromBase64String(value["Basic ".Length..].Trim());
            decoded = Encoding.UTF8.GetString(bytes);
        }
        catch (FormatException)
        {
            return false;
        }

        var separatorIndex = decoded.IndexOf(':');
        if (separatorIndex < 0) return false;

        var username = decoded[..separatorIndex];
        var password = decoded[(separatorIndex + 1)..];

        return FixedTimeEquals(username, expectedUsername) && FixedTimeEquals(password, expectedPassword);
    }

    private static bool FixedTimeEquals(string a, string b)
    {
        var aBytes = Encoding.UTF8.GetBytes(a);
        var bBytes = Encoding.UTF8.GetBytes(b);
        return aBytes.Length == bBytes.Length && CryptographicOperations.FixedTimeEquals(aBytes, bBytes);
    }
}
