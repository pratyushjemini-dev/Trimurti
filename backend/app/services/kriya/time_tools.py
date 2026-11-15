"""
Krīya Time & Timezone Tools.
Provides dynamic host timezone detection, geographic timezone resolution,
and formatted current time and date computation.
"""

import os
import re
import zoneinfo
import logging
from datetime import datetime
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# =========================================================================
# Location & Timezone Resolution Mapping
# =========================================================================

LOCATION_TIMEZONE_MAP: Dict[str, str] = {
    # Americas
    "new york": "America/New_York",
    "nyc": "America/New_York",
    "ny": "America/New_York",
    "washington": "America/New_York",
    "washington dc": "America/New_York",
    "boston": "America/New_York",
    "miami": "America/New_York",
    "atlanta": "America/New_York",
    "san francisco": "America/Los_Angeles",
    "los angeles": "America/Los_Angeles",
    "la": "America/Los_Angeles",
    "seattle": "America/Los_Angeles",
    "california": "America/Los_Angeles",
    "chicago": "America/Chicago",
    "houston": "America/Chicago",
    "dallas": "America/Chicago",
    "denver": "America/Denver",
    "phoenix": "America/Phoenix",
    "toronto": "America/Toronto",
    "vancouver": "America/Vancouver",
    "montreal": "America/Toronto",
    "sao paulo": "America/Sao_Paulo",
    "buenos aires": "America/Argentina/Buenos_Aires",
    "mexico city": "America/Mexico_City",

    # India & South Asia
    "india": "Asia/Kolkata",
    "delhi": "Asia/Kolkata",
    "new delhi": "Asia/Kolkata",
    "mumbai": "Asia/Kolkata",
    "kolkata": "Asia/Kolkata",
    "calcutta": "Asia/Kolkata",
    "bengaluru": "Asia/Kolkata",
    "bangalore": "Asia/Kolkata",
    "chennai": "Asia/Kolkata",
    "hyderabad": "Asia/Kolkata",
    "pune": "Asia/Kolkata",
    "ahmedabad": "Asia/Kolkata",
    "jaipur": "Asia/Kolkata",
    "dhaka": "Asia/Dhaka",
    "colombo": "Asia/Colombo",
    "kathmandu": "Asia/Kathmandu",
    "karachi": "Asia/Karachi",
    "islamabad": "Asia/Karachi",

    # Europe & UK
    "london": "Europe/London",
    "uk": "Europe/London",
    "united kingdom": "Europe/London",
    "britain": "Europe/London",
    "england": "Europe/London",
    "paris": "Europe/Paris",
    "france": "Europe/Paris",
    "berlin": "Europe/Berlin",
    "germany": "Europe/Berlin",
    "frankfurt": "Europe/Berlin",
    "rome": "Europe/Rome",
    "italy": "Europe/Rome",
    "madrid": "Europe/Madrid",
    "spain": "Europe/Madrid",
    "amsterdam": "Europe/Amsterdam",
    "netherlands": "Europe/Amsterdam",
    "brussels": "Europe/Brussels",
    "zurich": "Europe/Zurich",
    "switzerland": "Europe/Zurich",
    "vienna": "Europe/Vienna",
    "stockholm": "Europe/Stockholm",
    "oslo": "Europe/Oslo",
    "dublin": "Europe/Dublin",
    "moscow": "Europe/Moscow",

    # Asia Pacific
    "tokyo": "Asia/Tokyo",
    "japan": "Asia/Tokyo",
    "seoul": "Asia/Seoul",
    "south korea": "Asia/Seoul",
    "beijing": "Asia/Shanghai",
    "shanghai": "Asia/Shanghai",
    "china": "Asia/Shanghai",
    "hong kong": "Asia/Hong_Kong",
    "singapore": "Asia/Singapore",
    "taipei": "Asia/Taipei",
    "taiwan": "Asia/Taipei",
    "bangkok": "Asia/Bangkok",
    "thailand": "Asia/Bangkok",
    "jakarta": "Asia/Jakarta",
    "dubai": "Asia/Dubai",
    "uae": "Asia/Dubai",
    "abu dhabi": "Asia/Dubai",
    "doha": "Asia/Qatar",
    "riyadh": "Asia/Riyadh",
    "tel aviv": "Asia/Jerusalem",

    # Australia & Oceania
    "sydney": "Australia/Sydney",
    "melbourne": "Australia/Melbourne",
    "brisbane": "Australia/Brisbane",
    "perth": "Australia/Perth",
    "australia": "Australia/Sydney",
    "auckland": "Pacific/Auckland",
    "new zealand": "Pacific/Auckland",

    # UTC / Universal
    "utc": "UTC",
    "gmt": "UTC",
    "zulu": "UTC",
}


