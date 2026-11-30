@echo off
REM Construit le reseau SUMO (single.net.xml). A lancer depuis la racine du projet :
REM   scenarios\single\build_net.bat
cd /d "%~dp0"
netconvert --node-files nodes.nod.xml --edge-files edges.edg.xml --output-file single.net.xml --tls.default-type static --no-turnarounds true
echo OK : scenarios\single\single.net.xml
REM Decor pour l'affichage (herbe, immeubles, hopital) : necessite l'environnement Python active
python ..\..\src\make_decor.py --net single.net.xml --out decor.poly.xml
