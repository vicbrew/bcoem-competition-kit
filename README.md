# BCOE&M competition kit

**New here? Read [START-HERE.md](START-HERE.md) first.** This page is the full reference for the manager.

Each competition has its own database, uploads, passwords and address. Double-click **Manage competitions.cmd** to use the manager. It needs Docker Desktop, which it starts for you, and Python 3.10 or newer with Tk.

**To put a competition on the internet, follow [SERVER-GUIDE.md](SERVER-GUIDE.md).** On this computer, the manager is for setting up and testing only: it uses plain HTTP on 127.0.0.1. Backups made here are not encrypted, and contain personal data once you import a real site.

## Look around or test a version, with made-up data

For organisers who want to see how BCOE&M works, and for developers testing a change. You need no server, and nothing in it is real.

Click **New competition** and choose how far along the test competition should be: entries open, judging day, or finished with results published. Pick the BCOE&M version to try. To try your own code, add it first: click **Add a newer version** in that window, then **Choose my folder**. The accounts and password are in **Help**, under **Test logins**.

The manager then signs in as an administrator, an entrant and a judge, opens every page it can reach, and reports crashes and database errors. It does the same after you update a test competition or try an update on a copy of one. To check again at any time, run `python manager.py check-pages NAME`. The last report is in `page-check.txt`.

A test competition cannot be put online, because its password is published here. The made-up data is in `testdata.py`.

## Check it once

Double-click **Test with Docker.cmd**. It creates temporary competitions with made-up data, tests import, backup, restore, update, undo and a deliberately failed update, then removes them. A second part tests the public-server features with test certificates. The results are saved in `selftest-result.txt` and `selftest-public-result.txt`. Do this before relying on anything below.

## Buttons

| Button | What it does |
| --- | --- |
| **Help** | Explains each button, and how to get the files an import needs. |
| **New competition** | Creates an empty site, or a **test competition** already filled with made-up people, entries and results. |
| **Import existing**, then **Import from another site** | Copies another BCOE&M server into a new competition. |
| **Import existing**, then **Choose a backup ZIP** | Loads a backup ZIP under a new name. |
| **Manage** | Opens the options below for the selected competition: Stop, Update, Undo last update, Make a copy and Delete. Right-clicking a competition does the same. |
| **Make a copy** | Makes a separate copy of the selected competition, with email and payments off. |
| **Start and open / Stop** | Data is kept when stopped. |
| **Add a newer version** | In the **New competition** and **Update** windows. Adds a downloaded BCOE&M release, or your own changed copy. |
| **Update** | Moves to a newer BCOE&M release, or collects PHP and MariaDB fixes on the same one. |
| **Undo last update** | Returns to the copy kept before the last update. |
| **Delete** | Permanently removes a competition and its earlier versions, after you type its name. Backup ZIPs are kept. |
| **Copy to web server** | Makes the files to upload to your server, opens their folder and shows the next steps. |
| **Back up** | Under **Manage**. Briefly pauses the site and saves a verified ZIP in `backups`. |

If a restore or import shows **Incomplete**, fix the cause shown in the console and run it again with the same name.

## Update safely

An update never changes the original application data:

1. The new version is built while the site stays online.
2. The site goes offline and a verified backup is made.
3. The backup is loaded into a new, separate copy, and BCOE&M updates that copy's database.
4. The manager checks the database version, BCOE&M's own error report, and the number of entries, accounts and payments.
5. If everything passes, the copy takes over the same address. If anything fails, the original starts again.

**Test it first:** click **Manage**, then **Update**, then **Try on a copy first**. The manager makes the copy, updates it and opens it. Look through it, then update the real one.

**Undo has a limit.** Entries, accounts and payments added after the update are not in the earlier copy.

Earlier copies stay on disk until you delete the competition (**Manage**, then **Delete**). `python -B manager.py list` shows them. When you are certain you no longer need one, remove just that one with `docker compose -p PROJECT-NAME down --volumes`.

### Add a new BCOE&M version

1. Select a competition and click **Manage**, **Update**, then **Add a newer version**. Click **Open releases page**. Download **Source code** (zip or tar.gz) and leave it packed.
2. Choose the downloaded file. The manager copies the current patches and builds it. It stops if a patch does not fit or the version needs a new setting. No competition is changed. A patch the new version already contains in full is skipped.
3. Select a competition, click **Manage**, then **Update**, then **Try on a copy first**.

If a patch only partly fits, it needs adjusting by someone comfortable with patches.

### Run your own changed copy

