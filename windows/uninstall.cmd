@echo off
rem Removes the Free Library module. Audiobookshelf, the library and the books stay.
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "LOG=uninstall.log"
rem Address of the server, e.g. root@192.168.1.10. SSH must log in with a key.
set "SERVER=%~1"
if "%SERVER%"=="" set /p "SERVER=Server (user@address): "
set "SSH=ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"
set "SCP=scp -q -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"

echo Removing from %SERVER%, Audiobookshelf will restart ...
%SSH% %SERVER% "abs-free-library uninstall && systemctl is-active audiobookshelf" > "%LOG%" 2>&1
if errorlevel 1 goto fail
type "%LOG%"

echo.
echo DONE
pause
exit /b 0

:fail
type "%LOG%"
echo.
echo FAILED - see %LOG%
pause
exit /b 1
