"""Makes a competition full of made-up people and entries, and checks its pages for errors.

For use on this computer only. The password below is public, so a test competition cannot be put online."""
import html
import http.cookiejar
import re
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

m = None  # set by manager.py
PASSWORD = "TestBrew2027"
STAGES = {
    "open": "Entries open: people can register and add entries. Some entries are unpaid. Nothing has been received.",
    "judging": "Judging day: entries are closed and received. Tables, judges and stewards are assigned. No scores yet.",
    "finished": "Finished: scores, places, best of show and best brewer are in. Results and scoresheets are published.",
}
# id, sign-in name, first name, last name, level (0 = top administrator, 1 = administrator, 2 = everyone else), role
PEOPLE = [
    (1, "admin", "Alex", "Admin", 0, "Top-level administrator"),
    (2, "organiser", "Olive", "Organiser", 1, "Administrator"),
    *[(9 + n, f"entrant{n}", first, last, 2, "Entrant") for n, (first, last) in enumerate([
        ("Hazel", "Hopkins"), ("Barry", "Barley"), ("Yasmin", "Yeast"), ("Walter", "Waters"), ("Molly", "Maltby"),
        ("Pete", "Pilsner"), ("Stella", "Stout"), ("Carl", "Carboy"), ("Wendy", "Wort"), ("Gus", "Growler"),
        ("Kit", "Kegg"), ("Flora", "Froth")], 1)],
    *[(29 + n, f"judge{n}", first, last, 2, "Judge") for n, (first, last) in enumerate([
        ("Judy", "Fairweather"), ("Paul", "Palate"), ("Nora", "Noseworthy"), ("Tim", "Taster"), ("Rita", "Rating"),
        ("Sam", "Sipwell"), ("Bea", "Bitterman"), ("Colin", "Clarity")], 1)],
    (40, "steward1", "Stu", "Steward", 2, "Steward"),
    (41, "steward2", "Tess", "Tray", 2, "Steward"),
    (42, "staff1", "Fred", "Fetcher", 2, "Staff"),
]
CLUBS = ["Melbourne Brewers", "Test Valley Brewers", None]
# table name, style type (1 beer, 2 cider, 3 mead), [(BJCP 2021 style, entry name)]
TABLES = [
    ("Lagers", 1, [("02A", "Backyard Lager"), ("05D", "Noble Intentions"), ("03B", "Bohemian Raincoat"), ("04A", "Munich Morning"),
                   ("05B", "Cologne Kiss"), ("08A", "Dunkel in the Dark"), ("05D", "Pils Thrills"), ("09A", "Double Trouble Bock")]),
    ("Pale and Bitter Ales", 1, [("18B", "Porch Pale"), ("11B", "Best of British"), ("12C", "Queen's English"), ("18B", "Citrus Circus"),
                                 ("11C", "Extra Specially Bitter"), ("12B", "Southern Sunshine"), ("19A", "Amber Alert"), ("18A", "Golden Hour")]),
    ("IPA", 1, [("21A", "Hop Scotch"), ("21A", "Resin to Believe"), ("21C", "Haze Craze"), ("21C", "Cloudy Judgement"),
                ("22A", "Double Vision"), ("21A", "Bitter Rivalry"), ("21C", "Juice Box"), ("22A", "Imperial Measures")]),
    ("Stout and Porter", 1, [("15B", "Dublin Down"), ("20A", "Porter House"), ("16A", "Milk Run"), ("16B", "Oat Couture"),
                             ("20C", "Czar Struck"), ("13C", "London Fog"), ("20B", "Star Spangled Stout"), ("15C", "Export Duty")]),
    ("Belgian, Wheat and Specialty", 1, [("10A", "Banana Republic"), ("25B", "Seasonal Farmhand"), ("26C", "Three Wise Monks"),
                                         ("24A", "Wit's End"), ("29A", "Raspberry Beret"), ("30A", "Spice Girl"), ("23A", "Berliner Break")]),
    ("Cider", 2, [("C1A", "Orchard Street"), ("C1B", "West Country Road"), ("C2B", "Blackberry Way"), ("C1D", "Pear Pressure")]),
    ("Mead", 3, [("M1A", "Dry Humour"), ("M2C", "Berry Nice"), ("M1C", "Honey Trap"), ("M3B", "Vanilla Sky")]),
]
INFO = {"29A": "Raspberry, 200 g per litre", "30A": "Base style: American amber. Cinnamon and orange peel", "C2B": "Blackberries",
        "M2C": "Strawberries", "M3B": "Vanilla bean", "23A": "Served without syrup"}
