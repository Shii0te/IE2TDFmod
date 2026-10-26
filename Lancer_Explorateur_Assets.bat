@echo off
cd /d "%~dp0"
rem Cherche une version de Python qui possede les modules requis (la 3.14 par defaut n'en a pas).
for %%V in (3.12 3.13 3.14 3) do (
    py -%%V -c "import numpy, PIL, ndspy, customtkinter" >nul 2>&1
    if not errorlevel 1 (
        start "IE2 Atelier des apparences" pyw -%%V tools\asset_explorer.py
        exit /b 0
    )
)
python -c "import numpy, PIL, ndspy, customtkinter" >nul 2>&1
if not errorlevel 1 (
    start "IE2 Atelier des apparences" pythonw tools\asset_explorer.py
    exit /b 0
)
echo Aucune version de Python avec les dependances du Studio n'a ete trouvee.
echo Installe-les avec :  py -3.12 -m pip install -r requirements.txt
pause
exit /b 1
