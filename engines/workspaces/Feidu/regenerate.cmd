@echo off
chcp 65001 >nul
cd /d "%~dp0"
go-winres simply --arch amd64 --manifest gui --icon icon.png --product-name "飞渡" --file-description "飞渡 · 局域网互传" --file-version 0.9.0.0 --product-version 0.9.0.0 --original-filename "Feidu-0.9.0-win64.exe"
