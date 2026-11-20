"""What JSCAN looks for: projects where a Junckers solid hardwood floor can be sold.

Based on junckers.de / junckers.com (read 2026-11-21): Junckers makes solid wood floors for three
segments – sports floors (Sportböden: fixed batten/clip systems, portable floors, printed sports
floors; FIBA and IHF approved), and solid wood planks/parquet (Massivholzdielen) for residential and
commercial buildings – plus surface and care products. No outdoor surfaces, artificial turf, PU or
vinyl floors. Every prompt that judges or searches projects uses the text below, so the scope is
defined in one place.
"""

SEGMENTS = {
    "sport": "Sport",
    "wohnungsbau": "Wohnungsbau",
    "gewerblich": "Gewerblich",
}

SCOPE = """Auftraggeber ist Junckers, europäischer Hersteller von Massivholzböden (Sportböden sowie
Massivholzdielen und Parkett). Relevant sind nur Bauprojekte, in denen ein Holzboden von Junckers
verbaut werden kann – Neubau, Sanierung, Umbau, Bodenerneuerung, Planung, Wettbewerb oder
Ausschreibung. Jedes Projekt gehört genau einem Bereich an:
- sport: Sporthallen und Innensportstätten – Schul- und Vereinssporthallen, Mehrzweck- und
  Dreifeldhallen, Arenen (Basketball, Handball, Volleyball, Futsal, Hallenhockey), Fitness-,
  Tanz-, Ballett- und Squashräume, Sportzentren von Hochschulen; auch Erneuerung oder
  Abschleifen eines Hallenbodens und mobile Böden für Veranstaltungen.
- wohnungsbau: hochwertiger Wohnungsbau mit Holz- oder Parkettboden – Mehrfamilienhäuser,
  Eigentumswohnungen, Stadtquartiere, Stadthäuser, Wohnhochhäuser, Seniorenwohnen,
  Studentenwohnheime, Sanierung oder Umbau (z. B. denkmalgeschützter Altbau, Umnutzung zu Wohnen)
  durch Projektentwickler, Bauträger oder Wohnungsbaugesellschaften. Einzelne Einfamilienhäuser
  nur bei großen, öffentlich bekannten Vorhaben.
- gewerblich: Gewerbe- und öffentliche Gebäude mit hochwertigem Holzboden – Hotels, Restaurants,
  Büros und Firmenzentralen, Einzelhandel und Showrooms, Museen und Galerien, Konzert- und
  Theatersäle, Kultur- und Bürgerzentren, Bibliotheken, Schulen, Kitas und Hochschulen (Aula,
  Unterrichtsräume, Foyer), Kirchen, Pflegeheime, Rathäuser, Flughäfen und Bahnhofsgebäude.
Nicht relevant: Außensportanlagen, Sportplätze, Kunstrasen, Laufbahnen, Schwimmbäder und
Hallenbäder, reine Tiefbau- und Infrastrukturprojekte, Industrie- und Lagerhallen, Projekte, die
ausdrücklich nur Kunststoff-, PU-, Vinyl-, Fliesen- oder Teppichböden vorsehen, reine
Dienstleistungen ohne Bauvorhaben (Reinigung, Personal, Veranstaltungen), Sportergebnisse und
Vereinsnachrichten."""

RELEVANCE = """Relevanz 0-100 = Wahrscheinlichkeit, dass hier ein Massivholzboden von Junckers gebraucht wird.
Hoch (70-100): konkretes Vorhaben vor der Bodenentscheidung (Beschluss, Planung, Wettbewerb,
Ausschreibung) mit großer Holzbodenfläche, z. B. Sporthalle, Wohnquartier mit Parkett, Hotel,
Konzertsaal. Mittel (40-69): Bodenart offen oder Projekt noch früh. Niedrig (<40): Boden schon
vergeben, kleiner Umfang oder Holzboden unwahrscheinlich."""


def label(segment: str) -> str:
    return SEGMENTS.get(segment, "")
