"""Public server features: HTTPS through Caddy, encrypted off-site backups and health checks.

manager.py loads this module and sets m to itself."""
import getpass
import http.client
import ipaddress
import io
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

m = None
BASE = Path(__file__).resolve().parent
DATA = BASE / "server-data"  # private: holds the backup storage keys
PROJECT = "bcoem-proxy"
NETWORK = "bcoem-public"
RESTIC = "restic/restic:0.20.0"
HOST = "competitions"
KEEP = ("--keep-daily", "14", "--keep-weekly", "8", "--keep-monthly", "12")
UPDATE_DAYS = 35  # warn when PHP and Linux packages in a competition are older than this
KEEP_LOCAL = 3  # on the server, once each backup is also in separate storage
KEEP_LOCAL_ONLY = 14  # on the server, while there is no separate storage
DEFAULTS = {"http": 80, "https": 443, "test_certificates": False, "alert_url": ""}
PAGE = ('<!doctype html><meta name="viewport" content="width=device-width"><title>Back shortly</title>'
        '<body style="font-family:sans-serif;max-width:32em;margin:15vh auto;padding:0 1em">'
        '<h1>Back shortly</h1><p>This competition site is being maintained. Please try again in a few minutes.</p>')


def settings():
    f = DATA / "server.json"
    return {**DEFAULTS, **(json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {})}


def private_write(path, text):
    DATA.mkdir(mode=0o700, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".new")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    tmp.replace(path)


def public_sites():
    return [s for s in m.sites() if s.domain and not s.pending]


# ------------------------------------------------------------------- Caddy

def caddyfile(sites, options):
    lines = ["# Written by manager.py. Changes here are lost."]
    if options["test_certificates"]:
        lines += ["{", "\tlocal_certs", "\tskip_install_trust", "}"]
    if not sites:
        lines += [":80 {", "\trespond 404", "}"]
    unavailable = ["\t\theader Content-Type \"text/html; charset=utf-8\"", "\t\theader Retry-After 300",
                   f"\t\trespond `{PAGE}` 503"]
    for s in sites:
        lines += [s.domain + " {", "\tlog", "\theader Strict-Transport-Security \"max-age=2592000\"", "\theader -Server"]
        if s.offline:
            lines += ["\troute {", *unavailable, "\t}"]
        else:
            lines += ["\tencode gzip", "\trequest_body {", "\t\tmax_size 25MB", "\t}",
                      f"\treverse_proxy {s.project}:80",
                      "\thandle_errors 502 503 504 {", *unavailable, "\t}"]
        lines.append("}")
    return "\n".join(lines) + "\n"


def network():
    r = m.dock("network", "ls", "--filter", f"name=^{NETWORK}$", "--format", "{{.Name}}", stdout=subprocess.PIPE)
    if NETWORK not in r.stdout.decode().split():
        m.dock("network", "create", NETWORK, stdout=subprocess.DEVNULL)


def proxy(*args, **kw):
    o = settings()
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    env.update(PROXY_HTTP=str(o["http"]), PROXY_HTTPS=str(o["https"]), PROXY_NETWORK=NETWORK,
               PROXY_CONFIG=(DATA / "caddy").as_posix(), COMPOSE_DISABLE_ENV_FILE="1", COMPOSE_PROGRESS="quiet")
    return m.dock("compose", "-p", PROJECT, "-f", "proxy/compose.yaml", *args, env=env, **kw)