def get_machine_timezone() -> str:
    """
    Dynamically detect the host machine's actual IANA timezone without hardcoding.
    Checks environment, POSIX /etc/localtime symlink, and datetime local tzinfo.
    """
    tz_env = os.environ.get("TZ")
    if tz_env and tz_env.strip():
        try:
            zoneinfo.ZoneInfo(tz_env.strip())
            return tz_env.strip()
        except Exception:
            pass

    if os.path.exists("/etc/localtime"):
        try:
            real_path = os.path.realpath("/etc/localtime")
            if "zoneinfo/" in real_path:
                candidate = real_path.split("zoneinfo/")[-1]
                zoneinfo.ZoneInfo(candidate)
                return candidate
        except Exception:
            pass

    try:
        local_tz = datetime.now().astimezone().tzinfo
        if local_tz:
            tz_name = local_tz.tzname(None)
            if tz_name in ("IST",):
                return "Asia/Kolkata"
            try:
                zoneinfo.ZoneInfo(tz_name)
                return tz_name
            except Exception:
                pass
            try:
                zoneinfo.ZoneInfo(str(local_tz))
                return str(local_tz)
            except Exception:
                pass
    except Exception:
        pass

    return "UTC"


def resolve_timezone(location_query: Optional[str] = None) -> str:
    """
    Resolve a human location query string into a valid IANA timezone string.
    If no location is specified or refers to local/here/machine, dynamically detects
    the host system's timezone rather than falling back to naive UTC.
    """
    machine_tz = get_machine_timezone()

    if not location_query or not str(location_query).strip():
        return machine_tz

    cleaned = str(location_query).strip().lower()

    if cleaned in ("null", "none", "undefined", "local", "here", "system", "machine", "device", "current", "my location", "me", "home"):
        return machine_tz

    if cleaned in LOCATION_TIMEZONE_MAP:
        return LOCATION_TIMEZONE_MAP[cleaned]

    for alias in sorted(LOCATION_TIMEZONE_MAP.keys(), key=lambda k: len(k), reverse=True):
        if re.search(r"\b" + re.escape(alias) + r"\b", cleaned):
            return LOCATION_TIMEZONE_MAP[alias]

    try:
        zoneinfo.ZoneInfo(str(location_query).strip())
        return str(location_query).strip()
    except Exception:
        pass

    for tz_name in zoneinfo.available_timezones():
        tz_lower = tz_name.lower()
        parts = tz_lower.split("/")
        if cleaned in parts or any(cleaned == p for p in parts):
            return tz_name

    logger.info(f"Could not map '{location_query}' to specific timezone, defaulting to machine timezone ({machine_tz}).")
    return machine_tz


def get_current_time(location: Optional[str] = None) -> Dict[str, Any]:
    """Calculate the exact current date, time, and timezone metadata for a given location or local system."""
    clean_loc = None
    if location is not None:
        loc_str = str(location).strip()
        if loc_str and loc_str.lower() not in ("null", "none", "undefined", "local", "here", "current"):
            clean_loc = loc_str

    resolved_tz_str = resolve_timezone(clean_loc)
    try:
        tz = zoneinfo.ZoneInfo(resolved_tz_str)
    except Exception:
        tz = zoneinfo.ZoneInfo("UTC")
        resolved_tz_str = "UTC"

    now = datetime.now(tz)
    return {
        "location": clean_loc or "Local System",
        "resolved_timezone": resolved_tz_str,
        "current_time": now.strftime("%I:%M:%S %p"),
        "current_date": now.strftime("%A, %B %d, %Y"),
        "day_of_week": now.strftime("%A"),
        "timezone_abbreviation": now.strftime("%Z"),
        "utc_offset": now.strftime("%z"),
        "iso_timestamp": now.isoformat()
    }


def get_current_date(location: Optional[str] = None) -> Dict[str, Any]:
    """Calculate the current calendar date, day of week, and timezone metadata for a given location or local system."""
    clean_loc = None
    if location is not None:
        loc_str = str(location).strip()
        if loc_str and loc_str.lower() not in ("null", "none", "undefined", "local", "here", "current"):
            clean_loc = loc_str

    resolved_tz_str = resolve_timezone(clean_loc)
    try:
        tz = zoneinfo.ZoneInfo(resolved_tz_str)
    except Exception:
        tz = zoneinfo.ZoneInfo("UTC")
        resolved_tz_str = "UTC"

    now = datetime.now(tz)
    return {
        "location": clean_loc or "Local System",
        "resolved_timezone": resolved_tz_str,
        "current_date": now.strftime("%A, %B %d, %Y"),
        "iso_date": now.strftime("%Y-%m-%d"),
        "day_of_week": now.strftime("%A"),
        "year": now.year,
        "month": now.strftime("%B"),
        "day": now.day,
        "timezone_abbreviation": now.strftime("%Z"),
        "utc_offset": now.strftime("%z"),
        "iso_timestamp": now.isoformat()
    }
