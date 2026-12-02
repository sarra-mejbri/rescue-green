@echo off
REM Construit le reseau du corridor (corridor.net.xml). A lancer depuis la racine du projet :
REM   scenarios\corridor\build_net.bat
cd /d "%~dp0"
netconvert --node-files nodes.nod.xml --edge-files edges.edg.xml --output-file corridor.net.xml --tls.default-type static --no-turnarounds true
echo OK : scenarios\corridor\corridor.net.xml