SCORES = [42, 38, 35, 33, 31, 29, 27, 24]


def email(name):
    return f"{name}@{m.TEST_DOMAIN}"


def entries():
    """[(entry id, owner id, table number, style type, style code, name, position at its table)]"""
    owners = [p[0] for p in PEOPLE if p[5] == "Entrant"] + [30]  # one judge has entered too
    out = []
    for t, (_, kind, items) in enumerate(TABLES, 1):
        for place, (style, name) in enumerate(items):
            owner = owners[len(out) * 5 % len(owners)]
            out.append((len(out) + 1, owner, t, kind, style, name, place))
    return out


class Copied(str):
    """A value the database looks up itself. Some style names in the sample data end with a stray line break."""


def quote(value):
    if isinstance(value, Copied):
        return value
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


class Filler:
    """Writes rows, leaving out any column that a BCOE&M version does not have."""

    def __init__(self, site):
        self.site, self.columns, self.statements, self.missing = site, {}, [], set()
        for line in site.sql("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema=DATABASE();").splitlines():
            table, column = line.split("\t")
            self.columns.setdefault(table, set()).add(column)

    def known(self, table, row, optional):
        have = self.columns.get(self.site.prefix + table)
        if have is None:
            raise RuntimeError(f"This BCOE&M version has no {table} table, so the test data needs adjusting for it.")
        gone = [c for c in row if c not in have]
        self.missing.update(f"{table}.{c}" for c in gone if c not in optional)
        return {c: v for c, v in row.items() if c in have}

    def add(self, table, optional=(), **row):
        row = self.known(table, row, optional)
        self.statements.append(f"INSERT INTO `{self.site.prefix}{table}` ({','.join(f'`{c}`' for c in row)}) "
                               f"VALUES ({','.join(quote(v) for v in row.values())});")

    def change(self, table, where="id=1", optional=(), **row):
        row = self.known(table, row, optional)
        self.statements.append(f"UPDATE `{self.site.prefix}{table}` SET {','.join(f'`{c}`={quote(v)}' for c, v in row.items())} WHERE {where};")

    def clear(self, *tables):
        self.statements += [f"DELETE FROM `{self.site.prefix}{t}`;" for t in tables if self.site.prefix + t in self.columns]

    def save(self):
        self.site.sql("START TRANSACTION;\n" + "\n".join(self.statements) + "\nCOMMIT;")
        if self.missing:
            m.say("NOTE: this BCOE&M version does not have: " + ", ".join(sorted(self.missing)) + ". The test data went in without them.")


