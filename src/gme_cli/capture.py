"""Profili di produzione FV e calcolo del capture price su prezzi orari reali.

Il capture price e' la media dei prezzi orari pesata per la produzione: misura quanto
vale davvero l'energia di un impianto, dato il suo profilo di generazione, contro il
prezzo medio (baseload). Per un verticale bifacciale E-O (picchi mattina/sera) e' tipicamente
piu' alto del baseload; per un sud standard (picco a mezzogiorno) e' piu' basso.

I profili qui sotto sono modellati e sostituibili con telemetria oraria reale.
"""

from __future__ import annotations

import math
from collections import defaultdict

NOON = 13.0
# mezza durata delle ore di luce per mese (gen..dic)
HALF_DAY = [4.5, 5.0, 5.8, 6.6, 7.2, 7.5, 7.3, 6.8, 6.0, 5.2, 4.6, 4.3]
# frazione di produzione annua per mese
SHARE_VERTICAL = [0.065, 0.070, 0.085, 0.090, 0.095, 0.095, 0.100, 0.095, 0.085, 0.075, 0.065, 0.080]
SHARE_SOUTH = [0.045, 0.060, 0.085, 0.100, 0.115, 0.120, 0.125, 0.110, 0.085, 0.070, 0.045, 0.040]


def _norm(xs):
    s = sum(xs)
    return [x / s for x in xs]


def _bell(h, center, halfwidth):
    x = (h - center) / halfwidth
    return 0.0 if abs(x) >= 1 else math.cos(x * math.pi / 2) ** 1.3


def prod_vertical(h, mi):
    """Profilo verticale bifacciale E-O: due picchi (mattina+sera), buca a mezzogiorno."""
    off = 2.2 + 0.45 * HALF_DAY[mi]
    hw = HALF_DAY[mi] * 0.85
    return _bell(h, NOON - off, hw) + _bell(h, NOON + off, hw) + 0.18 * _bell(h, NOON, HALF_DAY[mi])


def prod_south(h, mi):
    """Profilo sud standard: campana unica centrata a mezzogiorno."""
    return _bell(h, NOON, HALF_DAY[mi])


PROFILES = {
    "vertical": (prod_vertical, SHARE_VERTICAL),
    "south": (prod_south, SHARE_SOUTH),
}


def production_weights(profile="vertical"):
    """Pesi di energia normalizzati a 1 sull'anno: {(mese 1-12, ora 0-23): peso}."""
    fn, share = PROFILES[profile]
    share = _norm(share)
    weights = {}
    for mi in range(12):
        raw = [fn(h, mi) for h in range(24)]
        tot = sum(raw)
        for h in range(24):
            weights[(mi + 1, h)] = share[mi] * raw[h] / tot
    return weights


def hourly_zone_price(prices, zone):
    """Media dei prezzi per (mese, ora 0-23) sulla zona indicata.

    ``prices``: iterabile di dict/record con FlowDate, Hour, Zone, Price.
    """
    acc = defaultdict(lambda: [0.0, 0])
    zone_u = zone.upper()
    for rec in prices:
        if str(rec.get("Zone", "")).upper() != zone_u:
            continue
        flowdate = int(rec["FlowDate"])
        hour = int(rec["Hour"])
        month = (flowdate // 100) % 100
        h = min(max(hour - 1, 0), 23)  # Hour 1-25 -> 0-23 (gestisce il cambio ora)
        acc[(month, h)][0] += float(rec["Price"])
        acc[(month, h)][1] += 1
    return {key: total / n for key, (total, n) in acc.items() if n}


def capture_price(prices, zone, profile="vertical"):
    """Calcola capture price, baseload e ratio per la zona e il profilo dati."""
    weights = production_weights(profile)
    price_by_hour = hourly_zone_price(prices, zone)
    num = den = 0.0
    for key, w in weights.items():
        if key in price_by_hour:
            num += w * price_by_hour[key]
            den += w
    capture = num / den if den else 0.0
    values = [float(r["Price"]) for r in prices if str(r.get("Zone", "")).upper() == zone.upper()]
    baseload = sum(values) / len(values) if values else 0.0
    return {
        "capture": capture,
        "baseload": baseload,
        "ratio": (capture / baseload if baseload else 0.0),
        "hours": len(values),
        "coverage": den,
    }
