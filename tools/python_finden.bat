@echo off
REM Hilfsskript fuer start.bat und build.bat (wird mit "call" aufgerufen).
REM Setzt die Variable PYTHON auf einen funktionierenden Aufruf von Python 3.10 oder neuer.
REM Reihenfolge: vorhandene Variable PYTHON, dann "python", dann "py -3" (Python-Launcher), dann "python3".
REM Rueckgabe: errorlevel 0 = gefunden, 1 = kein passendes Python.

if not defined PYTHON goto suchen
%PYTHON% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 exit /b 0
echo Die Umgebungsvariable PYTHON=%PYTHON% zeigt auf kein Python 3.10 oder neuer.
exit /b 1

:suchen
for %%K in (python "py -3" python3) do (
  %%~K -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
  if not errorlevel 1 (
    set "PYTHON=%%~K"
    exit /b 0
  )
)
echo Es wurde kein Python 3.10 oder neuer gefunden (gesucht: python, py -3, python3).
echo Bitte Python von https://www.python.org installieren und dabei "Add python.exe to PATH" ankreuzen.
echo Danach ein NEUES Fenster oeffnen und es erneut versuchen.
exit /b 1
