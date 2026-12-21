@echo off
REM meisler-week.cmd -- add Saturday's Helene Meisler poll row and put it on the site.
REM
REM   meisler-week 65.8 1660 https://x.com/Chartfest1/status/2134257487020798247
REM   meisler-week 65.8 1660 https://x.com/Chartfest1/status/2134257487020798247 2026-12-19
REM
REM The first number is the Up share and the second the vote count, exactly as the poll
REM prints them once it says "Final results" (x.com/Chartfest1, "Saturday Poll. The next
REM 100 points for the S and P?"); Down is 100 minus Up. The third is the poll post's link;
REM put it in quotes if it carries a ?s=... tail, or cmd splits it at the ampersand. The
REM optional fourth is the poll's Saturday; without it, the script takes the latest
REM Saturday on or before today, so a Sunday or Monday entry needs none.
REM
REM Run by hand, not by Task Scheduler: X does not serve the poll to an automated
REM client, so a person reads the numbers. Added 2026-12-21, modelled on aaii-week.cmd.
REM
REM Steps, each stopping the next only where it must:
REM   1. cot-analyzer's scripts\add_meisler_poll.py: appends the row to
REM      social\meisler_poll\polls.csv in the store (seeding it with the history on the
REM      first run). Refuses a date that is not a Saturday, shares that do not add to
REM      100, a link that is not a @Chartfest1 post or is already another week's, and a
REM      Saturday already in the file with other numbers. A refusal writes nothing, so
REM      nothing below runs.
REM   2. sync-store.cmd then push-to-server.cmd, as run-equities.cmd calls them:
REM      both run whatever the other returns, the worst code is kept.
REM   3. The VPS publish of sentiment.bluemagicai.com, so the page has the poll now
REM      rather than at the 19:15 cron. Under the cron's own flock: if a publish is
REM      already running, this one skips and that one carries the week. Skipped
REM      when the push failed, since the VPS would publish the old store.
REM
REM Exit codes are captured on the line after each command, never with
REM `|| exit /b %%ERRORLEVEL%%`, which cmd expands before the command runs.
setlocal
set "MARKETDATA_STORE=C:\Users\matt\code\marketdata_store"
set "PY=C:\Users\matt\code\marketdata\.venv\Scripts\python.exe"
set "ADD=C:\Users\matt\code\cot-analyzer\scripts\add_meisler_poll.py"
set "SSH_EXE=C:\ProgramData\chocolatey\lib\rsync\tools\bin\ssh.exe"
set "KEY=/cygdrive/c/Users/matt/.ssh/cotdata_push"
set "KNOWN=/cygdrive/c/Users/matt/.ssh/known_hosts"
set "PUBLISH=cd /root/trading_workspace/cot-analyzer && /usr/bin/flock -n /tmp/publish_surveys.lock ./scripts/publish_surveys.sh"

if "%~3"=="" (
  echo usage: meisler-week UP VOTES LINK [YYYY-MM-DD]
  echo   as the poll prints them, e.g. meisler-week 65.8 1660 https://x.com/Chartfest1/status/2134257487020798247
  exit /b 2
)

if "%~4"=="" (
  "%PY%" "%ADD%" %1 %2 %3 --store "%MARKETDATA_STORE%"
) else (
  "%PY%" "%ADD%" %1 %2 %3 --date %4 --store "%MARKETDATA_STORE%"
)
set "ADD_RC=%ERRORLEVEL%"
if not "%ADD_RC%"=="0" (
  echo meisler-week: not added ^(code %ADD_RC%^) -- nothing synced or published
  exit /b %ADD_RC%
)

call "C:\Users\matt\code\cotdata\scheduler\sync-store.cmd"
set "SYNC_RC=%ERRORLEVEL%"
call "C:\Users\matt\code\cotdata\scheduler\push-to-server.cmd"
set "PUSH_RC=%ERRORLEVEL%"
if "%SYNC_RC%"=="" set "SYNC_RC=1"
if "%PUSH_RC%"=="" set "PUSH_RC=1"

if not "%PUSH_RC%"=="0" (
  echo meisler-week: VPS push failed ^(code %PUSH_RC%^) -- not publishing; the 19:15 cron will once a push lands
  exit /b %PUSH_RC%
)

"%SSH_EXE%" -i %KEY% -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=%KNOWN% root@bluemagicai.com "%PUBLISH%"
set "PUB_RC=%ERRORLEVEL%"
if "%PUB_RC%"=="" set "PUB_RC=1"
if not "%PUB_RC%"=="0" (
  echo meisler-week: publish returned %PUB_RC% -- the 19:15 cron will try again
  exit /b %PUB_RC%
)
echo meisler-week: done. sentiment.bluemagicai.com updates once GitHub Pages rebuilds ^(a minute or two^).
exit /b %SYNC_RC%