def refresh():
    """Point Caddy at the current copy of every public competition."""
    folder = DATA / "caddy"
    DATA.mkdir(mode=0o700, exist_ok=True)
    folder.mkdir(exist_ok=True)
    (folder / "Caddyfile").write_text(caddyfile(public_sites(), settings()), encoding="utf-8", newline="\n")
    network()
    proxy("up", "-d", "--wait", "--wait-timeout", "90")
    try:
        proxy("exec", "-T", "caddy", "caddy", "reload", "--config", "/etc/caddy/Caddyfile", stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as e:
        raise RuntimeError("Caddy refused its new settings and kept the old ones:\n" + e.stderr.decode(errors="replace")[-800:]) from None


def https_status(domain):
    """Ask this server's own Caddy for the site, checking its certificate. Returns (status, days left)."""
    o = settings()
    context = ssl.create_default_context()
    if o["test_certificates"]:
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", o["https"]), timeout=15) as raw:
        with context.wrap_socket(raw, server_hostname=domain) as s:
            cert = s.getpeercert()
            conn = http.client.HTTPSConnection(domain)
            conn.sock = s
            conn.request("GET", "/", headers={"User-Agent": "competition-manager"})
            status = conn.getresponse().status
    days = int((ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) / 86400) if cert else None
    return status, days


def outside(domain):
    """Whether visitors can reach HTTPS here. A cloud firewall that blocks port 443 also blocks this server's own
    call to its public address, while Caddy answers on the inside either way."""
    if settings()["test_certificates"]:
        return True
    try:
        socket.create_connection((domain, 443), timeout=8).close()
        return True
    except OSError:
        return False


FIREWALL = ("port 443 looks closed, so browsers cannot open the site. Open it in your hosting provider's firewall.\n"
            "           Lightsail: your server > Networking > IPv4 Firewall > Add rule > HTTPS.\n"
            "           Azure: your server > Networking > Add inbound port rule > HTTPS.")


def go_live(name, domain):
    domain = m.valid_domain(str(domain).strip().lower())
    site = m.Site.load(name)
    if site.pending or site.trial:
        raise ValueError(f"{name} is incomplete. Finish the restore, or run: start {name}")
    taken = next((s.name for s in m.sites() if s.domain == domain and s.name != name), None)
    if taken:
        raise ValueError(f"{domain} belongs to {taken}. Run take-down {taken} first.")
    if not settings()["test_certificates"]:
        try:
            found = sorted({a[4][0] for a in socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)})
        except OSError:
            raise ValueError(f"{domain} does not point anywhere yet. Add a DNS A record with this server's public IP, "
                             "wait a few minutes and try again. Nothing was changed.") from None
        private = [a for a in found if not ipaddress.ip_address(a).is_global]
        if private:
            raise ValueError(f"{domain} points to {private[0]}, which visitors cannot reach. Use the server's public IP address. "
                             "It is on your hosting provider's page for this server, and is not the one in this terminal's "
                             "prompt. Nothing was changed.")
        m.say(f"{domain} points to {', '.join(found)}. This must be this server's public IP address.")
    site.start()
    if not site.set_up():
        raise ValueError(f"{name} was uploaded before its setup screens were finished, so it cannot go live.\n"
                         "1. On your own computer, click Start and open and finish the setup screens.\n"
                         f"2. Here, remove this empty copy: competition delete {name}\n"
                         "3. Click Copy to web server again, upload the new backup ZIP, then restore it and go live as before.")
    m.refuse_test(site)
    before, site.domain = site.domain, domain
    site.save()
    try:
        site.start()
    except BaseException:
        m.say("It did not start with the public address. Going back.")
        site.domain = before
        site.save()
        site.start()
        refresh()
        raise
    m.say("Waiting for the security certificate.")
    problem = None
    for _ in range(24):
        try:
            status, _days = https_status(domain)
            if status < 500:
                m.say(f"\n{name} is live at {site.url}")
                if not outside(domain):
                    m.say("\nOne thing left: " + FIREWALL)
                return site
            problem = f"status {status}"
        except (OSError, http.client.HTTPException) as e:
            problem = e
        time.sleep(5)
    raise RuntimeError(f"The site is running, but HTTPS is not working yet ({problem}). Check that {domain} points to this "
                       "server and that ports 80 and 443 are open in the cloud firewall. Caddy keeps trying by itself. "
                       "Check again later with: health")


def take_down(name):
    site = m.Site.load(name)
    if not site.domain:
        raise ValueError(f"{name} has no public address.")
    old, site.domain = site.domain, ""
    site.save()
    refresh()
    site.start()
    m.say(f"{old} no longer shows {name}. Its data is kept.")


