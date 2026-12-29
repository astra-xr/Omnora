@echo off
chcp 65001 >nul
cd /d "%~dp0"
go-winres simply --arch amd64 --manifest gui --icon icon.png --product-name "摘星" --file-description "摘星 · 网页采集" --file-version 0.9.0.0 --product-version 0.9.0.0 --original-filename "Zhaixing-0.9.0-win64.exe"
