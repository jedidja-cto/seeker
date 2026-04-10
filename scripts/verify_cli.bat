@echo off
setlocal EnableExtensions EnableDelayedExpansion

set "ROOT_DIR=%~dp0.."
set "ENV_FILE=%ROOT_DIR%\.env"

if not exist "%ENV_FILE%" (
  echo [ERROR] Missing .env file at %ENV_FILE%
  exit /b 1
)

for /f "usebackq tokens=1,* delims==" %%A in ("%ENV_FILE%") do (
  set "KEY=%%A"
  set "VAL=%%B"
  if not "!KEY!"=="" (
    if not "!KEY:~0,1!"=="#" (
      if defined VAL (
        set "VAL=!VAL:"=!"
        set "!KEY!=!VAL!"
      )
    )
  )
)

if not defined SUPABASE_URL (
  echo [ERROR] SUPABASE_URL is not defined in .env
  exit /b 1
)

if not defined SUPABASE_SERVICE_ROLE_KEY (
  echo [ERROR] SUPABASE_SERVICE_ROLE_KEY is not defined in .env
  exit /b 1
)

echo [INFO] Checking Supabase CLI login...
cmd /c npx --yes supabase login --help >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Supabase CLI is not available through npx.
  exit /b 1
)

echo [INFO] Inspecting project link...
set "LINK_OUTPUT=%TEMP%\seeker_supabase_link.txt"
cmd /c npx --yes supabase status > "%LINK_OUTPUT%" 2>&1
findstr /i "cxwhiovpooxqlyocmkqo" "%LINK_OUTPUT%" >nul 2>&1
if errorlevel 1 (
  echo [WARN] supabase status did not confirm the linked project ref. Check link status manually.
) else (
  echo [OK] Local workspace appears linked to project cxwhiovpooxqlyocmkqo.
)

echo [INFO] Pinging Supabase REST API with service role key...
curl --silent --show-error --fail ^
  -H "apikey: %SUPABASE_SERVICE_ROLE_KEY%" ^
  -H "Authorization: Bearer %SUPABASE_SERVICE_ROLE_KEY%" ^
  "%SUPABASE_URL%/rest/v1/" >nul

if errorlevel 1 (
  echo [ERROR] Supabase API ping failed.
  exit /b 1
)

echo [OK] Supabase API ping succeeded.
exit /b 0
