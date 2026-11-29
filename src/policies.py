"""Politiques de référence (sans apprentissage), pour comparer avec le DQN."""


class FixedTime:
    """Feux à cycle fixe : chaque phase verte dure `green` secondes, toujours dans le même ordre."""
    name = "fixed_time"

    def __init__(self, green=30):
        self.green = green

    def __call__(self, env, obs):
        if env.time_since_change >= self.green:
            return (env.green_idx + 1) % env.n_green
        return env.green_idx


class Preemption(FixedTime):
    """Préemption classique (système existant) : cycle fixe, mais dès qu'une ambulance est
    détectée à moins de `detect_dist` mètres, on donne le vert à sa voie.
    Elle réagit au dernier moment : la file devant l'ambulance est déjà formée."""
    name = "preemption"

    def __init__(self, green=30, detect_dist=100):
        super().__init__(green)
        self.detect_dist = detect_dist

    def __call__(self, env, obs):
        amb = env.ambulance_info()
        if amb is not None and amb["dist"] <= self.detect_dist:
            for i, lanes in enumerate(env.green_lanes):
                if amb["lane"] in lanes:
                    return i
        return super().__call__(env, obs)
