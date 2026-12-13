@echo off
cd /d "%~dp0"
title JobMatch AI - Job Recommendation Chatbot
echo Starting JobMatch AI server...
echo Keep this window open while using the chatbot on your PC or phone.
echo.
python -u app.py --host 0.0.0.0 --port 8000
pause
