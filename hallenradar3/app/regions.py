"""Countries, search regions and local-language search vocabulary."""

# language -> vocabulary Claude should use when searching
VOCABULARY = {
    "de": "Sporthalle, Turnhalle, Dreifeldhalle, Zweifeldhalle, Mehrzweckhalle, Schulsporthalle, "
          "Hallenbodensanierung, Sportboden, Neubau, Sanierung, Ausschreibung, Vergabe, "
          "Architektenwettbewerb, Gemeinderatsbeschluss, Stadtratsbeschluss, Haushalt, Bebauungsplan",
    "es": "polideportivo, coliseo, gimnasio cubierto, cancha cubierta, centro deportivo, "
          "piso deportivo de madera, duela, licitación, licitación pública, construcción, remodelación, "
          "concurso de arquitectura, presupuesto municipal, obra pública",
    "pt": "ginásio poliesportivo, quadra coberta, centro esportivo, piso esportivo de madeira, "
          "licitação, pregão, concorrência, construção, reforma, edital, obra pública",
    "en": "sports hall, indoor sports centre, gymnasium, multi-purpose hall, sports floor, tender, "
          "construction, refurbishment, public works, ministry of sport",
    "nl": "sporthal, gymzaal, sportvloer, aanbesteding, nieuwbouw, renovatie, openbare werken",
    "fr": "gymnase, salle omnisports, parquet sportif, appel d'offres, construction, rénovation, marché public",
}

# code: (name, languages, regions)
COUNTRIES = {
    # DACH
    "DE": ("Deutschland", ["de"], [
        "Baden-Württemberg", "Bayern", "Berlin", "Brandenburg", "Bremen", "Hamburg", "Hessen",
        "Mecklenburg-Vorpommern", "Niedersachsen", "Nordrhein-Westfalen", "Rheinland-Pfalz",
        "Saarland", "Sachsen", "Sachsen-Anhalt", "Schleswig-Holstein", "Thüringen"]),
    "AT": ("Österreich", ["de"], ["Ost (Wien, Niederösterreich, Burgenland)",
                                   "Süd (Steiermark, Kärnten)", "West (Oberösterreich, Salzburg, Tirol, Vorarlberg)"]),
    "CH": ("Schweiz", ["de", "fr"], ["Deutschschweiz", "Romandie", "Tessin"]),
    # Central America and Spanish-speaking Caribbean
    "MX": ("Mexiko", ["es"], ["Norte", "Centro (inkl. Ciudad de México)", "Occidente (Jalisco, Bajío)", "Sur y Sureste"]),
    "GT": ("Guatemala", ["es"], [""]),
    "BZ": ("Belize", ["en", "es"], [""]),
    "SV": ("El Salvador", ["es"], [""]),
    "HN": ("Honduras", ["es"], [""]),
    "NI": ("Nicaragua", ["es"], [""]),
    "CR": ("Costa Rica", ["es"], [""]),
    "PA": ("Panama", ["es"], [""]),
    "CU": ("Kuba", ["es"], [""]),
    "DO": ("Dominikanische Republik", ["es"], [""]),
    "PR": ("Puerto Rico", ["es", "en"], [""]),
    # South America
    "AR": ("Argentinien", ["es"], ["Buenos Aires (Stadt und Provinz)", "Centro (Córdoba, Santa Fe)", "Norte", "Cuyo y Patagonia"]),
    "BO": ("Bolivien", ["es"], [""]),
    "BR": ("Brasilien", ["pt"], ["Sudeste", "Sul", "Nordeste", "Centro-Oeste", "Norte"]),
    "CL": ("Chile", ["es"], ["Región Metropolitana", "Norte", "Centro-Sur y Sur"]),
    "CO": ("Kolumbien", ["es"], ["Bogotá y Cundinamarca", "Antioquia y Eje Cafetero", "Caribe", "Pacífico y Sur"]),
    "EC": ("Ecuador", ["es"], [""]),
    "GY": ("Guyana", ["en"], [""]),
    "PY": ("Paraguay", ["es"], [""]),
    "PE": ("Peru", ["es"], ["Lima y Callao", "Resto del país"]),
    "SR": ("Suriname", ["nl"], [""]),
    "UY": ("Uruguay", ["es"], [""]),
    "VE": ("Venezuela", ["es"], [""]),
    "GF": ("Französisch-Guayana", ["fr"], [""]),
}

# Work regions people register for. Latin America is one region.
REGIONS = {
    "dach": ("DACH", ["DE", "AT", "CH"]),
    "latam": ("Zentralamerika, Karibik & Südamerika",
              ["MX", "GT", "BZ", "SV", "HN", "NI", "CR", "PA", "CU", "DO", "PR",
               "AR", "BO", "BR", "CL", "CO", "EC", "GY", "PY", "PE", "SR", "UY", "VE", "GF"]),
}
GROUPS = {name: codes for name, codes in REGIONS.values()}
LANGUAGES = ("de", "en", "da")


def parse_regions(value: str) -> list[str]:
    return [r for r in (value or "").split(",") if r in REGIONS]


def countries_for(regions: list[str]) -> list[str]:
    return [c for r in regions for c in REGIONS[r][1]]



def country_name(code: str) -> str:
    return COUNTRIES.get(code, (code,))[0]


def slots():
    for code, (_, _, regions) in COUNTRIES.items():
        for region in regions:
            yield code, region


def vocabulary(code: str) -> str:
    return "\n".join(f"- {lang}: {VOCABULARY[lang]}" for lang in COUNTRIES[code][1])