def fill(site, stage):
    """Replace the sample data in a freshly imported competition."""
    f, now, day = Filler(site), int(time.time()), 86400
    secret = site.compose("exec", "-T", "web", "php", "-r", f"echo password_hash('{PASSWORD}', PASSWORD_BCRYPT);",
                          stdout=m.subprocess.PIPE).stdout.decode().strip()
    styles = {}
    for line in site.sql(f"SELECT id, brewStyleGroup, brewStyleNum, IF(brewStyleReqSpec=1,1,0) FROM `{site.prefix}styles` "
                         "WHERE brewStyleVersion='BJCP2021' AND brewStyleOwn='bcoe';").splitlines():
        number, group, sub, required = line.split("\t")
        styles[group + sub] = (number, group, sub, required == "1")
    opened, closed, judged = {"open": (now - 14 * day, now + 21 * day, now + 35 * day),
                              "judging": (now - 60 * day, now - 5 * day, now - 3600),
                              "finished": (now - 90 * day, now - 21 * day, now - 10 * day)}[stage]
    published = now - 3 * day if stage == "finished" else judged + 7 * day

    f.clear("users", "brewer", "brewing", "contacts", "drop_off", "sponsors", "staff", "judging_locations", "judging_tables",
            "judging_flights", "judging_assignments", "judging_scores", "judging_scores_bos", "special_best_info",
            "special_best_data", "evaluation", "payments")
    f.change("contest_info", contestName=f"Test Brew Open ({stage})", contestHost="Test Valley Brewers",
             contestHostWebsite="https://test.example", contestHostLocation="Melbourne, VIC",
             contestRegistrationOpen=opened, contestRegistrationDeadline=closed, contestEntryOpen=opened, contestEntryDeadline=closed,
             contestEntryEditDeadline=closed, contestJudgeOpen=opened, contestJudgeDeadline=judged - day,
             contestDropoffOpen=opened, contestDropoffDeadline=closed, contestShippingOpen=opened, contestShippingDeadline=closed,
             contestAwardsLocName="Test Valley Hall", contestAwardsLocation="1 Example Street, Melbourne VIC 3000",
             contestAwardsLocDate=published, contestAwardsLocTime=published, contestEntryFee=10, contestEntryFeeDiscount="N",
             contestEntryCap=None, contestBottles="<p>Two bottles for each entry. This is a made-up competition for testing.</p>",
             contestAwards="<p>Medals for first, second and third at each table.</p>",
             contestBOSAward="<p>A made-up trophy for best of show.</p>")
    f.change("preferences", optional=("prefsStripe",), prefsEmailSMTP=0, prefsEmailRegConfirm=0, prefsPaypal="N", prefsPaypalIPN=0, prefsStripe="N", prefsCash="Y",
             prefsCurrency="A$", prefsStyleSet="BJCP2021", prefsEval=0, prefsDisplaySpecial="E", prefsProEdition=0, prefsWinnerMethod=0,
             prefsDateFormat="2", prefsTimeZone="10.002", prefsTimeFormat=0, prefsShipping=0, prefsDropOff=1, prefsHideRecipe="Y",
             prefsPayToPrint="N", prefsUserEntryLimit="8", prefsSponsors="Y", prefsSponsorLogos="N", prefsContact="Y", prefsCAPTCHA=0,
             prefsShowBestBrewer=3, prefsShowBestClub=3, prefsBestBrewerTitle="Best Brewer", prefsBestClubTitle="Best Club",
             prefsFirstPlacePts=5, prefsSecondPlacePts=3, prefsThirdPlacePts=1, prefsDisplayWinners="Y" if stage == "finished" else "N",
             prefsWinnerDelay=published, prefsDisplayScoresheets="Y" if stage == "finished" else "N", prefsScoresheetDelay=published)
    f.change("judging_preferences", jPrefsQueued="Y", jPrefsFlightEntries=15, jPrefsMaxBOS=3, jPrefsRounds=1, jPrefsBottleNum=2,
             jPrefsJudgingOpen=judged, jPrefsJudgingClosed=judged + day // 2, jPrefsTablePlanning=0)
    f.add("drop_off", id=1, dropLocationName="Test Homebrew Shop", dropLocation="2 Example Street, Melbourne VIC 3000", dropLocationPhone="0400 000 000")
    f.add("contacts", id=1, contactFirstName="Olive", contactLastName="Organiser", contactPosition="Competition Coordinator", contactEmail=email("organiser"))
    f.add("sponsors", id=1, sponsorName="Test Homebrew Shop", sponsorURL="https://test.example", sponsorText="A made-up sponsor.",
          sponsorLocation="Melbourne", sponsorLevel=1, sponsorEnable=1)
    f.add("judging_locations", id=1, judgingLocType=0, judgingDate=judged, judgingDateEnd=judged + day // 2,
          judgingLocName="Test Valley Hall", judgingLocation="1 Example Street, Melbourne VIC 3000", judgingRounds=1)

    for n, (uid, name, first, last, level, role) in enumerate(PEOPLE):
        judge, steward = role == "Judge", role == "Steward"
        # The person's id is the same in every table, because BCOE&M links some by account and some by profile.
        f.add("users", id=uid, user_name=email(name), password=secret, userLevel=str(level), userQuestion="What is this?",
              userQuestionAnswer=secret, userCreated=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(opened + n * 3600)),
              userFailedLogins=0, userAdminObfuscate=0)
        f.add("brewer", id=uid, uid=uid, brewerFirstName=first, brewerLastName=last, brewerAddress=f"{n + 1} Example Street",
              brewerCity="Melbourne", brewerState="VIC", brewerZip="3000", brewerCountry="Australia", brewerPhone1=f"0400 000 {uid:03}",
              brewerClubs=CLUBS[n % 3], brewerEmail=email(name), brewerStaff="Y" if role == "Staff" else "N",
              brewerSteward="Y" if steward else "N", brewerJudge="Y" if judge else "N", brewerJudgeMead="N", brewerJudgeCider="N",
              brewerJudgeRank=("Certified" if n % 2 else "Recognized") if judge else "Non-BJCP", brewerJudgeWaiver="Y",
              brewerJudgeLocation="Y-1" if judge else "N-1", brewerStewardLocation="Y-1" if steward else "N-1",
              brewerJudgeExp="6-10" if judge else "0", brewerDropOff=1)
        if stage != "open" and role != "Entrant":
            f.add("staff", uid=uid, staff_judge=int(judge), staff_judge_bos=int(name in ("judge1", "judge2")), staff_steward=int(steward),
                  staff_organizer=int(name == "organiser"), staff_staff=int(role == "Staff"))

    sorted_styles = {}
    for eid, owner, table, kind, code, name, place in entries():
        if code not in styles:
            raise RuntimeError(f"This BCOE&M version has no BJCP 2021 style {code}, so the test data needs adjusting for it.")
        number, group, sub, required = styles[code]
        sorted_styles.setdefault(table, []).append(number)
        person = next(p for p in PEOPLE if p[0] == owner)
        drink = kind > 1
        f.add("brewing", id=eid, brewName=name, brewStyle=Copied(f"(SELECT TRIM(REGEXP_REPLACE(brewStyle, '[[:cntrl:]]+$', '')) FROM `{site.prefix}styles` WHERE id={number})"), brewCategory=group.lstrip("0"), brewCategorySort=group,
              brewSubCategory=sub, brewInfo=INFO.get(code) or ("Made-up details for testing" if required else None),
              brewMead1="Sparkling" if drink else None, brewMead2="Dry" if drink else None, brewMead3="Standard" if kind == 3 else None,
              brewABV=5 + place / 2, brewBrewerID=str(owner), brewBrewerFirstName=person[2], brewBrewerLastName=person[3],
              brewPaid=0 if stage == "open" and eid % 4 == 0 else 1, brewReceived=0 if stage == "open" else 1, brewConfirmed=1,
              brewJudgingNumber=str(100000 + eid * 7919 % 899999), brewStyleType=kind,
              brewUpdated=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(min(now, opened + eid * 7200))))
        if stage == "open":
            continue
        f.add("judging_flights", flightTable=table, flightNumber=1, flightEntryID=str(eid), flightRound=1, flightPlanning=0)
        if stage == "finished":
            f.add("judging_scores", eid=eid, bid=owner, scoreTable=table, scoreEntry=SCORES[place], scorePlace=place + 1 if place < 3 else None,
                  scoreType=kind, scoreMiniBOS=0)
    if stage != "open":
        judges = [p[0] for p in PEOPLE if p[5] == "Judge"]
        for t, (name, kind, _) in enumerate(TABLES, 1):
            f.add("judging_tables", id=t, tableName=name, tableStyles=",".join(dict.fromkeys(sorted_styles[t])), tableNumber=t, tableLocation=1)
        # judge1 has entries, so give them a table where they have none.
        own = {t for _, owner, t, *_ in entries() if owner == 30}
        free = next(t for t in range(1, len(TABLES) + 1) if t not in own)
        rest = [t for t in range(1, len(TABLES) + 1) if t != free]
        for uid, t in [(30, free)] + list(zip(judges[1:], rest + [free])):
            f.add("judging_assignments", ("assignTeam",), bid=uid, assignment="J", assignTable=t, assignFlight=1, assignRound=1,
                  assignLocation=1, assignPlanning=0, assignRoles="HJ" if uid != judges[-1] else None, assignTeam=1)
        for uid, t in ((40, 1), (41, 2)):
            f.add("judging_assignments", ("assignTeam",), bid=uid, assignment="S", assignTable=t, assignFlight=1, assignRound=1,
                  assignLocation=1, assignPlanning=0)
    if stage == "finished":
        winners = [e for e in entries() if e[6] == 0]
        for kind in (1, 2, 3):
            for place, e in enumerate([w for w in winners if w[3] == kind][:3], 1):
                f.add("judging_scores_bos", eid=e[0], bid=e[1], scoreEntry=SCORES[0], scorePlace=str(place), scoreType=kind)
        f.add("special_best_info", id=1, sbi_name="Best Entry Name", sbi_description="A made-up special award.", sbi_places=1, sbi_rank=1,
              sbi_display_places=1)
        f.add("special_best_data", sid=1, bid=entries()[2][1], eid=3, sbd_place=1, sbd_comments="Made-up comment")
    f.save()


