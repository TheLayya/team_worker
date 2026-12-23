@echo off
if /i "%~1"=="project"  goto project
if /i "%~1"=="signoff"  goto signoff
if /i "%~1"=="ui-gate"  goto ui-gate
cd /d "%~dp0"
if "%BOT%"=="" set BOT=%USERPROFILE%\.orca\bots\bot
if "%HOSTS%"=="" set HOSTS=%USERPROFILE%
REM One entry point. `run` with no args lists what exists.
REM Windows box: no make, so this is the Makefile that actually runs.

setlocal
if "%~1"=="" goto help

if /i "%~1"=="test"     goto test
if /i "%~1"=="check"    goto check
if /i "%~1"=="verify"   goto verify
if /i "%~1"=="distill"  goto distill
if /i "%~1"=="status"   goto status
if /i "%~1"=="workers"  goto workers
if /i "%~1"=="help"     goto help
if /i "%~1"=="auth"     goto auth
if /i "%~1"=="dispatch" goto dispatch
if /i "%~1"=="hook"     goto hook
if /i "%~1"=="kb"       goto kb
if /i "%~1"=="vitest"   goto vitest
if /i "%~1"=="roles"    goto roles
if /i "%~1"=="audit"    goto audit
if /i "%~1"=="deploy"   goto deploy
if /i "%~1"=="clean"    goto clean
REM Unknown target: list what exists, so the next click is obvious.
echo unknown target: %~1
echo.
echo Available targets:
echo   test  check  verify  audit  deploy  clean  status  project  workers  signoff  ui-gate  distill  help
exit /b 2

:help
echo run test    - the suite
echo run check   - suite plus the six self-check questions
echo run verify  - record evidence, prints ev-XXXX
echo run audit   - root triage on this tree
echo run deploy  - push to the bot that runs this skill
echo run clean   - drop __pycache__ and .pytest_cache
echo run status   - compute the numbers: scripts, tests, knowledge, deploys
echo run project [directory] - read-only JSON for caller's project; suggestions only
echo run workers  - inspect Orca worker lifecycle; --gate checks closure
echo run signoff ^<record.json^> - customer receipt record gate (offline)
echo run ui-gate ^<manifest.json^> - real-browser visual evidence gate
echo run distill ^<log^> - turn a log into a lesson draft
echo run auth ^<classify^|require^> ... - authorization boundary
echo run dispatch ^<file^|^-^> - does the brief name skill/validator/owner/acceptance
echo run hook ^<check^|unlock^> ... - refuse writes to protected paths
echo run kb ^<add^|search^|stats^> ... - knowledge base
echo run roles ^<--verify^|--apply^> - role skill restore / drift check
echo run vitest ^<args^> - pytest result to vitest JSON
exit /b 0

:test
python -X utf8 -B -m pytest tests -q
exit /b %ERRORLEVEL%

:check
python -X utf8 -B -m pytest tests -q || exit /b 1
ruff check scripts\ || exit /b 1
REM Tests create __pycache__; clear it before the self-check counts junk.
for /d /r %%d in (__pycache__) do @if exist "%%d" rd /s /q "%%d"
if exist scripts\restore_role_skills.py (
  python -X utf8 -B scripts\restore_role_skills.py --verify || exit /b 1
)
REM Stale deployment is a red build. Files on disk here mean nothing if the
REM copies the assistant reads are behind.
REM Deploy gate only in the repo: role-skills/ is repo-only, not shipped.
REM All six, not just the bot-local one. Checking one let five go stale for
REM many rounds because I kept deploying with a single --target.
if exist "role-skills" (
  for %%D in (
    "%BOT%\skills\production-project"
    "%BOT%\.agents\skills\production-project"
    "%BOT%\.claude\skills\production-project"
    "%HOSTS%\.agents\skills\production-project"
    "%HOSTS%\.claude\skills\production-project"
    "%HOSTS%\.codex\skills\production-project"
  ) do (
    if exist "%%~D" (
      python -X utf8 -B scripts\deploy_skill.py --target "%%~D" --check >nul || (
        echo DEPLOY_STALE: %%~D is behind this tree
        echo   run: run deploy
        exit /b 1
      )
    )
  )
)
python -X utf8 -B scripts\self_check.py
exit /b %ERRORLEVEL%

