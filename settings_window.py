"""The settings window: options that rarely change (appearance, cookies, models, environment).

It is only another view of the App: controls are bound to the App's tk variables and buttons call
its methods. The App calls refresh() when its state changes (environment checked, model downloaded,
a job started or ended).
"""
import tkinter as tk

import theme as T
from i18n import tr
from widgets import (
    Button, FixedLabel, ModeSwitch, NumberSpinner, RadioGroup, SectionFrame, Select, Text,
)

TABS = [("general", "General"), ("download", "Download"), ("transcribe", "Transcribe"),
        ("system", "System")]


class SettingsWindow:
    def __init__(self, app, tab="general"):
        import gui  # avoids a circular import: gui only imports this module in open_settings
        self.gui = gui
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title(tr("Settings"))
        self.win.configure(bg=T.BG_BASE)
        self.win.transient(app.root)
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        outer = tk.Frame(self.win, bg=T.BG_BASE)
        outer.pack(fill="both", expand=True, padx=T.SPACE_5, pady=T.SPACE_5)
        self.tab_var = tk.StringVar(value=tab if tab in dict(TABS) else "general")
        ModeSwitch(outer, self.tab_var, TABS).pack(anchor="w", pady=(0, T.SPACE_4))
        self.pages = {key: tk.Frame(outer, bg=T.BG_BASE, width=560) for key, _ in TABS}
        self._build_general(self.pages["general"])
        self._build_download(self.pages["download"])
        self._build_transcribe(self.pages["transcribe"])
        self.system_page = self.pages["system"]
        self.tab_var.trace_add("write", lambda *_: self._show())
        self._show()
        self.refresh()
        self.win.update_idletasks()
        x = app.root.winfo_rootx() + 60
        y = app.root.winfo_rooty() + 60
        self.win.geometry(f"+{x}+{y}")

    def close(self):
        self.win.destroy()
        self.app.settings_window = None

    def _show(self):
        for page in self.pages.values():
            page.pack_forget()
        self.pages[self.tab_var.get()].pack(fill="both", expand=True)

    # ── Shared layout ─────────────────────────────────────────────

    @staticmethod
    def _section(parent, title):
        frame = SectionFrame(parent, title)
        frame.pack(fill="x", pady=(0, T.SPACE_3))
        return frame.body

    @staticmethod
    def _row(parent, label):
        row = tk.Frame(parent, bg=T.BG_ELEVATED)
        row.pack(fill="x", pady=(0, T.SPACE_2))
        FixedLabel(row, label, 112).pack(side="left")
        return row

    @staticmethod
    def _note(parent, text):
        note = Text(parent, text, "small")
        note.configure(justify="left")
        note.pack(fill="x", pady=(T.SPACE_1, 0))

    # ── Tabs ──────────────────────────────────────────────────────

    def _build_general(self, page):
        body = self._section(page, tr("Appearance"))
        row = self._row(body, tr("Theme"))
        self.theme_var = tk.StringVar(value=T.name)
        RadioGroup(
            row, self.theme_var, [("dark", tr("Dark")), ("light", tr("Light"))],
            command=lambda: self.app.set_theme(self.theme_var.get()),
        ).pack(side="left")
        row = self._row(body, tr("Language"))
        self.language_var = tk.StringVar(value=self.app.settings.ui_language)
        RadioGroup(
            row, self.language_var,
            [("auto", tr("Auto")), ("zh", tr("Chinese")), ("en", "English")],
            command=lambda: self.app.set_language(self.language_var.get()),
        ).pack(side="left")

        body = self._section(page, tr("Logs"))
        row = tk.Frame(body, bg=T.BG_ELEVATED)
        row.pack(fill="x")
        Text(row, tr("Job logs"), "small").pack(
            side="left", padx=(0, T.SPACE_4))
        Button(row, tr("Open logs folder"), self.app.open_logs, size="sm").pack(side="right")
        row = tk.Frame(body, bg=T.BG_ELEVATED)
        row.pack(fill="x", pady=(T.SPACE_2, 0))
        self.logs_hint = Text(row, "", "small")
        self.logs_hint.pack(side="left")
        self.clear_logs_btn = Button(row, tr("Clear logs"), self.app.clear_logs, size="sm")
        self.clear_logs_btn.pack(side="right")

    def _build_download(self, page):
        body = self._section(page, "Cookies")
        row = self._row(body, tr("Source"))
        Select(row, self.app.cookies_var, list(self.gui.COOKIE_LABELS.values()),
               width_px=160).pack(
            side="left", padx=(0, T.SPACE_3))
        self.cookie_file_btn = Button(row, tr("Choose file"), self.app.choose_cookies_file,
                                      size="sm")
        self.cookie_hint = Text(body, "", "small")
        self.cookie_hint.pack(fill="x", pady=(0, T.SPACE_1))

    def _build_transcribe(self, page):
        app = self.app
        body = self._section(page, tr("Model"))
        row = self._row(body, tr("Model"))
        Select(row, app.model_var, self.gui.MODEL_CHOICES, width_px=120).pack(
            side="left", padx=(0, T.SPACE_3))
        self.model_btn = Button(row, tr("Update model"), app.update_model, size="sm")
        self.model_btn.pack(side="right")
        self.model_hint = Text(row, "", "small")
        self.model_hint.pack(side="left", padx=(0, T.SPACE_3))
        self._note(body, tr("Updating deletes the old version."))

        body = self._section(page, tr("Translate"))
        row = self._row(body, tr("Translation model"))
        Select(row, app.translate_model_var, list(self.gui.TRANSLATOR_LABELS.values()),
               width_px=190).pack(side="left", padx=(0, T.SPACE_3))
        self.translator_btn = Button(row, tr("Download"), app.download_translator, size="sm")
        self.translator_hint = Text(row, "", "small")
        self.translator_hint.pack(side="left")
        self._note(body, tr("PLaMo 8B is reliable; Gemma is more natural but slower; PLaMo 2B "
                            "is fastest."))

        body = self._section(page, tr("Processing"))
        row = self._row(body, tr("Device"))
        Select(row, app.device_var, list(self.gui.DEVICE_LABELS.values()), width_px=120).pack(
            side="left", padx=(0, T.SPACE_3))
        self.gpu_hint = Text(row, "", "small")
        self.gpu_hint.pack(side="left")
        row = self._row(body, tr("Compute type"))
        self.compute_select = Select(
            row, app.compute_type_var, app.compute_choices(), width_px=130)
        self.compute_select.pack(side="left")
        row = self._row(body, "Beam Size")
        NumberSpinner(row, app.beam_size_var, 1, 10).pack(side="left")
        self._note(body, tr("Keep the defaults if unsure."))

    def _build_system(self, page):
        app, env, ytdlp = self.app, self.app.env, self.app.ytdlp_status
        busy = app.worker is not None

        installed = env is not None and env.state == "ok"
        body = self._section(page, tr("Environment"))
        row = tk.Frame(body, bg=T.BG_ELEVATED)
        row.pack(fill="x")
        if env is None:
            Text(row, tr("Checking…"), "small").pack(side="left")
        elif env.state == "missing":
            Text(row, tr("Not installed"), fg=T.WARNING).pack(side="left")
            Button(row, tr("Install"), lambda: app.install_environment(),
                   variant="primary", size="sm", disabled=busy).pack(side="right")
        else:
            text, color = ((tr("Installed"), T.SUCCESS) if installed
                           else (tr("Does not run"), T.DANGER))
            if installed and env.gpu:
                text += tr(" (NVIDIA card found)")
            Text(row, text, fg=color).pack(side="left")
            Button(row, tr("Reinstall"), lambda: app.install_environment(clean=True), size="sm",
                   variant="secondary" if installed else "primary", disabled=busy).pack(
                side="right")
        self._note(body, tr("The first installation downloads about 2 GB."))

        body = self._section(page, tr("yt-dlp (downloader)"))
        row = tk.Frame(body, bg=T.BG_ELEVATED)
        row.pack(fill="x")
        if not installed:
            Text(row, tr("Available after installation"), "small").pack(side="left")
        elif ytdlp is None:
            Text(row, tr("Checking the version…"), "small").pack(side="left")
        elif ytdlp.updatable:
            Text(row, tr("{current} → {installable} available", current=ytdlp.current,
                         installable=ytdlp.installable), fg=T.WARNING).pack(side="left")
            Button(row, tr("Update"), app.update_ytdlp, variant="primary", size="sm",
                   disabled=busy).pack(side="right")
        elif ytdlp.blocked_by_python:
            need = ytdlp.newest_requires.lstrip(">=")
            Text(row, tr("{current}; version {newest} needs Python {need}, this one is {python}",
                         current=ytdlp.current, newest=ytdlp.newest, need=need,
                         python=ytdlp.python), fg=T.WARNING).pack(side="left")
        elif ytdlp.current and ytdlp.current == ytdlp.newest:
            Text(row, tr("{current} (latest)", current=ytdlp.current), fg=T.SUCCESS).pack(
                side="left")
        else:
            Text(row, ytdlp.current or tr("Unknown version"), "small").pack(side="left")
            Button(row, tr("Update to latest"), app.update_ytdlp, size="sm", disabled=busy).pack(
                side="right")
        self._note(body, tr("If downloads fail, try updating first."))

        row = tk.Frame(page, bg=T.BG_BASE)
        row.pack(fill="x")
        if busy:
            Text(row, tr("Available when the current job ends"), "small").pack(side="left")
        Button(row, tr("Check again"), app.recheck_environment, variant="ghost", size="sm").pack(
            side="right")

    # ── Following the App's state ─────────────────────────────────

    def refresh(self):
        app = self.app
        text, color = app.cookie_status()
        self.cookie_hint.configure(text=text, fg=color)
        if app.cookies_code() == "file":
            self.cookie_file_btn.pack(side="right")
        else:
            self.cookie_file_btn.pack_forget()
        logs = self.gui.log_files()
        size = sum(path.stat().st_size for path in logs if path.exists())
        self.logs_hint.configure(
            text=tr("{count} log files ({size:.1f} MB)", count=len(logs), size=size / 1e6)
            if logs else tr("No log files"))
        self.clear_logs_btn.set_disabled(not logs)
        text, color = app.model_status()
        self.model_hint.configure(text=text, fg=color)
        cached = self.gui.is_model_cached(app.model_var.get())
        self.model_btn.set_text(tr("Update model") if cached else tr("Download model"))
        self.model_btn.set_disabled(app.worker is not None)
        text, color = app.translator_status()
        self.translator_hint.configure(text=text, fg=color)
        self.translator_btn.set_disabled(app.worker is not None)
        if self.gui.translator_files.is_installed(app.translator_code()):
            self.translator_btn.pack_forget()
        else:
            self.translator_btn.pack(side="right")
        self.compute_select.set_options(app.compute_choices())
        code = app.device_code()
        if code == "auto":
            self.gpu_hint.configure(
                text=tr("The GPU will be used") if app.gpu_available else tr(
                    "No NVIDIA card found; the CPU will be used"))
        else:
            self.gpu_hint.configure(text="")
        for child in self.system_page.winfo_children():
            child.destroy()
        self._build_system(self.system_page)
