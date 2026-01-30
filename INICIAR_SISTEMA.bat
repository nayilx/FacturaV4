@echo off
title Sistema Toros PRO - Centro de Control
setlocal

echo ==========================================
echo    1. VERIFICANDO ESTADO DE DOCKER...
echo ==========================================

:: Verificar si Docker Desktop está corriendo
tasklist /FI "IMAGENAME eq Docker Desktop.exe" 2>NUL | find /I /N "Docker Desktop.exe">NUL
if "%ERRORLEVEL%"=="1" (
    echo [AVISO] Docker no esta abierto. Iniciando...
    start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    echo Esperando a que el motor de Docker cargue...
    :wait_docker
    timeout /t 5 /nobreak > nul
    docker stats --no-stream >nul 2>&1 || goto wait_docker
)

echo [OK] Docker esta activo.

echo.
echo ==========================================
echo    2. LEVANTANDO SERVIDORES CLUB TOROS
echo ==========================================

:: Inicia los contenedores (usa --build para asegurar cambios de codigo)
docker-compose up -d

echo.
echo Sincronizando base de datos y servicios...
timeout /t 6 /nobreak > nul

echo.
echo ==========================================
echo    3. ABRIENDO EN GOOGLE CHROME
echo ==========================================

set "CHROME_PATH=C:\Program Files\Google\Chrome\Application\chrome.exe"
set "CHROME_PATH_X86=C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"

if exist "%CHROME_PATH%" (
    start "" "%CHROME_PATH%" "http://localhost:8000"
) else if exist "%CHROME_PATH_X86%" (
    start "" "%CHROME_PATH_X86%" "http://localhost:8000"
) else (
    echo [!] Chrome no encontrado, usando navegador predeterminado...
    start http://localhost:8000
)

echo.
echo SISTEMA INICIADO CORRECTAMENTE.
timeout /t 3
exit