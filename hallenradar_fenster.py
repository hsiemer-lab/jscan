"""Desktop window for the Junckers Hallenradar."""
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
from threading import Thread
import webbrowser

TEXT = {
    "language": ("Sprache", "Language", "Sprog"),
    "countries": ("Suchgebiet", "Search area", "Søgeområde"),
    "DE": ("Deutschland", "Germany", "Tyskland"),
    "AT": ("Österreich", "Austria", "Østrig"),
    "CH": ("Schweiz", "Switzerland", "Schweiz"),
    "Nord": ("Nord", "North", "Nord"),
    "West": ("West", "West", "Vest"),
    "Süd": ("Süd", "South", "Syd"),
    "Ost": ("Ost", "East", "Øst"),
    "West und Mitte": ("West und Mitte", "West and centre", "Vest og midt"),
    "Ost und Süd": ("Ost und Süd", "East and south", "Øst og syd"),
    "Deutschsprachige Schweiz": ("Deutschsprachige Schweiz", "German-speaking Switzerland", "Tysktalende Schweiz"),
    "FrenchItalianCH": (
        "Französisch- und italienischsprachige Schweiz",
        "French- and Italian-speaking Switzerland",
        "Fransk- og italiensktalende Schweiz",
    ),
    "broad": ("Breite regionale Suche", "Search by region", "Søg i de enkelte regioner"),
    "start": ("Recherche starten", "Start search", "Start søgning"),
    "open": ("Bericht öffnen", "Open report", "Åbn rapport"),
    "excel": ("Excel exportieren", "Export to Excel", "Eksportér til Excel"),
    "key": ("API-Schlüssel speichern", "Save API key", "Gem API-nøgle"),
    "key_input": ("Füge den OpenAI-API-Schlüssel ein.", "Paste your OpenAI API key.", "Indsæt din OpenAI API-nøgle."),
    "key_saved": ("API-Schlüssel gespeichert.", "API key saved.", "API-nøglen er gemt."),
    "key_invalid": ("Gib nur den Schlüssel ohne Leerzeichen ein.", "Enter only the key, with no spaces.", "Indtast kun nøglen uden mellemrum."),
    "key_missing": ("Speichere zuerst einen API-Schlüssel.", "Save an API key first.", "Gem først en API-nøgle."),
    "keyring": (
        "Der Schlüsselspeicher ist nicht verfügbar. Prüfe die Installation und entsperre den Schlüsselspeicher.",
        "The credential store is unavailable. Check the installation and unlock the store.",
        "Nøglelageret er ikke tilgængeligt. Kontrollér installationen, og lås lageret op.",
    ),
    "searching": ("Recherche läuft: {area}", "Searching: {area}", "Søger: {area}"),
    "preparing": ("Recherche wird vorbereitet …", "Preparing search …", "Forbereder søgningen …"),
    "translating": ("Bericht und Projektdaten werden übersetzt …", "Translating report and project data …", "Oversætter rapporten og projektdata …"),
    "ready": ("Bereit.", "Ready.", "Klar."),
    "done": ("Bericht bereit. {count} Projekte im Bestand.", "Report ready. {count} projects in the list.", "Rapporten er klar. {count} projekter på listen."),
    "partial": ("Recherche unvollständig. Details stehen im Bericht.", "Search incomplete. See the report for details.", "Søgningen er ikke fuldført. Se rapporten for detaljer."),
    "no_countries": ("Wähle mindestens ein Land aus.", "Select at least one country.", "Vælg mindst ét land."),
    "saved": ("Excel-Datei gespeichert: {path}", "Excel file saved: {path}", "Excel-filen er gemt: {path}"),
    "failed": ("Vorgang fehlgeschlagen.", "The operation failed.", "Handlingen mislykkedes."),
    "packages": ("Installiere die Pakete aus requirements.txt.", "Install the packages in requirements.txt.", "Installér pakkerne i requirements.txt."),
    "busy": ("Warte, bis der laufende Vorgang abgeschlossen ist.", "Wait for the current operation to finish.", "Vent, til den igangværende handling er færdig."),
    "report_path": ("Bericht: {path}", "Report: {path}", "Rapport: {path}"),
    "error_details": ("Technische Details: {details}", "Technical details: {details}", "Tekniske detaljer: {details}"),
    "excel_type": ("Excel-Arbeitsmappe", "Excel workbook", "Excel-projektmappe"),
    "radar": ("Radar", "Radar", "Radar"),
    "research": ("Sporthallen recherchieren", "Find sports halls", "Find sportshaller"),
    "reports": ("Berichte und Export", "Reports and export", "Rapporter og eksport"),
    "settings": ("Einstellungen", "Settings", "Indstillinger"),
    "pipeline": ("Wiedervorlagen", "Follow-ups", "Opfølgninger"),
    "no_due": ("Keine fälligen Wiedervorlagen", "No follow-ups due", "Ingen opfølgninger forfalder"),
    "open_crm": ("CRM öffnen", "Open CRM", "Åbn CRM"),
    "about": ("Über {name}", "About {name}", "Om {name}"),
    "sync": ("SharePoint abgleichen", "Sync with SharePoint", "Synkronisér med SharePoint"),
    "sync_running": ("SharePoint-Abgleich läuft …", "Syncing with SharePoint …", "Synkroniserer med SharePoint …"),
    "sync_done": ("SharePoint: {radar} Radarprojekte, {leads} CRM-Projekte.", "SharePoint: {radar} radar projects, {leads} CRM projects.", "SharePoint: {radar} radarprojekter, {leads} CRM-projekter."),
    "sync_config": ("SharePoint einrichten: sharepoint.json im Datenordner ablegen.", "Set up SharePoint by placing sharepoint.json in the data folder.", "Konfigurér SharePoint ved at lægge sharepoint.json i datamappen."),
}


