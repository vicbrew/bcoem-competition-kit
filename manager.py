"""Local BCOE&M manager. Each competition owns a unique Compose project."""
import argparse
import gzip
import hashlib
import html
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile

BASE = Path(__file__).resolve().parent
STACK = BASE / "stack"
RELEASES = STACK / "releases"
SITES = BASE / "competitions"
BACKUPS = BASE / "backups"
PORTS = range(18101, 20000)
FIRST_RELEASE = "3.2.1"  # records and backups made before releases were tracked
IMAGE = "bcoem-web"
TEST_DOMAIN = "test.example"  # sign-in names in test competitions. Reserved for examples, so never real people
VERSION_FILE = "includes/current_version.inc.php"
BUILD_FILES = ("Dockerfile", "app.conf", "app.ini", "check-config.php", "config.php", "health.php")
LOGIN = 'export MYSQL_PWD="$(cat /run/competition/app/password)"; '
QUERY = LOGIN + 'exec mariadb --no-defaults -ubcoem -N -B --binary-mode bcoem'
DUMP = ('export MYSQL_PWD="$(cat /run/competition/admin/password)"; '
        'exec mariadb-dump --no-defaults -uroot --quick --lock-all-tables '
        '--hex-blob --skip-add-drop-table --default-character-set=utf8mb4 bcoem')
PARTS = ("database.sql", "uploads.tar.gz")
FOLDERS = ("user_docs", "user_images", "mods")
PACK_FILES = "exec tar -czf - " + " ".join(FOLDERS)
# Modules stay owned by root: the website runs them but must not be able to alter them.
UNPACK_FILES = ("tar --no-same-owner -xzf -; chown -R www-data:www-data user_docs user_images; "
                "chown -R root:root mods; chmod -R u=rwX,go=rX mods")
LINT_MODULES = "find mods -type f -name '*.php' -exec php -l {} \\;"
KEY_TABLES = (("brewing", "entries"), ("users", "accounts"), ("payments", "payments"))


LISTENER = None  # the window sets this to a function(line, said), to show what is happening


def say(text):
    print(text, flush=True)
    if LISTENER:
        for line in text.strip("\n").splitlines():
            LISTENER(line, True)


class DockerFailed(subprocess.CalledProcessError):
    def __str__(self):
        return "Docker could not finish a step. Its last messages were:\n\n" + self.output


