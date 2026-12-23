"""The panel shown while the manager is working: a pint that fills, the current step in plain words, and Docker's own messages."""
from collections import deque
import re
import time
import tkinter as tk
from tkinter import ttk

import beer

STEPS = (  # what Docker prints, and what to call it. The first match is used.
    (r"^#\d+ \[.*load metadata", "Checking for the newest PHP"),
    (r"^#\d+ \[.*\] FROM ", "Downloading PHP and Linux"),
    (r"^#\d+ \[source .*\] RUN apt-get", "Installing build tools"),
    (r"^#\d+ \[source ", "Unpacking and patching BCOE&M"),
    (r"^#\d+ \[stage-\d.*\] RUN apt-get", "Adding the parts BCOE&M needs to PHP. This is the slowest step."),
    (r"^#\d+ \[stage-\d.*\] ", "Putting the website together"),
    (r"^#\d+ exporting", "Saving the finished build"),
    (r"mariadb\S* +Pulling|\bdb Pulling", "Downloading the database"),
    (r"Container \S+-db-\d+ +(Creating|Starting)", "Starting the database"),
    (r"Container \S+-web-\d+ +(Creating|Starting|Waiting)", "Starting the website"),
    (r"Container \S+-files-run-", "Copying uploaded files"),
    (r"Container \S+ +Stopping", "Stopping the website"),
    (r"(Container|Volume) \S+ +Removing", "Removing stored data"),
)


def plain(line):
    """The step a line of output belongs to, or None if it is only detail."""
    for pattern, words in STEPS:
        if re.search(pattern, line):
            return words


def tidy(line):
    """Drop the numbers and times Docker puts in front of its build messages, and shorten long compiler commands."""
    line = re.sub(r"^#\d+ (\d+\.\d+ )?", "", line).strip()
    source = re.search(r"\s-c (?:\S*/)?([\w.-]+\.c\w*)\b", line)
    return f"Compiling {source[1]}" if source else line


class Panel(tk.Frame):
    """Covers the list of competitions while something is running."""

    def __init__(self, parent, family):
        super().__init__(parent, bg=beer.FOAM)
        self.frames, self.level, self.on, self.began, self.lines = {}, 0, False, 0, deque(maxlen=3000)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        self.glass = tk.Label(self, bg=beer.FOAM)
        self.glass.grid(row=0, column=0, padx=(6, 18), pady=(4, 10))
        words = tk.Frame(self, bg=beer.FOAM)
        words.grid(row=0, column=1, sticky="ew")
        words.columnconfigure(0, weight=1)
        self.title, self.step, self.clock = tk.StringVar(), tk.StringVar(), tk.StringVar()
        tk.Label(words, textvariable=self.title, font=(family, 16, "bold"), bg=beer.FOAM, fg=beer.MALT, anchor="w"
                 ).grid(row=0, column=0, sticky="ew")
        tk.Label(words, textvariable=self.clock, font=(family, 16, "bold"), bg=beer.FOAM, fg=beer.TOAST
                 ).grid(row=0, column=1, sticky="e", padx=(12, 4))
        tk.Label(words, textvariable=self.step, font=(family, 11), bg=beer.FOAM, fg=beer.TOAST, anchor="w", justify="left",
                 wraplength=640).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 10))
        ttk.Style().configure("Beer.Horizontal.TProgressbar", background="#de8e1c", troughcolor=beer.GRAIN,
                              borderwidth=0, thickness=14)
        self.bar = ttk.Progressbar(words, mode="indeterminate", style="Beer.Horizontal.TProgressbar")
        self.bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=(0, 4))
        self.log = tk.Text(self, height=4, font=("Consolas", 9), bg=beer.MALT, fg=beer.STRAW, borderwidth=0, padx=12,
                           pady=8, wrap="none", state="disabled", cursor="arrow", takefocus=False)
        self.log.grid(row=1, column=0, columnspan=2, sticky="nsew")

    def start(self, title, step):
        self.title.set(title)
        self.step.set(step)
        self.clock.set("0:00")
        self.lines.clear()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.on, self.began, self.level = True, time.monotonic(), 0
        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.lift()
        self.bar.start(12)
        self.tick()

    def stop(self):
        self.on = False
        self.bar.stop()
        self.place_forget()

    def hear(self, line, step):
        """Add a line of output. step is what to show as the current step, if this line starts one."""
        line = tidy(line)
        if step:
            self.step.set(step)
        if not line or self.lines and self.lines[-1] == line:
            return
        self.lines.append(line)
        self.log.configure(state="normal")
        self.log.insert("end", ("\n" if self.log.index("end-1c") != "1.0" else "") + line)
        if len(self.lines) > 300:
            self.log.delete("1.0", "end-300l")
        self.log.configure(state="disabled")
        self.log.see("end")
        self.log.xview_moveto(0)

    def tick(self):
        """Pour the pint, pause when it is full, then start another. It shows activity, not how much is left."""
        if not self.on:
            return
        seconds = int(time.monotonic() - self.began)
        self.clock.set(f"{seconds // 60}:{seconds % 60:02}")
        shown = min(self.level, 12)
        if shown not in self.frames:
            self.frames[shown] = beer.pint(100, shown / 12)
        self.glass.configure(image=self.frames[shown])
        self.level = (self.level + 1) % 18
        self.after(250, self.tick)
