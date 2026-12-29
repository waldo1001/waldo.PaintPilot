@echo off
rem Double-click to start PaintPilot on Windows. Close this window to stop it.
setlocal
title PaintPilot
if not defined PAINTPILOT_PACKAGE set "PAINTPILOT_PACKAGE=https://github.com/waldo1001/waldo.PaintPilot/releases/download/v0.1.1/paintpilot-0.1.1-py3-none-any.whl"
rem The installer of uv puts it here; a window that was open already does not know that yet.
set "PATH=%PATH%;%USERPROFILE%\.local\bin"

where uvx >nul 2>nul
if not errorlevel 1 goto start
echo PaintPilot needs uv, a small free program that brings Python along.
echo It comes from https://astral.sh/uv and is installed for you only, without administrator rights.
echo.
choice /c YN /m "Install uv now"
if errorlevel 2 goto refused
if not errorlevel 1 goto refused
rem Started from PowerShell 7, the older one that is called here would look for its modules in the wrong place.
set "PSModulePath="
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
where uvx >nul 2>nul
if not errorlevel 1 goto start
echo.
echo uv could not be installed. See https://docs.astral.sh/uv/getting-started/installation/
pause
exit /b 1

:refused
echo Nothing was installed. PaintPilot cannot start without uv.
pause
exit /b 1

:start
echo Starting PaintPilot. The first time it downloads about 100 MB, which can take a few minutes.
echo Your browser opens by itself. Keep this window open while you paint, and close it to stop.
echo.
if "%~1"=="" goto app
call uvx --from "%PAINTPILOT_PACKAGE%" paintpilot %*
goto done
:app
call uvx --from "%PAINTPILOT_PACKAGE%" paintpilot app
:done
set "CODE=%errorlevel%"
if not "%CODE%"=="0" (
  echo.
  echo PaintPilot stopped. If you see an error above, please report it with that text:
  echo https://github.com/waldo1001/waldo.PaintPilot/issues
  pause
)
exit /b %CODE%
