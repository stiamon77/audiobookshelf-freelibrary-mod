@echo off
rem Installs the Free Library module on an Audiobookshelf server over SSH.
rem   1. If there is a folder "release" next to this file, its files are copied to the server.
rem      Otherwise the server downloads the latest release from GitHub.
rem   2. install.sh runs there. If something goes wrong it puts everything back.
rem   3. The result is shown here and stays in install.log.
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "LOG=install.log"
set "REPO=stiamon77/audiobookshelf-freelibrary-mod"
rem Address of the server, e.g. root@192.168.1.10. Best with an SSH key; without it the password is asked several times.
set "SERVER=%~1"
if "%SERVER%"=="" set /p "SERVER=Server (user@address): "
set "SSH=ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"
set "SCP=scp -q -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"

echo Checking the connection to %SERVER% ...
%SSH% %SERVER% true > "%LOG%" 2>&1
if not errorlevel 1 goto connected
type "%LOG%"
echo.
echo The key did not work, trying with the password of the server.
set "SSH=ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"
set "SCP=scp -q -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"

:connected
%SSH% %SERVER% "dpkg-query -W audiobookshelf && rm -rf /root/abs-free-library-install && mkdir -p /root/abs-free-library-install/release" > "%LOG%" 2>&1
if errorlevel 1 goto fail

if not exist "release\install.sh" goto github
echo Copying files ...
%SCP% -r release %SERVER%:/root/abs-free-library-install/ >> "%LOG%" 2>&1
if errorlevel 1 goto fail
goto run

:github
echo The server downloads the latest release ...
%SSH% %SERVER% "curl -fsSL -o /root/abs-free-library-install/release/install.sh https://github.com/%REPO%/releases/latest/download/install.sh" >> "%LOG%" 2>&1
if errorlevel 1 goto fail

:run
echo Installing, Audiobookshelf will restart. It takes a minute or two ...
%SSH% %SERVER% "bash /root/abs-free-library-install/release/install.sh && rm -r /root/abs-free-library-install && abs-free-library status" >> "%LOG%" 2>&1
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
