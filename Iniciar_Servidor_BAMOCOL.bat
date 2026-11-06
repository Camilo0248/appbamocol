@echo off
title Lanzador Central - Sistema Remision Digital BAMOCOL
color 0A
echo ==========================================================
echo   INICIANDO SERVICIOS DE REMISION DIGITAL BAMOCOL S.A.
echo ==========================================================
echo.

:: 1. Compilar la ultima version del Panel Web para acceso externo
echo [1/4] Compilando Panel Web para acceso desde cualquier red (npm run build)...
cd /d C:\bamocol-api\bamocol-web
call npm run build

:: 2. Iniciar Backend FastAPI + Panel Web Unificado (Puerto 8000)
echo.
echo [2/4] Levantando API Backend y Servidor Web (Puerto 8000)...
start "BAMOCOL - API y Web Publica (Puerto 8000)" cmd /k "cd /d C:\bamocol-api && call venv\Scripts\activate.bat && uvicorn main:app --host 0.0.0.0 --port 8000 --reload"

:: 3. Iniciar Panel Web en modo desarrollo local (Puerto 5173)
echo [3/4] Levantando Panel Web Local (Puerto 5173)...
start "BAMOCOL - Panel Web Local" cmd /k "cd /d C:\bamocol-api\bamocol-web && npm run dev"

:: 4. Iniciar Tunel Publico Fijo Ngrok
echo [4/4] Conectando Tunel Publico Fijo (Ngrok)...
start "BAMOCOL - Tunel Fijo Ngrok" cmd /k "C:\bamocol-api\ngrok.exe http --domain=clip-hypnoses-hubcap.ngrok-free.dev 8000"

echo.
echo Todos los servicios estan activos.
echo Acceso externo desde cualquier red: https://clip-hypnoses-hubcap.ngrok-free.dev
timeout /t 5 >nul
exit