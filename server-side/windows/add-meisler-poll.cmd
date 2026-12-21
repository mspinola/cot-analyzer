@echo off
:: Type in Saturday's Helene Meisler poll on the Windows producer, the way AAII's and NAAIM's
:: provisional weeks are typed in. Run it by hand (double-click, or from a prompt) once the
:: poll on x.com/Chartfest1 says "Final results", usually Sunday:
::
::   add-meisler-poll.cmd                          asks for Up, votes and the link
::   add-meisler-poll.cmd 65.8 1660 https://x.com/Chartfest1/status/...   no questions
::
:: It appends the row to %MARKETDATA_STORE%\social\meisler_poll\polls.csv
:: (scripts\add_meisler_poll.py checks it and refuses a bad row), then mirrors the store to
:: the Mac and pushes it to the VPS, where the nightly surveys publish draws the card. Fill
:: the four REPLACE_WITH markers, as in cotdata's docs\examples\windows scripts, and keep it
:: beside sync-store.cmd and push-to-server.cmd in the scheduler folder.
setlocal
set "MARKETDATA_STORE=REPLACE_WITH_MARKETDATA_STORE_PATH"
set "PY=REPLACE_WITH_PYTHON_EXE"
set "REPO=REPLACE_WITH_CODE_ROOT\cot-analyzer"
set "SCHED=REPLACE_WITH_SCHEDULER_DIR"

set "UP=%~1"
set "VOTES=%~2"
set "URL=%~3"
if "%UP%"=="" set /p "UP=Up share, percent (e.g. 65.8): "
if "%VOTES%"=="" set /p "VOTES=Votes (e.g. 1660): "
if "%URL%"=="" set /p "URL=Link to the poll post: "

"%PY%" "%REPO%\scripts\add_meisler_poll.py" "%UP%" "%VOTES%" "%URL%" --store "%MARKETDATA_STORE%"
if not "%ERRORLEVEL%"=="0" (
    echo Nothing was added. Fix the numbers and run it again.
    if "%~1"=="" pause
    exit /b 1
)

set "RC=0"
call "%SCHED%\sync-store.cmd"
if not "%ERRORLEVEL%"=="0" (
    echo meisler poll: sync to the Mac failed
    set "RC=1"
)
call "%SCHED%\push-to-server.cmd"
if not "%ERRORLEVEL%"=="0" (
    echo meisler poll: push to the VPS failed
    set "RC=1"
)
if "%~1"=="" pause
exit /b %RC%