def follow(command, **kwargs):
    """Run a command, passing each line of its output to the console and to the window."""
    last = []
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kwargs) as p:
        for raw in p.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            print(line.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8"), flush=True)
            LISTENER(line, False)
            if line.strip():
                last = last[-7:] + [line[:200]]
    if p.returncode:
        raise DockerFailed(p.returncode, command, output="\n".join(last))
    return subprocess.CompletedProcess(command, 0)


def valid_name(name):
    if not re.fullmatch("[a-z][a-z0-9-]{0,34}", name) or re.fullmatch(
            "(con|prn|aux|nul|com[0-9]|lpt[0-9])", name):
        raise ValueError("Use a short name starting with a letter, e.g. beerfest-2028. Use lowercase, digits and hyphens.")
    return name


def valid_prefix(prefix):
    if not re.fullmatch("[A-Za-z0-9_]{0,40}", prefix):
        raise ValueError("A table prefix can contain only letters, digits and underscores.")
    return prefix


def valid_domain(domain):
    label = "[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
    if len(domain) > 253 or not re.fullmatch(rf"({label}\.)+[a-z]([a-z0-9-]{{0,61}}[a-z0-9])", domain):
        raise ValueError("Use a web address without https:// or slashes, e.g. beerfest.example.com")
    return domain


def on_server():
    """True where setup.sh installed this, rather than on someone's own computer."""
    return BASE == Path("/opt/competitions")


def server():
    """Functions for a public server. They share this module's settings."""
    import server as module
    module.m = sys.modules[__name__]
    return module


def testdata():
    """Made-up competitions and page checks. Not part of the server package."""
    import testdata as module
    module.m = sys.modules[__name__]
    return module


def is_test(site):
    """True for a test competition, and for any copy or backup of one."""
    try:
        return int(site.sql(f"SELECT COUNT(*) FROM `{site.prefix}users` WHERE user_name LIKE '%@{TEST_DOMAIN}';") or 0) > 0
    except (subprocess.CalledProcessError, ValueError):
        return False


def refuse_test(site):
    if is_test(site):
        raise ValueError(f"{site.name} is a test competition. Its sign-in details are published in this kit, so anyone could "
                         "use them. It cannot be put online.")


def sites():
    found = []
    for f in sorted(SITES.glob("*.json")):
        try:
            found.append(Site.load(f.stem))
        except (ValueError, TypeError, KeyError, OSError) as e:
            say(f"WARNING: skipped the damaged record {f.name} ({e}). Its data is still in Docker.")
    return found


def port_available(port):
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def dock(*args, **kwargs):
    context = "desktop-linux" if os.name == "nt" else "default"
    command = ["docker", "--context", context, *args]
    if LISTENER and not {"stdout", "stderr", "input", "timeout"} & set(kwargs):
        return follow(command, cwd=STACK, **kwargs)
    return subprocess.run(command, cwd=STACK, check=True, **kwargs)


class DockerMissing(RuntimeError):
    """Docker is not installed."""


def docker_installed():
    return bool(shutil.which("docker"))


def docker_running():
    """True if Docker answers. Its own error text is hidden, because it means little to most people."""
    try:
        dock("info", "--format", "{{.ServerVersion}}", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25)
        return True
    except (subprocess.SubprocessError, OSError):
        return False


def ready(wait=180):
    """Make sure Docker is running. On Windows, start Docker Desktop if it is not, and wait for it."""
    if docker_running():
        return
    if not docker_installed():
        raise DockerMissing("Docker is not installed on this computer. This manager needs it to run competitions.\n\n"
                            "Install Docker Desktop, which is a free download. Then open it once, finish its setup screens, "
                            "close this manager and open it again.")
    if os.name != "nt":
        raise RuntimeError("Docker is not running, or this account may not use it. On a server, try: sudo systemctl start docker")
    desktop = Path(shutil.which("docker")).resolve().parents[2] / "Docker Desktop.exe"
    if desktop.is_file():
        say("Docker Desktop is not running. Starting it now. This can take a minute or two.")
        os.startfile(desktop)
        end = time.monotonic() + wait
        while time.monotonic() < end:
            time.sleep(3)
            if docker_running():
                say("Docker Desktop is running.")
                return
    raise RuntimeError("Docker Desktop is not running, and it did not start by itself.\n\n"
                       "Open Docker Desktop from the Start menu and finish any setup screens it shows. "
                       "When it says it is running, try again. Nothing was changed.")


def check_space():
    free = shutil.disk_usage(BASE).free / 1024 ** 3
    if free < 3:
        raise RuntimeError(f"Only {free:.1f} GB of disk space is free. Free up at least 3 GB first. Nothing was changed.")
    if free < 10:
        say(f"WARNING: only {free:.1f} GB of disk space is free.")


# ---------------------------------------------------------------- releases

def version_key(name):
    """Sort key: four version numbers, then 0, or the count for names such as 3.2.1-local-2 and 3.2.1-build-1."""
    found = re.fullmatch(r"(\d+(?:\.\d+){1,3})(?:-(?:local|build)-([1-9]\d{0,3}))?", name)
    if not found:
        raise ValueError("Use a release number such as 3.3.0")
    parts = [int(n) for n in found[1].split(".")]
    return tuple(parts + [0] * (4 - len(parts)) + [int(found[2] or 0)])


def releases(official=False):
    """Versions held here, oldest first. official leaves out your own changed copies (-local-)."""
    names = [f.parent.name for f in RELEASES.glob("*/release.json")]
    return sorted((n for n in names if not (official and "-local-" in n)), key=version_key)


def update_choices(name):
    """Versions this competition can move to. Its database cannot go back to an older one."""
    current = version_key(Site.load(name).release)[:4]
    return [r for r in releases() if version_key(r)[:4] >= current]


def ask_release(name):
    """On the command line, ask which version to use when there is a choice."""
    choices, current = update_choices(name), Site.load(name).release
    if len(choices) < 2 or not sys.stdin.isatty():
        return current
    say(f"{name} runs BCOE&M {current}. Versions here: {', '.join(choices)}")
    return input(f"Update to which version? Press Enter for {choices[-1]}: ").strip() or choices[-1]


class Release:
    """An untouched upstream archive, the patches for it, and the PHP branch to run it on."""

    def __init__(self, name):
        version_key(name)
        self.name, self.folder = name, RELEASES / name
        if not (self.folder / "release.json").is_file():
            raise ValueError(f"BCOE&M {name} has not been added here. Available: {', '.join(releases())}. "
                             "Use Add version in the manager first.")
        self.info = json.loads((self.folder / "release.json").read_text(encoding="utf-8"))
        self.php, self.database_version = self.info["php"], self.info["database_version"]
        if not re.fullmatch(r"\d+\.\d+", self.php):
            raise ValueError(f"The php value in releases/{name}/release.json should look like 8.3")

    def fingerprint(self):
        if digest(self.folder / "upstream.tar.gz") != self.info["upstream_sha256"]:
            raise ValueError(f"The source archive for {self.name} does not match its recorded checksum.")
        h = hashlib.sha256(json.dumps(self.info, sort_keys=True).encode())
        for f in [*(STACK / n for n in BUILD_FILES), *sorted((self.folder / "patches").glob("*.patch"))]:
            h.update(f"{f.name}:{digest(f)}\n".encode())
        return h.hexdigest()[:10]

    def image(self, fresh=False, reuse=86400):
        """Return an image for exactly these files. fresh also collects PHP and Linux fixes. It accepts an earlier fresh
        build that is less than reuse seconds old."""
        start = f"{self.name}-{self.fingerprint()}-"
        r = dock("image", "ls", "--filter", f"reference={IMAGE}:{start}*",
                 *(["--filter", "label=bcoem.fresh=1"] if fresh else []), "--format", "{{.Tag}}", stdout=subprocess.PIPE)
        tags = sorted(r.stdout.decode().split())
        if tags and (not fresh or tags[-1][len(start):] > time.strftime("%Y%m%d%H%M%S", time.localtime(time.time() - reuse))):
            return f"{IMAGE}:{tags[-1]}"
        check_space()
        tag = f"{IMAGE}:{start}{time.strftime('%Y%m%d%H%M%S')}"
        say(f"Building BCOE&M {self.name} on PHP {self.php}. This can take several minutes.")
        dock("build", "--pull", *(["--no-cache", "--label", "bcoem.fresh=1"] if fresh else []), "--build-arg", f"RELEASE={self.name}",
             "--build-arg", f"PHP_VERSION={self.php}", "-t", tag, ".")
        return tag


def read_source(tar):
    """The files in a .tar.gz source archive, without its top folder: {path: contents}."""
    files = {}
    with tarfile.open(tar, "r:gz") as t:
        for f in t:
            path = "/".join(PurePosixPath(f.name).parts[1:])
            if f.isfile() and path:
                files[path] = t.extractfile(f).read()
    return files


def write_source(files, dest):
    """Write the same bytes for the same files every time, so an unchanged copy is recognised."""
    with dest.open("wb") as raw, gzip.GzipFile("", "wb", fileobj=raw, mtime=0) as z, tarfile.open(fileobj=z, mode="w") as t:
        for path in sorted(files):
            info = tarfile.TarInfo("bcoem/" + path)
            info.size, info.mode = len(files[path]), 0o644
            t.addfile(info, io.BytesIO(files[path]))


def private_file(path):
    """True for files in a working folder that are personal, secret or not part of the program."""
    parts = path.lower().split("/")
    return (parts[0] in (*FOLDERS, "user_temp") or "node_modules" in parts
            or any(p.startswith(".") for p in parts) or re.match(r"site/.*config", path, re.I) is not None
            or re.search(r"(config\.json|\.(sql|gz|tgz|tar|zip|7z|log|bak|old|orig|rej|db|pem|key|ppk|sublime-\w+|code-workspace))$",
                         path, re.I) is not None)


def read_folder(folder, base):
    """The program files in someone's own BCOE&M folder. base holds the official files to compare with."""
    folder, files, skipped = Path(folder), {}, []
    if not (folder / VERSION_FILE).is_file():
        inside = [f for f in folder.iterdir() if (f / VERSION_FILE).is_file()]
        if len(inside) != 1:
            raise ValueError("That folder is not a copy of BCOE&M. Choose the folder that contains index.php.")
        folder = inside[0]
    for here, folders, names in os.walk(folder):
        folders[:] = [f for f in folders if f not in (".git", "node_modules")]
        for n in names:
            f = Path(here) / n
            path = f.relative_to(folder).as_posix()
            if path == ".git":
                continue
            if path not in base and private_file(path) or f.is_symlink():
                skipped.append(path)
                continue
            data = f.read_bytes()
            if path in base and data != base[path] and b"\0" not in data[:8000]:
                # Git on Windows changes line endings. Put the official ones back, or our patches will not fit.
                plain, official = data.replace(b"\r\n", b"\n"), base[path]
                if plain == official.replace(b"\r\n", b"\n"):
                    data = official
                elif b"\r\n" not in official:
                    data = plain
                elif official.count(b"\r\n") == official.count(b"\n"):
                    data = plain.replace(b"\n", b"\r\n")
            files[path] = data
    if skipped:
        say(f"Left out {len(skipped)} private or unrelated file(s): " + ", ".join(sorted(skipped)[:12])
            + (" ..." if len(skipped) > 12 else ""))
    return files


def add_release(source):
    """Add a BCOE&M version from an official download, or from a folder holding your own changed copy.

    Our patches are applied to it and it is built, so problems show up before any competition uses it."""
    source = Path(source)
    local = source.is_dir()
    official = releases(official=True)
    with tempfile.TemporaryDirectory() as temp:
        if local:
            text = next((f.read_text(encoding="utf-8", errors="replace") for f in
                         [source / VERSION_FILE, *source.glob("*/" + VERSION_FILE)] if f.is_file()), "")
        elif zipfile.is_zipfile(source):
            with zipfile.ZipFile(source) as z:
                files = {"/".join(PurePosixPath(n).parts[1:]): z.read(n) for n in z.namelist() if not n.endswith("/")}
            text = files.get(VERSION_FILE, b"").decode("utf-8", "replace")
        elif tarfile.is_tarfile(source):
            files = read_source(source)
            text = files.get(VERSION_FILE, b"").decode("utf-8", "replace")
        else:
            text = ""
        found = re.search(r'\$current_version\s*=\s*"([\d.]+)"', text)
        if not found:
            raise ValueError("That is not BCOE&M. Choose the folder that contains index.php." if local else
                             "That is not a BCOE&M download. On its GitHub release page, choose 'Source code' "
                             "(zip or tar.gz).")
        number = version_key(found[1])[:4]
        name = ".".join(str(n) for n in (number if number[3] else number[:3]))
        if number < version_key(official[0])[:4]:
            raise ValueError(f"That is BCOE&M {name}. This kit only runs {official[0]} or newer, so it was not added.\n\n"
                             "To bring in a site that runs an older version, use Import existing site. "
                             "It upgrades the copy's database for you.")
        same = [r for r in releases() if version_key(r)[:4] == number]
        # Patches come from the closest official version we already have.
        base = Release(next((r for r in reversed(official) if version_key(r)[:4] == number), official[-1]))
        original = read_source(base.folder / "upstream.tar.gz")
        if local:
            files = read_folder(source, original)
        for r in same:
            if read_source(RELEASES / r / "upstream.tar.gz") == files:
                say(f"This is identical to {r}, which is already here.")
                return r
        if local or same:
            last = max([version_key(r)[4] for r in same] or [0])
            name += f"-{'local' if local else 'build'}-{last + 1}"
        changed = sorted(p for p in files if files[p] != original.get(p))
        if local:
            say(f"Your copy of BCOE&M {found[1]} differs from {base.name} in {len(changed)} file(s)"
                + (": " + ", ".join(changed[:12]) + (" ..." if len(changed) > 12 else "") if changed else "."))
        archive = Path(temp) / "upstream.tar.gz"
        if local or zipfile.is_zipfile(source):
            write_source(files, archive)
        else:
            shutil.copyfile(source, archive)
        folder = RELEASES / name
        folder.mkdir()
        try:
            shutil.copyfile(archive, folder / "upstream.tar.gz")
            shutil.copytree(base.folder / "patches", folder / "patches")
            if local:  # the build checks these for PHP mistakes
                (folder / "changed.txt").write_text("".join(p + "\n" for p in changed if p.endswith(".php")),
                                                    encoding="utf-8", newline="\n")
            (folder / "release.json").write_text(json.dumps(dict(
                php=base.php, database_version=found[1], upstream_sha256=digest(folder / "upstream.tar.gz"),
                kind="local" if local else "official", added=time.strftime("%Y-%m-%d")), indent=2) + "\n",
                encoding="utf-8")
            Release(name).image(fresh=True)
        except BaseException as e:
            shutil.rmtree(folder)
            if isinstance(e, subprocess.CalledProcessError):
                raise RuntimeError(f"BCOE&M {name} could not be built, so it was not added. No competition was changed.\n\n"
                                   "The last lines above say why: a mistake in a changed PHP file, one of this kit's "
                                   "fixes not fitting this version, or no internet connection.") from e
            raise
    say(f"BCOE&M {name} is ready to use. No competition was changed.")
    return name


# ------------------------------------------------------------ competitions

class Site:
    FIELDS = ("port", "key", "pending", "release", "image", "prefix", "session_minutes", "previous", "trial", "retired",
              "domain", "offline")

    def __init__(self, name, port, key, pending=False, release=FIRST_RELEASE, image="", prefix="",
                 session_minutes=30, previous=None, trial="", retired=None,
                 domain="", offline=False):
        self.name = valid_name(name)
        if not isinstance(port, int) or not 18101 <= port <= 19999 or not re.fullmatch("[a-f0-9]{12}", key):
            raise ValueError("Invalid saved competition details")
        version_key(release)
        self.port, self.key, self.pending = port, key, pending
        self.release, self.image, self.prefix = release, image, valid_prefix(prefix)
        self.session_minutes, self.previous = int(session_minutes), previous
        self.trial, self.retired = trial, list(retired or [])
        self.domain, self.offline = valid_domain(domain) if domain else "", bool(offline)
        self.project = f"bcoem-{name}-{key}"
        self.local = f"http://127.0.0.1:{port}/"
        self.path = SITES / (self.name + ".json")

    @property
    def url(self):
        return f"https://{self.domain}/" if self.domain else self.local

    @classmethod
    def load(cls, name):
        path = SITES / (valid_name(name) + ".json")
        if not path.is_file():
            raise ValueError("No saved competition named " + name)
        return cls(name, **json.loads(path.read_text(encoding="utf-8")))

    @classmethod
    def create(cls, name, pending=False, **details):
        valid_name(name)
        path = SITES / (name + ".json")
        if path.exists():
            old = cls.load(name)
            if not (pending and old.pending):
                raise ValueError("That competition exists. Choose a new name or start the existing one.")
            say(f"Replacing the incomplete attempt. Its unused data remains in Docker project {old.project}.")
            old.stop()
            site = cls(name, old.port, secrets.token_hex(6), True, retired=old.retired + [old.project], **details)
            site.save()
            return site
        taken = {s.port for s in sites()}
        port = next((n for n in PORTS if n not in taken and port_available(n)), None)
        if not port:
            raise RuntimeError("No free local port in the competition range")
        site = cls(name, port, secrets.token_hex(6), pending, **details)
        SITES.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as f:
            f.write(site.record())
        return site

    def record(self):
        return json.dumps({k: getattr(self, k) for k in self.FIELDS}, indent=2) + "\n"

    def save(self):
        tmp = self.path.with_suffix(".new")
        tmp.write_text(self.record(), encoding="utf-8")
        tmp.replace(self.path)

    def snapshot(self):
        return dict(key=self.key, release=self.release, image=self.image, prefix=self.prefix)

    def sibling(self, key, **changes):
        """The same competition and address, backed by a different Compose project."""
        details = dict(release=self.release, image=self.image, prefix=self.prefix, session_minutes=self.session_minutes,
                       domain=self.domain)
        details.update(changes)
        return Site(self.name, self.port, key, **details)

    def compose(self, *args, **kw):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("COMPOSE_", "COMP_"))}
        env.update(COMP_PORT=str(self.port), COMP_ID=self.project, COMPOSE_DISABLE_ENV_FILE="1",
                   COMP_IMAGE=self.image or IMAGE + ":unbuilt", COMP_PREFIX=self.prefix,
                   COMP_SESSION_MINUTES=str(self.session_minutes),
                   COMP_BASE_URL=self.url.rstrip("/"), COMP_HOST=self.domain or f"127.0.0.1:{self.port}")
        if os.name != "nt":
            env["COMPOSE_PROGRESS"] = "quiet"  # a server terminal needs results and errors, not progress
        files = ["-f", "compose.yaml"]
        if self.domain:
            files += ["-f", "compose.public.yaml"]
            env["COMP_PUBLIC_NETWORK"] = server().NETWORK
        return dock("compose", "-p", self.project, *files, *args, env=env, **kw)

    def verify(self, timeout=20):
        verify_page(self.local, timeout, self.domain)

    def prepare(self):
        """Make sure this competition's exact image exists. Rebuild it only if it is missing."""
        if self.image:
            try:
                dock("image", "inspect", self.image, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except subprocess.CalledProcessError:
                say(f"The saved image for {self.name} is missing. Rebuilding release {self.release}.")
        self.image = Release(self.release).image()
        self.save()

    def up(self, *services):
        if self.domain:
            server().network()
        self.compose("up", "-d", "--wait", "--wait-timeout", "240", *services)

    def start(self):
        if self.pending:
            raise ValueError("This restore or import did not finish. Run it again. You can reuse the same name.")
        if self.trial:
            say("An earlier update was interrupted. Returning to the original.")
            self.sibling(self.trial).stop()
            self.trial = ""
            self.save()
        self.prepare()
        self.up()
        self.verify()
        if self.offline:
            self.offline = False
            self.save()
        if self.domain:
            server().refresh()
        if on_server() and not self.domain:  # its 127.0.0.1 address cannot be opened from another computer
            say(f"{self.name} is running on this server. It has no public address yet.")
        else:
            say(f"{self.name} is ready at {self.url}")

    def stop(self):
        self.compose("stop")

    def running(self):
        r = self.compose("ps", "--status", "running", "--services", stdout=subprocess.PIPE)
        return {"web", "db"}.issubset(r.stdout.decode().split())

    # -- database

    def php(self):
        """The PHP version this competition is running, such as 8.3.38."""
        r = self.compose("exec", "-T", "web", "php", "-r", "echo PHP_VERSION;", stdout=subprocess.PIPE)
        return r.stdout.decode().strip()

    def built(self):
        """When its PHP and Linux packages were last collected, or None."""
        try:
            return time.mktime(time.strptime(self.image.rsplit("-", 1)[-1], "%Y%m%d%H%M%S"))
        except (ValueError, OverflowError):
            return None

    def sql(self, query):
        r = self.compose("exec", "-T", "db", "sh", "-ec", QUERY, input=query.encode(), stdout=subprocess.PIPE)
        return r.stdout.decode(errors="replace").strip()

    def tables(self):
        return self.sql("SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema=DATABASE() ORDER BY table_name;").split()

    def rows(self):
        names = self.tables()
        if not names:
            return {}
        for n in names:
            if not re.fullmatch("[A-Za-z0-9_$-]+", n):
                raise ValueError("Unexpected table name: " + n)
        out = self.sql(" UNION ALL ".join(f"SELECT '{n}', COUNT(*) FROM `{n}`" for n in names) + ";")
        return {n: int(c) for n, c in (line.split("\t") for line in out.splitlines())}

    def state(self):
        """(database version, setup finished?, update report) from BCOE&M's own system table."""
        table = f"`{self.prefix}bcoem_sys`"
        out = self.sql(f"SELECT version, IFNULL(setup,0) FROM {table} WHERE id=1;").split("\t")
        if len(out) != 2:
            raise RuntimeError("The BCOE&M system table is missing or empty.")
        has = self.sql("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() "
                       f"AND table_name='{self.prefix}bcoem_sys' AND column_name='update_summary';")
        report = self.sql(f"SELECT IFNULL(update_summary,'') FROM {table} WHERE id=1;") if has == "1" else ""
        return out[0], out[1] == "1", report

    def set_up(self):
        """Have BCOE&M's setup screens been finished?"""
        return bool(self.tables()) and self.state()[1]

    def front_page(self):
        """Where to open it. BCOE&M shows the home page even when its setup is unfinished, so go to the next setup screen."""
        if not self.tables() or self.state()[1]:
            return self.url
        done = int(self.sql(f"SELECT IFNULL(setup_last_step,0) FROM `{self.prefix}bcoem_sys` WHERE id=1;") or 0)
        page = f"{self.url}setup.php?section=step{min(done + 1, 8)}"
        if done == 1:  # this screen needs to know whose details to ask for
            page += "&go=" + urllib.parse.quote(self.sql(f"SELECT user_name FROM `{self.prefix}users` ORDER BY id LIMIT 1;"))
        return page + "&msg=100"

    def key_counts(self, rows=None):
        rows = self.rows() if rows is None else rows
        return {label: rows[self.prefix + t] for t, label in KEY_TABLES if self.prefix + t in rows}

    # -- files

    def uploads(self, restore=False, **kwargs):
        self.compose("run", "--rm", "--no-deps", "-T", "files", UNPACK_FILES if restore else PACK_FILES, **kwargs)

    def report_modules(self):
        """Compare the custom modules registered in BCOE&M with the files stored for them."""
        table = self.prefix + "mods"
        if table not in self.tables():
            return
        registered = dict(line.split("\t") for line in
                          self.sql(f"SELECT mod_filename, IFNULL(mod_enable,0) FROM `{table}` WHERE mod_filename<>'';").splitlines())
        r = self.compose("run", "--rm", "--no-deps", "-T", "files", "cd mods; find . -type f | cut -c3-", stdout=subprocess.PIPE)
        stored = set(r.stdout.decode(errors="replace").splitlines())
        if not registered and not stored:
            return
        say(f"  Custom modules: {len(registered)} registered, {len(stored)} files stored")
        for name in sorted(set(registered) - stored):
            say(f"    MISSING FILE: {name} (" + ("ENABLED, so pages will lack it)" if registered[name] == "1" else "disabled)"))
        r = self.compose("run", "--rm", "--no-deps", "-T", "files", LINT_MODULES, stdout=subprocess.PIPE)
        for line in r.stdout.decode(errors="replace").splitlines():
            if line.startswith("Errors parsing"):
                say(f"    WARNING: {line}. Fix it before enabling this module.")

    def add_modules(self, folder):
        """Copy custom module files into this competition, replacing any with the same name."""
        folder = Path(folder)
        folder = folder / "mods" if (folder / "mods").is_dir() else folder
        if not folder.is_dir() or not any(folder.rglob("*.php")):
            raise ValueError(f"No .php module files found in {folder}.")
        self.prepare()
        with tempfile.TemporaryDirectory() as work:
            packed = Path(work) / PARTS[1]
            count = pack_folders([(folder, "mods")], packed)
            with packed.open("rb") as data:
                self.uploads(restore=True, stdin=data)
        say(f"{count} module files copied into {self.name}.")
        self.start()
        self.report_modules()

    def copy_app_password(self, source):
        """BCOE&M encrypts the saved SMTP password with the database password, so an update must keep it."""
        r = source.compose("run", "--rm", "--no-deps", "-T", "--entrypoint", "cat", "passwords", "/app/password",
                           stdout=subprocess.PIPE)
        if not re.fullmatch(b"[a-f0-9]{64}", r.stdout):
            raise RuntimeError("Could not read this competition's database password.")
        self.compose("run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "passwords", "-ec",
                     "cat > /app/password", input=r.stdout, stdout=subprocess.DEVNULL)

    def backup(self, resume=True):
        """Export the database and uploads. With resume=False the web service stays paused afterwards."""
        if self.pending:
            raise ValueError("Cannot back up an incomplete restore.")
        if not self.running():
            raise ValueError("Start this competition before backing it up.")
        self.prepare()
        BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BACKUPS) as folder:
            work = Path(folder)
            say("Pausing this competition's web service for a consistent backup.")
            try:
                self.compose("stop", "web")
                rows = self.rows()
                if not rows:
                    raise ValueError("Install the database tables before making a backup.")
                database_version = self.state()[0]
                with (work / PARTS[0]).open("wb") as out:
                    self.compose("exec", "-T", "db", "sh", "-ec", DUMP, stdout=out)
                with (work / PARTS[1]).open("wb") as out:
                    self.uploads(stdout=out)
            finally:
                if resume:
                    self.compose("start", "web")
            result = pack(work, dict(format=2, competition=self.name, release=self.release,
                                     database_version=database_version, prefix=self.prefix,
                                     session_minutes=self.session_minutes, tables=len(rows), rows=rows))
            say(f"Verified backup saved to {result}")
        if resume:
            try:
                self.verify()
            except (OSError, RuntimeError, ValueError) as e:
                say(f"WARNING: the backup is saved, but the site is slow to return ({e}). Click Refresh to check it.")
        return result

    def fill(self, work, info):
        """Load a verified backup into this new, empty project."""
        self.up("db")
        if self.tables():
            raise RuntimeError("Destination database is not empty. Import cancelled.")
        with (work / PARTS[0]).open("rb") as data:
            self.compose("exec", "-T", "db", "sh", "-ec", QUERY, stdin=data)
        rows = self.rows()
        if len(rows) != info["tables"] or ("rows" in info and rows != info["rows"]):
            raise RuntimeError("The restored database does not match the backup's table and row counts.")
        with (work / PARTS[1]).open("rb") as data:
            self.uploads(restore=True, stdin=data)

    def open_and_migrate(self):
        """BCOE&M upgrades its database on the first page view. Trigger that here, then prove it worked."""
        expected = Release(self.release).database_version
        before, _, old_report = self.state()
        self.up()
        if before != expected:
            say(f"BCOE&M is updating the database from {before} to {expected}.")
        self.verify(timeout=900)
        deadline = time.monotonic() + 120
        while True:
            now, _, report = self.state()
            if now == expected:
                break
            if time.monotonic() > deadline:
                raise RuntimeError(f"The database is at version {now}. Release {self.release} needs {expected}.")
            time.sleep(3)
        if report != old_report and "Warning: Errors" in report:
            found = [html.unescape(re.sub("<[^>]+>", "", x)).strip()
                     for x in re.findall(r'<li class="text-danger">(.*?)</li>', report)]
            raise MigrationErrors("BCOE&M reported errors while updating its database: "
                                  + ("; ".join(found[:5]) or "see Admin for the update summary"))