def pdf(text):
    """A small one-page PDF."""
    body = f"BT /F1 18 Tf 60 760 Td ({text}) Tj ET".encode()
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
             b"<</Length %d>>stream\n%s\nendstream" % (len(body), body), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = b"%PDF-1.4\n", []
    for n, p in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, p)
    table = b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out)


def create(name, stage="open", release=None):
    """A new competition on the chosen BCOE&M version, filled with made-up data for one stage."""
    if stage not in STAGES:
        raise ValueError("Choose a stage: " + ", ".join(STAGES))
    release = release or m.releases(official=True)[-1]
    with tarfile.open(m.Release(release).folder / "upstream.tar.gz") as t:
        found = sorted((x for x in t if re.search(r"/sql/bcoem_baseline_[^/]*\.sql$", x.name)), key=lambda x: x.name)
        if not found:
            raise RuntimeError(f"BCOE&M {release} has no sample database to start from.")
        sample = t.extractfile(found[-1]).read()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        (work / "sample.sql").write_bytes(sample)
        (work / "user_docs").mkdir()
        if stage == "finished":
            for eid, *_, title, place in entries():
                (work / "user_docs" / f"{eid:06}.pdf").write_bytes(pdf(f"Made-up scoresheet. Entry {eid}, {title}. Score {SCORES[place]}"))
        site = m.import_site(name, work / "sample.sql", uploads=work, release=release)
    m.say(f"Adding made-up people and entries. Stage: {stage}.")
    fill(site, stage)
    site.verify()
    m.say(f"{name} is ready at {site.url}. The sign-in details are under Test logins in Help.")
    return site


