@echo off
REM bofa-fms.cmd -- read the newest BofA Global Fund Manager Survey write-up into the
REM marketdata store.
REM
REM Run by Task Scheduler ("bofa fms", Tuesdays and Wednesdays 18:00; see
REM register-bofa-fms.cmd). BofA publishes the survey on a Tuesday near the middle of the
REM month (now and then a Monday or Wednesday) and MaceNews writes it up the same day, so
REM most runs find nothing new and write nothing; a run is one request to MaceNews.
REM Added 2026-12-21.
REM
REM Steps:
REM   1. cot-analyzer's scripts\collect_bofa_fms.py: reads the last 70 days of MaceNews's
REM      survey write-ups (its WordPress API) and updates social\bofa_fms\fms.csv in the
REM      store (seeding it with the history on the first run). An article it cannot read
REM      cash and equities from writes nothing and returns 1.
REM   2. sync-store.cmd then push-to-server.cmd, so the Mac and the VPS have it; the
REM      VPS's 19:15 surveys publish puts it on sentiment.bluemagicai.com.
REM
REM Exit codes are captured on the line after each command, never with
REM `|| exit /b %%ERRORLEVEL%%`, which cmd expands before the command runs.
setlocal
set "MARKETDATA_STORE=C:\Users\matt\code\marketdata_store"
set "PY=C:\Users\matt\code\marketdata\.venv\Scripts\python.exe"
set "COLLECT=C:\Users\matt\code\cot-analyzer\scripts\collect_bofa_fms.py"
set "SCHED=C:\Users\matt\code\cotdata\scheduler"

set "LOGDIR=%MARKETDATA_STORE%\_raw\bofa_fms"
set "LOG=%LOGDIR%\bofa_fms.log"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

echo [%DATE% %TIME%] bofa-fms >> "%LOG%"
"%PY%" "%COLLECT%" --store "%MARKETDATA_STORE%" %* >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo bofa-fms: not collected ^(code %RC%^) -- nothing synced >> "%LOG%"
  exit /b %RC%
)

call "%SCHED%\sync-store.cmd" >> "%LOG%" 2>&1
set "SYNC_RC=%ERRORLEVEL%"
call "%SCHED%\push-to-server.cmd" >> "%LOG%" 2>&1
set "PUSH_RC=%ERRORLEVEL%"
if "%SYNC_RC%"=="" set "SYNC_RC=1"
if "%PUSH_RC%"=="" set "PUSH_RC=1"
if not "%PUSH_RC%"=="0" (
  echo bofa-fms: VPS push failed ^(code %PUSH_RC%^) >> "%LOG%"
  exit /b %PUSH_RC%
)
exit /b %SYNC_RC%
