@echo off
rem 반디데스크 Windows exe 빌드 (Python 3.12 필요)
python -m pip install --upgrade "pyinstaller>=6,<7" "Pillow>=10,<12"
python decode_assets.py
python -m unittest discover -s tests -v || exit /b 1
python -m PyInstaller --onefile --windowed --clean --noconfirm --name bandi-desk --add-data "assets;assets" --icon "assets\icon_candidates\icon4_pink_circle.ico" ^
  moomin_overlay.py
echo 완료: dist\bandi-desk.exe
pause
