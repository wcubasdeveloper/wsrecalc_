using Microsoft.IdentityModel.Tokens;
using System.IdentityModel.Tokens.Jwt;
using System.Security.Claims;
using System.Text;

namespace Presentation.WebSocket.Service
{
    public class JwtValidationResult
    {
        public bool IsValid { get; set; }
        public string? ErrorMessage { get; set; }
        public ClaimsPrincipal? Claims { get; set; }

        // Claims específicos de tu token ATU
        public string? Ruc { get; set; }
        public string? NombreEmpresa { get; set; }
        public string? DiasVigencia { get; set; }
        public DateTime? Expiration { get; set; }
    }

    public interface IJwtValidationService
    {
        JwtValidationResult ValidateToken(string token);
    }

    public class JwtValidationService : IJwtValidationService
    {
        private readonly string _secretKey;
        private readonly string _issuer;
        private readonly string _audience;
        private readonly ILogger<JwtValidationService> _logger;

        public JwtValidationService(IConfiguration configuration, ILogger<JwtValidationService> logger)
        {
            _secretKey = configuration["Jwt:SecretKey"] ?? throw new ArgumentNullException("Jwt:SecretKey no configurado");
            _issuer = configuration["Jwt:Issuer"] ?? "";
            _audience = configuration["Jwt:Audience"] ?? "";
            _logger = logger;
        }

        public JwtValidationResult ValidateToken(string token)
        {
            var result = new JwtValidationResult();

            // 1. Verificar que no esté vacío
            if (string.IsNullOrWhiteSpace(token))
            {
                result.IsValid = false;
                result.ErrorMessage = "Token vacío o nulo";
                return result;
            }

            // 2. Verificar formato básico JWT (header.payload.signature)
            var parts = token.Split('.');
            if (parts.Length != 3)
            {
                result.IsValid = false;
                result.ErrorMessage = "Formato de token inválido. No es un JWT válido";
                return result;
            }

            try
            {
                var tokenHandler = new JwtSecurityTokenHandler();
                var key = Encoding.UTF8.GetBytes(_secretKey);

                // 3. Configurar parámetros de validación
                var validationParameters = new TokenValidationParameters
                {
                    ValidateIssuerSigningKey = true,
                    IssuerSigningKey = new SymmetricSecurityKey(key),
                    ValidateIssuer = true,
                    ValidIssuer = _issuer,
                    ValidateAudience = true,
                    ValidAudience = _audience,
                    ValidateLifetime = true,
                    ClockSkew = TimeSpan.FromMinutes(5) // 5 minutos de tolerancia
                };

                // 4. Validar el token
                var principal = tokenHandler.ValidateToken(token, validationParameters, out SecurityToken validatedToken);
                var jwtToken = (JwtSecurityToken)validatedToken;

                // 5. Extraer claims específicos de ATU
                result.IsValid = true;
                result.Claims = principal;
                result.Expiration = jwtToken.ValidTo;
                result.Ruc = principal.FindFirst("ruc")?.Value;
                result.NombreEmpresa = principal.FindFirst("nombreEmpresa")?.Value;
                result.DiasVigencia = principal.FindFirst("diasVigencia")?.Value;

                return result;
            }
            catch (SecurityTokenExpiredException)
            {
                result.IsValid = false;
                result.ErrorMessage = "Token expirado";
                _logger.LogWarning("Token JWT expirado");
                return result;
            }
            catch (SecurityTokenInvalidSignatureException)
            {
                result.IsValid = false;
                result.ErrorMessage = "Firma del token inválida";
                _logger.LogWarning("Firma JWT inválida - clave secreta incorrecta");
                return result;
            }
            catch (SecurityTokenInvalidIssuerException)
            {
                result.IsValid = false;
                result.ErrorMessage = "Emisor del token inválido";
                _logger.LogWarning("Issuer JWT inválido");
                return result;
            }
            catch (SecurityTokenInvalidAudienceException)
            {
                result.IsValid = false;
                result.ErrorMessage = "Audiencia del token inválida";
                _logger.LogWarning("Audience JWT inválido");
                return result;
            }
            catch (Exception ex)
            {
                result.IsValid = false;
                result.ErrorMessage = "Token invalido";
                _logger.LogWarning("JWT rechazado");
                return result;
            }
        }
    }
}
