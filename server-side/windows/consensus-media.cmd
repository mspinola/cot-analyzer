@echo off
:: Daily media collector for the consensus snapshot, on the Windows producer
:: (docs/consensus-publishing.md, "The daily media collector").
::
::   consensus-media.cmd          one pass: up to 6 new podcast episodes to text, up to 20
::                                YouTube captions, then mirror the store to the Mac
::
:: Text lands in %MARKETDATA_STORE%\social\consensus_media\ (audio\, captions\,
:: index.tsv), which the store's own sync carries to the Mac; the Sunday and Wednesday
:: jobs there read it and only transcribe what is missing. The speech model is downloaded
:: on the first run (about 1.6 GB for "turbo") into the user's Hugging Face cache.
:: Fill the four REPLACE_WITH markers, as in retail-social.cmd.
setlocal
set "MARKETDATA_STORE=REPLACE_WITH_MARKETDATA_STORE_PATH"
set "PY=REPLACE_WITH_PYTHON_EXE"
set "REPO=REPLACE_WITH_CODE_ROOT\cot-analyzer"
set "SCHED=REPLACE_WITH_SCHEDULER_DIR"

:: "turbo" is the accurate one; "small.en" is about twice as fast and a little rougher.
set "CONSENSUS_FASTER_WHISPER_MODEL=turbo"

set "LOGDIR=%MARKETDATA_STORE%\_raw\consensus_media"
set "LOG=%LOGDIR%\consensus_media.log"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

"%PY%" "%REPO%\scripts\consensus_media.py" collect %* >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
call "%SCHED%\sync-store.cmd" >> "%LOG%" 2>&1
if not "%ERRORLEVEL%"=="0" (
    echo consensus_media: sync to the Mac failed >> "%LOG%"
    if "%RC%"=="0" set "RC=1"
)
exit /b %RC%
