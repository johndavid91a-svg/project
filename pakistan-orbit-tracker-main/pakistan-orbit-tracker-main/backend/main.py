from enum import Enum
from math import sqrt
import time
from datetime import datetime, timezone
import math
from functools import lru_cache

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from sgp4.api import Satrec, jday


TLE_TTL = 2 * 60 * 60  # 2 hours — matches mirror update cadence

# GitHub mirror of CelesTrak — updated automatically via GitHub Actions
# https://github.com/satvisorcom/satvisor-data
MIRROR_BASE = "https://raw.githubusercontent.com/satvisorcom/satvisor-data/master/celestrak/tle/"


class Category(str, Enum):
    stations  = "stations"
    starlink  = "starlink"
    oneweb    = "oneweb"
    gps_ops   = "gps-ops"
    glo_ops   = "glo-ops"
    galileo   = "galileo"
    beidou    = "beidou"
    weather   = "weather"
    noaa      = "noaa"
    goes      = "goes"
    resource  = "resource"
    sarsat    = "sarsat"
    radar     = "radar"
    military  = "military"
    science   = "science"
    geo       = "geo"
    iridium   = "iridium-NEXT"
    intelsat  = "intelsat"
    tdrss     = "tdrss"
    analyst   = "analyst"
    active    = "active"


CATEGORY_META = {
    Category.stations:  {"label": "Space Stations (ISS/CSS)", "slug": "stations",     "max": 50},
    Category.starlink:  {"label": "Starlink",                  "slug": "starlink",     "max": 7000},
    Category.oneweb:    {"label": "OneWeb",                    "slug": "oneweb",       "max": 700},
    Category.gps_ops:   {"label": "GPS Operational",           "slug": "gps-ops",      "max": 50},
    Category.glo_ops:   {"label": "GLONASS",                   "slug": "glo-ops",      "max": 50},
    Category.galileo:   {"label": "Galileo",                   "slug": "galileo",      "max": 50},
    Category.beidou:    {"label": "BeiDou",                    "slug": "beidou",       "max": 60},
    Category.weather:   {"label": "Weather (NOAA)",            "slug": "weather",      "max": 80},
    Category.noaa:      {"label": "NOAA",                      "slug": "noaa",         "max": 20},
    Category.goes:      {"label": "GOES",                      "slug": "goes",         "max": 20},
    Category.resource:  {"label": "Earth Observation",         "slug": "resource",     "max": 200},
    Category.sarsat:    {"label": "SAR / SARSAT",              "slug": "sarsat",       "max": 100},
    Category.radar:     {"label": "Radar",                     "slug": "radar",        "max": 50},
    Category.military:  {"label": "Military / Recon",          "slug": "military",     "max": 100},
    Category.science:   {"label": "Science",                   "slug": "science",      "max": 100},
    Category.geo:       {"label": "Geostationary",             "slug": "geo",          "max": 600},
    Category.iridium:   {"label": "Iridium NEXT",              "slug": "iridium-NEXT", "max": 100},
    Category.intelsat:  {"label": "Intelsat",                  "slug": "intelsat",     "max": 60},
    Category.tdrss:     {"label": "TDRSS",                     "slug": "tdrss",        "max": 30},
    Category.analyst:   {"label": "Analyst",                   "slug": "analyst",      "max": 300},
    Category.active:    {"label": "Active (all)",              "slug": "active",       "max": 15000},
}

# In-memory TLE cache: category -> {fetched_at, text}
tle_cache: dict[Category, dict] = {}

