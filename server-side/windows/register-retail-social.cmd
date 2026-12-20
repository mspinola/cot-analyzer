@echo off
:: Register the four retail social tasks (run once, from an elevated prompt).
:: Times are the box's local clock: set them in ET, or shift them if the box is not on
:: New York time. Run whether the user is logged on or not is fine for the two pulls;
:: the three tasks that sync need the SMB credential stored with cmdkey (cotdata
:: docs/SYNCING.md, "Auth gotcha"), or set them to run only when logged on.
set "W=REPLACE_WITH_SCHEDULER_DIR\retail-social.cmd"

schtasks /Create /F /TN "retail social stocktwits" /TR "\"%W%\" stocktwits" /SC HOURLY /ST 00:05
schtasks /Create /F /TN "retail social ape"        /TR "\"%W%\" ape"        /SC DAILY  /ST 23:50
schtasks /Create /F /TN "retail social summary"    /TR "\"%W%\" summary"    /SC WEEKLY /D SUN /ST 07:00
schtasks /Create /F /TN "retail social midweek"    /TR "\"%W%\" export"     /SC WEEKLY /D WED /ST 20:30