def open_window(app, folder, initial_countries, initial_broad):
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, simpledialog, ttk
        from hallenradar_design import APP_NAME, CREDIT, apply_theme, set_macos_name
    except ImportError:
        print("Das Programmfenster benötigt Python mit Tkinter. / The desktop window requires Python with Tkinter.")
        return 1

    if sys.platform == "darwin" and tk.TkVersion < 8.6:
        print("Junckers Hallenradar benötigt auf dem Mac Tk 8.6 oder neuer. Bitte führe das aktualisierte Setup aus.")
        return 1
    try:
        set_macos_name()
        root = tk.Tk()
    except tk.TclError:
        print("Das Programmfenster konnte nicht geöffnet werden. / Could not open the desktop window.")
        return 1

    from datetime import date
    import sqlite3
    from hallenradar_crm import CRM, DB_NAME
    from hallenradar_crm_fenster import CRMWindow, TEXT as CRM_TEXT

    root.title(APP_NAME)
    root.tk.call("tk", "appname", APP_NAME)
    apply_theme(root)
    icon = Path(__file__).resolve().parent / "icons" / "Junckers Hallenradar.png"
    if icon.is_file():
        try:
            if os.name == "nt":
                root.iconbitmap(str(icon.with_suffix(".ico")))
            else:
                root.iconphoto(True, tk.PhotoImage(file=str(icon)))
        except tk.TclError:
            pass
    root.geometry("1130x790")
    root.minsize(1010, 695)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(2, weight=1)
    header = ttk.Frame(root, style="Header.TFrame", padding=(26, 12))
    header.grid(row=0, column=0, sticky="ew")
    header.columnconfigure(2, weight=1)
    ttk.Separator(root).grid(row=1, column=0, sticky="ew")
    content = ttk.Frame(root)
    content.grid(row=2, column=0, sticky="nsew")
    content.columnconfigure(0, weight=1)
    content.rowconfigure(0, weight=1)
    panel = ttk.Frame(content, padding=(30, 23))
    panel.grid(row=0, column=0, sticky="nsew")
    panel.columnconfigure(0, weight=3, uniform="cards")
    panel.columnconfigure(1, weight=2, uniform="cards")

    state_path = folder / "bestand.json"
    crm_path = folder / DB_NAME
    crm_window = None
    crm_store = None
    sharepoint_session = None
    model = os.environ.get("HALLENRADAR_MODELL", "gpt-6-astra")
    language_value = tk.StringVar(value=app.LANGUAGES["de"])
    country_values = {code: tk.BooleanVar(value=code in initial_countries) for code in app.COUNTRIES}
    broad = tk.BooleanVar(value=initial_broad)
    messages = SimpleQueue()
    busy = False

    def language():
        return next(code for code, name in app.LANGUAGES.items() if name == language_value.get())

    def tr(label, **values):
        return TEXT[label][tuple(app.LANGUAGES).index(language())].format(**values)

    def crm_summary():
        nonlocal crm_store
        try:
            if crm_store is None and crm_path.is_file():
                crm_store = CRM(crm_path)
            due, overdue = crm_store.due_counts(date.today()) if crm_store else (0, 0)
        except (OSError, sqlite3.Error):
            due, overdue = 0, 0
        index = tuple(app.LANGUAGES).index(language())
        count = CRM_TEXT["counts"][index].format(due=due, overdue=overdue)
        crm_button.configure(text=f"CRM  ({due + overdue})" if due or overdue else "CRM")
        reminder.set(count if due or overdue else tr("no_due"))

    def poll_crm():
        crm_summary()
        root.after(15_000, poll_crm)

    def show_crm():
        nonlocal crm_store, crm_window
        if crm_window is not None and crm_window.window.winfo_exists():
            crm_window.reload()
        else:
            try:
                crm_store = crm_store or CRM(crm_path)
                crm_window = CRMWindow(content, app, crm_store, state_path, language(), crm_summary)
            except (OSError, sqlite3.Error) as error:
                messagebox.showerror("CRM", f"{tr('failed')}\n\n{error}", parent=root)
                return
        crm_window.window.grid(row=0, column=0, sticky="nsew")
        crm_window.window.tkraise()
        radar_button.configure(style="Nav.TButton")
        crm_button.configure(style="NavActive.TButton")

    def show_radar():
        panel.tkraise()
        radar_button.configure(style="NavActive.TButton")
        crm_button.configure(style="Nav.TButton")

    def update_controls():
        for widget in (start, save_key, sync_button, broad_button, *country_buttons):
            widget.configure(state="disabled" if busy else "normal")
        for widget in (open_report, excel):
            widget.configure(state="normal" if not busy and state_path.is_file() else "disabled")
        picker.configure(state="disabled" if busy else "readonly")

    def start_sync(automatic=False):
        nonlocal busy
        from hallenradar_sharepoint import SharePoint, read_config, sign_in, sync
        from time import monotonic
        from urllib.error import HTTPError

        if busy or (automatic and (not sharepoint_session or sharepoint_session[2] <= monotonic())):
            return
        try:
            config = read_config(folder)
        except FileNotFoundError:
            status.set(tr("sync_config"))
            return
        except (OSError, ValueError, KeyError) as error:
            status.set(tr("failed") + " " + str(error))
            return
        if automatic and sharepoint_session[0] != config:
            return
        busy = True
        update_controls()
        status.set(tr("sync_running"))

        def work():
            nonlocal sharepoint_session
            try:
                if not sharepoint_session or sharepoint_session[0] != config or sharepoint_session[2] <= monotonic():
                    token, expires = sign_in(config)
                    sharepoint_session = (config, token, expires)
                messages.put(("synced", sync(folder, app, SharePoint(config, sharepoint_session[1]))))
            except (OSError, RuntimeError, ValueError, KeyError, sqlite3.Error) as error:
                if isinstance(error, HTTPError) and error.code in {401, 403}:
                    sharepoint_session = None
                messages.put(("error", str(error)))

        Thread(target=work, daemon=True).start()
        root.after(100, poll)

    def poll_sharepoint():
        start_sync(automatic=True)
        root.after(60_000, poll_sharepoint)

    def save():
        key = simpledialog.askstring(tr("key"), tr("key_input"), parent=root, show="*")
        if key is None:
            return
        key = key.strip()
        if not key or any(character.isspace() for character in key):
            status.set(tr("key_invalid"))
            return
        try:
            app.manage_key("speichern", key)
        except RuntimeError:
            status.set(tr("keyring"))
            return
        status.set(tr("key_saved"))

    def start_job(action, destination=None):
        nonlocal busy
        if busy:
            return
        selected = [code for code, selected in country_values.items() if selected.get()]
        if action == "search" and not selected:
            status.set(tr("no_countries"))
            return
        target = language()
        wide = broad.get()
        busy = True
        update_controls()
        status.set(tr("preparing" if action == "search" else "translating"))

        # Snapshot localized strings on the UI thread. Workers never read or update Tk.
        index = tuple(app.LANGUAGES).index(target)
        phrases = {name: choices[index] for name, choices in TEXT.items()}

        def key_for_worker():
            try:
                key = os.environ.get("OPENAI_API_KEY", "").strip() or app.manage_key("lesen")
            except RuntimeError:
                raise RuntimeError(phrases["keyring"]) from None
            if not key:
                raise RuntimeError(phrases["key_missing"])
            return key

        def work():
            try:
                if action == "search":
                    folder.mkdir(parents=True, exist_ok=True)
                    app.run(
                        folder, selected, key_for_worker(), model, broad=wide,
                        progress=lambda area: messages.put(("area", area)),
                    )
                    messages.put(("translating", None))
                original = json.loads(state_path.read_text(encoding="utf-8"))
                translated = app.translated_state(folder, original, target, key_for_worker, model)
                if action == "excel":
                    app.export_excel(destination, translated, target)
                else:
                    app.render(folder, translated, target)
                messages.put(("done", (action, destination, len(translated["projects"]), bool(original["errors"]))))
            except (ImportError, app.ZoneInfoNotFoundError):
                messages.put(("error", phrases["packages"]))
            except (OSError, RuntimeError, ValueError, KeyError) as error:
                # API error messages are filtered by the core before they reach the UI.
                messages.put(("error", str(error)))
        Thread(target=work, daemon=True).start()
        root.after(100, poll)

    def poll():
        nonlocal busy
        while True:
            try:
                kind, value = messages.get_nowait()
            except Empty:
                if busy:
                    root.after(100, poll)
                return
            if kind == "area":
                region, separator, places = value.partition(": ")
                name = next((code for code, name in app.COUNTRIES.items() if name == region), region)
                if name.startswith("Französisch- und italienischsprachige Schweiz"):
                    name = "FrenchItalianCH"
                area = (tr(name) if name in TEXT else region) + separator + places
                status.set(tr("searching", area=area))
            elif kind == "translating":
                status.set(tr("translating"))
            else:
                busy = False
                update_controls()
                if kind == "error":
                    status.set(tr("failed") + " " + tr("error_details", details=value))
                    return
                if kind == "synced":
                    radar_count, crm_count = value
                    if crm_window is not None:
                        crm_window.reload()
                    crm_summary()
                    status.set(tr("sync_done", radar=radar_count, leads=crm_count))
                    return
                action, path, count, incomplete = value
                if action == "search" and crm_window is not None and crm_window.window.winfo_exists():
                    crm_window.reload()
                if action == "excel":
                    status.set(tr("saved", path=path))
                else:
                    status.set(tr("partial") if incomplete else tr("done", count=count))
                    if action == "open":
                        report = app.report_path(folder, language()).resolve()
                        if not webbrowser.open(report.as_uri()):
                            status.set(tr("report_path", path=report))
                return

    def choose_excel():
        name = filedialog.asksaveasfilename(
            parent=root, title=tr("excel"), defaultextension=".xlsx",
            initialfile=f"Junckers Hallenradar - {language()}.xlsx",
            filetypes=[(tr("excel_type"), "*.xlsx")],
        )
        if name:
            start_job("excel", Path(name))

    def change_language(_event=None):
        nonlocal crm_window
        if crm_window is not None:
            crm_window.window.destroy()
            crm_window = None
        for widget, label in labels:
            widget.configure(text=tr(label))
        status.set(tr("ready"))
        crm_summary()
        if state_path.is_file():
            start_job("translate")

    def close():
        if busy:
            status.set(tr("busy"))
        else:
            root.destroy()

    logo = tk.PhotoImage(master=root, file=str(icon.with_name("Junckers Logo.png"))).subsample(2)
    logo_label = ttk.Label(header, image=logo, style="Brand.TLabel")
    logo_label.grid(row=0, column=0, sticky="w", padx=(0, 18))
    ttk.Label(header, text="Hallenradar", style="Brand.TLabel").grid(row=0, column=1, sticky="w")
    radar_button = ttk.Button(header, style="NavActive.TButton", command=show_radar, width=10)
    radar_button.grid(row=0, column=3, padx=(0, 6))
    crm_button = ttk.Button(header, text="CRM", style="Nav.TButton", command=show_crm, width=10)
    crm_button.grid(row=0, column=4)
    footer = ttk.Frame(root, style="Footer.TFrame", padding=(26, 9))
    footer.grid(row=3, column=0, sticky="ew")
    ttk.Label(footer, text=CREDIT, style="Credit.TLabel").pack(anchor="w")

    heading = ttk.Label(panel, style="Title.TLabel")
    heading.grid(row=0, column=0, sticky="w", pady=(0, 20))

    def card(row, column, span=1):
        frame = ttk.Frame(panel, style="Card.TFrame", padding=18)
        frame.grid(row=row, column=column, columnspan=span, sticky="nsew",
                   padx=(0, 14) if span == 1 and column == 0 else 0, pady=(0, 14))
        return frame

    research_card = card(1, 0)
    research_title = ttk.Label(research_card, style="CardTitle.TLabel")
    research_title.pack(anchor="w", pady=(0, 12))
    area_label = ttk.Label(research_card, style="CardMuted.TLabel")
    area_label.pack(anchor="w")
    country_group = ttk.Frame(research_card, style="Card.TFrame", borderwidth=0, relief="flat")
    country_group.pack(anchor="w", pady=(3, 7))
    country_buttons = [ttk.Checkbutton(country_group, variable=value, style="Card.TCheckbutton") for value in country_values.values()]
    for button in country_buttons:
        button.pack(side="left", padx=(0, 12))
    broad_button = ttk.Checkbutton(research_card, variable=broad, style="Card.TCheckbutton")
    broad_button.pack(anchor="w", pady=(0, 14))
    start = ttk.Button(research_card, command=lambda: start_job("search"), style="Primary.TButton")
    start.pack(anchor="w")

    reminder_card = card(1, 1)
    pipeline = ttk.Label(reminder_card, style="CardTitle.TLabel")
    pipeline.pack(anchor="w", pady=(0, 10))
    reminder = tk.StringVar()
    ttk.Label(reminder_card, textvariable=reminder, style="CardMuted.TLabel", wraplength=240).pack(anchor="w", pady=(0, 14))
    open_crm = ttk.Button(reminder_card, command=show_crm)
    open_crm.pack(anchor="w")
    sync_button = ttk.Button(reminder_card, command=start_sync)
    sync_button.pack(anchor="w", pady=(8, 0))

    reports_card = card(2, 0)
    reports_title = ttk.Label(reports_card, style="CardTitle.TLabel")
    reports_title.pack(anchor="w", pady=(0, 12))
    open_report = ttk.Button(reports_card, command=lambda: start_job("open"))
    excel = ttk.Button(reports_card, command=choose_excel)
    for button in (open_report, excel):
        button.pack(side="left", anchor="nw", padx=(0, 8))

    settings_card = card(2, 1)
    settings_title = ttk.Label(settings_card, style="CardTitle.TLabel")
    settings_title.pack(anchor="w", pady=(0, 10))
    language_label = ttk.Label(settings_card, style="CardMuted.TLabel")
    language_label.pack(anchor="w")
    picker = ttk.Combobox(settings_card, textvariable=language_value, values=list(app.LANGUAGES.values()), width=12)
    picker.pack(anchor="w", pady=(3, 10))
    picker.bind("<<ComboboxSelected>>", change_language)
    save_key = ttk.Button(settings_card, command=save)
    save_key.pack(anchor="w")

    status = tk.StringVar()
    ttk.Label(panel, textvariable=status, style="Muted.TLabel", wraplength=715).grid(row=3, column=0, columnspan=2, sticky="w")
    labels = [
        (heading, "radar"), (radar_button, "radar"), (research_title, "research"),
        (pipeline, "pipeline"), (reports_title, "reports"), (settings_title, "settings"),
        (open_crm, "open_crm"), (sync_button, "sync"), (language_label, "language"), (area_label, "countries"), (broad_button, "broad"),
        (start, "start"), (open_report, "open"), (excel, "excel"), (save_key, "key"),
        *zip(country_buttons, app.COUNTRIES),
    ]
    for widget, label in labels:
        widget.configure(text=tr(label))
    status.set(tr("ready"))
    update_controls()
    poll_crm()
    root.after(60_000, poll_sharepoint)
    if sys.platform == "darwin":
        def about():
            messagebox.showinfo(tr("about", name=APP_NAME), f"{APP_NAME}\n{CREDIT}", parent=root)

        root.createcommand("tk::mac::standardAboutPanel", about)
        root.createcommand("tk::mac::Quit", close)
    root.protocol("WM_DELETE_WINDOW", close)
    root.mainloop()
    return 0
