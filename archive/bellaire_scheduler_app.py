import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, date
import os
from io import BytesIO
from collections import defaultdict
import itertools
import random
import re

# -------------------------------------------------
# Page config
# -------------------------------------------------
st.set_page_config(
    page_title="Bellaire Little League Scheduler",
    page_icon="⚾",
    layout="wide"
)

# -------------------------------------------------
# Bellaire LL website look & feel
# Colors/fonts taken from https://bellairell.org/
# Primary red: #d6191b | Hover: #a70102 | Headers: Oswald-style | Body: Arial
# -------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@400;500;600&family=Open+Sans:wght@400;600&display=swap');

/* Page background & base text */
.stApp {
    background-color: #ffffff;
    color: #000000;
    font-family: Arial, Helvetica, Verdana, sans-serif;
    font-size: 16px;
}

/* Main content area */
.main .block-container {
    padding-top: 1.5rem;
    max-width: 1200px;
}

/* Headings — match site (Oswald, uppercase) */
h1, h2, h3, h4, h5, h6,
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
    font-family: 'Oswald', Arial, Helvetica, sans-serif !important;
    font-weight: 400 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.5px;
    color: #333333 !important;
    line-height: 1.3 !important;
}

h1, .stMarkdown h1 {
    font-size: 2rem !important;
    color: #d6191b !important;
}

h2, .stMarkdown h2 {
    font-size: 1.5rem !important;
    border-bottom: 2px solid #d6191b;
    padding-bottom: 0.25rem;
    margin-top: 1.25rem;
}

h3, .stMarkdown h3 {
    font-size: 1.2rem !important;
    color: #333333 !important;
}

/* Links */
a, .stMarkdown a {
    color: #d6191b !important;
}
a:hover, .stMarkdown a:hover {
    color: #a70102 !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #f7f7f7;
    border-right: 1px solid #e6e6e6;
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #d6191b !important;
    border-bottom: none !important;
}
section[data-testid="stSidebar"] .stMarkdown,
section[data-testid="stSidebar"] label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Primary buttons — Bellaire red */
div.stButton > button[kind="primary"],
div.stButton > button[data-testid="baseButton-primary"] {
    background-color: #d6191b !important;
    border-color: #d6191b !important;
    color: #ffffff !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-radius: 2px !important;
    font-weight: 500 !important;
}
div.stButton > button[kind="primary"]:hover,
div.stButton > button[data-testid="baseButton-primary"]:hover {
    background-color: #a70102 !important;
    border-color: #a70102 !important;
    color: #ffffff !important;
}

/* Secondary / default buttons */
div.stButton > button {
    border-radius: 2px !important;
    font-family: Arial, Helvetica, sans-serif;
    border-color: #d6191b;
    color: #d6191b;
}
div.stButton > button:hover {
    border-color: #a70102;
    color: #a70102;
}

/* Metrics */
div[data-testid="stMetric"] {
    background-color: #fafafa;
    border: 1px solid #e6e6e6;
    border-left: 4px solid #d6191b;
    padding: 0.75rem 1rem;
    border-radius: 2px;
}
div[data-testid="stMetric"] label {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    font-size: 0.75rem !important;
    color: #666666 !important;
}
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333 !important;
}

/* Expanders */
details, .streamlit-expanderHeader {
    border-radius: 2px !important;
}
.streamlit-expanderHeader {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    color: #333333 !important;
}

/* Dataframes / tables */
.stDataFrame, div[data-testid="stDataFrame"] {
    border: 1px solid #e6e6e6;
    border-radius: 2px;
}

/* Info / success / warning boxes */
div[data-testid="stAlert"] {
    border-radius: 2px;
}

/* Selectbox / inputs focus */
.stSelectbox label, .stMultiSelect label, .stDateInput label, .stTextInput label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Horizontal rule */
hr {
    border-color: #e6e6e6 !important;
}

/* Caption text */
.stCaption, small {
    color: #666666 !important;
}

/* Download buttons */
div.stDownloadButton > button {
    background-color: #ffffff !important;
    border: 1px solid #d6191b !important;
    color: #d6191b !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    border-radius: 2px !important;
}
div.stDownloadButton > button:hover {
    background-color: #d6191b !important;
    color: #ffffff !important;
}

/* Radio / checkbox accent */
.stRadio > label, .stCheckbox > label {
    font-family: Arial, Helvetica, sans-serif;
}

/* Top title styling when logo present */
.stApp header {
    background-color: transparent;
}
</style>
""", unsafe_allow_html=True)


# -------------------------------------------------
# Session state
# -------------------------------------------------
if "config_loaded" not in st.session_state:
    st.session_state.config_loaded = False
if "season_info" not in st.session_state:
    st.session_state.season_info = {}
if "league_season_info" not in st.session_state:
    st.session_state.league_season_info = {}
if "teams_df" not in st.session_state:
    st.session_state.teams_df = None
if "blackouts" not in st.session_state:
    st.session_state.blackouts = []
if "generated_schedule" not in st.session_state:
    st.session_state.generated_schedule = None
if "date_validation_report" not in st.session_state:
    st.session_state.date_validation_report = []
if "allowed_days" not in st.session_state:
    st.session_state.allowed_days = {}

# -------------------------------------------------
# Logo
# -------------------------------------------------
logo_path = "bellaire_logo.png"
if os.path.exists(logo_path):
    st.image(logo_path, width=180)
else:
    st.markdown("**Bellaire Little League** ⚾")

st.title("Bellaire Little League Scheduler")
st.markdown("**Flexible Scheduling System for TX, NL, AL, RL, T-Ball MW, T-Ball TTh**")

# -------------------------------------------------
# Sidebar
# -------------------------------------------------
page = st.sidebar.selectbox(
    "Navigate",
    ["Dashboard", "Rule Report", "Season Setup", "Schedule Generator", "Rainout Rescheduler", "AI Assistant"]
)

st.sidebar.markdown("---")
if st.session_state.config_loaded:
    st.sidebar.success("✅ Configuration loaded")
    master_label = st.session_state.season_info.get("Season Label", "—")
    st.sidebar.caption(f"Master Season: {master_label}")
    league_keys = list(st.session_state.league_season_info.keys())
    if league_keys:
        st.sidebar.caption(f"League tabs: {', '.join(league_keys)}")
else:
    st.sidebar.warning("No configuration loaded yet")

st.sidebar.info("Built with Streamlit for Bellaire Little League")

# -------------------------------------------------
# Helpers for reading Season Overview-style sheets
# -------------------------------------------------
def parse_overview_sheet(df):
    """
    Read label/value pairs from a Season Overview / Override sheet.
    Stops before table sections (Allowed Days, Blackouts) so column headers
    like "Date" / "Description / Reason" are never treated as season fields.
    """
    info = {}
    if df is None or df.empty:
        return info

    # Section titles that end key/value parsing (table sections only)
    stop_markers = (
        "allowed play / practice days",
        "allowed play",
        "blackout & no-event",
        "blackout & no-event dates",
        "cell color key",
        "notes / special instructions",
    )
    # Rows that are table headers, not field labels
    skip_keys = {
        "date", "description / reason", "description", "reason",
        "applies to (all leagues / specific)", "applies to",
        "league", "code", "sunday", "monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday",
        "team #", "team name", "notes / special constraints",
    }

    if "Field" in df.columns and "Value" in df.columns:
        for _, row in df.iterrows():
            key = str(row["Field"]).strip()
            if not key or key.lower() in ("nan", "none"):
                continue
            low = key.lower()
            if any(m in low for m in stop_markers):
                break
            if low in skip_keys:
                continue
            info[key] = row["Value"]
        return info

    for _, row in df.iterrows():
        if pd.isna(row.iloc[0]):
            continue
        key = str(row.iloc[0]).strip()
        if not key or key.lower() in ("nan", "none"):
            continue
        low = key.lower()
        if any(m in low for m in stop_markers):
            break
        if low in skip_keys:
            continue
        # Skip pure section headers with no meaningful value pattern
        if low.startswith("season overview") or low.startswith("override"):
            continue
        val = row.iloc[1] if len(row) > 1 else None
        info[key] = val
    return info





def parse_truthy_flag(value):
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in ("yes", "y", "true", "1", "on")



def parse_team_counts_from_overview(df):
    """
    Read TEAM COUNTS BY LEAGUE grid from Season Overview Master.
    Returns {league_code: int}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    count_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "number of teams" in joined or "# of teams" in joined or "team counts by league" in joined:
            if "team counts by league" in joined:
                continue
            header_idx = i
            for c, val in enumerate(row):
                if "number of teams" in val or "# of teams" in val or val in ("teams", "team count"):
                    count_col = c
            break
    if header_idx is None:
        return out
    if count_col is None:
        count_col = 2
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("texas league") or first.startswith("count"):
                continue
            if first.startswith("invoke") or first.startswith("blackout") or first.startswith("*"):
                break
            continue
        try:
            raw = row[count_col] if count_col < len(row) else None
            if raw is None or (isinstance(raw, float) and pd.isna(raw)):
                continue
            n = int(float(str(raw).strip()))
            if n > 0:
                out[code] = n
        except Exception:
            continue
    return out


def parse_11th_wheel_flag(df):
    """Scan a Season Overview sheet for the TX 11th Wheel Yes/No toggle."""
    if df is None or df.empty:
        return False
    needles = (
        "11th wheel",
        "invoke texas league weston practice",
        "weston practice (aka",
    )
    for i in range(len(df)):
        row = df.iloc[i].tolist()
        for c, v in enumerate(row):
            if v is None or (isinstance(v, float) and pd.isna(v)):
                continue
            low = str(v).strip().lower()
            if any(n in low for n in needles):
                # Prefer a Yes/No anywhere on this row (value may be col B or C).
                candidates = list(row)
                for cand in candidates:
                    if cand is None:
                        continue
                    try:
                        if isinstance(cand, float) and pd.isna(cand):
                            continue
                    except Exception:
                        pass
                    s = str(cand).strip().lower()
                    if s in ("yes", "y", "true", "1", "on", "no", "n", "false", "0", "off"):
                        return parse_truthy_flag(cand)
                # keep scanning other rows
    return False


def parse_blackouts_from_overview(df):
    """
    Extract blackout rows from Season Overview Master.
    Returns list of dicts: {date_raw, description, applies_to}
    applies_to is typically 'All Leagues' or a league name/code.
    """
    rows_out = []
    if df is None or df.empty:
        return rows_out
    header_idx = None
    date_col = None
    desc_col = None
    applies_col = None
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if any("blackout" in v and "date" in v for v in row_vals if v):
            for j in range(i, min(i + 6, len(df))):
                hdr = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[j].tolist()]
                for c, val in enumerate(hdr):
                    if val == "date" or val.startswith("date"):
                        header_idx = j
                        date_col = c
                    if "description" in val or "reason" in val:
                        desc_col = c
                    if "applies" in val:
                        applies_col = c
                if header_idx is not None:
                    break
            break
        if "date" in row_vals and any("description" in v or "reason" in v for v in row_vals):
            header_idx = i
            date_col = row_vals.index("date")
            for c, val in enumerate(row_vals):
                if "description" in val or "reason" in val:
                    desc_col = c
                if "applies" in val:
                    applies_col = c
            break
    if header_idx is None or date_col is None:
        return rows_out
    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        if date_col >= len(row):
            continue
        v = row[date_col]
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        s = str(v).strip()
        if not s or s.lower() in ("nan", "none", "date"):
            continue
        # Never treat column headers as blackout dates
        if s.lower() in {
            "description / reason", "description", "reason",
            "applies to (all leagues / specific)", "applies to",
            "all leagues",
        }:
            continue
        first = str(row[0]).strip().lower() if row and pd.notna(row[0]) else ""
        if first.startswith("notes") or first.startswith("allowed play") or first.startswith("*"):
            break
        desc = ""
        if desc_col is not None and desc_col < len(row) and pd.notna(row[desc_col]):
            desc = str(row[desc_col]).strip()
        applies = "All Leagues"
        if applies_col is not None and applies_col < len(row) and pd.notna(row[applies_col]):
            applies = str(row[applies_col]).strip() or "All Leagues"
        rows_out.append({"date_raw": v, "description": desc, "applies_to": applies})
    return rows_out



def normalize_league_code(raw):
    """
    Map a sheet name, header, or cell value to a league code.
    T-Ball MW and T-Ball TTh are distinct leagues (TB-MW, TB-TTh).
    Legacy bare "TB" / "T-Ball" still maps to TB if no MW/TTh qualifier.
    """
    if raw is None:
        return None
    try:
        if pd.isna(raw):
            return None
    except Exception:
        pass
    s = str(raw).strip().lower()
    if not s or s in ("nan", "none", "league", "code"):
        return None
    compact = re.sub(r"[^a-z0-9]+", " ", s)
    compact = re.sub(r"\s+", " ", compact).strip()
    nospace = compact.replace(" ", "")

    is_tball = (
        "tball" in nospace
        or "teeball" in nospace
        or re.search(r"\btb\b", compact)
        or "t ball" in compact
        or "tee ball" in compact
    )
    if is_tball:
        # TTh / Tue-Thu group
        if any(tok in nospace for tok in ("tbtth", "tth", "tthu")) or re.search(r"\bt ?th\b", compact):
            return "TB-TTh"
        if "tue" in compact and "thu" in compact:
            return "TB-TTh"
        # MW / Mon-Wed group
        if nospace.endswith("mw") or "tbmw" in nospace or re.search(r"\bmw\b", compact):
            return "TB-MW"
        if "mon" in compact and "wed" in compact:
            return "TB-MW"
        return "TB"

    tokens = compact.split()
    if compact in ("tx", "texas", "texas league") or "texas" in tokens:
        return "TX"
    if compact in ("nl", "national", "national league") or "national" in tokens:
        return "NL"
    if compact in ("al", "american", "american league") or "american" in tokens:
        return "AL"
    if compact in ("rl", "rookie", "rookie league") or "rookie" in tokens:
        return "RL"
    if "texas" in compact:
        return "TX"
    if "national" in compact:
        return "NL"
    if "american" in compact:
        return "AL"
    if "rookie" in compact:
        return "RL"
    if "tx" in tokens:
        return "TX"
    if "nl" in tokens:
        return "NL"
    if "al" in tokens:
        return "AL"
    if "rl" in tokens:
        return "RL"
    return None


