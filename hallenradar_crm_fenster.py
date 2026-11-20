"""Project selection and follow-up window."""
from datetime import date, datetime, timedelta
import os
import sqlite3
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
import webbrowser

from hallenradar_crm import DEFAULT_FOLLOWUP_DAYS, followup_status, read_projects
from hallenradar_design import ACCENT, BORDER, INK, SELECTED, SURFACE


TEXT = {
    "leads": ("CRM-Projekte", "CRM projects", "CRM-projekter"),
    "radar": ("Projekte auswählen", "Select projects", "Vælg projekter"),
    "add": ("Auswahl übernehmen", "Import selection", "Importér valgte"),
    "reload": ("Bestand aktualisieren", "Refresh from radar", "Opdatér fra radar"),
    "in_crm": ("Im CRM", "In CRM", "I CRM"),
    "status": ("CRM-Status", "CRM status", "CRM-status"),
    "followup": ("Wiedervorlage", "Follow-up", "Opfølgning"),
    "counts": ("Heute fällig: {due}   ·   Überfällig: {overdue}", "Due today: {due}   ·   Overdue: {overdue}", "Forfalder i dag: {due}   ·   Overskredet: {overdue}"),
    "new": ("Neu im CRM", "New in CRM", "Ny i CRM"),
    "waiting": ("Wartet auf Antwort", "Awaiting reply", "Afventer svar"),
    "due": ("Heute fällig", "Due today", "Forfalder i dag"),
    "overdue": ("Überfällig", "Overdue", "Overskredet"),
    "replied": ("Antwort erhalten", "Reply received", "Svar modtaget"),
    "closed": ("Abgeschlossen", "Completed", "Afsluttet"),
    "sent": ("E-Mail gesendet", "Email sent", "E-mail sendt"),
    "rescheduled": ("Wiedervorlage geplant", "Follow-up scheduled", "Opfølgning planlagt"),
    "draft": ("Erstkontakt entwerfen", "Draft first email", "Skriv første udkast"),
    "draft_followup": ("Nachfassen entwerfen", "Draft follow-up", "Skriv opfølgning"),
    "days": ("Wiedervorlage in Tagen", "Follow-up in days", "Opfølgning om antal dage"),
    "move": ("Termin setzen", "Set follow-up date", "Sæt opfølgningsdato"),
    "date_input": ("Datum eingeben (JJJJ-MM-TT)", "Enter date (YYYY-MM-DD)", "Indtast dato (ÅÅÅÅ-MM-DD)"),
    "date_error": ("Gib ein gültiges Datum ab heute ein.", "Enter a valid date from today onwards.", "Indtast en gyldig dato fra i dag."),
    "days_error": ("Gib 1 bis 365 Tage ein.", "Enter 1 to 365 days.", "Indtast 1 til 365 dage."),
    "missing_contact": ("Für dieses Projekt fehlt eine belegte E-Mail-Adresse.", "This project has no sourced email address.", "Projektet mangler en e-mailadresse med kilde."),
    "mail_error": ("Die Standard-Mail-App konnte nicht geöffnet werden.", "Could not open the default email app.", "Standardappen til e-mail kunne ikke åbnes."),
    "note": ("Notiz", "Note", "Notat"),
    "add_note": ("Notiz hinzufügen", "Add note", "Tilføj notat"),
    "history": ("Kontaktverlauf", "Contact history", "Kontakthistorik"),
    "empty_radar": ("Der Radarbestand ist leer.", "The radar list is empty.", "Der er ingen projekter i radaren."),
    "empty_crm": ("Wähle im Reiter „Projekte auswählen“ Projekte für das CRM aus.", "Select projects for the CRM in the “Select projects” tab.", "Vælg projekter til CRM i fanen »Vælg projekter«."),
    "selection": ("Mehrfachauswahl mit Umschalt oder ⌘ / Strg.", "Select multiple rows with Shift or ⌘ / Ctrl.", "Vælg flere rækker med Skift eller ⌘ / Ctrl."),
    "failed": ("CRM-Vorgang fehlgeschlagen.", "CRM operation failed.", "CRM-handlingen mislykkedes."),
}


