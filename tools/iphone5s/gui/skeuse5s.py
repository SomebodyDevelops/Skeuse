#!/usr/bin/env python3
# Skeuse - iOS 6.1.4 on iPhone 5s (A7): the window. Start it with launch.sh, or launch.sh --demo for a try without a phone.
# Copyright (C) 2026  KiwiOnGit
# SPDX-License-Identifier: GPL-2.0-or-later
# The look, the dialogs and the DFU countdown come from Skeuse Manager (github.com/KiwiOnGit/SkeuseManager), GPL-2.0-or-later.
import datetime, os, queue, sys, threading
import tkinter as tk
from tkinter import filedialog, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import work5s as W

NAME = "Skeuse 5s"
BG, CARD, SIDE = "#f4f5f8", "#ffffff", "#1d2029"
INK, MUTED, LINE = "#1c2030", "#6b7184", "#e3e6ee"
ACCENT, OK, WARN, NOTE = "#3d7cf5", "#27ae60", "#e5484d", "#ffd84d"
SIDE_INK, SIDE_MUTED, SIDE_LINE = "#f2f4fa", "#8b92a8", "#3a4054"


def font(size, weight="normal"):
    return ("Helvetica Neue" if W.MAC else "DejaVu Sans", size, weight)


def label(parent, text="", size=12, color=MUTED, weight="normal", bg=None, wrap=0, **k):
    return tk.Label(parent, text=text, font=font(size, weight), bg=bg or parent["bg"], fg=color, anchor="w", justify="left", wraplength=wrap, **k)


def button(parent, text, command, kind="Quiet"):
    return ttk.Button(parent, text=text, style=kind + ".TButton", command=command)


