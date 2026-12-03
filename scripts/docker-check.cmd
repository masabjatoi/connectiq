@echo off
rem Builds and starts ConnectIQ with Docker, then records status and logs in docker-check.log
rem (project root) so the result can be reviewed. Works from cmd, PowerShell or a double-click.
setlocal
cd /d "%~dp0.."
set LOG=docker-check.log

echo ConnectIQ docker check > %LOG%
echo Started: %DATE% %TIME% >> %LOG%
echo. >> %LOG%

echo [1/5] Docker version...
echo ===== docker version ===== >> %LOG%
docker version >> %LOG% 2>&1
docker compose version >> %LOG% 2>&1

echo [2/5] Building images and starting services (first run can take 5-10 minutes)...
echo. >> %LOG%
echo ===== docker compose up --build -d ===== >> %LOG%
docker compose up --build -d >> %LOG% 2>&1
echo exit code: %ERRORLEVEL% >> %LOG%

echo [3/5] Waiting 60 seconds for health checks...
timeout /t 60 /nobreak > nul

echo [4/5] Checking service status and the web page...
echo. >> %LOG%
echo ===== docker compose ps -a ===== >> %LOG%
docker compose ps -a >> %LOG% 2>&1
echo. >> %LOG%
echo ===== api /readyz (inside the api container) ===== >> %LOG%
docker compose exec -T api python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/readyz',timeout=5).read().decode())" >> %LOG% 2>&1
echo. >> %LOG%
echo ===== GET http://localhost:8080/ ===== >> %LOG%
curl.exe -s -o nul -w "HTTP %%{http_code}" http://localhost:8080/ >> %LOG% 2>&1
echo. >> %LOG%

echo [5/5] Collecting logs...
echo. >> %LOG%
echo ===== docker compose logs (last 150 lines per service) ===== >> %LOG%
docker compose logs --no-color --tail=150 >> %LOG% 2>&1

echo. >> %LOG%
echo Finished: %DATE% %TIME% >> %LOG%
echo.
echo Done. Results are in %CD%\%LOG%
echo If everything is healthy, open http://localhost:8080
echo.
pause
