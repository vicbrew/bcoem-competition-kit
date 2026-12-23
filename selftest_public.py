"""Checks the public-server features on this computer: HTTPS, going live, scoresheet privacy, off-site backup.

Uses made-up data, made-up addresses, test certificates and spare ports. Results go to selftest-public-result.txt."""
import base64
import http.client
import http.cookiejar
import re
import socket
import ssl
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request

import selftest as t

m = t.m
t.WORK = m.BASE / "selftest-data-public"
t.RESULT = m.BASE / "selftest-public-result.txt"
m.SITES, m.BACKUPS, m.PORTS = t.WORK / "competitions", t.WORK / "backups", range(19950, 19990)
s = m.server()
s.DATA, s.PROJECT, s.NETWORK = t.WORK / "server-data", "bcoem-selftest-proxy", "bcoem-selftest-public"
s.DEFAULTS.update(http=19990, https=19991, test_certificates=True)
ONE, TWO = "beerfest.selftest.test", "winter.selftest.test"
PASSWORD = "made-up-password"
CONTEXT = ssl.create_default_context()
CONTEXT.check_hostname, CONTEXT.verify_mode = False, ssl.CERT_NONE


class Here(http.client.HTTPSConnection):
    """Send every address to the test Caddy on this computer."""
    def connect(self):
        self.sock = CONTEXT.wrap_socket(socket.create_connection(("127.0.0.1", 19991), 60), server_hostname=self.host)


class Handler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(Here, req)


class Browser:
    def __init__(self, domain, follow=True):
        self.home = f"https://{domain}/"
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.ProxyHandler({}), Handler(),
                                              urllib.request.HTTPCookieProcessor(self.jar),
                                              *([] if follow else [t.NoRedirect()]))

    def get(self, path="", data=None):
        url = path if path.startswith("https://") else self.home + path
        req = urllib.request.Request(url, urllib.parse.urlencode(data).encode() if data else None, {"Referer": self.home})
        try:
            with self.op.open(req, timeout=60) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def sign_in(self, email):
        self.get()
        self.get("includes/process.inc.php?section=login&action=login", dict(loginUsername=email, loginPassword=PASSWORD))
        page = self.get("index.php?section=list")[1].decode("utf-8", "replace")
        t.need("logout" in page.lower(), f"{email} could not sign in")
        return page


def add_people(site):
    """Two entrants with one entry each, one administrator, and released scoresheets."""
    r = site.compose("exec", "-T", "web", "php", "-r", f"echo password_hash('{PASSWORD}', PASSWORD_BCRYPT);", stdout=m.subprocess.PIPE)
    secret = r.stdout.decode()
    b = "baseline_"
    site.sql(f"UPDATE {b}users SET password='{secret}', user_name='admin@selftest.test' WHERE id=1;"
             f"UPDATE {b}brewer SET brewerEmail='admin@selftest.test' WHERE uid=1;")
    for n, name in ((2, "ann"), (3, "bob")):
        site.sql(f"INSERT INTO {b}users (id,user_name,password,userLevel,userCreated) VALUES ({n},'{name}@selftest.test','{secret}','2',NOW());"
                 f"INSERT INTO {b}brewer (uid,brewerFirstName,brewerLastName,brewerEmail,brewerCountry) VALUES ({n},'{name}','Test','{name}@selftest.test','Australia');"
                 f"INSERT INTO {b}brewing (id,brewName,brewBrewerID,brewStyle,brewCategory,brewCategorySort,brewSubCategory,brewJudgingNumber,brewConfirmed,brewPaid,brewReceived)"
                 f" VALUES ({n},'{name} ale','{n}','American Light Lager','1','01','A','00000{n}',1,1,1);")
    release(site, True)


def release(site, on):
    when = 1 if on else int(time.time()) + 864000
    site.sql("DELETE FROM baseline_judging_locations;"
             f"UPDATE baseline_preferences SET prefsDisplayWinners='Y', prefsWinnerDelay='{when}', prefsDisplayScoresheets='Y',"
             f" prefsScoresheetDelay='{when}', prefsDisplaySpecial='E', prefsEval=0;")


