"""Interface components shared by the main and the settings window: buttons, inputs, menus,
progress, log.

Colors, sizes and spacing all come from the tokens in theme.py. Tk has no rounded corners or
transparency, so borders are plain 1px lines.
"""
import tkinter as tk

import theme as T
from i18n import retranslate, tr


def _ignore_if_destroyed(callback):
    """A variable's trace may fire after its widget is gone; ignore that TclError."""
    def run(*_):
        try:
            callback()
        except tk.TclError:
            pass
    return run


# ── Text styles ───────────────────────────────────────────────

_TEXT_STYLES = {
    "body": lambda: (T.ui(T.TEXT_BASE), T.FG_DEFAULT),
    "title": lambda: (T.ui(T.TEXT_2XL, bold=True), T.FG_DEFAULT),
    "label": lambda: (T.ui(T.TEXT_SM), T.FG_MUTED),
    "small": lambda: (T.ui(T.TEXT_SM), T.FG_MUTED),
    "caption": lambda: (T.ui(T.TEXT_XS), T.FG_SUBTLE),
    "code": lambda: (T.mono(T.TEXT_SM), T.FG_MUTED),
}


def Text(parent, text="", kind="body", textvariable=None, fg=None):
    font, color = _TEXT_STYLES[kind]()
    return tk.Label(
        parent, text=text, textvariable=textvariable, font=font, fg=fg or color,
        bg=parent.cget("bg"), anchor="w", bd=0, padx=0, pady=0,
    )


def FixedLabel(parent, text, width_px):
    """A field label with a fixed width in pixels."""
    box = tk.Frame(parent, width=width_px, bg=parent.cget("bg"))
    label = Text(box, text, "label")
    box.configure(height=label.winfo_reqheight())
    box.pack_propagate(False)
    label.pack(fill="both", expand=True)
    return box


# ── Button ────────────────────────────────────────────────────

class Button(tk.Label):
    """variant: primary | secondary | ghost | danger; size: sm | md | lg."""

    _SIZES = {"sm": (T.TEXT_SM, 10, 3), "md": (T.TEXT_BASE, 14, 5), "lg": (T.TEXT_MD, 20, 8)}

    def __init__(self, parent, text="", command=None, variant="secondary", size="md",
                 textvariable=None, disabled=False):
        font_px, padx, pady = self._SIZES[size]
        # For ghost and danger, "transparent" is the parent's color
        self._clear = parent.cget("bg")
        self._variant = variant
        self._command = command
        self._disabled = disabled
        self._hover = False
        self._pressed = False
        super().__init__(
            parent, text=text, textvariable=textvariable, font=T.ui(font_px), padx=padx, pady=pady,
            bd=0, highlightthickness=1, highlightcolor=T.ACCENT, takefocus=True,
        )
        self.bind("<Enter>", lambda _: self._set(hover=True))
        self.bind("<Leave>", lambda _: self._set(hover=False, pressed=False))
        self.bind("<ButtonPress-1>", lambda _: self._set(pressed=True))
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<space>", lambda _: self.invoke())
        self.bind("<Return>", lambda _: self.invoke())
        self._paint()

    def set_disabled(self, disabled: bool):
        self._disabled = disabled
        self._hover = self._pressed = False
        self._paint()

    def set_text(self, text: str):
        self.configure(text=text)

    def invoke(self):
        if not self._disabled and self._command:
            self._command()

    def _set(self, hover=None, pressed=None):
        if hover is not None:
            self._hover = hover
        if pressed is not None:
            self._pressed = pressed
        self._paint()

    def _release(self, _event):
        was_pressed = self._pressed
        self._set(pressed=False)
        if was_pressed and self._hover:
            self.invoke()

    def _colors(self):
        v = self._variant
        hover = self._hover and not self._disabled
        if self._disabled:
            return {
                "primary": (T.BG_SUBTLE, T.FG_SUBTLE, T.BORDER_DEFAULT),
                "secondary": (T.BG_OVERLAY, T.FG_SUBTLE, T.BORDER_DEFAULT),
                "ghost": (self._clear, T.FG_SUBTLE, self._clear),
                "danger": (self._clear, T.FG_SUBTLE, T.BORDER_DEFAULT),
            }[v]
        if v == "primary":
            fill = T.ACCENT_ACTIVE if self._pressed else T.ACCENT_HOVER if hover else T.ACCENT
            return fill, T.FG_ON_ACCENT, fill
        if v == "secondary":
            return (T.BG_SUBTLE if hover else T.BG_OVERLAY), T.FG_DEFAULT, T.BORDER_DEFAULT
        if v == "ghost":
            fill = T.BG_OVERLAY if hover else self._clear
            return fill, (T.FG_DEFAULT if hover else T.FG_MUTED), fill
        return (T.DANGER_BG if hover else self._clear), T.DANGER, T.DANGER_BORDER

    def _paint(self):
        fill, fg, border = self._colors()
        self.configure(
            bg=fill, fg=fg, highlightbackground=border,
            cursor="arrow" if self._disabled else "hand2",
        )


