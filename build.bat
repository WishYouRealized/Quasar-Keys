@echo off
pip install pywebview pyinstaller
pyinstaller --noconsole --onefile --name QuasarKeys --add-data "ui.html;." app.py
echo Done: dist\QuasarKeys.exe
pause