def scoresheet_link(page):
    found = re.search(r'href="(https://[^"]*section=scoresheet[^"]*)"', page)
    t.need(found, "the entrant has no scoresheet link")
    return found[1].replace("&amp;", "&")


def alter(link, old, new):
    """What a dishonest entrant could do: change the file name inside an encrypted link without knowing the key."""
    dirty, clean = "+/=", ("_p_", "_s_", "_e_")
    value = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)["scoresheetfilename"][0]
    plain = value
    for d, c in zip(dirty, clean):
        plain = plain.replace(c, d)
    cipher, iv = base64.b64decode(plain).split(b"::", 1)
    iv = bytes(x ^ a ^ b for x, a, b in zip(iv, old.encode().ljust(16, b"\6"), new.encode().ljust(16, b"\6")))
    forged = base64.b64encode(cipher + b"::" + iv).decode()
    for d, c in zip(dirty, clean):
        forged = forged.replace(d, c)
    return link.replace(value, forged)


def scoresheets(site):
    ann, admin = Browser(ONE), Browser(ONE)
    link = scoresheet_link(ann.sign_in("ann@selftest.test"))
    t.check("Entrant can download their own scoresheet", lambda: t.need(ann.get(link)[1].startswith(b"%PDF-1.4 for 2"), ann.get(link)[:2]))

    def stolen():
        code, body, _ = ann.get(alter(link, "000002.pdf", "000003.pdf"))
        t.need(b"%PDF" not in body and code == 403, f"status {code}: {body[:80]}")
    t.check("Altered link cannot fetch another entrant's scoresheet", stolen)
    t.check("Guessing a number cannot fetch a scoresheet", lambda: t.need(
        b"%PDF" not in ann.get("handle.php?section=pdf-download&id=000003")[1], "downloaded"))

    admin.sign_in("admin@selftest.test")
    t.check("Administrator can still download any scoresheet", lambda: t.need(
        admin.get("handle.php?section=pdf-download&id=000003")[1].startswith(b"%PDF-1.4 for 3"), "refused"))
    t.check("Direct links to uploads are refused", lambda: t.need(
        b"%PDF" not in Browser(ONE).get("user_docs/000003.pdf")[1], "served"))


