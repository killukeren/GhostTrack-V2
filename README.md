# GhostTrack
Useful tool to track location or mobile number, so this tool can be called osint or also information gathering

<img src="https://github.com/HunxByts/GhostTrack/blob/main/asset/bn.png"/>

New update :
```Version 3.0.0``` - modular rewrite, multi-provider IP geolocation, interactive maps, photo EXIF GPS.

> Use only on targets you are authorised to investigate. IP geolocation is city/ISP level, never an exact address.

### Installation (Linux / Termux / macOS / Windows)
```
git clone https://github.com/HunxByts/GhostTrack.git
cd GhostTrack
pip3 install -r requirements.txt
python3 GhostTR.py            # interactive menu (same as before)
```
Optional: `pip3 install .` gives you a `ghosttrack` command.

### Command line mode
```
ghosttrack ip 8.8.8.8 --map --export geojson   # or: python3 GhostTR.py ip ...
ghosttrack ip github.com --open                # domain -> IP -> map in your browser
ghosttrack ip                                  # blank = your own public IP
ghosttrack ip 1.1.1.1 --json                   # machine-readable output
ghosttrack exif photo.jpg --map                # GPS from photo metadata
ghosttrack phone +6281xxxxxxxxx [--region ID]
ghosttrack username someone [--all]
ghosttrack history
```

### What's new for location tracking
* **Multi-provider IP lookup** (ipwho.is, ip-api.com, ipinfo.io) queried in parallel, with a provider comparison and a confidence rating based on how far the answers disagree.
* **Interactive map** (`--map`): standalone Leaflet/OpenStreetMap HTML page with a marker per provider.
* **Domain support**: hostnames are resolved before lookup; private/reserved IPs are rejected.
* **Photo EXIF GPS** (menu 5): reads coordinates and camera metadata from a photo.
* **Export** to JSON, CSV or GeoJSON, plus a lookup **history** (menu 6).
* Fixed: coordinates were truncated to integers, crashes on invalid input, sequential/untimed username checks.

Files are saved in `~/.ghosttrack/` (private: folders `700`, files `600`; override with `GHOSTTRACK_HOME`).
The lookup history lives there too: turn it off with `GHOSTTRACK_NO_HISTORY=1` or wipe it with `ghosttrack history --clear`.
Other env vars: `GHOSTTRACK_REGION` (default phone region, default `ID`), `GHOSTTRACK_TIMEOUT` (seconds), `IPINFO_TOKEN` (optional), `NO_COLOR`.

`--open` serves the map from `127.0.0.1` for as long as the terminal waits, because OpenStreetMap tiles refuse pages opened straight from disk.

### Privacy
Looking up an IP or domain sends that IP to ipwho.is, ip-api.com (plain HTTP, free tier) and ipinfo.io; "Show Your IP" asks api.ipify.org. Phone numbers are analysed locally and photos never leave your machine.

### Project layout
```
GhostTR.py             launcher (backward compatible)
ghosttrack/
  cli.py               menu + argparse sub-commands
  core/                config, shared HTTP session, terminal UI
  services/            geoip (providers), mapgen, export/history
  modules/             ip_tracker, my_ip, phone, username, exif_gps, history
tests/                 pytest suite (python -m pytest)
```
Development: `pip install -r requirements-dev.txt && python -m pytest`

Display on the menu ```IP Tracker```

<img src="https://github.com/HunxByts/GhostTrack/blob/main/asset/ip.png " />

on the IP Track menu, you can combo with the seeker tool to get the target IP
<details>
<summary>:zap: Install Seeker :</summary>
- <strong><a href="https://github.com/thewhiteh4t/seeker">Get Seeker</a></strong>
</details>

Display on the menu ```Phone Tracker```

<img src="https://github.com/HunxByts/GhostTrack/blob/main/asset/phone.png" />

on this menu you can search for information from the target phone number

Display on the menu ```Username Tracker```

<img src="https://github.com/HunxByts/GhostTrack/blob/main/asset/User.png"/>
on this menu you can search for information from the target username on social media

<details>
<summary>:zap: Author :</summary>
- <strong><a href="https://github.com/HunxByts">HunxByts</a></strong>
</details>
