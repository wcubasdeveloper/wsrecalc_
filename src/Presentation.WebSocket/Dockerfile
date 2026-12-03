FROM mcr.microsoft.com/dotnet/sdk:8.0 AS build
WORKDIR /src

# Copiar archivos de proyecto primero (para aprovechar cache de Docker)
COPY ["src/Presentation.WebSocket/Presentation.WebSocket.csproj", "src/Presentation.WebSocket/"]
COPY ["src/Domain/Domain.csproj", "src/Domain/"]
COPY ["src/Application/Application.csproj", "src/Application/"]
COPY ["src/Infrastructure/Infrastructure.csproj", "src/Infrastructure/"]
COPY ["GpsWs.sln", "."]

# Restore dependencies
RUN dotnet restore "src/Presentation.WebSocket/Presentation.WebSocket.csproj"

# Copiar todo el código fuente
COPY . .

# Build y publish
WORKDIR "/src/src/Presentation.WebSocket"
RUN dotnet publish "Presentation.WebSocket.csproj" -c Release -o /app/publish --no-restore

# Runtime stage
FROM mcr.microsoft.com/dotnet/aspnet:8.0
WORKDIR /app
COPY --from=build /app/publish .

# CORREGIR: usar el puerto que expones en docker-compose
ENV ASPNETCORE_URLS=http://+:5001
EXPOSE 5001

ENTRYPOINT ["dotnet", "Presentation.WebSocket.dll"]