@echo off
rem Trust the DFE-TECH Simulation Hub (https://ws02:8443) on this PC, for the current Windows user.
rem Windows asks once "Do you want to install this certificate?" - answer Yes. No admin rights needed.
certutil -user -addstore Root "%~dp0dfe_tech_root_ca.crt"
if errorlevel 1 (echo Not installed. & pause & exit /b 1)
echo.
echo Done. Close all Chrome/Edge windows and open https://ws02:8443 again.
pause
