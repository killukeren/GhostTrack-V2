# GhostTrack v3 - Rewrite Plan

## Goal
Precision over features. Every output must be defensible.

## Core problems fixed
| # | Problem | Fix |
|---|---------|-----|
| 1 | username `200 == found` | per-site rule engine |
| 2 | `int(lat)` truncates geo to ~111 km | `float`, never truncated |
| 3 | no timeout anywhere | global timeout + retry/backoff |
| 4 | serial 20+ requests | ThreadPoolExecutor, bounded |
| 5 | no User-Agent | rotated UA pool |
| 6 | recursive `main()` | plain loop |
| 7 | decorator cleared the screen | banner printed once, at entry |
| 8 | `KeyError` on API failure | validated adapters per provider |
| 9 | output only to stdout | `--json` / `--csv` / `--jsonl` |
| 10 | no tests | pytest (184) + `ghosttrack selftest` |
| 11 | body truncated silently | `truncated` flag; message rules refuse to conclude |
| 12 | login-only sites guessed | `requires_auth` + `--cookies` |
| 13 | JS-rendered pages unreadable | `title` rule (`og:title` / `<title>`) |
| 14 | no JSON endpoints | `api` rule with GET/POST + pointer |
| 15 | single signal, single point of failure | `combine` rule, promotes to `confirmed` |
| 16 | duplicate banner on the menu | printed once by `main()` |
| 17 | no NIK parser | offline parser, calendar validation, region lookup |
| 18 | noisy username output | hits only; misses and skips are not shown |
| 19 | no third-party coverage | 4,318 imported Maigret rules behind `--imported` |
| 20 | no Wi-Fi OSINT | BSSID geolocation via the Google API, key-gated |
| 21 | no Google account lookup | email -> Gaia ID, name, photo, reachable apps |
| 22 | phone forced ID on missing + | picks the first *valid* region, assumption shown |
| 23 | no breach checking | HudsonRock (free) + HIBP (key), per-outcome reporting |
| 24 | HIBP email needs a paid key | Pwned Passwords added as the keyless half |
| 25 | plain spinner loading | two-line ghost, wagging tail, eats a pellet per slice |
| 26 | Papua region codes wrong for NIK | dataset remapped 94->91, 91->92 |
| 27 | district codes silently mismatched | ambiguous NIK codes named as a group |
| 28 | no Telegram OSINT | public t.me profile: kind, audience, bio, photo |
| 29 | no WhatsApp OSINT | invite groups read publicly; phone path needs a provider |
| 30 | no number risk signals | VoIP / premium / shared-cost flagged from the type |
| 31 | OTP-bomber requests | deliberately excluded; mitigation documented instead |

## Solver ladder (used by `calibrate`)
For a failing site, try in order and stop at the first real difference:
1. `status_code` - the server tells the truth
2. `response_url` - redirect to error/login
3. `message` - error text in the body
4. `title` - `og:title` / `<title>` differs and contains the username
5. `disabled` - no difference; say so instead of guessing

## Coverage (evidence-backed)
| Bucket | Count | Why |
|---|---|---|
| active | 37 | passes `selftest` with no session |
| requires_auth | 8 | Instagram, LinkedIn, Facebook, X, Threads, Snapchat, Quora, Shopee |
| disabled | 40 | each has a written reason in `data/sites.yaml` |

## Verified results
- `pytest`: 184 passed
- `selftest`: 37 rules valid, 0 broken
- nonexistent-username scan: 0 false positives (v2: 20)
- IP coordinates keep full float precision
- truncated-body guard: `message` rule returns `unknown`, never `found`

## Layout
```
ghosttrack.py / GhostTR.py   entry points + dependency gate
ghosttrack/
  cli.py                     argparse + interactive menu
  config.py                  defaults + env overrides
  models.py                  Finding / Report
  cache.py                   sqlite response cache (TTL)
  http.py                    session: retry, UA, timeout, cache, cookies
  html.py                    <title> / og:title extraction
  output.py                  rich table / json / jsonl / csv
  progress.py                ASCII loading animation
  cookies.py                 cookie file inspection (values hidden)
  modules/
    ip.py                    multi-provider, v4+v6, rDNS, cross-check
    phone.py                 libphonenumber, batch, region detection
    nik.py                   NIK parser, offline, region lookup
    bssid.py                 Wi-Fi access point geolocation (GHunt technique)
    google.py                email -> Google account / Gaia ID (GHunt technique)
    breach.py                breach and infostealer exposure
    pwned.py                 Pwned Passwords (k-anonymity, no key)
    telegram.py              public Telegram profile (no login)
    whatsapp.py              invite groups; phone path gated
    username.py              rule engine (6 types) + concurrency + selftest
    calibrate.py             derive rule fixes from observed responses
    email.py                 MX, Gravatar, disposable
    domain.py                RDAP, DNS, crt.sh
data/sites.yaml              curated site rules + selftest fixtures
data/sites_maigret.yaml      imported rules (opt-in)
data/regions.yaml            province, regency, district codes (generated)
tools/apply_rules.py         install verified network rules
tools/rebuild_sites.py       merge calibrate output into sites.yaml
tools/build_regions.py       regenerate regions.yaml
tests/                       pytest, no network
```

## Next ideas (deliberately not built)
- headless-browser fallback for the 40 JS-shell sites
- cookie export helper (browser -> Netscape) so `--cookies` is turnkey
- per-site rate limit map instead of one global concurrency value
