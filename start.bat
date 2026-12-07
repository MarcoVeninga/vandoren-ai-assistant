@echo off
set "PATH=%LOCALAPPDATA%\Programs\Python\Python312;%LOCALAPPDATA%\Programs\Python\Python312\Scripts;C:\Program Files\nodejs;%PATH%"

echo Starten van Python FastAPI + Strawberry Back-end (poort 8000)...
start "FastAPI Strawberry Backend" cmd /k "cd /d "%~dp0backend" && python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload"

echo Starten van TypeScript React Frontend (poort 5173)...
start "React TS Frontend" cmd /k "cd /d "%~dp0frontend" && npm.cmd run dev"

echo Beide servers worden gestart!
echo - Frontend:   http://localhost:5173
echo - Strawberry: http://localhost:8000/graphql
