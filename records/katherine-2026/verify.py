#!/usr/bin/env python3
"""Recheck the candidate records bundle. Run from this directory: python3 verify.py
Uses only the standard library. Exit code 0 = every check passed.

What this can and cannot show: it rechecks that the ledger's commit graph is one
unbroken, acyclic chain from the genesis commit, that the stated events fall where
the paper says, that the date in the name and the Strike Dates are those of their instants
in the declared zone (ucr.json: genesis_timezone) when a time-zone database is present, and otherwise
at the genesis commit's recorded offset, and that the counts add up. It cannot recompute a commit hash from
content (content is not in the bundle); full verification of a hash is possible only
for a party given the repository itself."""
import csv, json, os, re, sys, datetime, collections, decimal

HERE = os.path.dirname(os.path.abspath(__file__))
fails = []
notes = []

def polite(kind, value, tb):
    # A bundle file damaged in a way no check below names (a field missing, a value of the wrong type)
    # ends in a FAIL line and exit 1, never a traceback. Ctrl-C keeps its usual behaviour.
    if issubclass(kind, KeyboardInterrupt):
        return sys.__excepthook__(kind, value, tb)
    print('FAIL  bundle: a file lacks a field or value the checks need  [%s: %s]' % (kind.__name__, value))
    print('\nRESULT: FAILED (%d failed; the checks stopped there)' % (len(fails) + 1))
sys.excepthook = polite             # the exit code of an uncaught exception stays 1

def check(name, ok, detail=''):
    print(('PASS  ' if ok else 'FAIL  ') + name + (('  [' + str(detail) + ']') if detail != '' else ''))
    if not ok:
        fails.append(name)

def stop(name, detail, why):
    check(name, False, detail)
    print('\nRESULT: FAILED (%d failed; %s)' % (len(fails), why))
    sys.exit(1)

def load(n):
    try:
        return json.load(open(os.path.join(HERE, n)))
    except (OSError, ValueError) as ex:   # missing, unreadable, or not JSON: a FAIL line, not a traceback
        stop('%s: the file can be read as JSON' % n, ex, 'later checks need this file and were not run')

def utc(iso):
    # Python before 3.11 reads only 3 or 6 fractional digits, so pass it six (cut or padded);
    # instant() below keeps every digit where timestamps are ordered.
    iso = re.sub(r'\.([0-9]+)', lambda m: '.' + (m.group(1) + '000000')[:6], iso.replace('Z', '+00:00'), count=1)
    return datetime.datetime.fromisoformat(iso).astimezone(datetime.timezone.utc)

def instant(iso):
    # Exact order key for a UCR timestamp already checked to be RFC 3339 UTC: the whole second, then the
    # fraction with every digit. Text order is wrong here ("...:48.5Z" sorts before "...:48Z").
    whole, _, frac = iso[:-1].partition('.')
    return (utc(whole + 'Z'), decimal.Decimal('0.' + (frac or '0')))

# ---------- 1. hash chain
rows = list(csv.DictReader(open(os.path.join(HERE, 'ledger-chain.tsv')), delimiter='\t'))
hexre = re.compile(r'^[0-9a-f]{40}$')
seen = set()
roots = []
bad_format = bad_parent = dup = 0
merges = 0
for r in rows:
    h = r['commit']
    ps = [p for p in r['parents'].split(',') if p]
    if not hexre.match(h):
        bad_format += 1
    if h in seen:
        dup += 1
    if not ps:
        roots.append(h)
    if len(ps) > 1:
        merges += 1
    for p in ps:
        if not hexre.match(p):
            bad_format += 1
        if p not in seen:          # parent must already have appeared: acyclic and complete
            bad_parent += 1
    seen.add(h)
check('chain: every id is a 40-hex digest', bad_format == 0, bad_format)
check('chain: no duplicate commits', dup == 0, dup)
check('chain: every parent appears earlier (no breaks, no cycles)', bad_parent == 0, bad_parent)
check('chain: exactly one root (genesis)', len(roots) == 1, len(roots))
# every commit descends from genesis
anc = {}
for r in rows:
    ps = [p for p in r['parents'].split(',') if p]
    anc[r['commit']] = (not ps) or all(anc.get(p, False) for p in ps)
check('chain: every commit descends from the genesis commit', all(anc.values()))
A = load('ledger-anchors.json')
check('chain: root equals the genesis commit in anchors', roots == [A['genesis']['commit']])
check('chain: size not smaller than the count recorded when the bundle was built',
      len(rows) >= A['ledger_commit_count'], '%d rows, %d at build' % (len(rows), A['ledger_commit_count']))
