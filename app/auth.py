"""Authentification de la plateforme RESCUE GREEN (comptes de démonstration).

Chaque compte a un rôle qui détermine les espaces visibles :
  admin   -> tous les espaces + statistiques (présentation au jury)
  samu    -> Régulateur SAMU + historique
  trafic  -> Centre de trafic
  hopital -> Hôpital (lié à UN établissement)
  mairie  -> Mairie (diagnostic) + historique

Les mots de passe ne sont jamais stockés en clair : seul leur empreinte PBKDF2-SHA256 salée est gardée.
C'est une authentification de démonstration (pas de base d'utilisateurs, pas de HTTPS géré ici).
"""
import hashlib
import hmac

_SALT = b"rescue-green-tunis"
_ITER = 120_000


def hash_password(password):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), _SALT, _ITER).hex()


ROLE_PAGES = {
    "admin": ["Tableau de bord", "Statistiques", "Régulateur SAMU", "Centre de trafic", "Hôpital", "Mairie",
              "Historique"],
    "samu": ["Tableau de bord", "Régulateur SAMU", "Historique"],
    "trafic": ["Tableau de bord", "Centre de trafic"],
    "hopital": ["Tableau de bord", "Hôpital"],
    "mairie": ["Tableau de bord", "Mairie", "Historique"],
}
ROLE_LABEL = {"admin": "Administrateur", "samu": "Régulation SAMU 190", "trafic": "Centre de trafic",
              "hopital": "Service des urgences", "mairie": "Mairie de Tunis"}

# identifiant -> (empreinte du mot de passe, rôle, nom affiché, établissement)
_DEMO = [
    ("admin", "rescue2026", "admin", "Administrateur RESCUE GREEN", None),
    ("samu", "samu190", "samu", "Régulation SAMU 190", None),
    ("trafic", "trafic2026", "trafic", "Centre de gestion du trafic", None),
    ("mairie", "mairie2026", "mairie", "Mairie de Tunis", None),
    ("charles.nicolle", "hopital2026", "hopital", "Urgences Charles Nicolle", "Hôpital Charles Nicolle"),
    ("la.rabta", "hopital2026", "hopital", "Urgences La Rabta", "Hôpital La Rabta"),
    ("aziza.othmana", "hopital2026", "hopital", "Urgences Aziza Othmana", "Hôpital Aziza Othmana"),
    ("enfants", "hopital2026", "hopital", "Urgences pédiatriques Béchir Hamza", "Hôpital d'enfants Béchir Hamza"),
    ("neurologie", "hopital2026", "hopital", "Urgences neurologiques", "Institut national de neurologie"),
]
USERS = {u: {"hash": hash_password(p), "role": r, "name": n, "hospital": h} for u, p, r, n, h in _DEMO}
DEMO_ACCOUNTS = [(u, p, ROLE_LABEL[r] if r != "hopital" else n) for u, p, r, n, h in _DEMO]


def authenticate(username, password):
    """Renvoie le profil de l'utilisateur, ou None si l'identifiant ou le mot de passe est faux."""
    user = USERS.get((username or "").strip().lower())
    if not user:
        hash_password(password or "")          # même durée de calcul : ne révèle pas si le compte existe
        return None
    if not hmac.compare_digest(user["hash"], hash_password(password or "")):
        return None
    return {"username": username.strip().lower(), **{k: v for k, v in user.items() if k != "hash"}}
