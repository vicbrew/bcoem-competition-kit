# Put a competition on the internet

These steps are also in the manager, under **Help**. They work with any provider that gives you a small Ubuntu Linux server. The names used by Amazon Lightsail and Azure are given where they help.

## Copy it to a web server

You need about an hour, a hosting account, a password manager, and FileZilla or a similar program for uploading files. Ordinary shared web hosting usually cannot run Docker, so you need a small server of your own. Use one server per competition.

### 1. Create the server

- System: plain Ubuntu, version 24.04 LTS or newer, with no extra software. Choose an LTS (long-term support) version.
- Size: 1 GB of memory, 2 processors and a 40 GB disk suit about 100 entrants. 512 MB of memory is not enough.
- Address: give it a fixed (static) IP address.
- Firewall: open ports 80 and 443 to everyone. Open port 22 to your own IP address only. Open nothing else.
- Sign-in key: download the key file it offers and keep it private.

On Amazon Lightsail, choose Linux, **OS Only**, then Ubuntu 24.04 LTS or a newer LTS version. Attach a static IP and set the firewall under **Networking**, for IPv4 and IPv6. Also tick the option that allows browser SSH. Do not choose Bitnami, LAMP or a container service.

On Azure, choose a **Virtual machine** with Ubuntu Server 24.04 LTS or a newer LTS version, SSH key sign-in and a static public IP. Set the firewall under **Networking**, **Inbound port rules**. Do not choose App Service.

### 2. Make the files to upload

In the manager, select your competition and click **Copy to web server**, then **First time on this server**. It makes two files, opens the folder that holds them, and shows the commands below with your own names filled in.

- `competition-server.tar.gz` is the software. It holds no entrant data or passwords.
- The ZIP is your competition. It contains personal data, so keep it private.

### 3. Upload both files

- In FileZilla, open **File**, **Site Manager**, **New site**.
- Choose **SFTP**, the server's IP address, **Key file**, and your key.
- The user is `ubuntu` on Lightsail, or the name you chose on Azure.
- Connect, then upload both files to `/home/ubuntu`, or `/home/` and your user name. FileZilla opens there.

If you see `bitnami` or existing website files, you are on a different server. Do not upload anything there.

### 4. Set up the server, once

Open a terminal on the server: **Connect using SSH** on Lightsail, or **Connect** on Azure. Run these one at a time:

```sh
tar -xzf competition-server.tar.gz
```

```sh
sudo bash competition-server/server/setup.sh
```

This installs Docker, automatic Linux security updates and the nightly backup. If Linux needs a restart, that happens at 4:30 am and the competition comes back by itself.

### 5. Load the competition

Use your own competition name in place of `NAME`. It uses the newest backup of that competition you uploaded. This takes several minutes.

```sh
competition restore NAME
```

To use a different backup, add its file name: `competition restore NAME FILE.zip`. To list the files, run `ls -lh *.zip`.

### 6. Go live

Take the server's public IP address from your hosting provider's page. Do not use the address in the terminal's prompt. That one is private.

To go straight to your own web address, add an **A record** for it, such as beerfest.example.com, with the server's IP address. If that name has an AAAA record, remove it unless it is this server's IPv6 address. Then run:

```sh
competition go-live NAME beerfest.example.com
```

Use the name, not the IP address. The security certificate is made for a name, so a bare IP address is refused.

**Optional: a test address first.** You can test without a domain, or before your own address points to the server. Change the dots in the IP address to hyphens and add `.sslip.io`. For example, 203.0.113.10 becomes `203-0-113-10.sslip.io`.

```sh
competition go-live NAME 203-0-113-10.sslip.io
```

Either way, it gets the security certificate and tells you when the site is ready. Open the address with https:// in front. Try signing in, registering, adding an entry, printing labels and downloading a scoresheet.

To change the address later, such as from the test address to your own, run `go-live` again with the new one.

### 7. Turn on email

Email passwords cannot be carried between servers. In **Admin**, **Preferences**, open the email settings, set **Update Password** to **Yes**, enter the password again and send a test email.

### Afterwards

The copy on your computer and the copy online are now separate. Entries made online do not appear on your computer, and changes made on your computer do not appear online. Set up backups next.

## Back up the server

Until you do this, backups exist only on the same server they are meant to protect, and only the 14 newest are kept.

First create private storage. For the best protection, use a different account or provider from the server.

- Amazon: create a private Lightsail bucket in your region. Turn on versioning. Under **Permissions**, create an access key.
- Azure: create a storage account with no public access. Turn on soft delete for blobs and containers. Create a container. Copy a key from **Access keys**.

Then run these on the server, one at a time:

```sh
competition setup-backups
```

```sh
competition nightly
```

```sh
competition health
```

The first command shows a backup password. **Save it in your password manager.** Without it, nobody can open the backups.

Every night at 3:15 am the competition pauses for a few seconds, is backed up, encrypted and stored. The storage keeps 14 daily, 8 weekly and 12 monthly backups. The server also keeps the 3 newest.

### Be told when a backup fails

Create a free check at a service such as healthchecks.io, with a one-day schedule. It tells you when a nightly backup fails or does not run, and on Mondays if the monthly update is overdue. Run this with the address it gives you:

```sh
competition alerts https://its-address
```

Also set an alert for the server itself with your hosting provider.

## Move a live site across

This is for a competition that already runs on another server. Do a practice run first: click **Import existing**, then **Import from another site**, put the copy online at a test address and check it. Then choose a quiet time for the real move.

1. On the old server, close entries and registration, then export the database. The user and database names are in its `site/config.php`.

```sh
mysqldump --no-tablespaces --hex-blob --default-character-set=utf8mb4 --result-file=live.sql -u USER -p DATABASE
```