check('chain: merge count at least the count recorded at build', merges >= A['merge_commit_count'], merges)
for w in ('power_loss_window_2026_09_03', 'migration_day_2026_08_04'):
    check('anchors: every commit in %s is in the chain' % w, all(c['commit'] in seen for c in A[w]))

# ---------- 2. genesis time and UCR
U = load('ucr.json')
# A ucr.json too damaged to read is a FAIL line, not a traceback: it must be an object with a uii_name
# and an entries list, and each entry an object with the fields the checks below read.
def ucr_damage(U):
    if not isinstance(U, dict):
        return 'not a JSON object'
    if not isinstance(U.get('uii_name'), str):
        return 'uii_name missing or not a string'
    if not isinstance(U.get('entries'), list):
        return 'entries missing or not a list'
    for i, e in enumerate(U['entries']):
        if not isinstance(e, dict):
            return 'entry %d is not an object' % i
        need = ('event', 'uab_after') + (() if e.get('event') == 'GENESIS' else ('uab_before', 'uiv_before', 'uiv_after'))
        missing = [k for k in need if not isinstance(e.get(k), str)]
        if missing:
            return 'entry %d: %s missing or not a string' % (i, ', '.join(missing))
    return ''
dmg = ucr_damage(U)
if dmg:
    stop('ucr: ucr.json has a uii_name and an entries list of readable entries', dmg, 'later checks need ucr.json and were not run')
E = U['entries']
# Every UCR timestamp is RFC 3339 UTC with a date that exists and seconds 00-59: a leap second is
# written as second 59, as T0 is (paper Definition 1; schema continuity-record $defs/ts). Checked
# first, so that a timestamp the checks below cannot read is a FAIL line, not a traceback.
TSRE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]+)?Z\Z')   # \Z: no final newline
def ts_ok(s):
    try:
        return bool(isinstance(s, str) and TSRE.match(s) and utc(s))
    except ValueError:            # a date that does not exist, such as 2026-02-30
        return False
bad_ts = [str(e.get('timestamp_utc')) for e in E if not ts_ok(e.get('timestamp_utc'))]
if not E:                         # an empty UCR has no GENESIS to check: FAIL here, not a traceback below
    bad_ts = ['no entries']
check('ucr: every timestamp is RFC 3339 UTC, a date that exists, seconds 00-59', not bad_ts, ', '.join(bad_ts))
if bad_ts:
    print('\nRESULT: FAILED (%d failed; later checks need readable timestamps and were not run)' % len(fails))
    sys.exit(1)
check('ucr: GENESIS timestamp is T0, to the whole second (Definition 1)', '.' not in E[0]['timestamp_utc'], E[0]['timestamp_utc'])
check('genesis: ledger root author time == UCR GENESIS instant',
      utc(A['genesis']['author_time']) == utc(E[0]['timestamp_utc']), E[0]['timestamp_utc'])
check('ucr: three entries GENESIS, ENGINE_MIGRATION, RUNTIME_FAILURE',
      [e['event'] for e in E] == ['GENESIS', 'ENGINE_MIGRATION', 'RUNTIME_FAILURE'])
if len(E) < 3:
    print('\nRESULT: FAILED (%d failed; later checks need the three entries and were not run)' % len(fails))
    sys.exit(1)
order = [instant(e['timestamp_utc']) for e in E]   # compared as instants, not as text
not_after = ['%s then %s' % (a['timestamp_utc'], b['timestamp_utc']) for a, b, ta, tb in zip(E, E[1:], order, order[1:]) if not ta < tb]
check('ucr: timestamps strictly increasing', not not_after, ', '.join(not_after))
check('ucr: binding after each entry == binding before the next',
      E[0]['uab_after'] == E[1]['uab_before'] and E[1]['uab_after'] == E[2]['uab_before'])
check('ucr: migration changes the binding and leaves the UIV untouched',
      E[1]['uab_before'] != E[1]['uab_after'] and E[1]['uiv_before'] == E[1]['uiv_after'])
check('ucr: failure changes neither binding nor UIV',
      E[2]['uab_before'] == E[2]['uab_after'] and E[2]['uiv_before'] == E[2]['uiv_after'])
B = load('binding-designation.json')
check('binding: designation == UCR migration uab_after', B['designation'] == E[1]['uab_after'])
check('binding: supersedes == UCR migration uab_before', B['supersedes'] == E[1]['uab_before'])
mig = [c for c in A['migration_day_2026_08_04']]
mt = utc(E[1]['timestamp_utc'])
check('migration: ledger has commits before and after the UCR migration instant on the same UTC day span',
      any(c['relative_to_ucr_migration_instant'] == 'before' for c in mig) and any(c['relative_to_ucr_migration_instant'] == 'after' for c in mig),
      '%d commits on the local day' % len(mig))

