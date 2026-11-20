"""One-time transfer from a desktop Hallenradar data folder to self-hosted web."""
from argparse import ArgumentParser
from contextlib import closing
import json
from os import environ
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

import hallenradar as radar
from hallenradar_crm import CRM, DB_NAME
from hallenradar_sharepoint import project_record, record_key
from web.server import LocalList


def export_records(folder):
    source = folder / "bestand.json"
    state = json.loads(source.read_text(encoding="utf-8-sig"))
    projects = []
    identities = {}
    for identity, original in state["projects"].items():
        project = radar.project_details(identity, original)
        identifier = project["projekt_id"] or radar.project_id(identity)
        project["projekt_id"] = identifier
        identities[identifier] = identity
        projects.append(project_record(identity, identifier, project, radar=True))
    crm = folder / DB_NAME
    if crm.is_file():
        with TemporaryDirectory() as directory:
            copy = Path(directory) / DB_NAME
            with closing(sqlite3.connect(crm.resolve().as_uri() + "?mode=ro", uri=True)) as existing:
                with closing(sqlite3.connect(copy)) as target:
                    existing.backup(target)
            store = CRM(copy)
            for identifier, (project, _, _) in store.leads().items():
                projects.append(project_record(identities.get(identifier, ""), identifier, project, radar=False))
            projects.extend(store.sync_activities())
    return {"format": "hallenradar-records-v1", "records": projects}


def import_records(database, document):
    if document["format"] != "hallenradar-records-v1" or not isinstance(document["records"], list):
        raise ValueError("Unbekanntes Importformat.")
    entries = [(record_key(record), record) for record in document["records"]]
    LocalList(database).add_many(entries)
    return len(entries)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    exporter = commands.add_parser("export")
    exporter.add_argument("folder", type=Path)
    commands.add_parser("import")
    args = parser.parse_args()
    if args.command == "export":
        print(json.dumps(export_records(args.folder), ensure_ascii=True))
    else:
        print(f"{import_records(environ['HALLENRADAR_DB'], json.load(sys.stdin))} Datensätze verarbeitet.")
