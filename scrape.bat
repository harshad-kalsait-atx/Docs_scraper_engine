@echo off
rem Shortcut that works without activating .venv:  .\scrape "your keyword"
"%~dp0.venv\Scripts\python.exe" "%~dp0scrape.py" %*