# --------------------------------------------------------- off-site backups

def offsite():
    return (DATA / "backup.env").is_file()


def restic(*args, env_file=None, **kw):
    m.BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    return m.dock("run", "--rm", "--env-file", str(env_file or DATA / "backup.env"),
                  "-v", f"{m.BACKUPS.resolve().as_posix()}:/data", "-v", "bcoem-restic-cache:/root/.cache/restic",
                  RESTIC, *args, **kw)


def connect_offsite(values):
    """Save the storage details only after they are proven to work."""
    for k, v in values.items():
        if not v or not v.isprintable() or v != v.strip():
            raise ValueError(f"{k} is empty or contains a stray space or line break.")
    trial = DATA / "backup-trial.env"
    private_write(trial, "".join(f"{k}={v}\n" for k, v in values.items()))
    try:
        try:
            restic("init", env_file=trial, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except subprocess.CalledProcessError as e:
            if b"already" not in e.stderr:
                raise RuntimeError("Could not use that storage:\n" + e.stderr.decode(errors="replace").strip()) from None
            try:  # storage from an earlier server: the password must match
                restic("cat", "config", env_file=trial, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            except subprocess.CalledProcessError:
                raise RuntimeError("That storage already holds backups made with a different password.") from None
        trial.replace(DATA / "backup.env")
    finally:
        trial.unlink(missing_ok=True)


def setup_backups():
    kind = input("Where should backups go?  1 = Amazon (S3 or Lightsail bucket)   2 = Azure storage: ").strip()
    values = {}
    if kind == "1":
        region = input("Region, e.g. ap-southeast-2: ").strip()
        bucket = input("Bucket name: ").strip()
        if not re.fullmatch("[a-z0-9-]+", region) or not re.fullmatch("[a-z0-9.-]{3,63}", bucket):
            raise ValueError("That region or bucket name does not look right.")
        values.update(RESTIC_REPOSITORY=f"s3:https://s3.{region}.amazonaws.com/{bucket}/competitions", AWS_DEFAULT_REGION=region,
                      AWS_ACCESS_KEY_ID=input("Access key ID: ").strip(),
                      AWS_SECRET_ACCESS_KEY=getpass.getpass("Secret access key (hidden): ").strip())
    elif kind == "2":
        account = input("Storage account name: ").strip()
        container = input("Container name: ").strip()
        if not re.fullmatch("[a-z0-9]{3,24}", account) or not re.fullmatch("[a-z0-9-]{3,63}", container):
            raise ValueError("That account or container name does not look right.")
        values.update(RESTIC_REPOSITORY=f"azure:{container}:/competitions", AZURE_ACCOUNT_NAME=account,
                      AZURE_ACCOUNT_KEY=getpass.getpass("Storage account key (hidden): ").strip())
    else:
        raise ValueError("Type 1 or 2.")
    old = getpass.getpass("Backup password, if this storage already has backups. Otherwise press Enter: ").strip()
    password = old or "-".join(secrets.token_hex(3) for _ in range(5))
    if not old:
        print(f"\nYour new backup password:\n\n    {password}\n\nSave it in your password manager now, away from this server."
              "\nWithout it, nobody can open the backups. Nobody can recover it.\n")
        if input("Type the password back to confirm you saved it: ").strip() != password:
            raise ValueError("That did not match. Nothing was saved. Run setup-backups again.")
    values["RESTIC_PASSWORD"] = password
    connect_offsite(values)
    m.say("Backup storage works. Run nightly now to make the first backup.")


def ping(ok):
    url = settings()["alert_url"]
    if not url:
        return
    try:
        urllib.request.urlopen(url if ok else url.rstrip("/") + "/fail", timeout=15).close()
    except (OSError, ValueError) as e:
        m.say(f"WARNING: could not reach the monitoring address ({type(e).__name__}).")


def alerts(address):
    if address != "off" and not address.startswith("https://"):
        raise ValueError("Give an https address, or the word off.")
    f = DATA / "server.json"
    saved = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    saved["alert_url"] = "" if address == "off" else address
    private_write(f, json.dumps(saved, indent=2) + "\n")
    m.say("Saved. It is called after every nightly backup.")


def outdated(site):
    """Days since this competition was last updated, if that is too long ago. Otherwise None."""
    built = site.built()
    days = int((time.time() - built) / 86400) if built else 0
    return days if days > UPDATE_DAYS else None


def nightly():
    """Back up every public competition. One failure never stops the others."""
    problems, done = [], []
    folder = m.BACKUPS / "nightly"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    sites = public_sites()
    if not sites:
        m.say("No competition is public yet. Nothing to back up.")
    for s in sites:
        try:
            if not s.running():
                raise RuntimeError("it is stopped")
            made = s.backup()
            made = made.replace(folder / made.name)
            if offsite():
                restic("backup", "--quiet", "--host", HOST, "--tag", s.name, f"/data/nightly/{made.name}")
            # Older copies go only once this one is safely made, and stored if there is storage.
            own = sorted(f for f in folder.glob("*.zip") if re.fullmatch(re.escape(s.name) + r"-\d{8}-\d{6}-[0-9a-f]{6}\.zip", f.name))
            for f in own[:-(KEEP_LOCAL if offsite() else KEEP_LOCAL_ONLY)]:
                f.unlink()
            done.append(s.name)
        except Exception as e:
            problems.append(f"{s.name} was not backed up: {e}")
    if sites and not offsite():
        problems.append("Backups exist only on this server. Run setup-backups.")
    elif done:
        try:
            restic("forget", "--quiet", "--host", HOST, "--group-by", "host,tags", *KEEP, "--prune")
            if time.localtime().tm_wday == 6:
                restic("check", "--quiet")
        except Exception as e:
            problems.append(f"Tidying or checking the stored backups failed: {e}")
    private_write(DATA / "last-backup.json", json.dumps(dict(time=time.time(), done=done, problems=problems), indent=2) + "\n")
    late = [s.name for s in sites if outdated(s)]
    if late:
        m.say("Due for an update: " + ", ".join(late))
    # Mondays only, so a late update never hides a failed backup on the other days.
    ping(not problems and not (late and time.localtime().tm_wday == 0))
    if problems:
        raise RuntimeError("\n".join(problems))
    m.say("Backed up: " + (", ".join(done) or "nothing"))


def fetch(name):
    m.valid_name(name)
    if not offsite():
        raise ValueError("Connect the backup storage first: setup-backups")
    r = restic("snapshots", "--json", "--host", HOST, "--tag", name, stdout=subprocess.PIPE)
    snaps = sorted(json.loads(r.stdout) or [], key=lambda s: s["time"])
    if not snaps:
        raise ValueError(f"No stored backup is named {name}.")
    path = snaps[-1]["paths"][0]
    dest = m.BACKUPS / ("fetched-" + Path(path).name)
    with dest.open("wb") as out:
        os.chmod(dest, 0o600)
        restic("dump", "--quiet", snaps[-1]["id"], path, stdout=out)
    m.say(f"Backup of {snaps[-1]['time'][:16].replace('T', ' ')} saved to {dest}")
    return dest


# ------------------------------------------------------------ health, package

def health():
    problems = []

    def line(ok, text):
        m.say(("OK       " if ok else "PROBLEM  ") + text)
        if not ok:
            problems.append(text)

    stamp = BASE / "PACKAGED"
    if stamp.is_file():
        m.say(f"         Software packaged {stamp.read_text(encoding='utf-8').strip()}")
    sites = public_sites()
    if not sites:
        waiting = [s.name for s in m.sites() if not s.pending]
        m.say("         No competition is public yet." + (f" To put one online: competition go-live {waiting[0]} YOUR-WEB-ADDRESS"
                                                          if waiting else " Next: competition restore NAME"))
    for s in sites:
        try:
            line(s.running(), f"{s.name}: website and database running, BCOE&M {s.release}")
            status, days = https_status(s.domain)
            line(status < 400, f"{s.url} answers with status {status}")
            open_443 = outside(s.domain)
            line(open_443, "port 443 open to visitors" if open_443 else f"{s.name}: {FIREWALL}")
            if days is not None:
                line(days > 14, f"certificate valid for {days} more days")
            late = outdated(s)
            line(not late, f"{s.name}: PHP {s.php()}" + (f", last updated {late} days ago. Run: competition update {s.name}" if late else ""))
        except Exception as e:
            line(False, f"{s.name} ({s.domain}): {e}")
    free = shutil.disk_usage(BASE).free / 1024 ** 3
    line(free > 5, f"{free:.0f} GB of disk space free")
    line(offsite(), "off-site backup storage " + ("connected" if offsite() else "not connected. Run setup-backups"))
    f = DATA / "last-backup.json"
    if f.is_file():
        last = json.loads(f.read_text(encoding="utf-8"))
        hours = (time.time() - last["time"]) / 3600
        line(hours < 26 and not last["problems"], f"last nightly backup {hours:.0f} hours ago" + "".join("\n           " + p for p in last["problems"]))
        missing = [s.name for s in sites if s.name not in last["done"]]
        if missing:
            line(False, "not in the last backup: " + ", ".join(missing))
    elif sites:
        line(False, "no nightly backup has run yet")
    if Path("/var/run/reboot-required").exists():
        m.say("NOTE     Linux needs a restart to finish an update. It restarts by itself overnight.")
    if problems:
        raise RuntimeError(f"\n{len(problems)} problem(s) found.")
    m.say("\nEverything looks fine.")


def package():
    """Make one file to upload. It holds the software only: no competitions, backups or passwords."""
    folder = BASE / "upload"
    folder.mkdir(exist_ok=True)
    dest = folder / "competition-server.tar.gz"
    names = ["manager.py", "server.py", "LICENSE", "START-HERE.md", "README.md", "SERVER-GUIDE.md", "server", "stack"]
    files = []
    for n in names:
        p = BASE / n
        files += [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file())
    stamp = time.strftime("%d %b %Y at %H:%M").lstrip("0").encode()  # shown by install and health, to tell versions apart
    with tarfile.open(dest, "w:gz") as t:
        info = tarfile.TarInfo("competition-server/PACKAGED")
        info.size, info.mode, info.mtime = len(stamp), 0o644, int(time.time())
        t.addfile(info, io.BytesIO(stamp))
        for f in files:
            rel = f.relative_to(BASE)
            if "__pycache__" in rel.parts or (rel.parent == Path("stack") and f.name.endswith(".tar.gz")):
                continue
            data = f.read_bytes()
            if f.suffix in (".sh", ".service", ".timer"):
                data = data.replace(b"\r\n", b"\n")
            info = tarfile.TarInfo("competition-server/" + rel.as_posix())
            info.size, info.mode, info.mtime = len(data), 0o755 if f.suffix == ".sh" else 0o644, int(f.stat().st_mtime)
            t.addfile(info, io.BytesIO(data))
    m.say(f"Ready to upload: {dest}\nPackaged {stamp.decode()}. The server shows this after: competition install")
    return dest


def install():
    """Install the package uploaded to the signed-in user's home folder. Competitions are not touched."""
    home = Path(os.path.expanduser("~" + os.environ.get("SUDO_USER", "root")))
    package = home / "competition-server.tar.gz"
    if not package.is_file():
        raise ValueError(f"Upload competition-server.tar.gz to {home} first.")
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(["tar", "--no-same-owner", "-xzf", str(package), "-C", folder], check=True)
        subprocess.run(["bash", f"{folder}/competition-server/server/setup.sh"], check=True)


def run(action, name=None, archive=None):
    if action == "go-live":
        return go_live(name, archive)
    if action == "take-down":
        return take_down(name)
    if action == "fetch":
        return fetch(name)
    if action == "alerts":
        return alerts(name)
    if action == "proxy-update":
        network()
        proxy("pull", "caddy")
        return refresh()
    return {"install": install, "health": health, "setup-backups": setup_backups, "nightly": nightly}[action]()
