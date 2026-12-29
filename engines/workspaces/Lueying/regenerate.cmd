@echo off
chcp 65001 >nul
cd /d "%~dp0"
go-winres simply --arch amd64 --manifest gui --icon icon.png --product-name "掠影" --file-description "掠影 · 截图与录屏" --file-version 0.9.0.0 --product-version 0.9.0.0 --original-filename "Lueying-0.9.0-win64.exe"