class Dialog(tk.Toplevel):
    """The card used for every question."""
    def __init__(self, app, title, width=470):
        super().__init__(app, bg=CARD)
        self.app, self.width, self.result = app, width, None
        self.title(NAME)
        self.resizable(False, False)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", lambda: self.done(None))
        self.body = tk.Frame(self, bg=CARD, padx=28, pady=24)
        self.body.pack(fill="both", expand=True)
        label(self.body, title, 17, INK, "bold", wrap=width - 60).pack(fill="x")

    def text(self, t):
        label(self.body, t, 12, wrap=self.width - 60).pack(fill="x", pady=(10, 0))

    def buttons(self, *items):
        """(text, value, kind), the main one last."""
        row = tk.Frame(self.body, bg=CARD)
        row.pack(fill="x", pady=(22, 0))
        for text, value, kind in reversed(items):
            button(row, text, lambda v=value: self.done(v), kind).pack(side="right", padx=(8, 0))
        return row

    def done(self, v):
        self.result = v
        self.grab_release()
        self.destroy()

    def show(self):
        self.update_idletasks()
        w, h, app = self.winfo_reqwidth(), self.winfo_reqheight(), self.app
        x = app.winfo_rootx() + (app.winfo_width() - w) // 2
        y = app.winfo_rooty() + max(40, (app.winfo_height() - h) // 3)
        self.geometry(f"+{max(12, min(x, self.winfo_screenwidth() - w - 12))}+{max(28, min(y, self.winfo_screenheight() - h - 48))}")
        self.wait_visibility()
        self.grab_set()
        self.focus_set()
        self.wait_window(self)
        return self.result


class Dfu(Dialog):
    """Counts the seconds for the buttons and stops as soon as the phone is in DFU mode."""
    PARTS = [(10, "Hold the POWER button (top) and the HOME button", "Hold both together. The screen goes black."),
             (10, "Let go of POWER, keep holding HOME", "The screen stays black.")]

    def __init__(self, app, back, again):
        super().__init__(app, "Put the iPhone into DFU mode", 500)
        self.back, self.alive, self.after_id = back, True, None
        self.text("1. Connect the iPhone 5s to this computer. A USB-A cable works best: many USB-C cables don't work in DFU mode.\n"
                  "2. Find the POWER button on the top edge and the round HOME button.\n\n"
                  "Press Start, then follow the countdown.")
        self.buttons(("Cancel", "cancel", "Quiet"), ("Start", "start", "Accent"))

    def done(self, v):
        if v == "start":
            return self.begin()
        self.alive = False
        if self.after_id:
            self.after_cancel(self.after_id)
        super().done(v or "cancel")

    def clear(self):
        for w in self.body.winfo_children()[1:]:
            w.destroy()

    def begin(self):
        self.clear()
        self.part = tk.Label(self.body, font=font(15, "bold"), bg=CARD, fg=INK, wraplength=440, width=42, justify="center")
        self.part.pack(pady=(14, 0))
        self.cv = tk.Canvas(self.body, width=180, height=180, bg=CARD, highlightthickness=0)
        self.cv.pack(pady=6)
        self.hint = tk.Label(self.body, font=font(12), bg=CARD, fg=MUTED)
        self.hint.pack()
        row = tk.Frame(self.body, bg=CARD)
        row.pack(pady=(14, 0))
        button(row, "Start over", self.begin_again).pack(side="left", padx=6)
        button(row, "Cancel", lambda: self.done("cancel")).pack(side="left", padx=6)
        self.i, self.left, self.held = 0, self.PARTS[0][0], 0
        self.tick()

    def begin_again(self):
        self.after_cancel(self.after_id)
        self.begin()

    def draw(self, frac, text):
        c = self.cv
        c.delete("all")
        c.create_oval(10, 10, 170, 170, outline=LINE, width=10)
        c.create_arc(10, 10, 170, 170, start=90, extent=-359.9 * frac, style="arc", outline=ACCENT, width=10)
        c.create_text(90, 90, text=text, font=font(44, "bold"), fill=INK)

    def tick(self):
        if not self.alive:
            return
        self.back.dfu_hint(self.held)
        if self.held >= 10 and self.app.phone_mode() == "DFU":   # there already: stop counting
            return self.done("ok")
        total, title, hint = self.PARTS[min(self.i, 1)]
        if self.i < 2:
            self.part.config(text=f"{self.i + 1}.  {title}")
            self.hint.config(text=hint)
            self.draw(1 - self.left / total, str(self.left))
        else:
            self.part.config(text="Release the HOME button")
            self.hint.config(text="Looking for the phone...")
            self.draw(1, "✓")
        self.left -= 1
        self.held += 1
        if self.left < 0:
            self.i += 1
            self.left = self.PARTS[1][0] - 1 if self.i == 1 else 8
            if self.i > 2:
                return self.failed()
        self.after_id = self.after(1000, self.tick)

    def failed(self):
        self.clear()
        self.text("The phone is not in DFU mode. That is common on the first try.\n\n"
                  "•  Apple logo: POWER was held too long.\n"
                  "•  “Connect to iTunes” or a cable: HOME was released too early.\n"
                  "•  Black screen, but not found: try another cable or USB port.")
        self.buttons(("Cancel", "cancel", "Quiet"), ("Try again", "start", "Accent"))


class App(tk.Tk):
    def __init__(self, demo, where=None):
        super().__init__()
        self.where = where
        self.state5 = W.State(os.path.join(W.WORK, "window.json"))
        self.back = W.Real(self.state5)
        self.q, self.pipe, self.logf, self.busy_writing = queue.Queue(), None, None, False
        self.title(NAME)
        w, h = min(1000, self.winfo_screenwidth() - 60), min(800, self.winfo_screenheight() - 90)
        self.geometry(f"{w}x{h}")
        self.minsize(min(880, w), min(760, h))
        self.configure(bg=BG)
        try:
            self.icon = tk.PhotoImage(file=os.path.join(W.HERE, "icon.png"))
            self.logo = tk.PhotoImage(file=os.path.join(W.HERE, "icon_small.png"))
            self.iconphoto(True, self.icon)
        except tk.TclError:
            self.logo = None
        self.style()
        self.build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.pages = []
        self.mode_seen, self.mode_asked = "", False
        self.set_demo(demo)
        self.after(40, self.pump)

    # ------------------------------------------------------------ look
    def style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        for kind, bg, on, off, fg, weight in (("Accent", ACCENT, "#2f6be0", "#b9c6e6", "white", "bold"), ("Danger", WARN, "#cc383d", "#e8a5a7", "white", "bold"),
                                              ("Quiet", "#e9ecf4", "#dce1ee", "#f0f2f7", INK, "normal")):
            s.configure(kind + ".TButton", background=bg, foreground=fg, borderwidth=0, focusthickness=0, padding=(16, 9), font=font(12, weight))
            s.map(kind + ".TButton", background=[("disabled", off), ("active", on)], foreground=[("disabled", "white" if fg == "white" else MUTED)])
        s.configure("Bar.Horizontal.TProgressbar", troughcolor=LINE, background=ACCENT, borderwidth=0, thickness=10, lightcolor=ACCENT, darkcolor=ACCENT)

    def build(self):
        side = tk.Frame(self, bg=SIDE, width=310)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        if self.logo:
            tk.Label(side, image=self.logo, bg=SIDE).pack(anchor="w", padx=28, pady=(28, 0))
        label(side, NAME, 20, SIDE_INK, "bold").pack(fill="x", padx=28, pady=(10, 0))
        self.steps = W.STEPS
        self.demo_tag = tk.Label(side, text=" DEMO: no phone is touched ", font=font(11, "bold"), bg=NOTE, fg="#3a2f00")
        self.steps_cv = tk.Canvas(side, bg=SIDE, highlightthickness=0, width=310)
        self.steps_cv.pack(fill="both", expand=True, pady=(22, 10))
        self.cur = -1

        self.main = main = tk.Frame(self, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        foot = tk.Frame(main, bg=BG)
        foot.pack(side="bottom", fill="x")
        self.over = label(main, "", 11, ACCENT, "bold")
        self.over.pack(fill="x", padx=36, pady=(30, 0))
        self.head = label(main, "", 25, INK, "bold")
        self.head.pack(fill="x", padx=36)
        self.sub_lbl = label(main, "", 13)
        self.sub_lbl.pack(fill="x", padx=36, pady=(4, 0))
        self.area = tk.Frame(main, bg=BG)       # what belongs to the current page
        self.area.pack(fill="x", padx=36, pady=(16, 0))
        for lbl in (self.head, self.sub_lbl):
            lbl.bind("<Configure>", lambda e: e.widget.config(wraplength=max(200, e.width - 4)))
        self.det_btn = label(foot, "Show details ▸", 11, cursor="hand2")
        self.det_btn.pack(fill="x", padx=36, pady=(14, 14))
        self.det_btn.bind("<Button-1>", lambda e: self.toggle_details())
        self.details = tk.Text(foot, height=9, font=("Menlo" if W.MAC else "DejaVu Sans Mono", 10), bg="#14161d", fg="#cdd3e4", relief="flat",
                               padx=10, pady=8, state="disabled", wrap="word", highlightthickness=0)

    def draw_steps(self):
        c, y = self.steps_cv, 8
        c.delete("all")
        for i, (_, title, desc, _) in enumerate(self.steps):
            done, active = i < self.cur, i == self.cur
            col = OK if done else ACCENT if active else SIDE_LINE
            c.create_oval(28, y, 56, y + 28, fill=col if done or active else SIDE, outline=col, width=2)
            c.create_text(42, y + 14, text="✓" if done else str(i + 1), fill="white" if done or active else SIDE_MUTED, font=font(12, "bold"))
            c.create_text(70, y + 6, text=title, anchor="w", fill=SIDE_INK if done or active else SIDE_MUTED, font=font(13, "bold" if active else "normal"))
            c.create_text(70, y + 25, text=desc, anchor="w", fill=SIDE_MUTED, font=font(10))
            if i < len(self.steps) - 1:
                c.create_line(42, y + 32, 42, y + 56, fill=OK if done else SIDE_LINE, width=2)
            y += 64

    def toggle_details(self):
        if self.details.winfo_manager():
            self.details.pack_forget()
            self.det_btn.config(text="Show details ▸")
        else:
            self.details.pack(fill="x", padx=36, pady=(0, 24))
            self.det_btn.config(text="Hide details ▾")

    # ------------------------------------------------------------ pages
    def page(self, over, head, sub):
        for w in self.area.winfo_children():
            w.destroy()
        self.over.config(text=over)
        self.head.config(text=head)
        self.sub_lbl.config(text=sub)

    def page_text(self, head, sub):
        self.head.config(text=head)
        self.sub_lbl.config(text=sub)

    def box(self, title):
        f = tk.Frame(self.area, bg=CARD, padx=20, pady=14, highlightbackground=LINE, highlightthickness=1)
        f.pack(fill="x", pady=(0, 14))
        label(f, title, 14, INK, "bold").pack(fill="x")
        return f

    def note(self, parent, text):
        n = label(parent, text, 11)
        n.pack(fill="x", pady=(4, 0))
        n.bind("<Configure>", lambda e: e.widget.config(wraplength=max(200, e.width - 4)))

    def check(self, parent, key, text, default=True):
        v = tk.BooleanVar(value=bool(self.back.state.get(key, default)))
        c = tk.Checkbutton(parent, text=text, variable=v, bg=parent["bg"], fg=INK, activebackground=parent["bg"], activeforeground=INK, selectcolor=CARD,
                           highlightthickness=0, anchor="w", font=font(12), command=lambda: self.back.state.set(key, v.get()))
        c.var = v
        c.pack(fill="x", pady=(0, 10))

    def set_demo(self, on):
        self.back.close()
        self.back = W.Demo(W.State(None)) if on else W.Remote(self.where) if self.where else W.Real(self.state5)
        if on:
            self.demo_tag.pack(anchor="w", padx=28, pady=(8, 0), before=self.steps_cv)
        else:
            self.demo_tag.pack_forget()
        self.welcome()

    def welcome(self):
        self.cur, self.steps = -1, W.STEPS
        self.draw_steps()
        self.page("WELCOME", "Put iOS 6 on your iPhone 5s",
                  "Before you start:\n"
                  "•  Everything on the phone is erased. Back it up first.\n"
                  "•  It needs an iPhone 5s A1433, A1453 or A1533 on iOS 12.\n"
                  "•  Have about 11 GB free on this computer, and stay online.\n"
                  "•  Allow about an hour, and use a USB-A to Lightning cable.\n"
                  "•  After every shutdown, iOS 6 starts only from here.\n"
                  "•  This is experimental. Don't make it your only phone.")
        first = self.back.state.get("step", 0)
        first = first if isinstance(first, int) and 0 < first < len(W.STEPS) else 0
        can = self.back.can_boot()
        if can:
            f = self.box("iOS 6 is on your phone" if can == "yes" else "Is iOS 6 on your phone already?")
            self.note(f, "Start it here after every shutdown or restart. Nothing is erased. You need internet, because Apple signs the security chip's part each time.")
            row = tk.Frame(f, bg=CARD)
            row.pack(fill="x", pady=(10, 0))
            button(row, "Boot my phone", self.boot, "Accent").pack(side="left")
            new = self.back.can_update()
            if new:
                button(row, "Update my phone", lambda: self.run_pipe(0, "update")).pack(side="left", padx=10)
                self.note(f, f"There is an update ({new}). It keeps everything on the phone.")
        elif first:
            f = self.box(f"You stopped before “{W.STEPS[first][1]}”")
            self.note(f, "You can go on from there.")
            button(f, "Resume", lambda: self.start(first), "Accent").pack(anchor="w", pady=(10, 0))
        if self.back.remote:
            self.page_text("Start iOS 6 on your iPhone 5s", f"The phone is plugged into {self.back.remote}.")
            return
        self.check(self.area, "cellular", "Keep calls, texts and mobile data (saves the phone's modem files first)")
        row = tk.Frame(self.area, bg=BG)
        row.pack(fill="x")
        again = can or first
        button(row, "Install again" if can == "yes" else "Start over" if first else "Start", lambda: self.start(0), "Quiet" if again else "Accent").pack(side="left")
        button(row, "Settings", self.settings).pack(side="left", padx=10)
        button(row, "Leave the demo" if self.back.demo else "Try the demo", lambda: self.set_demo(not self.back.demo)).pack(side="left")

    def settings(self):
        self.cur = -1
        self.draw_steps()
        self.page("SETTINGS", "Settings", "Changes are kept.")
        button(self.area, "‹ Back", self.welcome).pack(anchor="w", pady=(0, 14))   # at the top: a low window cuts off the bottom
        f = self.box("Already have some of this?")
        self.note(f, "Otherwise the firmware comes from Apple (3.4 GB), and Legacy iOS Kit is looked for in your home folder. Start files are only for "
                  "a phone that was set up without this installer: choose the folder with its boot-ui.sh.")
        for key, name in (("ipsw6", "iPhone 5 firmware, iOS 6.1.4"), ("ipsw10", "iPhone 5s firmware, iOS 10.2.1"), ("kit", "Legacy iOS Kit"), ("startfiles", "Start files")):
            self.chooser(f, key, name, (lambda: filedialog.askopenfilename(parent=self, filetypes=[("Firmware", "*.ipsw"), ("All files", "*")])) if key.startswith("ipsw")
                         else (lambda: filedialog.askdirectory(parent=self)))
        if self.back.can_undo():
            f = self.box("Undo the last update")
            self.note(f, "If something works worse than before. The old files were saved on this computer; everything else on the phone stays.")
            button(f, "Undo the update", lambda: self.run_pipe(0, "undo")).pack(anchor="w", pady=(8, 0))
        f = self.box("Files")
        self.note(f, "The folder “modem” in there holds files that work on your phone only. Keep it for a later install, and never share it or “boot5s”.")
        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        button(row, "Open the work folder", lambda: self.reveal(W.WORK)).pack(side="left")
        button(row, "Open logs", lambda: self.reveal(W.LOGS)).pack(side="left", padx=10)

    def chooser(self, parent, key, name, ask):
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        path = self.back.state.get(key)
        def pick():
            p = ask()
            if not p:
                return
            if key == "kit" and not W.kit_ok(p):
                self.confirm("Not Legacy iOS Kit", "That folder has no restore.sh and resources.", "OK", None)
                return
            if key == "startfiles" and not os.path.isfile(os.path.join(p, "boot-ui.sh")):
                self.confirm("No start files", "That folder has no boot-ui.sh.", "OK", None)
                return
            self.back.state.set(key, p)
            self.settings()
        def forget():
            self.back.state.set(key, None)
            self.settings()
        if path:
            button(row, "Forget", forget).pack(side="right", padx=(8, 0))
        button(row, "Choose...", pick).pack(side="right")
        label(row, name + (":  " + os.path.basename(path) if path else ""), 12, INK).pack(side="left")

    def reveal(self, path):
        os.makedirs(path, exist_ok=True)
        W.ask(["open" if W.MAC else "xdg-open", path], 10)

    # ------------------------------------------------------------ running
    def start(self, first):
        self.run_pipe(first, "install")

    def boot(self):
        self.run_pipe(0, "boot")

    def run_pipe(self, first, mode):
        self.page("", "", "")
        self.card = tk.Frame(self.area, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        self.card.pack(fill="x", pady=(6, 18))
        self.parts = tk.Frame(self.card, bg=CARD)
        self.parts.pack(fill="x", padx=22, pady=(14, 2))
        self.replug_box = tk.Frame(self.card, bg=NOTE, pady=10)
        self.replug_lbls = [tk.Label(self.replug_box, font=font(*f), bg=NOTE, fg="#3a2f00", wraplength=400) for f in ((15, "bold"), (11,))]
        for l in self.replug_lbls:
            l.pack()
        self.bar = ttk.Progressbar(self.card, style="Bar.Horizontal.TProgressbar", maximum=100)
        self.bar.pack(fill="x", padx=22, pady=(10, 4))
        self.bar_lbl = label(self.card, "", 11)
        self.bar_lbl.pack(fill="x", padx=22, pady=(0, 14))
        self.stop_btn = button(self.area, "Stop", self.stop)
        self.stop_btn.pack(anchor="w")
        self.details.config(state="normal")
        self.details.delete("1.0", "end")
        self.details.config(state="disabled")
        if not self.back.demo:
            os.makedirs(W.LOGS, exist_ok=True)
            self.logf = open(os.path.join(W.LOGS, datetime.datetime.now().strftime("window-%Y%m%d-%H%M%S.log")), "a", buffering=1, encoding="utf-8")
        self.pipe = W.Pipeline(self, self.back.state, self.back, first, mode)
        self.steps = self.pipe.steps
        self.pipe.start()

    def busy(self):
        return bool(self.pipe and self.pipe.is_alive())

    def may_stop(self):
        if not self.busy_writing:
            return True
        return self.confirm("Stop now?", "The phone is being written. If you stop, " + (
            "run the same thing again before you start it." if self.pipe.mode in ("update", "undo") else "it has no working system until you install again."), "Stop anyway", "Keep going", True)

    def stop(self):
        if self.busy() and self.may_stop() and self.busy():
            self.pipe.cancel.set()
            self.stop_btn.config(state="disabled", text="Stopping...")

    def close(self):
        if self.busy():
            if not self.may_stop():
                return
            self.pipe.cancel.set()
            self.withdraw()
            self.leave(0)
        else:
            self.back.close()
            self.destroy()

    def leave(self, n):
        """Give the running command time to clean up behind itself."""
        if self.busy() and n < 200:
            self.after(100, self.leave, n + 1)
        else:
            self.destroy()

    def phone_mode(self):
        """Asked in the background, so that a slow answer never holds up the countdown."""
        if self.back.demo:
            return self.back.mode()
        if not self.mode_asked:
            self.mode_asked = True

            def work():
                self.mode_seen = self.back.mode()
                self.mode_asked = False
            threading.Thread(target=work, daemon=True).start()
        return self.mode_seen

    # ------------------------------------------------------------ between the two threads
    def pump(self):
        try:
            while True:
                fn, args, reply = self.q.get_nowait()
                if reply is None:
                    fn(*args)
                else:   # may open a dialog: not from in here, or nothing else is shown until it closes
                    self.after(0, lambda fn=fn, args=args, reply=reply: reply.put(fn(*args)))
        except queue.Empty:
            pass
        self.after(40, self.pump)

    def post(self, fn, *a):
        self.q.put((fn, a, None))

    def ask(self, fn, *a):
        reply = queue.Queue()
        self.q.put((fn, a, reply))
        while True:
            try:
                return reply.get(timeout=0.3)
            except queue.Empty:
                if self.pipe.cancel.is_set():
                    raise W.Cancelled()

    # the rest is called by the pipeline
    def log(self, s):
        if self.logf:
            self.logf.write(datetime.datetime.now().strftime("%H:%M:%S ") + s + "\n")
        self.post(self._log, s)

    def _log(self, s):
        self.details.config(state="normal")
        self.details.insert("end", s + "\n")
        if int(self.details.index("end").split(".")[0]) > 2000:
            self.details.delete("1.0", "500.0")
        self.details.config(state="disabled")
        self.details.see("end")

    def step(self, i):
        self.log(f"--- {self.pipe.steps[i][1]}")
        self.post(self._step, i)

    def _step(self, i):
        self.cur = i
        self.draw_steps()
        key, title, desc, parts = self.steps[i]
        self.over.config(text="BOOT MY PHONE" if self.pipe.only_boot else f"STEP {i + 1} OF {len(self.steps)}")
        self.head.config(text=title)
        self.sub_lbl.config(text={
            "prepare": "Checking that this computer has what it takes.",
            "build": "Your computer makes iOS 6 for the 5s from Apple's own files. The phone isn't needed yet.",
            "connect1": "A small helper system starts on the phone. It only runs from memory.",
            "connect": "A small helper system starts on the phone. It only runs from memory.",
            "update": "Leave the phone connected and don't close this window.",
            "erase": "First the phone's own modem files are saved. You're asked before anything is erased.",
            "connect2": "The phone has new partitions and no system now, so a dark screen or a cable picture is normal.",
            "install": "Leave the phone connected and don't close this window.",
            "boot": "Lots of white text on the phone is normal while it starts."}[key])
        for w in self.parts.winfo_children():
            w.destroy()
        cell = self.back.state.get("cellular", True)
        self.part_lbls = []
        for k, text in parts:
            if k in ("modem", "phone") and not cell:
                continue
            l = label(self.parts, "○   " + text, 12)
            l.pack(fill="x", pady=2)
            self.part_lbls.append((k, text, l))
        self._progress(None, "")

    def sub(self, key):
        self.post(self._sub, key)

    def _sub(self, key):
        keys = [k for k, _, _ in self.part_lbls]
        if key not in keys:
            return
        at = keys.index(key)
        for n, (_, text, l) in enumerate(self.part_lbls):
            mark, col, w = ("✓", OK, "normal") if n < at else ("●", INK, "bold") if n == at else ("○", MUTED, "normal")
            l.config(text=f"{mark}   {text}", fg=col, font=font(12, w))

    def progress(self, pct, text=""):
        self.post(self._progress, pct, text)

    def _progress(self, pct, text):
        if pct is None:
            if str(self.bar["mode"]) != "indeterminate":
                self.bar.config(mode="indeterminate")
                self.bar.start(14)
        else:
            self.bar.stop()
            self.bar.config(mode="determinate", value=pct)
            text = f"{text}   {pct}%" if pct < 100 else text
        self.bar_lbl.config(text=text)

    def replug(self, on, stuck=False):
        self.post(self._replug, on, stuck)

    def _replug(self, on, stuck=False):
        for l, text in zip(self.replug_lbls, ("Still nothing? Start over", "Press Stop below. Hold POWER and HOME for 10 seconds to reset the phone, then try again. "
                                              "If it happens twice, use another USB port.") if stuck else
                           ("Unplug the cable, wait 2 seconds, then plug it back in", "If nothing happens after a few seconds, do it again. Twice is normal.")):
            l.config(text=text)
        if on and not self.replug_box.winfo_manager():
            self.replug_box.pack(fill="x", padx=22, pady=(10, 0), before=self.bar)
            self.bell()
            self.lift()
        elif not on:
            self.replug_box.pack_forget()

    def critical(self, on):
        self.busy_writing = on

    def confirm(self, title, text, yes, no, danger=False):
        """From either thread."""
        if threading.current_thread() is not threading.main_thread():
            return self.ask(self.confirm, title, text, yes, no, danger)
        d = Dialog(self, title)
        d.text(text)
        d.buttons(*([(no, False, "Quiet")] if no else []), (yes, True, "Danger" if danger else "Accent"))
        return bool(d.show())

    def question(self, title, text, hidden):
        return self.ask(self._question, title, text, hidden)

    def _question(self, title, text, hidden):
        d = Dialog(self, title)
        d.text(text)
        v = tk.StringVar()
        e = tk.Entry(d.body, textvariable=v, show="•" if hidden else "", font=font(13), bg="white", fg=INK, insertbackground=INK)
        e.pack(fill="x", pady=(14, 0))
        e.bind("<Return>", lambda _: d.done(True))
        d.after(200, e.focus_set)
        d.buttons(("Cancel", False, "Quiet"), ("OK", True, "Accent"))
        return v.get() if d.show() else None

    def dfu(self, back, again):
        return self.ask(self._dfu, back, again)

    def _dfu(self, back, again):
        self.mode_seen = ""
        return Dfu(self, back, again).show()

    def finished(self, result, text):
        self.log(f"--- {result} {text}".rstrip())
        self.post(self._finished, result, text)

    def _finished(self, result, text):
        self.busy_writing = False
        if self.logf:
            self.logf.close()
            self.logf = None
        mode, self.pipe = self.pipe.mode, None
        if result != "done":
            self.welcome()
            if result == "failed":
                self.confirm("Something went wrong", text + "\n\nThe log has the details: Settings, Open logs.", "OK", None)
            return
        self.cur = len(self.steps)
        self.draw_steps()
        self.page("DONE", "iOS 6 is running", {
            "install": "Go through the setup on the phone.", "update": "The update is on it. Your things are where they were.",
            "undo": "The last update is taken back."}.get(mode, "Unlock the phone and keep going there."))
        f = self.box("Good to know")
        cell = "•  Calls and mobile data: enter your SIM's PIN on the phone after each start, if it has one.\n" if self.back.state.get("cellular", True) else ""
        self.note(f, cell + "•  After a shutdown or an empty battery, the phone starts only from here, with “Boot my phone”.\n"
                  "•  Emergency calls were never tested. Don't rely on this phone for them.\n"
                  "•  To go back to iOS 12, restore the phone with Finder, iTunes or Legacy iOS Kit.")
        button(self.area, "Done", self.welcome, "Accent").pack(anchor="w")


if __name__ == "__main__":
    A = sys.argv[1:]
    App("--demo" in A, A[A.index("--ssh") + 1] if "--ssh" in A[:-1] else None).mainloop()
