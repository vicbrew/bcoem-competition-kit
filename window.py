"""Desktop controls for local competitions. Uses Python's built-in Tk."""
import os
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import webbrowser


def show(m):
    root = tk.Tk()
    root.title("BCOE&M  |  Local competitions")
    root.geometry("880x525")
    root.minsize(820, 460)
    bg, ink, teal, quiet = "#f5f5ef", "#17352e", "#116453", "#48655f"
    root.configure(bg=bg)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(2, weight=1)
    family = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
    style = ttk.Style()
    style.theme_use("clam")
    style.configure("Treeview", font=(family, 10), rowheight=36, background="white",
                    foreground=ink, borderwidth=0, fieldbackground="white")
    style.map("Treeview", background=[("selected", "#d1eadf")], foreground=[("selected", ink)])
    style.configure("Treeview.Heading", font=(family, 10, "bold"), background="#e2e9df",
                    relief="flat", foreground=ink, padding=(8, 8))
    top = tk.Frame(root, bg=ink, padx=26, pady=19)
    top.grid(row=0, column=0, sticky="ew")
    tk.Label(top, text="Competitions", font=(family, 20, "bold"), fg="white", bg=ink).pack(side="left")
    tk.Label(top, text="BCOE&M   /   LOCAL", fg="#f0cd80", font=(family, 10, "bold"), bg=ink).pack(side="right")
    bar = tk.Frame(root, bg=bg)
    bar.grid(row=1, column=0, sticky="ew", padx=26, pady=16)
    holder = tk.Frame(root, bg="white")
    holder.grid(row=2, column=0, sticky="nsew", padx=26)
    grid = ttk.Treeview(holder, columns=("name", "url", "release", "state"), show="headings", selectmode="browse")
    for key, label, width in [("name", "Competition", 215), ("url", "Local address", 215), ("release", "BCOE&M", 90), ("state", "Status", 170)]:
        grid.column(key, width=width, anchor="w")
        grid.heading(key, text=label, anchor="w")
    scroll = ttk.Scrollbar(holder, orient="vertical", command=grid.yview)
    grid.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    grid.pack(side="left", expand=True, fill="both")
    empty = tk.Label(holder, bg="white", fg=quiet, font=(family, 11),
                     text="Create your first competition or restore a saved copy.")
    actions = tk.Frame(root, bg=bg)
    actions.grid(row=3, column=0, sticky="ew", padx=26, pady=14)
    status = tk.StringVar(value="Use test data here. Docker Desktop must be running.")
    tk.Label(root, textvariable=status, font=(family, 10), bg=bg, fg=quiet, anchor="w",
             justify="left", wraplength=700).grid(row=4, column=0, sticky="ew", padx=26, pady=(0, 20))
    widgets, row_actions = [], []
    busy = False
    events = queue.Queue()

    def button(frame, text, fn, primary=False, side="left"):
        widget = tk.Button(frame, text=text, command=fn, font=(family, 10, "bold"),
                           bg=teal if primary else "#e2e9df", fg="white" if primary else ink,
                           borderwidth=0, padx=15, pady=8, cursor="hand2", activebackground="#bfdcd0")
        widget.pack(side=side, padx=(0, 9) if side == "left" else (9, 0))
        widgets.append(widget)
        if frame == actions:
            row_actions.append(widget)

    def selection():
        return grid.selection()[0] if grid.selection() else None

    def enable(event=None):
        for w in widgets:
            w.configure(state="disabled" if busy or (w in row_actions and not selection()) else "normal")

    def refresh(chosen=None):
        records = m.sites()
        if grid.get_children():
            grid.delete(*grid.get_children())
        for s in records:
            grid.insert("", "end", iid=s.name, values=(s.name, s.url, s.release, "Incomplete, run it again" if s.pending else "Saved"))
        if records:
            empty.place_forget()
            grid.selection_set(chosen if chosen and grid.exists(chosen) else records[0].name)
        else:
            empty.place(relx=.5, rely=.57, anchor="center")
        enable()

    def perform(action, name, archive, options):
        try:
            result = None
            if action != "refresh":
                result = m.run(action, name, archive, **options)
            events.put(("done", action, name, result))
        except Exception as exc:
            events.put(("failure", str(exc)))
        try:
            ss = m.sites()
            if ss:
                data = m.dock("ps", "--filter", "label=com.docker.compose.project", "--format", '{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.service"}}|{{.Status}}',
                              stdout=subprocess.PIPE, timeout=12).stdout.decode(errors="replace")
                for s in ss:
                    if s.pending:
                        continue
                    rows = [l.split("|", 2) for l in data.splitlines() if l.startswith(s.project + "|")]
                    active = {r[1]: r[2] for r in rows if len(r) == 3 and r[1] in ("web", "db")}
                    state = "Stopped"
                    if active:
                        state = "Ready" if len(active) == 2 and all("(healthy)" in val for val in active.values()) else "Starting / check logs"
                    events.put(("state", s.name, state))
        except Exception:
            events.put(("offline",))
        events.put(("idle",))

    def process():
        nonlocal busy
        while not events.empty():
            msg = events.get()
            if msg[0] == "idle":
                busy = False
                enable()
            elif msg[0] == "state":
                if grid.exists(msg[1]):
                    grid.set(msg[1], "state", msg[2])
            elif msg[0] == "offline":
                status.set("Docker status unavailable. Start Docker Desktop and click Refresh.")
            elif msg[0] == "failure":
                refresh(selection())
                status.set("Check the launch window for details. Existing competitions are retained.")
                messagebox.showerror("Could not complete the request", msg[1], parent=root)
            else:
                _, action, name, result = msg
                refresh(name)
                if action == "backup":
                    status.set(f"Backup saved in backups/{result.name}. Keep a private copy off this computer.")
                elif action == "stop":
                    status.set(f"{name} stopped. Saved data stays in Docker.")
                elif action == "refresh":
                    status.set("Use made-up data while rehearsing.")
                elif result:
                    status.set(f"{name} is ready at {result.url}")
                    webbrowser.open(result.url)
        root.after(180, process)

    def act(action):
        nonlocal busy
        if busy:
            return
        name = selection()
        archive, options = None, {}
        if action == "restore":
            archive = filedialog.askopenfilename(parent=root, title="Choose your own trusted competition backup",
                initialdir=str(m.BACKUPS if m.BACKUPS.exists() else m.BASE), filetypes=[("Competition backup", "*.zip")])
            if not archive:
                return
        if action == "import":
            archive = filedialog.askopenfilename(parent=root, title="Choose the SQL export from the other server",
                filetypes=[("Database export", "*.sql *.gz"), ("All files", "*.*")])
            if not archive:
                return
            folder = filedialog.askdirectory(parent=root, mustexist=True,
                title="Choose the folder that contains user_docs, user_images and mods")
            if not folder and not messagebox.askokcancel("No uploaded files",
                    "Import the database only? Scoresheets and logos will be missing.", parent=root):
                return
            options = {"uploads": folder or None}
        if action in ("new", "restore", "import"):
            name = simpledialog.askstring({"new": "New competition", "restore": "Restore a separate copy",
                                           "import": "Import into a new competition"}[action],
                "Choose a unique name, e.g. winter-open-2027.\nUse lowercase letters, digits and hyphens.", parent=root)
            if not name:
                return
            name = name.strip().lower()
            try:
                m.valid_name(name)
                if grid.exists(name) and (action == "new" or not m.Site.load(name).pending):
                    raise ValueError("That name is taken. Choose a new name.")
            except ValueError as exc:
                messagebox.showerror("Choose another name", str(exc), parent=root)
                return
        elif not name and action != "refresh":
            return
        if action == "backup" and not messagebox.askokcancel("Back up competition",
                f"Briefly pause {name} to back up its database and uploads? The web service will restart afterwards.", parent=root):
            return
        if action == "update":
            current = m.Site.load(name).release
            choices = [r for r in m.releases() if m.version_key(r) >= m.version_key(current)]
            release = simpledialog.askstring("Update " + name,
                f"Now running BCOE&M {current}. Available: {', '.join(choices)}\n\n"
                "Keep the same number to collect PHP and MariaDB fixes only.\n"
                "The site goes offline while a backup is copied, updated and checked.\n"
                "If a check fails, the original comes back automatically.",
                initialvalue=choices[-1] if choices else current, parent=root)
            if not release:
                return
            options = {"release": release.strip()}
        if action == "rollback" and not messagebox.askokcancel("Undo last update",
                f"Return {name} to the copy kept before its last update?\n\n"
                "Entries, accounts and payments added since then will not be in that copy.", parent=root):
            return
        busy = True
        enable()
        status.set({"import": "Importing the other server's data. Keep this window open.",
                    "update": "Building, backing up and testing the update. This can take several minutes.",
                    "rollback": "Returning to the copy kept before the update.",
                    "new":"Building the site. The first build can take several minutes.",
                    "restore":"Verifying the archive and restoring a new competition.",
                    "backup":"Backing up the selected competition. Keep this window open.",
                    "refresh":"Checking Docker Desktop…", "stop":"Stopping the selected competition…"}.get(action, "Starting the site and checking the homepage…"))
        threading.Thread(target=perform, args=(action, name, archive, options), daemon=False).start()

    button(bar, "+ New competition", lambda: act("new"), True)
    button(bar, "Restore a copy", lambda: act("restore"))
    button(bar, "Import existing site", lambda: act("import"))
    button(bar, "Refresh", lambda: act("refresh"), side="right")
    button(actions, "Start and open", lambda: act("start"), True)
    button(actions, "Stop", lambda: act("stop"))
    button(actions, "Update", lambda: act("update"))
    button(actions, "Undo last update", lambda: act("rollback"))
    button(actions, "Back up", lambda: act("backup"), side="right")
    grid.bind("<<TreeviewSelect>>", enable)
    grid.bind("<Double-1>", lambda e: act("start") if grid.identify_row(e.y) else None)
    root.protocol("WM_DELETE_WINDOW", lambda: status.set("Wait for the current operation to finish before closing.") if busy else root.destroy())
    refresh()
    process()
    root.after(120, lambda: act("refresh"))
    root.mainloop()
