"""Système de design RESCUE GREEN : la seule source des couleurs, tailles, espacements et animations.

- `styles.css` n'utilise que les variables CSS générées ici (`--rg-…`), jamais de valeur en dur.
- Le code Python (cartes pydeck, graphiques) lit les mêmes jetons via `colors()` et `map_colors()`.
- `.streamlit/config.toml` reprend ces couleurs pour les composants natifs ; un test vérifie qu'ils restent alignés.
- Mode clair par défaut et unique ; la palette sombre DARK est conservée (et testée) mais désactivée.
"""
from pathlib import Path

import streamlit as st

# ---------------------------------------------------------------- primitives (ne pas utiliser directement)
# Palette de la présentation RESCUE GREEN (sans bleu nuit) :
#   vert sapin #1F8A7A (panneau « RESCUE GREEN »), menthe #5DCAA5, vert pâle #D8F0E6, fond #F2FAF6,
#   crème #FFE9C7, orange #F4A261, rouge #E63946, gris #8A94A6, cyan du gyrophare de l'illustration.
# Répartition « urgence » :
#   vert sapin / menthe -> marque, barre latérale, actions, feu vert, gain de temps, arrivée
#   rouge               -> urgence vitale, lieu de l'urgence, envoi d'une ambulance, erreurs
#   cyan gyrophare      -> ambulances en route, suivi en direct, hôpitaux
#   orange / crème      -> attention, ambulance en approche, ralentissements
#   gris                -> informations neutres (référence, véhicules, historique)
GREEN = {50: "#F7FBF9", 100: "#E3F1EA", 200: "#D8F0E6", 300: "#8FDDC3", 400: "#7ED5B7", 500: "#5DCAA5",
         600: "#1F8A7A", 700: "#1A7A6C", 800: "#22686C", 900: "#195F5F", 950: "#17302C"}
GRAY = {0: "#FFFFFF", 50: "#EEF0F4", 300: "#D3E6DD", 400: "#7E958E", 500: "#8A94A6", 600: "#5B6B68",
        700: "#4F6360", 800: "#4A5468"}
CYAN = {50: "#E4F2FA", 300: "#8ACDF0", 400: "#5BB8E8", 600: "#1888C0", 700: "#1678AD", 800: "#14699A",
        950: "#12303F"}
RED = {50: "#FDE7E9", 400: "#FF6B75", 500: "#E63946", 700: "#C42634", 900: "#3A171B"}
ORANGE = {50: "#FFE9C7", 500: "#F4A261", 700: "#9A4A0C", 900: "#3A2A16"}
SIGNAL_GREEN = "#10B981"

