"""Search angles and the source directory the web search works through.

The monthly search looks at every region from four angles: one per Junckers segment (sport,
residential, commercial) plus architects and competitions across all three. Each angle has its own
instructions and its own list of source types and sites per country; the lists are hints for
Claude's web search (it still decides what to open) and are shown on the "Quellen" page.
"""

MODES = {
    "sport": {
        "label": "Sport",
        "segment": "sport",
        "focus": [
            "Neubau von Sporthallen, Mehrzweck- und Dreifeldhallen, Arenen und Innensportzentren (Beschluss, Planung, Bau)",
            "Sanierung bestehender Sporthallen, vor allem Austausch oder Abschleifen des Hallenbodens",
            "Ausschreibungen für Sporthallen und Sportböden (auch Lose Bodenbelag/Sportboden)",
            "Ratsinformationssysteme, Sitzungsvorlagen und Protokolle von Gemeinderat, Kreistag, Bau-, Schul- "
            "und Sportausschuss; Haushalts- und Investitionspläne; Förderbescheide für Sportstätten",
            "Fitness-, Tanz-, Ballett- und Squashstudios, Sportzentren von Hochschulen",
        ],
    },
    "wohnungsbau": {
        "label": "Wohnungsbau",
        "segment": "wohnungsbau",
        "focus": [
            "hochwertige Mehrfamilienhäuser, Eigentumswohnungen und Stadtquartiere in Planung oder im Bau",
            "Projektentwickler, Bauträger und Wohnungsbaugesellschaften mit neuen Wohnprojekten (Vertriebsstart, Baubeginn, Richtfest)",
            "Sanierung, Umbau und Umnutzung zu Wohnungen (denkmalgeschützte Altbauten, Lofts, Konversionsflächen)",
            "Bebauungspläne, Baugenehmigungen und Grundstücksvergaben für größere Wohnprojekte",
            "Seniorenwohnen, Studentenwohnheime und Serviced Apartments",
        ],
    },
    "gewerblich": {
        "label": "Gewerblich",
        "segment": "gewerblich",
        "focus": [
            "Hotels und Hotelumbauten, Restaurants (Neueröffnungen, Bau- und Renovierungsprojekte)",
            "Büros und Firmenzentralen, Einzelhandel, Flagship-Stores und Showrooms",
            "Museen, Galerien, Konzert- und Theatersäle, Kultur- und Bürgerzentren, Bibliotheken",
            "Schulen, Kitas und Hochschulen (Aula, Foyer, Unterrichtsräume), Kirchen, Pflegeheime, Rathäuser",
            "öffentliche Hochbauprojekte aus Ratsinformationssystemen, Haushaltsplänen und Vergabeportalen",
        ],
    },
    "architekten": {
        "label": "Architekten und Wettbewerbe",
        "segment": "",
        "focus": [
            "Architektenwettbewerbe und Wettbewerbsergebnisse (Sporthallen, Wohnungsbau, Hotels, Kultur- und Bildungsbauten)",
            "Meldungen und Projektlisten der Architektenkammern und Berufsverbände",
            "Projektseiten und News von Architektur- und Innenarchitekturbüros (Leistungsphasen, Baubeginn, Richtfest)",
            "Fachpresse für Architektur und Innenausbau mit neuen Projekten",
        ],
    },
}

# Old angle names (before the segment split) still found in existing .env files.
LEGACY_MODES = {"projekte", "kommunal"}

GENERAL = {
    "sport": ["Vergabeportale des Landes und der Regionen", "Ratsinformationssysteme der Gemeinden und Kreise",
              "regionale Tageszeitungen", "Sportministerien und Sportverbände"],
    "wohnungsbau": ["Projektentwickler und Bauträger", "Wohnungsbaugesellschaften und Genossenschaften",
                    "Immobilien- und Baufachpresse", "Bebauungspläne und Stadtentwicklung der Städte"],
    "gewerblich": ["Hotel- und Immobilienfachpresse", "Kultur- und Bildungsministerien", "Hochbauämter der Städte",
                   "Vergabeportale (Hochbau, Innenausbau)"],
    "architekten": ["Architektenkammern", "Wettbewerbsplattformen", "Websites der Architektur- und Innenarchitekturbüros"],
}