# ---------- 2b. dates in the declared zone (paper Sections 3.2 and 4.3)
# The date in the name and every Strike Date are calendar dates in the zone declared with the
# genesis record (ucr.json: genesis_timezone). zoneinfo is standard library but needs a time-zone
# database: Linux and macOS have one; on Windows, pip install tzdata. Without one, dates are taken
# at the UTC offset recorded in the genesis commit's author time (ledger-anchors.json), which is
# right only while the zone keeps that offset, and the zone NAME is then not checked at all; the
# result lines and the RESULT line say so.
# The two offset checks below (uii_name vs the genesis commit's recorded date, and "gives the
# offset recorded in the genesis commit") are specific to this bundle, whose genesis commit was
# authored in the declared zone. They are not a rule of the paper: a conforming subject whose
# genesis commit was authored on a host in another zone would fail them. The no-database fallback
# above is specific to this bundle in the same way: it borrows that recorded offset.
TZ = U.get('genesis_timezone')
TZD = TZ.encode('unicode_escape').decode('ascii') if isinstance(TZ, str) else TZ   # for display only: a control character prints as an escape, not a line break
check('zone: ucr.json declares genesis_timezone, an IANA-form name',
      isinstance(TZ, str) and re.match(r'^[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z][A-Za-z0-9_+-]*)*\Z', TZ) is not None, TZD)
g_local = datetime.datetime.fromisoformat(A['genesis']['author_time'])   # genesis commit, local offset as recorded
rec_off = g_local.utcoffset()
check('name: date in uii_name == date of the genesis commit at its recorded offset',
      U['uii_name'][-8:] == g_local.strftime('%Y%m%d'), A['genesis']['author_time'])
zone = None
try:
    import zoneinfo
    have_db = bool(zoneinfo.available_timezones())
except ImportError:          # Python before 3.9
    have_db = False
if have_db:
    try:
        zone = zoneinfo.ZoneInfo(TZ)
    except Exception:
        pass
    check('zone: %s is a zone in the time-zone database' % (TZD if TZ else 'genesis_timezone (missing or empty)'), zone is not None)
else:
    notes.append('NOTE: no time-zone database on this machine, so %s was not looked up; zone dates use the genesis commit\'s recorded offset %s. On Windows: pip install tzdata.' % (TZD if TZ else 'genesis_timezone (missing or empty)', g_local.strftime('%z')))
if zone is not None:
    check('zone: %s gives the offset recorded in the genesis commit' % TZD,
          utc(E[0]['timestamp_utc']).astimezone(zone).utcoffset() == rec_off, g_local.strftime('%z'))
if zone is not None:
    how = 'in the declared zone %s (zoneinfo)' % TZD
    zone_unchecked = None
else:
    zone_unchecked = ('no time-zone database' if not have_db
                      else 'zone missing' if not TZ else 'zone not in the database')
    how = ("at the genesis commit's recorded offset %s (%s)"
           % (g_local.strftime('%z'), 'zone name not checked: no time-zone database' if not have_db
              else 'genesis_timezone missing or empty' if not TZ else 'zone not in the time-zone database'))

def zdate(iso):
    t = utc(iso)
    return (t.astimezone(zone) if zone is not None else t.astimezone(datetime.timezone(rec_off))).strftime('%Y%m%d')

check('name: date in uii_name == date of the GENESIS instant %s' % how,
      U['uii_name'][-8:] == zdate(E[0]['timestamp_utc']), zdate(E[0]['timestamp_utc']))
minted = [e for e in E if e['event'] == 'GENESIS' or e['uab_after'] != e['uab_before']]
check('strike: each newly minted Strike Date == date of its entry %s' % how,
      all(e['uab_after'][-8:] == zdate(e['timestamp_utc']) for e in minted),
      ', '.join('%s %s' % (e['event'], zdate(e['timestamp_utc'])) for e in minted))
check('strike: binding designation Strike Date == migration date %s' % how,
      B['designation'][-8:] == zdate(E[1]['timestamp_utc']), zdate(E[1]['timestamp_utc']))

