@echo off
rem 백엔드(8000)와 프런트엔드(5173)를 각각 새 창에서 실행하고 브라우저를 연다
cd /d "%~dp0"
start "backend" cmd /k "cd backend && ..\.venv\Scripts\python -m uvicorn app.api.main:app --reload"
start "frontend" cmd /k "cd frontend && npm run dev"
timeout /t 4 >nul
start http://localhost:5173
