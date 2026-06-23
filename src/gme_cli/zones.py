"""Zone di mercato elettrico italiane (bidding zones) e mappatura regione -> zona.

Le 7 zone del mercato elettrico (dal 2024, con CALA separata):
NORD, CNOR (Centro-Nord), CSUD (Centro-Sud), SUD, CALA (Calabria), SICI (Sicilia), SARD (Sardegna).

Padova / Villafranca Padovana -> Veneto -> zona NORD.
"""

ZONES = ["NORD", "CNOR", "CSUD", "SUD", "CALA", "SICI", "SARD"]

REGION_ZONE = {
    "valle d'aosta": "NORD",
    "piemonte": "NORD",
    "liguria": "NORD",
    "lombardia": "NORD",
    "veneto": "NORD",
    "trentino-alto adige": "NORD",
    "friuli-venezia giulia": "NORD",
    "emilia-romagna": "NORD",
    "toscana": "CNOR",
    "umbria": "CNOR",
    "marche": "CNOR",
    "lazio": "CSUD",
    "abruzzo": "CSUD",
    "molise": "CSUD",
    "campania": "CSUD",
    "puglia": "SUD",
    "basilicata": "SUD",
    "calabria": "CALA",
    "sicilia": "SICI",
    "sardegna": "SARD",
}


def zone_for_region(region):
    """Ritorna la zona di mercato per una regione (None se sconosciuta)."""
    return REGION_ZONE.get(region.strip().lower())
