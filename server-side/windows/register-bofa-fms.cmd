@echo off
REM Register the BofA fund manager survey collector (run once).
REM Tuesdays and Wednesdays at 18:00, the box's local (New York) clock: BofA publishes on a
REM Tuesday near mid-month and MaceNews writes it up that morning; Wednesday catches a late
REM write-up. Both are before the VPS's 19:15 surveys publish. The task syncs to the Mac's
REM SMB share, so it needs the stored credential (cotdata docs/SYNCING.md, "Auth gotcha")
REM when set to run while logged off, like the retail social tasks.
set "W=C:\Users\matt\code\cotdata\scheduler\bofa-fms.cmd"

schtasks /Create /F /TN "bofa fms" /TR "\"%W%\"" /SC WEEKLY /D TUE,WED /ST 18:00