# ---------------------------------------------------------------- couleurs sémantiques
LIGHT = {
    "bg": "#F2FAF6", "surface": GRAY[0], "surface-muted": GREEN[50], "surface-sunken": GREEN[100],
    "text": GREEN[950], "text-muted": GRAY[700], "text-subtle": GRAY[600], "text-inverse": GRAY[0],
    "border": GRAY[300], "border-strong": GRAY[400],
    # actions : vert sapin (assombri d'une nuance pour un texte blanc lisible)
    "primary": GREEN[700], "primary-hover": GREEN[900], "primary-soft": GREEN[200], "primary-text": GREEN[800],
    "on-primary": GRAY[0],
    # structure : vert profond
    "secondary": GREEN[800], "secondary-hover": GREEN[900], "secondary-soft": GREEN[100], "secondary-text": GREEN[950],
    "on-secondary": GRAY[0],
    # neutre : gris de la présentation
    "neutral": GRAY[800], "on-neutral": GRAY[0], "neutral-soft": GRAY[50], "neutral-text": GRAY[800],
    # attention : orange / crème
    "accent": ORANGE[500], "on-accent": GREEN[950], "accent-soft": ORANGE[50], "accent-text": ORANGE[700],
    # bonne nouvelle : vert
    "success": GREEN[800], "on-success": GRAY[0], "success-soft": GREEN[200],
    # ambulance en route / hôpital : cyan du gyrophare
    "info": CYAN[700], "on-info": GRAY[0], "info-soft": CYAN[50], "info-text": CYAN[800],
    "warning": ORANGE[700], "warning-soft": ORANGE[50],
    # urgence : rouge
    "error": RED[700], "on-error": GRAY[0], "error-soft": RED[50],
    "focus": GREEN[800],
    # bandeaux (en-têtes de page, accueil) : vert profond -> vert sapin, marquage de route menthe
    "band-start": GREEN[900], "band-end": GREEN[700], "on-band": GRAY[0], "band-muted": "#E6F5EE",
    "stripe-a": GREEN[500], "stripe-b": "transparent",
    # barre latérale : toujours menthe, en mode clair comme en mode sombre
    "sidebar-bg": GREEN[500], "sidebar-surface": GREEN[300], "sidebar-hover": GREEN[400], "sidebar-border": "#4AB58F",
    "sidebar-text": GREEN[950], "sidebar-muted": "#1F4D47", "sidebar-active": GREEN[800], "sidebar-on-active": GRAY[0],
    "brand": RED[500], "on-brand": GRAY[0], "key-chip": GREEN[500], "on-key-chip": GREEN[950],
    "live": RED[700],
    "shadow-rgb": "23, 48, 44",
}
DARK = {
    "bg": "#0F1A18", "surface": "#15231F", "surface-muted": "#1A2B27", "surface-sunken": "#112019",
    "text": "#E4F2EC", "text-muted": "#A7BDB5", "text-subtle": "#8FA79F", "text-inverse": "#0F1A18",
    "border": "#25403A", "border-strong": "#5E7F76",
    "primary": GREEN[500], "primary-hover": GREEN[400], "primary-soft": "#16352E", "primary-text": GREEN[500],
    "on-primary": "#0F1A18",
    "secondary": "#0C1513", "secondary-hover": "#13221F", "secondary-soft": "#1C2E2A", "secondary-text": "#E4F2EC",
    "on-secondary": "#E4F2EC",
    "neutral": "#A7B0C0", "on-neutral": "#0F1A18", "neutral-soft": "#1E2630", "neutral-text": "#C3CAD6",
    "accent": ORANGE[500], "on-accent": "#0F1A18", "accent-soft": ORANGE[900], "accent-text": ORANGE[500],
    "success": GREEN[500], "on-success": "#0F1A18", "success-soft": "#16352E",
    "info": CYAN[400], "on-info": "#0F1A18", "info-soft": CYAN[950], "info-text": CYAN[300],
    "warning": ORANGE[500], "warning-soft": ORANGE[900],
    "error": RED[400], "on-error": "#0F1A18", "error-soft": RED[900],
    "focus": GREEN[500],
    "band-start": "#0F3D3D", "band-end": "#17574F", "on-band": GRAY[0], "band-muted": GREEN[200],
    "stripe-a": GREEN[500], "stripe-b": "transparent",
    "sidebar-bg": GREEN[500], "sidebar-surface": GREEN[300], "sidebar-hover": GREEN[400], "sidebar-border": "#4AB58F",
    "sidebar-text": GREEN[950], "sidebar-muted": "#1F4D47", "sidebar-active": GREEN[800], "sidebar-on-active": GRAY[0],
    "brand": RED[500], "on-brand": GRAY[0], "key-chip": GREEN[500], "on-key-chip": GREEN[950],
    "live": RED[700],
    "shadow-rgb": "0, 0, 0",
}

# Tons utilisés par les blocs colorés (KPI, titres, notifications) : fond doux + texte + pastille.
TONES = {"teal": "primary", "blue": "info", "gray": "neutral", "green": "success", "amber": "accent", "red": "error"}