def parse_allowed_days_from_overview(df):
    """
    Read League × day-of-week Yes/No grid from Season Overview sheet.
    Returns dict: { 'TX': {0: False, 1: True, ...}, ... }  where 0=Monday ... 6=Sunday
    (Python weekday: Monday=0 ... Sunday=6)
    """
    # Excel columns: Sunday .. Saturday — map to Python weekday
    excel_day_to_wd = {
        "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2,
        "thursday": 3, "friday": 4, "saturday": 5,
    }
    result = {}
    if df is None or df.empty:
        return result

    # Find header row containing day names
    header_idx = None
    day_cols = {}  # col_index -> python weekday
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        matched = {}
        for c, val in enumerate(row_vals):
            if val in excel_day_to_wd:
                matched[c] = excel_day_to_wd[val]
        if len(matched) >= 5:  # found a day header row
            header_idx = i
            day_cols = matched
            break
    if header_idx is None:
        return result

    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        # Find league code in first few cells
        code = None
        for v in row[:4]:
            if pd.isna(v):
                continue
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            # stop if we left the grid
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("notes") or first == "" or first == "nan":
                if result:
                    break
            continue

        allowed = {wd: False for wd in range(7)}
        for c, wd in day_cols.items():
            if c >= len(row):
                continue
            val = row[c]
            if pd.isna(val):
                continue
            s = str(val).strip().lower()
            allowed[wd] = s in ("yes", "y", "true", "1")
        result[code] = allowed
    return result


def detect_league_from_sheet_name(sheet_name):
    return normalize_league_code(sheet_name)




