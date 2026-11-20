"""Schemas the extraction step must fill."""
from typing import Literal

from pydantic import BaseModel, Field

from ..regions import COUNTRIES

Kind = Literal["neubau", "sanierung", "wettbewerb", "ausschreibung", "sonstiges"]
Stage = Literal["idee", "beschluss", "planung", "ausschreibung", "vergabe", "bau", "fertig", "unklar"]
CountryCode = Literal[tuple(COUNTRIES)]  # type: ignore[valid-type]


class ProjectFields(BaseModel):
    title: str = Field(description="Kurzer deutscher Projekttitel, z. B. 'Neubau Dreifeldhalle Gymnasium Musterstadt'")
    kind: Kind
    city: str = Field(description="Ort/Gemeinde, leer wenn unbekannt")
    region: str = Field(description="Bundesland/Bundesstaat/Provinz, leer wenn unbekannt")
    client_org: str = Field(description="Bauherr bzw. Auftraggeber, leer wenn unbekannt")
    architect: str = Field(description="Architekt oder Planer, leer wenn unbekannt")
    stage: Stage
    size: str = Field(description="Größe, z. B. 'Dreifeldhalle, ca. 1.215 m² Sportfläche', leer wenn unbekannt")
    budget: str = Field(description="Kosten mit Währung, leer wenn unbekannt")
    timeline: str = Field(description="Termine: Beschluss, Ausschreibung, Baubeginn, Fertigstellung; leer wenn unbekannt")
    summary: str = Field(description="2-4 Sätze auf Deutsch: was, wo, Stand, warum relevant für einen Hersteller von Holz-Sportböden")
    relevance: int = Field(description="0-100: Wahrscheinlichkeit, dass hier ein neuer Sportboden (Holz/Parkett) gebraucht wird")


class FoundProject(ProjectFields):
    source_urls: list[str] = Field(description="URLs aus der Liste der abgerufenen Quellen, die dieses Projekt belegen")


class FoundProjects(BaseModel):
    projects: list[FoundProject]


class AlertVerdict(BaseModel):
    index: int
    relevant: bool = Field(description="true nur bei einem konkreten Sporthallen-Bau- oder Sanierungsprojekt")
    country: CountryCode | Literal[""] = Field(description="ISO-Code, leer wenn das Land nicht in der Liste ist")
    project: ProjectFields | None = Field(description="nur ausfüllen, wenn relevant und Land in der Liste")


class AlertVerdicts(BaseModel):
    items: list[AlertVerdict]
