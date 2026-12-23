"""End-to-end check against real Docker, using made-up data and its own records.

Only Docker projects created by this run are removed. Results go to selftest-result.txt."""
import http.cookiejar
import shutil
import sys
import tarfile
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

import manager as m

WORK = m.BASE / "selftest-data"
RESULT = m.BASE / "selftest-result.txt"
m.SITES = WORK / "competitions"
m.BACKUPS = WORK / "backups"
m.PORTS = range(19900, 19950)
lines, projects, failures = [], {}, []
original_init = m.Site.__init__


def tracked_init(self, *a, **k):
    original_init(self, *a, **k)
    projects[self.project] = self


m.Site.__init__ = tracked_init


def log(text):
    print(text, flush=True)
    lines.append(text)
    RESULT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def step(name, fn):
    began = time.monotonic()
    try:
        value = fn()
    except BaseException as e:
        log(f"FAIL  {name}: {type(e).__name__}: {e}")
        raise
    log(f"PASS  {name} ({time.monotonic() - began:.0f}s)")
    return value


def check(name, fn):
    """A single observation. Record a failure and carry on, so one run reports everything."""
    try:
        step(name, fn)
    except Exception:
        failures.append(name)


def need(condition, message):
    if not condition:
        raise AssertionError(message)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(url, follow=True):
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar),
                                     *([] if follow else [NoRedirect()]))
    try:
        with op.open(url, timeout=60) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        if follow or e.code not in (301, 302, 303):
            raise
        body = e.read()
    return body.decode("utf-8", "replace"), {c.name for c in jar}


def file_text(site):
    return site.compose("exec", "-T", "web", "cat", "user_docs/000001.pdf", stdout=m.subprocess.PIPE).stdout


def app_password(site):
    return site.compose("exec", "-T", "web", "cat", "/run/competition/app/password", stdout=m.subprocess.PIPE).stdout


def expect_failure(fn, text):
    try:
        fn()
    except Exception as e:
        need(text in str(e), f"Unexpected message: {e}")
        return
    raise AssertionError("This should have been refused")