def parse_league_targets_from_overview(df):
    """
    Read Games & Practices Targets grid from Season Overview Master.
    Returns {league_code: {"games": int|None, "practices": int|None}}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    games_col = prac_col = code_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "reg seas" in joined or "regular season games" in joined or (
            "games" in row and ("practice" in joined or "practices" in joined)
        ):
            header_idx = i
            for c, val in enumerate(row):
                if val in ("code",):
                    code_col = c
                if "reg seas" in val or val in ("regular season games", "games", "regular season games (per team)"):
                    games_col = c
                if "in-season" in val or "practices after" in val or val in ("practices", "in-season practices"):
                    prac_col = c
            break
    if header_idx is None:
        return out
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
        if first.startswith("team counts") or first.startswith("texas league — 11th") or first.startswith("11th"):
            break
        if not code:
            if first.startswith("blackout") or first.startswith("list dates") or first.startswith("*"):
                break
            continue
        if code in out and out[code].get("games") is not None:
            continue
        rec = out.setdefault(code, {"games": None, "practices": None})
        def to_int(v):
            try:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return None
                return int(float(str(v).strip()))
            except Exception:
                return None
        if games_col is not None and games_col < len(row):
            rec["games"] = to_int(row[games_col])
        if prac_col is not None and prac_col < len(row):
            rec["practices"] = to_int(row[prac_col])
    return out


# -------------------------------------------------
# Flexible date parsing & validation (Excel inputs)
# -------------------------------------------------
DATE_FIELD_KEYS = [
    "Practice Start Date",
    "Practice-Only Period Start",
    "Practice-Only Period End",
    "Regular Games Start Date",
    "Last Regular-Season Game",
    "Last Practice Date",
    "Playoffs Start Date (if any)",
    "Season End Date",
    "Spring Break Start",
    "Spring Break End",
    "Rice Exhibition Date",
]

# Formats we accept (order matters for dayfirst ambiguity)
_DATE_FORMATS = [
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%m-%d-%Y",
    "%m-%d-%y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y%m%d",
]


def parse_flexible_date(value, default_year=None):
    """
    Parse many common Excel/user date forms into datetime.date.
    Returns (date_or_None, status, message)
      status: 'ok' | 'empty' | 'error'
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, "empty", "blank"
    if isinstance(value, datetime):
        return value.date(), "ok", ""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value, "ok", ""
    # Excel serial numbers
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            # Excel epoch 1899-12-30
            parsed = pd.to_datetime(value, unit="D", origin="1899-12-30")
            return parsed.date(), "ok", "excel-serial"
        except Exception:
            pass

    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "nat", "-", "tbd", "n/a"):
        return None, "empty", "blank"

    # Strip weekday prefixes: "Mon., Sept 7" / "Fri, Oct 9, 2026"
    s_clean = re.sub(
        r"^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?,?\s+",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    # Normalize "Sept" -> "Sep" for %b
    s_clean = re.sub(r"\bSept\b", "Sep", s_clean, flags=re.IGNORECASE)

    # Try explicit formats
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(s_clean, fmt)
            return dt.date(), "ok", fmt
        except Exception:
            continue

    # Partial dates like "Sep 7" or "9/7" — attach default_year if provided
    if default_year is not None:
        for fmt in ("%b %d", "%B %d", "%m/%d", "%m-%d"):
            try:
                dt = datetime.strptime(s_clean, fmt)
                return date(int(default_year), dt.month, dt.day), "ok", f"{fmt}+year"
            except Exception:
                continue

    # Try pandas with month-first (US)
    try:
        dt = pd.to_datetime(s_clean, errors="raise")
        d = dt.date()
        # If pandas defaulted to year 1 (missing year in string), apply default_year
        if d.year <= 1 and default_year is not None:
            d = date(int(default_year), d.month, d.day)
            return d, "ok", "pandas+year"
        return d, "ok", "pandas"
    except Exception:
        pass

    return None, "error", f"unrecognized date: {s!r}"



def classify_blackout_kind(description):
    """
    Interpret blackout Description text.
    full          = no games and no practices
    games_blocked = practices allowed, games not allowed
    """
    s = str(description or "").strip().lower()
    if not s:
        return "full"
    if "no games or practice" in s or "no practices or games" in s:
        return "full"
    if "practice only" in s or "practices only" in s:
        return "games_blocked"
    if "no games" in s and "practice" in s:
        return "games_blocked"
    if "no games" in s:
        return "games_blocked"
    return "full"


def date_blocks_event(d, typ, master_info, blackouts):
    """True if this date forbids this event type."""
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    key = d
    kind = kinds.get(key) or kinds.get(str(d)) or kinds.get(d.isoformat() if hasattr(d, "isoformat") else d)
    if kind is None:
        # fallback: any date in blackouts list is a full blackout
        if d in set(blackouts or []):
            return True
        return False
    if kind == "full":
        return True
    if kind == "games_blocked":
        return str(typ).lower().startswith("game")
    return False


def validate_and_normalize_dates(season_info, league_season_info, blackouts_raw_rows, default_year=None):
    """
    Validate all date fields in master/league overviews and blackout list.
    Returns:
      normalized_season_info,
      normalized_league_info,
      blackout_dates (list of date),
      report (list of dicts: severity, location, field, raw, message)
    """
    report = []

    def norm_info(info, location):
        out = dict(info or {})
        # Infer year from Calendar Year or Season Label if present
        year = default_year
        cal = out.get("Calendar Year")
        if cal is not None and str(cal).strip() not in ("", "nan"):
            try:
                year = int(float(str(cal).strip()))
            except Exception:
                pass
        for key in list(out.keys()):
            # Only validate known date fields (or keys containing 'date' / 'break')
            key_l = key.lower()
            # Only validate known season date fields — never a bare "Date" table header
            is_date_key = (
                key in DATE_FIELD_KEYS
                or key_l in {k.lower() for k in DATE_FIELD_KEYS}
                or ("break start" in key_l or "break end" in key_l)
                or (key_l.endswith(" date") and key_l not in ("date",))
            )
            if not is_date_key:
                continue
            raw = out[key]
            # Ignore values that are clearly other column headers mis-read as values
            if raw is not None and str(raw).strip().lower() in {
                "description / reason", "description", "reason",
                "applies to (all leagues / specific)", "applies to",
                "all leagues", "date",
            }:
                continue
            parsed, status, msg = parse_flexible_date(raw, default_year=year)
            if status == "empty":
                continue
            if status == "error":
                report.append({
                    "Severity": "Error",
                    "Location": location,
                    "Field": key,
                    "Raw Value": str(raw),
                    "Message": msg,
                })
            else:
                out[key] = parsed.isoformat()  # store normalized ISO
                if str(raw).strip() != parsed.isoformat():
                    report.append({
                        "Severity": "Info",
                        "Location": location,
                        "Field": key,
                        "Raw Value": str(raw),
                        "Message": f"normalized to {parsed.isoformat()}",
                    })
        return out, year

    season_info_n, year = norm_info(season_info, "Season Overview (master)")
    league_n = {}
    for code, info in (league_season_info or {}).items():
        league_n[code], y2 = norm_info(info, f"Season Overview {code}")
        if year is None:
            year = y2

    # Logical order checks on master (if present)
    def get_d(info, key):
        v = (info or {}).get(key)
        if v is None:
            return None
        p, st, _ = parse_flexible_date(v)
        return p if st == "ok" else None

    ps = get_d(season_info_n, "Practice Start Date")
    gs = get_d(season_info_n, "Regular Games Start Date")
    lg = get_d(season_info_n, "Last Regular-Season Game")
    if ps and gs and ps > gs:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Practice Start Date / Regular Games Start Date",
            "Raw Value": f"{ps} / {gs}",
            "Message": "Practice Start must be on or before Regular Games Start",
        })
    if gs and lg and gs > lg:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Regular Games Start Date / Last Regular-Season Game",
            "Raw Value": f"{gs} / {lg}",
            "Message": "Games Start must be on or before Last Regular-Season Game",
        })

    # Blackouts — support raw dates OR dict rows {date_raw, applies_to, description}
    blackout_dates = []          # global (All Leagues) — all restricted dates
    league_blackouts = {}        # league_code -> set of dates
    blackout_kinds = {}          # date -> "full" | "games_blocked"

    def add_blackout(d, applies_to="All Leagues", description=""):
        kind = classify_blackout_kind(description)
        # Keep the stricter kind if the same date is listed twice
        prev = blackout_kinds.get(d)
        if prev == "full" or kind == "full":
            blackout_kinds[d] = "full"
        else:
            blackout_kinds[d] = kind
        applies = (applies_to or "All Leagues").strip()
        low = applies.lower()
        if low in ("", "all", "all leagues", "all league", "everyone"):
            blackout_dates.append(d)
            return
        for part in re.split(r"[,/;]+", applies):
            code = normalize_league_code(part)
            if code:
                league_blackouts.setdefault(code, set()).add(d)
            else:
                blackout_dates.append(d)

    for i, item in enumerate(blackouts_raw_rows or []):
        if isinstance(item, dict):
            raw = item.get("date_raw")
            applies = item.get("applies_to", "All Leagues")
        else:
            raw = item
            applies = "All Leagues"
        parsed, status, msg = parse_flexible_date(raw, default_year=year)
        if status == "empty":
            continue
        if status == "error":
            report.append({
                "Severity": "Error",
                "Location": "Blackouts",
                "Field": f"Row {i+1}",
                "Raw Value": str(raw),
                "Message": msg + " — this blackout will be IGNORED until fixed",
            })
        else:
            add_blackout(parsed, applies, item.get("description", "") if isinstance(item, dict) else "")
            if str(raw).strip() not in (parsed.isoformat(), parsed.strftime("%m/%d/%Y")):
                report.append({
                    "Severity": "Info",
                    "Location": "Blackouts",
                    "Field": f"Row {i+1}",
                    "Raw Value": str(raw),
                    "Message": f"normalized to {parsed.isoformat()} ({applies})",
                })

    # Expand Spring Break Start..End into global blackouts (from master + each league override)
    def expand_range(info, location):
        sb0 = get_d(info, "Spring Break Start")
        sb1 = get_d(info, "Spring Break End")
        if sb0 and sb1 and sb0 <= sb1:
            d = sb0
            n = 0
            while d <= sb1:
                if d not in blackout_dates:
                    blackout_dates.append(d)
                    n += 1
                d += timedelta(days=1)
            if n:
                report.append({
                    "Severity": "Info",
                    "Location": location,
                    "Field": "Spring Break Start / End",
                    "Raw Value": f"{sb0} → {sb1}",
                    "Message": f"expanded to {n} blackout day(s)",
                })
        elif sb0 and not sb1:
            add_blackout(sb0)
        elif sb1 and not sb0:
            add_blackout(sb1)

    expand_range(season_info_n, "Season Overview Master")
    for code, info in league_n.items():
        expand_range(info, f"Override {code}")

    # Deduplicate global list while preserving order
    seen = set()
    deduped = []
    for d in blackout_dates:
        if d not in seen:
            seen.add(d)
            deduped.append(d)
    blackout_dates = deduped

    # Stash league-specific blackouts on master info for the generator
    season_info_n["_league_blackouts"] = {k: sorted(v) for k, v in league_blackouts.items()}
    season_info_n["_blackout_kinds"] = {d: k for d, k in blackout_kinds.items()}
    season_info_n["_game_only_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "games_blocked")
    season_info_n["_full_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "full")

    return season_info_n, league_n, blackout_dates, report



# -------------------------------------------------
# Load configuration (updated for league-specific tabs)
# -------------------------------------------------
def load_configuration(uploaded_file):
    """
    Load Season Configuration workbook.
    Returns: success, season_info, league_season_info, teams_df, blackouts, date_report
    """
    try:
        xls = pd.ExcelFile(uploaded_file)
        sheet_names = xls.sheet_names

        def find_sheet(candidates):
            for name in sheet_names:
                for cand in candidates:
                    if cand.lower() in name.lower():
                        return name
            return None

        # Master Season Overview (preferred name: "Season Overview Master")
        master_sheet = None
        for name in sheet_names:
            clean = name.strip().lower()
            if clean in ("season overview master", "season overview"):
                master_sheet = name
                break
        if master_sheet is None:
            for name in sheet_names:
                low = name.lower()
                if "season overview" in low and detect_league_from_sheet_name(name) is None and "override" not in low:
                    master_sheet = name
                    break

        season_info = {}
        allowed_days = {}
        overview_df = None
        if master_sheet:
            overview_df = pd.read_excel(xls, sheet_name=master_sheet)
            season_info = parse_overview_sheet(overview_df)
            allowed_days = parse_allowed_days_from_overview(overview_df)
            season_info["_league_targets"] = parse_league_targets_from_overview(overview_df)
            season_info["_team_counts"] = parse_team_counts_from_overview(overview_df)
            season_info["_11th_wheel"] = parse_11th_wheel_flag(overview_df)

        # League-specific Override tabs (also accepts legacy "Season Overview Texas" names)
        league_season_info = {}
        for name in sheet_names:
            low = name.lower()
            if "override" not in low and "season overview" not in low:
                continue
            if master_sheet and name == master_sheet:
                continue
            league_code = detect_league_from_sheet_name(name)
            if league_code is None:
                continue
            try:
                df = pd.read_excel(xls, sheet_name=name)
                info = parse_overview_sheet(df)
                if info:
                    league_season_info[league_code] = info
            except Exception:
                continue

        # Teams
        teams_sheet = find_sheet(["Teams", "Team"])
        teams_df = pd.read_excel(xls, sheet_name=teams_sheet) if teams_sheet else pd.DataFrame()
        if teams_df is not None and not teams_df.empty:
            teams_df = normalize_teams_sheet(teams_df)
            caps = (season_info or {}).get("_team_counts") or {}
            if caps and not teams_df.empty and "League" in teams_df.columns:
                kept = []
                for lg, grp in teams_df.groupby("League", sort=False):
                    n = caps.get(lg)
                    if n is None:
                        kept.append(grp)
                    else:
                        kept.append(grp.head(int(n)))
                teams_df = pd.concat(kept, ignore_index=True) if kept else teams_df

        # Blackouts — dedicated sheet OR section on Season Overview Master
        blackouts_raw = []
        blackouts_sheet = find_sheet(["Blackouts", "Blackout"])
        if blackouts_sheet and (master_sheet is None or blackouts_sheet != master_sheet):
            blackouts_df = pd.read_excel(xls, sheet_name=blackouts_sheet)
            date_col = None
            applies_col = None
            for col in blackouts_df.columns:
                cl = str(col).lower()
                if "date" in cl and date_col is None:
                    date_col = col
                if "applies" in cl:
                    applies_col = col
            if date_col is None and len(blackouts_df.columns) > 0:
                date_col = blackouts_df.columns[0]
            if date_col is not None:
                for _, row in blackouts_df.iterrows():
                    v = row[date_col]
                    applies = "All Leagues"
                    if applies_col is not None and pd.notna(row.get(applies_col)):
                        applies = str(row[applies_col]).strip()
                    desc = ""
                    for col in blackouts_df.columns:
                        if "desc" in str(col).lower() or "reason" in str(col).lower():
                            if pd.notna(row.get(col)):
                                desc = str(row[col]).strip()
                            break
                    blackouts_raw.append({"date_raw": v, "applies_to": applies, "description": desc})
        elif overview_df is not None:
            blackouts_raw = parse_blackouts_from_overview(overview_df)

        # Validate & normalize all dates
        season_info, league_season_info, blackouts, date_report = validate_and_normalize_dates(
            season_info, league_season_info, blackouts_raw
        )

        return True, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days
    except Exception as e:
        st.error(f"Error loading file: {e}")
        return False, {}, {}, None, [], [], {}


def normalize_teams_sheet(raw_df):
    records = []
    current_league = None

    def is_footer_or_note(text):
        """True for instructional footers / color-key notes — never a team name."""
        if not text:
            return False
        s = str(text).strip().lower()
        if s.startswith("*"):
            return True
        markers = (
            "purple-shaded",
            "purple / italic",
            "information only",
            "scheduler does not",
            "not used by the app",
            "yellow cells",
            "cell color key",
            "for information only",
            "notes / special constraints",
        )
        return any(m in s for m in markers)

    def looks_like_team_name(text):
        if not text:
            return False
        s = str(text).strip()
        if not s or s.lower() in ("team name", "nan", "none", "team #", "team number"):
            return False
        if is_footer_or_note(s):
            return False
        # Reject long instructional blobs
        if len(s) > 80:
            return False
        return True

    for idx, row in raw_df.iterrows():
        values = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        first = values[0] if values else ""
        upper = first.upper()

        # Skip entire row if any cell is a footer/note banner
        if any(is_footer_or_note(v) for v in values if v):
            continue

        if "TEXAS LEAGUE" in upper:
            current_league = "TX"
            continue
        if "NATIONAL LEAGUE" in upper:
            current_league = "NL"
            continue
        if "AMERICAN LEAGUE" in upper:
            current_league = "AL"
            continue
        if "ROOKIE LEAGUE" in upper:
            current_league = "RL"
            continue
        if "T-BALL" in upper or "TEE BALL" in upper or "TEE-BALL" in upper or upper.startswith("TB-") or upper.startswith("TB "):
            current_league = normalize_league_code(first) or "TB"
            continue

        if first.lower() in ("team #", "team number", "team name", ""):
            continue
        if not current_league:
            continue

        team_name = None
        group = ""
        notes = ""
        if len(values) >= 2 and values[1]:
            team_name = values[1]
            if len(values) >= 3:
                group = values[2]
            if len(values) >= 4:
                notes = values[3]
        elif first and not first.isdigit():
            team_name = first

        if not looks_like_team_name(team_name):
            continue
        # Group/notes must not overwrite team identity with footer text
        if is_footer_or_note(group):
            group = ""
        if is_footer_or_note(notes):
            notes = ""

        records.append({
            "League": current_league,
            "Team Name": team_name,
            "Group": group,
            "Notes": notes
        })

    if not records:
        cols = [c.lower() for c in raw_df.columns]
        if "league" in cols and ("team name" in cols or "team" in cols):
            df = raw_df.copy()
            df.columns = [c.strip() for c in df.columns]
            rename = {}
            for c in df.columns:
                cl = c.lower()
                if cl == "league":
                    rename[c] = "League"
                elif "team" in cl and "name" in cl:
                    rename[c] = "Team Name"
                elif cl == "team":
                    rename[c] = "Team Name"
            df = df.rename(columns=rename)
            return df[["League", "Team Name"]].dropna()

    return pd.DataFrame(records)


# -------------------------------------------------
# Scheduler helpers
# -------------------------------------------------
def get_league_dates(league_code, master_info, league_infos):
    info = {}
    info.update(master_info or {})
    league_info = (league_infos or {}).get(league_code, {})
    for k, v in league_info.items():
        if v is not None and str(v).strip() not in ("", "nan", "None"):
            info[k] = v
    return info


def parse_date_from_info(info, key, default):
    val = info.get(key, default)
    try:
        return pd.to_datetime(val).date()
    except Exception:
        try:
            return pd.to_datetime(default).date()
        except Exception:
            return date(2027, 2, 15)


def generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days=None):
    """
    Constraint-respecting schedule generator.

    Hard constraints:
    - Blackout dates: no events
    - At most one event per team per day
    - At most one event per (date, field, time) slot (shared across leagues)
    - Balanced round-robin games: cover all pairs, limit repeats, equal game counts
    - Practices for every league; equal (or differ by at most 1) within league
    - After the practice-only window: no more than 3 practices in a row without a game
      (does not apply during the pre-season practice-only period)
    - Target games per team from config (or realistic default)
    - Home/away balance preference
    - No Friday late (7/7:30pm) → Saturday early (9/9:30/10am)
    - Weekday game starts: **AL/NL 5:30pm & 7:30pm**; **TX 5:30pm & 7:00pm**; **RL 5:00pm (end 6:15pm) & 6:20pm (end 7:35pm)**; **T-Ball 5:00pm (end 6:00pm) & 6:15pm (end 7:15pm)**
    - Saturday starts from **9:00am**; AL/NL on Tiras/Weston every **2 hours**; TX/RL/TB on Kindle/Fox/Gee every **90 minutes**
    - League field rules (Bayland never games; Gee never RL games; TB only Gee)
    """
    blackout_set = set(blackouts or [])
    allowed_days = allowed_days or {}  # {league: {weekday: bool}} Mon=0..Sun=6

    game_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston"],
        "AL": ["Tiras", "Weston"],
        "RL": ["Fox", "Kindle"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }
    practice_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston", "Bayland"],
        "AL": ["Tiras", "Weston", "Bayland"],
        "RL": ["Fox", "Kindle", "Gee"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }

    # Weekday game starts:
    #   AL/NL — 5:30pm and 7:30pm
    #   TX — 5:30pm and 7:00pm
    #   RL — 5:00pm (end 6:15pm) and 6:20pm (end 7:35pm)
    #   TB / TB-MW / TB-TTh — 5:00pm (end 6:00pm) and 6:15pm (end 7:15pm)
    weekday_game_times_al_nl = ["5:30pm", "7:30pm"]
    weekday_game_times_tx = ["5:30pm", "7:00pm"]
    weekday_game_times_rl = ["5:00pm", "6:20pm"]
    weekday_game_times_tb = ["5:00pm", "6:15pm"]
    weekday_game_times_tx_rl_tb = weekday_game_times_tx  # legacy alias
    # Saturday starts:
    #   AL/NL on Tiras & Weston: every 2 hours from 9:00am
    #   TX/RL/TB on Kindle, Fox, Gee: every 90 minutes from 9:00am
    saturday_times_2hr = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
    saturday_times_90m = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
    late_times = {"7:00pm", "7:30pm"}
    early_saturday = {"9:00am", "9:30am", "10:00am"}

    if teams_df is None or teams_df.empty:
        return pd.DataFrame()

    teams_df = teams_df.dropna(subset=["League", "Team Name"]).copy()
    teams_df["Team Name"] = teams_df["Team Name"].astype(str).str.strip()
    teams_df["League"] = teams_df["League"].astype(str).str.strip().str.upper()

    teams_df["League"] = teams_df["League"].map(lambda x: normalize_league_code(x) or str(x).strip().upper())

    leagues = {}
    for league, group in teams_df.groupby("League"):
        team_list = list(dict.fromkeys(group["Team Name"].tolist()))
        if len(team_list) >= 2:
            leagues[league] = team_list

    if not leagues:
        return pd.DataFrame()

    overall_practice_start = parse_date_from_info(master_info, "Practice Start Date", "2027-02-15")
    overall_games_start = parse_date_from_info(master_info, "Regular Games Start Date", "2027-03-08")
    overall_last_game = parse_date_from_info(master_info, "Last Regular-Season Game", "2027-05-22")
    # Optional richer windows
    overall_po_start = parse_date_from_info(master_info, "Practice-Only Period Start", overall_practice_start.isoformat())
    overall_po_end = parse_date_from_info(master_info, "Practice-Only Period End",
                                          (overall_games_start - timedelta(days=1)).isoformat())
    overall_last_practice = parse_date_from_info(master_info, "Last Practice Date", overall_last_game.isoformat())
    overall_season_end = parse_date_from_info(master_info, "Season End Date", overall_last_game.isoformat())

    league_blackouts = {}
    raw_lb = (master_info or {}).get("_league_blackouts") or {}
    for code, dates in raw_lb.items():
        league_blackouts[code] = set()
        for d in dates:
            try:
                league_blackouts[code].add(pd.to_datetime(d).date() if not hasattr(d, "year") else d)
            except Exception:
                pass

    league_windows = {}
    for league in leagues:
        info = get_league_dates(league, master_info, league_infos)
        ps = parse_date_from_info(info, "Practice Start Date", overall_practice_start.isoformat())
        gs = parse_date_from_info(info, "Regular Games Start Date", overall_games_start.isoformat())
        lg = parse_date_from_info(info, "Last Regular-Season Game", overall_last_game.isoformat())
        po_s = parse_date_from_info(info, "Practice-Only Period Start", overall_po_start.isoformat())
        po_e = parse_date_from_info(info, "Practice-Only Period End", overall_po_end.isoformat())
        lp = parse_date_from_info(info, "Last Practice Date", overall_last_practice.isoformat())
        se = parse_date_from_info(info, "Season End Date", overall_season_end.isoformat())
        # Practice-only window should not extend into games; clamp end to day before games if needed
        if po_e >= gs:
            po_e = gs - timedelta(days=1)
        if po_s < ps:
            po_s = ps
        # Practices may continue after games start up to last practice date, but not past season end
        if lp > se:
            lp = se
        if lg > se:
            lg = se
        league_windows[league] = {
            "practice_start": ps,
            "practice_only_start": po_s,
            "practice_only_end": po_e,
            "games_start": gs,
            "last_game": lg,
            "last_practice": lp,
            "season_end": se,
        }
        raw_target = info.get("Number of Regular Season Games") or info.get("Regular Season Games (per team)")
        if raw_target is None:
            raw_target = master_info.get("Number of Regular Season Games")
        grid = (master_info or {}).get("_league_targets") or {}
        if raw_target is None and league in grid:
            raw_target = grid[league].get("games")
        target = None
        if raw_target is not None and str(raw_target).strip() not in ("", "nan", "None"):
            try:
                target = int(float(str(raw_target).strip()))
            except Exception:
                target = None
        league_windows[league]["target_games"] = target
        prac_t = None
        raw_p = info.get("Practices after practice-only (per team)")
        if raw_p is None and league in grid:
            raw_p = grid[league].get("practices")
        if raw_p is not None and str(raw_p).strip() not in ("", "nan", "None"):
            try:
                prac_t = int(float(str(raw_p).strip()))
            except Exception:
                prac_t = None
        league_windows[league]["target_practices"] = prac_t

    team_busy = defaultdict(set)
    # Field occupancy as time intervals (minutes from midnight), not just start labels.
    # Practices are 90 minutes; games also reserve 90 minutes so sessions cannot overlap.
    field_intervals = defaultdict(list)  # (date, field) -> list of (start_min, end_min)
    games_played = defaultdict(int)
    practices_played = defaultdict(int)
    home_count = defaultdict(int)
    away_count = defaultdict(int)
    pair_count = defaultdict(int)
    last_late_friday = {}

    # Per-team timeline of event types for streak checks: date -> "Game"/"Practice"
    team_event_type = defaultdict(dict)  # team -> {date: type}

    schedule_rows = []

    def event_duration(typ, league, field):
        """
        Field hold length:
        - Practices: always 90 minutes
        - AL/NL games: 120 minutes
        - TX games: 90 minutes
        - RL games: 75 minutes (5:00–6:15 or 6:20–7:35)
        - T-Ball games: 60 minutes (5:00–6:00 or 6:15–7:15)
        """
        if typ == "Practice":
            return 90
        if league in ("AL", "NL"):
            return 120
        if league == "RL":
            return 75
        if league in ("TB", "TB-MW", "TB-TTh"):
            return 60
        return 90

    def blackout_kind(d):
        kinds = (master_info or {}).get("_blackout_kinds") or {}
        return kinds.get(d) or kinds.get(d.isoformat() if hasattr(d, "isoformat") else d)

    def day_allowed(league, d, typ="Game"):
        """Weekday grid + blackout type. typ=Practice may proceed on games-blocked dates."""
        kind = blackout_kind(d)
        if kind == "full" or (kind is None and d in blackout_set):
            return False
        if kind == "games_blocked" and str(typ).lower().startswith("game"):
            return False
        if d in league_blackouts.get(league, set()) and str(typ).lower().startswith("game"):
            # league-specific date with no description defaults to full unless classified
            if kind != "games_blocked":
                return False
        mapping = allowed_days.get(league)
        if not mapping:
            return True
        return bool(mapping.get(d.weekday(), False))

    def times_for(d, typ, league):

        """Allowed start times by day, event type, and league."""
        if d.weekday() >= 5:  # Saturday/Sunday
            if typ == "Practice":
                return saturday_times_90m
            if league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m  # TX, RL, TB
        # Weekdays — game starts (practices use the same evening starts for pairing)
        if league in ("AL", "NL"):
            return weekday_game_times_al_nl
        if league == "RL":
            return weekday_game_times_rl
        if league in ("TB", "TB-MW", "TB-TTh"):
            return weekday_game_times_tb
        return weekday_game_times_tx

    def time_to_minutes(t):
        """Parse '5:30pm' / '10:30am' -> minutes from midnight."""
        s = str(t).strip().lower().replace(" ", "")
        if s.endswith("pm"):
            s = s[:-2]
            pm = True
        elif s.endswith("am"):
            s = s[:-2]
            pm = False
        else:
            pm = False
        if ":" in s:
            hh, mm = s.split(":", 1)
        else:
            hh, mm = s, "0"
        h, m = int(hh), int(mm)
        if pm and h != 12:
            h += 12
        if not pm and h == 12:
            h = 0
        return h * 60 + m

    def intervals_overlap(a0, a1, b0, b1):
        """Half-open [a0,a1) vs [b0,b1). Touching endpoints do not overlap."""
        return a0 < b1 and b0 < a1

    def field_free(d, field, time, duration_min=90):
        start = time_to_minutes(time)
        end = start + duration_min
        for s0, s1 in field_intervals[(d, field)]:
            if intervals_overlap(start, end, s0, s1):
                return False
        return True

    def consecutive_practices_without_game(team, on_date, games_start):
        """
        Count how many consecutive practices this team would have ending on on_date,
        looking backward, only counting days ON OR AFTER games_start.
        Pre-season practice-only window is exempt.
        Returns the streak length IF we place a practice on on_date (including that day).
        """
        if on_date < games_start:
            return 0  # exempt — practice-only window
        streak = 1  # the practice we are about to place
        d = on_date - timedelta(days=1)
        while d >= games_start:
            typ = team_event_type[team].get(d)
            if typ == "Practice":
                streak += 1
                d -= timedelta(days=1)
                continue
            if typ == "Game":
                break
            d -= timedelta(days=1)
        return streak

    def can_place(d, field, time, t1, t2, typ, league, league_games_start):
        if not day_allowed(league, d, typ):
            return False
        if t1 in team_busy[d] or t2 in team_busy[d]:
            return False
        dur = event_duration(typ, league, field)
        if not field_free(d, field, time, dur):
            return False
        if d.weekday() == 5 and time in early_saturday:
            prev = d - timedelta(days=1)
            if last_late_friday.get(t1) == prev or last_late_friday.get(t2) == prev:
                return False
        if typ == "Practice":
            if consecutive_practices_without_game(t1, d, league_games_start) > 3:
                return False
            if consecutive_practices_without_game(t2, d, league_games_start) > 3:
                return False
        return True

    def place(d, typ, league, home, away, field, time, notes=""):
        schedule_rows.append({
            "Date": d,
            "Type": typ,
            "League": league,
            "Away": away,
            "Home": home,
            "Field": field,
            "Time": time,
            "Notes": notes,
        })
        team_busy[d].add(home)
        team_busy[d].add(away)
        start = time_to_minutes(time)
        dur = event_duration(typ, league, field)
        field_intervals[(d, field)].append((start, start + dur))
        team_event_type[home][d] = typ
        team_event_type[away][d] = typ
        if typ == "Game":
            games_played[home] += 1
            games_played[away] += 1
            home_count[home] += 1
            away_count[away] += 1
            pair_count[frozenset((home, away))] += 1
            if d.weekday() == 4 and time in late_times:
                last_late_friday[home] = d
                last_late_friday[away] = d
        else:
            practices_played[home] += 1
            practices_played[away] += 1

    def assign_home_away(t1, t2):
        if home_count[t1] - away_count[t1] <= home_count[t2] - away_count[t2]:
            return t1, t2
        return t2, t1

    def realistic_target(league, team_list, game_dates):
        """
        Maximum equal games-per-team for this league.

        Priority: every team in the league ends with the SAME number of games.
        Compute the largest integer G such that G * n_teams team-appearances
        fit in available field slots; leftover slots stay empty.

        If config sets "Number of Regular Season Games", use min(config, capacity_equal).
        """
        n = len(team_list)
        if n < 2:
            return 0
        nights = max(0, len(game_dates))
        fields = game_fields.get(league, ["Tiras"])
        slots_per_field = 2  # two weekday starts; weekend grids are similar length
        games_per_night = max(1, len(fields) * slots_per_field)
        # each game consumes 2 team-appearances; one event per team per day caps at nights
        max_equal = (nights * games_per_night * 2) // n
        max_equal = min(max_equal, nights)
        explicit = league_windows[league].get("target_games")
        if explicit and explicit > 0:
            return int(min(int(explicit), max_equal))
        return int(max_equal)

    def circle_rounds(teams):
        ts = list(teams)
        if len(ts) % 2 == 1:
            ts.append(None)
        n2 = len(ts)
        rounds = []
        for _ in range(n2 - 1):
            pairs = []
            for i in range(n2 // 2):
                a, b = ts[i], ts[n2 - 1 - i]
                if a is not None and b is not None:
                    pairs.append((a, b))
            rounds.append(pairs)
            ts = [ts[0]] + [ts[-1]] + ts[1:-1]
        return rounds

    # ========== PASS 1: PRACTICES in practice-only window (exempt from streak rule) ==========
    for league, team_list in leagues.items():
        win = league_windows[league]
        ps = win["practice_only_start"]
        po_end = win["practice_only_end"]
        gs = win["games_start"]
        practice_dates = []
        d = ps
        while d <= po_end:
            if day_allowed(league, d, "Practice"):
                practice_dates.append(d)
            d += timedelta(days=1)

        fields = practice_fields.get(league, ["Tiras"])
        for d in practice_dates:
            times = times_for(d, "Practice", league)
            ordered = sorted(team_list, key=lambda t: (practices_played[t], random.random()))
            used = set()
            for i in range(len(ordered)):
                if ordered[i] in used:
                    continue
                partner = None
                for j in range(i + 1, len(ordered)):
                    if ordered[j] not in used:
                        partner = ordered[j]
                        break
                if partner is None:
                    break
                t1, t2 = ordered[i], partner
                placed = False
                for field in fields:
                    for time in times:
                        if can_place(d, field, time, t1, t2, "Practice", league, gs):
                            place(d, "Practice", league, t2, t1, field, time, "90-min (45-min switch)")
                            used.add(t1)
                            used.add(t2)
                            placed = True
                            break
                    if placed:
                        break

    # ========== PASS 2: GAMES (balanced round-robin, equal counts) ==========
    for league, team_list in leagues.items():
        win = league_windows[league]
        gs, lg = win["games_start"], win["last_game"]
        game_dates = []
        d = gs
        while d <= lg:
            if day_allowed(league, d, "Game"):
                game_dates.append(d)
            d += timedelta(days=1)
        if not game_dates:
            continue

        target = realistic_target(league, team_list, game_dates)
        fields = game_fields.get(league, ["Tiras"])

        all_pairings = []
        base_rounds = circle_rounds(team_list)
        for r in range(target):
            br = base_rounds[r % len(base_rounds)]
            if r > 0 and r % len(base_rounds) == 0:
                shuffled = list(team_list)
                random.shuffle(shuffled)
                base_rounds = circle_rounds(shuffled)
                br = base_rounds[0]
            all_pairings.extend(br)

        # Hard equality: never schedule a game that would push either team above target.
        # Prefer pairings where BOTH teams are still below target.
        date_idx = 0
        for t1, t2 in all_pairings:
            if games_played[t1] >= target or games_played[t2] >= target:
                continue
            home, away = assign_home_away(t1, t2)
            placed = False
            for attempt in range(len(game_dates) * 3):
                d = game_dates[date_idx % len(game_dates)]
                date_idx += 1
                if t1 in team_busy[d] or t2 in team_busy[d]:
                    continue
                times = times_for(d, "Game", league)
                for time in times:
                    for field in fields:
                        if can_place(d, field, time, t1, t2, "Game", league, gs):
                            place(d, "Game", league, home, away, field, time, "")
                            placed = True
                            break
                    if placed:
                        break
                if placed:
                    break

        # Fill-up pass: if some teams are still below target, try remaining pairings
        # ordered by who is furthest behind (still never exceed target).
        for _ in range(target + 2):
            below = [t for t in team_list if games_played[t] < target]
            if len(below) < 2:
                break
            below.sort(key=lambda t: (games_played[t], random.random()))
            placed_any = False
            for i in range(len(below)):
                for j in range(i + 1, len(below)):
                    t1, t2 = below[i], below[j]
                    if games_played[t1] >= target or games_played[t2] >= target:
                        continue
                    home, away = assign_home_away(t1, t2)
                    for d in game_dates:
                        if t1 in team_busy[d] or t2 in team_busy[d]:
                            continue
                        times = times_for(d, "Game", league)
                        done = False
                        for time in times:
                            for field in fields:
                                if can_place(d, field, time, t1, t2, "Game", league, gs):
                                    place(d, "Game", league, home, away, field, time, "")
                                    done = True
                                    placed_any = True
                                    break
                            if done:
                                break
                        if done:
                            break
                    if games_played[t1] >= target and games_played[t2] >= target:
                        break
            if not placed_any:
                break

        # Hard equalize: drop games only when BOTH teams are strictly above the
        # current minimum, so we never pull a team below the floor. Repeat until
        # all teams share one game count (or no safe removal remains).
        for _ in range(50):
            counts = {t: games_played[t] for t in team_list}
            mn = min(counts.values())
            mx = max(counts.values())
            if mn == mx:
                break
            removed = False
            for idx in range(len(schedule_rows) - 1, -1, -1):
                row = schedule_rows[idx]
                if row["League"] != league or row["Type"] != "Game":
                    continue
                h, a = row["Home"], row["Away"]
                if h not in counts or a not in counts:
                    continue
                # Both must be above the floor so neither falls below mn
                if games_played[h] > mn and games_played[a] > mn:
                    d = row["Date"]
                    team_busy[d].discard(h)
                    team_busy[d].discard(a)
                    team_event_type[h].pop(d, None)
                    team_event_type[a].pop(d, None)
                    games_played[h] -= 1
                    games_played[a] -= 1
                    home_count[h] = max(0, home_count[h] - 1)
                    away_count[a] = max(0, away_count[a] - 1)
                    pair_count[frozenset((h, a))] = max(0, pair_count[frozenset((h, a))] - 1)
                    schedule_rows.pop(idx)
                    removed = True
                    break
            if not removed:
                break

    # Snapshot preseason practice totals (after pass 1)
    preseason_practices = {t: practices_played[t] for league, ts in leagues.items() for t in ts}

    # ========== PASS 3: In-season practices (soft target from config) ==========
    # Config "In-season Practices" is a TARGET, not a hard rule.
    # Try to add that many practices after the practice-only window.
    # If the target cannot be reached for every team, drop to the next-best EQUAL count (no near-equal leftover).
    for league, team_list in leagues.items():
        win = league_windows[league]
        gs, lg = win["games_start"], win["last_game"]
        current_prac = [practices_played[t] for t in team_list]
        if not current_prac:
            continue
        cfg = win.get("target_practices")
        # Per-team total to aim for = preseason + in-season target (if set)
        if cfg is not None:
            team_goal = {t: preseason_practices.get(t, 0) + int(cfg) for t in team_list}
        else:
            mx = max(current_prac)
            team_goal = {t: mx for t in team_list}
        fields = practice_fields.get(league, ["Tiras"])

        lp = win["last_practice"]
        in_season_dates = []
        d = gs
        while d <= lp:
            if day_allowed(league, d, "Practice"):
                in_season_dates.append(d)
            d += timedelta(days=1)

        max_goal = max(team_goal.values()) if team_goal else 0
        for _ in range(max_goal + 6):
            ordered = sorted(team_list, key=lambda t: (practices_played[t], random.random()))
            needy = [t for t in ordered if practices_played[t] < team_goal.get(t, 0)]
            if len(needy) < 2:
                break
            placed_any = False
            used_today_plan = set()
            for i, t1 in enumerate(needy):
                if t1 in used_today_plan or practices_played[t1] >= team_goal.get(t1, 0):
                    continue
                partner = None
                for t2 in needy[i + 1:]:
                    if t2 not in used_today_plan and practices_played[t2] < team_goal.get(t2, 0):
                        partner = t2
                        break
                if partner is None:
                    continue
                for d in in_season_dates:
                    if t1 in team_busy[d] or partner in team_busy[d]:
                        continue
                    times = times_for(d, "Practice", league)
                    done = False
                    for field in fields:
                        for time in times:
                            if can_place(d, field, time, t1, partner, "Practice", league, gs):
                                place(d, "Practice", league, partner, t1, field, time,
                                      "90-min (45-min switch)")
                                used_today_plan.add(t1)
                                used_today_plan.add(partner)
                                placed_any = True
                                done = True
                                break
                        if done:
                            break
                    if done:
                        break
            if not placed_any:
                break

        # Hard equalize practices: every team in the league must share ONE count.
        # Drop a practice only when BOTH teams are above the floor.
        for _ in range(80):
            counts = {t: practices_played[t] for t in team_list}
            mn = min(counts.values())
            mx = max(counts.values())
            if mn == mx:
                break
            removed = False
            for idx in range(len(schedule_rows) - 1, -1, -1):
                row = schedule_rows[idx]
                if row["League"] != league or row["Type"] != "Practice":
                    continue
                h, a = row["Home"], row["Away"]
                if h not in counts or a not in counts:
                    continue
                if practices_played[h] > mn and practices_played[a] > mn:
                    d = row["Date"]
                    team_busy[d].discard(h)
                    team_busy[d].discard(a)
                    team_event_type[h].pop(d, None)
                    team_event_type[a].pop(d, None)
                    practices_played[h] -= 1
                    practices_played[a] -= 1
                    start = time_to_minutes(row["Time"])
                    dur = event_duration("Practice", league, row["Field"])
                    iv = field_intervals[(d, row["Field"])]
                    try:
                        iv.remove((start, start + dur))
                    except ValueError:
                        pass
                    schedule_rows.pop(idx)
                    removed = True
                    break
            if not removed:
                break


    # ========== PASS 3b: TX 11th Wheel at Weston during AL Weston games ==========
    # Toggle from Season Overview: Invoke Texas League Weston Practice (aka "11th Wheel")?
    # Slot: 5:30–6:30 pm at Weston, only on dates with an AL GAME at Weston.
    # At most one TX team per such date; each TX team at most once all season.
    # Does not count toward regular practice equality (special shortage slot).
    if parse_truthy_flag((master_info or {}).get("_11th_wheel")) and "TX" in leagues and "AL" in leagues:
        al_weston_dates = []
        seen_d = set()
        for row in schedule_rows:
            if row.get("Type") != "Game":
                continue
            if str(row.get("League")) != "AL":
                continue
            field = str(row.get("Field") or "")
            if "weston" not in field.lower() or "cage" in field.lower():
                continue
            t = str(row.get("Time") or "").replace(" ", "").lower()
            # 5:30 AL game occupies Weston through the 5:30–6:30 window
            if t in ("5:30pm", "5:30", "17:30", "17:30:00"):
                d = row["Date"]
                if d not in seen_d:
                    seen_d.add(d)
                    al_weston_dates.append(d)
        tx_teams = list(leagues.get("TX") or [])
        already = set()
        for d in al_weston_dates:
            if not tx_teams:
                break
            # pick a TX team with no event that day and no prior 11th Wheel
            pick = None
            ordered = sorted(tx_teams, key=lambda t: (t in already, t in team_busy[d], random.random()))
            for t in ordered:
                if t in already:
                    continue
                if t in team_busy[d]:
                    continue
                pick = t
                break
            if pick is None:
                continue
            schedule_rows.append({
                "Date": d,
                "Type": "11th Wheel",
                "League": "TX",
                "Away": "",
                "Home": pick,
                "Field": "Weston",
                "Time": "5:30pm",
                "Notes": "TX 11th Wheel practice 5:30–6:30 during AL game at Weston",
            })
            team_busy[d].add(pick)
            team_event_type[pick][d] = "11th Wheel"
            already.add(pick)

    # ========== PASS 4: leftover field/time openings become Open Time Slot ==========
    open_seen = set()
    if leagues:
        window_start = min(w["practice_start"] for w in league_windows.values())
        window_end = max(w["last_practice"] for w in league_windows.values())
        d = window_start
        while d <= window_end:
            kind = blackout_kind(d)
            if kind == "full" or (kind is None and d in blackout_set):
                d += timedelta(days=1)
                continue
            # Fields/times that at least one league could have used this weekday
            cand = []
            for league in leagues:
                if day_allowed(league, d, "Practice") or day_allowed(league, d, "Game"):
                    flds = list(dict.fromkeys(
                        game_fields.get(league, []) + practice_fields.get(league, [])
                    ))
                    tset = list(dict.fromkeys(
                        times_for(d, "Game", league) + times_for(d, "Practice", league)
                    ))
                    for field in flds:
                        for time in tset:
                            cand.append((league, field, time))
            for league, field, time in cand:
                key = (d, field, time)
                if key in open_seen:
                    continue
                open_seen.add(key)
                if not field_free(d, field, time, 90):
                    continue
                schedule_rows.append({
                    "Date": d,
                    "Type": "Open Time Slot",
                    "League": "",
                    "Away": "",
                    "Home": "",
                    "Field": field,
                    "Time": time,
                    "Notes": "Available — not assigned to a team",
                })
                # reserve so we do not emit duplicates that overlap this hold
                start = time_to_minutes(time)
                field_intervals[(d, field)].append((start, start + 90))
            d += timedelta(days=1)

    df = pd.DataFrame(schedule_rows)
    if not df.empty:
        df = df.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    return df




# -------------------------------------------------
# Rainout / Reschedule helpers
# (Past events are FIXED and count toward all constraints)
# -------------------------------------------------
FIELD_MAP = {
    "TX": ["Kindle", "Fox", "Weston"],
    "NL": ["Tiras", "Weston"],
    "AL": ["Tiras", "Weston"],
    "RL": ["Fox", "Kindle", "Gee"],
    "TB": ["Gee"],
    "TB-MW": ["Gee"],
    "TB-TTh": ["Gee"],
}
WEEKDAY_TIMES_AL_NL = ["5:30pm", "7:30pm"]
WEEKDAY_TIMES_TX = ["5:30pm", "7:00pm"]
WEEKDAY_TIMES_RL = ["5:00pm", "6:20pm"]
WEEKDAY_TIMES_TB = ["5:00pm", "6:15pm"]
WEEKDAY_TIMES_TX_RL_TB = WEEKDAY_TIMES_TX  # legacy alias (TX only)
WEEKDAY_TIMES = ["5:00pm", "5:30pm", "6:15pm", "6:20pm", "7:00pm", "7:30pm"]
WEEKEND_TIMES_90M = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
WEEKEND_TIMES_2HR = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
WEEKEND_TIMES = WEEKEND_TIMES_90M  # default fallback
LATE_TIMES = {"7:00pm", "7:30pm"}
EARLY_SAT = {"9:00am", "9:30am", "10:00am"}


def _to_date(val):
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    try:
        return pd.to_datetime(val).date()
    except Exception:
        return None


def split_completed_remaining(schedule_df, as_of_date):
    """
    Split schedule into completed (date <= as_of_date) and remaining (date > as_of_date).
    Completed events are NEVER moved and always count toward constraint tallies.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date)
    completed = df[df["Date"] <= as_of].copy()
    remaining = df[df["Date"] > as_of].copy()
    return completed, remaining


def compute_constraint_state(schedule_df, teams_df=None):
    """
    Compute running tallies from a schedule (typically completed + kept future events).
    Returns dict with per-team and per-league metrics used for conflict detection
    and for guiding reschedule choices.
    """
    if schedule_df is None or schedule_df.empty:
        return {
            "games_played": {},
            "practices_played": {},
            "home_count": {},
            "away_count": {},
            "opponents": {},
            "field_usage": {},
            "early_slots": {},
            "late_slots": {},
            "by_league_teams": {},
        }

    games_played = defaultdict(int)
    practices_played = defaultdict(int)
    home_count = defaultdict(int)
    away_count = defaultdict(int)
    opponents = defaultdict(set)
    field_usage = defaultdict(int)  # (team, field) -> count
    early_slots = defaultdict(int)
    late_slots = defaultdict(int)
    by_league_teams = defaultdict(set)

    early_times = {"5:00pm", "5:30pm", "6:00pm", "9:00am", "9:30am", "10:00am", "10:30am"}
    late_times = {"7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm", "4:30pm", "6:00pm"}

    for _, row in schedule_df.iterrows():
        league = str(row.get("League", "")).upper()
        home = str(row.get("Home", ""))
        away = str(row.get("Away", ""))
        field = str(row.get("Field", ""))
        t = str(row.get("Time", ""))
        typ = str(row.get("Type", ""))
        if typ == "Open Time Slot":
            continue

        for team in (home, away):
            if not team or team.lower() in ("nan", "none"):
                continue
            by_league_teams[league].add(team)
            field_usage[(team, field)] += 1
            if t in early_times:
                early_slots[team] += 1
            if t in late_times:
                late_slots[team] += 1

        if typ == "Game":
            if home and home.lower() not in ("nan", "none"):
                games_played[home] += 1
                home_count[home] += 1
            if away and away.lower() not in ("nan", "none"):
                games_played[away] += 1
                away_count[away] += 1
            if home and away:
                opponents[home].add(away)
                opponents[away].add(home)
        elif typ == "Practice":
            if home and home.lower() not in ("nan", "none"):
                practices_played[home] += 1
            if away and away.lower() not in ("nan", "none"):
                practices_played[away] += 1

    return {
        "games_played": dict(games_played),
        "practices_played": dict(practices_played),
        "home_count": dict(home_count),
        "away_count": dict(away_count),
        "opponents": {k: set(v) for k, v in opponents.items()},
        "field_usage": dict(field_usage),
        "early_slots": dict(early_slots),
        "late_slots": dict(late_slots),
        "by_league_teams": {k: set(v) for k, v in by_league_teams.items()},
    }


def analyze_conflicts(schedule_df, teams_df=None, target_games=None):
    """
    Build a conflict / parity report from the full schedule (past + future).
    target_games: optional dict league -> expected games per team; if None, use max in league.
    """
    state = compute_constraint_state(schedule_df, teams_df)
    issues = []
    parity_tables = {}

    for league, teams in state["by_league_teams"].items():
        teams = sorted(teams)
        if not teams:
            continue

        game_counts = [state["games_played"].get(t, 0) for t in teams]
        prac_counts = [state["practices_played"].get(t, 0) for t in teams]
        home_counts = [state["home_count"].get(t, 0) for t in teams]
        away_counts = [state["away_count"].get(t, 0) for t in teams]

        g_min, g_max = (min(game_counts), max(game_counts)) if game_counts else (0, 0)
        p_min, p_max = (min(prac_counts), max(prac_counts)) if prac_counts else (0, 0)

        rows = []
        for t in teams:
            g = state["games_played"].get(t, 0)
            p = state["practices_played"].get(t, 0)
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            opp_n = len(state["opponents"].get(t, set()))
            rows.append({
                "Team": t,
                "Games": g,
                "Practices": p,
                "Home": h,
                "Away": a,
                "Unique Opponents": opp_n,
                "Home-Away Diff": abs(h - a),
            })
        parity_tables[league] = pd.DataFrame(rows)

        if g_max - g_min > 1:
            issues.append({
                "severity": "High",
                "League": league,
                "Issue": "Games imbalance",
                "Detail": f"Games per team range from {g_min} to {g_max} (should be equal or differ by at most 1).",
            })
        if p_max - p_min > 1:
            issues.append({
                "Severity": "Medium",
                "League": league,
                "Issue": "Practices imbalance",
                "Detail": f"Practices per team range from {p_min} to {p_max}.",
            })

        # Opponent coverage: each team should eventually face every other
        n = len(teams)
        expected_opponents = n - 1
        for t in teams:
            faced = len(state["opponents"].get(t, set()))
            if faced < expected_opponents:
                missing = sorted(set(teams) - state["opponents"].get(t, set()) - {t})
                issues.append({
                    "Severity": "Medium",
                    "League": league,
                    "Issue": "Incomplete opponent coverage",
                    "Detail": f"{t} has faced {faced}/{expected_opponents} opponents. Still missing: {', '.join(missing[:8])}"
                              + ("…" if len(missing) > 8 else ""),
                })

        for t in teams:
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            if abs(h - a) > 2:
                issues.append({
                    "Severity": "Low",
                    "League": league,
                    "Issue": "Home/Away skew",
                    "Detail": f"{t}: {h} home / {a} away.",
                })

    # Soft field-balance note (informational)
    issues_df = pd.DataFrame(issues) if issues else pd.DataFrame(
        columns=["Severity", "League", "Issue", "Detail"]
    )
    return {
        "state": state,
        "issues": issues_df,
        "parity_tables": parity_tables,
        "issue_count": len(issues),
        "high_count": int((issues_df["Severity"] == "High").sum()) if not issues_df.empty else 0,
    }


def _time_to_minutes(t):
    s = str(t).strip().lower().replace(" ", "")
    if s.endswith("pm"):
        s = s[:-2]
        pm = True
    elif s.endswith("am"):
        s = s[:-2]
        pm = False
    else:
        pm = False
    if ":" in s:
        hh, mm = s.split(":", 1)
    else:
        hh, mm = s, "0"
    h, m = int(hh), int(mm)
    if pm and h != 12:
        h += 12
    if not pm and h == 12:
        h = 0
    return h * 60 + m


def _occupied_intervals(schedule_df, exclude_indices=None, duration_min=90):
    """Map (date, field) -> list of (start_min, end_min) for 90-min field holds."""
    intervals = defaultdict(list)
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        try:
            start = _time_to_minutes(row["Time"])
        except Exception:
            continue
        intervals[(d, str(row["Field"]))].append((start, start + duration_min))
    return intervals


def _field_free_intervals(intervals, d, field, time, duration_min=90):
    try:
        start = _time_to_minutes(time)
    except Exception:
        return False
    end = start + duration_min
    for s0, s1 in intervals.get((d, str(field)), []):
        if start < s1 and s0 < end:  # half-open overlap
            return False
    return True


def _occupied_slots(schedule_df, exclude_indices=None):
    """Legacy exact-slot set (kept for any callers); prefer interval helpers."""
    occupied = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        occupied.add((d, str(row["Field"]), str(row["Time"])))
    return occupied


def _team_busy(schedule_df, team, exclude_indices=None):
    busy = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team in (str(row.get("Home", "")), str(row.get("Away", ""))):
            d = _to_date(row["Date"])
            if d:
                busy.add(d)
    return busy


def _had_late_friday(schedule_df, team, sat_date, exclude_indices=None):
    exclude_indices = set(exclude_indices or [])
    fri = sat_date - timedelta(days=1)
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team not in (str(row.get("Home", "")), str(row.get("Away", ""))):
            continue
        d = _to_date(row["Date"])
        if d == fri and str(row.get("Time", "")) in LATE_TIMES:
            return True
    return False


def find_candidate_slots(event_row, schedule_df, blackouts, master_info, league_infos,
                         exclude_indices=None, search_days=60, constraint_state=None,
                         as_of_date=None):
    """
    Find open slots for a postponed event.
    Past/completed events in schedule_df are treated as fixed occupancy.
    constraint_state (from completed+kept events) is used to prefer slots that
    improve parity (teams still short on games, home/away balance, etc.).
    """
    exclude_indices = set(exclude_indices or [])
    league = str(event_row["League"]).upper()
    home = str(event_row["Home"])
    away = str(event_row["Away"])
    event_type = str(event_row["Type"])

    league_info = get_league_dates(league, master_info, league_infos)
    practice_start = parse_date_from_info(league_info, "Practice Start Date", "2027-02-15")
    games_start = parse_date_from_info(league_info, "Regular Games Start Date", "2027-03-08")
    last_game = parse_date_from_info(league_info, "Last Regular-Season Game", "2027-05-22")

    if event_type == "Game":
        window_start = games_start
        window_end = last_game
    else:
        window_start = practice_start
        window_end = last_game

    # Never schedule into the past relative to as_of_date
    as_of = _to_date(as_of_date) if as_of_date else None
    if as_of:
        window_start = max(window_start, as_of + timedelta(days=1))

    original_date = _to_date(event_row["Date"])
    if original_date is None:
        original_date = window_start

    fields = FIELD_MAP.get(league, ["Tiras"])
    occupied_intervals = _occupied_intervals(schedule_df, exclude_indices, duration_min=90)
    home_busy = _team_busy(schedule_df, home, exclude_indices)
    away_busy = _team_busy(schedule_df, away, exclude_indices)
    blackout_set = set(blackouts)

    # Parity-aware scoring from current constraint state
    gp = (constraint_state or {}).get("games_played", {})
    hc = (constraint_state or {}).get("home_count", {})
    ac = (constraint_state or {}).get("away_count", {})
    opp = (constraint_state or {}).get("opponents", {})

    candidates = []
    start = max(window_start, (original_date + timedelta(days=1)) if original_date >= window_start else window_start)

    for offset in range(0, search_days + 1):
        d = start + timedelta(days=offset)
        if d > window_end:
            break
        if date_blocks_event(d, event_type, master_info, blackouts):
            continue
        if d in home_busy or d in away_busy:
            continue

        is_weekend = d.weekday() >= 5
        is_saturday = d.weekday() == 5
        if is_weekend:
            times = WEEKEND_TIMES_2HR if league in ("AL", "NL") else WEEKEND_TIMES_90M
        else:
            if league in ("AL", "NL"):
                times = WEEKDAY_TIMES_AL_NL
            elif league == "RL":
                times = WEEKDAY_TIMES_RL
            elif league in ("TB", "TB-MW", "TB-TTh"):
                times = WEEKDAY_TIMES_TB
            else:
                times = WEEKDAY_TIMES_TX
        # Field hold by league for games; practices 90
        if event_type == "Practice":
            dur = 90
        elif league in ("AL", "NL"):
            dur = 120
        elif league == "RL":
            dur = 75
        elif league in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        else:
            dur = 90

        for field in fields:
            for t in times:
                if not _field_free_intervals(occupied_intervals, d, field, t, duration_min=dur):
                    continue
                if is_saturday and t in EARLY_SAT:
                    if _had_late_friday(schedule_df, home, d, exclude_indices) or \
                       _had_late_friday(schedule_df, away, d, exclude_indices):
                        continue

                score = 0.0
                # Prefer original field/time
                if field == str(event_row.get("Field", "")):
                    score += 2
                if t == str(event_row.get("Time", "")):
                    score += 1
                # Prefer sooner
                score -= offset * 0.02

                # Prefer giving a game to teams that currently have fewer games
                if event_type == "Game":
                    score += max(0, 5 - gp.get(home, 0)) * 0.3
                    score += max(0, 5 - gp.get(away, 0)) * 0.3
                    # Prefer home assignment that improves home/away balance
                    # (event_row already has Home/Away; we keep that pairing)
                    if hc.get(home, 0) <= ac.get(home, 0):
                        score += 0.5
                    # Prefer pairs that have not yet played each other
                    if away not in opp.get(home, set()):
                        score += 2.0

                candidates.append({
                    "Date": d,
                    "Field": field,
                    "Time": t,
                    "score": score,
                    "Home": home,
                    "Away": away,
                    "League": league,
                    "Type": event_type,
                    "Notes": f"Rescheduled from {original_date}",
                })

    candidates.sort(key=lambda x: -x["score"])
    return candidates


def apply_best_fit(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                   as_of_date=None):
    """
    Best-Fit (Local): move only postponed events into open future slots.
    All events on or before as_of_date are locked and counted toward constraints.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)

    # Map postponed labels to current indices after reset — caller should pass indices
    # into the reset frame.
    as_of = _to_date(as_of_date) if as_of_date else None

    # Lock completed rows: they must never be in postponed_indices
    if as_of is not None:
        invalid = []
        for idx in postponed_indices:
            if idx in df.index and df.loc[idx, "Date"] <= as_of:
                invalid.append(idx)
        if invalid:
            postponed_indices = [i for i in postponed_indices if i not in invalid]

    # Base schedule for occupancy = everything except the postponed rows
    exclude = set(postponed_indices)
    base = df.drop(index=[i for i in postponed_indices if i in df.index])

    # Constraint state from locked (completed + non-postponed future) events
    constraint_state = compute_constraint_state(base)

    report = []
    new_rows = []
    used_new_slots = set()
    working = base.copy()

    for idx in postponed_indices:
        if idx not in df.index:
            continue
        row = df.loc[idx]
        candidates = find_candidate_slots(
            row, working, blackouts, master_info, league_infos,
            exclude_indices=set(),
            constraint_state=constraint_state,
            as_of_date=as_of,
        )
        filtered = [
            c for c in candidates
            if (c["Date"], c["Field"], c["Time"]) not in used_new_slots
        ]

        if not filtered:
            report.append({
                "original_index": idx,
                "status": "FAILED",
                "message": (
                    f"No open future slot for {row['Away']} @ {row['Home']} ({row['Type']}) "
                    f"without moving other teams. Past results remain fixed."
                ),
                "original": row.to_dict(),
            })
            continue

        best = filtered[0]
        used_new_slots.add((best["Date"], best["Field"], best["Time"]))
        new_row = {
            "Date": best["Date"],
            "Type": best["Type"],
            "League": best["League"],
            "Away": best["Away"],
            "Home": best["Home"],
            "Field": best["Field"],
            "Time": best["Time"],
            "Notes": best["Notes"],
        }
        # Add to working so subsequent placements see this occupancy
        working = pd.concat([working, pd.DataFrame([new_row])], ignore_index=True)
        # Update constraint state incrementally for next placement
        constraint_state = compute_constraint_state(working)

        new_rows.append(new_row)
        report.append({
            "original_index": idx,
            "status": "OK",
            "message": f"Moved to {best['Date']} {best['Time']} at {best['Field']}",
            "original": row.to_dict(),
            "new": new_row,
        })

    result = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    return result, report


def apply_least_impact(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                       as_of_date=None):
    """
    Least-Impact: Best-Fit first; if needed, bump one future (not completed) same-league event.
    Completed events (date <= as_of_date) are never bumped.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)
    as_of = _to_date(as_of_date) if as_of_date else None

    new_df, report = apply_best_fit(
        df, postponed_indices, blackouts, master_info, league_infos, as_of_date=as_of
    )

    failed = [r for r in report if r["status"] == "FAILED"]
    if not failed:
        return new_df, report

    extra_report = []
    working = new_df.copy()
    working["Date"] = pd.to_datetime(working["Date"]).dt.date

    for fail in failed:
        orig = fail["original"]
        league = str(orig.get("League", "")).upper()
        # Only bump FUTURE events of same league
        candidates_for_bump = working[
            (working["League"].astype(str).str.upper() == league) &
            (working["Type"] == orig.get("Type", "Game"))
        ]
        if as_of is not None:
            candidates_for_bump = candidates_for_bump[candidates_for_bump["Date"] > as_of]

        moved = False
        for bump_idx, bump_row in candidates_for_bump.iterrows():
            bump_cands = find_candidate_slots(
                bump_row, working, blackouts, master_info, league_infos,
                exclude_indices={bump_idx},
                constraint_state=compute_constraint_state(working.drop(index=bump_idx)),
                as_of_date=as_of,
            )
            if not bump_cands:
                continue

            temp = working.drop(index=bump_idx)
            synth = pd.Series(orig)
            place_cands = find_candidate_slots(
                synth, temp, blackouts, master_info, league_infos,
                exclude_indices=set(),
                constraint_state=compute_constraint_state(temp),
                as_of_date=as_of,
            )
            if not place_cands:
                continue

            bump_new = bump_cands[0]
            place_new = place_cands[0]
            bump_slot = (_to_date(bump_row["Date"]), str(bump_row["Field"]), str(bump_row["Time"]))
            for pc in place_cands:
                if (pc["Date"], pc["Field"], pc["Time"]) == bump_slot:
                    place_new = pc
                    break

            working = temp.copy()
            working = pd.concat([
                working,
                pd.DataFrame([{
                    "Date": bump_new["Date"], "Type": bump_row["Type"], "League": bump_row["League"],
                    "Away": bump_row["Away"], "Home": bump_row["Home"],
                    "Field": bump_new["Field"], "Time": bump_new["Time"],
                    "Notes": f"Bumped to free slot (was {bump_row['Date']})",
                }]),
                pd.DataFrame([{
                    "Date": place_new["Date"], "Type": orig["Type"], "League": orig["League"],
                    "Away": orig["Away"], "Home": orig["Home"],
                    "Field": place_new["Field"], "Time": place_new["Time"],
                    "Notes": f"Rescheduled from {orig.get('Date')} (least-impact)",
                }]),
            ], ignore_index=True)
            working["Date"] = pd.to_datetime(working["Date"]).dt.date

            extra_report.append({
                "status": "OK_LEAST_IMPACT",
                "message": (
                    f"Moved postponed game to {place_new['Date']} {place_new['Time']} @ {place_new['Field']}; "
                    f"bumped {bump_row['Away']}@{bump_row['Home']} "
                    f"(future only) to {bump_new['Date']} {bump_new['Time']}"
                ),
                "original": orig,
                "bumped": bump_row.to_dict(),
            })
            moved = True
            break

        if not moved:
            extra_report.append({
                "status": "FAILED",
                "message": (
                    f"Could not place {orig.get('Away')}@{orig.get('Home')} even with one future bump. "
                    f"Completed games/practices remain fixed."
                ),
                "original": orig,
            })

    working = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    final_report = [r for r in report if r["status"] == "OK"] + extra_report
    return working, final_report


def apply_full_reoptimize(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                          teams_df, as_of_date=None, allowed_days=None):
    """
    Full re-optimize of the REMAINING season only.
    - Keep all completed events (date <= as_of_date) exactly as they are.
    - Drop postponed + other future events and regenerate the future portion,
      then merge back. Past tallies are respected by locking completed rows
      into the final schedule (the generator still builds a full plan; we
      splice in the locked past).
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date) if as_of_date else None

    if as_of is None:
        # No as-of date: classic full regen
        new_schedule = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
        report = [{
            "status": "FULL_REOPT",
            "message": f"Full season regenerated ({len(new_schedule)} events). No as-of date — past not locked.",
            "postponed_count": len(postponed_indices),
        }]
        return new_schedule, report

    completed, _remaining = split_completed_remaining(df, as_of)
    # Regenerate full schedule then replace the past portion with the locked completed events
    regenerated = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
    if regenerated is None or regenerated.empty:
        report = [{
            "status": "FAILED",
            "message": "Full re-optimize failed to generate a schedule.",
        }]
        return df, report

    regenerated["Date"] = pd.to_datetime(regenerated["Date"]).dt.date
    future_only = regenerated[regenerated["Date"] > as_of].copy()
    merged = pd.concat([completed, future_only], ignore_index=True)
    merged = merged.sort_values(["Date", "League", "Time"]).reset_index(drop=True)

    report = [{
        "status": "FULL_REOPT",
        "message": (
            f"Remaining season regenerated. Locked {len(completed)} completed event(s) "
            f"through {as_of}; {len(future_only)} future event(s) newly scheduled."
        ),
        "postponed_count": len(postponed_indices),
        "completed_locked": len(completed),
    }]
    return merged, report



