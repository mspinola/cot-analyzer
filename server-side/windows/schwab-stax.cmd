@echo off
REM schwab-stax.cmd -- read Schwab's newest STAX release into the marketdata store.
REM
REM Run by Task Scheduler ("schwab stax", Mondays and Tuesdays 18:00; see
REM register-schwab-stax.cmd). Schwab posts the release on a Monday early in the month,
REM so most runs find nothing new and write nothing; a run is one request a year read.
REM Added 2026-12-21.
REM
REM Steps:
REM   1. cot-analyzer's scripts\collect_schwab_stax.py: reads this year's and last year's
REM      releases from the JSON feed behind pressroom.aboutschwab.com and updates
REM      social\schwab_stax\stax.csv in the store (seeding it with the history on the
REM      first run). A release it cannot parse writes nothing and returns 1.
REM   2. sync-store.cmd then push-to-server.cmd, so the Mac and the VPS have it; the
REM      VPS's 19:15 surveys publish puts it on sentiment.bluemagicai.com.
REM
REM Exit codes are captured on the line after each command, never with
REM `|| exit /b %%ERRORLEVEL%%`, which cmd expands before the command runs.
setlocal
set "MARKETDATA_STORE=C:\Users\matt\code\marketdata_store"
set "PY=C:\Users\matt\code\marketdata\.venv\Scripts\python.exe"
set "COLLECT=C:\Users\matt\code\cot-analyzer\scripts\collect_schwab_stax.py"
set "SCHED=C:\Users\matt\code\cotdata\scheduler"

set "LOGDIR=%MARKETDATA_STORE%\_raw\schwab_stax"
set "LOG=%LOGDIR%\schwab_stax.log"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

echo [%DATE% %TIME%] schwab-stax >> "%LOG%"
"%PY%" "%COLLECT%" --store "%MARKETDATA_STORE%" %* >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo schwab-stax: not collected ^(code %RC%^) -- nothing synced >> "%LOG%"
  exit /b %RC%
)

call "%SCHED%\sync-store.cmd" >> "%LOG%" 2>&1
set "SYNC_RC=%ERRORLEVEL%"
call "%SCHED%\push-to-server.cmd" >> "%LOG%" 2>&1
set "PUSH_RC=%ERRORLEVEL%"
if "%SYNC_RC%"=="" set "SYNC_RC=1"
if "%PUSH_RC%"=="" set "PUSH_RC=1"
if not "%PUSH_RC%"=="0" (
  echo schwab-stax: VPS push failed ^(code %PUSH_RC%^) >> "%LOG%"
  exit /b %PUSH_RC%
)
exit /b %SYNC_RC%
