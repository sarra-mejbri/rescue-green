"""Politiques de référence (sans apprentissage) pour le corridor : une décision par feu."""


class FixedTimeMulti:
    """Cycle fixe sur chaque feu : chaque phase verte dure `green` secondes."""
    name = "fixed_time"

    def __init__(self, green=30):
        self.green = green

    def __call__(self, env, obs):
        actions = {}
        for a in env.agents:
            if env.time_since_change[a] >= self.green:
                actions[a] = (env.green_idx[a] + 1) % env.n_actions[a]
            else:
                actions[a] = env.green_idx[a]
        return actions


class PreemptionMulti(FixedTimeMulti):
    """Préemption classique (EVP) sur chaque feu, SANS coordination : un feu donne le vert à l'ambulance
    seulement quand elle est à moins de `detect_dist` mètres de LUI. Chaque feu réagit seul, au dernier moment."""
    name = "preemption"

    def __init__(self, green=30, detect_dist=100):
        super().__init__(green)
        self.detect_dist = detect_dist

    def __call__(self, env, obs):
        actions = super().__call__(env, obs)
        for a, (dist, lane) in env.ambulance_near().items():
            if dist <= self.detect_dist:
                for i, lanes in enumerate(env.green_lanes[a]):
                    if lane in lanes:
                        actions[a] = i
                        break
        return actions