class MigrationErrors(RuntimeError):
    pass


def verify_page(url, timeout=20, domain=""):
    """Check the homepage inside this computer. A public site is asked for by its real name."""
    public = f"https://{domain}/"

    class LocalOnly(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if domain and newurl.startswith(public):
                newurl = url + newurl[len(public):]
            if not newurl.startswith(url):
                raise ValueError("Unexpected redirect away from this local competition")
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalOnly())
    names = {"Host": domain, "X-Forwarded-Proto": "https"} if domain else {}
    for attempt in range(6):
        try:
            with op.open(urllib.request.Request(url, headers=names), timeout=timeout) as r:
                page = r.read(300000).lower()
                if b"<title" in page and b"setup cannot run" not in page and b"fatal error" not in page:
                    return
        except OSError:
            if attempt == 5:
                raise
        time.sleep(2)
    raise RuntimeError("The application did not return a usable homepage or setup page.")


# ----------------------------------------------------------------- backups

def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as src:
        for chunk in iter(lambda: src.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def check_uploads(path):
    with tarfile.open(path, "r:gz") as data:
        for f in data:
            p = PurePosixPath(f.name)
            if (not p.parts or p.parts[0] not in FOLDERS
                    or ".." in p.parts or "\\" in f.name or not (f.isfile() or f.isdir())):
                raise ValueError("Unexpected entry in uploads backup: " + f.name)


def pack(folder, meta):
    check_uploads(folder / PARTS[1])
    meta = dict(meta, sha256={k: digest(folder / k) for k in PARTS})
    dest = BACKUPS / (meta["competition"] + "-" + time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3) + ".zip")
    temp = folder / "backup.zip"
    with zipfile.ZipFile(temp, "x", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(meta, indent=2))
        for k in PARTS:
            z.write(folder / k, k)
    with zipfile.ZipFile(temp) as z:
        if z.testzip() is not None:
            raise ValueError("The backup ZIP failed verification")
    temp.chmod(0o600)
    temp.rename(dest)
    return dest


