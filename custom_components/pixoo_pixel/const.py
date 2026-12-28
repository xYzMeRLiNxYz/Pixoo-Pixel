"""Konstanten für Pixoo Pixel."""

DOMAIN = "pixoo_pixel"
PLATTFORMEN = ["button", "light", "sensor", "switch"]

VORLAGE = "pixoo.jinja"
SEITEN_NAMEN = {
    "start": "Startseite", "abfahrt": "Abfahrt", "druck": "3D-Druck", "waesche": "Wäsche", "gaming": "Gaming",
    "musik": "Musik", "wetter": "Wetter", "termine": "Termine", "heute": "Heute", "solar": "Solar", "audi": "Audi",
    "diesel": "Diesel", "sonne": "Sonne", "pakete": "Pakete", "abfall": "Müll", "lueften": "Lüften",
    "stoerung": "Störung", "einkauf": "Einkauf", "heizung": "Heizung", "pihole": "Pi-hole",
    "wochenende": "Wochenende", "live": "Live", "gta": "GTA", "timer": "Timer", "nacht": "Nacht", "party": "Party",
    "silvester": "Silvester", "geburtstag": "Geburtstag", "medaille": "Medaille", "ducati": "Ducati",
    "ziele": "Jahresziele", "unwetter": "Unwetter", "futter": "Futter", "willkommen": "Willkommen",
    "klingel": "Klingel", "zettel": "Verpasstes Klingeln", "hintertuer": "Hintereingang", "gewitter": "Gewitter",
}

# Sekunden je Seite, alles andere bekommt STANDARD_DAUER
STANDARD_DAUER = 60
DAUERN = {"start": 180, "musik": 5, "timer": 1, "nacht": 1, "party": 1, "silvester": 1}
# Diese Seiten kommen sofort, sobald sie an sind, und gehen sofort wieder weg
EILIG = ("timer", "silvester", "party", "nacht", "musik")
# Kürzere Seiten werden als Standbild gezeichnet, dafür lohnt keine Animation
MIN_DAUER_ANIMATION = 10

# Normale Animation: 12 Bilder. Längere Listen in der Seite (Laufschrift) bekommen mehr Bilder und laufen schneller
BILDER = 12
MAX_BILDER = 240
MILLISEKUNDEN = 150
MILLISEKUNDEN_LANG = 80
# So lange nach dem Piepen keine Animation laden, beides zugleich lässt das Pixoo hängen
PIEP_PAUSE = 0.8
ABHOLZEIT = 6
WIEDERHOLUNG = 15
ABFRAGE = 30
SUCHE = 5
NEUSTART = 20
# So lange nach der Rückkehr noch auf volle Helligkeit achten
FRISCH = 60
WARTEZEIT = 120

OPT_REIHENFOLGE = "reihenfolge"
OPT_DAUERN = "dauern"


def seitenname(seite: str) -> str:
    """Lesbarer Name einer Seite."""
    return SEITEN_NAMEN.get(seite, seite.replace("_", " ").capitalize())
