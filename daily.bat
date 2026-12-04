@echo off
rem 매일 작업: 백업, 결과 갱신, 오늘 경기 예측
cd /d "%~dp0backend"
..\.venv\Scripts\python scripts\daily.py %*
pause