def unpack(archive, folder):
    with zipfile.ZipFile(archive) as z:
        if sorted(z.namelist()) != sorted(["manifest.json", *PARTS]):
            raise ValueError("Select a competition backup from this manager.")
        info = json.loads(z.read("manifest.json"))
        if info.get("format") == 1:
            info["release"] = info.get("version")
        elif info.get("format") != 2:
            raise ValueError("This backup was made by a newer manager. Use that version to restore it.")
        if not int(info.get("tables", 0)) > 0:
            raise ValueError("This backup has no database tables.")
        for k in PARTS:
            with z.open(k) as src, (folder / k).open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if digest(folder / k) != info["sha256"][k]:
                raise ValueError(f"Backup checksum mismatch for {k}")
    check_uploads(folder / PARTS[1])
    return info


def uploaded_backup(name):
    """The newest backup ZIP of this competition in the current folder, the signed-in user's home folder or backups."""
    folders = list(dict.fromkeys([Path.cwd(), Path(os.path.expanduser("~" + os.environ.get("SUDO_USER", ""))), BACKUPS]))
    found = [f for folder in folders if folder.is_dir() for f in folder.glob(f"{name}-*.zip")
             if re.fullmatch(re.escape(name) + r"-\d{8}-\d{6}-[0-9a-f]{6}\.zip", f.name)]
    if not found:
        raise ValueError(f"No backup ZIP of {name} was found in {folders[0]}. Upload it first. "
                         f"If its file name starts with a different name, add it: restore {name} FILE.zip")
    newest = max(found, key=lambda f: f.name[len(name):])  # the date and time are in the name
    say(f"Using the newest backup of {name}: {newest}")
    return newest


