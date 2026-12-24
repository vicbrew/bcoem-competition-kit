# Start here

This kit is a small helper for [BCOE&M](https://github.com/geoffhumphrey/brewcompetitiononlineentry), the free, open-source competition website by Geoff Humphrey and contributors. It packages BCOE&M 3.2.1 so that you set up and test on your own computer, then move the site to a small cloud server.

**Just want to look around?** Do steps 1 to 3 below, then click **New competition** and choose a test competition. It comes filled with made-up people, entries and judges. The sign-in details are in **Help**, under **Test logins**.

## What you need

- A Windows PC with at least 8 GB of memory and 20 GB of free disk space
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), installed and opened once to finish its setup screens
- [Python 3](https://www.python.org/downloads/), version 3.10 or newer. Tick **Add python.exe to PATH** when installing.
- To go public: an Amazon Lightsail or Azure account, a web address you control, and some confidence pasting commands into a terminal

## Your first competition

1. Download this kit and unzip it to a simple folder, such as `C:\competition-kit`.
2. Double-click **Manage competitions.cmd**.
3. If Docker Desktop is not running, the manager starts it for you. This can take a minute or two.
4. Click **New competition** and give it a short name, such as `winter-open-2027`. The first one takes several minutes.
5. Your browser opens the setup screens. Work through them all. Setup is only possible on your own computer, never on the public server.
6. Want to see one already in full swing? Click **New competition** again and choose a test competition. It comes with made-up people, entries and results. The sign-in details are in **Help**, under **Test logins**.
7. Look around, add some made-up entries, then click **Manage** and **Back up**.

Already running BCOE&M somewhere? Click **Import existing**, then **Import from another site** instead. See [README.md](README.md).

## Put it on the internet

In the manager, select your competition and click **Copy to web server**. The full steps are under **Help**, and in [SERVER-GUIDE.md](SERVER-GUIDE.md). Use one small server per competition. The Lightsail plan with 1 GB of memory suits about 100 entrants.

The server's clock is set to Melbourne time. Elsewhere, change `Australia/Melbourne` in `server/setup.sh` and `stack/app.ini` before you click **Copy to web server**.

## Keep private

Never share or publish these. Git already ignores them.

| Folder | Why |
| --- | --- |
| `backups` | Names, addresses and entries of real people |
| `competitions` | Your own competition settings |
| `server-data` | Backup storage keys |

Whoever runs a competition is responsible for its entrants' personal data, its server and its updates.

## Licence and changes

BCOE&M is by Geoff Humphrey and contributors, under the GNU General Public License version 3. This kit is shared under the same licence, in [LICENSE](LICENSE), with no warranty. It is not an official BCOE&M release, so please do not send problems with this kit to that project.

The original source is included unmodified as `stack/releases/3.2.1/upstream.tar.gz`. Every change to it, made in December 2026, is in `stack/releases/3.2.1/patches`:

| Patch | Change |
| --- | --- |
| 01 to 05 | Newer versions of bundled libraries with known security problems |
| 10 | Running inside Docker |
| 11 | Entrants can download only their own scoresheets |
