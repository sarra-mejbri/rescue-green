@echo off
REM Reconstruit le reseau de Tunis a partir des donnees OpenStreetMap brutes.
REM OSM ne contient presque aucun feu pour Tunis : SUMO en place aux grands
REM carrefours (--tls.guess). Seuil = somme des vitesses des routes entrantes (m/s) :
REM plus il est haut, moins il y a de feux (seulement les grands axes).
REM Usage : build_net.bat [seuil]   (defaut 80)

set SEUIL=%1
if "%SEUIL%"=="" set SEUIL=80

if exist tunis.net.xml.gz del tunis.net.xml.gz
netconvert --osm-files osm_bbox.osm.xml.gz ^
  --keep-edges.in-geo-boundary 10.150,36.795,10.176,36.812 ^
  --keep-edges.by-vclass passenger --remove-edges.isolated ^
  --remove-edges.by-type highway.service,highway.living_street,highway.track ^
  --geometry.remove --ramps.guess --roundabouts.guess --junctions.join --edges.join ^
  --tls.guess-signals --tls.discard-simple --tls.join ^
  --tls.guess --tls.guess.threshold %SEUIL% ^
  --tls.default-type static --tls.green.time 30 --tls.yellow.time 3 ^
  --no-turnarounds.tls --output.street-names --output.original-names ^
  --no-warnings ^
  -o tunis.net.xml.gz

echo.
echo Reseau ecrit : tunis.net.xml.gz (seuil %SEUIL%)
python -c "import gzip,xml.etree.ElementTree as E; r=E.parse(gzip.open('tunis.net.xml.gz')).getroot(); print('Feux :',len(r.findall('tlLogic')),'| routes :',len([e for e in r.findall('edge') if e.get('function')!='internal']),'| taille :',r.find('location').get('convBoundary'))"
