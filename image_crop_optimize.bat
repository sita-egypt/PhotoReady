@echo off
cd /d "%~dp0"

set /p imgname=Enter a name for these images (e.g. "executive lounge"), or leave blank to keep original filenames:
set /p imgwidth=Enter target width (leave blank for default 2288):
set /p imgheight=Enter target height (leave blank for default 1950):
set /p imgquality=Enter JPEG quality 1-95 (leave blank for default 80):

if "%imgwidth%"=="" set imgwidth=2288
if "%imgheight%"=="" set imgheight=1950
if "%imgquality%"=="" set imgquality=80

if "%imgname%"=="" (
    python image_crop_optimize.py --w %imgwidth% --h %imgheight% --q %imgquality%
) else (
    python image_crop_optimize.py --w %imgwidth% --h %imgheight% --q %imgquality% --name "%imgname%"
)

pause
