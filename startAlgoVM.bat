@echo off
title OCI VM Local Dashboard

cd /d C:\Zerodha

start "OCI VM Controller" cmd /k py startVM.py

timeout /t 3 /nobreak >nul

start "" http://localhost:9000

exit
