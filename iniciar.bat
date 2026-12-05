@echo off
chcp 65001 >nul
title SysDespacho
cd /d "%~dp0"

echo ============================================
echo   SysDespacho - iniciando el panel
echo ============================================

if not exist ".venv\Scripts\python.exe" (
    echo Creando el entorno virtual por primera vez...
    py -3 -m venv .venv 2>nul || python -m venv .venv
)
call ".venv\Scripts\activate.bat"

echo Revisando dependencias...
python -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
    echo No se pudieron instalar las dependencias. Revisa tu conexion a Internet.
    pause
    exit /b 1
)

if not exist ".env" copy ".env.example" ".env" >nul

echo.
echo Abriendo http://localhost:8501  (cierra esta ventana para detener el panel)
echo.
streamlit run app.py --server.port 8501 --server.headless false
pause
