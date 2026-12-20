@echo off
:: Register the daily consensus media task (run once, from an elevated prompt).
:: Times are the box's local clock and assume New York time. 02:30 is after the day's
:: shows are all posted and well before the Mac's Sunday 08:00 and Wednesday 21:00 jobs;
:: a second pass at 19:30 picks up the day's Halftime and Squawk before Wednesday's job.
:: The task syncs to the Mac's SMB share, so it needs the stored credential (cotdata
:: docs/SYNCING.md, "Auth gotcha") when set to run while logged off.
set "W=REPLACE_WITH_SCHEDULER_DIR\consensus-media.cmd"

schtasks /Create /F /TN "consensus media night"   /TR "\"%W%\"" /SC DAILY /ST 02:30
schtasks /Create /F /TN "consensus media evening" /TR "\"%W%\"" /SC DAILY /ST 19:30
