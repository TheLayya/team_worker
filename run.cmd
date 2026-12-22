@echo off
setlocal
if /i "%~1"=="project" goto project
if /i "%~1"=="signoff" goto signoff
if /i "%~1"=="ui-gate" goto ui-gate
cd /d "%~dp0"
if /i "%~1"=="test" goto test
if /i "%~1"=="check" goto test
if /i "%~1"=="dispatch" goto dispatch
if /i "%~1"=="status" goto status
if /i "%~1"=="vitest" goto vitest
if /i "%~1"=="audit" goto audit
if /i "%~1"=="help" goto help
if "%~1"=="" goto help
echo unknown target: %1>&2
echo available: test check project signoff dispatch status vitest audit help>&2
exit /b 2
:test
python -X utf8 -B -m pytest -p no:cacheprovider tests -q
exit /b %ERRORLEVEL%
:project
if "%~2"=="" (python -I -S -X utf8 -B "%~dp0scripts\status.py" --project=.) else (python -I -S -X utf8 -B "%~dp0scripts\status.py" --project="%~2")
exit /b %ERRORLEVEL%
:signoff
shift
python -I -S -X utf8 -B "%~dp0scripts\customer_signoff.py" %*
exit /b %ERRORLEVEL%

:ui-gate
python -I -S -X utf8 -B "%~dp0scripts\ui_visual_gate.py" %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%
:dispatch
python -X utf8 -B scripts\dispatch_check.py "%~2"
exit /b %ERRORLEVEL%
:status
python -X utf8 -B scripts\status.py
exit /b %ERRORLEVEL%
:vitest
python -X utf8 -B scripts\pytest_vitest_json.py %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%
:audit
if "%~2"=="" (python -X utf8 -B scripts\root_triage.py . --markdown --json) else (python -X utf8 -B scripts\root_triage.py "%~2" --markdown --json)
exit /b %ERRORLEVEL%
:help
echo run test^|check    - package tests
echo run project [dir] - read-only project discovery
echo run signoff ^<record.json^> - offline signoff record check
echo run dispatch ^<brief^|^-^> - dispatch brief precheck
echo run status        - this skill's own numbers
echo run vitest ^<args^> - pytest result to Vitest JSON
echo run audit [dir]   - Markdown inventory
exit /b 0
