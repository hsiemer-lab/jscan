"""Schemas for the owner's assistant."""
from typing import Literal

from pydantic import BaseModel, Field

from ..search.models import ProjectFields, Stage

Channel = Literal["email", "telefon", "linkedin", "brief", "termin", "sonstiges"]


class DecisionMaker(BaseModel):
    name: str = Field(description="Name wie in der Quelle; leer, wenn nur die Funktion bekannt ist")
    salutation: str = Field(default="", description="Anrede für die persönliche Mail: 'Frau', 'Herr' (bzw. 'Sra.', 'Sr.') "
                            "nur wenn die Quelle oder ein eindeutiger Vorname es zeigt, sonst leer")
    role: str = Field(description="Funktion, z. B. 'Bürgermeister', 'Leiter Hochbauamt', 'Projektarchitekt'")
    organisation: str
    email: str = Field(description="nur wenn öffentlich in der Quelle genannt, sonst leer")
    phone: str = Field(description="nur wenn öffentlich in der Quelle genannt, sonst leer")
    source_url: str = Field(description="URL aus der Liste der abgerufenen Quellen, die diese Person/Funktion belegt")
    why: str = Field(description="Warum diese Person für die Entscheidung über den Sportboden wichtig ist")


class StrategyStep(BaseModel):
    order: int
    when: str = Field(description="Zeitpunkt, z. B. 'sofort', 'vor Ausschreibung Q2/2027', konkretes Datum")
    who: str = Field(description="Wen ansprechen (Funktion/Name)")
    channel: Channel
    action: str = Field(description="Was genau tun und mit welchem Argument")


class Draft(BaseModel):
    channel: Literal["email", "linkedin", "telefon"]
    recipient_name: str
    recipient_email: str = Field(description="nur öffentlich belegte Adresse, sonst leer")
    subject: str = Field(description="Betreff bei E-Mail, sonst leer")
    body: str = Field(description="Vollständiger Text in der Sprache des Empfängers; bei Telefon ein Gesprächsleitfaden")
    suggested_date: str = Field(description="Empfohlenes Versanddatum YYYY-MM-DD")


class Analysis(BaseModel):
    fit: str = Field(description="Passung für einen Holz-Sportboden (Hallentyp, Nutzung, Anforderungen)")
    opportunity: str = Field(description="Geschätzte Fläche und Auftragsgröße, soweit ableitbar")
    decision_timing: str = Field(description="Wann wird über den Boden entschieden (Planung/LV/Vergabe) und wer schreibt das LV")
    risks: str = Field(description="Risiken: Wettbewerb, Budget, politische Unsicherheit, bereits vergeben")
    open_questions: list[str]


class Dossier(BaseModel):
    verified: bool = Field(description="true, wenn das Projekt durch aktuelle Originalquellen belegt ist")
    confidence: int = Field(description="0-100")
    verification_note: str = Field(description="Was belegt ist, was nicht, und wie aktuell die Quellen sind")
    project: ProjectFields = Field(description="aktualisierte Projektdaten")
    analysis: Analysis
    decision_makers: list[DecisionMaker]
    strategy_summary: str = Field(description="Kernstrategie in 3-5 Sätzen")
    steps: list[StrategyStep]
    drafts: list[Draft] = Field(description="1-2 Entwürfe für den ersten Kontakt")


class FollowUp(BaseModel):
    news: str = Field(description="Was sich seit dem letzten Kontakt am Projekt geändert hat; leer, wenn nichts gefunden")
    stage: Stage
    recommendation: str = Field(description="Empfehlung für das Nachfassen in 2-3 Sätzen")
    draft: Draft


class ContactSearch(BaseModel):
    contacts: list[DecisionMaker] = Field(
        description="Ansprechpartner, wichtigste zuerst; mindestens die zuständige Stelle mit belegten Kontaktdaten")
    primary_index: int = Field(description="Index des besten Erstkontakts in contacts (0-basiert), -1 wenn keiner")
    note: str = Field(description="Kurz: warum dieser Erstkontakt, und was fehlt noch")
    architect_office: str = Field(default="", description="Name des beauftragten Architektur-/Planungsbüros, falls belegt, sonst leer")
    office_website: str = Field(default="", description="Website dieses Büros, falls gefunden, sonst leer")


class FirstMail(BaseModel):
    subject: str
    body: str = Field(description="Vollständiger E-Mail-Text inkl. Anrede und Grußformel, in der Sprache des Empfängers")
