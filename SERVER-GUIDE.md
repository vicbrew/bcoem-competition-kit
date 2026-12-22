# Put a competition on the internet

The same steps work on Amazon Lightsail and Azure. Use one small server per competition.

You need: a web address you control, about an hour, and a password manager.

## 1. Create the server

| | Amazon Lightsail | Azure |
| --- | --- | --- |
| Create | **Instance**, Linux, **OS Only**, Ubuntu 24.04 | **Virtual machine**, Ubuntu Server 24.04, SSH key sign-in |
| Size | 1 GB memory, 2 vCPUs | 1 GB memory or more, 2 vCPUs |
| Disk | 40 GB | 40 GB or more |
| Fixed address | **Networking > Attach static IP** | Public IP, **Static** |
| Firewall | **Networking**, IPv4 and IPv6 | **Networking > Inbound port rules** |

This suits a competition of about 100 entrants. 512 MB is not enough.

Do not choose a Bitnami, LAMP, container service or App Service option.

Open ports **80** and **443** to everyone. Limit **22** to your own IP address. On Lightsail, also tick the option that allows browser SSH. Open nothing else.

## 2. Point a test address at it

Where you manage your domain, add an **A record**, for example `test.example.com`, with the server's fixed IP address. Leave your live address alone for now. If the name already has an AAAA record, remove it unless it is this server's IPv6 address.

## 3. Upload two files

1. On your computer, double-click **Make upload package.cmd**. It creates `upload\competition-server.tar.gz`. It holds the software only, with no entrant data or passwords.
2. In the manager, select your competition and click **Back up**. The ZIP is in `backups`. It contains personal data, so delete stray copies.
3. In FileZilla, open **File > Site Manager > New site**. Choose **SFTP**, the server's IP address, **Key file**, and your `.pem` key. The user is `ubuntu` on Lightsail, or the name you chose on Azure.
4. Copy both files across.

## 4. Set up the server, once

Open a terminal on the server: **Connect using SSH** on Lightsail, or **Connect** on Azure. Then run these two lines:

```sh
tar -xzf competition-server.tar.gz
sudo bash competition-server/server/setup.sh
```

It installs Docker, automatic Linux security updates and the nightly backup. If Linux needs a restart, that happens at 4:30 am and the competitions come back by themselves.

## 5. Load the competition and go live

Use your own names. The first `restore` takes several minutes.

```sh
competition restore beerfest-2027 beerfest-rehearsal-20261222-150000-abc123.zip
competition go-live beerfest-2027 test.example.com
```

`go-live` gets the security certificate and tells you when the site is ready. Open it and try signing in, registering, adding an entry, printing labels and downloading a scoresheet.

Then, in **Admin > Preferences**, re-enter the email password and send a test email. Passwords for email cannot be carried between servers.

## 6. Connect backup storage

Until you do this, backups exist only on the same server they are meant to protect.

| Amazon | Azure |
| --- | --- |
| Create a private Lightsail bucket in your region. Turn on versioning. Under **Permissions**, create an access key. | Create a storage account with no public access. Turn on soft delete for blobs and containers. Create a container. Copy a key from **Access keys**. |

For the best protection, use storage in a different account or cloud from the server.

```sh
competition setup-backups
competition nightly
competition health
```

`setup-backups` shows a backup password. **Save it in your password manager.** Without it, nobody can open the backups.

Every night at 3:15 am the competition pauses for a few seconds, is backed up, encrypted and stored. It keeps 14 daily, 8 weekly and 12 monthly backups.

**To be told when a backup fails**, create a free check at a service such as healthchecks.io with a one-day schedule, then run `competition alerts https://its-address`. Also set a Lightsail or Azure alert for the server itself.

## 7. Move your live site across

Rehearse everything above first. Choose a quiet time.

1. On the old server, close entries and registration, then export the database. The user and database names are in its `site/config.php`:

   ```sh
   mariadb-dump --lock-all-tables --hex-blob --default-character-set=utf8mb4 --result-file=live.sql -u USER -p DATABASE
   ```

2. Copy `live.sql`, `user_docs`, `user_images` and, if you have it, `mods` into one folder. Upload that folder to the new server, here as `final`.
3. On the new server, load it with email and payments left on:

   ```sh
   competition import beerfest-live final/live.sql --uploads final --keep-live
   ```

4. Compare the entry, account and payment counts it prints with the old site.
5. Change your live address's A record to the new server. When the new address has taken effect, usually within an hour:

   ```sh
   competition go-live beerfest-live beerfest.example.com
   ```

6. Re-enter the email password. Send a test email and make one small real payment.
7. Reopen entries. Delete the `final` folder: `rm -r final`.
8. Run `competition take-down beerfest-2027` to remove the test address.

Keep the old server, stopped, until the competition is over. If something is wrong before you reopen entries, point the A record back.

## Looking after it

| Command | When |
| --- | --- |
| `competition health` | Weekly, and before entries open or judging starts |
| `sudo apt update && sudo apt upgrade` | Monthly. Updates Docker. Sites pause briefly. |
| `competition update NAME` | Monthly. Collects PHP and database fixes. Visitors see a "Back shortly" page. |
| `competition proxy-update` | Monthly. Updates Caddy, which handles HTTPS. |
| `competition rollback NAME` | If an update causes trouble. Entries made since the update are not in the earlier copy. |
| `competition list` | Shows the competition, any test copies, and their addresses |
| `competition stop NAME` | When a competition is over |

Do not update in the week before judging unless you must.

To install a newer version of this software, repeat step 3 for the package only, and step 4. Competitions and backups are not touched. Then run `competition update NAME`.

Each update keeps the earlier copy, so disk use grows. `README.md` explains how to remove old copies.

## If the server is lost

1. Create a new server and do steps 1, 2 and 4.
2. Run `competition setup-backups` with the same storage details, and paste your saved backup password when asked.
3. Run `competition fetch beerfest-live`. It prints where it saved the newest backup.
4. Run `competition restore beerfest-live THAT-FILE`, then `go-live` as in step 5.

Practise this once before entries open.

## If something does not work

| What you see | What to check |
| --- | --- |
| `does not point anywhere yet` | The A record. New records can take a while. |
| `HTTPS is not working yet` | The A record has this server's IP, and ports 80 and 443 are open. Then `competition health`. |
| "Back shortly" page | `competition start NAME` |
| Nothing loads at all | The server is running in the Lightsail or Azure console, and its firewall |

## What has and has not been tested

Tested on a clean Ubuntu 24.04 system running on a PC: setup, import, restore, going live, update, undo, failed update, restart, nightly backup, and recovery from S3-type storage.

It was also tested with memory limited to 900 MB: 30 people browsing at once, and an update while people were browsing. There were no errors and no memory failures. That used made-up data with almost no entries, on a faster processor than a small cloud server has.

Not yet tested, because they need a real server and account: a real security certificate, Lightsail buckets, Azure storage, real email and real payments. Step 5 and step 6 check each of these. Rehearse on the test address before moving the live site.