:verify
python -X utf8 -m protect_context.cli verify --timeout 300 -- python -X utf8 -B -m pytest tests -q
set VR=%ERRORLEVEL%
python -X utf8 -m protect_context.cli evidence
if not %VR%==0 (
  echo.
  echo FAILED. Distilling the failure into a draft:
  python -X utf8 -B scripts\distill.py .agent-guard\verify_runs.jsonl
)
exit /b %VR%

:distill
if "%~2"=="" (
  echo usage: run distill ^<log or report path^>
  exit /b 2
)
python -X utf8 -B scripts\distill.py "%~2"
exit /b %ERRORLEVEL%

:audit
python -X utf8 -B scripts\root_triage.py .
exit /b %ERRORLEVEL%

:auth
python -X utf8 -B scripts\authorization_boundary.py %2 %3 %4 %5
exit /b %ERRORLEVEL%

:dispatch
python -X utf8 -B scripts\dispatch_check.py %2
exit /b %ERRORLEVEL%

:hook
python -X utf8 -B scripts\hook_gate.py %2 %3 %4 %5 %6 %7
exit /b %ERRORLEVEL%

:kb
setlocal DisableDelayedExpansion
if "%~9"=="" (
  python -X utf8 -B scripts\knowledge_base.py . %2 %3 %4 %5 %6 %7 %8
  exit /b
)
REM kb add accepts five option/value pairs; cmd only exposes %%1 through %%9.
set "KB_CMD=%~2"
set "KB_OPT=%~3"
shift /1
shift /1
shift /1
python -X utf8 -B scripts\knowledge_base.py . "%KB_CMD%" "%KB_OPT%" %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:vitest
set "VITEST_ARGS=%*"
call set "VITEST_ARGS=%%VITEST_ARGS:*%~1=%%"
set "PYTHONPATH=%~dp0scripts;%PYTHONPATH%"
python -X utf8 -B -m pytest %VITEST_ARGS% -p pytest_vitest_json
exit /b %ERRORLEVEL%

:roles
python -X utf8 -B scripts\restore_role_skills.py %2 %3
exit /b %ERRORLEVEL%

:workers
python -X utf8 -B scripts\worker_status.py %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:project
setlocal DisableDelayedExpansion
set "NoDefaultCurrentDirectoryInExePath=1"
if not "%~3"=="" (
  echo {"error":"usage: run project [directory]"}
  exit /b 2
)
set "PROJECT_DIR=%~2"
if not defined PROJECT_DIR set "PROJECT_DIR=."
python -I -S -X utf8 -B "%~dp0scripts\status.py" --project="%PROJECT_DIR:\=/%"
exit /b %ERRORLEVEL%

:signoff
setlocal DisableDelayedExpansion
set "NoDefaultCurrentDirectoryInExePath=1"
python -I -S -X utf8 -B "%~dp0scripts\customer_signoff.py" %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:ui-gate
setlocal DisableDelayedExpansion
python -I -S -X utf8 -B "%~dp0scripts\ui_visual_gate.py" %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:status
python -X utf8 -B scripts\status.py
exit /b %ERRORLEVEL%

:deploy
REM Six separate copies; orca reads the host ones, the bot reads its own.
REM Deploy to all of them or the assistant silently can't see the skill.
for %%D in (
  "%BOT%\skills"
  "%BOT%\.agents\skills"
  "%BOT%\.claude\skills"
  "%HOSTS%\.agents\skills"
  "%HOSTS%\.claude\skills"
  "%HOSTS%\.codex\skills"
) do (
  echo --^> %%~D\production-project
  python -X utf8 -B scripts\deploy_skill.py --target "%%~D\production-project" --apply || exit /b 1
)
REM Last gate: files on disk mean nothing if orca does not list the skill.
orca skills installed 2>nul | findstr /c:"production-project (" >nul
if errorlevel 1 (
  echo DEPLOY_NOT_VISIBLE: files copied but orca does not list production-project
  echo   check: orca skills installed ^| findstr production-project
  exit /b 1
)
echo orca sees the skill. done.
exit /b 0

:clean
for /d /r %%d in (__pycache__) do @if exist "%%d" rd /s /q "%%d"
for /d /r %%d in (.pytest_cache) do @if exist "%%d" rd /s /q "%%d"
echo cleaned
exit /b 0

