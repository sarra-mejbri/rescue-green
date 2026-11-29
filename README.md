# RESCUE GREEN – Étape 1 : un carrefour, une ambulance, un premier agent RL

Cette étape correspond à l’étape 1 du plan de développement : construire tout le pipeline
**SUMO + apprentissage par renforcement** sur un seul carrefour, et comparer :

| Politique | Description |
|---|---|
| `fixed_time` | Feux à cycle fixe (30 s par phase) : la référence classique |
| `preemption` | Préemption classique : vert pour l’ambulance quand elle arrive à moins de 100 m (système existant) |
| `dqn` | Agent **DQN** : un réseau de neurones (ANN, 2 couches cachées de 128 neurones) qui apprend à piloter le feu |

Les étapes suivantes (corridor de 3 carrefours, IPPO puis MAPPO) réutiliseront le même environnement.

## Structure

```
rescue_green/
├── scenarios/single/
│   ├── nodes.nod.xml, edges.edg.xml   # le carrefour (4 branches de 300 m, 1 voie par sens)
│   ├── build_net.sh / build_net.bat   # construit single.net.xml avec netconvert
│   └── routes/                        # trafic généré (train = 20 fichiers, test = 9 fichiers)
├── src/
│   ├── generate_routes.py   # génère voitures + ambulances (3 niveaux de trafic)
│   ├── rescue_env.py        # l’environnement RL (Gymnasium + TraCI)
│   ├── policies.py          # cycle fixe et préemption classique
│   ├── train_dqn.py         # entraînement du DQN
│   └── evaluate.py          # comparaison des 3 politiques + graphique
└── requirements.txt
```

## Installation

1. **Installer SUMO** : https://sumo.dlr.de/docs/Installing/index.html
   (Windows : installeur ; Ubuntu : `sudo apt install sumo sumo-tools sumo-gui`).
2. **Définir la variable `SUMO_HOME`** vers le dossier d’installation de SUMO
   (Ubuntu : `export SUMO_HOME=/usr/share/sumo`). Vérifier avec `sumo --version`.
3. **Installer les bibliothèques Python** (Python 3.10 ou plus) :
   ```bash
   python -m venv .venv
   # Windows : .venv\Scripts\activate    |    Linux/Mac : source .venv/bin/activate
   pip install -r requirements.txt
   ```

## Lancer le projet (depuis la racine `rescue_green/`)

```bash
# 1. Construire le réseau routier
bash scenarios/single/build_net.sh          # Windows : scenarios\single\build_net.bat

# 2. Générer le trafic (déjà fait, à relancer si vous changez les paramètres)
python src/generate_routes.py

# 3. Test rapide de l'entraînement (quelques minutes), puis entraînement complet
python src/train_dqn.py --steps 2000
python src/train_dqn.py --steps 100000

# 4. Comparer les 3 politiques sur les 9 scénarios de test
python src/evaluate.py

# 5. Voir une simulation dans l'interface SUMO (pour la démo)
python src/evaluate.py --policies preemption dqn --gui --routes "scenarios/single/routes/test/test_high_100.rou.xml"
```

Résultats : `results/results.csv` (détail), `results/summary.csv` (moyennes) et
`results/comparison.png` (graphique).

## Formulation RL (fichier `src/rescue_env.py`)

- **État** : phase actuelle, temps depuis le dernier changement, densité et file d’attente
  de chaque voie entrante, présence de l’ambulance, sa distance au carrefour et sa voie.
- **Action** : choisir la phase verte (toutes les 5 s).
- **Récompense** : `- files des voitures (normalisées) - 2 × secondes où l’ambulance est arrêtée`.
- **Sécurité** : vert minimum de 10 s et jaune de 3 s avant chaque changement.

## Ce qu’on montre à la prof

1. Le carrefour et une ambulance dans **SUMO-GUI** (véhicule rouge).
2. Le code de l’environnement : état, action, récompense.
3. L’entraînement du DQN : la récompense moyenne par épisode qui augmente
   (`logs/train_monitor.monitor.csv`, colonne `r`).
4. Le premier tableau de comparaison : cycle fixe / préemption / DQN.

## Réglages possibles

- Demande de trafic : `DEMAND` dans `generate_routes.py`.
- Fréquence des ambulances : `amb_every` (240 s par défaut).
- Poids de la récompense : `w_queue` et `w_amb` dans `RescueEnv`.
- L’ambulance respecte les feux (pas de « gyrophare » qui lui permet de griller un feu rouge) :
  c’est volontaire, pour mesurer l’effet des feux et des files sur son trajet.