2. Copy `live.sql`, `user_docs`, `user_images` and, if you use custom modules, `mods` into one folder called `final`. Upload that folder to the new server.
3. On the new server, load it with email and payments left on:

```sh
competition import beerfest-live final/live.sql --uploads final --keep-live
```

4. Compare the entry, account and payment counts it prints with the old site.
5. Change your live address's A record to the new server. When that has taken effect, usually within an hour, run:

```sh
competition go-live beerfest-live beerfest.example.com
```

6. Enter the email password again. Send a test email and make one small real payment.
7. Reopen entries, then delete the uploaded folder:

```sh
rm -r final
```

8. If your test copy is still online, remove its address with `competition take-down` and its name.

Keep the old server, stopped, until the competition is over. If something is wrong before you reopen entries, point the A record back.

## Look after the server

Run these on the server, using your own competition name.

Every week, and before entries open or judging starts:

```sh
competition health
```

Every month, collect fixes. Visitors see a "Back shortly" page for a few minutes. If it asks for a version, keep the same one. Do not do this in the week before judging unless you must. The health check shows the PHP version, and tells you when an update is overdue.

```sh
sudo apt update && sudo apt upgrade
```

```sh
competition update NAME
```

```sh
competition proxy-update
```

If an update causes trouble, go back. Entries made since the update are not in the earlier copy.

```sh
competition rollback NAME
```

To see what is on the server, and its address:

```sh
competition list
```

When the competition is over:

```sh
competition stop NAME
```

### What updates itself, and what does not

By itself:

- Linux security fixes. The server restarts at 4:30 am if one needs it.
- The HTTPS certificate.

When you run the command:

- PHP and the database: `competition update NAME`
- The web server, Caddy: `competition proxy-update`
- BCOE&M: add the new version and upload it. See **Move to a new BCOE&M version** below.

### Urgent security fix

Use this when you hear of a serious PHP security problem and do not want to wait for the monthly update. You do not need to upload anything, and BCOE&M stays on the same version.

1. Find the fixed PHP version for your branch, such as 8.3, on [php.net](https://www.php.net/).
2. Run this on the server. It downloads PHP and the database again, backs up, checks the new copy and only then switches to it. The site stays online while it builds.

```sh
competition update NAME --fresh
```

3. At the end it shows the PHP version before and now. Check that it is the fixed version or later. If it is not, the fix has not reached Docker yet, which can take a day or so. Try again later.
4. If the problem is in the web server instead, run:

```sh
competition proxy-update
```

If the risk is too serious to wait for a fix, take the site offline until it is ready. Your data is kept.

```sh
competition stop NAME
```

Undoing an update also brings back the old PHP, without the fix.

### Move to a new BCOE&M version

1. On your computer, select your competition and click **Manage**, then **Update**. Click **Add a newer version** and add it. Then click **Manage** and **Update** again, and **Try on a copy first**. The manager makes the copy for you.
2. Click **Copy to web server**, then **Update the software on my server**. Upload the file it makes, as you did the first time.
3. On the server, install it. Competitions and backups are not touched.

```sh
competition install
```

4. Update the competition. It asks which version to use.

```sh
competition update NAME
```

Each update keeps the earlier copy, so disk use grows. `README.md` explains how to remove old copies.

### If the server is lost

Practise this once before entries open.

1. Create a new server, upload the software and set it up, as in **Copy it to a web server**, steps 1 to 4.
2. Connect the same storage. Paste your saved backup password when asked.

```sh
competition setup-backups
```

3. Get the newest backup. It prints where it saved the file.

```sh
competition fetch NAME
```

4. Load that file, then go live as in step 6.

```sh
competition restore NAME THAT-FILE
```

## Server problems

### FileZilla or the terminal will not connect

Your own IP address may have changed. Update the port 22 rule in the server's firewall. Check the user name and key file.

### "This site can't be reached" or the website takes too long to respond

Port 443 is probably closed. Many providers, including Lightsail, open port 80 for you but not 443. `go-live` and `health` tell you when it looks closed.

- Lightsail: your server > **Networking** > **IPv4 Firewall** > **Add rule** > **HTTPS**.
- Azure: your server > **Networking** > **Add inbound port rule** > **HTTPS**.

Also check that `go-live` has finished and that the server is running. Open the web address, not the bare IP address.

### "No competition is public yet"

`go-live` has not run, or did not finish. Run it again and read its last lines.

### "Already exists here"

The competition has already been loaded. Go straight to `go-live`.

### "No such file" or "No backup ZIP was found"

To see the files you uploaded, run `ls -lh *.zip`. If nothing is listed, upload the backup ZIP again.

### Not sure the new software installed

`competition install` and `competition health` both show when the software was packaged. It should match the time shown when you made the upload file.

### "Does not point anywhere yet"

Check the A record. New records can take a while.

### "HTTPS is not working yet"

Check that the A record has this server's IP address and that ports 80 and 443 are open. Then run:

```sh
competition health
```

### Visitors see "Back shortly"

```sh
competition start NAME
```

### Email fails with error 535

The user name or password was refused. In the email settings, set **Update Password** to **Yes** and enter the password again. It goes back to No each time you open the page. With Amazon SES, use the SMTP password, not your secret access key.

## What has and has not been tested

Tested on a clean Ubuntu 24.04 system running on a PC: setup, import, restore, going live, update, undo, failed update, restart, nightly backup, and recovery from S3-type storage. It was also tested with memory limited to 900 MB, with 30 people browsing at once and an update while people were browsing. That used made-up data on a faster processor than a small cloud server has.

Used for real on a 1 GB Lightsail server: setup, loading a competition, a real security certificate, signing in, and email through Amazon SES.

Not yet tried for real: Lightsail buckets, Azure servers and storage, online payments, and moving a live site across.