def tests(work):
    with tarfile.open(m.RELEASES / m.FIRST_RELEASE / "upstream.tar.gz") as tar:
        sample = next(x for x in tar if x.name.endswith("/sql/bcoem_baseline_3.2.X.sql"))
        (work / "live.sql").write_bytes(tar.extractfile(sample).read())
    (work / "user_docs").mkdir()
    for n in (2, 3):
        (work / "user_docs" / f"00000{n}.pdf").write_bytes(f"%PDF-1.4 for {n}".encode())
    a = t.step("Import a competition", lambda: m.import_site("selftest-pa", work / "live.sql", uploads=work))
    add_people(a)
    first = t.step("Back it up", a.backup)
    t.check("Bad web addresses are refused", lambda: t.expect_failure(lambda: s.go_live("selftest-pa", "https://x.y/"), "without https"))
    a = t.step("Go live with HTTPS", lambda: s.go_live("selftest-pa", ONE))
    t.check("Site restarts by itself", lambda: t.need(m.dock(
        "inspect", "-f", "{{.HostConfig.RestartPolicy.Name}}", f"{a.project}-web-1", stdout=m.subprocess.PIPE
    ).stdout.strip() == b"unless-stopped", "no restart policy"))

    def secure():
        b = Browser(ONE)
        status, body, headers = b.get()
        t.need(status == 200 and headers["Strict-Transport-Security"], f"status {status}")
        t.need(b"http://127.0.0.1" not in body and f"http://{ONE}".encode() not in body, "page has insecure links")
        t.need(b.jar and all(c.secure for c in b.jar if len(c.name) == 32), "session cookie is not HTTPS-only")
    t.check("Pages use the public address and secure cookies", secure)
    t.check("Installer is closed to visitors", lambda: t.need(
        b"Setup Cannot Run" in Browser(ONE, follow=False).get("setup.php")[1], "open"))
    t.step("Scoresheet privacy", lambda: scoresheets(a))

    b = t.step("Restore a second competition", lambda: m.restore("selftest-pb", first))
    t.check("One address cannot serve two competitions", lambda: t.expect_failure(lambda: s.go_live("selftest-pb", ONE), "belongs to"))
    b = t.step("Second competition goes live beside the first", lambda: s.go_live("selftest-pb", TWO))
    b.sql("UPDATE baseline_contest_info SET contestName='Winter Test Open';")
    t.check("Each address shows its own competition", lambda: t.need(
        b"Winter Test Open" in Browser(TWO).get()[1] and b"Winter Test Open" not in Browser(ONE).get()[1], "mixed up"))

    # Restic keeps its encrypted store in the test's own backup folder here.
    values = dict(RESTIC_REPOSITORY="/data/store", RESTIC_PASSWORD="made-up")
    t.step("Connect backup storage", lambda: s.connect_offsite(values))
    t.check("A wrong backup password is refused", lambda: t.expect_failure(
        lambda: s.connect_offsite(dict(values, RESTIC_PASSWORD="wrong")), "different password"))
    t.step("Nightly backup of both", s.nightly)
    t.check("Stored backup is encrypted", lambda: t.need(not any(
        b"ann@selftest" in f.read_bytes() or f.read_bytes()[:2] == b"PK" for f in (m.BACKUPS / "store" / "data").rglob("*") if f.is_file()), "readable"))
    for f in (m.BACKUPS / "nightly").glob("*.zip"):
        f.unlink()
    zip_file = t.step("Fetch the newest stored backup", lambda: s.fetch("selftest-pa"))
    c = t.step("Restore from it", lambda: m.restore("selftest-pc", zip_file))
    t.check("Restored entries match", lambda: t.need(c.key_counts() == a.key_counts(), "differ"))
    c.stop()
    t.check("Health check passes", s.health)
    real_built = m.Site.built
    m.Site.built = lambda self: t.time.time() - 40 * 86400
    try:
        t.check("Health check warns when an update is overdue", lambda: t.expect_failure(s.health, "problem"))
    finally:
        m.Site.built = real_built

    # An update must hide the half-finished copy from visitors, then serve the new one.
    real_image, real_open, seen = m.Release.image, m.Site.open_and_migrate, []
    m.Release.image = lambda self, fresh=False, **k: real_image(self)

    def watched(self):
        real_open(self)
        seen.append(Browser(ONE).get()[0])
    m.Site.open_and_migrate = watched
    try:
        new = t.step("Update while public", lambda: m.update("selftest-pa"))
        t.check("Visitors saw the maintenance page during it", lambda: t.need(seen == [503], seen))
        t.check("Updated copy is live", lambda: t.need(new.key != a.key and Browser(ONE).get()[0] == 200, "not live"))

        def broken(self):
            raise RuntimeError("simulated update failure")
        m.Site.open_and_migrate = broken
        t.check("A failed update is cancelled", lambda: t.expect_failure(lambda: m.update("selftest-pa"), "simulated"))
        t.check("Site is live again after the failure", lambda: t.need(Browser(ONE).get()[0] == 200, "not live"))
    finally:
        m.Release.image, m.Site.open_and_migrate = real_image, real_open
    back = t.step("Undo the update while public", lambda: m.rollback("selftest-pa"))
    t.check("Earlier copy is live", lambda: t.need(back.key == a.key and Browser(ONE).get()[0] == 200, "not live"))
    b.stop()
    t.check("A stopped site shows the maintenance page", lambda: t.need(Browser(TWO).get()[0] == 503, Browser(TWO).get()[0]))
    t.check("Nightly backup reports the stopped site", lambda: t.expect_failure(s.nightly, "selftest-pb was not backed up"))
    t.step("Take the address down", lambda: s.take_down("selftest-pa"))


def clean_up():
    for action in (lambda: s.proxy("down", "--volumes"), lambda: m.dock("network", "rm", s.NETWORK)):
        try:
            action()
        except Exception as e:
            t.log(f"Could not remove the test Caddy: {e}")


if __name__ == "__main__":
    t.main(tests, clean_up)