def tests(work):
    release = m.FIRST_RELEASE
    log(f"BCOE&M {release}, {time.strftime('%Y-%m-%d %H:%M')}")
    # BCOE&M ships a sample 3.0.1 database that uses a table prefix: a good stand-in for an older live site.
    with tarfile.open(m.RELEASES / release / "upstream.tar.gz") as t:
        sample = next(x for x in t if x.name.endswith("/sql/bcoem_baseline_3.2.X.sql"))
        dump = work / "live.sql"
        dump.write_bytes(t.extractfile(sample).read())
    (work / "user_docs").mkdir()
    (work / "user_images").mkdir()
    (work / "user_docs" / "000001.pdf").write_bytes(b"%PDF-1.4 made-up scoresheet")

    (work / "mods").mkdir()
    (work / "mods" / "test_module.php").write_text("<?php echo 'made-up module'; ?>")

    step("Build the image", m.Release(release).image)
    check("An official download already held is recognised", lambda: need(
        m.add_release(m.RELEASES / release / "upstream.tar.gz") == release, "not recognised"))
    (work / "not-bcoem").mkdir()
    check("A folder that is not BCOE&M is refused", lambda: expect_failure(lambda: m.add_release(work / "not-bcoem"), "not BCOE&M"))
    old = work / "old-bcoem" / "includes"
    old.mkdir(parents=True)
    (old / "current_version.inc.php").write_text('<?php $current_version = "2.7.1.1";')
    check("A version older than this kit is refused", lambda: expect_failure(lambda: m.add_release(old.parent), "or newer"))
    a = step("Import an older site and upgrade its database",
             lambda: m.import_site("selftest-a", dump, uploads=work, release=release))
    need(a.prefix == "baseline_", "The table prefix was not detected")
    check("Database reached this release", lambda: need(
        a.state()[0] == m.Release(release).database_version, a.state()[0]))
    a.sql("INSERT INTO `baseline_brewing` (`brewName`) VALUES ('Made-up Pale Ale');")
    counts = a.key_counts()
    check("Entry, account and scoresheet are present", lambda: need(
        counts["entries"] == 1 and counts["accounts"] == 1 and file_text(a).startswith(b"%PDF"), counts))
    check("Installer is closed", lambda: need("Setup Cannot Run" in get(a.url + "setup.php", follow=False)[0], "installer is open"))

    def module(site):
        text = site.compose("exec", "-T", "web", "php", "mods/test_module.php", stdout=m.subprocess.PIPE).stdout
        need(text == b"made-up module", f"module output was {text!r}")
        r = site.compose("exec", "-T", "--user", "www-data", "web", "sh", "-c",
                         "echo x >> mods/test_module.php && echo WRITABLE || true",
                         stdout=m.subprocess.PIPE, stderr=m.subprocess.DEVNULL)
        need(b"WRITABLE" not in r.stdout, "the website can alter module code")

    def add_more():
        (work / "more").mkdir()
        (work / "more" / "second.php").write_text("<?php echo 'two'; ?>")
        a.add_modules(work / "more")
        module(a)
        need(a.compose("exec", "-T", "web", "php", "mods/second.php", stdout=m.subprocess.PIPE).stdout == b"two", "not added")
    check("Custom module runs but the website cannot alter it", lambda: module(a))
    check("More modules can be added later", add_more)
    check("Website can still save uploads", lambda: a.compose(
        "exec", "-T", "--user", "www-data", "web", "sh", "-ec",
        "touch user_docs/t user_images/t; rm user_docs/t user_images/t", stdout=m.subprocess.DEVNULL))

    b = step("Create a second, empty competition", lambda: m.run("new", "selftest-b"))
    check("Second competition shows its installer", lambda: need("Setup Cannot Run" not in get(b.url)[0], "blocked"))

    def session_names():
        # First response only: the installer's first page deliberately clears its session cookie.
        one, two = (get(s.url, follow=False)[1] for s in (a, b))
        need(one and two and not one & two, f"cookies {sorted(one)} and {sorted(two)}")
    check("Browser session names differ", session_names)

    backup = step("Back up one while the other runs", a.backup)
    need(b.running(), "The second competition stopped")
    c = step("Restore into a separate copy", lambda: m.restore("selftest-c", backup))
    check("Restored copy matches", lambda: need(c.rows().keys() == a.rows().keys() and c.key_counts() == counts
                                                and file_text(c) == file_text(a), "contents differ"))
    c.sql("UPDATE `baseline_brewing` SET `brewName`='Changed';")
    check("Restored copy has the module", lambda: module(c))
    check("Copies are independent", lambda: need(
        a.sql("SELECT brewName FROM baseline_brewing;") == "Made-up Pale Ale", "original changed"))
    c.stop()

    password = app_password(a)
    updated = step("Update (fresh PHP and MariaDB, same release)", lambda: m.update("selftest-a"))
    check("Update kept entries, scoresheet and email key", lambda: need(
        updated.key_counts() == counts and file_text(updated).startswith(b"%PDF")
        and app_password(updated) == password, "data differs"))
    check("Update kept the module", lambda: module(updated))
    back = step("Undo the update", lambda: m.rollback("selftest-a"))
    check("Original is back with its data", lambda: need(
        back.key == a.key and back.key_counts() == counts and file_text(back).startswith(b"%PDF"), "data differs"))

    real, real_image = m.Site.open_and_migrate, m.Release.image
    m.Release.image = lambda self, fresh=False, **k: real_image(self)  # skip a second long build

    def broken(self):
        raise RuntimeError("simulated update failure")
    m.Site.open_and_migrate = broken
    try:
        check("A failed update is cancelled", lambda: expect_failure(lambda: m.update("selftest-a"), "simulated"))
    finally:
        m.Site.open_and_migrate, m.Release.image = real, real_image
    after = m.Site.load("selftest-a")
    check("Original is running and unchanged after the failure", lambda: need(
        after.key == a.key and after.running() and after.key_counts() == counts, "original affected"))
    check("Duplicate names are refused", lambda: expect_failure(lambda: m.restore("selftest-b", backup), "exists"))

    made = step("Making a finished test competition and opening its pages", lambda: m.testdata().create("selftest-made", "finished"))
    check("Every page of the test competition opens without errors", lambda: need(
        "No errors found" in m.testdata().check_pages(made), "see page-check.txt"))
    check("A test competition cannot be put online", lambda: expect_failure(lambda: m.put_online("selftest-made"), "test competition"))
    check("Real competitions are not mistaken for test ones", lambda: need(not m.is_test(after), "refused by mistake"))


def main(tests=tests, clean_up=lambda: None):
    failed = False
    m.ready()
    if WORK.exists():
        sys.exit(f"The folder {WORK.name} is left over from an earlier run. Delete it and try again.")
    try:
        with tempfile.TemporaryDirectory() as folder:
            tests(Path(folder))
    except BaseException:
        failed = True
        log(traceback.format_exc(limit=6))
    if failed or failures:
        for site in list(projects.values()):
            r = m.subprocess.run(["docker", "--context", "desktop-linux" if m.os.name == "nt" else "default", "logs",
                                  "--tail", "30", f"{site.project}-web-1"], capture_output=True)
            if r.returncode == 0:
                log(f"--- {site.project} web log\n{(r.stdout + r.stderr).decode(errors='replace')}")
    if failures:
        failed = True
        log("Failed checks: " + "; ".join(failures))
    log("Removing the test competitions.")
    for site in projects.values():
        assert site.name.startswith("selftest-")
        try:
            site.compose("down", "--volumes", "--remove-orphans")
        except Exception as e:
            log(f"Could not remove {site.project}: {e}")
    clean_up()
    for f in WORK.rglob("*"):
        f.chmod(0o700)  # stored backups are read-only, which stops Windows deleting them
    shutil.rmtree(WORK, ignore_errors=True)
    log("RESULT: " + (f"FAILED. Send {RESULT.name} back for diagnosis." if failed else "ALL CHECKS PASSED"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
