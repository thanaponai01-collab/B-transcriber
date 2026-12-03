@echo off
rem Builds CutDeckTransmit.prm and the offline harness with MSVC Build Tools 2022.
rem Usage: build.bat <Premiere C++ SDK folder>   (the folder holding Examples\Headers)
setlocal
if "%~1"=="" (echo usage: build.bat ^<Premiere C++ SDK folder^> & exit /b 2)
set SDK=%~1\Examples\Headers
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%~dp0"
if not exist build mkdir build
cl /nologo /O2 /W4 /EHs-c- /MT /LD /DPRWIN_ENV /I"%SDK%" CutDeckTransmit.cpp /Fobuild\ /Fe:build\CutDeckTransmit.prm /link /DLL || exit /b 1
cl /nologo /O2 /W4 /EHs-c- /MT /DPRWIN_ENV /I"%SDK%" harness.cpp /Fobuild\ /Fe:build\harness.exe || exit /b 1
