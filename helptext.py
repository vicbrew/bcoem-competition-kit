"""The words shown by the Help button. Each topic is (title, text).

Lines starting with '# ' are headings, '- ' or '1. ' list items, and '$ ' commands with a Copy button.
The pages about servers come from SERVER-GUIDE.md, so there is only one copy to keep right."""
from pathlib import Path
import re

import testdata


def server_pages():
    """Turn each '## ' part of SERVER-GUIDE.md into a help topic."""
    pages, command = [], False
    for line in (Path(__file__).parent / "SERVER-GUIDE.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            command = not command
        elif command:
            pages[-1][1].append("$ " + line)
        elif line.startswith("## "):
            pages.append((line[3:], []))
        elif pages:
            line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).replace("**", "").replace("`", "")
            pages[-1][1].append(line[2:] if line.startswith("### ") else line)
    return [(title, "\n".join(lines).strip()) for title, lines in pages if not title.startswith("What has")]


def next_steps(name, backup):
    """What to do with the files Copy to web server has just made. backup is None when only the software is updated."""
    upload = f"""# 1. Upload
From the folder that has just opened, upload {"these files" if backup else "this file"} to /home/ubuntu on your server:
- competition-server.tar.gz (the software)
""" + (f"- {backup} (your competition: private, contains personal data)\n" if backup else "") + """
If you sign in with a different user name, use /home/ and that name.
"""
    if not backup:
        return upload + f"""
# 2. Install it on the server
Open a terminal on the server and run:

$ competition install

# 3. Update the competition
It asks which version to use. If your competition has a different name on the server, use that name.

$ competition update {name}

Visitors see a "Back shortly" page while it is backed up, updated and checked. If a check fails, it comes back as it was."""
    return upload + f"""
No server yet? See Copy it to a web server in Help, step 1.

# 2. Set up the server, once
Open a terminal on the server and run these one at a time:

$ tar -xzf competition-server.tar.gz

$ sudo bash competition-server/server/setup.sh

# 3. Load your competition
This takes several minutes.

$ competition restore {name} {backup}

# 4. Go live
Find your server's public IP address on your hosting provider's page. The one in the terminal's prompt is private and will not work.

If your own web address already points to the server, with an A record holding that IP address, go straight to it. Replace the example address below:

$ competition go-live {name} beerfest.example.com

Use the name, not the IP address. The security certificate is made for a name.

Optional: to test before your own address is ready, change the dots in the IP address to hyphens and add .sslip.io:

$ competition go-live {name} 203-0-113-10.sslip.io

When it says the site is ready, open the address with https:// in front. To move from the test address to your own, run go-live again with the new one.

# 5. Finish
- Enter the email password again in Admin > Preferences, with Update Password set to Yes.
- Set up backups. See Back up the server in Help."""


IMPORT = """# What you need
1. The database export (required). One file ending in .sql or .sql.gz. It holds the entries, accounts, payments, rules, styles and settings.
2. The uploaded files (recommended). These are folders inside your existing website, next to its index.php file: user_images (logos) and user_docs (scoresheets and documents). If you use custom modules, include the mods folder as well.

Together they make a working copy on this computer. When you are happy with it, you can upload that copy to a hosting server. See Copy it to a web server.

You do not need the rest of the old website. BCOE&M itself is already in this kit.

Without the uploaded files the import still works, but logos, scoresheets and custom modules will be missing.

# Get the database export
Do this when nobody is entering or judging.

If your web host has phpMyAdmin:
- Open phpMyAdmin and click your BCOE&M database on the left.
- Click Export, choose Quick and SQL, then Export. A .sql file downloads.

If you only have a terminal on the server:
- The database name and user are in the old site's site/config.php. That file also holds the password, so do not share it.
- Run this with your own user and database names. It asks for the password:

$ mysqldump --no-tablespaces --hex-blob --default-character-set=utf8mb4 --result-file=live.sql -u USER -p DATABASE

- If it says mysqldump is not found, use mariadb-dump instead.
- Download live.sql with FileZilla, then delete it from the server.

A backup ZIP made by this manager is different. For that, click Import existing, then Choose a backup ZIP.

# Get the uploaded files
- Connect to the old server with FileZilla or your host's file manager.
- Open the main folder of your existing website. It contains index.php, and folders such as user_images, user_docs and mods.
- Download the whole user_images and user_docs folders, and mods if you use custom modules.
- Put them together in one folder on this computer. In the import form, choose the folder that holds them, not user_images itself.

# What happens
- Your old site is not touched. The import only reads the files you choose.
- The database is brought up to the BCOE&M version in this kit. The old site can be version 2.3.2 or later, but not newer than the kit.
- Email and online payments are switched off in the copy, so testing cannot email entrants or take money.

# Check afterwards
- Compare the number of entries and accounts with the old site.
- Sign in with your usual administrator account. Check logos, rules pages, labels and a scoresheet.
- Before going live, re-enter the email password in Admin > Preferences, and any member discount password. They cannot be carried across.
- Changes someone made to BCOE&M's own program files are not carried across.

These files contain entrants' personal details. Keep them private and delete copies you no longer need."""

