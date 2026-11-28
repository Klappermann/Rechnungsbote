@echo off
REM Startet den Rechnungsbote mit Python (ohne rbote.exe).
REM Laeuft immer in der Windows-Eingabeaufforderung (cmd), auch wenn man es aus PowerShell
REM mit .\start.bat oder per Doppelklick startet.
REM Beim ersten Start wird die Python-Umgebung .venv eingerichtet; eine defekte .venv wird neu angelegt.
REM Weitere Parameter werden durchgereicht, z. B.:  start.bat web --port 8766
REM Hinweis: start.bat benutzt die .venv intern und aktiviert sie NICHT im aufrufenden Fenster.
REM Zum Arbeiten auf der Kommandozeile die .venv selbst aktivieren:
REM   PowerShell:  .venv\Scripts\Activate.ps1        cmd:  .venv\Scripts\activate.bat
setlocal
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"

if not exist "%VPY%" goto venv_neu
"%VPY%" -c "import sys" >nul 2>nul && goto venv_ok
echo Die vorhandene Python-Umgebung .venv funktioniert nicht (z. B. weil Python neu installiert wurde).
echo Sie wird jetzt neu angelegt.
rmdir /s /q .venv || goto fehler

:venv_neu
call tools\python_finden.bat || goto fehler
echo Richte Python-Umgebung .venv ein mit: %PYTHON%
%PYTHON% -m venv .venv || goto fehler
if not exist "%VPY%" (echo .venv wurde nicht vollstaendig angelegt. & goto fehler)
"%VPY%" -m pip install --quiet --upgrade pip

:venv_ok
REM Bei jedem Start fehlende/neue Pakete nachinstallieren (schnell, wenn alles da ist).
REM "-e ." installiert zusaetzlich den Befehl rbote in die .venv.
REM Die Ausgabe von pip landet in .venv\pip.log und wird nur bei einem Fehler angezeigt.
echo Pruefe Pakete ...
"%VPY%" -m pip install --disable-pip-version-check -r requirements.txt -e . > .venv\pip.log 2>&1
if errorlevel 1 (
  type .venv\pip.log
  echo Warnung: Pakete konnten nicht aktualisiert werden ^(offline?^). Es wird trotzdem gestartet.
)

if "%~1"=="" (
  "%VPY%" -m zugferd2pain web
) else (
  "%VPY%" -m zugferd2pain %*
)
pause
exit /b 0

:fehler
echo.
echo FEHLER: Start abgebrochen (siehe Meldungen oben).
pause
exit /b 1
