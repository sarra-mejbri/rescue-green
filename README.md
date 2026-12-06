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

#    L'entraînement peut être coupé avec Ctrl+C (il sauvegarde avant de s'arrêter)
#    et repris plus tard là où il s'était arrêté :
python src/train_dqn.py --steps 100000 --resume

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

## Version 2 (étape 1 bis)

Corrections après la première évaluation :
- **Trafic** (`generate_routes.py`) : moyen 0,10 → 0,08 et fort 0,16 → 0,11 voiture/s par route
  (à 0,16, le carrefour était saturé).
- **Récompense** (`rescue_env.py`) : pénalise le **temps perdu** par l'ambulance (même quand elle avance au pas),
  et plus seulement ses arrêts complets.
- **Résultats** (`rescue_env.py`, `evaluate.py`) : toutes les ambulances sont comptées, même celles qui ne
  sont pas arrivées à la fin ; ajout du temps perdu moyen (`amb_timeloss_mean`).
- **Versions séparées** : le modèle v2 est `models/dqn_v2.zip`, ses résultats vont dans `results_v2/`
  (le modèle v1 `models/dqn_single.zip` et le dossier `results/` sont conservés).

```bash
python src/generate_routes.py                 # nouveau trafic
python src/train_dqn.py --steps 100000        # → models/dqn_v2.zip (≈ 1 h 15)
python src/evaluate.py                        # → results_v2/
```

### Affichage embelli (mode --gui uniquement)

- `scenarios/single/view.xml` : style réaliste « real world » (routes grises, marquages, véhicules détaillés).
- `scenarios/single/decor.poly.xml` : herbe, trottoirs, immeubles, arbres et un hôpital (créé par
  `python src/make_decor.py`, lancé automatiquement par `build_net.bat`).
- Voitures de plusieurs modèles et couleurs (`generate_routes.py`) ; l'ambulance reste blanche.
Le décor n'a aucun effet sur le trafic ni sur l'entraînement.

## Étape 2a : le corridor (3 carrefours, un agent par feu)

Une avenue Ouest-Est avec 3 carrefours à feux (J1, J2, J3) espacés de 200 m et une rue transversale à chacun.
70 % des ambulances traversent toute l'avenue : c'est là que les feux doivent coopérer.

| Fichier | Rôle |
|---|---|
| `scenarios/corridor/` | Le réseau (nœuds, routes, `build_net.bat`) |
| `src/generate_routes_corridor.py` | Le trafic : avenue chargée, rues plus calmes, ambulances (≈ 14 par heure) |
| `src/corridor_env.py` | L'environnement multi-agents : un agent par feu ; chaque agent voit l'ambulance qui approche jusqu'à 600 m, même 1 ou 2 carrefours avant |
| `src/policies_corridor.py` | Cycle fixe et préemption sur chaque feu (sans coordination) |
| `src/evaluate_corridor.py` | Comparaison des politiques → `results_corridor/` |

```bash
.\scenarios\corridor\build_net.bat
python src/generate_routes_corridor.py
python src/evaluate_corridor.py                                       # cycle fixe + préemption
python src/evaluate_corridor.py --policies preemption --gui --routes "scenarios/corridor/routes/test/test_medium_100.rou.xml"
```

## Étape 2b : IPPO et MAPPO (`src/marl.py`)

Un agent par feu, réseau acteur partagé (ANN 2 × 128). IPPO : récompense locale, critique local.
MAPPO : récompense d'équipe, critique centralisé (voit les 3 carrefours pendant l'entraînement).

```bash
python src/marl.py --algo mappo --episodes 2      # test rapide
python src/marl.py --algo ippo  --episodes 100    # → models/ippo_corridor.pt,  journal logs/ippo_corridor.csv
python src/marl.py --algo mappo --episodes 100    # → models/mappo_corridor.pt, journal logs/mappo_corridor.csv
python src/marl.py --algo mappo --episodes 100 --resume   # reprise après Ctrl+C (sauvegarde tous les 5 épisodes)
python src/evaluate_corridor.py --policies fixed_time preemption ippo mappo
```

## Plateforme web de démonstration

L'interface Streamlit permet de créer et suivre des interventions, de superviser les feux et de comparer des
situations simulées :

```bash
streamlit run app/app.py
```

Connexion par rôle (comptes de démonstration, mots de passe stockés sous forme d'empreinte PBKDF2) :

| Identifiant | Mot de passe | Espaces |
| --- | --- | --- |
| admin | rescue2026 | tous les espaces + Statistiques |
| samu | samu190 | Tableau de bord, Régulateur SAMU, Historique |
| trafic | trafic2026 | Tableau de bord, Centre de trafic |
| mairie | mairie2026 | Tableau de bord, Mairie, Historique |
| charles.nicolle, la.rabta, aziza.othmana, enfants, neurologie | hopital2026 | Tableau de bord, Hôpital (son établissement) |

Les cartes de suivi (Régulateur SAMU, Centre de trafic) sont en 3D : bâtiments OpenStreetMap extrudés, feux en
colonnes ; un interrupteur « Vue 3D » permet de repasser en 2D. Les autres pages utilisent une carte 2D légère, et le
moteur du site n'interroge que les ambulances à chaque seconde (mode allégé) pour rester fluide. Le bouton « Lancer la
démonstration » du tableau de bord envoie 3 ambulances vers 3 hôpitaux. Le « temps gagné » affiché est une
estimation par rapport à la préemption classique, fondée sur les résultats des scénarios de test.

Le modèle tunisien `models/ippo_tunis.pt` est utilisé s'il est disponible ; sinon, la préemption classique sert de
référence et l'interface l'indique. Les interventions peuvent être annulées et leur historique (arrivées, annulations et
missions interrompues à la fin d'une simulation) est enregistré dans le dossier de données utilisateur local de
RESCUE GREEN. Les diagnostics comprennent des scénarios prédéfinis et une configuration personnalisée du trafic
et d'un accident sur le boulevard du 9 Avril. Cette plateforme reste une démonstration SUMO : elle n'est pas
connectée à un service réel de dispatch ni à des flux de trafic en direct.