TOPICS = [
    ("Where do I start?", """# Pick one
- Starting from scratch: click New competition.
- You already have a BCOE&M site somewhere else: click Import existing, then Import from another site.
- You have a backup ZIP made by this manager: click Import existing, then Choose a backup ZIP.

# How it works
- Set up or import your competition on this computer.
- Try it out. Nobody else can see it, and nothing you do here changes your public website.
- When you are happy with it, upload it to a hosting server so entrants can use it. See Copy it to a web server.

# Before you begin
Docker Desktop must be installed and running. See New to Docker? if you have not used it. The first build needs the internet and can take several minutes."""),
    ("New to Docker?", """# What is it?
Docker is a program, free for personal use and small clubs, that runs a website in its own sealed box, with everything the site needs already inside. You do not have to install a web server, PHP or a database yourself.

You do not need to learn Docker. This manager gives it the instructions.

# Set it up once
- Download Docker Desktop from docker.com and install it with the suggested options. Restart the computer if it asks.
- Open Docker Desktop and wait until it says it is running. You can skip signing in.
- Come back here. The list updates by itself within a few seconds.

# Each time
The manager starts Docker Desktop for you if it is not already running.

# Take care
Your competitions are stored inside Docker. In Docker Desktop, do not delete containers or volumes whose names start with bcoem, and do not use its reset or clean up options. Use Manage, then Back up, here to keep a copy outside Docker."""),
    ("Import existing site", IMPORT),
    ("New competition", """# An empty competition
Creates an empty BCOE&M site and opens its setup screens in your browser.

# A test competition
Creates a site already filled with made-up people and entries, so you can try things straight away. Choose how far along it is: entries open, judging day, or finished with results. It then opens its pages to look for errors. See Test logins.

# What you need
A short name, such as winter-open-2027. Use lowercase letters, digits and hyphens. The name is only a label for you. You choose the public competition name in the setup screens."""),
    ("Test logins", testdata.logins_page()),
    ("Back up", """# What it does
Briefly pauses the selected competition and saves everything in one ZIP in the backups folder: database, uploaded files and settings.

# When to use it
Before any big change, and to move a competition to a server or another computer.

# Keep it safe
The ZIP contains entrants' personal details. Keep a private copy somewhere other than this computer, and do not email it."""),
    ("Make a copy", """# What it does
Makes a separate copy of the selected competition, with its entries and uploads, under a new name. Changes to the copy never affect the original.

# When to use it
To try out settings, or to practise something before doing it for real. Email and payments are switched off in the copy.

To try a new BCOE&M version you do not need this. Click Manage, then Update, then Try on a copy first, and the copy is made for you.

When you have finished with a copy, select it and click Manage, then Delete."""),
    ("Delete", """# What it does
Permanently removes the selected competition from this computer, with its entries, accounts, settings, uploads and the earlier versions kept by updates. It cannot be undone. You are asked to type its name first.

# What it keeps
Backup ZIPs in the backups folder, your other competitions, and anything on your server. Backup ZIPs contain personal details, so delete those yourself when you no longer need them.

# When to use it
To clear away copies you have finished with. They take up disk space."""),
    ("Restore backup", """# What it does
Loads a backup ZIP as a separate competition under a new name. The original is not changed.

# What you need
A ZIP made by Back up (under Manage) in this manager, or by the nightly backup on your server. For a .sql file from another website, click Import existing, then Import from another site.

# When to use it
To look at old data, or to check that a backup works. Email and payments stay as they were in the backup, so take care with a copy of a live competition."""),
    ("Update", """# When a new BCOE&M version comes out
- Select your competition and click Manage, then Update, then Add a newer version. It has a button to open the releases page, where you download Source code (zip or tar.gz). Do not unpack it.
- Choose the downloaded file. The manager adds this kit's fixes and checks that it builds.
- The Update window opens again with the new version selected. Your competition has not changed yet.
- Click Try on a copy first. The manager makes the copy, updates it and opens it. Its name ends in -try. Look through it.
- If it looks right, select your original competition, click Manage and Update again, and choose Update now.

Versions older than the one this kit came with cannot be added. To bring in an older site, click Import existing, then Import from another site, which upgrades the copy.

If a version cannot be added, it is not used and no competition changes. The kit then needs adjusting for that version.

# Use your own changed copy of BCOE&M
- Edit your BCOE&M folder as usual.
- Click Manage, then Update, then Add a newer version, then Choose my folder.
- The Update window opens again with your copy selected, under a name such as 3.2.1-local-1. Click Try on a copy first or Update now. Until you do, the competition keeps running the version it had.
- It stays in the Update list. If you change more files, add the folder again and it becomes 3.2.1-local-2.

Your folder is only read. Passwords, uploaded files and backups in it are left out. Start from the official BCOE&M source, not from files taken out of this kit.

Imports use the newest official version. Use Update to move one to your own copy. For a new competition, you choose the version.

# Fixes only
Update to the version you already have to collect PHP and database fixes.

# Update a competition that is on a server
- Add it as above, then click Manage, then Update, then Try on a copy first.
- Click Copy to web server, then Update the software on my server. It makes the file to upload and shows what to do next.

Avoid updating in the week before judging."""),
    ("Undo last update", """# What it does
Returns the selected competition to the copy kept before its last update.

# Take care
Entries, accounts and payments added since the update are not in that copy. Using Undo again takes you back to the updated one."""),
    ("First entry number", """# What it does
Entries are numbered 1, 2, 3 and so on. First entry number, under Manage, lets the numbering start somewhere else, such as 101 or 201. Short numbers like 142 are easier for judges to write than the six-digit judging numbers.

# When to use it
Before entries open. The number must be higher than any entry already made, and existing entries keep their numbers. The competition is started if it is not running.

# Take care
- Updates, copies and backups keep the number.
- Archiving or purging entries inside BCOE&M starts the numbering at 1 again. Set it again for the next competition.
- To put these numbers on the bottles, choose the judging numbers that are the same as the entry numbers on BCOE&M's admin dashboard."""),
    ("Start, stop and problems", """# Start and stop
Start and open runs the selected competition and opens it in your browser. Stop, under Manage, closes it. Your data is kept.

# Setup not finished
BCOE&M's setup screens were not all completed. Click Start and open to carry on where you left off. If the browser says you are not allowed to see the page, sign in with the administrator account you made in the first step, then click Start and open again.

# Docker Desktop is not running
The manager starts it for you when you use a competition. If that does not work, open Docker Desktop from the Start menu, wait until it says it is running, then try again.

# Incomplete, run it again
An import or restore did not finish. Fix the problem shown, then do the same import or restore again with the same name.

# Could not complete the request
Read the black window that opened with this manager. The last few lines say what went wrong. Your existing competitions are kept."""),
    *server_pages(),
    ("About", """# BCOE&M
The competition website is BCOE&M, Brew Competition Online Entry and Management, by Geoff Humphrey and contributors. It is free, open-source software that competitions around the world have used since 2009. Entries, judging, scoring and results are all their work.

Its home page and documentation are at brewingcompetitions.com.

# This kit
The kit is a small helper around BCOE&M. It packages it so you can try it on this computer, test new versions on a copy, and move a competition to a server.

It is not an official BCOE&M release. Please send questions and problems with the kit to the people you got it from, not to the BCOE&M project.

# Licence
BCOE&M is shared under the GNU General Public License version 3, and so is this kit, with no warranty. See LICENSE and START-HERE.md in the kit folder."""),
]
