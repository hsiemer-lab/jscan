"""Countries, search regions and local-language search vocabulary."""

# language -> segment -> vocabulary Claude should use when searching
VOCABULARY = {
    "de": {
        "sport": "Sporthalle, Turnhalle, Dreifeldhalle, Zweifeldhalle, Mehrzweckhalle, Schulsporthalle, Arena, "
                 "Hallenbodensanierung, Sportboden, Schwingboden, Tanzsaal, Neubau, Sanierung, Ausschreibung, Vergabe, "
                 "Gemeinderatsbeschluss, Stadtratsbeschluss, Haushalt",
        "wohnungsbau": "Wohnquartier, Mehrfamilienhaus, Eigentumswohnungen, Stadthäuser, Wohnhochhaus, Neubauprojekt, "
                       "Projektentwickler, Bauträger, Wohnungsbaugesellschaft, Richtfest, Baubeginn, Vertriebsstart, "
                       "Parkett, Dielenboden, Altbausanierung, Umnutzung, Bebauungsplan",
        "gewerblich": "Hotel, Hotelneubau, Hotelumbau, Bürogebäude, Firmenzentrale, Showroom, Flagship-Store, Museum, "
                      "Konzertsaal, Theater, Kulturzentrum, Bibliothek, Aula, Schulneubau, Hochschule, Kirche, Pflegeheim, "
                      "Rathaus, Innenausbau, Parkettarbeiten, Bodenbelagsarbeiten",
    },
    "es": {
        "sport": "polideportivo, coliseo, gimnasio cubierto, cancha cubierta, centro deportivo, arena, "
                 "piso deportivo de madera, duela, licitación, licitación pública, construcción, remodelación, presupuesto municipal",
        "wohnungsbau": "desarrollo residencial, departamentos de lujo, torre residencial, condominio, desarrolladora inmobiliaria, "
                       "preventa, inicio de obra, piso de madera, duela",
        "gewerblich": "hotel en construcción, remodelación de hotel, oficinas corporativas, museo, auditorio, sala de conciertos, "
                      "teatro, biblioteca, universidad, centro cultural, piso de madera, licitación",
    },
    "pt": {
        "sport": "ginásio poliesportivo, quadra coberta, centro esportivo, arena, piso esportivo de madeira, "
                 "licitação, pregão, concorrência, construção, reforma, edital, obra pública",
        "wohnungsbau": "lançamento imobiliário, alto padrão, edifício residencial, incorporadora, apartamentos, "
                       "início das obras, piso de madeira, assoalho",
        "gewerblich": "hotel em construção, retrofit, escritórios corporativos, museu, auditório, sala de concertos, teatro, "
                      "biblioteca, universidade, centro cultural, piso de madeira, licitação",
    },
    "en": {
        "sport": "sports hall, indoor sports centre, sports complex, indoor stadium, gymnasium, multi-purpose hall, arena, "
                 "sports floor, tender, contract award, construction, refurbishment, rehabilitation, public works, ministry of sport",
        "wohnungsbau": "residential development, apartment building, condominiums, luxury apartments, developer, "
                       "groundbreaking, hardwood floors",
        "gewerblich": "hotel development, office headquarters, museum, concert hall, theatre, library, university building, "
                      "cultural centre, fit-out, hardwood flooring, tender",
    },
    "ar": {
        "sport": "صالة رياضية، صالة رياضية مغلقة، صالة متعددة الأغراض، مجمع رياضي، مدينة رياضية، ملعب داخلي، "
                 "أرضيات رياضية خشبية، باركيه رياضي، مناقصة، منافسة، ترسية عقد، إنشاء، تطوير، ترميم، وزارة الرياضة، "
                 "أمانة المنطقة، نادي رياضي",
        "wohnungsbau": "مشروع سكني، مجمع سكني، ضاحية سكنية، فلل فاخرة، شقق فاخرة، أبراج سكنية، مطور عقاري، "
                       "وزارة الإسكان، روشن، أرضيات خشبية، باركيه",
        "gewerblich": "فندق، مشروع فندقي، منتجع، مقر رئيسي، مبنى مكاتب، متحف، مسرح، دار أوبرا، قاعة حفلات، مكتبة، "
                      "جامعة، مدرسة، مركز ثقافي، تشطيبات داخلية، أعمال الأرضيات، باركيه، مناقصة",
    },
    "nl": {
        "sport": "sporthal, gymzaal, sportvloer, aanbesteding, nieuwbouw, renovatie, openbare werken",
        "wohnungsbau": "woningbouwproject, appartementen, projectontwikkelaar, houten vloer",
        "gewerblich": "hotel, kantoor, museum, concertzaal, bibliotheek, houten vloer, aanbesteding",
    },
    "fr": {
        "sport": "gymnase, salle omnisports, salle de sport, parquet sportif, appel d'offres, construction, rénovation, marché public",
        "wohnungsbau": "projet immobilier, immeuble résidentiel, appartements, promoteur immobilier, parquet massif",
        "gewerblich": "hôtel, immeuble de bureaux, musée, salle de concert, théâtre, bibliothèque, aula, parquet, appel d'offres",
    },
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
    # Middle East and Africa: few open tender portals, so news and Google matter more
    "SA": ("Saudi-Arabien", ["ar", "en"], ["Riad und Zentralregion", "Westregion (Dschidda, Mekka, Medina)",
                                           "Ostprovinz (Dammam, al-Chobar)", "Giga-Projekte (NEOM, Qiddiya, Rotes Meer, AlUla, Diriyah)",
                                           "Süden und Norden (Asir, Dschāzān, Tabuk, Hail)"]),
    "NG": ("Nigeria", ["en"], ["Lagos und Südwesten", "Abuja (FCT) und Norden", "Süden und Südosten (Port Harcourt, Enugu, Benin City)"]),
}

