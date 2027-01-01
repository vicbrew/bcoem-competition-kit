"""Desktop controls for local competitions. Uses Python's built-in Tk."""
import os
import queue
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, simpledialog
import webbrowser


def show(m):
    m.testdata()  # the Test logins help page needs it
    import beer
    import helptext
    import progress

    root = tk.Tk()
    root.title("Competition kit for BCOE&M")
    root.geometry("980x525")
    root.minsize(930, 460)
    bg, ink, hop, quiet = beer.FOAM, beer.MALT, beer.HOP, beer.TOAST
    root.configure(bg=bg)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(2, weight=1)
    family = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
    style = ttk.Style()
    style.theme_use("clam")
    style.configure("Treeview", font=(family, 10), rowheight=36, background="white",
                    foreground=ink, borderwidth=0, fieldbackground="white")
    style.map("Treeview", background=[("selected", beer.STRAW)], foreground=[("selected", ink)])
    style.configure("Treeview.Heading", font=(family, 10, "bold"), background=beer.GRAIN,
                    relief="flat", foreground=ink, padding=(8, 8))
    style.map("Treeview.Heading", background=[("active", beer.STRAW)])
    top = beer.Header(root, "Homebrew competitions", "",
                      ("Segoe UI Black", 21) if os.name == "nt" else (family, 20, "bold"))
    top.grid(row=0, column=0, sticky="ew")
    full, half, dry = beer.pint(), beer.pint(level=.45), beer.pint(level=0)
    icon = beer.pint(48)
    root.iconphoto(True, icon)
    bar = tk.Frame(root, bg=bg)
    bar.grid(row=1, column=0, sticky="ew", padx=26, pady=16)
    holder = tk.Frame(root, bg="white")
    holder.grid(row=2, column=0, sticky="nsew", padx=26)
    grid = ttk.Treeview(holder, columns=("name", "url", "release", "state"), show="tree headings", selectmode="browse")
    grid.column("#0", width=52, minwidth=52, stretch=False)
    for key, label, width in [("name", "Competition", 215), ("url", "Local address", 215), ("release", "BCOE&M", 90), ("state", "Status", 170)]:
        grid.column(key, width=width, anchor="w")
        grid.heading(key, text=label, anchor="w")
    scroll = ttk.Scrollbar(holder, orient="vertical", command=grid.yview)
    grid.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    grid.pack(side="left", expand=True, fill="both")
    empty = tk.Label(holder, bg="white", fg=quiet, font=(family, 11),
                     text="Nothing on tap yet.\nCreate your first competition, or import one you already run. New to this? Click Help.", justify="center")
    actions = tk.Frame(root, bg=bg)
    actions.grid(row=3, column=0, sticky="ew", padx=26, pady=14)
    status = tk.StringVar(value="Looking for Docker Desktop...")
    foot = tk.Frame(root, bg=bg)
    foot.grid(row=4, column=0, sticky="ew", padx=26, pady=(0, 18))
    foot.columnconfigure(0, weight=1)
    tk.Label(foot, textvariable=status, font=(family, 10), bg=bg, fg=quiet, anchor="w", justify="left", wraplength=500
             ).grid(row=0, column=0, sticky="ew")
    panel = progress.Panel(holder, family)
    details = tk.Button(foot, text="What happened?", font=(family, 9, "bold"), borderwidth=0, padx=10, pady=4, cursor="hand2",
                        bg=beer.GRAIN, fg=ink, activebackground=beer.GLOW,
                        command=lambda: show_page("What happened", "\n".join(panel.lines)))
    widgets, row_actions = [], []
    watching = False
    listed = []  # what the list shows now, so the watcher can tell when it is out of date
    busy, message = False, ""
    adding_for = None  # competition whose Update window asked for a version to be added
    back_to = None  # (competition, version) to reopen the Update window with, once the version is added
    events = queue.Queue()

    def working(title):
        """Cover the list with the progress panel, or take it away if title is empty."""
        top.work(bool(title))
        if title:
            details.grid_forget()
            panel.start(title, "Getting ready")
        elif panel.on:
            panel.stop()
            if panel.lines:
                details.grid(row=0, column=1, padx=(10, 0))

    def hear(line, said):
        """Called from the working thread with each line of output."""
        detail = line.startswith((" ", "WARNING", "NOTE", "Re-enter", "Found", "Email and"))
        events.put(("line", line, line if said and not detail else progress.plain(line)))

    m.LISTENER = hear

    def button(frame, text, fn, primary=False, side="left"):
        widget = tk.Button(frame, text=text, command=fn, font=(family, 10, "bold"),
                           bg=hop if primary else beer.GRAIN, fg="white" if primary else ink,
                           borderwidth=0, padx=15, pady=8, cursor="hand2", activebackground=beer.GLOW,
                           disabledforeground="#c3d6b3" if primary else "#9c8763")
        widget.pack(side=side, padx=(0, 9) if side == "left" else (9, 0))
        widgets.append(widget)
        if frame == actions:
            row_actions.append(widget)

    def selection():
        return grid.selection()[0] if grid.selection() else None

    def enable(event=None):
        for w in widgets:
            w.configure(state="disabled" if busy or (w in row_actions and not selection()) else "normal")

    def listing(records):
        return [(s.name, s.url, s.release, s.pending) for s in records]

    def refresh(chosen=None):
        nonlocal listed
        records = m.sites()
        listed = listing(records)
        if grid.get_children():
            grid.delete(*grid.get_children())
        for s in records:
            grid.insert("", "end", iid=s.name, image=dry, values=(s.name, s.url, s.release, "Incomplete, run it again" if s.pending else "Saved"))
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
                if m.docker_installed() and not m.docker_running():
                    events.put(("note", "Starting Docker Desktop first. This can take a minute or two."))
                    m.ready()
                    events.put(("note", None))
                result = m.run(action, name, archive, **options)
            page = result.front_page() if action in ("start", "new", "import", "restore", "update", "try-update", "copy", "rollback") else None
            events.put(("done", action, name, result, page))
            if action in ("new", "update", "try-update") and result.tables() and m.is_test(result):
                events.put(("checking", result.name))
                events.put(("checked", result.name, m.testdata().check_pages(result)))
        except m.DockerMissing as exc:
            events.put(("missing", str(exc)))
        except Exception as exc:
            events.put(("failure", str(exc)))
        states()
        events.put(("idle",))

    def states(quiet=False):
        """Work out each competition's status. The watcher calls it quietly, so it never changes the message."""
        try:
            ss = m.sites()
            if not ss and not m.docker_running() and not quiet:
                events.put(("offline",))
            if ss:
                data = m.dock("ps", "--filter", "label=com.docker.compose.project", "--format", '{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.service"}}|{{.Status}}',
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12).stdout.decode(errors="replace")
                for s in ss:
                    if s.pending:
                        continue
                    rows = [l.split("|", 2) for l in data.splitlines() if l.startswith(s.project + "|")]
                    active = {r[1]: r[2] for r in rows if len(r) == 3 and r[1] in ("web", "db")}
                    state = "Stopped"
                    if active:
                        state = "Ready" if len(active) == 2 and all("(healthy)" in val for val in active.values()) else "Starting / check logs"
                    if state == "Ready" and not s.set_up():
                        state = "Setup not finished"
                    events.put(("state", s.name, state))
        except Exception:
            if not quiet:
                events.put(("offline",))

    def watch():
        """Keep the list and its Status column current without a Refresh button."""
        def look():
            nonlocal watching
            try:
                # A competition added, updated or deleted outside this window, such as from the command line.
                if listing(m.sites()) != listed:
                    events.put(("changed",))
                if m.docker_running():
                    states(quiet=True)
            finally:
                watching = False
        nonlocal watching
        if not busy and not watching and not root.grab_current():
            watching = True
            threading.Thread(target=look, daemon=True).start()
        root.after(15000, watch)

    def process():
        nonlocal busy, adding_for, back_to
        while not events.empty():
            msg = events.get()
            if msg[0] == "idle":
                busy = False
                working("")
                enable()
                adding_for = None
                if back_to:
                    # Adding a version changes no competition. Carry on to the update the person came for.
                    (name, release), back_to = back_to, None
                    if grid.exists(name):
                        grid.selection_set(name)
                        root.after(1, lambda: act("update", release))
            elif msg[0] == "changed":
                if not busy:
                    refresh(selection())
            elif msg[0] == "state":
                if grid.exists(msg[1]):
                    grid.set(msg[1], "state", msg[2])
                    grid.item(msg[1], image={"Ready": full, "Stopped": dry}.get(msg[2], half))
            elif msg[0] == "note":
                status.set(msg[1] or message)
                panel.step.set("Starting Docker Desktop" if msg[1] else "Getting ready")
            elif msg[0] == "line":
                panel.hear(msg[1], msg[2])
            elif msg[0] == "checking":
                panel.title.set(f"Checking {msg[1]}")
                panel.step.set("Opening its pages to look for errors")
                status.set(f"{msg[1]} is ready. Now opening its pages to look for errors. This can take a few minutes.")
            elif msg[0] == "checked":
                status.set(f"Finished checking {msg[1]}. The sign-in details are under Test logins in Help.")
                show_page("Page check", msg[2])
            elif msg[0] == "offline":
                status.set("Docker Desktop is not running. It will start by itself when you use a competition." if m.docker_installed()
                           else "Docker Desktop is not installed yet. Click Help, then New to Docker?")
            elif msg[0] == "missing":
                working("")
                refresh(selection())
                if messagebox.askyesno("Docker Desktop is needed", msg[1] + "\n\nOpen the download page now?", parent=root):
                    webbrowser.open("https://www.docker.com/products/docker-desktop/")
            elif msg[0] == "failure":
                working("")
                refresh(selection())
                status.set("Check the launch window for details. Existing competitions are retained.")
                messagebox.showerror("Could not complete the request", msg[1], parent=root)
            else:
                _, action, name, result, page = msg
                refresh(result.name if action in ("try-update", "copy") else name)
                if action == "backup":
                    status.set(f"Backup saved in backups/{result.name}. Keep a private copy off this computer.")
                elif action == "delete":
                    status.set(f"{name} was deleted. Any backup ZIPs of it are still in the backups folder.")
                elif action == "stop":
                    status.set(f"{name} stopped. Saved data stays in Docker.")
                elif action == "put-online":
                    status.set(f"The files to upload are in {result.folder}")
                    if os.name == "nt":
                        os.startfile(result.folder)
                    show_page("What to do next", helptext.next_steps(name, result.backup))
                elif action == "add-release":
                    status.set(f"BCOE&M {result} is ready. Choose it under New competition, or under Manage, then Update.")
                    if adding_for:
                        status.set(f"BCOE&M {result} is ready. {adding_for} has not been updated yet. Choose how to update it.")
                        back_to = adding_for, result
                elif action == "refresh":
                    status.set("Ready when you are. Use made-up data while testing.")
                elif action == "first-entry":
                    status.set(f"The next entry in {name} will be number {result}.")
                elif result:
                    status.set(f"{result.name} is ready at {result.url}" if "setup.php" not in page else
                               f"{result.name} is running. Finish its setup screens in your browser. They open where you left off.")
                    webbrowser.open(page)
                    if "section=step" in page and "section=step1&" not in page:
                        messagebox.showinfo("Setup is not finished", "Your browser is opening the next setup screen.\n\nIf it says you "
                            "are not allowed to see that page, sign in with the administrator account you made in the first step. "
                            "Then come back here and click Start and open again.", parent=root)
        root.after(180, process)

    def check_name(name, action):
        m.valid_name(name)
        if grid.exists(name) and (action == "new" or not m.Site.load(name).pending):
            raise ValueError("That name is taken. Choose a new name.")

    def page(win, column):
        """A scrolling page of help text."""
        text = tk.Text(win, font=(family, 10), bg="white", fg=ink, wrap="word", borderwidth=0, padx=24, pady=16,
                       spacing1=2, spacing3=4, cursor="arrow")
        text.grid(row=0, column=column, sticky="nsew")
        bar = ttk.Scrollbar(win, orient="vertical", command=text.yview)
        bar.grid(row=0, column=column + 1, sticky="ns")
        text.configure(yscrollcommand=bar.set)
        text.tag_configure("title", font=(family, 16, "bold"), spacing3=8)
        text.tag_configure("heading", font=(family, 11, "bold"), foreground=hop, spacing1=8)
        text.tag_configure("item", lmargin1=12, lmargin2=28)
        text.tag_configure("command", font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 10),
                           background="#faf0d9", lmargin1=12, lmargin2=12)
        return text

    def fill(text, title, words):
        def copy(command, widget):
            root.clipboard_clear()
            root.clipboard_append(command)
            widget.configure(text="Copied")
            widget.after(1500, lambda: widget.winfo_exists() and widget.configure(text="Copy"))

        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("end", title + "\n", "title")
        for line in words.split("\n"):
            if line.startswith("# "):
                text.insert("end", line[2:] + "\n", "heading")
            elif line.startswith("- "):
                text.insert("end", "\u2022  " + line[2:] + "\n", "item")
            elif line[:1].isdigit() and line[1:3] == ". ":
                text.insert("end", line + "\n", "item")
            elif line.startswith("$ "):
                b = tk.Button(text, text="Copy", font=(family, 8, "bold"), borderwidth=0, padx=8, pady=1, bg=beer.STRAW,
                              fg=ink, activebackground=beer.GLOW, cursor="hand2")
                b.configure(command=lambda c=line[2:], b=b: copy(c, b))
                text.insert("end", "  ", "command")
                text.window_create("end", window=b)
                text.insert("end", "  " + line[2:] + "\n", "command")
            else:
                text.insert("end", line + "\n")
        text.configure(state="disabled")  # still allows selecting and copying

    def show_page(title, words):
        win = tk.Toplevel(root, bg=bg)
        win.title(title)
        win.geometry("760x600")
        win.minsize(560, 400)
        win.transient(root)
        win.columnconfigure(0, weight=1)
        win.rowconfigure(0, weight=1)
        fill(page(win, 0), title, words)
        win.bind("<Escape>", lambda e: win.destroy())
        return win

    def show_help(topic=0, parent=root):
        win = tk.Toplevel(parent, bg=bg)
        win.title("Help")
        win.geometry("860x600")
        win.minsize(640, 400)
        win.transient(parent)
        win.columnconfigure(1, weight=1)
        win.rowconfigure(0, weight=1)
        topics = tk.Listbox(win, font=(family, 10), bg=beer.GRAIN, fg=ink, borderwidth=0, highlightthickness=0, width=24,
                            activestyle="none", selectbackground=hop, selectforeground="white", exportselection=False)
        topics.grid(row=0, column=0, sticky="ns")
        text = page(win, 1)
        for title, _ in helptext.TOPICS:
            topics.insert("end", " " + title)

        def display(event=None):
            if topics.curselection():
                fill(text, *helptext.TOPICS[topics.curselection()[0]])

        topics.bind("<<ListboxSelect>>", display)
        topics.selection_set(topic)
        display()
        win.bind("<Escape>", lambda e: win.destroy())
        topics.focus_set()
        if parent is not root:  # opened from a form that is holding the input: borrow it, then hand it back
            win.grab_set()
            win.bind("<Destroy>", lambda e: parent.grab_set() if e.widget is win and parent.winfo_exists() else None)
        return win

    def push(parent, text, fn, primary=False):
        return tk.Button(parent, text=text, command=fn, font=(family, 10, "bold"), borderwidth=0, padx=14, pady=6,
                         cursor="hand2", bg=hop if primary else beer.GRAIN, fg="white" if primary else ink,
                         activebackground=beer.GLOW)

    def form(title):
        win = tk.Toplevel(root, bg=bg, padx=26, pady=20)
        win.title(title)
        win.transient(root)
        win.resizable(False, False)
        win.columnconfigure(0, weight=1)
        win.bind("<Escape>", lambda e: win.destroy())

        def words(text, heading=False):
            tk.Label(win, text=text, font=(family, 11, "bold") if heading else (family, 10), bg=bg,
                     fg=ink if heading else quiet, justify="left", anchor="w", wraplength=600
                     ).grid(sticky="ew", pady=(12, 2) if heading else (0, 5))
        return win, words

    def topic(title):
        return [t for t, _ in helptext.TOPICS].index(title)

    def version_form():
        """Choose a BCOE&M download, or a folder holding a changed copy. Returns its path or None."""
        chosen = None
        win, words = form("Add a BCOE&M version")

        def pick(path):
            nonlocal chosen
            if path:
                chosen = path
                win.destroy()

        words("This makes a version available for your competitions to update to. No competition is changed. "
              "It can take several minutes.")
        words("A new official release", True)
        words("On the BCOE&M releases page, download Source code (zip or tar.gz). Do not unpack it. Then choose the file.")
        row = tk.Frame(win, bg=bg)
        row.grid(sticky="w")
        push(row, "Choose the download...", lambda: pick(filedialog.askopenfilename(parent=win,
             title="Choose the BCOE&M Source code file", filetypes=[("Source code", "*.zip *.gz"), ("All files", "*.*")])),
             True).pack(side="left")
        push(row, "Open releases page", lambda: webbrowser.open(
             "https://github.com/geoffhumphrey/brewcompetitiononlineentry/releases")).pack(side="left", padx=9)
        words("Your own changed copy", True)
        words("Choose the BCOE&M folder you edited. It contains index.php. Your folder is only read, and passwords and "
              "uploaded files in it are left out. After more changes, add it again to get the next number.")
        push(win, "Choose my folder...", lambda: pick(filedialog.askdirectory(parent=win, mustexist=True,
             title="Choose your BCOE&M folder, the one containing index.php"))).grid(sticky="w")
        foot = tk.Frame(win, bg=bg)
        foot.grid(sticky="ew", pady=(18, 0))
        push(foot, "Help", lambda: show_help(topic("Update"), win)).pack(side="left")
        push(foot, "Cancel", win.destroy).pack(side="right")
        win.grab_set()
        root.wait_window(win)
        return chosen

    def online_form(name):
        """Returns {'first': bool} or None."""
        answer = None
        win, words = form("Copy to web server")

        def go(first):
            nonlocal answer
            answer = {"first": first}
            win.destroy()

        words("This makes the files to upload to your hosting server, opens the folder they are in, and shows what to do "
              "next. It does not upload anything itself.")
        words("First time on this server", True)
        words(f"Makes two files: the software, and a fresh copy of {name} with its entries and uploads. {name} is started "
              "if needed and paused briefly for the copy.")
        push(win, "First time on this server", lambda: go(True), True).grid(sticky="w")
        words("Already online", True)
        words("Makes the software file only, for example to move to a new BCOE&M version. It never replaces the entries "
              "and accounts on your server.")
        push(win, "Update the software on my server", lambda: go(False)).grid(sticky="w")
        foot = tk.Frame(win, bg=bg)
        foot.grid(sticky="ew", pady=(18, 0))
        push(foot, "Help", lambda: show_help(topic("Copy it to a web server"), win)).pack(side="left")
        push(foot, "Cancel", win.destroy).pack(side="right")
        win.grab_set()
        root.wait_window(win)
        return answer

    def new_form():
        """Returns (name, options) or None. To add a version first, options is {"from": "add-release"}."""
        answer = None
        win, words = form("New competition")
        name, kind = tk.StringVar(), tk.StringVar(value="empty")  # a blank value would show every choice as selected
        words("Name", True)
        words("For example winter-open-2027. Use lowercase letters, digits and hyphens.")
        entry = tk.Entry(win, textvariable=name, font=(family, 10), fg=ink, width=40)
        entry.grid(sticky="w", ipady=5)

        def choice(text, value):
            tk.Radiobutton(win, text=text, variable=kind, value=value, font=(family, 10), bg=bg, fg=ink, selectcolor="white",
                           activebackground=bg, anchor="w").grid(sticky="w")

        words("Start with", True)
        choice("An empty competition. You fill in the setup screens.", "empty")
        words("Or a test competition, with made-up people, entries and sign-ins already in it:", True)
        choice("Entries open", "open")
        choice("Judging day: entries received, tables and judges assigned", "judging")
        choice("Finished: scores, places and best of show, with results published", "finished")
        words("BCOE&M version", True)
        choices, usual = m.releases(), m.releases(official=True)[-1]
        versions = tk.Frame(win, bg=bg)
        versions.grid(sticky="w")
        pick = ttk.Combobox(versions, values=choices, state="readonly", font=(family, 10), width=24)
        pick.current(choices.index(usual))
        pick.pack(side="left")

        def add_version():
            nonlocal answer
            answer = None, {"from": "add-release"}
            win.destroy()

        push(versions, "Add a newer version...", add_version).pack(side="left", padx=9)

        def go():
            nonlocal answer
            wanted, source = name.get().strip().lower(), kind.get()
            try:
                if not wanted:
                    raise ValueError("Type a name for the competition.")
                check_name(wanted, "new")
            except ValueError as exc:
                messagebox.showerror("Choose another name", str(exc), parent=win)
                return
            answer = wanted, {"release": choices[pick.current()], "stage": None if source == "empty" else source}
            win.destroy()

        foot = tk.Frame(win, bg=bg)
        foot.grid(sticky="ew", pady=(18, 0))
        push(foot, "Test logins", lambda: show_help(topic("Test logins"), win)).pack(side="left")
        push(foot, "Create", go, True).pack(side="right")
        push(foot, "Cancel", win.destroy).pack(side="right", padx=9)
        entry.focus_set()
        win.grab_set()
        root.wait_window(win)
        return answer

    def existing_form():
        """Which kind of existing competition to bring in. Returns "restore", "import" or None."""
        answer = None
        win, words = form("Import existing competition")

        def go(kind):
            nonlocal answer
            answer = kind
            win.destroy()

        words("From a backup ZIP", True)
        words("A ZIP made by Back up in this manager, or by the nightly backup on your server.")
        push(win, "Choose a backup ZIP...", lambda: go("restore"), True).grid(sticky="w")
        words("From a BCOE&M site on other hosting", True)
        words("A site that runs somewhere else, such as a cPanel plan. You need its database export and uploaded files. "
              "The site itself is not changed.")
        push(win, "Import from another site...", lambda: go("import")).grid(sticky="w")
        foot = tk.Frame(win, bg=bg)
        foot.grid(sticky="ew", pady=(18, 0))
        push(foot, "Help", lambda: show_help(topic("Where do I start?"), win)).pack(side="left")
        push(foot, "Cancel", win.destroy).pack(side="right")
        win.grab_set()
        root.wait_window(win)
        return answer

    def delete_form(name):
        """True only if the name was typed to confirm."""
        sure = False
        win, words = form("Delete " + name)
        red = "#a32020"

        def go():
            nonlocal sure
            sure = True
            win.destroy()

        words(f"This permanently deletes {name} from this computer. It cannot be undone.", True)
        words("Its entries, accounts, payments, settings and uploaded files are removed, and so are the earlier versions "
              "kept for Undo last update. Other competitions, and anything on your server, are not affected.")
        saved = m.backups_of(name)
        if saved:
            when = saved[-1].name[len(name) + 1:]
            words(f"Backup ZIPs are kept. The newest is from {when[6:8]}/{when[4:6]}/{when[:4]} at {when[9:11]}:{when[11:13]}. "
                  "Anything changed since then will be lost.")
        else:
            tk.Label(win, text=f"There is no backup of {name} here. To keep a copy, click Cancel, then Manage and Back up.",
                     font=(family, 10, "bold"), fg=red, bg=bg, anchor="w", justify="left", wraplength=600).grid(sticky="ew", pady=5)
        words(f"To confirm, type {name}")
        typed = tk.StringVar()
        entry = tk.Entry(win, textvariable=typed, font=(family, 10), fg=ink, width=40)
        entry.grid(sticky="w", ipady=5)
        foot = tk.Frame(win, bg=bg)
        foot.grid(sticky="ew", pady=(18, 0))
        yes = tk.Button(foot, text="Delete permanently", command=go, font=(family, 10, "bold"), borderwidth=0, padx=14,
                        pady=6, bg=red, fg="white", disabledforeground="#d9b3b3", activebackground="#7d1818",
                        activeforeground="white", state="disabled")
        yes.pack(side="right")
        push(foot, "Cancel", win.destroy).pack(side="right", padx=9)
        typed.trace_add("write", lambda *a: yes.configure(state="normal" if typed.get().strip() == name else "disabled"))
        entry.focus_set()
        win.grab_set()
        root.wait_window(win)
        return sure

    def update_form(name, prefer=None):
        """Returns (action, options) or None. prefer is the version to select, when it was just added from here."""
        answer = None
        win, words = form("Update " + name)
        current, choices = m.Site.load(name).release, m.update_choices(name)
        labels = [r + (" (now)" if r == current else "") + (" - your changed copy" if "-local-" in r else "") for r in choices]
        words(f"{name} runs BCOE&M {current}.")
        words("Update to", True)
        pick = ttk.Combobox(win, values=labels, state="readonly", font=(family, 10), width=40)
        pick.current(choices.index(prefer) if prefer in choices else len(labels) - 1)
        pick.grid(sticky="w")
        if prefer in choices:
            words(f"BCOE&M {prefer} has been added. {name} still runs {current} until you choose one of the buttons below.")
        words("Version not listed? Add it first. This window opens again when it is ready." if len(choices) > 1 else
              "No other version has been added yet. Updating to the same one collects PHP and database fixes.")
        push(win, "Add a newer version...", lambda: go("add-release")).grid(sticky="w", pady=(0, 6))
        words("Try on a copy first (recommended)", True)
        words(f"The manager makes the copy for you, updates it and opens it. {name} is paused briefly for a backup "
              "and is otherwise not changed.")
        words("Update now", True)
        words(f"{name} goes offline while it is backed up, updated and checked. If a check fails, it comes back as it was. "
              "You can also undo the update later.")

        def go(action):
            nonlocal answer
            answer = action, {"release": choices[pick.current()]}
            win.destroy()

        foot = tk.Frame(win, bg=bg)
        foot.grid(sticky="ew", pady=(14, 0))
        push(foot, "Help", lambda: show_help(topic("Update"), win)).pack(side="left", padx=(0, 40))
        push(foot, "Try on a copy first", lambda: go("try-update"), True).pack(side="right")
        push(foot, "Update now", lambda: go("update")).pack(side="right", padx=9)
        push(foot, "Cancel", win.destroy).pack(side="right")
        win.grab_set()
        root.wait_window(win)
        return answer

    def import_form(chosen):
        """Ask for everything an import needs in one place. Returns (export, folder, name) or None."""
        answer = None
        win = tk.Toplevel(root, bg=bg, padx=26, pady=20)
        win.title("Import existing site")
        win.transient(root)
        win.resizable(False, False)
        win.columnconfigure(0, weight=1)
        export, folder, name, found = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.StringVar()
        if chosen and m.Site.load(chosen).pending:
            name.set(chosen)  # finishing an earlier import that stopped part way

        def words(text, row, heading=False, **more):
            tk.Label(win, text=text, font=(family, 11, "bold") if heading else (family, 10), bg=bg,
                     fg=ink if heading else quiet, justify="left", anchor="w", wraplength=640, **more
                     ).grid(row=row, column=0, columnspan=2, sticky="ew", pady=(12, 2) if heading else (0, 5))

        def pick_export():
            path = filedialog.askopenfilename(parent=win, title="Choose the database export (.sql or .sql.gz)",
                filetypes=[("Database export", "*.sql *.gz"), ("All files", "*.*")])
            if path:
                export.set(path)

        def pick_folder():
            path = filedialog.askdirectory(parent=win, mustexist=True,
                title="Choose the folder you downloaded user_images and user_docs into")
            if path:
                folder.set(path)
                have = [n for n in m.FOLDERS if (Path(path) / n).is_dir()]
                found.set("Found: " + ", ".join(have) if have else folder_problem(path))

        def folder_problem(path):
            if Path(path).name in m.FOLDERS:
                return f"Choose the folder that holds {Path(path).name}, one level up."
            return "That folder does not contain user_images, user_docs or mods."

        def go():
            nonlocal answer
            path, wanted = folder.get(), name.get().strip().lower()
            try:
                if not export.get():
                    raise ValueError("Choose the database export first. Click 'How do I get these?' if you do not have one.")
                if path and not any((Path(path) / n).is_dir() for n in m.FOLDERS):
                    raise ValueError(folder_problem(path))
                if not wanted:
                    raise ValueError("Type a name for the copy.")
                check_name(wanted, "import")
            except ValueError as exc:
                messagebox.showerror("Not ready to import", str(exc), parent=win)
                return
            if not path and not messagebox.askokcancel("No uploaded files",
                    "Import the database only? Logos, scoresheets and custom modules will be missing.", parent=win):
                return
            answer = export.get(), path, wanted
            win.destroy()

        words("This makes a working copy of your existing BCOE&M site on this computer, so you can try it safely. When you are "
              "happy with it, you can upload the copy to a hosting server. Your existing site is not changed.", 0)
        words("1.  Database export (required)", 1, True)
        words("One .sql or .sql.gz file, exported from your existing site's database. It holds entries, accounts, payments, "
              "rules and settings.", 2)
        words("2.  Uploaded files (recommended)", 4, True)
        words("These are folders inside your existing website, next to its index.php file: user_images (logos), user_docs "
              "(scoresheets) and mods (only if you use custom modules). Download them into one folder on this computer, "
              "then choose that folder here.", 5)
        words("3.  Name for the copy", 8, True)
        words("For example winter-open-2027. Use lowercase letters, digits and hyphens.", 9)
        for row, value, fn in ((3, export, pick_export), (6, folder, pick_folder)):
            tk.Entry(win, textvariable=value, font=(family, 10), state="readonly", readonlybackground="white", fg=ink,
                     width=62).grid(row=row, column=0, sticky="ew", ipady=5)
            push(win, "Choose...", fn).grid(row=row, column=1, padx=(9, 0))
        tk.Label(win, textvariable=found, font=(family, 9), bg=bg, fg=hop, anchor="w").grid(
            row=7, column=0, columnspan=2, sticky="ew")
        entry = tk.Entry(win, textvariable=name, font=(family, 10), fg=ink)
        entry.grid(row=10, column=0, sticky="ew", ipady=5)
        words("Email and online payments are switched off in the copy.", 11)
        foot = tk.Frame(win, bg=bg)
        foot.grid(row=12, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        push(foot, "How do I get these?", lambda: show_help(topic("Import existing site"), win)).pack(side="left")
        push(foot, "Import", go, True).pack(side="right")
        push(foot, "Cancel", win.destroy).pack(side="right", padx=9)
        win.bind("<Escape>", lambda e: win.destroy())
        win.grab_set()
        root.wait_window(win)
        return answer

    def act(action, prefer=None):
        nonlocal busy, message, adding_for
        if busy:
            return
        name = selection()
        archive, options = None, {}
        if action == "new":
            answer = new_form()
            if not answer:
                return
            name, options = answer
            action = options.pop("from", "new")
        if action == "existing":
            action = existing_form()
            if not action:
                return
        if action == "restore":
            archive = filedialog.askopenfilename(parent=root, title="Choose your own trusted competition backup",
                initialdir=str(m.BACKUPS if m.BACKUPS.exists() else m.BASE), filetypes=[("Competition backup", "*.zip")])
            if not archive:
                return
        if action == "import":
            answer = import_form(name)
            if not answer:
                return
            archive, folder, name = answer
            options = {"uploads": folder or None}
        elif action == "restore":
            name = simpledialog.askstring("Import from a backup ZIP",
                "Choose a unique name, e.g. winter-open-2027.\nUse lowercase letters, digits and hyphens.", parent=root)
            if not name:
                return
            name = name.strip().lower()
            try:
                check_name(name, action)
            except ValueError as exc:
                messagebox.showerror("Choose another name", str(exc), parent=root)
                return
        elif not name and action not in ("refresh", "add-release"):
            return
        if action == "backup" and not messagebox.askokcancel("Back up competition",
                f"Briefly pause {name} to back up its database and uploads? The web service will restart afterwards.", parent=root):
            return
        if action == "delete" and not delete_form(name):
            return
        if action == "copy":
            suggestion = name[:30].rstrip("-") + "-copy"
            copy = simpledialog.askstring("Make a copy of " + name,
                f"This makes a separate copy of {name} to try things on.\n{name} is paused briefly and not changed. "
                "Email and payments\nare switched off in the copy.\n\nName for the copy:",
                initialvalue=suggestion, parent=root)
            if not copy:
                return
            options = {"copy": copy.strip().lower()}
            try:
                check_name(options["copy"], "new")
            except ValueError as exc:
                messagebox.showerror("Choose another name", str(exc), parent=root)
                return
        if action == "first-entry":
            number = simpledialog.askinteger("First entry number",
                f"Entries in {name} are numbered 1, 2, 3 and so on.\nTo start somewhere else, such as 101, type the number "
                "the next entry should get.\n\nIt must be higher than any entry already made. Existing entries keep\n"
                "their numbers. Do this before entries open.\n\nNumber for the next entry:",
                minvalue=1, maxvalue=999999, parent=root)
            if not number:
                return
            options = {"number": number}
        if action == "put-online":
            options = online_form(name)
            if not options:
                return
        if action == "update":
            answer = update_form(name, prefer)
            if not answer:
                return
            action, options = answer
            if action == "add-release":
                adding_for = name
        if action == "add-release":
            options = {}
            archive = version_form()
            if not archive:
                adding_for = None
                return
        if action == "rollback" and not messagebox.askokcancel("Undo last update",
                f"Return {name} to the copy kept before its last update?\n\n"
                "Entries, accounts and payments added since then will not be in that copy.", parent=root):
            return
        busy = True
        if action == "refresh":
            top.work(True)
        else:
            working({"new": "Brewing {}", "update": "Updating {}", "try-update": "Trying an update on a copy of {}", "copy": "Copying {}",
                     "import": "Importing {}", "restore": "Restoring {}", "backup": "Backing up {}", "rollback": "Undoing the last update of {}",
                     "delete": "Deleting {}", "stop": "Stopping {}", "put-online": "Getting {} ready to upload",
                     "first-entry": "Setting the first entry number of {}",
                     "add-release": "Adding a BCOE&M version"}.get(action, "Starting {}").format(name))
        enable()
        status.set({"delete": "Deleting the selected competition. Keep this window open.",
                    "copy": "Making a separate copy. Keep this window open.",
                    "put-online": "Making the files to upload. Keep this window open.",
                    "add-release": "Adding the version and checking that it builds. This can take several minutes.",
                    "try-update": "Making a copy and updating it. This can take several minutes.",
                    "import": "Importing the other server's data. Keep this window open.",
                    "update": "Backing up, brewing the new version and testing it. This can take several minutes.",
                    "rollback": "Returning to the copy kept before the update.",
                    "first-entry": "Setting the number the next entry will get.",
                    "new":"Brewing your competition. The first one can take several minutes, so grab a beer.",
                    "restore":"Verifying the archive and restoring a new competition.",
                    "backup":"Backing up the selected competition. Keep this window open.",
                    "refresh":"Checking Docker Desktop…", "stop":"Stopping the selected competition…"}.get(action, "Starting the site and checking the homepage…"))
        message = status.get()
        threading.Thread(target=perform, args=(action, name, archive, options), daemon=False).start()

    button(bar, "+ New competition", lambda: act("new"), True)
    button(bar, "Import existing", lambda: act("existing"))
    button(bar, "Help", show_help, side="right")
    widgets.pop()  # Help stays available while something is running
    button(actions, "Start and open", lambda: act("start"), True)
    # Looking after a competition, as opposed to using it, sits in one menu so the everyday buttons stand out.
    manage = tk.Menu(root, tearoff=0, font=(family, 11), bg="white", fg=ink, activebackground=beer.GLOW,
                     activeforeground=ink, borderwidth=1)
    for label, action in (("Stop", "stop"), ("Back up", "backup"), ("Make a copy", "copy"), (None, None),
                          ("First entry number", "first-entry"), (None, None),
                          ("Update", "update"), ("Undo last update", "rollback"), (None, None), ("Delete", "delete")):
        if label:
            manage.add_command(label="  " + label + "    ", command=lambda action=action: act(action))
        else:
            manage.add_separator()

    def show_manage(x, y):
        if not busy and selection():
            manage.tk_popup(x, y)

    button(actions, "Manage  \u25be", lambda: show_manage(manage_button.winfo_rootx(),
                                                          manage_button.winfo_rooty() + manage_button.winfo_height()))
    manage_button = widgets[-1]
    online = tk.Button(foot, text="Copy to web server  \u2192", command=lambda: act("put-online"), font=(family, 12, "bold"),
                       bg="#de8e1c", fg=ink, borderwidth=0, padx=22, pady=9, cursor="hand2", activebackground=beer.GLOW,
                       disabledforeground="#a8752f")  # the step people look for, so it stands apart
    online.grid(row=0, column=2, padx=(12, 0))
    widgets.append(online)
    row_actions.append(online)
    grid.bind("<<TreeviewSelect>>", enable)
    grid.bind("<Double-1>", lambda e: act("start") if grid.identify_row(e.y) else None)

    def right_click(e):
        row = grid.identify_row(e.y)
        if row and not busy:
            grid.selection_set(row)
            show_manage(e.x_root, e.y_root)

    grid.bind("<Button-3>", right_click)
    root.protocol("WM_DELETE_WINDOW", lambda: status.set("Wait for the current operation to finish before closing.") if busy else root.destroy())
    refresh()
    process()
    root.after(120, lambda: act("refresh"))
    root.after(15000, watch)
    root.mainloop()
