FROM mcr.microsoft.com/dotnet/aspnet:8.0 AS base
WORKDIR /app
EXPOSE 80
EXPOSE 443
EXPOSE 8001

WORKDIR /app
COPY published-app/ .

ENTRYPOINT ["dotnet", "Presentation.WebSocket.dll"]