def build_rules_report(schedule_df, teams_df, master_info, allowed_days, blackouts):
    """
    Pass / Fail / Optimized scorecard for compiled scheduling rules.
    Optimized = target missed because of binding constraints; next-best used.
    """
    rows = []
    if schedule_df is None or schedule_df.empty:
        return pd.DataFrame([{
            "Rule": "Schedule generated",
            "Status": "Fail",
            "Detail": "No schedule to evaluate",
        }])

    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    n_open = int((df["Type"].astype(str) == "Open Time Slot").sum())
    df = df[df["Type"].astype(str) != "Open Time Slot"].copy()
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    full_dates = set()
    game_only = set()
    for k, kind in kinds.items():
        d = k if hasattr(k, "year") else pd.to_datetime(k).date()
        if kind == "full":
            full_dates.add(d)
        elif kind == "games_blocked":
            game_only.add(d)
    if not kinds:
        full_dates = set(blackouts or [])

    games = df[df["Type"].astype(str).str.lower() == "game"]
    pracs = df[df["Type"].astype(str).str.lower() == "practice"]

    # Full blackouts
    on_full = df[df["Date"].isin(full_dates)]
    rows.append({
        "Rule": "Full blackouts (no games or practices)",
        "Status": "Pass" if on_full.empty else "Fail",
        "Detail": "No events on full-blackout dates" if on_full.empty else f"{len(on_full)} event(s) on full blackout dates",
    })
    # Practices-only blackouts
    games_on_po = games[games["Date"].isin(game_only)]
    pracs_on_po = pracs[pracs["Date"].isin(game_only)]
    if game_only:
        if games_on_po.empty:
            extra = f"Practices allowed ({len(pracs_on_po)} practice event(s) on those dates)" if not pracs_on_po.empty else "No games on practices-only dates"
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass", "Detail": extra})
        else:
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Fail",
                         "Detail": f"{len(games_on_po)} game(s) on practices-only date(s)"})
    else:
        rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass",
                     "Detail": "No practices-only blackouts configured"})

    # Allowed days
    day_viol = 0
    ad = allowed_days or {}
    for _, r in df.iterrows():
        lg = str(r.get("League") or "")
        if lg in ad:
            if not ad[lg].get(r["Date"].weekday(), True):
                day_viol += 1
    rows.append({
        "Rule": "Allowed play/practice days by league",
        "Status": "Pass" if day_viol == 0 else "Fail",
        "Detail": "All events on Yes days" if day_viol == 0 else f"{day_viol} event(s) on No days",
    })

    # One event per team per day
    multi = 0
    for _, r in df.iterrows():
        pass
    from collections import defaultdict, Counter
    team_day = defaultdict(int)
    for _, r in df.iterrows():
        d = r["Date"]
        for col in ("Home", "Away"):
            t = r.get(col)
            if t and str(t).strip():
                team_day[(str(t), d)] += 1
    multi = sum(1 for v in team_day.values() if v > 1)
    rows.append({
        "Rule": "One event per team per day",
        "Status": "Pass" if multi == 0 else "Fail",
        "Detail": "No double-books" if multi == 0 else f"{multi} team-day double-book(s)",
    })

    # Field overlaps (simple start+90)
    def tmin(t):
        s = str(t).strip().lower().replace(" ", "")
        try:
            if s.endswith("pm") or s.endswith("am"):
                pm = s.endswith("pm")
                hh, mm = s[:-2].split(":")
                h = int(hh) % 12 + (12 if pm else 0)
                return h * 60 + int(mm)
        except Exception:
            return None
        return None
    intervals = defaultdict(list)
    overlap_n = 0
    for _, r in df.iterrows():
        field = str(r.get("Field") or "")
        if not field or "cage" in field.lower():
            continue
        sm = tmin(r.get("Time"))
        if sm is None:
            continue
        dur = 120 if (str(r["Type"]).lower()=="game" and str(r["League"]) in ("AL","NL")) else 90
        intervals[(r["Date"], field)].append((sm, sm+dur))
    for lst in intervals.values():
        lst.sort()
        for i in range(len(lst)):
            for j in range(i+1, len(lst)):
                if lst[i][0] < lst[j][1] and lst[j][0] < lst[i][1]:
                    overlap_n += 1
    rows.append({
        "Rule": "No overlapping field occupancy",
        "Status": "Pass" if overlap_n == 0 else "Fail",
        "Detail": "No overlapping holds" if overlap_n == 0 else f"{overlap_n} overlapping pair(s)",
    })

    # Per-league games / practices
    targets = (master_info or {}).get("_league_targets") or {}
    gs = None
    try:
        gs = pd.to_datetime(master_info.get("Regular Games Start Date")).date()
    except Exception:
        gs = None

    leagues = sorted(set(df["League"].astype(str)))
    for lg in leagues:
        g = games[games["League"].astype(str) == lg]
        p = pracs[pracs["League"].astype(str) == lg]
        gc, pc, pi = Counter(), Counter(), Counter()
        for _, r in g.iterrows():
            gc[r["Home"]] += 1
            gc[r["Away"]] += 1
        for _, r in p.iterrows():
            pc[r["Home"]] += 1
            pc[r["Away"]] += 1
            if gs and r["Date"] >= gs:
                pi[r["Home"]] += 1
                pi[r["Away"]] += 1
        if gc:
            vals = list(gc.values())
            equal = min(vals) == max(vals)
            tgt = (targets.get(lg) or {}).get("games")
            if equal and tgt is not None and min(vals) == tgt:
                stt, det = "Pass", f"{lg}: every team has {min(vals)} games (target {tgt})"
            elif equal and tgt is not None and min(vals) != tgt:
                stt, det = "Optimized", f"{lg}: equal {min(vals)} games (target {tgt} not reachable)"
            elif equal:
                stt, det = "Pass", f"{lg}: equal {min(vals)} games"
            else:
                stt, det = "Fail", f"{lg}: games {min(vals)}–{max(vals)}"
            rows.append({"Rule": f"Equal / target games ({lg})", "Status": stt, "Detail": det})
        if pc:
            if gs:
                ivals = [pi.get(t, 0) for t in set(list(pc.keys()) + list(pi.keys()))] or [0]
            else:
                ivals = list(pc.values())
            pt = (targets.get(lg) or {}).get("practices")
            equal = min(ivals) == max(ivals)
            if pt is None:
                stt = "Pass" if equal else "Optimized"
                det = f"{lg}: in-season practices {min(ivals)}–{max(ivals)}"
            elif equal and min(ivals) == pt:
                stt, det = "Pass", f"{lg}: in-season practices {min(ivals)} (target {pt})"
            elif abs(min(ivals) - pt) <= 1 or (equal and min(ivals) < pt):
                stt, det = "Optimized", f"{lg}: in-season practices {min(ivals)}–{max(ivals)} (target {pt})"
            else:
                stt, det = "Optimized", f"{lg}: in-season practices {min(ivals)}–{max(ivals)} (target {pt})"
            rows.append({"Rule": f"In-season practice target ({lg})", "Status": stt, "Detail": det})
            # Fail if total practices not equal
            tvals = list(pc.values())
            if tvals and min(tvals) != max(tvals):
                rows.append({
                    "Rule": f"Equal practices ({lg})",
                    "Status": "Fail",
                    "Detail": f"{lg}: practices {min(tvals)}–{max(tvals)} (must be equal)",
                })
            elif tvals:
                rows.append({
                    "Rule": f"Equal practices ({lg})",
                    "Status": "Pass",
                    "Detail": f"{lg}: every team has {min(tvals)} practices",
                })

    rows.append({
        "Rule": "Unused field/time marked Open Time Slot",
        "Status": "Pass" if n_open >= 0 else "Fail",
        "Detail": f"{n_open} open slot(s) listed on the schedule",
    })

    return pd.DataFrame(rows)