def restore(name, archive=None):
    # Only accept your own trusted SQL backups. Never import into an existing project.
    valid_name(name)
    if (SITES / f"{name}.json").is_file() and not Site.load(name).pending:
        raise ValueError(f"{name} already exists here, so nothing was changed. "
                         + (f"Next: competition go-live {name} YOUR-WEB-ADDRESS" if on_server() else "Choose a new name, or start it."))
    if archive is None:
        archive = uploaded_backup(name)
    elif not Path(archive).is_file():
        raise ValueError(f"There is no file named {archive} here. Use the backup's own file name. To list them: ls -lh *.zip")
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        info = unpack(archive, work)
        image = Release(info["release"]).image()  # the release that made it, whichever is newest here
        site = Site.create(name, pending=True, release=info["release"], image=image,
                           prefix=info.get("prefix", ""), session_minutes=info.get("session_minutes", 30))
        site.fill(work, info)
        site.pending = False
        site.save()
        site.start()
        say("Re-enter the SMTP password and any member discount password under Admin > Preferences. "
            "BCOE&M ties them to the old database password.")
        if on_server():
            say(f"\nNext: competition go-live {name} YOUR-WEB-ADDRESS")
        return site


# ------------------------------------------------------ updates and undoing them

def update(name, release=None, fresh=False):
    """Move a competition to a new release, or refresh PHP and MariaDB on the same one. fresh never reuses a build.

    The original project is never modified. A copy is made from a fresh backup, updated and
    checked, and only then takes over the competition's address."""
    site = Site.load(name)
    if site.pending:
        raise ValueError("Finish restoring this competition before updating it.")
    target = Release(release or site.release)
    if version_key(target.name)[:4] < version_key(site.release)[:4]:
        raise ValueError(f"{name} already runs {site.release}. Use rollback to undo an update.")
    if site.trial or not site.running():
        site.start()
    if not site.tables() or not site.state()[1]:
        raise ValueError("Finish the setup screens before updating this competition.")
    site.verify()  # lets any overdue automatic clean-up run now, so later counts are comparable
    check_space()
    old_php = site.php()
    # Slow, failure-prone work happens first, while the original is still online.
    new = site.sibling(secrets.token_hex(6), release=target.name, image=target.image(fresh=True, **({"reuse": 0} if fresh else {})))
    new.compose("pull", "db")
    site.trial = new.key
    site.offline = bool(site.domain)  # visitors see a maintenance page, never the half-updated copy
    site.save()
    try:
        if site.domain:
            server().refresh()
        archive = site.backup(resume=False)  # stays offline from here so no entry can be missed
        site.stop()
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            info = unpack(archive, work)
            new.copy_app_password(site)
            new.fill(work, info)
        before = new.key_counts(info["rows"])
        new.open_and_migrate()
        after = new.key_counts()
        lost = [k for k in before if after.get(k, 0) < before[k]]
        if lost:
            raise RuntimeError(f"The update reduced the number of {', '.join(lost)}: {before} became {after}.")
        new_php = new.php()
    except BaseException as e:
        say("The update did not pass its checks. Returning to the original.")
        try:
            new.stop()
            site.trial = ""
        except Exception as problem:
            say(f"WARNING: could not stop the failed copy {new.project} ({problem}).")
        site.retired.append(new.project)
        site.save()
        site.start()
        if isinstance(e, KeyboardInterrupt):
            raise
        raise RuntimeError(f"Update cancelled: {e}\n{name} is running again on {site.release} with its data unchanged.") from e
    new.previous = site.snapshot()
    new.retired = site.retired + ([f"bcoem-{name}-{site.previous['key']}"] if site.previous else [])
    new.save()
    if new.domain:
        server().refresh()
    say(f"{name} now runs {new.release} at {new.url}  {after}")
    say(f"PHP was {old_php} and is now {new_php}.")
    say("The original is stopped and kept. Use rollback to return to it.")
    return new