Click **Manage**, **Update**, **Add a newer version**, then **Choose my folder**, and pick your edited BCOE&M folder. It is added as `3.2.1-local-1`, then `-local-2` and so on. The kit's patches are applied on top, line endings changed by Git on Windows are put right, and changed PHP files are checked for mistakes. `site/config.php`, uploads, database files, keys and other private files are left out. The console lists what was left out and which files differ from the official version.

Imports use the newest official version, and so do new competitions unless you pick another. An official download with a version number you already have, such as a hotfix, is added as `3.2.1-build-1`.

### Change the PHP version

Edit `"php": "8.3"` in `stack/releases/<version>/release.json`, then click **Manage**, then **Update**, keep the same BCOE&M number and choose **Try on a copy first**. Change PHP and BCOE&M in separate updates, so you know which one caused a problem.

## Your configuration

| Where | What |
| --- | --- |
| `stack/config.php` | Replaces BCOE&M's `site/config.php` for every release. Updates never overwrite it. |
| `competitions/<name>.json` | Settings for one event: table prefix and `session_minutes`. Included in backups. |
| `stack/releases/<version>/patches` | Every change made to BCOE&M's own files, including `paths.php` and `.htaccess`. |
| Docker, per event | Uploaded documents, images and custom modules. Included in backups. |
| The database | Preferences, PayPal and email settings, entries and accounts. |

After editing `stack/config.php`, use **Manage**, then **Update**, for it to take effect. Never put a password in it: database passwords are generated and stored in Docker.

## Import your live site

Do a test import first. It only reads the files you give it.

1. **On the live server, export the database.** Locking matters because BCOE&M mixes MyISAM and InnoDB tables. Replace the user and database names:

   ```sh
   mariadb-dump --lock-all-tables --hex-blob --default-character-set=utf8mb4 --result-file=live.sql -u USER -p DATABASE
   ```

   Do not use `--databases`. The site pauses for writes while this runs.
2. **Copy `live.sql`, `user_docs`, `user_images` and `mods`** to one private folder on this computer. `mods` exists only if you use custom modules.
3. Click **Import existing**, then **Import from another site**. Choose `live.sql`, then that folder, then a name.
4. The table prefix is detected, email and online payments are switched off, and the database is updated. Read the entry, account and payment counts in the console.
5. Sign in with a live administrator account. Check rules pages, logos, printing and a scoresheet. Markdown is on in 3.2.1 but was off by default in 3.1.0, so check formatted text closely.
6. Re-enter the SMTP password and any member discount password under **Admin > Preferences**. BCOE&M encrypts them with the old server's database password, so they cannot be carried across.

The live `config.php` is not needed. If you changed `paths.php` or other BCOE&M files there, those edits must become patches.

## Custom modules

BCOE&M keeps each module's registration in the database and its code in the `mods` folder. Both are needed, and both are included in imports, backups, restores and updates.

To add or replace module files later, put them in a folder and run:

```powershell
python -B manager.py add-modules beerfest-copy C:\private\mods
```

It lists registered modules whose files are missing and checks each file for PHP errors. Then register or enable the module in BCOE&M's admin area.

Modules are PHP code with full access to the competition's data. Add only code you wrote or trust, and retest each one after changing BCOE&M or PHP versions. The website can run modules but cannot change them.

## Command line

```powershell
python -B manager.py list
python -B manager.py add-release C:\path\to\download-or-folder
python -B manager.py update beerfest-copy --release 3.3.0
python -B manager.py rollback beerfest-copy
python -B manager.py import beerfest-copy C:\private\live.sql --uploads C:\private
python -B manager.py --help
```

`import --keep-live` leaves email and payments switched on. Use it only for a final cutover.

## Backups

Use only your own backup ZIPs. Checksums catch damage, not tampering. Copy backups to an encrypted disk elsewhere. Each backup records its BCOE&M release, so older backups still restore after you add newer releases. Keep old folders under `stack/releases` for that reason.

To move to another computer, copy this whole folder except `competitions`, then restore a backup there. Restoring needs internet access the first time, to build the image.

Updates, imports and restores need spare disk space for another copy. The manager refuses below 3 GB free and warns below 10 GB.

## Scoresheet privacy

BCOE&M 3.2.1 lets any signed-in entrant download another entrant's uploaded scoresheet, either by guessing its number or by altering a link. `11-scoresheets.patch` limits entrants to their own, after release. Competitions created before this patch need **Update** to receive it.

The application derives from [BCOE&M 3.2.1](https://github.com/geoffhumphrey/brewcompetitiononlineentry/tree/9990ab860187770535269659f7499d1a74f23bba) under the GPL, with patches for PHPMailer, jQuery, DataTables, js-cookie, Marked with DOMPurify, and reveal.js.
