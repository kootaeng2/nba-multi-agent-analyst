@echo off
rem 백엔드(8000)와 프런트엔드(5173)를 각각 새 창에서 실행하고, 백엔드가 응답하면 브라우저를 연다
cd /d "%~dp0"
start "backend" cmd /k "cd backend && ..\.venv\Scripts\python -m uvicorn app.api.main:app --reload"
start "frontend" cmd /k "cd frontend && npm run dev"
:wait
timeout /t 1 >nul
curl -s -o nul http://127.0.0.1:8000/api/health || goto wait
start http://localhost:5173
