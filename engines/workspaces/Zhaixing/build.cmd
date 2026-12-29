@echo off
setlocal
cd /d "%~dp0"
set CGO_ENABLED=0
set GOARCH=amd64
set GOOS=windows
go test -mod=vendor -buildvcs=false . ../host || exit /b 1
go build -mod=vendor -buildvcs=false -trimpath -ldflags="-s -w -H=windowsgui" -o "Zhaixing-0.9.0-win64.exe" . || exit /b 1
echo Built Zhaixing-0.9.0-win64.exe
