#!/usr/bin/env bash
# Construit le réseau du corridor (corridor.net.xml). À lancer depuis la racine du projet.
cd "$(dirname "$0")"
netconvert --node-files nodes.nod.xml --edge-files edges.edg.xml --output-file corridor.net.xml \
  --tls.default-type static --no-turnarounds true
echo "OK : scenarios/corridor/corridor.net.xml"