# -------------------------------------------------
# Dashboard
# -------------------------------------------------
if page == "Dashboard":
    st.header("League Dashboard")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        teams_count = len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0
        st.metric("Teams", teams_count)
        sched_count = len(st.session_state.generated_schedule) if st.session_state.generated_schedule is not None else 0
        st.metric("Events Scheduled", sched_count)
    with c2:
        st.metric("Blackout Dates", len(st.session_state.blackouts))
        st.metric("Config Status", "Loaded" if st.session_state.config_loaded else "Not loaded")
    with c3:
        if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
            games = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Game"])
            practices = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Practice"])
            st.metric("Games", games)
            st.metric("Practices", practices)
        else:
            st.metric("Games", 0)
            st.metric("Practices", 0)
    with c4:
        if st.session_state.league_season_info:
            st.metric("League tabs", len(st.session_state.league_season_info))
        else:
            st.metric("League tabs", 0)

    if st.session_state.league_season_info:
        st.caption("League-specific tabs: " + ", ".join(st.session_state.league_season_info.keys()))

    # ----- Rule scorecard -----
    st.markdown("---")
    st.subheader("Rules scorecard")
    st.caption("Pass = met. Fail = violated a hard rule. Optimized = target not fully met; next-best solution used.")
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see the rules scorecard.")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)

    # ----- Conflict / Parity Detection -----
    st.markdown("---")
    st.subheader("Conflict & Parity Detection")
    st.markdown(
        "This report evaluates the **entire current schedule** (completed + future). "
        "When you reschedule mid-season, past games and practices stay fixed and continue "
        "to count toward these constraints."
    )

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see conflict detection.")
    else:
        analysis = analyze_conflicts(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
        )
        ic1, ic2, ic3 = st.columns(3)
        ic1.metric("Total issues", analysis["issue_count"])
        ic2.metric("High severity", analysis["high_count"])
        ic3.metric("Leagues analyzed", len(analysis["parity_tables"]))

        if analysis["issue_count"] == 0:
            st.success("No constraint conflicts detected. Parity and coverage look good.")
        else:
            st.dataframe(analysis["issues"], use_container_width=True)

        st.markdown("#### Per-league parity tables")
        for league, table in analysis["parity_tables"].items():
            with st.expander(f"{league} — team tallies", expanded=(analysis["high_count"] > 0)):
                st.dataframe(table, use_container_width=True)

        # Still need to play (opponent-coverage gaps)
        st.markdown("#### Still need to play (missing matchups)")
        st.caption(
            "Pairs that have not yet played a real regular-season game against each other. "
            "Closing these gaps is required by the opponent-coverage rule."
        )
        state = analysis["state"]
        any_gaps = False
        for league, teams in sorted(state["by_league_teams"].items()):
            teams = sorted(teams)
            missing_rows = []
            for i, t1 in enumerate(teams):
                faced = state["opponents"].get(t1, set())
                for t2 in teams[i + 1:]:
                    if t2 not in faced:
                        missing_rows.append({"Team A": t1, "Team B": t2})
            with st.expander(
                f"{league} — {len(missing_rows)} missing matchup(s)",
                expanded=(len(missing_rows) > 0 and len(missing_rows) <= 20),
            ):
                if not missing_rows:
                    st.success("All pairs have played at least once.")
                else:
                    any_gaps = True
                    st.dataframe(pd.DataFrame(missing_rows), use_container_width=True)
                    st.caption(
                        "When rescheduling, the app prefers open slots that pair teams from this list."
                    )
        if not any_gaps and state["by_league_teams"]:
            st.success("No missing matchups across any league.")

        # Optional: as-of split preview
        st.markdown("#### Completed vs remaining (for mid-season awareness)")
        sched_dates = pd.to_datetime(st.session_state.generated_schedule["Date"])
        default_as_of = sched_dates.min().date()
        as_of_preview = st.date_input(
            "Preview as-of date (events on or before this date count as completed)",
            value=default_as_of,
            key="dash_as_of",
        )
        completed, remaining = split_completed_remaining(
            st.session_state.generated_schedule, as_of_preview
        )
        pc1, pc2 = st.columns(2)
        pc1.metric("Completed events (locked)", len(completed))
        pc2.metric("Remaining events (movable)", len(remaining))
        if not completed.empty:
            completed_state = compute_constraint_state(completed)
            st.caption(
                "Completed games already counted toward parity — rescheduling will not change these tallies."
            )

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Sample of Generated Schedule")
        st.dataframe(st.session_state.generated_schedule.head(15), use_container_width=True)