def copy_site(name, copy):
    """Make a separate copy of a competition, with email and payments off. The original is only paused briefly."""
    valid_name(copy)
    if (SITES / f"{copy}.json").exists():
        raise ValueError("That name is taken. Choose a new name.")
    site = Site.load(name)
    was_running = site.running()
    if not was_running:
        site.start()
    try:
        archive = site.backup()
    finally:
        if not was_running:
            site.stop()
    restore(copy, archive)
    new = Site.load(copy)
    switch_off_live_services(new)
    say(f"{copy} is a separate copy of {name}.")
    return new


def try_update(name, release):
    """Try an update on a separate copy. The competition itself is only paused for its backup."""
    Release(release)
    n, stem = 1, name[:28].rstrip("-") + "-try"
    while (SITES / f"{stem}{'' if n == 1 else f'-{n}'}.json").exists():
        n += 1
    copy = stem if n == 1 else f"{stem}-{n}"
    try:
        copy_site(name, copy)
        new = update(copy, release)
    except Exception as e:
        raise RuntimeError(f"The trial on {copy} did not work, so do not update {name} yet. {name} was not changed.\n\n{e}") from e
    say(f"{copy} is a trial copy. Look through it, then update {name}. Email and payments are off in the copy.")
    return new


def backups_of(name):
    """This competition's backup ZIPs, oldest first."""
    return sorted(f for f in BACKUPS.glob(f"{name}-*.zip")
                  if re.fullmatch(re.escape(name) + r"-\d{8}-\d{6}-[0-9a-f]{6}\.zip", f.name))


def delete(name):
    """Permanently remove a competition and the earlier versions kept by its updates. Backup ZIPs are kept."""
    site = Site.load(name)
    if site.domain:
        raise ValueError(f"{name} is online at {site.domain}. Run take-down first.")
    keys = [site.key, site.trial, (site.previous or {}).get("key", "")]
    for project in site.retired:
        found = re.fullmatch(f"bcoem-{re.escape(name)}-([a-f0-9]{{12}})", project)
        if not found:
            raise RuntimeError(f"Unexpected project {project} in the record for {name}. Nothing was deleted.")
        keys.append(found[1])
    # Only projects in this record are touched. The record goes last, so a failed delete can be run again.
    for key in dict.fromkeys(k for k in keys if k):
        old = site.sibling(key)
        old.compose("down", "--volumes", "--remove-orphans")
        left = dock("volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={old.project}",
                    stdout=subprocess.PIPE).stdout.decode().split()
        if left:
            raise RuntimeError(f"Some data for {name} could not be removed: {', '.join(left)}. Try Delete again.")
    site.path.unlink()
    say(f"{name} was deleted. Its backup ZIPs, if any, are still in {BACKUPS}.")


def put_online(name, first=True):
    """Gather what to upload in one folder: the software and, the first time, a fresh backup."""
    site, backup = Site.load(name), None
    if first and not site.running():
        site.start()
    if first:
        if not site.set_up():
            raise ValueError(f"{name} has not been set up yet, so it cannot go online.\n\nClick Start and open, work through all "
                             "the setup screens in your browser, then click Copy to web server again. No files were made.")
        refuse_test(site)
    package = server().package()
    for old in package.parent.glob("*.zip"):  # second names for files that are still in backups
        if (BACKUPS / old.name).is_file():
            old.unlink()
    if first:
        saved = site.backup()
        backup = saved.name
        try:
            os.link(saved, package.parent / backup)  # no extra disk space
        except OSError:
            shutil.copyfile(saved, package.parent / backup)
    return argparse.Namespace(folder=package.parent, backup=backup)