# Work regions people register for. Latin America is one region.
REGIONS = {
    "dach": ("DACH", ["DE", "AT", "CH"]),
    "latam": ("Zentralamerika, Karibik & Südamerika",
              ["MX", "GT", "BZ", "SV", "HN", "NI", "CR", "PA", "CU", "DO",
               "AR", "BO", "BR", "CL", "CO", "EC", "GY", "PY", "PE", "SR", "UY", "VE", "GF"]),
    "saudi": ("Saudi-Arabien", ["SA"]),
    "nigeria": ("Nigeria", ["NG"]),
}
GROUPS = {name: codes for name, codes in REGIONS.values()}
LANGUAGES = ("de", "en", "da")


def parse_regions(value: str) -> list[str]:
    return [r for r in (value or "").split(",") if r in REGIONS]


def countries_for(regions: list[str]) -> list[str]:
    return [c for r in regions for c in REGIONS[r][1]]



# Names for mails in English and Danish (the UI translates country names in the browser).
COUNTRY_NAMES = {
    "en": {"DE": "Germany", "AT": "Austria", "CH": "Switzerland", "MX": "Mexico", "GT": "Guatemala", "BZ": "Belize",
           "SV": "El Salvador", "HN": "Honduras", "NI": "Nicaragua", "CR": "Costa Rica", "PA": "Panama", "CU": "Cuba",
           "DO": "Dominican Republic", "AR": "Argentina", "BO": "Bolivia", "BR": "Brazil", "CL": "Chile",
           "CO": "Colombia", "EC": "Ecuador", "GY": "Guyana", "PY": "Paraguay", "PE": "Peru", "SR": "Suriname", "UY": "Uruguay",
           "VE": "Venezuela", "GF": "French Guiana", "SA": "Saudi Arabia", "NG": "Nigeria"},
    "da": {"DE": "Tyskland", "AT": "Østrig", "CH": "Schweiz", "MX": "Mexico", "GT": "Guatemala", "BZ": "Belize",
           "SV": "El Salvador", "HN": "Honduras", "NI": "Nicaragua", "CR": "Costa Rica", "PA": "Panama", "CU": "Cuba",
           "DO": "Den Dominikanske Republik", "AR": "Argentina", "BO": "Bolivia", "BR": "Brasilien",
           "CL": "Chile", "CO": "Colombia", "EC": "Ecuador", "GY": "Guyana", "PY": "Paraguay", "PE": "Peru", "SR": "Surinam",
           "UY": "Uruguay", "VE": "Venezuela", "GF": "Fransk Guyana", "SA": "Saudi-Arabien", "NG": "Nigeria"},
}
REGION_NAMES = {"en": {"dach": "DACH", "latam": "Central America, Caribbean & South America", "saudi": "Saudi Arabia",
                       "nigeria": "Nigeria"},
                "da": {"dach": "DACH", "latam": "Mellemamerika, Caribien & Sydamerika", "saudi": "Saudi-Arabien",
                       "nigeria": "Nigeria"}}


def country_name(code: str, lang: str = "de") -> str:
    return COUNTRY_NAMES.get(lang, {}).get(code) or COUNTRIES.get(code, (code,))[0]


def region_name(key: str, lang: str = "de") -> str:
    return REGION_NAMES.get(lang, {}).get(key) or (REGIONS[key][0] if key in REGIONS else key)


def slots():
    for code, (_, _, regions) in COUNTRIES.items():
        for region in regions:
            yield code, region


def vocabulary(code: str, segment: str = "") -> str:
    """Search terms in the country's languages for one segment (all segments when empty)."""
    segments = [segment] if segment in ("sport", "wohnungsbau", "gewerblich") else ["sport", "wohnungsbau", "gewerblich"]
    return "\n".join(f"- {lang} ({seg}): {VOCABULARY[lang][seg]}" for lang in COUNTRIES[code][1] for seg in segments)