# ------------------------------------------------------------ page checks

BAD = re.compile(r"(?:Fatal error|Parse error|Uncaught \w*(?:Error|Exception)|You have an error in your SQL syntax|Unknown column)[^<\n]{0,160}")
# Links that change something, sign out, or leave the site.
SKIP = re.compile(r"process\.inc|logout|action=(delete|purge|remove|unassign|archive|send|update|clear|reset)|update\.php|setup\.php|ajax/|awards\.php", re.I)
LIMIT = 400  # pages for each person, so a check cannot run on forever


class Visitor:
    def __init__(self, site):
        self.home = site.local
        self.op = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                              urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def get(self, url, data=None):
        req = urllib.request.Request(url, urllib.parse.urlencode(data).encode() if data else None, {"Referer": self.home})
        try:
            with self.op.open(req, timeout=60) as r:
                return r.status, r.read().decode("utf-8", "replace"), r.headers.get_content_type()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace"), "text/html"
        except (OSError, ValueError) as e:
            return 0, str(e), ""

    def sign_in(self, name):
        self.get(self.home)
        self.get(self.home + "includes/process.inc.php?section=login&action=login",
                 dict(loginUsername=email(name), loginPassword=PASSWORD))
        return "logout" in self.get(self.home + "index.php?section=list")[1].lower()


def kind_of(url):
    """Pages that differ only by which entry, person or table they show count as one page."""
    parts = urllib.parse.urlsplit(url)
    query = {k: ("#" if v.isdigit() or len(v) > 30 else v) for k, v in urllib.parse.parse_qsl(parts.query)
             if k not in ("msg", "randomfilename", "sort", "dir")}
    return parts.path, tuple(sorted(query.items()))


