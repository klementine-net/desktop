@echo off
rem Starts Klementine on Windows: double-click it, or run it with what you would give `klementine`.
rem She needs the Python, the window toolkit, the bash and the git of MSYS2. What is missing it gets, if you say yes.
setlocal
chcp 65001 >nul
set "PARTS=mingw-w64-ucrt-x86_64-gtk3 mingw-w64-ucrt-x86_64-python-gobject mingw-w64-ucrt-x86_64-python-cairo mingw-w64-ucrt-x86_64-sox git"

call :find
if defined ROOT goto parts
echo She needs MSYS2 (https://www.msys2.org). It is free, and winget, which is part of Windows, can install it.
call :ask "Install MSYS2 with winget?"
if errorlevel 2 goto failed
winget install --id MSYS2.MSYS2 --exact --source winget
call :find
if defined ROOT goto parts
echo Once more, with winget's catalogue fetched first: on a new Windows it can be missing.
winget source update --name winget
winget install --id MSYS2.MSYS2 --exact --source winget
call :find
if defined ROOT goto parts
echo MSYS2 is still not there. Get it at https://www.msys2.org and start this again.
goto failed

:parts
set "PYTHON=%ROOT%\ucrt64\bin\python.exe"
if exist "%PYTHON%" if exist "%ROOT%\usr\bin\git.exe" "%PYTHON%" -c "import cairo, gi; gi.require_version('Gtk', '3.0')" 2>nul && goto start
echo She needs a few parts of MSYS2: Python, GTK, SoX and git.
call :ask "Install them?"
if errorlevel 2 goto failed
"%ROOT%\usr\bin\bash.exe" -lc "pacman -Sy --needed --noconfirm %PARTS%"
if errorlevel 1 goto failed

:start
"%PYTHON%" "%~dp0klementine" %*
if not errorlevel 1 exit /b 0

:failed
if "%~1"=="" if not defined KLEMENTINE_GET_PARTS pause
exit /b 1

:find
set "ROOT="
for %%R in ("%MSYS2_ROOT%" "%SystemDrive%\msys64" "%LocalAppData%\msys64" "%UserProfile%\msys64") do (
  if not defined ROOT if not "%%~R"=="" if exist "%%~R\usr\bin\bash.exe" set "ROOT=%%~R"
)
exit /b 0

:ask
if defined KLEMENTINE_GET_PARTS exit /b 1
choice /c yn /m %1
exit /b %errorlevel%