# Paires texte / fond qui doivent atteindre 4,5:1 (WCAG AA), vérifiées par tests/test_app_theme.py.
TEXT_PAIRS = [("text", "bg"), ("text", "surface"), ("text-muted", "bg"), ("text-muted", "surface"),
              ("text-subtle", "surface"), ("on-primary", "primary"), ("on-primary", "primary-hover"),
              ("primary-text", "surface"), ("on-secondary", "secondary"), ("on-accent", "accent"),
              ("accent-text", "surface"), ("success", "surface"), ("on-success", "success"), ("warning", "surface"),
              ("error", "surface"), ("on-error", "error"), ("warning", "warning-soft"), ("on-info", "info"),
              ("info", "surface"), ("on-neutral", "neutral"), ("neutral-text", "neutral-soft"),
              ("primary-text", "primary-soft"), ("info-text", "info-soft"), ("secondary-text", "secondary-soft"),
              ("success", "success-soft"), ("accent-text", "accent-soft"), ("error", "error-soft"),
              ("text", "primary-soft"), ("text", "info-soft"), ("text", "secondary-soft"), ("text", "neutral-soft"),
              ("text", "success-soft"), ("text", "accent-soft"), ("text", "error-soft"),
              ("text-muted", "primary-soft"), ("text-muted", "info-soft"), ("text-muted", "secondary-soft"),
              ("text-muted", "neutral-soft"), ("text-muted", "success-soft"), ("text-muted", "accent-soft"),
              ("text-muted", "error-soft"),
              ("on-band", "band-start"), ("on-band", "band-end"), ("band-muted", "band-start"),
              ("band-muted", "band-end"), ("sidebar-text", "sidebar-bg"), ("sidebar-muted", "sidebar-bg"),
              ("sidebar-text", "sidebar-surface"), ("sidebar-muted", "sidebar-surface"),
              ("sidebar-text", "sidebar-hover"), ("sidebar-on-active", "sidebar-active"), ("on-key-chip", "key-chip")]
# Éléments graphiques (icône du logo, bordure de champ, anneau de focus, point « en direct ») : 3:1.
UI_PAIRS = [("border-strong", "surface"), ("focus", "bg"), ("focus", "surface"), ("live", "sidebar-surface"),
            ("on-brand", "brand"), ("sidebar-active", "sidebar-bg"), ("accent", "band-start")]

# ---------------------------------------------------------------- typographie, espacements, formes, mouvement
FONT_FAMILY = "Inter"
FONT_URL = "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap"
TYPE = {"font": f"'{FONT_FAMILY}', system-ui, -apple-system, 'Segoe UI', sans-serif",
        "icon-font": "'Material Symbols Rounded'",
        "size-xs": "0.75rem", "size-sm": "0.875rem", "size-md": "1rem", "size-lg": "1.125rem",
        "size-xl": "1.375rem", "size-2xl": "1.75rem", "size-3xl": "2.25rem",
        "weight-regular": "400", "weight-medium": "500", "weight-semibold": "600", "weight-bold": "700",
        "weight-black": "800",
        "leading-tight": "1.2", "leading-snug": "1.35", "leading-body": "1.6",
        "tracking-tight": "-0.02em", "tracking-wide": "0.06em"}
SPACE = {str(k): f"{k * 4}px" for k in (0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 16)}      # échelle de 4 px
RADIUS = {"sm": "8px", "md": "12px", "lg": "16px", "xl": "24px", "full": "999px"}
BORDER = {"thin": "1px", "thick": "2px", "accent": "4px"}
SHADOW = {"sm": "0 1px 2px rgba(var(--rg-shadow-rgb), .06), 0 1px 3px rgba(var(--rg-shadow-rgb), .05)",
          "md": "0 4px 14px rgba(var(--rg-shadow-rgb), .08)",
          "lg": "0 14px 36px rgba(var(--rg-shadow-rgb), .14)"}
MOTION = {"fast": "150ms", "base": "200ms", "slow": "300ms", "ease": "cubic-bezier(.2, .7, .2, 1)",
          "lift": "-2px", "press": "0.98", "enter": "8px"}
