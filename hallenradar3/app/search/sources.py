"""Search angles and the source directory the web search works through.

The weekend search looks at every region from three angles. Each angle has its own
instructions and its own list of source types and sites per country; the lists are hints for
Claude's web search (it still decides what to open) and are shown on the "Quellen" page.
"""

MODES = {
    "projekte": {
        "label": "Projekte allgemein",
        "focus": [
            "Neubauprojekte von Sporthallen (Planung, Beschluss, Bau)",
            "Sanierung und Modernisierung bestehender Sporthallen, insbesondere Austausch des Sportbodens",
            "öffentliche Ausschreibungen und Vergabeverfahren für Sporthallen und Sportböden",
            "regionale Presse und Meldungen von Landkreisen, Schulträgern und Sportverbänden",
        ],
    },
    "kommunal": {
        "label": "Kommunale Quellen",
        "focus": [
            "Ratsinformationssysteme und Sitzungsunterlagen: Tagesordnungen, Beschlussvorlagen und Protokolle "
            "von Gemeinderat, Stadtrat, Kreistag, Bau-, Schul- und Sportausschuss zu Sporthallen",
            "Haushaltspläne und Investitionsprogramme mit Mitteln für Sporthallen-Neubau oder -Sanierung",
            "Amtsblätter, Bekanntmachungen und Pressemitteilungen von Gemeinden, Städten und Landkreisen",
            "Förderprogramme und Förderbescheide für Sportstätten (z. B. Landes- oder Bundesförderung)",
        ],
    },
    "architekten": {
        "label": "Architekten und Wettbewerbe",
        "focus": [
            "Architektenwettbewerbe und Wettbewerbsergebnisse für Sporthallen (Auslobung, Preisgericht, Sieger)",
            "Meldungen und Projektlisten der Architektenkammern und Berufsverbände",
            "Projektseiten und News von Architektur- und Planungsbüros, die Sporthallen planen "
            "(Leistungsphasen, Baubeginn, Richtfest)",
            "Fachpresse für Architektur mit Projektmeldungen zu Sporthallen",
        ],
    },
}

GENERAL = {
    "projekte": ["Vergabeportale des Landes und der Regionen", "regionale Tageszeitungen", "Seiten der Schulträger und Sportverbände"],
    "kommunal": ["Ratsinformationssysteme der Gemeinden und Kreise", "Amtsblätter", "Haushalts- und Investitionspläne"],
    "architekten": ["Architektenkammern", "Wettbewerbsplattformen", "Websites der Architekturbüros"],
}