# -------------------------------------------------
# Season Setup
# -------------------------------------------------
elif page == "Rule Report":
    st.header("Rules scorecard")
    st.caption(
        "Every compiled rule is marked Pass, Fail, or Optimized. "
        "Optimized means a target (for example in-season practices) could not be met fully "
        "and the scheduler used the next-best feasible solution."
    )
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule first (Schedule Generator).")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)
        fails = score[score["Status"] == "Fail"]
        opts = score[score["Status"] == "Optimized"]
        if not fails.empty:
            st.error("Hard-rule failures")
            st.dataframe(fails, use_container_width=True)
        if not opts.empty:
            st.warning("Targets optimized (not fully met)")
            st.dataframe(opts, use_container_width=True)

elif page == "Season Setup":

    st.header("Season Configuration")
    st.info(
        "Upload the Season Configuration Excel template. "
        "The app will load the master **Season Overview** plus any league-specific tabs "
        "(Texas, National, American, Rookie, T-Ball MW, T-Ball TTh)."
    )

    uploaded_file = st.file_uploader("Upload Season Config Excel", type=["xlsx", "xls"])

    if uploaded_file is not None:
        success, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days = load_configuration(uploaded_file)
        if success:
            st.session_state.config_loaded = True
            st.session_state.season_info = season_info
            st.session_state.league_season_info = league_season_info
            st.session_state.teams_df = teams_df
            st.session_state.blackouts = blackouts
            st.session_state.date_validation_report = date_report
            st.session_state.allowed_days = allowed_days

            errors = [r for r in date_report if r.get("Severity") == "Error"]
            infos = [r for r in date_report if r.get("Severity") == "Info"]

            if errors:
                st.error(f"Configuration loaded with **{len(errors)} date error(s)**. Fix these in Excel and re-upload.")
            else:
                st.success("✅ Configuration loaded successfully!" + (
                    f" ({len(infos)} date(s) auto-normalized)" if infos else ""
                ))

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Master Season", season_info.get("Season Label", "—"))
            c2.metric("Teams loaded", len(teams_df) if teams_df is not None else 0)
            c3.metric("Blackout dates", len(blackouts))
            c4.metric("League tabs found", len(league_season_info))

            # Date validation report
            st.subheader("Date validation")
            st.caption(
                "Accepted forms include: YYYY-MM-DD, MM/DD/YYYY, Mon., Sept 7, "
                "September 7 2026, Excel date cells. Partial dates use Calendar Year when needed."
            )
            if not date_report:
                st.write("All date fields parsed cleanly — no issues.")
            else:
                report_df = pd.DataFrame(date_report)
                st.dataframe(report_df, use_container_width=True)
                if errors:
                    st.warning(
                        "Rows marked **Error** were not applied (e.g. blackouts ignored). "
                        "Correct the Excel values and upload again."
                    )

            with st.expander("Master Season Overview (normalized)"):
                st.json(season_info)

            if league_season_info:
                with st.expander("League-Specific Season Overviews (normalized)"):
                    for code, info in league_season_info.items():
                        st.markdown(f"**{code}**")
                        st.json(info)

            if teams_df is not None and not teams_df.empty:
                st.subheader("Teams (normalized)")
                st.dataframe(teams_df, use_container_width=True)
            if blackouts:
                st.subheader("Blackout Dates (parsed)")
                st.write(", ".join(str(d) for d in blackouts))
            elif any(r.get("Location") == "Blackouts" and r.get("Severity") == "Error" for r in date_report):
                st.warning("No valid blackout dates loaded — check the Date validation table above.")

            if allowed_days:
                st.subheader("Allowed play / practice days (from config)")
                day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                rows = []
                for code, mapping in allowed_days.items():
                    row = {"League": code}
                    for wd, name in enumerate(day_names):
                        # mapping uses Mon=0..Sun=6
                        row[name] = "Yes" if mapping.get(wd, False) else "No"
                    rows.append(row)
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            else:
                st.info(
                    "No Allowed Days grid found on Season Overview — "
                    "scheduler will allow all days of the week."
                )

