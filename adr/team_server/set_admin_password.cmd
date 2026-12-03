@echo off
rem Set your own password for the ADR team server administrator (dfe_admin). Run on WS02 as Windows user datht1.
rem The password is typed here only; it is not shown and not logged.
"C:\venvs\adrmcp\Scripts\python.exe" "%~dp0team_server_setup.py" set-password dfe_admin
pause