# Per country: (angle, source) — named sites are well-known public sources for that country.
DIRECTORY = {
    "DE": {
        "projekte": ["service.bund.de (Ausschreibungen)", "TED (ted.europa.eu)", "Vergabeportale der Länder (z. B. vergabe.nrw.de, vergabe.bayern.de)",
                     "Landessportbünde", "regionale Tageszeitungen"],
        "kommunal": ["Ratsinformationssysteme (ALLRIS, SessionNet, Somacos/Mandatos, more!rubin) der Städte, Gemeinden und Kreise",
                     "Amtsblätter der Städte und Landkreise", "Haushaltspläne mit Investitionsprogrammen",
                     "Förderdatenbanken der Länder (Sportstättenförderung, Schulbauförderung)"],
        "architekten": ["Architektenkammern der Länder (Wettbewerbslisten, z. B. akbw.de, byak.de, aknw.de)", "competitionline.com",
                        "wettbewerbe-aktuell.de", "baunetz.de (Meldungen)", "Websites von Büros mit Sporthallen-Referenzen"],
    },
    "AT": {
        "projekte": ["auftrag.at und Vergabeportale der Länder", "TED (ted.europa.eu)", "Bundes-Sportförderung (Sport Austria)"],
        "kommunal": ["Gemeinderatsprotokolle und Gemeindezeitungen", "Amtsblätter der Länder", "Landesförderungen für Sportstätten"],
        "architekten": ["Kammer der Ziviltechniker:innen (arching.at, Wettbewerbe)", "nextroom.at", "architektur-aktuell.at"],
    },
    "CH": {
        "projekte": ["simap.ch", "kantonale Amtsblätter", "Sportämter der Kantone"],
        "kommunal": ["Gemeindeversammlungs- und Gemeinderatsbeschlüsse (Kreditanträge für Turnhallen)", "Botschaften zu Abstimmungen über Schulanlagen"],
        "architekten": ["konkurado.ch (Wettbewerbe)", "espazium.ch (TEC21, Wettbewerbe)", "SIA Wettbewerbe", "Büros mit Schul- und Sportbauten"],
    },
    "BR": {
        "projekte": ["PNCP (pncp.gov.br)", "Diários Oficiais der Bundesstaaten", "Transferegov (Bundesmittel für Sportanlagen)"],
        "kommunal": ["Diários Oficiais der Municípios", "Prefeituras: Secretarias de Esporte e Obras", "Câmaras Municipais (Indicações, Projetos)"],
        "architekten": ["CAU/BR und IAB (Concursos)", "concursosdeprojeto.org", "ArchDaily Brasil"],
    },
    "MX": {
        "projekte": ["ComprasMX / CompraNet", "Compras der Bundesstaaten", "CONADE und Institutos Estatales del Deporte"],
        "kommunal": ["Gacetas municipales", "Cabildo-Sitzungen der Municipios", "Obras públicas municipales"],
        "architekten": ["Colegios de Arquitectos", "Concursos de arquitectura", "ArchDaily México"],
    },
    "CO": {
        "projekte": ["SECOP II (colombiacompra.gov.co)", "Ministerio del Deporte (Infraestructura deportiva)"],
        "kommunal": ["Alcaldías: Secretarías de Infraestructura y Deporte", "Concejos municipales (Proyectos de acuerdo)"],
        "architekten": ["Sociedad Colombiana de Arquitectos (Concursos)", "ArchDaily Colombia"],
    },
    "CL": {
        "projekte": ["Mercado Público (mercadopublico.cl)", "IND – Instituto Nacional de Deportes"],
        "kommunal": ["Municipalidades: Actas del Concejo", "Gobiernos Regionales (FNDR-Projekte)"],
        "architekten": ["Colegio de Arquitectos de Chile (Concursos)", "Plataforma Arquitectura"],
    },
    "AR": {
        "projekte": ["COMPR.AR und Provinzportale", "Secretaría de Deportes"],
        "kommunal": ["Boletines oficiales municipales", "Concejos Deliberantes"],
        "architekten": ["Sociedad Central de Arquitectos (Concursos)", "Colegios de Arquitectos der Provinzen"],
    },
    "PE": {
        "projekte": ["SEACE (seace.gob.pe)", "IPD – Instituto Peruano del Deporte"],
        "kommunal": ["Municipalidades: Acuerdos de Concejo", "Invierte.pe (Investitionsprojekte)"],
        "architekten": ["Colegio de Arquitectos del Perú (Concursos)"],
    },
    "CR": {"projekte": ["SICOP (sicop.go.cr)", "ICODER"], "kommunal": ["Municipalidades: Actas"], "architekten": ["Colegio de Arquitectos de Costa Rica"]},
    "PA": {"projekte": ["PanamaCompra", "PANDEPORTES"], "kommunal": ["Municipios"], "architekten": ["Sociedad Panameña de Ingenieros y Arquitectos"]},
    "GT": {"projekte": ["Guatecompras"], "kommunal": ["Municipalidades"], "architekten": ["Colegio de Arquitectos de Guatemala"]},
    "DO": {"projekte": ["Compras Dominicana (comprasdominicana.gob.do)", "Ministerio de Deportes"], "kommunal": ["Ayuntamientos"], "architekten": ["CODIA"]},
    "PR": {"projekte": ["Administración de Servicios Generales (subastas)", "Departamento de Recreación y Deportes"], "kommunal": ["Municipios"], "architekten": ["Colegio de Arquitectos y Arquitectos Paisajistas de PR"]},
    "EC": {"projekte": ["SERCOP (compraspublicas.gob.ec)"], "kommunal": ["GAD municipales"], "architekten": ["Colegio de Arquitectos del Ecuador"]},
    "UY": {"projekte": ["Compras Estatales (comprasestatales.gub.uy)", "Secretaría Nacional del Deporte"], "kommunal": ["Intendencias"], "architekten": ["Sociedad de Arquitectos del Uruguay"]},
    "PY": {"projekte": ["Contrataciones Públicas (contrataciones.gov.py)"], "kommunal": ["Municipalidades"], "architekten": ["Asociación Paraguaya de Arquitectos"]},
    "BO": {"projekte": ["SICOES"], "kommunal": ["Gobiernos municipales"], "architekten": ["Colegio de Arquitectos de Bolivia"]},
}


def directory(country: str, mode: str) -> list[str]:
    return DIRECTORY.get(country, {}).get(mode) or GENERAL[mode]
