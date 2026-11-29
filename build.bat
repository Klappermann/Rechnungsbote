@echo off
REM Baut rbote.exe (Rechnungsbote) auf diesem Windows-Rechner.
REM Ergebnis: dist\Rechnungsbote\rbote.exe und dist\Rechnungsbote-<Version>-windows.zip
REM Aufruf:   build.bat               (mit Tests)
REM           build.bat --ohne-tests  (schneller)
REM           build.bat --ohne-pause  (fuer Skripte, Fenster wartet am Ende nicht)
REM           build.bat --eigener-bootloader  (PyInstaller-Bootloader selbst uebersetzen; braucht
REM                                            Visual Studio Build Tools mit C++, so baut GitHub Actions)
setlocal
cd /d "%~dp0"

set TESTS=1
set WARTEN=1
set BOOTLOADER=0
:argumente
if "%~1"=="" goto los
if /i "%~1"=="--ohne-tests" set TESTS=0
if /i "%~1"=="--ohne-pause" set WARTEN=0
if /i "%~1"=="--eigener-bootloader" set BOOTLOADER=1
shift
goto argumente
:los

echo === Rechnungsbote: rbote.exe bauen ===

REM Eigene Bau-Umgebung, getrennt von der .venv, die start.bat benutzt
set "VPY=.venv-build\Scripts\python.exe"
if not exist "%VPY%" goto venv_neu
"%VPY%" -c "import sys" >nul 2>nul && goto venv_ok
echo Die Bau-Umgebung .venv-build funktioniert nicht mehr und wird neu angelegt.
rmdir /s /q .venv-build || goto fehler
:venv_neu
REM Python finden: Variable PYTHON, sonst python, sonst py -3 (siehe tools\python_finden.bat)
call tools\python_finden.bat || goto fehler
echo Richte Bau-Umgebung .venv-build ein mit: %PYTHON%
%PYTHON% -m venv .venv-build || goto fehler
if not exist "%VPY%" (echo .venv-build wurde nicht vollstaendig angelegt. & goto fehler)
:venv_ok

echo Installiere Pakete ...
"%VPY%" -m pip install --quiet --upgrade pip || goto fehler
"%VPY%" -m pip install --quiet -r requirements.txt pyinstaller pytest pip-licenses || goto fehler

REM Der fertig mitgelieferte Bootloader von PyInstaller steckt in vielen Programmen, auch in
REM Schadsoftware; manche Virenscanner schlagen deshalb heuristisch an. Ein selbst uebersetzter
REM Bootloader hat diese Kennung nicht.
if "%BOOTLOADER%"=="1" (
  echo Uebersetze den PyInstaller-Bootloader aus dem Quelltext ...
  set PYINSTALLER_COMPILE_BOOTLOADER=1
  "%VPY%" -m pip install --quiet --force-reinstall --no-deps --no-binary pyinstaller pyinstaller || goto fehler
)

echo Pruefe Lizenzen der Pakete ...
"%VPY%" tools\lizenzen.py pruefen || goto fehler

if "%TESTS%"=="1" (
  echo Starte Tests ...
  "%VPY%" -m pytest -q || goto fehler
)

echo Baue rbote.exe ...
"%VPY%" tools\version_info.py || goto fehler
"%VPY%" -m PyInstaller --noconfirm --clean --log-level WARN rbote.spec || goto fehler
copy /y tools\LIESMICH.txt dist\Rechnungsbote\LIESMICH.txt >nul || goto fehler
copy /y LICENSE dist\Rechnungsbote\LICENSE.txt >nul || goto fehler
copy /y LIZENZ.de.md dist\Rechnungsbote\LIZENZ.de.txt >nul || goto fehler
"%VPY%" tools\lizenzen.py drittlizenzen dist\Rechnungsbote\DRITTLIZENZEN.txt || goto fehler
"%VPY%" tools\lizenzen.py sbom dist\Rechnungsbote\rechnungsbote.cdx.json || goto fehler

echo Probelauf ...
dist\Rechnungsbote\rbote.exe --version || goto fehler

for /f "usebackq delims=" %%v in (`%VPY% -c "import zugferd2pain; print(zugferd2pain.__version__)"`) do set "VERSION=%%v"
set "ZIP=dist\Rechnungsbote-%VERSION%-windows.zip"
echo Packe %ZIP% ...
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\Rechnungsbote' -DestinationPath '%ZIP%'" || goto fehler
copy /y dist\Rechnungsbote\rechnungsbote.cdx.json dist\Rechnungsbote-%VERSION%-sbom.cdx.json >nul || goto fehler

echo.
echo Fertig.
echo   Programm: %CD%\dist\Rechnungsbote\rbote.exe
echo   ZIP:      %CD%\%ZIP%
echo   SBOM:     %CD%\dist\Rechnungsbote-%VERSION%-sbom.cdx.json
if "%WARTEN%"=="1" pause
exit /b 0

:fehler
echo.
echo FEHLER: Der Bau wurde abgebrochen (siehe Meldungen oben).
if "%WARTEN%"=="1" pause
exit /b 1