def rollback(name):
    """Swap back to the project used before the last update. Both copies are kept."""
    site = Site.load(name)
    if not site.previous:
        raise ValueError("There is no earlier version to return to.")
    old = site.sibling(site.previous["key"], **{k: v for k, v in site.previous.items() if k != "key"})
    old.previous, old.retired = site.snapshot(), site.retired
    try:
        if site.domain:
            site.offline = True
            site.save()
            server().refresh()
        site.stop()
        old.up()
        old.verify()
    except BaseException:
        try:
            old.stop()
        finally:
            site.start()
        raise
    old.save()
    if old.domain:
        server().refresh()
    say(f"{name} is back on {old.release} at {old.url}. Anything entered since the update is not in this copy.")
    say("Running rollback again returns to the updated copy.")
    return old


def first_entry(name, number):
    """Make the next entry get this number, so entries can start at 101 rather than 1.

    BCOE&M numbers entries with the row number of its entries table. The competition is started if needed."""
    site = Site.load(name)
    if not isinstance(number, int) or not 1 <= number <= 999999:
        raise ValueError("The first entry number must be a whole number from 1 to 999999.")
    if site.pending or not site.running():
        site.start()
    table = site.prefix + "brewing"
    if table not in site.tables():
        raise ValueError("Finish the setup screens before choosing the first entry number.")
    highest = int(site.sql(f"SELECT IFNULL(MAX(id),0) FROM `{table}`;") or 0)
    if number <= highest:
        raise ValueError(f"{name} already has an entry numbered {highest}, so the next entry cannot be {number}. "
                         f"Choose {highest + 1} or higher. Existing entries keep their numbers.")
    site.sql(f"ALTER TABLE `{table}` AUTO_INCREMENT = {number};")
    now = int(site.sql("SELECT AUTO_INCREMENT FROM information_schema.tables WHERE table_schema=DATABASE() "
                       f"AND table_name='{table}';") or 0)
    if now != number:
        raise RuntimeError(f"The database did not accept {number}. The next entry will be number {now}.")
    say(f"The next entry in {name} will be number {number}."
        + (f" Existing entries keep their numbers, up to {highest}." if highest else ""))
    return number


# ------------------------------------------- importing an existing BCOE&M site

def read_dump(source, dest):
    """Copy a .sql or .sql.gz export to dest, refusing files that would import badly."""
    opener = gzip.open if str(source).lower().endswith(".gz") else open
    head, tail, has_tables = b"", b"", False
    with opener(source, "rb") as src, dest.open("xb") as dst:
        for line in src:
            if not head and line.startswith((b"\xff\xfe", b"\xfe\xff")):
                raise ValueError("This export is in UTF-16, which PowerShell's > creates. Export again on the server "
                                 "itself, or use mariadb-dump --result-file=FILE.")
            if len(head) < 4000:
                head += line[:4000]
            if re.match(rb"\s*(USE\s+[`\w]|CREATE\s+DATABASE\b)", line, re.I):
                raise ValueError("This export names its own database. Export it again without --databases or "
                                 "--all-databases (in phpMyAdmin, untick 'Add CREATE DATABASE / USE statement').")
            has_tables = has_tables or line.lstrip().upper().startswith(b"CREATE TABLE")
            tail = (tail + line)[-4000:]
            dst.write(line)
    if not has_tables:
        raise ValueError("This file does not look like a database export.")
    if re.search(rb"(MariaDB|MySQL) dump ", head) and b"Dump completed" not in tail:
        raise ValueError("This export is cut short: its 'Dump completed' line is missing. Export it again.")


def pack_uploads(source, dest):
    """Build uploads.tar.gz from a folder holding user_docs, user_images and mods, or from a .tar.gz of them."""
    if source is None:
        with tarfile.open(dest, "x:gz"):
            return 0
    source = Path(source)
    if source.is_file():
        shutil.copyfile(source, dest)
        check_uploads(dest)
        with tarfile.open(dest, "r:gz") as t:
            return sum(m.isfile() for m in t)
    folders = [(source / n, n) for n in FOLDERS if (source / n).is_dir()]
    if not folders:
        raise ValueError(f"{source} does not contain a user_docs or user_images folder.")
    return pack_folders(folders, dest)


def pack_folders(folders, dest):
    count = 0
    with tarfile.open(dest, "x:gz") as t:
        for folder, name in folders:
            for f in sorted(folder.rglob("*")):
                if f.is_symlink():
                    raise ValueError(f"{f} is a link. Copy the real file and try again.")
                if f.is_file():
                    info = t.gettarinfo(f, name + "/" + f.relative_to(folder).as_posix())
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mode = 0o644
                    with f.open("rb") as data:
                        t.addfile(info, data)
                    count += 1
    check_uploads(dest)
    return count


def import_site(name, dump, uploads=None, release=None, prefix=None, keep_live=False):
    """Create a competition from another BCOE&M server's SQL export and uploaded files."""
    valid_name(name)
    if prefix is not None:
        valid_prefix(prefix)
    target = Release(release or releases(official=True)[-1])
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        read_dump(dump, work / PARTS[0])
        files = pack_uploads(uploads, work / PARTS[1])
        site = Site.create(name, pending=True, release=target.name, image=target.image())
        site.up("db")
        if site.tables():
            raise RuntimeError("Destination database is not empty. Import cancelled.")
        say("Importing the database.")
        with (work / PARTS[0]).open("rb") as data:
            site.compose("exec", "-T", "db", "sh", "-ec", QUERY, stdin=data)
        found = [t[:-len("bcoem_sys")] for t in site.tables() if t.endswith("bcoem_sys")]
        if prefix is None:
            if len(found) != 1:
                raise ValueError("Could not work out the table prefix. "
                                 + (f"Found {found}. Choose one with --prefix." if found
                                    else "The export has no bcoem_sys table, so it is not a BCOE&M 2.3.2 or later database."))
            prefix = valid_prefix(found[0])
        elif prefix not in found:
            raise ValueError(f"No BCOE&M tables use the prefix '{prefix}'. Found {found}.")
        site.prefix = prefix
        site.save()
        version, finished, _ = site.state()
        if not finished:
            raise ValueError("The exported competition never finished its setup screens.")
        if version_key(version) > version_key(target.database_version):
            raise ValueError(f"The export comes from BCOE&M {version}, which is newer than {target.name}. Add that release first.")
        say(f"Found BCOE&M {version}" + (f" with table prefix {prefix}" if prefix else " with no table prefix"))
        if not keep_live:
            switch_off_live_services(site)
        if files:
            with (work / PARTS[1]).open("rb") as data:
                site.uploads(restore=True, stdin=data)
        before = site.key_counts()
        warning = None
        try:
            site.open_and_migrate()
        except MigrationErrors as e:
            warning = e
        site.pending = False
        site.save()
    after = site.key_counts()
    say(f"\n{name} is ready at {site.url}\n  Uploaded files: {files}")
    for label in before:
        say(f"  {label.capitalize()}: {before[label]} in the export, {after.get(label, 0)} now"
            + ("" if after.get(label) == before[label] else "   <-- CHECK THIS"))
    site.report_modules()
    if not files:
        say("  No uploads were imported. Scoresheets and logos will be missing.")
    say("  Re-enter the SMTP password and any member discount password under Admin > Preferences before going live.")
    if warning:
        say(f"  WARNING: {warning}\n  Do not go live until this is understood.")
    return site


