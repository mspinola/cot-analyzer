@echo off
REM Register the Schwab STAX collector (run once, from an elevated prompt).
REM Mondays and Tuesdays at 18:00, the box's local (New York) clock: the release comes
REM out on a Monday morning early in the month, and Tuesday catches a holiday Monday.
REM Both are before the VPS's 19:15 surveys publish. The task syncs to the Mac's SMB
REM share, so it needs the stored credential (cotdata docs/SYNCING.md, "Auth gotcha")
REM when set to run while logged off, like the retail social tasks.
set "W=C:\Users\matt\code\cotdata\scheduler\schwab-stax.cmd"

schtasks /Create /F /TN "schwab stax" /TR "\"%W%\"" /SC WEEKLY /D MON,TUE /ST 18:00
