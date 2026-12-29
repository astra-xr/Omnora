@echo off
setlocal
cd /d "%~dp0"
where go >nul 2>nul || goto :missing
set "CGO_ENABLED=0"
set "GOARCH=amd64"
set "GOOS=windows"
go test -buildvcs=false ./... || goto :failure
go build -buildvcs=false -trimpath -ldflags="-H=windowsgui -s -w" -o "Shiguang-2.0.8-win64.exe" . || goto :failure
echo Built Shiguang-2.0.8-win64.exe
pause
exit /b 0
:missing
echo Please install Go 1.24 or newer from https://go.dev/dl/ and restart this script.
:failure
echo Build failed.
pause
exit /b 1
