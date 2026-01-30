@echo off
title Respaldo Automatico - Club Toros
setlocal

:: Configurar carpetas
set "BACKUP_DIR=%~dp0backups"
if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

:: Obtener fecha y hora de forma universal (ISO 8601)
for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value') do set datetime=%%I

:: Extraer partes: AAAAMMDD_HHMMSS
set "ANIO=%datetime:~0,4%"
set "MES=%datetime:~4,2%"
set "DIA=%datetime:~6,2%"
set "HORA=%datetime:~8,2%"
set "MIN=%datetime:~10,2%"
set "SEG=%datetime:~12,2%"

set "FECHA_FORMATO=%ANIO%-%MES%-%DIA%"
set "HORA_FORMATO=%HORA%-%MIN%-%SEG%"

set "ARCHIVO=%BACKUP_DIR%\backup_toros_%FECHA_FORMATO%_%HORA_FORMATO%.sql"

echo ==========================================
echo    INICIANDO RESPALDO DE BASE DE DATOS
echo ==========================================
echo Destino: %ARCHIVO%

:: Ejecutar el backup en Docker
docker exec factura_toros_pro-db-1 pg_dump -U postgres facturas > "%ARCHIVO%"

:: Verificar si el archivo se creo y mostrar resultado final
if exist "%ARCHIVO%" (
    echo.
    echo ==========================================
    echo    BACKUP COMPLETADO EXITOSAMENTE
    echo    Fecha: %FECHA_FORMATO%
    echo    Hora:  %HORA%:%MIN%:%SEG%
    echo ==========================================
) else (
    echo.
    echo [ERROR] No se pudo generar el archivo de respaldo.
    echo Verifique que Docker este iniciado.
)

timeout /t 5