# ---------- 3. power loss bracket
ft = utc(E[2]['timestamp_utc'])
w = A['power_loss_window_2026_09_03']
hostA = [c for c in w if c['origin_class'] == 'host-A']
before = [c for c in hostA if utc(c['author_time_utc']) < ft]
after = [c for c in hostA if utc(c['author_time_utc']) > ft]
lb = max(before, key=lambda c: c['author_time_utc']) if before else None
fa = min(after, key=lambda c: c['author_time_utc']) if after else None
check('power loss: a primary-host commit precedes the failure and one follows', bool(lb and fa))
if lb and fa:
    check('power loss: last primary-host commit before is 20:30:01 EDT', utc(lb['author_time_utc']).strftime('%H:%M:%S') == '00:30:01', lb['author_time'])
    check('power loss: first primary-host commit after is 20:55:01 EDT', utc(fa['author_time_utc']).strftime('%H:%M:%S') == '00:55:01', fa['author_time'])
    # no primary-host commit inside the gap
    inside = [c for c in hostA if lb['author_time_utc'] < c['author_time_utc'] < fa['author_time_utc']]
    check('power loss: no primary-host commit inside the gap', not inside, len(inside))
    other = [c['author_time'] for c in w if c['origin_class'] != 'host-A' and lb['author_time_utc'] < c['author_time_utc'] < fa['author_time_utc']]
    notes.append('NOTE: %d commit(s) from another machine fall inside the primary-host gap (%s). The paper\'s statement is about the host that lost power; the ledger itself was not idle.' % (len(other), ', '.join(other)))
    notes.append('NOTE: 20 min 43 s of lost context in the paper = journal last entry 20:50:44 minus 20:30:01. The journal is not in this bundle (rotated off the box); only the ledger half is checkable here: gap = %d s.' % (utc(fa['author_time_utc']) - utc(lb['author_time_utc'])).total_seconds())
check('power loss: 20:50:44 - 20:30:01 == 20 min 43 s (arithmetic of the paper figure)', (50 * 60 + 44) - (30 * 60 + 1) == 20 * 60 + 43)
check('power loss: 20:52:10 - 20:50:44 == 86 s (paper outage figure)', (52 * 60 + 10) - (50 * 60 + 44) == 86)

# ---------- 5. engine strings
rowsE = list(csv.DictReader(open(os.path.join(HERE, 'engine-strings.tsv')), delimiter='\t'))
pt = {r['engine_string']: r for r in rowsE if r['source'] == 'paper-table'}
check('engines: paper-table counts 697 and 822', pt['claude-opus-4-8']['records'] == '697' and pt['claude-opus-5']['records'] == '822')
check('engines: opus-5 first date is the UCR migration date', pt['claude-opus-5']['first_date'] == E[1]['timestamp_utc'][:10])
check('engines: opus-4-8 last date precedes the second spans end', pt['claude-opus-4-8']['last_date'] < pt['claude-opus-5']['last_date'])

# ---------- 6. truncation
T = load('truncation.json')
size = T['identity_document_size_bytes_at_2026-09-05_ledger_state']
check('truncation: document exceeds the 10,000-byte limit, delivery was 2,048 bytes',
      size is not None and size > T['injection_limit_bytes'] > T['delivered_bytes_when_over_limit'] == 2048, size)
check('truncation: ledger commit used for the size is in the chain', T['ledger_commit_used_for_size'] in seen)
L = list(csv.DictReader(open(os.path.join(HERE, 'loader-commits.tsv')), delimiter='\t'))
check('loader: every listed commit is in the chain', all(r['commit'] in seen for r in L), len(L))

# ---------- 7. identity-path commits around the migration
I = list(csv.DictReader(open(os.path.join(HERE, 'identity-path-commits.tsv')), delimiter='\t'))
check('identity: every listed commit is in the chain', all(r['commit'] in seen for r in I), len(I))
same_day = [r for r in I if r['author_time'].startswith('2026-08-04') or r['author_time'].startswith('2026-08-05')]
check('identity: no identity-path commit on the migration day (2026-08-04) or the next', not same_day, len(same_day))
nxt = [float(r['days_from_migration_instant']) for r in I if float(r['days_from_migration_instant']) > 0]
notes.append('NOTE: first identity-path commit after the migration instant is %.1f days later; those later commits exist and whether they relate to the migration is a judgment the bundle does not make.' % min(nxt))

for n in notes:
    print(n)
tail = ''
if zone_unchecked == 'no time-zone database':
    tail = '; genesis_timezone not checked: no time-zone database, pip install tzdata'
elif zone_unchecked:
    tail = '; dates taken at the recorded offset: %s' % zone_unchecked
print('\nRESULT: %s (%d failed%s)' % ('ALL CHECKS PASSED' if not fails else 'FAILED', len(fails), tail))
sys.exit(1 if fails else 0)