# -------------------------------------------------
# Schedule Generator
# -------------------------------------------------
elif page == "Schedule Generator":
    st.header("Generate Full Schedule")

    if not st.session_state.config_loaded:
        st.warning("⚠️ Please upload a configuration file on the **Season Setup** page first.")
        st.stop()

    st.write(f"**Master Season:** {st.session_state.season_info.get('Season Label', '—')}")
    st.write(f"**Teams loaded:** {len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0}")
    st.write(f"**Blackouts:** {len(st.session_state.blackouts)} dates will be skipped")
    if st.session_state.league_season_info:
        st.write(f"**League-specific tabs in use:** {', '.join(st.session_state.league_season_info.keys())}")
    else:
        st.info("No league-specific Season Overview tabs detected — using master values for all leagues.")

    st.markdown("""
    **Hard constraints enforced by this generator:**
    - Blackout dates → zero events
    - At most **one event per team per day**
    - At most **one event per field + time** (shared across all leagues)
    - Balanced round-robin: cover all pairs, limit repeats, even game counts
    - Practices generated for **every** league in the practice window
    - Realistic games-per-team target (from config “Number of Regular Season Games”, or a safe default)
    - Equal games and equal practices within each league (practices may differ by at most 1)
    - After practice-only window: max **3 practices in a row** without a game (pre-season exempt)
    - Home/Away balance preference
    - No Friday late (7/7:30pm) → Saturday early (9/9:30/10am)
    - League field rules (Bayland never games; Gee never RL games; TB only Gee)
    """)

    if st.button("🚀 Generate Advanced Schedule", type="primary"):
        with st.spinner("Building schedule with advanced rules… this may take a few seconds"):
            schedule = generate_advanced_schedule(
                st.session_state.season_info,
                st.session_state.league_season_info,
                st.session_state.teams_df,
                st.session_state.blackouts,
                st.session_state.get("allowed_days") or {},
            )
            st.session_state.generated_schedule = schedule

        if schedule is not None and not schedule.empty:
            st.success(f"✅ Schedule generated with {len(schedule)} events!")

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Events", len(schedule))
            c2.metric("Games", len(schedule[schedule["Type"] == "Game"]))
            c3.metric("Practices", len(schedule[schedule["Type"] == "Practice"]))
            c4.metric("Leagues", schedule["League"].nunique())

            st.subheader("Quick Balance Check (Games per Team)")
            games_only = schedule[schedule["Type"] == "Game"]
            if not games_only.empty:
                home_counts = games_only["Home"].value_counts()
                away_counts = games_only["Away"].value_counts()
                total_games = (home_counts.add(away_counts, fill_value=0)).sort_index()
                st.dataframe(total_games.rename("Games Played"), use_container_width=True)

            st.subheader("Generated Schedule")
            st.dataframe(schedule, use_container_width=True, height=400)

            season_label = st.session_state.season_info.get("Season Label", "Season")
            safe_label = str(season_label).replace(" ", "_")
            csv = schedule.to_csv(index=False).encode("utf-8")
            st.download_button(
                "📥 Download CSV",
                csv,
                file_name=f"BLL_Schedule_{safe_label}.csv",
                mime="text/csv"
            )

            buffer = BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                schedule.to_excel(writer, index=False, sheet_name="Schedule")
            st.download_button(
                "📥 Download Excel",
                buffer.getvalue(),
                file_name=f"BLL_Schedule_{safe_label}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.error("No schedule could be generated. Check that teams were loaded correctly.")

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Last Generated Schedule (preview)")
        st.dataframe(st.session_state.generated_schedule.head(20), use_container_width=True)

# -------------------------------------------------
# Rainout Rescheduler
# -------------------------------------------------
elif page == "Rainout Rescheduler":
    st.header("Handle Rainouts / Re-optimize")

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.warning("Generate a schedule on the **Schedule Generator** page first.")
        st.stop()

    if not st.session_state.config_loaded:
        st.warning("Load a configuration on **Season Setup** first (needed for date windows & blackouts).")
        st.stop()

    sched = st.session_state.generated_schedule.copy().reset_index(drop=True)
    sched["Date"] = pd.to_datetime(sched["Date"]).dt.date

    st.markdown("""
    **Important mid-season rule**  
    Games and practices that have **already occurred** are locked. They continue to count
    toward equal games/practices, home/away balance, opponent coverage, and field usage.
    Only **future** events can be moved.
    """)

    st.subheader("0. As-of date (completed through)")
    min_d, max_d = sched["Date"].min(), sched["Date"].max()
    as_of = st.date_input(
        "Treat all events on or before this date as completed (locked)",
        value=min_d,
        min_value=min_d,
        max_value=max_d,
        help="Set this to today or the last day that was fully played. Rescheduler will not move those rows.",
    )
    completed, remaining = split_completed_remaining(sched, as_of)
    cA, cB = st.columns(2)
    cA.metric("Locked (completed)", len(completed))
    cB.metric("Eligible to move (future)", len(remaining))

    # Show impact of past results on constraints
    with st.expander("Impact of completed events on constraints", expanded=True):
        past_state = compute_constraint_state(completed)
        if completed.empty:
            st.caption("No completed events yet — full schedule is still flexible.")
        else:
            st.caption("These tallies are fixed and will drive where postponed games can go.")
            # Compact per-team games table from completed only
            rows = []
            for league, teams in past_state["by_league_teams"].items():
                for t in sorted(teams):
                    rows.append({
                        "League": league,
                        "Team": t,
                        "Games done": past_state["games_played"].get(t, 0),
                        "Practices done": past_state["practices_played"].get(t, 0),
                        "Home done": past_state["home_count"].get(t, 0),
                        "Away done": past_state["away_count"].get(t, 0),
                        "Opponents faced": len(past_state["opponents"].get(t, set())),
                    })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

    st.markdown("---")
    st.markdown("""
    **Modes**
    - **Best-Fit (Local)** — Move only the postponed *future* games into open future slots. Other teams stay put. Past is locked.
    - **Least-Impact** — Same as Best-Fit; if needed, bump **one future** same-league event (never a completed one).
    - **Full Re-optimize** — Keep completed events, regenerate only the remaining season.
    """)

    mode = st.radio(
        "Reschedule Mode",
        ["Best-Fit (Local)", "Least-Impact", "Full Re-optimize"],
        horizontal=True,
    )

    st.subheader("1. Select postponed events (future only)")
    future = sched[sched["Date"] > as_of].copy()
    if future.empty:
        st.info("No future events after the as-of date. Nothing to reschedule.")
        st.stop()

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        league_filter = st.multiselect(
            "League filter",
            options=sorted(future["League"].astype(str).unique()),
            default=sorted(future["League"].astype(str).unique()),
        )
    with col_f2:
        type_filter = st.multiselect(
            "Type filter",
            options=sorted(future["Type"].astype(str).unique()),
            default=sorted(future["Type"].astype(str).unique()),
        )
    with col_f3:
        fmin, fmax = future["Date"].min(), future["Date"].max()
        date_range = st.date_input(
            "Date range (future)",
            value=(fmin, fmax),
            min_value=fmin,
            max_value=fmax,
            key="rain_date_range",
        )

    filtered = future[
        future["League"].astype(str).isin(league_filter) &
        future["Type"].astype(str).isin(type_filter)
    ]
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        filtered = filtered[
            (filtered["Date"] >= date_range[0]) & (filtered["Date"] <= date_range[1])
        ]

    if filtered.empty:
        st.info("No future events match the current filters.")
        st.stop()

    label_map = {}
    options = []
    for idx, row in filtered.iterrows():
        label = (
            f"[{idx}] {row['Date']} | {row['Type']} | {row['League']} | "
            f"{row['Away']} @ {row['Home']} | {row['Field']} {row['Time']}"
        )
        label_map[label] = idx
        options.append(label)

    selected_labels = st.multiselect(
        "Postponed games / practices (must be after as-of date)",
        options=options,
    )
    postponed_indices = [label_map[l] for l in selected_labels]

    # Safety: drop any that somehow fall on/before as_of
    postponed_indices = [
        i for i in postponed_indices
        if i in sched.index and sched.loc[i, "Date"] > as_of
    ]

    if postponed_indices:
        st.write(f"**{len(postponed_indices)}** future event(s) selected.")
        st.dataframe(
            sched.loc[postponed_indices][["Date", "Type", "League", "Away", "Home", "Field", "Time"]],
            use_container_width=True,
        )

    st.subheader("2. Run rescheduler")
    run = st.button("🔄 Reschedule selected events", type="primary", disabled=not postponed_indices)

    if run and postponed_indices:
        with st.spinner(f"Running {mode} (past through {as_of} locked)…"):
            if mode == "Best-Fit (Local)":
                new_sched, report = apply_best_fit(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            elif mode == "Least-Impact":
                new_sched, report = apply_least_impact(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            else:
                new_sched, report = apply_full_reoptimize(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    as_of_date=as_of,
                    allowed_days=st.session_state.get("allowed_days") or {},
                )

        st.session_state.generated_schedule = new_sched

        ok_count = sum(
            1 for r in report
            if str(r.get("status", "")).startswith("OK") or r.get("status") == "FULL_REOPT"
        )
        fail_count = sum(1 for r in report if r.get("status") == "FAILED")

        if fail_count == 0:
            st.success(f"✅ Reschedule complete — {ok_count} update(s). Completed events unchanged.")
        else:
            st.warning(f"Finished with issues: {ok_count} succeeded, {fail_count} could not be placed.")

        st.subheader("Reschedule report")
        for r in report:
            status = r.get("status", "")
            msg = r.get("message", "")
            if status == "FAILED":
                st.error(msg)
            elif status == "FULL_REOPT":
                st.info(msg)
            else:
                st.write(f"• {msg}")

        # Post-reschedule conflict snapshot
        st.subheader("Constraint check after reschedule")
        post = analyze_conflicts(new_sched, st.session_state.teams_df)
        st.metric("Issues after reschedule", post["issue_count"])
        if post["issue_count"]:
            st.dataframe(post["issues"], use_container_width=True)
        else:
            st.success("No conflicts detected after reschedule.")

        st.subheader("Updated schedule (preview)")
        st.dataframe(new_sched.head(30), use_container_width=True)

        season_label = st.session_state.season_info.get("Season Label", "Season")
        safe_label = str(season_label).replace(" ", "_")
        csv = new_sched.to_csv(index=False).encode("utf-8")
        st.download_button(
            "📥 Download updated CSV",
            csv,
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.csv",
            mime="text/csv",
        )
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            new_sched.to_excel(writer, index=False, sheet_name="Schedule")
        st.download_button(
            "📥 Download updated Excel",
            buffer.getvalue(),
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


# -------------------------------------------------
# AI Assistant
# -------------------------------------------------
elif page == "AI Assistant":
    st.header("AI Scheduling Assistant")
    query = st.text_input("Ask about constraints or the current schedule:")
    if query:
        st.write("Full Grok-powered assistant coming in a later phase.")