LAYOUT = {"max-width": "1600px", "touch": "44px", "sidebar-item": "44px", "icon-sm": "18px", "icon-md": "22px",
          "icon-lg": "40px", "chip": "32px", "dot": "10px", "step": "28px", "track": "6px", "bar": "10px", "gauge": "180px"}

# Hauteurs des cartes interactives (px) : grand écran / mobile (le mobile est réduit en CSS).
MAP_HEIGHT = {"login": 300, "panel": 440, "large": 600}

# ---------------------------------------------------------------- couleurs de la carte (pydeck)
MAP_LIGHT = {
    "basemap": "https://basemaps.cartocdn.com/gl/positron-nolabels-gl-style/style.json",
    "road": GRAY[700], "road-alpha": 140, "selected": RED[500],
    # routes surveillées : fluide en vert-gris discret, le vert vif est réservé au « feu ouvert »
    "fluid": "#94AFA7", "slow": ORANGE[500], "jam": "#C0502A",
    "trail": CYAN[600], "car": GRAY[500],
    "tl-ambulance": SIGNAL_GREEN, "tl-wait": ORANGE[500], "tl-normal": "#2F3E3B", "tl-stroke": GRAY[0],
    "hospital": CYAN[700], "hospital-label": CYAN[800], "base": GRAY[500], "incident": RED[500],
    "ambulance": GRAY[0], "ambulance-ring": RED[500], "label": GREEN[950], "place": GRAY[600],
    "tooltip-bg": GREEN[800], "tooltip-text": GRAY[0], "building-line": "#CFE0D8",
    "building": "#EAF3EE", "building-hospital": "#BFDDF0",
}
MAP_DARK = dict(MAP_LIGHT, **{
    "basemap": "https://basemaps.cartocdn.com/gl/dark-matter-nolabels-gl-style/style.json",
    "road": "#8FB0A6", "road-alpha": 150, "selected": RED[400], "fluid": "#5E7F76", "trail": CYAN[400],
    "car": "#9FB3AC", "tl-normal": "#C9D9D3", "tl-stroke": "#0C1513", "hospital": CYAN[400],
    "hospital-label": CYAN[300], "base": "#A7B0C0", "incident": RED[400], "ambulance-ring": RED[400],
    "label": "#E4F2EC", "place": "#8FA79F", "building-line": "#2A403A", "building": "#22332F",
    "building-hospital": "#14506F",
})

_CSS = Path(__file__).with_name("styles.css")


# Mode affiché : clair. Pour réactiver un mode sombre, remettre les sections [theme.light] / [theme.dark]
# dans config.toml et renvoyer ici "dark" quand st.context.theme.type == "dark".
DEFAULT_MODE = "light"


def mode():
    return DEFAULT_MODE


def colors():
    return DARK if mode() == "dark" else LIGHT


def map_colors():
    return MAP_DARK if mode() == "dark" else MAP_LIGHT


def hexrgb(h, a=255):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [a]


def css_variables(palette=None, carto=None):
    palette, carto = palette or colors(), carto or map_colors()
    groups = [("", palette), ("", TYPE), ("space-", SPACE), ("radius-", RADIUS), ("border-", BORDER),
              ("shadow-", SHADOW), ("motion-", MOTION), ("", LAYOUT),
              ("map-", {k: v for k, v in carto.items() if str(v).startswith("#")})]
    lines = [f"--rg-{prefix}{name}: {value};" for prefix, values in groups for name, value in values.items()]
    return ":root {" + "".join(lines) + "}"


def inject():
    """Injecte les variables du thème courant puis la feuille de style commune."""
    # La police est chargée ici aussi : elle s'affiche même si le navigateur a mémorisé un ancien thème Streamlit.
    st.markdown(f"<style>@import url('{FONT_URL}');\n{css_variables()}\n{_CSS.read_text(encoding='utf-8')}</style>",
                unsafe_allow_html=True)