def check_pages(site):
    """Open every page that an administrator, an entrant, a judge and a visitor can reach. Returns a report."""
    if not m.is_test(site):
        raise ValueError(f"{site.name} is not a test competition, so there are no sign-in details to check it with.")
    if not site.running():
        site.start()
    began, problems, counts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), [], []
    for who in (None, "entrant1", "judge1", "admin"):
        v, title = Visitor(site), who or "Visitor"
        if who and not v.sign_in(who):
            problems.append(f"{title}: could not sign in")
            continue
        waiting, seen, opened = [site.local, site.local + "index.php?section=list"], set(), 0
        if who == "admin":
            waiting.append(site.local + "index.php?section=admin")
        while waiting and opened < LIMIT:
            url = waiting.pop(0)
            if kind_of(url) in seen:
                continue
            seen.add(kind_of(url))
            code, page, content = v.get(url)
            opened += 1
            short = url.replace(site.local, "/")
            found = BAD.search(page) if content == "text/html" else None
            if code == 0 or code >= 500:
                problems.append(f"{title}: {short} failed ({code or page[:80]})")
            elif found:
                problems.append(f"{title}: {short} shows: {html.unescape(found[0]).strip()[:160]}")
            if content != "text/html":
                continue
            for link in re.findall(r'href="([^"#]+)"', page):
                link = urllib.parse.urljoin(url, html.unescape(link)).split("#")[0]
                if link.startswith(site.local) and not SKIP.search(link) and re.search(r"(\.php|/)(\?|$)", link) and kind_of(link) not in seen:
                    waiting.append(link)
        counts.append(f"{title}: {opened} pages")
        m.say(f"Checked {opened} pages as {title}.")
    logs = m.dock("logs", "--since", began, f"{site.project}-web-1", stdout=m.subprocess.PIPE, stderr=m.subprocess.STDOUT).stdout.decode(errors="replace")
    fatal = {re.sub(r"\s+", " ", x.split(chr(92) + "nStack trace")[0])[:250] for x in re.findall(r"PHP (?:Fatal|Parse) error:[^\n]*", logs)}
    problems += [f"Server log: {x}" for x in sorted(fatal)]
    report = f"# {'No errors found' if not problems else f'{len(problems)} problem(s) found'}\n{site.name} on BCOE&M {site.release}.\n\n"
    report += "\n".join("- " + c for c in counts)
    if problems:
        report += "\n\n# Problems\n" + "\n".join("- " + p for p in problems[:40])
    report += ("\n\n# What this covers\nIt opens pages and looks for crashes and database errors. It does not fill in forms or judge "
               "whether a page looks right, so still try the things that matter to you by hand.")
    (m.BASE / "page-check.txt").write_text(report.replace("# ", "") + "\n", encoding="utf-8")
    m.say(report.split("\n\n# What")[0].replace("# ", ""))
    return report


def logins_page():
    """Help text."""
    rows = "\n".join(f"- {email(p[1])}  ({p[5].lower()}, {p[2]} {p[3]})" for p in PEOPLE if not re.search(r"\d", p[1]))
    return f"""These work in every competition made with New competition, Test competition.

Every account has the same password:

$ {PASSWORD}

# Accounts
{rows}
- entrant1@{m.TEST_DOMAIN} to entrant12@{m.TEST_DOMAIN}  (entrants)
- judge1@{m.TEST_DOMAIN} to judge8@{m.TEST_DOMAIN}  (judges; judge1 has entries as well)
- steward1@{m.TEST_DOMAIN}, steward2@{m.TEST_DOMAIN}  (stewards)
- staff1@{m.TEST_DOMAIN}  (staff)

$ {email('admin')}

$ {email('entrant1')}

$ {email('judge1')}

# Stages
""" + "\n".join("- " + s for s in STAGES.values()) + """

# Test a new BCOE&M version
- Click Add version and choose the download or your own folder.
- To start clean, click New competition, choose Test competition, and pick the version.
- To test the upgrade itself, make a test competition on the old version, then click Update and Try on a copy first.
- Either way, the manager then opens every page it can reach as an administrator, entrant, judge and visitor, and reports any errors.

# Keep it on this computer
The password is published in this kit, so a test competition cannot be put online. Email and payments are off, and the addresses are not real."""