# Per country and angle: well-known public sources (hints, not a closed list).
DIRECTORY = {
    "DE": {
        "sport": ["service.bund.de (Ausschreibungen)", "TED (ted.europa.eu)", "Vergabeportale der Länder (z. B. vergabe.nrw.de, vergabe.bayern.de)",
                  "Ratsinformationssysteme (ALLRIS, SessionNet, Somacos/Mandatos, more!rubin)", "Amtsblätter und Haushaltspläne",
                  "Landessportbünde und Sportstättenförderung der Länder", "regionale Tageszeitungen"],
        "wohnungsbau": ["Immobilien Zeitung, Bauwelt, DBZ (Projektmeldungen)", "Projektentwickler und Bauträger (Pressemitteilungen)",
                        "kommunale Wohnungsbaugesellschaften und Genossenschaften", "Bebauungspläne und Stadtentwicklung der Großstädte",
                        "regionale Tageszeitungen (Baubeginn, Richtfest)"],
        "gewerblich": ["tophotelprojects / Hotelfachpresse (ahgz, hospitalityInside)", "Immobilien Zeitung (Büro, Handel)",
                       "Staatliche Hochbau- und Liegenschaftsverwaltungen der Länder (Hochschulen, Museen)",
                       "Ratsinformationssysteme (Schulen, Kultur, Rathaus)", "Vergabeportale (Los Bodenbelag/Parkett)"],
        "architekten": ["Architektenkammern der Länder (Wettbewerbslisten, z. B. akbw.de, byak.de, aknw.de)", "competitionline.com",
                        "wettbewerbe-aktuell.de", "baunetz.de (Meldungen)", "Websites von Architektur- und Innenarchitekturbüros"],
    },
    "AT": {
        "sport": ["auftrag.at und Vergabeportale der Länder", "TED (ted.europa.eu)", "Gemeinderatsprotokolle und Gemeindezeitungen",
                  "Sport Austria und Landessportförderung"],
        "wohnungsbau": ["gemeinnützige Bauvereinigungen (GBV)", "Projektentwickler (Pressemitteilungen)", "Immobilienpresse (z. B. immobilien-magazin.at)",
                        "Stadtentwicklung Wien, Graz, Linz, Salzburg"],
        "gewerblich": ["Hotelfachpresse (z. B. ÖHV, tophotelprojects)", "Bundesimmobiliengesellschaft (BIG, Schulen und Universitäten)",
                       "Kulturbauten der Länder", "Amtsblätter der Länder"],
        "architekten": ["Kammer der Ziviltechniker:innen (arching.at, Wettbewerbe)", "nextroom.at", "architektur-aktuell.at"],
    },
    "CH": {
        "sport": ["simap.ch", "kantonale Amtsblätter", "Gemeindeversammlungs- und Gemeinderatsbeschlüsse (Kredite für Turnhallen)",
                  "Sportämter der Kantone"],
        "wohnungsbau": ["Wohnbaugenossenschaften", "Projektentwickler und Generalunternehmer (Pressemitteilungen)",
                        "Baugesuche in den kantonalen Amtsblättern", "Immobilienpresse (z. B. immobilienbusiness.ch)"],
        "gewerblich": ["simap.ch (Hochbau, Bodenbeläge)", "Hotelfachpresse (htr.ch)", "Hochbauämter der Kantone (Schulen, Museen)",
                       "Botschaften zu Abstimmungen über Schul- und Kulturbauten"],
        "architekten": ["konkurado.ch (Wettbewerbe)", "espazium.ch (TEC21, Wettbewerbe)", "SIA Wettbewerbe"],
    },
    "BR": {
        "sport": ["PNCP (pncp.gov.br)", "Diários Oficiais der Bundesstaaten und Municípios", "Prefeituras: Secretarias de Esporte e Obras",
                  "Transferegov (Bundesmittel für Sportanlagen)"],
        "wohnungsbau": ["Incorporadoras (lançamentos de alto padrão)", "Imprensa imobiliária (z. B. Exame Imóveis)", "Secovi"],
        "gewerblich": ["Hotelaria em Foco / projetos hoteleiros", "PNCP (obras de edificações públicas)", "Secretarias de Cultura e Educação"],
        "architekten": ["CAU/BR und IAB (Concursos)", "concursosdeprojeto.org", "ArchDaily Brasil"],
    },
    "MX": {
        "sport": ["ComprasMX / CompraNet", "Compras der Bundesstaaten", "CONADE und Institutos Estatales del Deporte", "Gacetas municipales"],
        "wohnungsbau": ["Desarrolladoras inmobiliarias (residencial de lujo)", "Prensa inmobiliaria (z. B. Inmobiliare)"],
        "gewerblich": ["Proyectos hoteleros (z. B. Riviera Maya, CDMX)", "Oficinas corporativas y centros comerciales", "Secretaría de Cultura"],
        "architekten": ["Colegios de Arquitectos", "Concursos de arquitectura", "ArchDaily México"],
    },
    "CO": {
        "sport": ["SECOP II (colombiacompra.gov.co)", "Ministerio del Deporte (Infraestructura deportiva)", "Alcaldías: Secretarías de Infraestructura y Deporte"],
        "wohnungsbau": ["Constructoras y Camacol", "Prensa inmobiliaria (Metrocuadrado)"],
        "gewerblich": ["SECOP II (edificaciones públicas)", "Proyectos hoteleros (Cartagena, Medellín, Bogotá)"],
        "architekten": ["Sociedad Colombiana de Arquitectos (Concursos)", "ArchDaily Colombia"],
    },
    "CL": {
        "sport": ["Mercado Público (mercadopublico.cl)", "IND – Instituto Nacional de Deportes", "Municipalidades: Actas del Concejo"],
        "wohnungsbau": ["Inmobiliarias (proyectos premium Santiago)", "Cámara Chilena de la Construcción"],
        "gewerblich": ["Mercado Público (edificación)", "Gobiernos Regionales (FNDR-Projekte)"],
        "architekten": ["Colegio de Arquitectos de Chile (Concursos)", "Plataforma Arquitectura"],
    },
    "AR": {
        "sport": ["COMPR.AR und Provinzportale", "Secretaría de Deportes", "Boletines oficiales municipales"],
        "architekten": ["Sociedad Central de Arquitectos (Concursos)", "Colegios de Arquitectos der Provinzen"],
    },
    "PE": {
        "sport": ["SEACE (seace.gob.pe)", "IPD – Instituto Peruano del Deporte", "Invierte.pe (Investitionsprojekte)"],
        "architekten": ["Colegio de Arquitectos del Perú (Concursos)"],
    },
    "CR": {"sport": ["SICOP (sicop.go.cr)", "ICODER"], "architekten": ["Colegio de Arquitectos de Costa Rica"]},
    "PA": {"sport": ["PanamaCompra", "PANDEPORTES"], "architekten": ["Sociedad Panameña de Ingenieros y Arquitectos"]},
    "GT": {"sport": ["Guatecompras"], "architekten": ["Colegio de Arquitectos de Guatemala"]},
    "DO": {"sport": ["Compras Dominicana (comprasdominicana.gob.do)", "Ministerio de Deportes"], "architekten": ["CODIA"]},
    "PR": {"sport": ["Administración de Servicios Generales (subastas)", "Departamento de Recreación y Deportes"],
           "architekten": ["Colegio de Arquitectos y Arquitectos Paisajistas de PR"]},
    "EC": {"sport": ["SERCOP (compraspublicas.gob.ec)"], "architekten": ["Colegio de Arquitectos del Ecuador"]},
    "UY": {"sport": ["Compras Estatales (comprasestatales.gub.uy)", "Secretaría Nacional del Deporte"], "architekten": ["Sociedad de Arquitectos del Uruguay"]},
    "PY": {"sport": ["Contrataciones Públicas (contrataciones.gov.py)"], "architekten": ["Asociación Paraguaya de Arquitectos"]},
    "BO": {"sport": ["SICOES"], "architekten": ["Colegio de Arquitectos de Bolivia"]},
}


def directory(country: str, mode: str) -> list[str]:
    return DIRECTORY.get(country, {}).get(mode) or GENERAL[mode]
