@echo off
REM Nottra Quant - avvia la dashboard. Doppio clic su questo file.
REM Ricrea .venv SENZA trampoline uv se manca/non parte. Poi apre http://127.0.0.1:8787/
setlocal
cd /d "%~dp0"

REM Se il venv esistente non parte o non ha pip, lo rinominiamo e lo ricreiamo.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" --version >nul 2>&1
  if errorlevel 1 goto RICREA
  ".venv\Scripts\python.exe" -m pip --version >nul 2>&1
  if errorlevel 1 goto RICREA
) else (
  goto RICREA
)
goto INSTALLA

:RICREA
echo Ricreo .venv senza uv ^(trampoline rotti^)...
if exist ".venv" ren ".venv" ".venv-broken-%RANDOM%"
py -3.13 -m venv .venv || python -m venv .venv
if errorlevel 1 goto ERRORE

:INSTALLA
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto ERRORE
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
if errorlevel 1 goto ERRORE

echo.
echo Dashboard in avvio su http://127.0.0.1:8787/
start "" http://127.0.0.1:8787/
".venv\Scripts\python.exe" -m nottra_quant.cli dashboard --port 8787
goto FINE

:ERRORE
echo.
echo ERRORE: leggi il messaggio qui sopra.
pause

:FINE
endlocal
