"""XPlanung enumeration codes used by this task (XPlanGML 5.x / 6.0)."""

# BP_Plan / XP_Plan.rechtsstand  (BP_Rechtsstand)
RECHTSSTAND = {
    "1000": "Aufstellungsbeschluss",
    "2000": "Entwurf",
    "2100": "FruehzeitigeBehoerdenBeteiligung",
    "2200": "FruehzeitigeOeffentlichkeitsBeteiligung",
    "2300": "BehoerdenBeteiligung",
    "2400": "OeffentlicheAuslegung",
    "3000": "Satzung",
    "4000": "InkraftGetreten",
    "4500": "TeilweiseUntergegangen",
    "5000": "Untergegangen",
    "50000": "Aufgehoben",
    "50001": "AusserKraft",
}

# XPlanSyn services send the label ("InkraftGetreten") instead of the code
RECHTSSTAND_BY_LABEL = {label: code for code, label in RECHTSSTAND.items()}

# Codes for which the plan is (at least partially) legally binding.
LEGALLY_BINDING_RECHTSSTAND = {"4000", "4500"}

ALLG_ART = {
    "1000": "WohnBauflaeche",
    "2000": "GemischteBauflaeche",
    "3000": "GewerblicheBauflaeche",
    "4000": "SonderBauflaeche",
    "9999": "SonstigeBauflaeche",
}


BESONDERE_ART = {
    "1000": ("Kleinsiedlungsgebiet", "WS"),
    "1100": ("ReinesWohngebiet", "WR"),
    "1200": ("AllgWohngebiet", "WA"),
    "1300": ("BesonderesWohngebiet", "WB"),
    "1400": ("Dorfgebiet", "MD"),
    "1450": ("DoerflichesWohngebiet", "MDW"),
    "1500": ("Mischgebiet", "MI"),
    "1550": ("UrbanesGebiet", "MU"),
    "1600": ("Kerngebiet", "MK"),
    "1700": ("Gewerbegebiet", "GE"),
    "1800": ("Industriegebiet", "GI"),
    "2000": ("SondergebietErholung", "SO"),
    "2100": ("SondergebietSonst", "SO"),
    "3000": ("Wochenendhausgebiet", "SO"),
    "4000": ("Sondergebiet", "SO"),
    "9999": ("SonstigesGebiet", None),
}


HOEHE_BEZUGSPUNKT = {
    "1000": "TH (Traufhoehe)",
    "2000": "FH (Firsthoehe)",
    "3000": "OK (Oberkante)",
}

# XP_Hoehenangabe.hoehenbezug (XP_ArtHoehenbezug) - reference surface.
# Absolute heights (above sea level) are NOT building heights and are therefore never written into max_height_m.
HOEHENBEZUG_ABSOLUT = {"1000", "1100", "1200"}  # absolutNHN, absolutNN, absolutDHHN
HOEHENBEZUG_RELATIV = {"2000", "2500", "3000", "3500"}

# XPlanSyn Bezugspunkt labels that limit the height of a building.
# Excluded on purpose: EFH (ground-floor level), SH (plinth), UK (underside), GOK (ground level),
# which describe where a building starts, not how tall it may be.
BUILDING_HEIGHT_POINTS = {"FH", "OK", "TH", "GBH", "HBA", "Gebäudehöhe", "Traufhöhe", "Firsthöhe"}
