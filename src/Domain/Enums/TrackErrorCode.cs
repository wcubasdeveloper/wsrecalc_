using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Enums
{
    public enum TrackErrorCode
    {
        /// <summary>
        /// Operación exitosa
        /// </summary>
        Success = 0,

        /// <summary>
        /// Error de formato general en la trama JSON
        /// </summary>
        InvalidFormat = 1,

        /// <summary>
        /// El parámetro ts es inválido (0, negativo o fuera de rango)
        /// </summary>
        InvalidTimestamp = 2,

        /// <summary>
        /// Token de autenticación inválido
        /// </summary>
        InvalidToken = 3,

        /// <summary>
        /// La trama enviada está fuera de tiempo
        /// </summary>
        TrackRejected = 4,

        /// <summary>
        /// El identificador está vacío
        /// </summary>
        IdentifierNull = 5,

        /// <summary>
        /// IMEI inválido (debe ser alfanumerico  20 dígitos)
        /// </summary>
        InvalidImei = 6,

        /// <summary>
        /// Placa inválida (caracteres especiales no permitidos, máx 6 caracteres)
        /// </summary>
        InvalidLicensePlate = 7,

        /// <summary>
        /// Coordenadas inválidas (latitud fuera de -90 a 90, longitud fuera de -180 a 180)
        /// </summary>
        InvalidCoordinates = 8,

        /// <summary>
        /// Velocidad inválida (debe ser 0-999.99 km/h)
        /// </summary>
        InvalidSpeed = 9,

        /// <summary>
        /// Operador inválido (caracteres especiales no permitidos)
        /// </summary>
        InvalidOperator = 10,

        /// <summary>
        /// Identificador inválido (solo letras y números, máx 50 caracteres)
        /// </summary>
        InvalidIdentifier = 11,

        /// <summary>
        /// ID de ruta inválido (caracteres especiales no permitidos, máx 50 caracteres)
        /// </summary>
        InvalidRouteId = 12,

        /// <summary>
        /// ID de dirección/sentido inválido (caracteres especiales no permitidos, máx 20 caracteres)
        /// </summary>
        InvalidDirectionId = 13,

        /// <summary>
        /// ID de conductor inválido (caracteres especiales no permitidos, máx 20 caracteres)
        /// </summary>
        InvalidDriverId = 14,

        /// <summary>
        /// Mensaje demasiado grande (máx 10KB permitidos)
        /// </summary>
        MessageTooLarge = 15,

        /// <summary>
        /// El timestamp del track (ts) no puede ser anterior al inicio del viaje (tsinitialtrip)
        /// </summary>
        TimestampBeforeTrip = 16,

        /// <summary>
        /// El timestamp del track (ts) no debe diferir más de 1 hora respecto a la hora actual del servidor
        /// </summary>
        TimestampOutOfRange = 17,

        /// <summary>
        /// IMEI no registrado o inactivo en el catálogo de vehículos de monitoreo
        /// </summary>
        ImeiNotRegistered = 18,

        /// <summary>
        /// Los datos del vehículo no coinciden con el registro de la autoridad
        /// (placa↔IMEI, o empresa/ruta no corresponde al vehículo).
        /// </summary>
        LicensePlateMismatch = 19
    }

    public static class TrackErrorCodeExtensions
    {
        public static string GetDescription(this TrackErrorCode code)
        {
            return code switch
            {
                TrackErrorCode.Success => "Se recepcionó la trama correctamente.",
                TrackErrorCode.InvalidFormat => "Verificar el formato de la trama enviada.",
                TrackErrorCode.InvalidTimestamp => "El formato del parámetro timestamp es incorrecto.",
                TrackErrorCode.InvalidToken => "Token de autenticación no es el correcto.",
                TrackErrorCode.TrackRejected => "La trama fue rechazada, verificar los datos de envío.",
                TrackErrorCode.IdentifierNull => "El identificador de la trama está vacía.",
                TrackErrorCode.InvalidImei => "IMEI inválido, solo se permiten letras y números, máximo 20 caracteres.",
                TrackErrorCode.InvalidLicensePlate => "Placa inválida: máximo 7 caracteres alfanuméricos, puede incluir guiones.",
                TrackErrorCode.InvalidCoordinates => "Coordenadas inválidas: latitud debe estar entre -90 y 90, longitud entre -180 y 180.",
                TrackErrorCode.InvalidSpeed => "Velocidad ingresada, inválida.",
                TrackErrorCode.InvalidOperator => "Operador inválido: contiene caracteres no permitidos.",
                TrackErrorCode.InvalidIdentifier => "Identificador inválido: solo se permiten letras y números, máximo 50 caracteres.",
                TrackErrorCode.InvalidRouteId => "ID de ruta inválido: contiene caracteres no permitidos, máximo 10 caracteres.",
                TrackErrorCode.InvalidDirectionId => "ID de dirección inválido: debe ser 0 (ida) o 1 (regreso).",
                TrackErrorCode.InvalidDriverId => "ID de conductor inválido: contiene caracteres no permitidos, máximo 20 caracteres.",
                TrackErrorCode.MessageTooLarge => "Mensaje demasiado grande: tamaño máximo permitido es 10KB.",
                TrackErrorCode.TimestampBeforeTrip => "El timestamp del track (ts) no puede ser anterior al inicio del viaje (tsinitialtrip).",
                TrackErrorCode.TimestampOutOfRange => "El timestamp del track (ts) no debe diferir a la hora actual.",
                TrackErrorCode.ImeiNotRegistered => "El IMEI no está registrado o no se encuentra activo en el sistema.",
                TrackErrorCode.LicensePlateMismatch => "Los datos del vehículo (placa/empresa/ruta) no coinciden con el registro de la autoridad.",
                _ => "Error desconocido"
            };
        }

        public static string GetCode(this TrackErrorCode code)
        {
            // "01", "02", ...
            return ((int)code).ToString("00");
        }
    }
}