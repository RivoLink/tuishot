@echo off
rem Run tuishot-docker with Git Bash, from cmd or PowerShell. Same arguments.
rem The "bash" of the PATH is not used: it is often the WSL one.
setlocal

set "bash=%ProgramFiles%\Git\bin\bash.exe"
if not exist "%bash%" set "bash=%LocalAppData%\Programs\Git\bin\bash.exe"
if not exist "%bash%" (
  echo error: Git for Windows not found, install it from https://git-scm.com >&2
  exit /b 2
)

rem Git Bash wants "/" in paths. Its exit status becomes the one of this file.
set "script=%~dp0tuishot-docker"
"%bash%" "%script:\=/%" %*
