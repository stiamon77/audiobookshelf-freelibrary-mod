@echo off
rem For the publisher only, once: makes the key that signs releases.
rem The key is made on the server and saved only here, as publisher.key.
rem Put its whole text into GitHub: Settings - Secrets and variables - Actions - FL_SIGNING_KEY.
rem Keep a copy in a password manager: without it installed modules will not accept updates.
setlocal
cd /d "%~dp0"
set "LOG=make-key.log"
if exist publisher.key (
  echo publisher.key already exists, nothing was changed.
  pause
  exit /b 1
)
rem Address of the server, e.g. root@192.168.1.10. SSH must log in with a key.
set "SERVER=%~1"
if "%SERVER%"=="" set /p "SERVER=Server (user@address): "
set "SSH=ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"
set "SCP=scp -q -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"

%SSH% %SERVER% "openssl genpkey -algorithm ed25519" > publisher.key 2> "%LOG%"
if errorlevel 1 (
  del publisher.key
  goto fail
)
echo Saved: %CD%\publisher.key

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
