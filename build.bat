@echo off
setlocal EnableExtensions
pushd "%~dp0"

set "CF_VERSION=2026.12.0"
set "CF_SHA256=d0e5ea55d46d0d28e5b55029f5a960b08751594634eb75e43652aeeb0082bcba"
set "CF_URL=https://github.com/cloudflare/cloudflared/releases/download/%CF_VERSION%/cloudflared-windows-amd64.exe"
set "CF_EXE=%~dp0tools\cloudflared.exe"

if not exist "%~dp0tools" mkdir "%~dp0tools"
if not exist "%~dp0build" mkdir "%~dp0build"

if not exist "%CF_EXE%" (
  echo Downloading cloudflared %CF_VERSION%...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri '%CF_URL%' -OutFile '%CF_EXE%'"
  if errorlevel 1 (
    echo [ERROR] Failed to download cloudflared %CF_VERSION%.
    popd
    exit /b 1
  )
)

echo Verifying cloudflared SHA-256...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$h = (Get-FileHash -Algorithm SHA256 -LiteralPath '%CF_EXE%').Hash.ToLowerInvariant(); if ($h -ne '%CF_SHA256%') { Write-Host ('Checksum mismatch: got ' + $h + ', expected %CF_SHA256%'); exit 1 }"
if errorlevel 1 (
  echo [ERROR] cloudflared checksum verification failed! Deleting untrusted binary.
  del /f /q "%CF_EXE%" >nul 2>&1
  popd
  exit /b 1
)

python -c "from PIL import Image; im = Image.open(r'web\logo.png').convert('RGBA'); im.save(r'build\porttalk.ico', format='ICO', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
if errorlevel 1 (
  echo [ERROR] Failed to generate porttalk.ico. Ensure Pillow is installed.
  popd
  exit /b 1
)

python -m PyInstaller --noconfirm --clean PortTalk.spec
if errorlevel 1 (
  echo [ERROR] PyInstaller build failed.
  popd
  exit /b 1
)

set "OUT=%~dp0dist\PortTalk-Portable"
if exist "%OUT%\data" rmdir /s /q "%OUT%\data"
del /f /q "%OUT%\*.json" "%OUT%\*.db" "%OUT%\*.key" "%OUT%\*.log" >nul 2>&1

(
  echo @echo off
  echo setlocal
  echo cd /d "%%~dp0"
  echo powershell -NoProfile -ExecutionPolicy Bypass -Command "$code = 1; try { $j = Invoke-RestMethod -UseBasicParsing -Uri 'http://127.0.0.1:8080/api/health' -TimeoutSec 2; if ($j.ok -eq $true -and $j.app -eq 'PortTalk' -and $j.version -eq '2.0-host-admin') { exit 0 }; $code = 2 } catch { try { $c = New-Object System.Net.Sockets.TcpClient; $c.Connect('127.0.0.1', 8080); $c.Close(); $code = 2 } catch { $code = 1 } }; if ($code -eq 2) { $owner = 'unknown process'; try { $conn = Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if ($conn) { $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue; if ($proc) { $owner = $proc.ProcessName + ' (PID ' + $conn.OwningProcess + ')' } else { $owner = 'PID ' + $conn.OwningProcess } } } catch {}; Write-Host ''; Write-Host ('[ERROR] Port 8080 is already in use by another program: ' + $owner + '.'); Write-Host 'Close that program (including any older PortTalk.exe) and run Start-PortTalk.bat again.'; exit 2 }; exit 1"
  echo if %%errorlevel%%==0 ^(
  echo   echo PortTalk Server is already running. Press O in the server window to reopen Admin Panel.
  echo   start "" "%%~dp0PortTalk-Web.exe"
  echo   exit /b 0
  echo ^)
  echo if %%errorlevel%%==2 ^(
  echo   pause
  echo   exit /b 1
  echo ^)
  echo start "" "%%~dp0PortTalk-Server.exe"
  echo powershell -NoProfile -ExecutionPolicy Bypass -Command "$deadline = (Get-Date).AddSeconds(25); $sawProc = $false; $startAt = Get-Date; while ((Get-Date) -lt $deadline) { $pr = Get-Process -Name 'PortTalk-Server' -ErrorAction SilentlyContinue; if ($pr) { $sawProc = $true } elseif ($sawProc -or ((Get-Date) - $startAt).TotalSeconds -gt 5) { exit 2 }; try { $j = Invoke-RestMethod -UseBasicParsing -Uri 'http://127.0.0.1:8080/api/health' -TimeoutSec 2; if ($j.ok -eq $true -and $j.app -eq 'PortTalk' -and $j.version -eq '2.0-host-admin') { exit 0 } } catch {}; Start-Sleep -Milliseconds 250 }; exit 1"
  echo if %%errorlevel%%==0 ^(
  echo   exit /b 0
  echo ^)
  echo echo.
  echo echo [ERROR] PortTalk Server failed to start on port 8080. Check data\server.log for details.
  echo pause
  echo exit /b 1
) > "%OUT%\Start-PortTalk.bat"

(
  echo PortTalk Portable ^(Zero-Install Plug ^& Play^)
  echo ============================================
  echo.
  echo Unzip this entire folder anywhere and keep _internal next to the .exe files.
  echo Works on Windows 10/11 with no Python installation needed.
  echo.
  echo 1. HOST A CHAT SERVER ^(NO ADMIN PASSWORD^)
  echo    - Double-click Start-PortTalk.bat ^(or PortTalk-Server.exe^).
  echo    - PortTalk automatically opens the Host Admin Panel on 127.0.0.1:8081 signed in
  echo      as Host Admin with a one-time token ^(no password needed^).
  echo    - If you close the Admin Panel, press O in the PortTalk-Server.exe window to reopen it.
  echo    - Running Start-PortTalk.bat again while the server is already up opens PortTalk-Web.exe
  echo      without starting a second server.
  echo.
  echo 2. SAME WI-FI ^(LAN^)
  echo    - On Windows Firewall prompt, allow PortTalk-Server.exe on Private networks.
  echo    - Friends on the same Wi-Fi open the LAN link shown in the server window or Admin Panel ^(port 8080^).
  echo    - Friends register and sign in as regular users ^(8+ character password required^).
  echo    - Admin functions are never accessible over LAN or TCP; LAN chat works with no internet.
  echo.
  echo 3. INTERNET PUBLIC LINK ^(ANY NETWORK^)
  echo    - In the Host Admin Panel ^(Overview^), click "Create public link" to start the
  echo      bundled Cloudflare tunnel ^(points only to port 8080, never the 8081 admin port^).
  echo    - Share the https://*.trycloudflare.com link or generate its QR code.
  echo.
  echo 4. DATA PERSISTENCE, LOGS ^& HOW TO STOP
  echo    - Accounts, chat history, generated secrets, and server.log live in data\ next to the exes.
  echo    - To stop PortTalk cleanly, close the PortTalk-Server.exe window ^(or press Ctrl+C^).
) > "%OUT%\HOW-TO-RUN.txt"

if exist "%~dp0dist\PortTalk-Portable.zip" del /f /q "%~dp0dist\PortTalk-Portable.zip"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -LiteralPath '%OUT%' -DestinationPath '%~dp0dist\PortTalk-Portable.zip' -Force"
if errorlevel 1 (
  echo [ERROR] Failed to create PortTalk-Portable.zip.
  popd
  exit /b 1
)

echo Build completed: %~dp0dist\PortTalk-Portable.zip
popd
exit /b 0
