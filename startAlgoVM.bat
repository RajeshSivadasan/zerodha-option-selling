@echo off
title OCI VM Local Dashboard

cd /d C:\Zerodha

start http://127.0.0.1:9000

py -m uvicorn startVM:app --host 127.0.0.1 --port 9000

pause