app = FastAPI(title="Pakistan Orbit Tracker Backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


# ── TLE fetching ──────────────────────────────────────────────────────────────

async def fetch_tle(category: Category) -> str:
    slug = CATEGORY_META[category]["slug"]
    url = MIRROR_BASE + slug + ".tle"
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        r = await client.get(url, headers={"User-Agent": "pakistan-orbit-tracker/1.0"})
        r.raise_for_status()
        text = r.text.strip()
        if len(text) < 100:
            raise ValueError(f"TLE response too short ({len(text)} bytes)")
        return text


async def get_tle_text(category: Category) -> str:
    now_ts = time.time()
    cached = tle_cache.get(category)
    if cached and now_ts - cached["fetched_at"] < TLE_TTL:
        return cached["text"]
    try:
        text = await fetch_tle(category)
        tle_cache[category] = {"fetched_at": now_ts, "text": text}
        return text
    except Exception as exc:
        if cached:
            return cached["text"]  # serve stale on failure
        raise HTTPException(502, detail=f"Failed to fetch TLE: {exc}") from exc


def parse_records(text: str, max_count: int) -> list[tuple[str, str, str]]:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    records: list[tuple[str, str, str]] = []
    for i in range(0, len(lines) - 2, 3):
        name, l1, l2 = lines[i], lines[i + 1], lines[i + 2]
        if l1.startswith("1 ") and l2.startswith("2 "):
            records.append((name, l1, l2))
        if len(records) >= max_count:
            break
    return records


# ── SGP4 propagation ──────────────────────────────────────────────────────────

def propagate_now(name: str, line1: str, line2: str) -> dict | None:
    try:
        sat = Satrec.twoline2rv(line1, line2)
        now = datetime.now(timezone.utc)
        jd, fr = jday(now.year, now.month, now.day,
                      now.hour, now.minute, now.second + now.microsecond / 1e6)
        e, r, v = sat.sgp4(jd, fr)
        if e != 0 or not r:
            return None

        x, y, z = r
        vx, vy, vz = v

        # GMST (radians)
        jd_ut1 = jd + fr
        gmst_deg = (280.46061837 + 360.98564736629 * (jd_ut1 - 2451545.0)) % 360
        gmst_rad = math.radians(gmst_deg)

        # ECI → geodetic (WGS84 iterative)
        lon_rad = math.atan2(y, x) - gmst_rad
        lon_deg = (math.degrees(lon_rad) + 180) % 360 - 180

        a = 6378.137
        f = 1 / 298.257223563
        e2 = 2 * f - f * f
        p = math.sqrt(x * x + y * y)
        lat_rad = math.atan2(z, p * (1 - e2))
        for _ in range(5):
            sin_lat = math.sin(lat_rad)
            N = a / math.sqrt(1 - e2 * sin_lat * sin_lat)
            lat_rad = math.atan2(z + e2 * N * sin_lat, p)

        lat_deg = math.degrees(lat_rad)
        sin_lat = math.sin(lat_rad)
        cos_lat = math.cos(lat_rad)
        N = a / math.sqrt(1 - e2 * sin_lat * sin_lat)
        alt_km = (p / cos_lat - N) if abs(cos_lat) > 1e-6 else (abs(z) / abs(sin_lat) - N * (1 - e2))

        return {
            "name": name,
            "lat": round(lat_deg, 4),
            "lon": round(lon_deg, 4),
            "altKm": round(alt_km, 2),
            "velocityKms": round(sqrt(vx*vx + vy*vy + vz*vz), 4),
        }
    except Exception:
        return None


# ── endpoints ─────────────────────────────────────────────────────────────────

# Country code → full name
COUNTRY_NAMES: dict[str, str] = {
    "US": "United States", "RU": "Russia", "CN": "China", "GB": "United Kingdom",
    "FR": "France", "DE": "Germany", "JP": "Japan", "IN": "India",
    "CA": "Canada", "AU": "Australia", "IT": "Italy", "ES": "Spain",
    "KR": "South Korea", "IL": "Israel", "BR": "Brazil", "AE": "UAE",
    "SA": "Saudi Arabia", "PK": "Pakistan", "BD": "Bangladesh", "TH": "Thailand",
    "MX": "Mexico", "AR": "Argentina", "ZA": "South Africa", "NG": "Nigeria",
    "EG": "Egypt", "TR": "Turkey", "UA": "Ukraine", "SE": "Sweden",
    "NO": "Norway", "NL": "Netherlands", "BE": "Belgium", "CH": "Switzerland",
    "AT": "Austria", "PL": "Poland", "CZ": "Czech Republic", "FI": "Finland",
    "DK": "Denmark", "PT": "Portugal", "GR": "Greece", "HU": "Hungary",
    "LU": "Luxembourg", "SG": "Singapore", "MY": "Malaysia", "ID": "Indonesia",
    "PH": "Philippines", "VN": "Vietnam", "NZ": "New Zealand", "IR": "Iran",
    "IQ": "Iraq", "QA": "Qatar", "KW": "Kuwait", "OM": "Oman",
    "TW": "Taiwan", "HK": "Hong Kong", "TH": "Thailand", "LK": "Sri Lanka",
    "MM": "Myanmar", "KZ": "Kazakhstan", "UZ": "Uzbekistan", "AZ": "Azerbaijan",
    "GE": "Georgia", "AM": "Armenia", "BY": "Belarus", "MD": "Moldova",
    "RS": "Serbia", "HR": "Croatia", "SI": "Slovenia", "SK": "Slovakia",
    "RO": "Romania", "BG": "Bulgaria", "LT": "Lithuania", "LV": "Latvia",
    "EE": "Estonia", "IS": "Iceland", "IE": "Ireland", "CY": "Cyprus",
    "MT": "Malta", "AL": "Albania", "MK": "North Macedonia", "BA": "Bosnia",
    "ME": "Montenegro", "XK": "Kosovo", "LI": "Liechtenstein", "MC": "Monaco",
    "SM": "San Marino", "VA": "Vatican", "AD": "Andorra",
    "INT": "International", "ESA": "European Space Agency",
}

# Known patterns for satellites not in SatNOGS catalog.
# Match order matters — most specific first, generic last.
NAME_PATTERNS: list[tuple[str, dict]] = [
    # ── Broadband / Internet constellations ────────────────────────────────
    ("STARLINK",  {"operator": "SpaceX",            "country": "US",  "country_name": "United States",         "purpose": "Broadband Internet Constellation",     "source": "SpaceX",            "destination": "Global Internet Coverage"}),
    ("KUIPER",    {"operator": "Amazon",            "country": "US",  "country_name": "United States",         "purpose": "Broadband Internet Constellation",     "source": "Amazon",            "destination": "Global Internet Coverage"}),
    ("ONEWEB",    {"operator": "Eutelsat OneWeb",   "country": "GB",  "country_name": "United Kingdom",        "purpose": "Broadband Internet Constellation",     "source": "Eutelsat OneWeb",   "destination": "Global Internet Coverage (LEO)"}),
    ("IRIDIUM",   {"operator": "Iridium Communications", "country": "US", "country_name": "United States",     "purpose": "Voice / Data Communications",          "source": "Iridium",           "destination": "Global Mobile Comms (LEO)"}),
    ("GLOBALSTAR",{"operator": "Globalstar Inc.",    "country": "US",  "country_name": "United States",         "purpose": "Voice / Data Communications",          "source": "Globalstar",        "destination": "LEO Comms"}),
    ("ORBCOMM",   {"operator": "Orbcomm",            "country": "US",  "country_name": "United States",         "purpose": "M2M / IoT Communications",             "source": "Orbcomm",           "destination": "LEO Data Network"}),

    # ── Navigation (GNSS) ──────────────────────────────────────────────────
    ("GPS",       {"operator": "US Space Force",     "country": "US",  "country_name": "United States",         "purpose": "Navigation & Positioning (GPS)",       "source": "US Space Force",    "destination": "Global Navigation (MEO)"}),
    ("NAVSTAR",   {"operator": "US Space Force",     "country": "US",  "country_name": "United States",         "purpose": "Navigation & Positioning (GPS)",       "source": "US Space Force",    "destination": "Global Navigation (MEO)"}),
    ("GLONASS",   {"operator": "Roscosmos",          "country": "RU",  "country_name": "Russia",                "purpose": "Navigation & Positioning (GLONASS)",   "source": "Roscosmos",         "destination": "Global Navigation (MEO)"}),
    ("GALILEO",   {"operator": "European GNSS Agency","country": "ESA","country_name": "European Union",        "purpose": "Navigation & Positioning (Galileo)",   "source": "ESA / EUSPA",       "destination": "Global Navigation (MEO)"}),
    ("BEIDOU",    {"operator": "CNSA / CASC",        "country": "CN",  "country_name": "China",                 "purpose": "Navigation & Positioning (BeiDou)",    "source": "CNSA",              "destination": "Global Navigation"}),
    ("COMPASS",   {"operator": "CNSA / CASC",        "country": "CN",  "country_name": "China",                 "purpose": "Navigation & Positioning (BeiDou)",    "source": "CNSA",              "destination": "Global Navigation"}),
    ("QZS",       {"operator": "JAXA / Cabinet Office Japan", "country": "JP", "country_name": "Japan",         "purpose": "Regional Navigation (QZSS)",           "source": "JAXA",              "destination": "Asia-Oceania Navigation"}),
    ("IRNSS",     {"operator": "ISRO",               "country": "IN",  "country_name": "India",                 "purpose": "Regional Navigation (NavIC)",          "source": "ISRO",              "destination": "Indian Subcontinent Navigation"}),
    ("NVS",       {"operator": "ISRO",               "country": "IN",  "country_name": "India",                 "purpose": "Regional Navigation (NavIC)",          "source": "ISRO",              "destination": "Indian Subcontinent Navigation"}),

    # ── Weather ────────────────────────────────────────────────────────────
    ("NOAA",      {"operator": "NOAA / NASA",        "country": "US",  "country_name": "United States",         "purpose": "Weather & Earth Observation",          "source": "NOAA",              "destination": "Global Weather Monitoring"}),
    ("GOES",      {"operator": "NOAA",               "country": "US",  "country_name": "United States",         "purpose": "Geostationary Weather",                "source": "NOAA",              "destination": "Americas Weather Coverage"}),
    ("METEOR",    {"operator": "Roscosmos",          "country": "RU",  "country_name": "Russia",                "purpose": "Weather Observation",                  "source": "Roscosmos",         "destination": "Global Weather Monitoring"}),
    ("METOP",     {"operator": "EUMETSAT / ESA",     "country": "ESA", "country_name": "European Space Agency", "purpose": "Polar-orbiting Meteorology",           "source": "ESA / EUMETSAT",    "destination": "Global Weather Monitoring"}),
    ("HIMAWARI",  {"operator": "JMA",                "country": "JP",  "country_name": "Japan",                 "purpose": "Geostationary Weather",                "source": "JMA",               "destination": "Asia-Pacific Weather"}),
    ("FY-",       {"operator": "CMA / CNSA",         "country": "CN",  "country_name": "China",                 "purpose": "Meteorology (Fengyun)",                "source": "CMA",               "destination": "Global Weather Monitoring"}),
    ("FENGYUN",   {"operator": "CMA / CNSA",         "country": "CN",  "country_name": "China",                 "purpose": "Meteorology (Fengyun)",                "source": "CMA",               "destination": "Global Weather Monitoring"}),
    ("INSAT",     {"operator": "ISRO",               "country": "IN",  "country_name": "India",                 "purpose": "Weather & Communications",             "source": "ISRO",              "destination": "Indian Region"}),

    # ── Earth Observation ──────────────────────────────────────────────────
    ("LANDSAT",   {"operator": "USGS / NASA",        "country": "US",  "country_name": "United States",         "purpose": "Land Imaging",                         "source": "USGS",              "destination": "Earth Observation (SSO)"}),
    ("SENTINEL",  {"operator": "ESA / Copernicus",   "country": "ESA", "country_name": "European Space Agency", "purpose": "Earth Observation (Copernicus)",       "source": "ESA",               "destination": "Earth Observation"}),
    ("WORLDVIEW", {"operator": "Maxar Technologies", "country": "US",  "country_name": "United States",         "purpose": "Commercial High-Res Imaging",          "source": "Maxar",             "destination": "Commercial Earth Observation"}),
    ("GEOEYE",    {"operator": "Maxar Technologies", "country": "US",  "country_name": "United States",         "purpose": "Commercial High-Res Imaging",          "source": "Maxar",             "destination": "Commercial Earth Observation"}),
    ("QUICKBIRD", {"operator": "Maxar Technologies", "country": "US",  "country_name": "United States",         "purpose": "Commercial High-Res Imaging",          "source": "Maxar",             "destination": "Commercial Earth Observation"}),
    ("IKONOS",    {"operator": "Maxar Technologies", "country": "US",  "country_name": "United States",         "purpose": "Commercial High-Res Imaging",          "source": "Maxar",             "destination": "Commercial Earth Observation"}),
    ("PLANET",    {"operator": "Planet Labs",        "country": "US",  "country_name": "United States",         "purpose": "Daily Earth Imaging (Dove)",           "source": "Planet Labs",       "destination": "Commercial Earth Observation"}),
    ("DOVE",      {"operator": "Planet Labs",        "country": "US",  "country_name": "United States",         "purpose": "Daily Earth Imaging",                  "source": "Planet Labs",       "destination": "Commercial Earth Observation"}),
    ("SKYSAT",    {"operator": "Planet Labs",        "country": "US",  "country_name": "United States",         "purpose": "Commercial High-Res Imaging",          "source": "Planet Labs",       "destination": "Commercial Earth Observation"}),
    ("ICEYE",     {"operator": "ICEYE",              "country": "FI",  "country_name": "Finland",               "purpose": "Commercial SAR Imaging",               "source": "ICEYE",             "destination": "Commercial SAR Constellation"}),
    ("CAPELLA",   {"operator": "Capella Space",      "country": "US",  "country_name": "United States",         "purpose": "Commercial SAR Imaging",               "source": "Capella Space",     "destination": "Commercial SAR Constellation"}),
    ("CARTOSAT",  {"operator": "ISRO",               "country": "IN",  "country_name": "India",                 "purpose": "Cartography & High-Res Imaging",       "source": "ISRO",              "destination": "Earth Observation"}),
    ("RESOURCESAT",{"operator": "ISRO",              "country": "IN",  "country_name": "India",                 "purpose": "Natural Resources Monitoring",         "source": "ISRO",              "destination": "Earth Observation"}),
    ("RISAT",     {"operator": "ISRO",               "country": "IN",  "country_name": "India",                 "purpose": "Radar / SAR Imaging",                  "source": "ISRO",              "destination": "Earth Observation (SAR)"}),
    ("EMISAT",    {"operator": "ISRO / DRDO",        "country": "IN",  "country_name": "India",                 "purpose": "Electronic Intelligence (ELINT)",      "source": "DRDO",              "destination": "Signal Intelligence"}),
    ("HYSIS",     {"operator": "ISRO",               "country": "IN",  "country_name": "India",                 "purpose": "Hyperspectral Imaging",                "source": "ISRO",              "destination": "Earth Observation"}),
    ("GSAT",      {"operator": "ISRO",               "country": "IN",  "country_name": "India",                 "purpose": "Communications / Broadcast",           "source": "ISRO",              "destination": "Indian Region (GEO)"}),
    ("OCEANSAT",  {"operator": "ISRO",               "country": "IN",  "country_name": "India",                 "purpose": "Ocean Color & Sea State",              "source": "ISRO",              "destination": "Ocean Monitoring"}),
    ("GAOFEN",    {"operator": "CNSA",               "country": "CN",  "country_name": "China",                 "purpose": "High-Res Earth Observation",           "source": "CNSA",              "destination": "Earth Observation"}),
    ("ZIYUAN",    {"operator": "CNSA",               "country": "CN",  "country_name": "China",                 "purpose": "Civilian Earth Observation",           "source": "CNSA",              "destination": "Earth Observation"}),
    ("HAIYANG",   {"operator": "CNSA",               "country": "CN",  "country_name": "China",                 "purpose": "Ocean Monitoring",                     "source": "CNSA",              "destination": "Ocean Observation"}),
    ("TERRA",     {"operator": "NASA",               "country": "US",  "country_name": "United States",         "purpose": "Earth System Science (EOS)",           "source": "NASA",              "destination": "Earth Observation (SSO)"}),
    ("AQUA",      {"operator": "NASA",               "country": "US",  "country_name": "United States",         "purpose": "Water Cycle Observation (EOS)",        "source": "NASA",              "destination": "Earth Observation (SSO)"}),
    ("AURA",      {"operator": "NASA",               "country": "US",  "country_name": "United States",         "purpose": "Atmospheric Composition (EOS)",        "source": "NASA",              "destination": "Earth Observation (SSO)"}),
    ("MODIS",     {"operator": "NASA",               "country": "US",  "country_name": "United States",         "purpose": "Spectroradiometer Imaging",            "source": "NASA",              "destination": "Earth Observation"}),

    # ── Military / Reconnaissance ──────────────────────────────────────────
    ("OFEK",      {"operator": "IAI / Israeli MoD",  "country": "IL",  "country_name": "Israel",                "purpose": "Reconnaissance",                       "source": "Israeli MoD",       "destination": "Military Earth Observation"}),
    ("OFEQ",      {"operator": "IAI / Israeli MoD",  "country": "IL",  "country_name": "Israel",                "purpose": "Reconnaissance",                       "source": "Israeli MoD",       "destination": "Military Earth Observation"}),
    ("TECSAR",    {"operator": "IAI / Israeli MoD",  "country": "IL",  "country_name": "Israel",                "purpose": "Radar Reconnaissance (SAR)",           "source": "Israeli MoD",       "destination": "Military SAR"}),
    ("EROS",      {"operator": "ImageSat International","country":"IL","country_name": "Israel",                "purpose": "Commercial Reconnaissance",            "source": "ImageSat",          "destination": "Commercial Earth Observation"}),
    ("KH-",       {"operator": "NRO",                "country": "US",  "country_name": "United States",         "purpose": "Optical Reconnaissance (KH)",          "source": "NRO",               "destination": "Military Earth Observation"}),
    ("USA-",      {"operator": "US DoD / NRO",       "country": "US",  "country_name": "United States",         "purpose": "Classified Military",                  "source": "US DoD",            "destination": "Military"}),
    ("YAOGAN",    {"operator": "PLA / CNSA",         "country": "CN",  "country_name": "China",                 "purpose": "Reconnaissance",                       "source": "PLA",               "destination": "Military Earth Observation"}),
    ("LACROSSE",  {"operator": "NRO",                "country": "US",  "country_name": "United States",         "purpose": "Radar Reconnaissance",                 "source": "NRO",               "destination": "Military SAR"}),
    ("RADARSAT",  {"operator": "CSA / MDA",          "country": "CA",  "country_name": "Canada",                "purpose": "Radar Earth Observation",              "source": "CSA",               "destination": "Earth Observation (SAR)"}),
    ("COSMOS",    {"operator": "Roscosmos / VKS",    "country": "RU",  "country_name": "Russia",                "purpose": "Military / Multi-purpose",             "source": "Russian MoD",       "destination": "Military"}),
    ("DMSP",      {"operator": "US Space Force",     "country": "US",  "country_name": "United States",         "purpose": "Military Weather",                     "source": "US DoD",            "destination": "Global Military Weather"}),

    # ── Geostationary Communications ───────────────────────────────────────
    ("INTELSAT",  {"operator": "Intelsat",           "country": "US",  "country_name": "United States",         "purpose": "Geostationary Communications",         "source": "Intelsat",          "destination": "GEO Comms"}),
    ("EUTELSAT",  {"operator": "Eutelsat",           "country": "FR",  "country_name": "France",                "purpose": "Geostationary Communications",         "source": "Eutelsat",          "destination": "GEO Comms"}),
    ("HOTBIRD",   {"operator": "Eutelsat",           "country": "FR",  "country_name": "France",                "purpose": "Geostationary Broadcast",              "source": "Eutelsat",          "destination": "GEO Comms"}),
    ("INMARSAT",  {"operator": "Inmarsat",           "country": "GB",  "country_name": "United Kingdom",        "purpose": "Geostationary Mobile Comms",           "source": "Inmarsat",          "destination": "GEO Comms"}),
    ("ASTRA",     {"operator": "SES",                "country": "LU",  "country_name": "Luxembourg",            "purpose": "Geostationary Broadcast",              "source": "SES",               "destination": "GEO Comms"}),
    ("SES-",      {"operator": "SES",                "country": "LU",  "country_name": "Luxembourg",            "purpose": "Geostationary Communications",         "source": "SES",               "destination": "GEO Comms"}),
    ("TELSTAR",   {"operator": "Telesat",            "country": "CA",  "country_name": "Canada",                "purpose": "Geostationary Communications",         "source": "Telesat",           "destination": "GEO Comms"}),
    ("ANIK",      {"operator": "Telesat",            "country": "CA",  "country_name": "Canada",                "purpose": "Geostationary Communications",         "source": "Telesat",           "destination": "GEO Comms"}),
    ("BSAT",      {"operator": "B-SAT Corporation",  "country": "JP",  "country_name": "Japan",                 "purpose": "Geostationary Broadcast",              "source": "B-SAT",             "destination": "Japan Broadcast (GEO)"}),
    ("PAKSAT",    {"operator": "SUPARCO",            "country": "PK",  "country_name": "Pakistan",              "purpose": "Geostationary Communications",         "source": "SUPARCO",           "destination": "Pakistan GEO Comms"}),
    ("BADR",      {"operator": "Arabsat",            "country": "SA",  "country_name": "Saudi Arabia",          "purpose": "Geostationary Broadcast",              "source": "Arabsat",           "destination": "MENA Region (GEO)"}),
    ("NILESAT",   {"operator": "Nilesat",            "country": "EG",  "country_name": "Egypt",                 "purpose": "Geostationary Broadcast",              "source": "Nilesat",           "destination": "MENA Region (GEO)"}),
    ("YAMAL",     {"operator": "Gazprom Space Systems","country": "RU","country_name": "Russia",                "purpose": "Geostationary Communications",         "source": "Gazprom",           "destination": "Russia GEO Comms"}),
    ("EXPRESS",   {"operator": "RSCC",               "country": "RU",  "country_name": "Russia",                "purpose": "Geostationary Communications",         "source": "RSCC",              "destination": "Russia GEO Comms"}),
    ("CHINASAT",  {"operator": "China Satcom",       "country": "CN",  "country_name": "China",                 "purpose": "Geostationary Communications",         "source": "China Satcom",      "destination": "China GEO Comms"}),
    ("APSTAR",    {"operator": "APT Satellite",      "country": "HK",  "country_name": "Hong Kong",             "purpose": "Geostationary Communications",         "source": "APT Satellite",     "destination": "Asia-Pacific GEO"}),
    ("THAICOM",   {"operator": "Thaicom",            "country": "TH",  "country_name": "Thailand",              "purpose": "Geostationary Communications",         "source": "Thaicom",           "destination": "Asia-Pacific GEO"}),
    ("MEASAT",    {"operator": "MEASAT",             "country": "MY",  "country_name": "Malaysia",              "purpose": "Geostationary Communications",         "source": "MEASAT",            "destination": "Asia-Pacific GEO"}),
    ("KOREASAT",  {"operator": "KT SAT",             "country": "KR",  "country_name": "South Korea",           "purpose": "Geostationary Communications",         "source": "KT SAT",            "destination": "Asia-Pacific GEO"}),

    # ── Space Stations / Crewed / Cargo ────────────────────────────────────
    ("ISS",       {"operator": "NASA / Roscosmos / ESA / JAXA / CSA", "country": "INT", "country_name": "International", "purpose": "Crewed Space Station",   "source": "Multi-national",    "destination": "Low Earth Orbit Research"}),
    ("TIANGONG",  {"operator": "CMSA",               "country": "CN",  "country_name": "China",                 "purpose": "Crewed Space Station",                 "source": "CMSA",              "destination": "Low Earth Orbit Research"}),
    ("CSS",       {"operator": "CMSA",               "country": "CN",  "country_name": "China",                 "purpose": "Space Station Module",                 "source": "CMSA",              "destination": "Low Earth Orbit Research"}),
    ("SOYUZ",     {"operator": "Roscosmos",          "country": "RU",  "country_name": "Russia",                "purpose": "Crewed Transport",                     "source": "Roscosmos",         "destination": "ISS / LEO"}),
    ("PROGRESS",  {"operator": "Roscosmos",          "country": "RU",  "country_name": "Russia",                "purpose": "Cargo Resupply",                       "source": "Roscosmos",         "destination": "ISS"}),
    ("CYGNUS",    {"operator": "Northrop Grumman",   "country": "US",  "country_name": "United States",         "purpose": "Cargo Resupply",                       "source": "Northrop Grumman",  "destination": "ISS"}),
    ("DRAGON",    {"operator": "SpaceX / NASA",      "country": "US",  "country_name": "United States",         "purpose": "Crewed / Cargo Transport",             "source": "SpaceX",            "destination": "ISS"}),
    ("SHENZHOU",  {"operator": "CMSA",               "country": "CN",  "country_name": "China",                 "purpose": "Crewed Transport",                     "source": "CMSA",              "destination": "Tiangong"}),
    ("TIANZHOU",  {"operator": "CMSA",               "country": "CN",  "country_name": "China",                 "purpose": "Cargo Resupply",                       "source": "CMSA",              "destination": "Tiangong"}),

    # ── Science / Research ─────────────────────────────────────────────────
    ("HUBBLE",    {"operator": "NASA / ESA",         "country": "US",  "country_name": "United States",         "purpose": "Space Telescope (Optical)",            "source": "NASA",              "destination": "Astronomy"}),
    ("JWST",      {"operator": "NASA / ESA / CSA",   "country": "US",  "country_name": "United States",         "purpose": "Space Telescope (Infrared)",           "source": "NASA",              "destination": "Sun-Earth L2"}),
    ("CHANDRA",   {"operator": "NASA",               "country": "US",  "country_name": "United States",         "purpose": "X-Ray Space Telescope",                "source": "NASA",              "destination": "Astronomy"}),
    ("SWIFT",     {"operator": "NASA",               "country": "US",  "country_name": "United States",         "purpose": "Gamma-Ray Burst Observatory",          "source": "NASA",              "destination": "Astronomy"}),
    ("FERMI",     {"operator": "NASA",               "country": "US",  "country_name": "United States",         "purpose": "Gamma-Ray Space Telescope",            "source": "NASA",              "destination": "Astronomy"}),

    # ── Ham / Amateur radio ────────────────────────────────────────────────
    ("AO-",       {"operator": "AMSAT",              "country": "INT", "country_name": "International",         "purpose": "Amateur Radio",                        "source": "AMSAT",             "destination": "Amateur Radio"}),
    ("FO-",       {"operator": "JARL",               "country": "JP",  "country_name": "Japan",                 "purpose": "Amateur Radio",                        "source": "JARL",              "destination": "Amateur Radio"}),
    ("SO-",       {"operator": "AMSAT",              "country": "INT", "country_name": "International",         "purpose": "Amateur Radio",                        "source": "AMSAT",             "destination": "Amateur Radio"}),
]

# SatNOGS catalog cache
_satnogs_catalog: dict | None = None
_catalog_fetched_at: float = 0
CATALOG_TTL = 24 * 3600  # refresh daily

async def get_satnogs_catalog() -> dict:
    global _satnogs_catalog, _catalog_fetched_at
    now = time.time()
    if _satnogs_catalog and now - _catalog_fetched_at < CATALOG_TTL:
        return _satnogs_catalog
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get(
                "https://raw.githubusercontent.com/satvisorcom/satvisor-data/master/catalog/satnogs.json"
            )
            r.raise_for_status()
            _satnogs_catalog = r.json()
            _catalog_fetched_at = now
    except Exception:
        if _satnogs_catalog:
            return _satnogs_catalog
        _satnogs_catalog = {}
    return _satnogs_catalog


def build_metadata(norad: str, name: str, catalog: dict) -> dict:
    """Build full satellite metadata from catalog + name pattern matching."""
    meta: dict = {"norad": norad, "name": name}

    # 1. Try SatNOGS catalog first
    entry = catalog.get(norad)
    if entry:
        sat = entry.get("sat", [])
        if len(sat) >= 9:
            cc_raw = sat[5] or ""
            ccs = [c.strip() for c in cc_raw.split(",") if c.strip()]
            country_names = ", ".join(COUNTRY_NAMES.get(c, c) for c in ccs)
            meta.update({
                "operator":     sat[6] or "Unknown",
                "country":      cc_raw,
                "country_name": country_names or "Unknown",
                "status":       sat[3] or "unknown",
                "launch_date":  sat[4],
                "image":        f"https://db.satnogs.org/media/{sat[7]}" if sat[7] else None,
                "website":      sat[8],
                "purpose":      _infer_purpose(name),
                "source":       country_names or "Unknown",
                "destination":  _infer_destination(name),
                "catalog_source": "SatNOGS / CelesTrak",
            })
            return meta

    # 2. Fall back to name pattern matching
    name_up = name.upper()
    for pattern, info in NAME_PATTERNS:
        if pattern in name_up:
            meta.update(info)
            meta["status"] = "operational"
            meta["launch_date"] = None
            meta["image"] = None
            meta["website"] = None
            meta["catalog_source"] = "Pattern match"
            return meta

    # 3. Unknown
    meta.update({
        "operator": "Unknown", "country": "Unknown", "country_name": "Unknown",
        "status": "unknown", "launch_date": None, "image": None, "website": None,
        "purpose": _infer_purpose(name), "source": "Unknown",
        "destination": "Low Earth Orbit", "catalog_source": "None",
    })
    return meta


def _infer_purpose(name: str) -> str:
    n = name.upper()
    if any(x in n for x in ["STARLINK", "ONEWEB", "KUIPER"]): return "Broadband Internet"
    if any(x in n for x in ["GPS", "NAVSTAR", "GLONASS", "GALILEO", "BEIDOU"]): return "Navigation"
    if any(x in n for x in ["NOAA", "METEOR", "METOP", "GOES", "DMSP"]): return "Weather / Earth Observation"
    if any(x in n for x in ["ISS", "TIANGONG", "CSS", "MIR"]): return "Space Station"
    if any(x in n for x in ["SOYUZ", "PROGRESS", "CYGNUS", "DRAGON", "HTV"]): return "Cargo / Crew Transport"
    if any(x in n for x in ["IRIDIUM", "GLOBALSTAR", "INTELSAT", "SES"]): return "Communications"
    if any(x in n for x in ["LANDSAT", "SENTINEL", "SPOT", "WORLDVIEW"]): return "Earth Observation"
    if any(x in n for x in ["CUBESAT", "NANOSAT"]): return "CubeSat / Research"
    return "Scientific / Research"


def _infer_destination(name: str) -> str:
    n = name.upper()
    if any(x in n for x in ["STARLINK", "ONEWEB"]): return "Global Internet Coverage"
    if any(x in n for x in ["GPS", "NAVSTAR", "GLONASS", "GALILEO"]): return "Global Navigation"
    if any(x in n for x in ["NOAA", "METEOR", "METOP", "GOES", "DMSP"]): return "Global Weather Monitoring"
    if any(x in n for x in ["ISS", "CSS", "TIANGONG"]): return "Low Earth Orbit Research"
    if any(x in n for x in ["PROGRESS", "CYGNUS", "DRAGON", "SOYUZ", "HTV"]): return "ISS Resupply"
    return "Low Earth Orbit"


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/categories")
def list_categories():
    return {
        cat.value: {"label": meta["label"], "max": meta["max"]}
        for cat, meta in CATEGORY_META.items()
    }


@app.get("/api/tle", response_class=PlainTextResponse)
async def get_tle(category: Category = Query(...)):
    return await get_tle_text(category)


@app.get("/api/positions")
async def get_positions(category: Category = Query(...)):
    """Return live SGP4-propagated positions for all satellites in a category."""
    text = await get_tle_text(category)
    records = parse_records(text, CATEGORY_META[category]["max"])
    positions = [p for name, l1, l2 in records if (p := propagate_now(name, l1, l2))]
    return {
        "category": category.value,
        "count": len(positions),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "positions": positions,
    }


@app.get("/api/positions/pakistan")
async def get_positions_pakistan(category: Category = Query(...)):
    """Return only satellites currently over Pakistan (23-37N, 60-78E)."""
    text = await get_tle_text(category)
    records = parse_records(text, CATEGORY_META[category]["max"])
    all_positions = [p for name, l1, l2 in records if (p := propagate_now(name, l1, l2))]
    over_pk = [
        p for p in all_positions
        if 23 <= p["lat"] <= 37 and 60 <= p["lon"] <= 78
    ]
    return {
        "category": category.value,
        "total": len(all_positions),
        "over_pakistan": len(over_pk),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "positions": over_pk,
    }


@app.get("/api/satellite/{norad}")
async def get_satellite_metadata(norad: str):
    """Return full metadata for a satellite by NORAD ID: country, operator, purpose, source/destination."""
    catalog = await get_satnogs_catalog()

    # Try to find the name from any cached TLE
    name = norad
    for cached in tle_cache.values():
        lines = [l.strip() for l in cached["text"].splitlines() if l.strip()]
        for i in range(0, len(lines)-2, 3):
            if lines[i+1][2:7].strip() == norad:
                name = lines[i]
                break

    return build_metadata(norad, name, catalog)


@app.get("/api/metadata")
async def get_bulk_metadata(category: Category = Query(...)):
    """Return metadata for all satellites in a category (bulk, one call)."""
    catalog = await get_satnogs_catalog()
    text = await get_tle_text(category)
    records = parse_records(text, CATEGORY_META[category]["max"])
    result = {}
    for name, l1, _ in records:
        norad = l1[2:7].strip()
        result[name] = build_metadata(norad, name, catalog)
    return result
