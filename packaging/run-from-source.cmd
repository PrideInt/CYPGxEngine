@echo off
REM Run CYPGxEngine from source, for reviewing the UI.
REM
REM The client probes 127.0.0.1:8000 and falls back to StubPgxEngine when
REM nothing answers. The stub's fixture has no clopidogrel and sets every
REM population to "general", so a screenshot taken against it shows
REM nothing about a real report. This starts the engine first for that
REM reason, and leaves its window open so a failure is visible.

setlocal
cd /d "%~dp0.."

if not exist "data\cypgx.db" (
  echo No knowledge base at data\cypgx.db. Build it first:
  echo   python -m pgx.query.cpic --genes CYP2C19 CYP2D6 CYP2B6 --out data\cypgx.db
  exit /b 1
)

echo Starting the engine on 127.0.0.1:8000 ...
start "CYPGx engine" cmd /k python -m pgx.service --host 127.0.0.1 --port 8000 --db data\cypgx.db

echo Waiting for it to answer ...
timeout /t 4 /nobreak >nul

echo Launching the client from source ...
call mvn -f client\pom.xml javafx:run

endlocal
