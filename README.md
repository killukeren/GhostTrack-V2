# GhostTrack v3

A full rewrite of [HunxByts/GhostTrack](https://github.com/HunxByts/GhostTrack).
Original credit: **Hunx04**.

This version is built around one rule: **precision over features.** If the tool
cannot prove something, it says so instead of guessing.

```
▄██████████████▄
████████████████████
██████████████████████
█████  ████████  █████
█████  ████████  █████
█████  ████████  █████
██████████████████████
██████ ████████ ██████
██████████████████████
██████████████████████
██████████████████████
▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓
▓▓▓▓  ▓▓▓▓  ▓▓▓▓  ▓▓▓▓
```

---

## Quick start

```bash
# 1. install
pip install -r requirements.txt

# 2. run it
python ghosttrack.py                    # interactive menu
python ghosttrack.py phone +6281234567890
python ghosttrack.py user torvalds -f json
```

Three ways to drive it, same engine:

| Mode | Command | Use it for |
|---|---|---|
| Interactive | `python ghosttrack.py` | exploring, one-off lookups |
| Direct | `python ghosttrack.py <module> <target>` | scripting, copy-paste |
| Piped | `... -f json` / `-f csv -o out.csv` | feeding other tools |

Every result is a table by default and machine-readable on request. Statuses are
always honest: `found`, `not_found`, `unknown`, `error`, `skipped`.

---

## Why it was rewritten

The previous version decided "the username exists" from `HTTP 200`. Almost every
large platform answers `200` for a user that does not exist. The result: any
random username was reported as "found on 20 sites". The tool was never
detecting accounts, only that the servers were up.

It also truncated IP coordinates with `int()` (losing up to ~111 km of
precision), had no timeouts, and crashed with `KeyError` when an API returned
an error.

| Problem | v2 | v3 |
|---|---|---|
| Username detection | `200 == exists` | per-site rules (`status_code`, `message`, `response_url`, `title`, `api`, `combine`) |
| Coordinate precision | `int(lat)` | `float`, never truncated |
| Timeout | none | 12s default, configurable |
| Retry | none | exponential backoff on 429/5xx |
| User-Agent | python default | rotated browser pool |
| Speed | serial | thread pool (24 workers default) |
| Login-only sites | guessed | `requires_auth` + `--cookies`, or `disabled` |
| Large bodies | truncated silently | truncated **and flagged**; rules refuse to conclude |
| Output | stdout only | table, JSON, JSONL, CSV |
| Architecture | recursive `main()` | plain loop |
| Rule verification | none | `ghosttrack selftest` |

---

## Install

```bash
pip install -r requirements.txt

# optional, for DNS records beyond A/AAAA
pip install dnspython
```

Or as a package:

```bash
pip install -e .
```

Requires Python 3.9+.

### Windows: `python` and `python3` may be different installs

On Windows, `python3` often points at the Microsoft Store build while `python`
points somewhere else. Packages installed into one are invisible to the other.

If you get `ModuleNotFoundError`, install into the interpreter you actually run:

```powershell
python  -c "import sys; print(sys.executable)"
python  -m pip install -r requirements.txt

# or, if you really want python3:
python3 -m pip install -r requirements.txt
```

GhostTrack now prints the exact interpreter path and the matching `pip install`
command instead of a raw traceback.

---

## Usage

Interactive menu (the old way still works):

```bash
python GhostTR.py
```

Directly from the command line:

```bash
python ghosttrack.py ip 8.8.8.8
python ghosttrack.py ip 2606:4700:4700::1111
python ghosttrack.py phone "+6281234567890"
python ghosttrack.py phone --batch numbers.txt --region ID
python ghosttrack.py user torvalds
python ghosttrack.py email someone@example.com
python ghosttrack.py domain example.com --cert
python ghosttrack.py nik 3201011501900001
python ghosttrack.py nik --batch nik-list.txt
python ghosttrack.py bssid aa:bb:cc:dd:ee:ff --key YOUR_GOOGLE_KEY
python ghosttrack.py google someone@gmail.com --cookies cookies.txt --key API_KEY
python ghosttrack.py breach example.com
python ghosttrack.py pwned
python ghosttrack.py telegram telegram
python ghosttrack.py whatsapp +6281234567890
```

Output format anywhere on the line:

```bash
python ghosttrack.py user torvalds -f json
python ghosttrack.py user torvalds -f csv -o result.csv
python ghosttrack.py user torvalds -f jsonl
```

Filter sites:

```bash
python ghosttrack.py user torvalds --only dev,security
python ghosttrack.py user torvalds --exclude social
python ghosttrack.py user torvalds --imported     # add the 4.3k imported rules
```

Network control:

```bash
python ghosttrack.py ip 1.1.1.1 --timeout 5 --no-cache
python ghosttrack.py user torvalds --concurrency 8
python ghosttrack.py ip 1.1.1.1 --proxy http://127.0.0.1:8080
```

Loading animation:

```bash
python ghosttrack.py user torvalds            # on automatically in a terminal
python ghosttrack.py user torvalds --no-anim  # turn it off
python ghosttrack.py user torvalds --anim     # force it on (e.g. when piping)
```

A small ghost head rides a rail, bobbing as it goes, eating the pellets ahead
of it. Eaten pellets turn into rail, so the track closes up behind the head:

```
  (o o)
  ═·═·═·═·═·═·═·═·═·═·═·═·═·═·   0/20    0.1s
                (o_o)
  ═══════════════·═·═·═·═·═·═·  10/20    0.2s
                              (o_o)
  ════════════════════════════   20/20    1.0s
```

- the head bobs one row up and down every frame, and settles when done
- the mouth closes on the last frame; it has finished eating
- the rail keeps its full width, so the line never jumps around
- batches under 14 items get a shorter rail, so three items still animate

The animation always writes to stderr, so `-f json`, `-f csv`, and `-o file`
are never polluted. It disables itself when output is piped or running in CI.

All options may be placed before or after the subcommand.

---

## Menu map: what each option does and where the data comes from

The interactive menu (and every direct subcommand) is a thin shell over one
module. Nothing is scraped from an undocumented private endpoint except the two
GHunt techniques, which are marked as such.

| # | Menu | Module | Data source |
|---|---|---|---|
| 1 | IP lookup | `ip.py` | [ipwho.is](https://ipwho.is), [ip-api.com](https://ip-api.com/docs/api:json), [ipinfo.io](https://ipinfo.io/developers), reverse DNS |
| 2 | My public IP | `ip.py` | [api64.ipify.org](https://www.ipify.org), [ifconfig.me](https://ifconfig.me) |
| 3 | Phone number | `phone.py` | [libphonenumber](https://github.com/google/libphonenumber) (offline) + local `+62` operator table |
| 4 | Username | `username.py` | `data/sites.yaml` curated rules, optional [Maigret](https://github.com/soxoj/maigret) import |
| 5 | Email | `email.py` | DNS MX records, local disposable-domain list, [Gravatar](https://docs.gravatar.com) hash probe |
| 6 | Domain | `domain.py` | [rdap.org](https://rdap.org), DNS records, [crt.sh](https://crt.sh) certificate transparency |
| 7 | Rule selftest | `username.py` | replays each site rule against its two stored fixtures |
| 8 | NIK parser | `nik.py` | offline only — `data/regions.yaml` from [wilayah-indonesia](https://github.com/yusufsyaifudin/wilayah-indonesia) |
| 9 | BSSID lookup | `bssid.py` | [Google Geolocation API](https://developers.google.com/maps/documentation/geolocation/overview), GHunt request shape |
| 10 | Google account | `google.py` | `people-pa.clients6.google.com/v2/people/lookup`, GHunt signing |
| 11 | Breach check | `breach.py` | [HudsonRock Cavalier](https://cavalier.hudsonrock.com/docs) (free) + [HIBP](https://haveibeenpwned.com/API/v3) (paid key) |
| 12 | Pwned password | `pwned.py` | [Pwned Passwords](https://haveibeenpwned.com/API/v3#PwnedPasswords) k-anonymity range API |
| 13 | Telegram | `telegram.py` | `t.me/<username>` public page, server rendered |
| 14 | WhatsApp | `whatsapp.py` | `chat.whatsapp.com` invite page, `wa.me` chat link |

Notes that matter:

- **7 and 4 share the same engine.** `selftest` is not a separate feature, it is
  the proof that the rules in `data/sites.yaml` still hold.
- **9 and 10 need credentials you supply.** A Google API key bound to an origin,
  and a `SAPISID` cookie. Both are documented below; without them the module
  answers `skipped`, never a guess.
- **11 is the only place with a paid tier.** HudsonRock runs keyless; HIBP does
  not, so email breach history is reported as `skipped` until you add a key.
- **14 phone numbers are not resolvable.** Only invite links expose anything
  public. `wa.me` answers for every number, so registration cannot be verified
  without a session — the module states that instead of guessing.

---

## How username rules work

Each site in `data/sites.yaml` signals "no such user" in its own way:

```yaml
- name: GitHub
  url: https://github.com/{}
  check: { type: status_code, found_codes: [200] }

- name: Tumblr
  url: https://{}.tumblr.com/
  api_url: https://{u}.tumblr.com/api/read/json
  check: { type: status_code, found_codes: [200] }

- name: Telegram
  url: https://t.me/{u}
  check:
    type: title
    not_found_msgs: ["telegram: contact @"]
```

Six rule types:

| Type | When to use it | Signal |
|---|---|---|
| `status_code` | the site honestly returns 404 | HTTP code |
| `message` | returns 200 but the body says "not found" | body text |
| `response_url` | redirects to `/login` or `/error` | final URL |
| `title` | page is JS-rendered but `<title>`/`og:title` is still server-side | page title |
| `api` | a public JSON endpoint exists | JSON field |
| `combine` | two signals must agree | all of the above |

Result statuses: `found`, `not_found`, `unknown`, `error`, `skipped`.
`unknown` is used when the evidence is thin — never forced into `found`.

### A truncated body is not evidence

Large pages are cut at 512 KB to bound memory. If a `message` rule finds no
negative marker **within the truncated body**, the result is `unknown`, not
`found`. Concluding "the marker is absent" from half a page is a subtle source
of false positives.

### Sites that require a login
Sites such as Instagram, LinkedIn, Facebook, X, Threads, Snapchat, Quora, and
Shopee only reveal anything after login. They are marked `requires_auth: true`:

- no cookie → `skipped`, reason "requires a login session (use --cookies)"
- with cookie → the rule runs and can be verified by `selftest`

```bash
# export cookies from your browser in Netscape format, then:
python ghosttrack.py user schacii_id --cookies cookies.txt

# or through the environment
GHOSTTRACK_COOKIES=cookies.txt python GhostTR.py
```

Cookies are read from a local file only. Nothing is sent anywhere except the
site you are already querying.

### Imported database (opt-in)

`data/sites_maigret.yaml` holds 4,318 extra site rules imported from
[Maigret](https://github.com/soxoj/maigret) (MIT). The schema is the same, so no
code is duplicated, and every entry carries its fixtures.

They are **off by default**, because third-party rules go stale and this tool
promises precision:

```bash
python ghosttrack.py user torvalds --imported --top 500
python ghosttrack.py selftest --imported --top 100
```

Measured on the 80 highest-traffic imported rules: **58.5% still valid**.
A finding from an imported rule is therefore reported with `tentative`
confidence, and errors from dead sites show up as `error`, never as `found`.

Curated rules always win on a name clash. Refresh with:

```bash
python tools/import_maigret.py
```

---

## Phone numbers: global

Parsing runs on `libphonenumber`, not on a home-grown prefix table, so it covers
~250 regions. The same command works for any country:

```bash
python ghosttrack.py phone +14155552671       # US
python ghosttrack.py phone +447911123456      # UK / GG
python ghosttrack.py phone +819012345678      # JP
python ghosttrack.py phone +6281234567890     # ID
```

Only numbers **without** a country code need a hint:

```bash
python ghosttrack.py phone 4155552671 --region US
python ghosttrack.py phone 081234567890         # --region ID is the default guess
```

When no `+` is present the tool tries a small list and keeps the candidate that
is *valid*, not merely the first one that parses. The assumption is then shown
in the result:

```
│ assumed region │ ID │ no country code in the number; pass --region to override │
```

What is reliable everywhere: validity, number type, region, time zones, and the
E.164 / international / RFC3966 formats.

What is **not** uniform: carrier names. libphonenumber ships carrier metadata
for some regions only (US numbers usually come back empty). Indonesia gets an
extra local operator table, which is why `+62` numbers resolve to Telkomsel,
Indosat, XL, Axis, Tri or Smartfren.

### Risk signals

The number type itself says something about how a line was obtained:

```
│ Risk │ yes │ virtual line: obtainable without a physical SIM, often used for throwaway registrations │
```

Flagged types: `voip`, `premium-rate`, `shared-cost`, and an unmapped prefix.

When nothing is flagged the report says so, with its limit attached:
`no elevated signals — type-based only, a normal mobile line can still be spammy`.
There is no reputation database in the loop, and the tool does not pretend a
clean type means a clean number.

### OTP flooding is not part of this tool

A number of public "OSINT" scripts work by replaying dozens of companies' OTP
endpoints against a phone number. That is an OTP bomber, not reconnaissance: the
victim's phone gets flooded, and every abused service pays for the SMS. Those
endpoints are also mostly dead, captcha-gated, or rate-limited since 2022.

GhostTrack does not ship that. If you are on the receiving end, the useful steps
are: switch 2FA to an authenticator app, keep the number off public posts, and
report the sender to your operator — registrations are traced to the source.

If you need to test rate limiting, test **your own** endpoint, with a written
scope, a hard cap on requests, and a stop condition. That is a different job from
a flooder, and it is the only version that is safe to run.

---

## NIK parser (Indonesian national ID)

NIK is a 16-digit number with this layout:

```
PP RR SS DD MM YY NNNN
```

| Part | Meaning |
|---|---|
| `PP` | province code |
| `RR` | regency / city code (`PP` + `RR` = 4-digit region) |
| `SS` | district code (`PPRR` + `SS` = 6-digit region) |
| `DD` | day of birth, **+40 for female holders** |
| `MM` | month of birth |
| `YY` | two-digit year of birth |
| `NNNN` | serial number |

What it reports: province, regency (when mapped), district code, birth date,
day of the week, gender, age, and serial number — plus a specific reason for
every rejection.

```bash
python ghosttrack.py nik 3201011501900001
python ghosttrack.py nik "3201 0115 0190 0001"    # separators are fine
python ghosttrack.py nik --batch nik-list.txt
python ghosttrack.py bssid aa:bb:cc:dd:ee:ff --key YOUR_GOOGLE_KEY
python ghosttrack.py google someone@gmail.com --cookies cookies.txt --key API_KEY
python ghosttrack.py breach example.com -f csv -o out.csv
```

### Everything runs offline

A NIK is personal data, so parsing never touches the network. Region names come
from `data/regions.yaml`, generated once by `tools/build_regions.py` from
[wilayah-indonesia](https://github.com/yusufsyaifudin/wilayah-indonesia) (MIT):

| Section | Entries |
|---|---|
| `provinces` | 38 — complete, Kemendagri codes |
| `regencies` | 514 — every city and regency |
| `districts` | 4,571 NIK codes — 1,520 of them map to more than one district |

Two fixes applied while importing:

- **Papua province codes are remapped.** The dataset still uses the pre-2007
  numbering (`94` = Papua, `91` = Papua Barat); NIK follows Kemendagri
  (`91` = Papua, `92` = Papua Barat). Without the remap, a Jayapura NIK would be
  labelled "Papua Barat". Regencies keep their administration-at-issuance
  meaning, and provinces created by the 2022 split (93/95/96) show raw.
- **Ambiguous districts are named as a group.** NIK carries two digits for the
  district while BPS uses three, so `110102` covers three kecamatan. The parser
  prints `Simeulue Timur (+2)` and lists the candidates, instead of silently
  picking one.

A code that is not in the file is **shown raw** rather than guessed, because a
wrong place name is worse than no name.

Refresh the data with:

```bash
python tools/build_regions.py
```

### Limits, stated in the output

- A NIK carries **no checksum**. The parser checks structure and calendar
  sanity only; it cannot prove the number is registered to anyone.
- The two-digit year is resolved to the most recent candidate that is not in the
  future. A future date therefore falls back a century.
- Papua's 2022 province split means older NIKs for that area still carry codes
  `91` or `92`; the parser flags this when it sees `93`–`96`.

## BSSID geolocation (GHunt technique)

Locates a Wi-Fi access point from its MAC address. This is the one capability
taken from [GHunt](https://github.com/mxrch/GHunt) that does **not** require a
Google login.

```bash
python ghosttrack.py bssid aa:bb:cc:dd:ee:ff --key YOUR_GOOGLE_KEY
python ghosttrack.py google someone@gmail.com --cookies cookies.txt --key API_KEY
python ghosttrack.py breach example.com
GHOSTTRACK_GOOGLE_KEY=... python ghosttrack.py bssid aa:bb:cc:dd:ee:ff
```

The request sends the target MAC plus one fixed decoy MAC with
`considerIp: false`, exactly as GHunt does, so the answer comes from Google's
access point database and not from your own IP.

Output is latitude, longitude, the API's own accuracy radius in metres, and a
maps link. Without an API key the module reports `skipped` — it never guesses.

Requires a Google Geolocation API key with billing enabled.

### Google account lookup

Resolves an email address to a Google account and its Gaia ID, using the same
signed request GHunt uses:

```bash
python ghosttrack.py google someone@gmail.com --cookies cookies.txt --key API_KEY
python ghosttrack.py google someone@gmail.com --cookies cookies.txt --key API_KEY \
    --origin https://photos.google.com
```

Two credentials are needed, both supplied by you:

| What | Where it goes |
|---|---|
| `SAPISID` cookie from a signed-in Google session | `--cookies` (Netscape format) |
| Google API key bound to an origin | `--key`, plus `--origin` if not photos |

The default call asks for the full field mask, so the result also includes:

| Field | Source |
|---|---|
| Display name | `person.name[].displayName` |
| Profile photo | `person.photo[].url` (marked when it is the default avatar) |
| Cover photo | `person.coverPhoto[].imageUrl`, size token trimmed as GHunt does |
| Other emails | `person.email[]`, excluding the one you queried |
| Reachable on | `person.inAppReachability[]` → Photos, Maps, YouTube, … |
| Profile updated | `person.metadata.identityInfo.sourceIds[].lastUpdatedMicros` |

Use `--no-details` to fetch only the Gaia ID, which is faster and returns less.

The profile picture can be saved too — it goes through the binary path of the
HTTP layer, so the JPEG is written byte-for-byte:

```bash
python ghosttrack.py google someone@gmail.com --cookies cookies.txt \
    --key API_KEY --save-photo ./photos/
```

**Expect the display name to be empty.** GHunt's own parser has this line:

```python
pass # Google patched the names :/ very sad
```

Google stopped returning the name through this endpoint for most accounts. When
it is absent the field is simply not printed — nothing is guessed.

### Getting a Google session

Neither Google module can run without a signed-in cookie file. Three steps:

1. Install the **"Get cookies.txt LOCALLY"** extension (Chrome or Firefox).
2. Open `https://accounts.google.com` **while signed in**, then export cookies
   with the extension. Any `google.com` tab works; the file must contain
   `SAPISID`.
3. Check the export before using it:

```bash
python ghosttrack.py cookies cookies.txt
```

```
│ cookies        │ 3                  │
│ domains        │ google.com         │
│ google cookies │ HSID, SAPISID, SID │
│ SAPISID        │ present            │
```

Cookie **values are never printed**, only names and counts. The file is a live
credential: keep it out of git and delete it when done.

If the check says `SAPISID: absent`, the export came from a signed-out tab —
sign in first, then export again.

Inside the interactive menu, picking `10` or `9` will ask for the cookie file
and the API key when they are missing.

### Where the API key comes from

You cannot create it yourself. `people-pa.clients6.google.com` only accepts
Google's own web keys, restricted to first-party origins. A key from your own
Google Cloud project is rejected with `403` even with every API enabled.

Those keys are public identifiers embedded in Google's frontend JavaScript.
GHunt keeps a current copy in `ghunt/knowledge/keys.py`:

```python
"photos":      {"key": "AIza...", "origin": "https://photos.google.com"},
"geolocation": {"key": "AIza...", "origin": "https://geo-devrel-...web.app"},
```

They rotate and get revoked. When a lookup starts returning `403`, refresh the
value. To extract the `photos` key yourself: open `photos.google.com` while
signed in, find the scripts that call `people-pa`, and copy the `AIzaSy…`
string from the query.

Store keys in `data/keys.yaml` (copy `data/keys.example.yaml`); the file is
gitignored. Both modules pick it up automatically:

```yaml
google:
  photos:
    key: "AIza..."
    origin: "https://photos.google.com"
  geolocation:
    key: "AIza..."
    origin: "https://geo-devrel-javascript-samples.web.app"
```

Precedence: `--key` → `data/keys.yaml` → `GHOSTTRACK_GOOGLE_KEY` (BSSID only).

The request is signed as GHunt does it:

```
Authorization: SAPISIDHASH <ts>_<sha1("<ts> <SAPISID> <origin>")>
Host: people-pa.clients6.google.com
X-Goog-Api-Key: <key>
```

Without either credential the module reports `skipped` with the exact missing
piece. It never guesses whether an address has a Google account.

### What was not taken from GHunt

GHunt's `drive` module needs a full OAuth token, which is a separate login flow,
not just cookies. It is left out.

Everything else — `email`, `gaia`, `geolocate` — is covered by the `google` and
`bssid` modules above.

---

## Breach and infostealer exposure

Two providers, independent and both optional:

| Provider | Costs | Covers |
|---|---|---|
| **HudsonRock Cavalier** | free, no key | infostealer records by email or username; aggregate exposure by domain |
| **HIBP** | paid key | known data breaches for an address |

```bash
python ghosttrack.py breach adobe.com             # domain exposure
python ghosttrack.py breach someone@example.com   # account + stealer hits
python ghosttrack.py breach someuser              # username
python ghosttrack.py breach example.com --type domain
```

A domain report looks like this:

```
  BREACH  adobe.com
│ Compromised users        │ 2476973                                            │
│ Compromised employees    │ 1632                                               │
│ Last user compromise     │ 2026-12-11T20:11:35.935Z                           │
│ Stealer families         │ RedLine (21706), Raccoon (11003), Azorult (8917)…  │
│ Third-party domains      │ okta.com (462), microsoftonline.com (49)…          │
│ Password strength        │ 50000 total, 70.93% weak                           │
```

The third-party list is often the most useful part: it shows which services
appear on infected machines, which is a real recon signal.

Outcomes are always distinguishable:

| Result | Meaning |
|---|---|
| `found` | the provider returned records |
| `not_found` | the provider answered "nothing for this target" |
| `error` | transport failed, key rejected, or rate limited |
| `skipped` | HIBP without a key — HudsonRock still ran |

Add the HIBP key to `data/keys.yaml` under `breach.hibp`, or pass `--hibp-key`.

### Keyless alternative: Pwned Passwords

HIBP's per-email endpoint has no free tier, but its password corpus is free and
anonymous. Passwords are checked by hash prefix, so the service never sees the
password:

```bash
python ghosttrack.py pwned                    # hidden prompt
python ghosttrack.py pwned --hash 5BAA6...FD8  # pre-computed SHA-1
```

```
  PWNED  (hidden)
│ hash prefix      │ 5BAA6    │ only this prefix leaves the machine │
│ Password exposed │ 52373976 │ times seen in breaches              │
```

`--password` exists but the hidden prompt is safer: a value passed on the
command line ends up in your shell history.

**What this does not prove:** a zero result means the password is not in this
corpus, not that it is safe.

**What this does not prove:** a record means credentials were seen in a breach
or on an infected machine. It does not mean the password is still valid today.
The module states that in its disclaimer instead of implying more.

---

## Telegram and WhatsApp

### Telegram: public profiles, no login

`t.me` is server rendered, so a public username reveals its metadata:

```bash
python ghosttrack.py telegram telegram
```

```
│ Title    │ Telegram News                                       │
│ Audience │ 8 963 279 subscribers                               │
│ Bio      │ The official Telegram on Telegram. Much recursion… │
│ Kind     │ channel                                             │
│ Photo    │ https://cdn1.telesco.pe/file/…                      │
```

`Kind` distinguishes user or bot, group, and channel from the markers the page
itself uses. A username that does not exist is `not_found`; private accounts
and phone numbers cannot be resolved without a session, and the module does not
pretend otherwise.

### WhatsApp: invites yes, numbers no

```bash
python ghosttrack.py whatsapp https://chat.whatsapp.com/AbCdEf123456
python ghosttrack.py whatsapp +6281234567890
```

An **invite link** is public: the page carries the group name, description and
photo in its meta tags, so a dead invite is distinguishable from a live one.

A **phone number** is not. `wa.me` answers for every number, so registration
cannot be verified without a session. The module says exactly that and still
builds the chat link:

```
│ Number       │ +6281234567890                     │
│ Chat link    │ https://wa.me/6281234567890        │
│ Registration │ WhatsApp has no public lookup: …    │
```

The internal check endpoints (`v.whatsapp.net/v2/exist`) reject requests that do
not carry a mobile client's parameters, so they are not a free path either.

#### Plugging in a provider

Projects like `kinghacker0/WhatsApp-OSINT` are thin clients over a paid API.
Instead of guessing their endpoints, this tool reads one from `data/keys.yaml`:

```yaml
whatsapp:
  provider:
    url: "https://some-host/lookup?number={number_digits}"
    key: "..."
    key_header: "x-rapidapi-key"
    host: "some-host.rapidapi.com"
    host_header: "x-rapidapi-host"
```

Whatever the provider returns is reported field by field, marked `tentative`,
with the provider named as the source. Without that block, the phone path stays
in online-only-invite mode and makes no request.

---

## Selftest: proof that the rules still hold

Sites change. A rule that was correct yesterday can be a false positive
tomorrow.

```bash
python ghosttrack.py selftest
python ghosttrack.py selftest --only dev,social
```

For every site it tests two usernames stored in the YAML: `username_claimed`
(must exist) and `username_unclaimed` (must not). If the unclaimed one is
reported `found`, that rule is broken and must be fixed or marked `disabled`.

Status at the time of writing: **37 rules valid, 0 broken.** A scan with a
guaranteed-nonexistent username produces **0 false positives** (v2: 20).

---

## Calibrate: fixing a broken rule

When `selftest` complains, do not guess the fix:

```bash
python ghosttrack.py calibrate
python ghosttrack.py calibrate --only dev > calib.txt
python ghosttrack.py calibrate --include-disabled   # look for rules on off sites
```

`calibrate` fetches the real responses for a username that exists and one that
does not, then looks for the most stable difference — status code, final URL,
marker text, or page title — and prints a ready-to-paste YAML block.

If no trustworthy difference exists (the page is a JavaScript shell), the
proposal is `disabled`, not a made-up rule.

Then run `selftest` again.

---

## Coverage: 37 active, 8 session-only, 40 disabled

Deliberate, and every number is backed by evidence.

- **37 active** — pass `selftest` without a session, including 8 that used to
  be dead and now use JSON endpoints (Codeforces, Dailymotion, Duolingo,
  Mixcloud, Speedrun.com, Stack Overflow, Tumblr, Telegram).
- **8 session-only** — Instagram, LinkedIn, Facebook, X, Threads, Snapchat,
  Quora, Shopee. Not impossible, just gated. Supply cookies and they join in.
- **40 disabled** — each with a written reason. Examples: Bitbucket's API now
  requires OAuth; Vimeo's v2 API is gone; Reddit rejects non-browser clients;
  TikTok signs its parameters.

The old version called all of them "found". This one prefers "I don't know"
over inventing a result.

Adding a new site has one requirement: `selftest` must pass.

---

## Layout

```
ghosttrack.py            entry point
GhostTR.py               legacy shim, old name keeps working
ghosttrack/
  cli.py                 argparse + interactive menu
  config.py              defaults + environment overrides
  models.py              Finding / Report
  cache.py               SQLite response cache with TTL
  http.py                session: retry, UA pool, timeout, cache, cookies
  html.py                <title> / og:title extraction
  output.py              table / json / jsonl / csv
  progress.py            ASCII loading animation
  cookies.py             inspect a Netscape cookie file, values hidden
  modules/
    ip.py                multi-provider, IPv4 + IPv6, rDNS, cross-check
    phone.py             libphonenumber, batch, region detection
    nik.py               NIK parser, offline, region lookup
    bssid.py             Wi-Fi access point geolocation (GHunt technique)
    google.py            email -> Google account / Gaia ID (GHunt technique)
    breach.py            breach and infostealer exposure
    pwned.py             Pwned Passwords check, no key needed
    telegram.py          public Telegram profile (t.me, no login)
    whatsapp.py          WhatsApp invite groups; phone path is gated
    username.py          rule engine (6 types) + concurrency + selftest
    calibrate.py         derive rule fixes from real responses
    email.py             MX, disposable, Gravatar
    domain.py            RDAP, DNS, certificate transparency
data/sites.yaml          curated site rules + selftest fixtures
data/keys.example.yaml   API key template for the Google modules
data/sites_maigret.yaml  4,318 imported rules (opt-in)
data/regions.yaml        province, regency and district codes for NIK
tools/apply_rules.py     install verified network rules
tools/rebuild_sites.py   merge calibrate output into sites.yaml
tools/build_regions.py   regenerate regions.yaml from the public dataset
tools/import_maigret.py  refresh the imported site database
tests/                   211 tests, no network

Site rules: 85 curated + 4,318 imported (opt-in).
```

Run the tests:

```bash
python -m pytest -q
```

---

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `GHOSTTRACK_TIMEOUT` | `12.0` | per-request timeout (seconds) |
| `GHOSTTRACK_RETRIES` | `2` | retry count |
| `GHOSTTRACK_CONCURRENCY` | `24` | worker threads |
| `GHOSTTRACK_CACHE_TTL` | `21600` | cache lifetime (seconds), `0` never expires |
| `GHOSTTRACK_NO_CACHE` | – | set to anything to disable the cache |
| `GHOSTTRACK_PROXY` | – | default proxy |
| `GHOSTTRACK_COOKIES` | – | Netscape cookie file for login-only sites |
| `GHOSTTRACK_SITES` | `data/sites.yaml` | rule file location |

---

## Limits that are stated on purpose

- **Geo-IP is an estimate.** Derived from ISP and datacenter registries, not the
  device location. For mobile IPs it usually resolves to the carrier gateway.
  The tool compares two providers and reports when they disagree.
- **Phone numbers** only yield prefix data (carrier, region, type). Not an
  identity.
- **A username `found`** means "the site confirms that page exists". It does not
  confirm the person you are looking for owns it.
- **Login-only sites** (LinkedIn, X, Threads, Snapchat, Shopee) are deliberately
  gated. Forcing them only produces false positives.
- **The disposable email list** in the email module is local and incomplete.

---

## References

Everything this tool talks to, and what it borrowed:

| Source | Licence | Used for |
|---|---|---|
| [HunxByts/GhostTrack](https://github.com/HunxByts/GhostTrack) | MIT | original project, this is a rewrite |
| [mxrch/GHunt](https://github.com/mxrch/GHunt) | AGPL-3.0 | request shape and signing for the BSSID and Google modules |
| [soxoj/maigret](https://github.com/soxoj/maigret) | MIT | optional imported site rules (`data/sites_maigret.yaml`) |
| [google/libphonenumber](https://github.com/google/libphonenumber) | Apache-2.0 | phone parsing, type, region, time zone |
| [yusufsyaifudin/wilayah-indonesia](https://github.com/yusufsyaifudin/wilayah-indonesia) | MIT | province / regency / district codes for the NIK parser |
| [ipwho.is](https://ipwho.is) | free API | primary IP geo, IPv4 + IPv6 |
| [ip-api.com](https://ip-api.com) | free API | second opinion on IP geo |
| [ipinfo.io](https://ipinfo.io) | free tier | third provider, ASN and hostname |
| [ipify](https://www.ipify.org) | free API | public IP |
| [rdap.org](https://rdap.org) | public | domain registration data |
| [crt.sh](https://crt.sh) | public | certificate transparency subdomains |
| [Gravatar](https://docs.gravatar.com) | public | email avatar hash probe |
| [HudsonRock Cavalier](https://cavalier.hudsonrock.com/docs) | free API | infostealer and breach exposure |
| [HIBP](https://haveibeenpwned.com/API/v3) | paid key | breach history per email |
| [Pwned Passwords](https://haveibeenpwned.com/API/v3#PwnedPasswords) | free | k-anonymity password check |
| Google Geolocation API | pay-per-call | BSSID → coordinates |
| Google People API (`people-pa`) | first-party key | email → Gaia ID |

Rules that follow from those sources:

- nothing is sent anywhere except the host you are already querying;
- cookies and keys stay on disk, in `data/keys.yaml` (gitignored);
- no endpoint is asked to do something its own docs do not allow.

---

## Licence

MIT. Credit to Hunx04 as the original author of GhostTrack.

The banner ghost is drawn for this project with half-block characters; the
lines are centred at render time so the silhouette cannot drift.
