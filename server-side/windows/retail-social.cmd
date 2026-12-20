@echo off
:: Retail social collector on the Windows producer (docs/retail-social.md).
::
::   retail-social.cmd stocktwits   hourly: one StockTwits pass into the working DB
::   retail-social.cmd ape          nightly: ApeWisdom pass, then export the tables to the
::                                  store and mirror the store to the Mac
::   retail-social.cmd summary      Sunday 07:00 ET: the week's summary into the store,
::                                  export, mirror to the Mac before the 09:00 weekly job
::   retail-social.cmd export       Wednesday 20:30 ET: export and mirror only, so the
::                                  21:00 midweek check on the Mac summarizes the week so
::                                  far from tables that include Wednesday's StockTwits
::
:: The working DB lives under the store's _raw\, which no sync carries. What the Mac and
:: the backup need is written to %MARKETDATA_STORE%\social\retail_social\ as whole CSV
:: tables plus weekly\<week>.json, and reaches the Mac through the same sync-store.cmd the
:: producer's other tasks call. Fill the three REPLACE_WITH markers, as in cotdata's
:: docs\examples\windows scripts.
setlocal
set "MARKETDATA_STORE=REPLACE_WITH_MARKETDATA_STORE_PATH"
set "PY=REPLACE_WITH_PYTHON_EXE"
set "REPO=REPLACE_WITH_CODE_ROOT\cot-analyzer"
set "SCHED=REPLACE_WITH_SCHEDULER_DIR"

set "RETAIL_SOCIAL_DB=%MARKETDATA_STORE%\_raw\retail_social\retail_social.sqlite"
set "OUT=%MARKETDATA_STORE%\social\retail_social"
set "CLI=%REPO%\scripts\retail_social.py"
set "LOG=%MARKETDATA_STORE%\_raw\retail_social\retail_social.log"
if not exist "%MARKETDATA_STORE%\_raw\retail_social" mkdir "%MARKETDATA_STORE%\_raw\retail_social"

if /I "%~1"=="stocktwits" goto stocktwits
if /I "%~1"=="ape" goto ape
if /I "%~1"=="summary" goto summary
set "RC=0"
if /I "%~1"=="export" goto export
echo usage: retail-social.cmd stocktwits^|ape^|summary^|export
exit /b 2

:stocktwits
"%PY%" "%CLI%" collect --only stocktwits >> "%LOG%" 2>&1
exit /b %ERRORLEVEL%

:ape
"%PY%" "%CLI%" collect --only ape >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
goto export

:summary
"%PY%" "%CLI%" summarize --out "%OUT%\weekly" >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
goto export

:export
"%PY%" "%CLI%" export --out "%OUT%" >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" set "RC=1"
call "%SCHED%\sync-store.cmd" >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" (
    echo retail_social: sync to the Mac failed >> "%LOG%"
    if "%RC%"=="0" set "RC=1"
)
exit /b %RC%