# ── TextInput ─────────────────────────────────────────────────

class TextInput(tk.Frame):
    """A single-line input. The placeholder is a Label on top, so it never becomes part of the
    value."""

    def __init__(self, parent, variable, placeholder="", width_px=None):
        super().__init__(
            parent, bg=T.BG_OVERLAY, highlightthickness=1,
            highlightbackground=T.BORDER_DEFAULT, highlightcolor=T.BORDER_DEFAULT,
        )
        font = T.ui(T.TEXT_BASE)
        self.entry = tk.Entry(
            self, textvariable=variable, font=font, bg=T.BG_OVERLAY, fg=T.FG_DEFAULT,
            insertbackground=T.FG_DEFAULT, relief="flat", bd=0, highlightthickness=0,
            selectbackground=T.ACCENT_BG,
            selectforeground=T.FG_DEFAULT,
        )
        if width_px:
            self.entry.configure(width=max(4, (width_px - 20) // font.measure("0")))
        self.entry.pack(fill="x", expand=not width_px, padx=9, pady=5)
        self._variable = variable
        self._placeholder = tk.Label(
            self, text=placeholder, font=font, fg=T.FG_SUBTLE, bg=T.BG_OVERLAY, bd=0,
            cursor="xterm",
        )
        self._placeholder.place(x=9, rely=0.5, anchor="w")
        self._placeholder.bind("<Button-1>", lambda _: self.entry.focus_set())
        variable.trace_add("write", _ignore_if_destroyed(self._sync_placeholder))
        self.entry.bind("<FocusIn>", lambda _: self.configure(highlightbackground=T.ACCENT))
        self.entry.bind(
            "<FocusOut>", lambda _: self.configure(highlightbackground=T.BORDER_DEFAULT))
        self._sync_placeholder()

    def _sync_placeholder(self):
        if self._variable.get():
            self._placeholder.place_forget()
        else:
            self._placeholder.place(x=9, rely=0.5, anchor="w")


class TextArea(tk.Frame):
    """A multi-line input, kept in sync with a StringVar; it can grow with the layout."""

    def __init__(self, parent, variable, placeholder=""):
        super().__init__(
            parent, bg=T.BG_OVERLAY, highlightthickness=1,
            highlightbackground=T.BORDER_DEFAULT, highlightcolor=T.BORDER_DEFAULT,
        )
        font = T.ui(T.TEXT_BASE)
        self.text = tk.Text(
            self, font=font, bg=T.BG_OVERLAY, fg=T.FG_DEFAULT, insertbackground=T.FG_DEFAULT,
            relief="flat", bd=0, highlightthickness=0, padx=9, pady=5, height=3, width=10,
            wrap="word", undo=True, selectbackground=T.ACCENT_BG, selectforeground=T.FG_DEFAULT,
        )
        scrollbar = _ThinScrollbar(self, self.text.yview, T.BG_OVERLAY)
        # A Canvas is tall by default and would stretch the whole input
        scrollbar.configure(height=1)
        self.text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self._variable = variable
        self._placeholder = tk.Label(
            self, text=placeholder, font=font, fg=T.FG_SUBTLE, bg=T.BG_OVERLAY, bd=0,
            cursor="xterm", justify="left",
        )
        self._placeholder.bind("<Button-1>", lambda _: self.text.focus_set())
        self.text.bind("<<Modified>>", self._on_modified)
        # Tab moves to the next field instead of typing a tab.
        self.text.bind("<Tab>", lambda _: self._move_focus(self.text.tk_focusNext()))
        self.text.bind("<Shift-Tab>", lambda _: self._move_focus(self.text.tk_focusPrev()))
        self.text.bind("<FocusIn>", lambda _: self.configure(highlightbackground=T.ACCENT))
        self.text.bind(
            "<FocusOut>", lambda _: self.configure(highlightbackground=T.BORDER_DEFAULT))
        variable.trace_add("write", _ignore_if_destroyed(self._from_variable))
        self._from_variable()
        self.text.edit_reset()  # Ctrl+Z should not undo the text loaded at the start
        self._sync_placeholder()

    @staticmethod
    def _move_focus(widget):
        widget.focus_set()
        return "break"

    def _content(self) -> str:
        return self.text.get("1.0", "end-1c")

    def _on_modified(self, _):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            if self._variable.get() != self._content():
                self._variable.set(self._content())
            self._sync_placeholder()

    def _from_variable(self):
        if self._variable.get() != self._content():
            self.text.delete("1.0", "end")
            self.text.insert("1.0", self._variable.get())
        self._sync_placeholder()

    def _sync_placeholder(self):
        if self._variable.get():
            self._placeholder.place_forget()
        else:
            self._placeholder.place(x=9, y=5)


# ── Select ────────────────────────────────────────────────────

class Select(tk.Frame):
    """A drop-down menu. options and variable hold the English source texts, translated when
    shown."""

    def __init__(self, parent, variable, options, width_px=100):
        font = T.ui(T.TEXT_BASE)
        super().__init__(
            parent, width=width_px, height=font.metrics("linespace") + 10, bg=T.BG_OVERLAY,
            highlightthickness=1, highlightbackground=T.BORDER_DEFAULT, highlightcolor=T.ACCENT,
            takefocus=True, cursor="hand2",
        )
        self.pack_propagate(False)
        self._variable = variable
        self._value = tk.Label(
            self, font=font, fg=T.FG_DEFAULT, bg=T.BG_OVERLAY, anchor="w", padx=8, bd=0)
        self._value.pack(side="left", fill="both", expand=True)
        self._arrow = tk.Label(
            self, text="▾", font=T.ui(T.TEXT_SM), fg=T.FG_MUTED, bg=T.BG_OVERLAY, padx=6, bd=0
        )
        self._arrow.pack(side="right", fill="y")
        self._menu = tk.Menu(
            self, tearoff=0, font=font, bg=T.BG_OVERLAY, fg=T.FG_DEFAULT,
            activebackground=T.BG_SUBTLE, activeforeground=T.FG_DEFAULT, bd=1, relief="flat",
        )
        self.set_options(options)
        variable.trace_add("write", _ignore_if_destroyed(self._show_value))
        self._show_value()
        for widget in (self, self._value, self._arrow):
            widget.bind("<Button-1>", self._open)
        for key in ("<space>", "<Return>", "<Down>"):
            self.bind(key, self._open)

    def set_options(self, options):
        self._menu.delete(0, "end")
        for option in options:
            self._menu.add_command(label=tr(option), command=lambda v=option: self._choose(v))

    def _show_value(self):
        self._value.configure(text=tr(self._variable.get()))

    def _choose(self, value):
        self._variable.set(value)

    def _open(self, _event=None):
        self.focus_set()
        try:
            self._menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())
        finally:
            self._menu.grab_release()


# ── Checkbox, RadioGroup ─────────────────────────────────────

class _Choice(tk.Frame):
    """What Checkbox and one RadioGroup option share: a 15px indicator and a text."""

    def __init__(self, parent, text, gap):
        bg = parent.cget("bg")
        super().__init__(
            parent, bg=bg, highlightthickness=1, highlightbackground=bg,
            highlightcolor=T.ACCENT, takefocus=True, cursor="hand2",
        )
        self.indicator = tk.Canvas(self, width=15, height=15, bg=bg, highlightthickness=0, bd=0)
        self.indicator.pack(side="left", padx=(1, gap))
        self.label = tk.Label(
            self, text=text, font=T.ui(T.TEXT_BASE), fg=T.FG_DEFAULT, bg=bg, bd=0)
        self.label.pack(side="left", padx=(0, 1))
        for widget in (self, self.indicator, self.label):
            widget.bind("<Button-1>", self._clicked)
        self.bind("<space>", self._clicked)

    def _clicked(self, _event=None):
        self.activate()

    def activate(self):
        raise NotImplementedError

    def _draw(self):
        raise NotImplementedError


class Checkbox(_Choice):
    def __init__(self, parent, text, variable):
        super().__init__(parent, text, gap=7)
        self._variable = variable
        variable.trace_add("write", _ignore_if_destroyed(self._draw))
        self._draw()

    def activate(self):
        self._variable.set(not self._variable.get())

    def _draw(self):
        checked = bool(self._variable.get())
        canvas = self.indicator
        canvas.delete("all")
        if checked:
            canvas.create_rectangle(1, 1, 14, 14, fill=T.ACCENT, outline=T.ACCENT, width=2)
            canvas.create_text(
                7.5, 8, text="✓", font=T.ui(10, bold=True), fill=T.FG_ON_ACCENT)
        else:
            canvas.create_rectangle(1, 1, 14, 14, fill=T.BG_OVERLAY,
                                    outline=T.BORDER_DEFAULT, width=2)


class _Radio(_Choice):
    def __init__(self, parent, text, variable, value, command):
        super().__init__(parent, text, gap=6)
        self._variable = variable
        self._value = value
        self._command = command
        variable.trace_add("write", _ignore_if_destroyed(self._draw))
        self._draw()

    def activate(self):
        if self._variable.get() != self._value:
            self._variable.set(self._value)
            if self._command:
                self._command()

    def _draw(self):
        selected = self._variable.get() == self._value
        canvas = self.indicator
        canvas.delete("all")
        canvas.create_oval(
            1, 1, 14, 14, fill=T.BG_OVERLAY, width=2,
            outline=T.ACCENT if selected else T.BORDER_DEFAULT,
        )
        if selected:
            canvas.create_oval(4, 4, 11, 11, outline="", fill=T.ACCENT)


class RadioGroup(tk.Frame):
    """options is a list of (value, label); value can be text or a bool, to suit the variable."""

    def __init__(self, parent, variable, options, command=None):
        super().__init__(parent, bg=parent.cget("bg"))
        for i, (value, label) in enumerate(options):
            radio = _Radio(self, label, variable, value, command)
            radio.pack(side="left", padx=(0 if i == 0 else 14, 0))


# ── NumberSpinner ─────────────────────────────────────────────

class NumberSpinner(tk.Frame):
    def __init__(self, parent, variable, minimum=1, maximum=10):
        super().__init__(
            parent, bg=T.BG_OVERLAY, highlightthickness=1, highlightbackground=T.BORDER_DEFAULT
        )
        self._variable = variable
        self._min, self._max = minimum, maximum
        self._value = tk.Label(
            self, textvariable=variable, font=T.mono(T.TEXT_BASE), fg=T.FG_DEFAULT,
            bg=T.BG_OVERLAY, width=3, padx=9, pady=4, bd=0,
        )
        self._value.pack(side="left")
        steps = tk.Frame(self, bg=T.BG_OVERLAY)
        steps.pack(side="left", fill="y")
        tk.Frame(steps, width=1, bg=T.BORDER_DEFAULT).pack(side="left", fill="y")
        column = tk.Frame(steps, bg=T.BG_OVERLAY)
        column.pack(side="left", fill="both", expand=True)
        self._step_button(column, "▲", +1)
        tk.Frame(column, height=1, bg=T.BORDER_DEFAULT).pack(fill="x")
        self._step_button(column, "▼", -1)

    def _step_button(self, parent, glyph, delta):
        button = tk.Label(
            parent, text=glyph, font=T.ui(9), fg=T.FG_MUTED, bg=T.BG_OVERLAY, padx=7, bd=0,
            cursor="hand2",
        )
        button.pack(fill="both", expand=True)
        button.bind("<Button-1>", lambda _: self._change_value(delta))

    def _change_value(self, delta):
        self._variable.set(max(self._min, min(self._max, self._variable.get() + delta)))


# ── SectionFrame ──────────────────────────────────────────────

class SectionFrame(tk.Frame):
    """A titled section (like Tkinter's LabelFrame), its title on the top border. Content goes in
    .body."""

    def __init__(self, parent, title):
        outer_bg = parent.cget("bg")
        super().__init__(parent, bg=outer_bg)
        legend = tk.Label(
            self, text=title, font=T.ui(T.TEXT_XS, bold=True), fg=T.FG_MUTED, bg=outer_bg,
            padx=6, bd=0,
        )
        half = legend.winfo_reqheight() // 2
        edge = tk.Frame(self, bg=T.BORDER_DEFAULT)
        edge.pack(fill="both", expand=True, pady=(half, 0))
        inner = tk.Frame(edge, bg=T.BG_ELEVATED)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        self.body = tk.Frame(inner, bg=T.BG_ELEVATED)
        self.body.pack(fill="both", expand=True, padx=14, pady=(half + 6, 14))
        legend.place(x=10, y=0)
        legend.lift()  # the title must be above the border line, or its lower half is covered


# ── LogPane ───────────────────────────────────────────────────

class _ThinScrollbar(tk.Canvas):
    """A thin 8px scrollbar; the ttk and native ones cannot use the token colors."""

    def __init__(self, parent, command, bg=None):
        super().__init__(parent, width=8, bg=bg or T.BG_INSET, highlightthickness=0, bd=0)
        self._command = command
        self._first, self._last = 0.0, 1.0
        self._grab = None
        self.bind("<Configure>", lambda _: self._redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", lambda _: setattr(self, "_grab", None))

    def set(self, first, last):
        self._first, self._last = float(first), float(last)
        self._redraw()

    def _bounds(self):
        height = self.winfo_height()
        top = self._first * height
        return top, max(self._last * height, top + 20)

    def _redraw(self):
        self.delete("thumb")
        if self._last - self._first < 1.0:
            top, bottom = self._bounds()
            self.create_rectangle(
                1, top, 7, bottom, fill=T.BG_SUBTLE, outline=T.BG_SUBTLE, tags="thumb"
            )

    def _press(self, event):
        top, bottom = self._bounds()
        if top <= event.y <= bottom:
            self._grab = event.y - top
        else:
            self._command("scroll", -1 if event.y < top else 1, "pages")

    def _motion(self, event):
        if self._grab is None:
            return
        span = self._last - self._first
        top = (event.y - self._grab) / self.winfo_height()
        self._command("moveto", max(0.0, min(top, 1 - span)))


class LogPane(tk.Frame):
    """The log and its footer (the log file name). StepProgress shows the state and progress."""

    EMPTY_TEXT = "Nothing has run yet..."

    @staticmethod
    def _line_colors():
        return {
            "normal": T.FG_DEFAULT, "ok": T.SUCCESS, "error": T.DANGER, "accent": T.WARNING,
            "dim": T.FG_SUBTLE,
        }

    def __init__(self, parent, body_lines=10):
        super().__init__(
            parent, bg=T.BG_ELEVATED, highlightthickness=1, highlightbackground=T.BORDER_DEFAULT
        )
        # The footer is packed first, so a smaller window squeezes the log itself.
        self._foot = tk.Label(
            self, font=T.mono(T.TEXT_XS), fg=T.FG_SUBTLE, bg=T.BG_ELEVATED, anchor="w",
            padx=12, pady=5, bd=0, text=" ",
        )
        self._foot.pack(side="bottom", fill="x")
        tk.Frame(self, height=1, bg=T.BORDER_DEFAULT).pack(side="bottom", fill="x")

        body = tk.Frame(self, bg=T.BG_INSET)
        body.pack(side="top", fill="both", expand=True)
        self.text = tk.Text(
            body, font=T.mono(T.TEXT_SM), bg=T.BG_INSET, fg=T.FG_DEFAULT, relief="flat", bd=0,
            highlightthickness=0, padx=14, pady=10, wrap="char", height=body_lines, width=10,
            state="disabled", spacing1=2, spacing3=3, selectbackground=T.ACCENT_BG,
            selectforeground=T.FG_DEFAULT, cursor="arrow",
        )
        scrollbar = _ThinScrollbar(body, self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.bind("<Button-1>", lambda _: self.text.focus_set())
        for kind, color in self._line_colors().items():
            self.text.tag_configure(kind, foreground=color)
        self.text.tag_configure("ts", foreground=T.FG_SUBTLE)
        self._empty = False
        self.entries = []
        self._footer_text = ""
        self.clear()

    def set_footer(self, text):
        self._footer_text = text
        self._foot.configure(text=text or " ")

    def clear(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", tr(self.EMPTY_TEXT), "dim")
        self.text.configure(state="disabled")
        self._empty = True
        self.entries = []

    def append(self, message, kind="normal", timestamp=None):
        self.append_many([(message, kind, timestamp)])

    def append_many(self, entries):
        """Write many lines but scroll once.

        Text.see makes Tk lay out all the content again, so calling it per line gets slower with
        every line (about 0.6 s for 300).
        """
        if not entries:
            return
        self.text.configure(state="normal")
        if self._empty:
            self.text.delete("1.0", "end")
            self._empty = False
        for message, kind, timestamp in entries:
            if timestamp:
                self.text.insert("end", f"[{timestamp}] ", "ts")
            self.text.insert("end", message + "\n", kind)
        self.text.see("end")
        self.text.configure(state="disabled")
        self.entries.extend(entries)

    # Changing the theme rebuilds the page; these two move the content to the new LogPane.
    def snapshot(self):
        return {"entries": list(self.entries), "footer": self._footer_text}

    def restore(self, saved):
        self.append_many(list(saved["entries"]))
        self.set_footer(saved["footer"])


# ── ModeSwitch ────────────────────────────────────────────────

class ModeSwitch(tk.Frame):
    """A segmented switch: bg-elevated with a 1px border; the selected part has bg-subtle and an
    accent border.

    options is a list of (value, label), one selected at a time as in RadioGroup. On the keyboard,
    ← and → move, Space or Enter selects.
    """

    def __init__(self, parent, variable, options):
        super().__init__(
            parent, bg=T.BG_ELEVATED, highlightthickness=1, highlightbackground=T.BORDER_DEFAULT
        )
        self._variable = variable
        self._disabled = False
        self._buttons = []
        last = len(options) - 1
        for i, (value, label) in enumerate(options):
            button = tk.Label(
                self, text=tr(label), padx=18, pady=6, bd=0, highlightthickness=1,
                highlightcolor=T.ACCENT, takefocus=True, cursor="hand2",
            )
            button.pack(side="left", padx=(4 if i == 0 else 2, 4 if i == last else 2), pady=4)
            button.bind("<Button-1>", lambda _, v=value: self._select(v))
            button.bind("<space>", lambda _, v=value: self._select(v))
            button.bind("<Return>", lambda _, v=value: self._select(v))
            button.bind("<Left>", lambda _, n=-1: self._move(n))
            button.bind("<Right>", lambda _, n=1: self._move(n))
            self._buttons.append((value, button))
        variable.trace_add("write", _ignore_if_destroyed(self._paint))
        self._paint()

    def set_disabled(self, disabled: bool):
        self._disabled = disabled
        self._paint()

    def _select(self, value):
        if self._disabled or self._variable.get() == value:
            return
        self._variable.set(value)

    def _move(self, step):
        values = [v for v, _ in self._buttons]
        index = values.index(self._variable.get()) + step
        if 0 <= index < len(values):
            self._select(values[index])
            self._buttons[index][1].focus_set()

    def _paint(self):
        current = self._variable.get()
        for value, button in self._buttons:
            selected = value == current
            button.configure(
                bg=T.BG_SUBTLE if selected else T.BG_ELEVATED,
                fg=T.FG_SUBTLE if self._disabled else T.FG_DEFAULT,
                highlightbackground=T.ACCENT if selected else T.BG_ELEVATED,
                font=T.ui(T.TEXT_BASE, bold=selected),
                cursor="arrow" if self._disabled else "hand2",
            )


# ── Disclosure ────────────────────────────────────────────────

class Disclosure(tk.Frame):
    """A section that opens and closes; on_toggle is called after each change, such as to refit the
    window."""

    def __init__(self, parent, title, on_toggle=None):
        bg = parent.cget("bg")
        super().__init__(parent, bg=bg)
        self._title = title
        self._opened = False
        self._on_toggle = on_toggle
        self._summary = tk.Label(
            self, font=T.ui(T.TEXT_SM), fg=T.FG_MUTED, bg=bg, anchor="w", pady=4, bd=0,
            highlightthickness=1, highlightbackground=bg, highlightcolor=T.ACCENT,
            takefocus=True, cursor="hand2",
        )
        self._summary.pack(fill="x")
        self.body = tk.Frame(self, bg=bg)
        self._summary.bind("<Button-1>", lambda _: self.toggle())
        self._summary.bind("<space>", lambda _: self.toggle())
        self._summary.bind("<Return>", lambda _: self.toggle())
        self._render()

    @property
    def opened(self) -> bool:
        return self._opened

    def toggle(self):
        self._opened = not self._opened
        self._render()
        if self._on_toggle:
            self._on_toggle()

    def set_opened(self, opened: bool):
        if opened != self._opened:
            self.toggle()

    def _render(self):
        self._summary.configure(text=f"{'▾' if self._opened else '▸'} {self._title}")
        if self._opened:
            self.body.pack(fill="both", expand=True, pady=(8, 0))
        else:
            self.body.pack_forget()


# ── StepProgress ──────────────────────────────────────────────

class StepProgress(tk.Frame):
    """The steps of a job (download → transcribe → translate), a message, the time and a
    bar.

    Each step is pending, active, done or error. The bar is solid when the active step has a
    percentage and sweeps back and forth when not. The raw log is in LogPane.
    """

    _GLYPHS = {"pending": "○", "active": "●", "done": "✓", "error": "✕"}

    def __init__(self, parent):
        super().__init__(
            parent, bg=T.BG_ELEVATED, highlightthickness=1, highlightbackground=T.BORDER_DEFAULT
        )
        top = tk.Frame(self, bg=T.BG_ELEVATED)
        top.pack(fill="x", padx=14, pady=(10, 8))
        self._row = tk.Frame(top, bg=T.BG_ELEVATED)
        self._row.pack(side="left")
        self._message = tk.Label(top, font=T.ui(T.TEXT_SM), bg=T.BG_ELEVATED, bd=0)
        self._message.pack(side="left")
        self._time = tk.Label(
            top, font=T.mono(T.TEXT_XS), fg=T.FG_SUBTLE, bg=T.BG_ELEVATED, bd=0)
        self._time.pack(side="right")
        self._track = tk.Canvas(self, height=6, bg=T.BG_INSET, highlightthickness=0, bd=0)
        self._track.pack(fill="x", padx=14, pady=(0, 12))
        self._track.bind("<Configure>", lambda _: self._draw_bar())
        self.bind("<Destroy>", self._cancel_anim)
        self._steps = []  # [key, label, state, percent]
        self._msg = ("", "idle")
        self._bar = ("idle", 0)
        self._sweep = 0
        self._anim = None
        self.set_message(tr("Idle"), "idle")

    def set_steps(self, steps):
        self._steps = [[key, label, "pending", None] for key, label in steps]
        self._render_steps()

    def active(self):
        return next((step[0] for step in self._steps if step[2] == "active"), None)

    def start_step(self, key):
        """Mark the steps before key as done and key as active.

        Unknown keys and steps backwards (the next playlist item starts downloading) are ignored,
        so progress only moves forward.
        """
        keys = [step[0] for step in self._steps]
        if key not in keys:
            return
        index = keys.index(key)
        current = self.active()
        if current is not None and keys.index(current) >= index:
            return
        for i, step in enumerate(self._steps):
            step[2] = "done" if i < index else "active" if i == index else step[2]
            if i == index:
                step[3] = None
        self._render_steps()
        self.set_bar("indeterminate")

    def set_percent(self, value):
        for step in self._steps:
            if step[2] == "active":
                step[3] = value
        self._render_steps()
        self.set_bar("determinate", value)

    def finish(self, state):
        """state: done (everything), error (the active step failed) or idle (cancelled; it goes
        back to pending)."""
        for step in self._steps:
            if state == "done":
                step[2] = "done"
            elif step[2] == "active":
                step[2] = "error" if state == "error" else "pending"
            step[3] = None
        self._render_steps()
        self.set_bar("done" if state == "done" else "idle")

    def _render_steps(self):
        for child in self._row.winfo_children():
            child.destroy()
        colors = {"pending": T.FG_SUBTLE, "active": T.FG_DEFAULT, "done": T.SUCCESS,
                  "error": T.DANGER}
        for key, label, state, percent in self._steps:
            text = f"{self._GLYPHS[state]} {label}"
            if state == "active" and percent is not None:
                text += f" {int(percent)}%"
            tk.Label(
                self._row, text=text, fg=colors[state], bg=T.BG_ELEVATED, bd=0,
                font=T.ui(T.TEXT_BASE, bold=state == "active"),
            ).pack(side="left", padx=(0, 16))

    def set_message(self, text, state="idle"):
        self._msg = (text, state)
        fg = {"idle": T.FG_MUTED, "running": T.FG_MUTED, "done": T.SUCCESS,
              "error": T.DANGER}[state]
        self._message.configure(text=text, fg=fg)

    def set_time(self, text):
        self._time.configure(text=text)

    # Bar: idle is empty, indeterminate sweeps, determinate follows the percentage, done is full
    # green.
    def set_bar(self, mode, value=0):
        self._bar = (mode, value)
        self._cancel_anim()
        if mode == "indeterminate":
            self._animate_step()
        else:
            self._draw_bar()

    def _cancel_anim(self, event=None):
        if event is not None and event.widget is not self:
            return
        if self._anim:
            self.after_cancel(self._anim)
            self._anim = None

    def _animate_step(self):
        self._sweep = (self._sweep + 6) % max(self._track.winfo_width() + 120, 1)
        self._draw_bar()
        self._anim = self.after(30, self._animate_step)

    def _draw_bar(self):
        mode, value = self._bar
        width = self._track.winfo_width()
        canvas = self._track
        canvas.delete("all")
        if mode == "done":
            canvas.create_rectangle(0, 0, width, 6, fill=T.SUCCESS, outline="")
        elif mode == "determinate":
            canvas.create_rectangle(0, 0, width * max(0, min(value, 100)) / 100, 6,
                                    fill=T.ACCENT, outline="")
        elif mode == "indeterminate":
            canvas.create_rectangle(self._sweep - 120, 0, self._sweep,
                                    6, fill=T.ACCENT, outline="")

    # Changing the theme rebuilds the page.
    def snapshot(self):
        return {"steps": [list(step) for step in self._steps], "message": self._msg,
                "bar": self._bar, "time": self._time.cget("text")}

    def restore(self, saved):
        self._steps = [[key, retranslate(label), *rest] for key, label, *rest in saved["steps"]]
        self._render_steps()
        text, state = saved["message"]
        self.set_message(retranslate(text), state)
        self.set_time(retranslate(saved["time"]))
        self.set_bar(*saved["bar"])


# ── StatusChip (environment state in the header) ──────────────

class StatusChip(tk.Label):
    """A clickable status label; state: idle | ok | warning | error."""

    def __init__(self, parent, command=None):
        super().__init__(
            parent, font=T.ui(T.TEXT_SM), padx=10, pady=3, bd=0, highlightthickness=1,
            takefocus=True,
        )
        self._command = command
        self.bind("<Button-1>", lambda _: self.invoke())
        self.bind("<space>", lambda _: self.invoke())
        self.bind("<Return>", lambda _: self.invoke())
        self.set("", "idle")

    def invoke(self):
        if self._command:
            self._command()

    def set(self, text, state="idle"):
        fill, fg, border = {
            "idle": (T.BG_OVERLAY, T.FG_MUTED, T.BORDER_DEFAULT),
            "ok": (T.SUCCESS_BG, T.SUCCESS, T.SUCCESS_BORDER),
            "warning": (T.WARNING_BG, T.WARNING, T.WARNING_BORDER),
            "error": (T.DANGER_BG, T.DANGER, T.DANGER_BORDER),
        }[state]
        self.configure(text=text, bg=fill, fg=fg, highlightbackground=border,
                       highlightcolor=T.ACCENT, cursor="hand2")
