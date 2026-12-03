"""Conversion GPS <-> coordonnees SUMO (UTM WGS84), sans dependance externe (pyproj/sumolib)."""
import math
_a, _f, _k0 = 6378137.0, 1 / 298.257223563, 0.9996
_e2 = _f * (2 - _f); _ep2 = _e2 / (1 - _e2)


def _lon0(zone):
    return math.radians((zone - 1) * 6 - 180 + 3)


def ll_to_utm(lat, lon, zone):
    phi, lam = math.radians(lat), math.radians(lon)
    N = _a / math.sqrt(1 - _e2 * math.sin(phi) ** 2)
    T, C = math.tan(phi) ** 2, _ep2 * math.cos(phi) ** 2
    A = math.cos(phi) * (lam - _lon0(zone))
    M = _a * ((1 - _e2 / 4 - 3 * _e2 ** 2 / 64 - 5 * _e2 ** 3 / 256) * phi
              - (3 * _e2 / 8 + 3 * _e2 ** 2 / 32 + 45 * _e2 ** 3 / 1024) * math.sin(2 * phi)
              + (15 * _e2 ** 2 / 256 + 45 * _e2 ** 3 / 1024) * math.sin(4 * phi)
              - (35 * _e2 ** 3 / 3072) * math.sin(6 * phi))
    x = _k0 * N * (A + (1 - T + C) * A ** 3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * _ep2) * A ** 5 / 120) + 500000
    y = _k0 * (M + N * math.tan(phi) * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A ** 4 / 24
                                        + (61 - 58 * T + T * T + 600 * C - 330 * _ep2) * A ** 6 / 720))
    return x, y


def utm_to_ll(x, y, zone):
    x -= 500000
    M = y / _k0
    mu = M / (_a * (1 - _e2 / 4 - 3 * _e2 ** 2 / 64 - 5 * _e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - _e2)) / (1 + math.sqrt(1 - _e2))
    p1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu))
    N1 = _a / math.sqrt(1 - _e2 * math.sin(p1) ** 2)
    T1, C1 = math.tan(p1) ** 2, _ep2 * math.cos(p1) ** 2
    R1 = _a * (1 - _e2) / (1 - _e2 * math.sin(p1) ** 2) ** 1.5
    D = x / (N1 * _k0)
    lat = p1 - (N1 * math.tan(p1) / R1) * (D * D / 2 - (5 + 3 * T1 + 10 * C1 - 4 * C1 * C1 - 9 * _ep2) * D ** 4 / 24
                                          + (61 + 90 * T1 + 298 * C1 + 45 * T1 * T1 - 252 * _ep2 - 3 * C1 * C1) * D ** 6 / 720)
    lon = _lon0(zone) + (D - (1 + 2 * T1 + C1) * D ** 3 / 6
                         + (5 - 2 * C1 + 28 * T1 - 3 * C1 * C1 + 8 * _ep2 + 24 * T1 * T1) * D ** 5 / 120) / math.cos(p1)
    return math.degrees(lat), math.degrees(lon)


class NetGeo:
    """Lit <location> d'un reseau SUMO et convertit (x, y) SUMO <-> (lat, lon)."""

    def __init__(self, location_attrib):
        self.ox, self.oy = map(float, location_attrib["netOffset"].split(","))
        proj = location_attrib["projParameter"]
        self.zone = int(proj.split("+zone=")[1].split()[0])

    def to_latlon(self, x, y):
        return utm_to_ll(x - self.ox, y - self.oy, self.zone)

    def to_xy(self, lat, lon):
        X, Y = ll_to_utm(lat, lon, self.zone)
        return X + self.ox, Y + self.oy
