@echo off
setlocal
set "ROOT=%~dp0..\.."
set "PYTHONPATH=%ROOT%\teke\src;%ROOT%\teke\tools;%ROOT%\ir\src;%PYTHONPATH%"
python "%ROOT%\teke\tools\modmap_build.py" %*
exit /b %ERRORLEVEL%