def switch_off_live_services(site):
    """A test copy must not email entrants or accept real payments."""
    table = site.prefix + "preferences"
    present = site.sql("SELECT column_name FROM information_schema.columns WHERE table_schema=DATABASE() "
                       f"AND table_name='{table}';").split()
    changes = [f"`{c}`={v}" for c, v in (("prefsEmailSMTP", "0"), ("prefsPaypal", "'N'"), ("prefsPaypalIPN", "0"),
                                         ("prefsStripe", "'N'")) if c in present]
    if not changes:
        raise RuntimeError("Could not find the email and payment settings to switch off.")
    site.sql(f"UPDATE `{table}` SET {', '.join(changes)};")
    say("Email and online payments are switched off in this copy.")


# ---------------------------------------------------------------- commands

SERVER_ACTIONS = {
    "install": "server: install the software package you have just uploaded",
    "go-live": "server: give a competition its public HTTPS address",
    "take-down": "server: remove a competition's public address",
    "health": "server: check sites, certificates, disk space and backups",
    "setup-backups": "server: connect encrypted backup storage",
    "nightly": "server: back up every public competition (runs by itself each night)",
    "fetch": "server: get the newest stored backup of a competition",
    "alerts": "server: set a monitoring address to call after each backup",
    "proxy-update": "server: update Caddy",
}


def run(action, name=None, archive=None, **options):
    if action == "list":
        for s in sites():
            say(f"{s.name}  {s.url}  " + ("incomplete" if s.pending else f"BCOE&M {s.release}  {s.project}"))
            for project in ([f"bcoem-{s.name}-{s.previous['key']}"] if s.previous else []) + s.retired:
                say(f"    kept from an earlier update: {project}")
        return
    if action == "check":
        Site.load(name).compose("config", "--quiet")
        return
    if action == "package":
        return server().package()
    ready()
    if action in SERVER_ACTIONS:
        return server().run(action, name, archive)
    if action == "add-release":
        return add_release(archive)
    if action == "import":
        return import_site(name, archive, **options)
    if action == "restore":
        return restore(name, archive)
    if action in ("update", "rebuild"):
        fresh = options.get("fresh", False)  # for an urgent fix: keep the version, and do not reuse an earlier build
        return update(name, options.get("release") or (Site.load(name).release if fresh else ask_release(name)), fresh)
    if action == "put-online":
        return put_online(name, **options)
    if action == "delete":
        return delete(name)
    if action == "copy":
        return copy_site(name, **options)
    if action == "try-update":
        return try_update(name, options["release"])
    if action == "rollback":
        return rollback(name)
    if action == "first-entry":
        return first_entry(name, options["number"])
    if action == "check-pages":
        return testdata().check_pages(Site.load(name))
    if action == "new" and options.get("stage"):
        return testdata().create(name, options["stage"], options.get("release"))
    if action == "new":
        release = Release(options.get("release") or releases(official=True)[-1])
        s = Site.create(name, release=release.name)
    else:
        s = Site.load(name)
    if action == "backup":
        return s.backup()
    if action == "stop":
        return s.stop()
    if action == "add-modules":
        return s.add_modules(archive)
    if action == "status":
        return s.compose("ps", "--all")
    s.start()
    return s


def only_one(action):
    """On a server, stop the nightly backup and a manual update running at the same time."""
    if os.name == "nt" or action in ("list", "status", "check", "health"):
        return None
    import fcntl
    lock = (BASE / ".lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        say("Waiting for another competition command, such as the nightly backup, to finish.")
        fcntl.flock(lock, fcntl.LOCK_EX)
    return lock


def main():
    if len(sys.argv) == 1:
        from window import show
        return show(sys.modules[__name__])
    ap = argparse.ArgumentParser(description=__doc__)
    subs = ap.add_subparsers(dest="action", required=True)
    for action, text in (("new", "create an empty competition"), ("start", ""), ("stop", ""), ("status", ""),
                         ("backup", ""), ("check", "validate its Compose settings"),
                         ("rollback", "undo the last update"), ("list", ""),
                         ("first-entry", "choose the number the next entry gets, such as 101"),
                         ("check-pages", "open every page of a test competition and report errors"),
                         ("delete", "permanently remove a competition, keeping its backup ZIPs"),
                         ("update", "move to a newer release, or refresh PHP and MariaDB"),
                         ("rebuild", "same as update"), ("restore", "restore a backup under a new name"),
                         ("add-modules", "copy custom module files into a competition"),
                         ("import", "create a competition from an existing BCOE&M server"),
                         ("add-release", "add a BCOE&M version from a download or your own folder"),
                         ("package", "make the file to upload to a server"), *SERVER_ACTIONS.items()):
        p = subs.add_parser(action, help=text)
        if action == "alerts":
            p.add_argument("name", metavar="address", help="https address, or off")
        elif action not in ("list", "package", "health", "setup-backups", "nightly", "proxy-update", "add-release", "install"):
            p.add_argument("name", help="competition name")
        if action in ("restore", "import", "add-release", "add-modules"):
            p.add_argument("archive", type=Path, nargs="?" if action == "restore" else None,
                           help={"restore": "backup ZIP. Leave it out to use the newest one you uploaded", "import": "SQL export (.sql or .sql.gz)",
                                                       "add-release": "downloaded Source code file, or a BCOE&M folder",
                                                       "add-modules": "folder containing the module files"}[action])
        if action == "first-entry":
            p.add_argument("number", type=int, help="number for the next entry, above any existing entry")
        if action == "go-live":
            p.add_argument("archive", metavar="domain", help="e.g. beerfest.example.com")
        if action in ("new", "update", "rebuild", "import"):
            p.add_argument("--release", help="BCOE&M release to use")
        if action in ("update", "rebuild"):
            p.add_argument("--fresh", action="store_true",
                           help="for an urgent security fix: download everything again, and keep the same BCOE&M version")
        if action == "new":
            p.add_argument("--stage", choices=("open", "judging", "finished"),
                           help="fill it with made-up people and entries, at this stage")
        if action == "import":
            files = p.add_mutually_exclusive_group(required=True)
            files.add_argument("--uploads", type=Path, help="folder containing user_docs, user_images and mods, or a .tar.gz of them")
            files.add_argument("--no-uploads", action="store_true")
            p.add_argument("--prefix", help="only needed if it cannot be detected")
            p.add_argument("--keep-live", action="store_true",
                           help="final cutover only: leave email and payments switched on")
    args = vars(ap.parse_args())
    args.pop("no_uploads", None)
    if args["action"] == "delete":
        Site.load(args["name"])
        say(f"This permanently deletes {args['name']} from this computer: entries, accounts, uploads and earlier versions.\n"
            f"Backup ZIPs of it here: {len(backups_of(args['name']))}. They are kept.")
        if input("Type its name to delete it: ").strip() != args["name"]:
            raise ValueError("That did not match. Nothing was deleted.")
    lock = only_one(args["action"])  # held until this process ends
    run(args.pop("action"), args.pop("name", None), args.pop("archive", None), **args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, KeyError, subprocess.SubprocessError, OSError, tarfile.TarError, zipfile.BadZipFile) as e:
        sys.exit(str(e))