class CRMWindow:
    def __init__(self, root, app, store, source, language, changed):
        self.app = app
        self.store = store
        self.source = source
        self.language = language
        self.changed = changed
        self.projects = {}
        self.leads = {}
        self.window = ttk.Frame(root, padding=(24, 20))
        panel = self.window
        header = ttk.Frame(panel)
        header.pack(fill="x", pady=(0, 12))
        ttk.Label(header, text="CRM", style="Title.TLabel").pack(side="left")
        self.summary = tk.StringVar(master=self.window)
        ttk.Label(header, textvariable=self.summary, style="Muted.TLabel").pack(side="right")
        self.tabs = ttk.Notebook(panel)
        self.tabs.pack(fill="both", expand=True)
        leads_tab = ttk.Frame(self.tabs, padding=8)
        radar_tab = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(leads_tab, text=self.tr("leads"))
        self.tabs.add(radar_tab, text=self.tr("radar"))

        radar_actions = ttk.Frame(radar_tab)
        radar_actions.pack(fill="x")
        self.add_button = ttk.Button(radar_actions, text=self.tr("add"), command=self.import_selection,
                                     style="Primary.TButton", state="disabled")
        self.add_button.pack(side="left", padx=(0, 6))
        ttk.Button(radar_actions, text=self.tr("reload"), command=self.reload).pack(side="left")
        self.radar_hint = tk.StringVar(master=self.window)
        ttk.Label(radar_tab, textvariable=self.radar_hint).pack(anchor="w", pady=6)
        self.radar_tree = self.tree(radar_tab, ("titel", "ort", "kontakt", "in_crm"), "extended", height=6)
        self.radar_details = self.details_widget(radar_tab)
        self.radar_tree.bind("<<TreeviewSelect>>", self.show_radar_details)

        self.leads_hint = tk.StringVar(master=self.window)
        ttk.Label(leads_tab, textvariable=self.leads_hint, wraplength=740).pack(anchor="w", pady=(0, 4))
        self.leads_tree = self.tree(leads_tab, ("titel", "ort", "status", "followup"), "browse", height=5)
        self.leads_tree.bind("<<TreeviewSelect>>", self.show_lead_details)
        self.leads_tree.tag_configure("overdue", foreground=ACCENT)
        self.leads_tree.tag_configure("due", foreground="#957018")
        mail_actions = ttk.Frame(leads_tab)
        mail_actions.pack(fill="x", pady=(8, 4))
        self.draft_buttons = [
            self.button(mail_actions, "draft", lambda: self.open_draft(False)),
            self.button(mail_actions, "draft_followup", lambda: self.open_draft(True)),
        ]
        send_actions = ttk.Frame(leads_tab)
        send_actions.pack(fill="x", pady=(0, 4))
        self.lead_buttons = [self.button(send_actions, "sent", self.sent, style="Primary.TButton")]
        status_actions = ttk.Frame(leads_tab)
        status_actions.pack(fill="x", pady=(0, 8))
        self.lead_buttons.extend([
            self.button(status_actions, "move", self.reschedule),
            self.button(status_actions, "replied", lambda: self.record("replied")),
            self.button(status_actions, "closed", lambda: self.record("closed")),
            self.button(status_actions, "add_note", self.add_note),
        ])
        ttk.Label(send_actions, text=self.tr("days"), style="Muted.TLabel").pack(side="left", padx=(4, 5))
        self.days = ttk.Spinbox(send_actions, from_=1, to=365, width=3)
        self.days.set(DEFAULT_FOLLOWUP_DAYS)
        self.days.pack(side="left")
        detail_tabs = ttk.Notebook(leads_tab)
        detail_tabs.pack(fill="both", expand=True)
        for label, attribute in (("history", "history_text"), ("titel", "lead_details")):
            frame = ttk.Frame(detail_tabs, padding=4)
            detail_tabs.add(frame, text=self.tr(label))
            setattr(self, attribute, self.details_widget(frame))
        self.rendered_day = date.today()
        self.reload()
        if not self.leads:
            self.tabs.select(radar_tab)
        self.timer = self.window.after(15_000, self.tick)
        self.window.bind("<Destroy>", self.cancel_timer)

    def tr(self, key, **values):
        if key in TEXT:
            return TEXT[key][tuple(self.app.LANGUAGES).index(self.language)].format(**values)
        return self.app.report_labels(self.language).get(key, key)

    def button(self, parent, key, command, *, style="TButton"):
        button = ttk.Button(parent, text=self.tr(key), command=command, style=style, state="disabled")
        button.pack(side="left", padx=(0, 5))
        return button

    def tree(self, parent, columns, mode, height):
        frame = ttk.Frame(parent)
        frame.pack(fill="x")
        tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode=mode, height=height)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        tree.pack(side="left", fill="x", expand=True)
        for field, width in zip(columns, (300, 125, 160, 110)):
            tree.heading(field, text=self.tr(field))
            tree.column(field, width=width, minwidth=65, stretch=field in {"titel", "kontakt"})
        return tree

    def details_widget(self, parent):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, pady=(4, 0))
        widget = tk.Text(frame, height=5, wrap="word", state="disabled", padx=12, pady=10, font="TkDefaultFont",
                         background=SURFACE, foreground=INK, relief="flat", highlightthickness=1,
                         highlightbackground=BORDER, selectbackground=SELECTED, selectforeground=INK)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=widget.yview)
        widget.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        widget.pack(side="left", fill="both", expand=True)
        return widget

    @staticmethod
    def write(widget, value):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def project_text(self, project):
        lines = []
        for field in dict.fromkeys(("projekt_id", "land", *self.app.FIELDS, "zuletzt_geprueft", *project)):
            value = project.get(field)
            if value:
                if field == "phase":
                    value = self.tr(value)
                lines.append(f"{self.tr(field)}\n{value}")
        return "\n\n".join(lines)

    def error(self, error):
        messagebox.showerror("CRM", f"{self.tr('failed')}\n\n{error}", parent=self.window)

    def reload(self):
        try:
            self.projects = read_projects(self.source, self.app)
            self.store.refresh_projects(self.projects)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)
        self.refresh()

    @staticmethod
    def set_rows(tree, rows):
        selected = tree.selection()
        existing = tree.get_children()
        tree.delete(*existing)
        for identifier, values, tag in rows:
            tree.insert("", "end", iid=identifier, values=values, tags=(tag,))
        tree.selection_set([identifier for identifier in selected if tree.exists(identifier)])

    def refresh(self, *, radar=True):
        try:
            self.leads = self.store.leads()
            self.rendered_day = date.today()
            due, overdue = self.store.due_counts(self.rendered_day)
        except (OSError, sqlite3.Error) as error:
            self.error(error)
            return
        self.summary.set(self.tr("counts", due=due, overdue=overdue))
        self.changed()
        if radar:
            self.radar_hint.set(self.tr("selection" if self.projects else "empty_radar"))
            self.set_rows(self.radar_tree, [
                (identifier, (p["titel"], p["ort"], p["kontakt"], self.tr("in_crm") if identifier in self.leads else ""), "")
                for identifier, p in sorted(self.projects.items(), key=lambda item: item[1]["titel"].casefold())
            ])
            self.show_radar_details()
        self.leads_hint.set("" if self.leads else self.tr("empty_crm"))
        ordered = sorted(self.leads.items(), key=lambda item: (
            item[1][2] or "9999-12-31", item[1][0]["titel"].casefold()
        ))
        rows = []
        for identifier, (project, status, due_date) in ordered:
            display = followup_status(due_date, status, self.rendered_day)
            rows.append((identifier, (project["titel"], project["ort"], self.tr(display), due_date or ""), display))
        self.set_rows(self.leads_tree, rows)
        self.show_lead_details()

    def tick(self):
        if date.today() != self.rendered_day:
            self.refresh(radar=False)
        self.timer = self.window.after(15_000, self.tick)

    def cancel_timer(self, event):
        if event.widget is self.window:
            self.window.after_cancel(self.timer)

    def show_radar_details(self, _event=None):
        selected = self.radar_tree.selection()
        self.add_button.configure(state="normal" if selected else "disabled")
        text = self.project_text(self.projects[selected[0]]) if selected else ""
        self.write(self.radar_details, text)

    def show_lead_details(self, _event=None):
        selected = self.leads_tree.selection()
        project = self.leads[selected[0]][0] if selected else None
        self.write(self.lead_details, self.project_text(project) if project else "")
        for button in self.lead_buttons:
            button.configure(state="normal" if selected else "disabled")
        for button in self.draft_buttons:
            button.configure(state="normal" if selected else "disabled")
        try:
            events = self.store.history(selected[0]) if selected else []
        except (OSError, sqlite3.Error) as error:
            self.error(error)
            return
        entries = []
        for recorded, kind, detail in events:
            stamp = datetime.fromisoformat(recorded.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
            suffix = f"  ·  {detail}" if detail else ""
            entries.append(f"{stamp}  ·  {self.tr(kind)}{suffix}")
        self.write(self.history_text, "\n\n".join(entries))

    def import_selection(self):
        selected = self.radar_tree.selection()
        if not selected:
            return
        try:
            self.projects = read_projects(self.source, self.app)
            self.store.import_projects({
                identifier: self.projects[identifier] for identifier in selected if identifier in self.projects
            })
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)
            return
        self.refresh()
        if self.leads_tree.exists(selected[0]):
            self.tabs.select(0)
            self.leads_tree.selection_set(selected[0])
            self.leads_tree.see(selected[0])

    def open_draft(self, followup):
        selected = self.leads_tree.selection()
        if not selected:
            return
        draft = self.app.email_draft(self.leads[selected[0]][0], self.language, followup=followup)
        if not draft:
            messagebox.showinfo("CRM", self.tr("missing_contact"), parent=self.window)
            return
        try:
            if sys.platform == "darwin":
                subprocess.run(["/usr/bin/open", draft], check=True, capture_output=True)
            elif os.name == "nt":
                os.startfile(draft)
            elif not webbrowser.open(draft):
                raise OSError
        except (OSError, subprocess.CalledProcessError):
            messagebox.showerror("CRM", self.tr("mail_error"), parent=self.window)

    def record(self, kind, **values):
        selected = self.leads_tree.selection()
        if not selected:
            return
        try:
            self.store.record(selected[0], kind, **values)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)
            return
        self.refresh(radar=False)

    def sent(self):
        try:
            days = int(self.days.get())
            if not 1 <= days <= 365:
                raise ValueError
        except ValueError:
            messagebox.showerror("CRM", self.tr("days_error"), parent=self.window)
            return
        self.record("sent", due=date.today() + timedelta(days=days))

    def reschedule(self):
        selected = self.leads_tree.selection()
        if not selected:
            return
        current = self.leads[selected[0]][2] or ""
        initial = max(current, date.today().isoformat())
        value = simpledialog.askstring(self.tr("move"), self.tr("date_input"), initialvalue=initial, parent=self.window)
        if value is None:
            return
        try:
            due = date.fromisoformat(value.strip())
            if due < date.today():
                raise ValueError
        except ValueError:
            messagebox.showerror("CRM", self.tr("date_error"), parent=self.window)
            return
        self.record("rescheduled", due=due)

    def add_note(self):
        note = simpledialog.askstring(self.tr("note"), self.tr("add_note"), parent=self.window)
        if note and note.strip():
            self.record("note", detail=note.strip())
