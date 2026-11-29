#!/usr/bin/env bash
# Construit le réseau SUMO (single.net.xml) à partir des nœuds et des routes.
# À lancer depuis la racine du projet :  bash scenarios/single/build_net.sh
cd "$(dirname "$0")"
netconvert \
  --node-files nodes.nod.xml \
  --edge-files edges.edg.xml \
  --output-file single.net.xml \
  --tls.default-type static \
  --no-turnarounds true
echo "OK : scenarios/single/single.net.xml"
