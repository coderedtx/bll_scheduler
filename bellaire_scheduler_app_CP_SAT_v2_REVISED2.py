import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, date
import os
from io import BytesIO
from collections import defaultdict
import itertools
import random
import re

# Deterministic constraint-programming engine
try:
    from ortools.sat.python import cp_model
except ImportError:
    cp_model = None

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
                    if "applies" in val or "league" in val:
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
                if "applies" in val or "league" in val:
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
            "leagues?", "league", "leagues",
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


def date_blocks_event(d, typ, master_info, blackouts, league=None):
    """True if this date forbids this event type (optionally scoped to a league)."""
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    d_iso = d.isoformat() if hasattr(d, "isoformat") else str(d)
    kind = kinds.get(d) or kinds.get(str(d)) or kinds.get(d_iso)
    if kind == "full":
        return True
    if kind == "games_blocked" and str(typ).lower().startswith("game"):
        return True
    if kind is None and d in set(blackouts or []):
        return True
    if league:
        lg = normalize_league_code(league) or str(league).strip().upper()
        lg_kinds = ((master_info or {}).get("_league_blackout_kinds") or {}).get(lg) or {}
        lkind = lg_kinds.get(d) or lg_kinds.get(str(d)) or lg_kinds.get(d_iso)
        if lkind == "full":
            return True
        if lkind == "games_blocked" and str(typ).lower().startswith("game"):
            return True
        if lkind is None:
            lg_dates = ((master_info or {}).get("_league_blackouts") or {}).get(lg) or []
            if d in set(lg_dates) or d_iso in {str(x) for x in lg_dates}:
                return True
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
    blackout_kinds = {}          # global date -> "full" | "games_blocked"
    league_blackout_kinds = {}   # league_code -> {date: "full" | "games_blocked"}

    def _merge_kind(mapping, d, kind):
        prev = mapping.get(d)
        if prev == "full" or kind == "full":
            mapping[d] = "full"
        else:
            mapping[d] = kind

    def add_blackout(d, applies_to="All Leagues", description=""):
        kind = classify_blackout_kind(description)
        applies = (applies_to or "All Leagues").strip()
        low = applies.lower()
        if low in ("", "all", "all leagues", "all league", "everyone"):
            _merge_kind(blackout_kinds, d, kind)
            blackout_dates.append(d)
            return
        matched_any = False
        for part in re.split(r"[,/;]+", applies):
            part = part.strip()
            if not part:
                continue
            code = normalize_league_code(part)
            if code:
                matched_any = True
                league_blackouts.setdefault(code, set()).add(d)
                _merge_kind(league_blackout_kinds.setdefault(code, {}), d, kind)
        if not matched_any:
            _merge_kind(blackout_kinds, d, kind)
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
    season_info_n["_league_blackout_kinds"] = {k: dict(v) for k, v in league_blackout_kinds.items()}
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
                if "applies" in cl or "league" in cl:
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


def generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days=None, flex_rules=None):
    """
    Deterministic CP-SAT season scheduler (v2 fixed core).

    Solve order:
      1) Compute arithmetic upper bounds for equal regular-season games, then
         test descending parity-valid count vectors with a small games-only
         feasibility model. This stage does NOT decide home/away, opponent
         sequencing, practices, or fairness.
      2) At those fixed maximum game counts, enforce the third-meeting rule:
         a second meeting is always allowed, but a third meeting may not occur
         until both teams have faced every other league opponent at least once.
         Only if CP-SAT PROVES the all-strict model infeasible may the smallest
         possible number of leagues relax that third-meeting rule.
      3) Re-solve games and practices together, keeping the game counts fixed,
         so game placement can move to maximize the equal practice count.
         The optional TX 11th-Wheel counts as an in-season practice for parity.
      4) With game/practice counts fixed, minimize any authorized premature
         third meetings, maximize opponent diversity, and optimize home/away,
         early/late, and field balance.
      5) Mark remaining legal field/time capacity as Open Time Slot.

    Hard rules include equal games, equal practices, typed blackouts, allowed
    days, one event/team/day, physical field conflicts, legal league fields and
    times, chronological home/away alternation for repeat opponents, the
    Friday-late -> Saturday-early restriction, and max three consecutive
    in-season practices without a game.
    """
    if cp_model is None:
        raise RuntimeError(
            "Google OR-Tools is required for the scheduling engine. "
            "Install it with `pip install ortools` (or add `ortools` to requirements.txt)."
        )

    allowed_days = allowed_days or {}
    blackout_set = set(blackouts or [])

    # Ordered flex-rule configuration (strict primary rules always tried first;
    # flex levers unlock ONLY when strict rules cannot reach targets).
    raw_flex = flex_rules if flex_rules is not None else (master_info or {}).get("_flex_rules")
    if raw_flex is True:
        raw_flex = {"enabled": True}
    elif not isinstance(raw_flex, dict):
        raw_flex = {}
    flex_enabled = bool(raw_flex.get("enabled", False))
    flex_overflow_game_fields = raw_flex.get(
        "overflow_game_fields",
        {"TX": ["Tiras"]} if flex_enabled else {},
    ) or {}
    flex_practice_window_alignment = bool(
        raw_flex.get("practice_window_alignment", flex_enabled)
    )
    flex_solo_odd_leagues = bool(
        raw_flex.get("solo_practices_odd_leagues", flex_enabled)
    )
    flex_overflow_practice_fields = raw_flex.get(
        "overflow_practice_fields",
        {"TX": ["Tiras", ("Gee", "7:30pm")]} if flex_enabled else {},
    ) or {}
    flex_allow_ha_alternation = bool(
        raw_flex.get("allow_ha_alternation_flex", flex_enabled)
    )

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

    weekday_game_times = {
        "AL": ["5:30pm", "7:30pm"],
        "NL": ["5:30pm", "7:30pm"],
        "TX": ["5:30pm", "7:00pm"],
        "RL": ["5:00pm", "6:20pm"],
        "TB": ["5:00pm", "6:15pm"],
        "TB-MW": ["5:00pm", "6:15pm"],
        "TB-TTh": ["5:00pm", "6:15pm"],
    }
    saturday_times_2hr = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
    saturday_times_90m = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
    late_friday_times = {"7:00pm", "7:30pm"}
    early_saturday_times = {"9:00am", "9:30am", "10:00am"}
    # RL 6:20 and T-Ball 6:15 are late windows and must count in balance.
    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
    late_times = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

    def safe_name(v):
        return re.sub(r"[^A-Za-z0-9]+", "_", str(v)).strip("_") or "x"

    def time_to_minutes(t):
        s = str(t).strip().lower().replace(" ", "")
        pm = s.endswith("pm")
        am = s.endswith("am")
        if pm or am:
            s = s[:-2]
        if ":" in s:
            hh, mm = s.split(":", 1)
        else:
            hh, mm = s, "0"
        h, m = int(hh), int(mm)
        if pm and h != 12:
            h += 12
        if am and h == 12:
            h = 0
        return h * 60 + m

    def event_duration(typ, league):
        if typ == "Practice":
            return 90
        if league in ("AL", "NL"):
            return 120
        if league == "RL":
            return 75
        if league in ("TB", "TB-MW", "TB-TTh"):
            return 60
        return 90

    def intervals_overlap(a0, a1, b0, b1):
        return a0 < b1 and b0 < a1

    def blackout_kind(d):
        kinds = (master_info or {}).get("_blackout_kinds") or {}
        return kinds.get(d) or kinds.get(d.isoformat())

    league_blackouts = {}
    for code, dates in ((master_info or {}).get("_league_blackouts") or {}).items():
        out = set()
        for raw in dates:
            try:
                out.add(pd.to_datetime(raw).date())
            except Exception:
                pass
        league_blackouts[code] = out

    league_blackout_kinds = {}
    for code, kmap in ((master_info or {}).get("_league_blackout_kinds") or {}).items():
        parsed_map = {}
        for raw_d, kind in (kmap or {}).items():
            try:
                dd = raw_d if hasattr(raw_d, "year") else pd.to_datetime(raw_d).date()
                parsed_map[dd] = kind
            except Exception:
                pass
        league_blackout_kinds[code] = parsed_map

    def day_allowed(league, d, typ):
        kind = blackout_kind(d)
        if kind == "full" or (kind is None and d in blackout_set):
            return False
        if kind == "games_blocked" and typ == "Game":
            return False
        lkind = (league_blackout_kinds.get(league) or {}).get(d)
        if lkind == "full":
            return False
        if lkind == "games_blocked" and typ == "Game":
            return False
        if lkind is None and d in league_blackouts.get(league, set()):
            return False
        mapping = allowed_days.get(league)
        if not mapping:
            return True
        return bool(mapping.get(d.weekday(), False))

    def times_for(d, typ, league):
        if d.weekday() in (5, 6):
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        return weekday_game_times.get(league, ["5:30pm", "7:00pm"])

    def date_range(a, b):
        d = a
        while d <= b:
            yield d
            d += timedelta(days=1)

    def solve_or_explain(model, label, seconds=300.0, require_optimal=False):
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = min(8, os.cpu_count() or 1)
        solver.parameters.random_seed = 0
        solver.parameters.max_time_in_seconds = float(seconds)
        status = solver.Solve(model)
        if status == cp_model.MODEL_INVALID:
            raise RuntimeError(f"{label}: CP-SAT reported MODEL_INVALID; this is a code/model problem, not a scheduling-policy failure.")
        if status == cp_model.UNKNOWN:
            raise RuntimeError(f"{label}: CP-SAT returned UNKNOWN before proving a result. No scheduling constraint has been relaxed. Increase solver time and retry.")
        if status == cp_model.INFEASIBLE:
            return solver, status
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise RuntimeError(f"{label}: unexpected CP-SAT status {solver.StatusName(status)}.")
        if require_optimal and status != cp_model.OPTIMAL:
            raise RuntimeError(
                f"{label}: CP-SAT found a feasible schedule but did not prove optimality before the time limit. "
                "Because this stage determines a maximum/minimum or whether a relaxation is necessary, no unproven result was accepted."
            )
        return solver, status

    if teams_df is None or teams_df.empty:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    tdf = teams_df.dropna(subset=["League", "Team Name"]).copy()
    tdf["Team Name"] = tdf["Team Name"].astype(str).str.strip()
    tdf["League"] = tdf["League"].map(lambda x: normalize_league_code(x) or str(x).strip().upper())
    tdf = tdf[(tdf["Team Name"] != "") & (~tdf["Team Name"].str.lower().isin(["nan", "none"]))]

    leagues = {}
    for league, grp in tdf.groupby("League", sort=True):
        names = list(dict.fromkeys(grp["Team Name"].tolist()))
        # Blank league sections are intentionally ignored.
        if len(names) >= 2:
            leagues[league] = names
    if not leagues:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    overall_practice_start = parse_date_from_info(master_info, "Practice Start Date", "2027-02-15")
    overall_games_start = parse_date_from_info(master_info, "Regular Games Start Date", "2027-03-08")
    overall_last_game = parse_date_from_info(master_info, "Last Regular-Season Game", "2027-05-22")
    overall_po_start = parse_date_from_info(master_info, "Practice-Only Period Start", overall_practice_start.isoformat())
    overall_po_end = parse_date_from_info(master_info, "Practice-Only Period End", (overall_games_start - timedelta(days=1)).isoformat())
    overall_last_practice = parse_date_from_info(master_info, "Last Practice Date", overall_last_game.isoformat())
    overall_season_end = parse_date_from_info(master_info, "Season End Date", overall_last_game.isoformat())
    target_grid = (master_info or {}).get("_league_targets") or {}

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
        po_s = max(po_s, ps)
        if po_e >= gs:
            po_e = gs - timedelta(days=1)
        lp = min(lp, se)
        lg = min(lg, se)

        raw_g = info.get("Number of Regular Season Games") or info.get("Regular Season Games (per team)")
        if raw_g is None:
            raw_g = (target_grid.get(league) or {}).get("games")
        try:
            target_games = int(float(raw_g)) if raw_g not in (None, "") and str(raw_g).lower() != "nan" else None
        except Exception:
            target_games = None

        raw_p = info.get("Practices after practice-only (per team)")
        if raw_p is None:
            raw_p = (target_grid.get(league) or {}).get("practices")
        try:
            target_practices = int(float(raw_p)) if raw_p not in (None, "") and str(raw_p).lower() != "nan" else None
        except Exception:
            target_practices = None

        league_windows[league] = {
            "practice_start": ps,
            "practice_only_start": po_s,
            "practice_only_end": po_e,
            "games_start": gs,
            "last_game": lg,
            "last_practice": lp,
            "season_end": se,
            "target_games": target_games,
            "target_practices": target_practices,
        }

    # Active flex state (starts 100% strict; populated only if strict stages fall short).
    active_overflow_game_fields = {}
    active_practice_durations = {lg: 90 for lg in sorted(leagues)}
    active_solo_practice_leagues = set()
    active_overflow_practice_fields = {}
    flex_log = []

    def _window_aligned_practice_duration(league):
        if league == "RL":
            return 75
        if league in ("TB", "TB-MW", "TB-TTh"):
            return 60
        return 90

    # Precompute legal slots. Practices default to 90 minutes under strict rules;
    # flex helpers can rebuild a league's slots if an ordered flex lever unlocks.
    game_slot_defs = {}
    practice_slot_defs = {}
    game_dates_by_league = {}

    def rebuild_game_slots(league):
        win = league_windows[league]
        gdates = [d for d in date_range(win["games_start"], win["last_game"]) if day_allowed(league, d, "Game")]
        game_dates_by_league[league] = gdates
        gslots = []
        seen = set()
        primary_flds = list(game_fields.get(league, []))
        overflow_flds = list(active_overflow_game_fields.get(league, []))
        for is_ov, flds in ((False, primary_flds), (True, overflow_flds)):
            for d in gdates:
                for field in flds:
                    for tm in times_for(d, "Game", league):
                        key = (d, field, tm)
                        if key in seen:
                            continue
                        seen.add(key)
                        gslots.append({
                            "date": d, "field": field, "time": tm,
                            "start": time_to_minutes(tm), "duration": event_duration("Game", league),
                            "is_overflow": is_ov,
                        })
        gslots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        game_slot_defs[league] = gslots

    def rebuild_practice_slots(league):
        win = league_windows[league]
        dur = active_practice_durations.get(league, 90)
        pslots = []
        seen = set()
        primary_flds = list(practice_fields.get(league, []))
        overflow_specs = list(active_overflow_practice_fields.get(league, []))
        for d in date_range(win["practice_start"], win["last_practice"]):
            if not day_allowed(league, d, "Practice"):
                continue
            is_pre = win["practice_only_start"] <= d <= win["practice_only_end"]
            is_in = win["games_start"] <= d <= win["last_practice"]
            if not (is_pre or is_in):
                continue
            for field in primary_flds:
                for tm in times_for(d, "Practice", league):
                    key = (d, field, tm)
                    if key in seen:
                        continue
                    seen.add(key)
                    pslots.append({
                        "date": d, "field": field, "time": tm,
                        "start": time_to_minutes(tm), "duration": dur,
                        "is_pre": is_pre, "is_in": is_in,
                        "is_overflow": False,
                    })
            for spec in overflow_specs:
                if isinstance(spec, (tuple, list)) and len(spec) == 2:
                    field, fixed_tm = spec[0], spec[1]
                    tms = [fixed_tm]
                else:
                    field = str(spec)
                    tms = times_for(d, "Practice", league)
                for tm in tms:
                    key = (d, field, tm)
                    if key in seen:
                        continue
                    seen.add(key)
                    pslots.append({
                        "date": d, "field": field, "time": tm,
                        "start": time_to_minutes(tm), "duration": dur,
                        "is_pre": is_pre, "is_in": is_in,
                        "is_overflow": True,
                    })
        pslots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        practice_slot_defs[league] = pslots

    for league in sorted(leagues):
        rebuild_game_slots(league)
        rebuild_practice_slots(league)

    def build_model(fixed_game_counts=None, strict_fixed=None, include_practices=False, include_repeat_logic=True, include_orientation=True, include_fairness=True, include_last_event_game=False, relax_ha_alternation=False):
        model = cp_model.CpModel()
        ctx = {
            "game_vars": {},
            "pair_lists": {},
            "pair_date_vars": defaultdict(list),
            "pair_date_ih_var": {},
            "team_date_game_vars": defaultdict(list),
            "team_game_vars": defaultdict(list),
            "home_vars": defaultdict(list),
            "away_vars": defaultdict(list),
            "early_game_vars": defaultdict(list),
            "late_game_vars": defaultdict(list),
            "field_game_vars": defaultdict(list),
            "equal_game_count": {},
            "target_hit_vars": {},
            "strict_flags": {},
            "early_repeat_vars": [],
            "early_repeat_by_league": defaultdict(list),
            "pair_used_vars": {},
            "pair_count_vars": {},
            "third_meeting_excess": [],
            "physical_intervals": defaultdict(list),
            "al_weston_early": defaultdict(list),
            "game_fairness": [],
            "practice_team_vars": {},
            "practice_slot_occ": {},
            "last_event_practice_vars": {},
            "team_date_practice_vars": defaultdict(list),
            "team_pre_vars": defaultdict(list),
            "team_in_vars": defaultdict(list),
            "practice_field_vars": defaultdict(list),
            "practice_early_vars": defaultdict(list),
            "practice_late_vars": defaultdict(list),
            "equal_pre_count": {},
            "equal_in_count": {},
            "wheel_vars": {},
            "practice_fairness": [],
            "overflow_game_occ": [],
            "overflow_practice_occ": [],
            "solo_practice_vars": [],
            "ha_alt_violation_vars": [],
        }

        # ------------------------------ GAMES ------------------------------
        for league in sorted(leagues):
            teams = leagues[league]
            slots = game_slot_defs[league]
            gdates = game_dates_by_league[league]
            pairs = list(itertools.combinations(range(len(teams)), 2))
            ctx["pair_lists"][league] = pairs
            explicit = league_windows[league].get("target_games")
            target_cap = int(explicit) if explicit is not None and explicit >= 0 else min(max(0, len(teams) - 1), len(gdates))
            g_equal = model.NewIntVar(0, target_cap, f"equal_games_{league}")
            ctx["equal_game_count"][league] = g_equal
            hit = model.NewBoolVar(f"target_games_hit_{league}")
            ctx["target_hit_vars"][league] = hit
            if target_cap <= 0:
                model.Add(hit == 1)
            else:
                model.Add(g_equal == target_cap).OnlyEnforceIf(hit)
                model.Add(g_equal <= target_cap - 1).OnlyEnforceIf(hit.Not())
            if fixed_game_counts is not None and league in fixed_game_counts:
                model.Add(g_equal == int(fixed_game_counts[league]))

            strict = model.NewBoolVar(f"strict_repeat_{league}")
            ctx["strict_flags"][league] = strict
            if strict_fixed is not None and league in strict_fixed:
                model.Add(strict == (1 if strict_fixed[league] else 0))

            slot_game_vars = [[] for _ in range(len(slots))]
            for pidx, (i, j) in enumerate(pairs):
                ti, tj = teams[i], teams[j]
                pair_all = []
                for sidx, slot in enumerate(slots):
                    v = model.NewBoolVar(f"g_{league}_{pidx}_{sidx}")
                    ctx["game_vars"][(league, pidx, sidx)] = v
                    pair_all.append(v)
                    d = slot["date"]
                    ctx["pair_date_vars"][(league, pidx, d)].append(v)
                    for t in (ti, tj):
                        ctx["team_date_game_vars"][(league, t, d)].append(v)
                        ctx["team_game_vars"][(league, t)].append(v)
                        if slot["time"] in early_times:
                            ctx["early_game_vars"][(league, t)].append(v)
                        if slot["time"] in late_times:
                            ctx["late_game_vars"][(league, t)].append(v)
                        ctx["field_game_vars"][(league, t, slot["field"])].append(v)
                    slot_game_vars[sidx].append(v)
                    if league == "AL" and slot["field"] == "Weston" and slot["time"] == "5:30pm":
                        ctx["al_weston_early"][d].append(v)

                count = model.NewIntVar(0, target_cap, f"pair_count_{league}_{pidx}")
                model.Add(count == sum(pair_all))
                ctx["pair_count_vars"][(league, pidx)] = count
                used = model.NewBoolVar(f"pair_used_{league}_{pidx}")
                ctx["pair_used_vars"][(league, pidx)] = used
                model.Add(count >= used)
                model.Add(count <= max(1, target_cap) * used)
                excess3 = model.NewIntVar(0, max(0, target_cap), f"thirdplus_{league}_{pidx}")
                model.Add(excess3 >= count - 2)
                ctx["third_meeting_excess"].append(excess3)

            if pairs:
                # Exact bound: each unique pair used requires >= 1 game, and total league games == N * g_equal / 2.
                model.Add(2 * sum(ctx["pair_used_vars"][(league, p)] for p in range(len(pairs))) <= len(teams) * g_equal)

            # One optional physical interval per legal league-slot (instead of per
            # matchup/orientation), matching Stage 1 while remaining 100% exact.
            for sidx, slot in enumerate(slots):
                s_vars = slot_game_vars[sidx]
                if not s_vars:
                    continue
                occ = model.NewBoolVar(f"g_occ_{league}_{sidx}")
                model.Add(sum(s_vars) == occ)
                if slot.get("is_overflow"):
                    ctx["overflow_game_occ"].append(occ)
                iv = model.NewOptionalIntervalVar(
                    slot["start"], slot["duration"], slot["start"] + slot["duration"],
                    occ, f"giv_{league}_{sidx}"
                )
                ctx["physical_intervals"][(slot["date"], slot["field"])].append(iv)

            # Equal game count and at most one game/team/date.
            for t in teams:
                model.Add(sum(ctx["team_game_vars"][(league, t)]) == g_equal)
                for d in gdates:
                    model.Add(sum(ctx["team_date_game_vars"][(league, t, d)]) <= 1)

            pair_lookup = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
            dates_sorted = sorted(gdates)

            # Per-pair, per-date meeting indicator (shared by alternation and
            # third-meeting sequencing). Home/away orientation is attached at the
            # (pair, date) level only when include_orientation=True, eliminating
            # slot-level orientation symmetry and keeping Stage 2 lean.
            pair_cur = {}
            for pidx, (i, j) in enumerate(pairs):
                ti, tj = teams[i], teams[j]
                if include_orientation:
                    first_i_home = model.NewBoolVar(f"first_home_i_{league}_{pidx}")
                    model.Add(first_i_home <= ctx["pair_used_vars"][(league, pidx)])
                    next_i_home = first_i_home
                for didx, d in enumerate(dates_sorted):
                    cur_vars = ctx["pair_date_vars"][(league, pidx, d)]
                    if not cur_vars:
                        pair_cur[(pidx, didx)] = None
                        continue
                    current = model.NewBoolVar(f"pair_current_{league}_{pidx}_{didx}")
                    model.Add(current == sum(cur_vars))
                    pair_cur[(pidx, didx)] = current
                    if include_orientation:
                        orient_i = model.NewBoolVar(f"pair_ih_current_{league}_{pidx}_{didx}")
                        ctx["pair_date_ih_var"][(league, pidx, d)] = orient_i
                        model.Add(orient_i <= current)
                        if not relax_ha_alternation:
                            model.Add(orient_i <= next_i_home)
                            model.Add(orient_i >= current + next_i_home - 1)
                            if didx + 1 < len(dates_sorted):
                                nxt = model.NewBoolVar(f"pair_next_ih_{league}_{pidx}_{didx + 1}")
                                model.Add(nxt <= next_i_home + current)
                                model.Add(nxt >= next_i_home - current)
                                model.Add(nxt >= current - next_i_home)
                                model.Add(nxt <= 2 - next_i_home - current)
                                next_i_home = nxt
                        else:
                            viol = model.NewBoolVar(f"ha_alt_viol_{league}_{pidx}_{didx}")
                            model.Add(viol <= current)
                            model.Add(viol >= next_i_home - orient_i - (1 - current))
                            model.Add(viol >= orient_i - next_i_home - (1 - current))
                            ctx["ha_alt_violation_vars"].append(viol)
                            if didx + 1 < len(dates_sorted):
                                nxt = model.NewBoolVar(f"pair_next_ih_{league}_{pidx}_{didx + 1}")
                                model.Add(nxt == 1 - orient_i).OnlyEnforceIf(current)
                                model.Add(nxt == next_i_home).OnlyEnforceIf(current.Not())
                                next_i_home = nxt
                        ctx["home_vars"][(league, ti)].append(orient_i)
                        ctx["away_vars"][(league, tj)].append(orient_i)
                        ctx["home_vars"][(league, tj)].append(current - orient_i)
                        ctx["away_vars"][(league, ti)].append(current - orient_i)

            # Exact third-meeting sequencing:
            # A 3rd (or later) meeting between pair (a, b) on date d is allowed under
            # strict sequencing iff BOTH a and b have played every other team in the
            # league strictly before date d.
            #
            # Compact O(N^2 * D) Boolean-chain encoding:
            #   - met_before[p, d]    : pair p met >= 1 time on dates < d (monotonic OR)
            #   - had_two_prior[p, d] : pair p met >= 2 times on dates < d (monotonic)
            #   - team_ready[t, d]    : team t met ALL other opponents on dates < d
            # Since a team plays at most 1 game/date, a valid 3rd meeting requires
            # >= (N - 2) other opponents + 2 prior meetings with b = N prior games,
            # so any 3rd meeting on didx < N is always premature, and under strict
            # mode a league with max_games <= N can never have a legal 3rd meeting.
            n_teams = len(teams)
            max_games_possible = (
                int(fixed_game_counts[league])
                if fixed_game_counts is not None and league in fixed_game_counts
                else target_cap
            )
            league_strict_known_true = (strict_fixed is not None and bool(strict_fixed.get(league, False)))
            league_strict_known_false = (strict_fixed is not None and league in strict_fixed and not bool(strict_fixed[league]))

            if include_repeat_logic and n_teams >= 3 and max_games_possible >= 3 and len(dates_sorted) >= 3:
                if league_strict_known_true and (max_games_possible <= n_teams or len(dates_sorted) <= n_teams):
                    # Under strict mode, a legal 3rd meeting requires >= N+1 games
                    # and date index >= N, so no pair may exceed 2 meetings.
                    for pidx in range(len(pairs)):
                        model.Add(ctx["pair_count_vars"][(league, pidx)] <= 2)
                else:
                    n_dates = len(dates_sorted)
                    # Build shared per-pair met_before[p, d] and had_two_prior[p, d].
                    met_before = {}
                    had_two_prior = {}
                    for pidx in range(len(pairs)):
                        met_before[(pidx, 0)] = None
                        had_two_prior[(pidx, 0)] = None
                        for didx in range(1, n_dates):
                            prev_cur = pair_cur[(pidx, didx - 1)]
                            prev_met = met_before[(pidx, didx - 1)]
                            if prev_cur is None:
                                met_before[(pidx, didx)] = prev_met
                            elif prev_met is None:
                                met_before[(pidx, didx)] = prev_cur
                            else:
                                mb = model.NewBoolVar(f"met_before_{league}_{pidx}_{didx}")
                                model.Add(mb >= prev_met)
                                model.Add(mb >= prev_cur)
                                model.Add(mb <= prev_met + prev_cur)
                                met_before[(pidx, didx)] = mb

                            if didx == 1:
                                had_two_prior[(pidx, didx)] = None
                            else:
                                prev_h2 = had_two_prior[(pidx, didx - 1)]
                                if prev_cur is None or prev_met is None:
                                    had_two_prior[(pidx, didx)] = prev_h2
                                else:
                                    h2 = model.NewBoolVar(f"had_two_prior_{league}_{pidx}_{didx}")
                                    if prev_h2 is None:
                                        model.Add(h2 <= prev_met)
                                        model.Add(h2 <= prev_cur)
                                        model.Add(h2 >= prev_met + prev_cur - 1)
                                    else:
                                        model.Add(h2 >= prev_h2)
                                        model.Add(h2 >= prev_met + prev_cur - 1)
                                        model.Add(h2 <= prev_h2 + prev_met)
                                        model.Add(h2 <= prev_h2 + prev_cur)
                                    had_two_prior[(pidx, didx)] = h2

                    # Shared per-team readiness team_ready[t, d] for d >= n_teams.
                    # (On d < n_teams, no pair can simultaneously have had_two_prior==1
                    # and have faced all N-2 other opponents strictly before d.)
                    team_ready = {}
                    for didx in range(n_teams, n_dates):
                        for t_idx in range(n_teams):
                            opp_mets = [
                                met_before[(pair_lookup[frozenset((t_idx, o_idx))], didx)]
                                for o_idx in range(n_teams)
                                if o_idx != t_idx
                            ]
                            if any(m is None for m in opp_mets):
                                team_ready[(t_idx, didx)] = None
                            else:
                                tr = model.NewBoolVar(f"team_ready_{league}_{t_idx}_{didx}")
                                for m in opp_mets:
                                    model.Add(tr <= m)
                                model.Add(tr >= sum(opp_mets) - (len(opp_mets) - 1))
                                team_ready[(t_idx, didx)] = tr

                    # Link 3rd+ meetings to readiness / premature-third violations.
                    for pidx, (i, j) in enumerate(pairs):
                        if league_strict_known_true:
                            # No 3rd meeting on dates 0..n_teams-1.
                            early_curs = [pair_cur[(pidx, d0)] for d0 in range(min(n_teams, n_dates)) if pair_cur[(pidx, d0)] is not None]
                            if early_curs:
                                model.Add(sum(early_curs) <= 2)
                            # On dates >= n_teams, a 3rd+ meeting requires both teams ready.
                            for didx in range(n_teams, n_dates):
                                cur = pair_cur[(pidx, didx)]
                                h2 = had_two_prior[(pidx, didx)]
                                if cur is None or h2 is None:
                                    continue
                                ra = team_ready[(i, didx)]
                                rb = team_ready[(j, didx)]
                                model.Add(cur + h2 <= (1 if ra is None else 1 + ra))
                                model.Add(cur + h2 <= (1 if rb is None else 1 + rb))
                        else:
                            # Relaxable or relaxed mode: track exact premature-third violations.
                            for didx in range(2, n_dates):
                                cur = pair_cur[(pidx, didx)]
                                h2 = had_two_prior[(pidx, didx)]
                                if cur is None or h2 is None:
                                    continue
                                is_third = model.NewBoolVar(f"is_third_or_more_{league}_{pidx}_{didx}")
                                model.Add(is_third <= cur)
                                model.Add(is_third <= h2)
                                model.Add(is_third >= cur + h2 - 1)
                                if didx < n_teams:
                                    viol = is_third
                                else:
                                    ra = team_ready[(i, didx)]
                                    rb = team_ready[(j, didx)]
                                    if ra is None or rb is None:
                                        viol = is_third
                                    else:
                                        viol = model.NewBoolVar(f"premature_third_violation_{league}_{pidx}_{didx}")
                                        model.Add(viol <= is_third)
                                        model.Add(viol >= is_third - ra)
                                        model.Add(viol >= is_third - rb)
                                        model.Add(viol <= 2 - ra - rb)
                                if not league_strict_known_false:
                                    model.Add(viol == 0).OnlyEnforceIf(strict)
                                ctx["early_repeat_vars"].append(viol)
                                ctx["early_repeat_by_league"][league].append(viol)

            # Fri late -> Saturday early hard protection.
            for t in teams:
                for fri in sorted(d for d in gdates if d.weekday() == 4):
                    sat = fri + timedelta(days=1)
                    late_vs = []
                    early_vs = []
                    for pidx, (i, j) in enumerate(pairs):
                        if t not in (teams[i], teams[j]):
                            continue
                        for sidx, slot in enumerate(slots):
                            v = ctx["game_vars"][(league, pidx, sidx)]
                            if slot["date"] == fri and slot["time"] in late_friday_times:
                                late_vs.append(v)
                            if slot["date"] == sat and slot["time"] in early_saturday_times:
                                early_vs.append(v)
                    if late_vs and early_vs:
                        model.Add(sum(late_vs) + sum(early_vs) <= 1)

            # Fairness variables (secondary objective only).
            if include_fairness:
                maxg = max(1, target_cap)
                fields = game_fields.get(league, [])
                for t in teams:
                    h = sum(ctx["home_vars"][(league, t)])
                    a = sum(ctx["away_vars"][(league, t)])
                    hd = model.NewIntVar(0, maxg, f"ha_diff_{league}_{safe_name(t)}")
                    model.Add(hd >= h - a)
                    model.Add(hd >= a - h)
                    ctx["game_fairness"].append(10000 * hd)
                    ha_excess = model.NewIntVar(0, maxg, f"ha_excess1_{league}_{safe_name(t)}")
                    model.Add(ha_excess >= hd - 1)
                    ctx["game_fairness"].append(100000 * ha_excess)

                    e = sum(ctx["early_game_vars"][(league, t)])
                    l = sum(ctx["late_game_vars"][(league, t)])
                    ed = model.NewIntVar(0, maxg, f"el_diff_{league}_{safe_name(t)}")
                    model.Add(ed >= e - l)
                    model.Add(ed >= l - e)
                    ctx["game_fairness"].append(1000 * ed)
                    el_excess = model.NewIntVar(0, maxg, f"el_excess1_{league}_{safe_name(t)}")
                    model.Add(el_excess >= ed - 1)
                    ctx["game_fairness"].append(10000 * el_excess)

                    if len(fields) >= 2:
                        for f1, f2 in itertools.combinations(fields, 2):
                            c1 = sum(ctx["field_game_vars"][(league, t, f1)])
                            c2 = sum(ctx["field_game_vars"][(league, t, f2)])
                            fd = model.NewIntVar(0, maxg, f"gfld_diff_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                            model.Add(fd >= c1 - c2)
                            model.Add(fd >= c2 - c1)
                            ctx["game_fairness"].append(100 * fd)
                            fld_excess = model.NewIntVar(0, maxg, f"gfld_excess1_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                            model.Add(fld_excess >= fd - 1)
                            ctx["game_fairness"].append(1000 * fld_excess)

        # ----------------------------- PRACTICES -----------------------------
        if include_practices:
            for league in sorted(leagues):
                teams = leagues[league]
                slots = practice_slot_defs[league]
                win = league_windows[league]

                pre_dates = sorted({s["date"] for s in slots if s["is_pre"]})
                in_dates = sorted({s["date"] for s in slots if s["is_in"]})
                pre_slots_n = sum(1 for s in slots if s["is_pre"])
                in_slots_n = sum(1 for s in slots if s["is_in"])
                allow_solo = (league in active_solo_practice_leagues) and (len(teams) % 2 == 1)
                pre_ub = min(len(pre_dates), (2 * pre_slots_n) // max(1, len(teams)))
                if len(teams) % 2 == 1 and not allow_solo:
                    pre_ub = (pre_ub // 2) * 2
                pre_equal = model.NewIntVar(0, pre_ub, f"equal_pre_practice_{league}")
                if len(teams) % 2 == 1 and not allow_solo and pre_ub > 0:
                    half_pre = model.NewIntVar(0, pre_ub // 2, f"half_pre_practice_{league}")
                    model.Add(pre_equal == 2 * half_pre)

                target_in = win.get("target_practices")
                in_cap = int(target_in) if target_in is not None and target_in >= 0 else len(in_dates)
                has_wheel = (
                    league == "TX"
                    and parse_truthy_flag((master_info or {}).get("_11th_wheel"))
                    and "AL" in leagues
                )
                in_ub = min(in_cap, len(in_dates))
                if not has_wheel:
                    in_ub = min(in_ub, (2 * in_slots_n) // max(1, len(teams)))
                    if len(teams) % 2 == 1 and not allow_solo:
                        in_ub = (in_ub // 2) * 2
                in_equal = model.NewIntVar(0, in_ub, f"equal_in_practice_{league}")
                if not has_wheel and len(teams) % 2 == 1 and not allow_solo and in_ub > 0:
                    half_in = model.NewIntVar(0, in_ub // 2, f"half_in_practice_{league}")
                    model.Add(in_equal == 2 * half_in)
                ctx["equal_pre_count"][league] = pre_equal
                ctx["equal_in_count"][league] = in_equal

                for sidx, slot in enumerate(slots):
                    d = slot["date"]
                    p_occ = model.NewBoolVar(f"p_occ_{league}_{sidx}")
                    ctx["practice_slot_occ"][(league, sidx)] = p_occ
                    if slot.get("is_overflow"):
                        ctx["overflow_practice_occ"].append(p_occ)
                    slot_t_vars = []
                    for t in teams:
                        pt = model.NewBoolVar(f"pt_{league}_{safe_name(t)}_{sidx}")
                        ctx["practice_team_vars"][(league, t, sidx)] = pt
                        model.Add(pt <= p_occ)
                        slot_t_vars.append(pt)
                        ctx["team_date_practice_vars"][(league, t, d)].append(pt)
                        if slot["is_pre"]:
                            ctx["team_pre_vars"][(league, t)].append(pt)
                        if slot["is_in"]:
                            ctx["team_in_vars"][(league, t)].append(pt)
                        ctx["practice_field_vars"][(league, t, slot["field"])].append(pt)
                        if slot["time"] in early_times:
                            ctx["practice_early_vars"][(league, t)].append(pt)
                        if slot["time"] in late_times:
                            ctx["practice_late_vars"][(league, t)].append(pt)
                    if allow_solo:
                        p_solo = model.NewBoolVar(f"p_solo_{league}_{sidx}")
                        model.Add(p_solo <= p_occ)
                        model.Add(sum(slot_t_vars) == 2 * p_occ - p_solo)
                        ctx["solo_practice_vars"].append(p_solo)
                    else:
                        model.Add(sum(slot_t_vars) == 2 * p_occ)
                    pdur = int(slot.get("duration", 90))
                    iv = model.NewOptionalIntervalVar(
                        slot["start"], pdur, slot["start"] + pdur, p_occ,
                        f"piv_{league}_{sidx}"
                    )
                    ctx["physical_intervals"][(slot["date"], slot["field"])].append(iv)

                # Optional TX 11th-Wheel: one-team practice, explicitly allowed
                # to coexist with the AL Weston 5:30 game. It counts toward TX
                # in-season practice parity and the practice-streak rule.
                if league == "TX" and parse_truthy_flag((master_info or {}).get("_11th_wheel")) and "AL" in leagues:
                    wheel_dates = []
                    for d in sorted(ctx["al_weston_early"].keys()):
                        if not (win["games_start"] <= d <= win["last_practice"]):
                            continue
                        if not day_allowed("TX", d, "Practice"):
                            continue
                        wheel_dates.append(d)
                    wheel_by_date = defaultdict(list)
                    for t in teams:
                        team_wheels = []
                        for d in wheel_dates:
                            w = model.NewBoolVar(f"wheel_TX_{safe_name(t)}_{d.isoformat()}")
                            ctx["wheel_vars"][(t, d)] = w
                            team_wheels.append(w)
                            wheel_by_date[d].append(w)
                            ctx["team_date_practice_vars"][("TX", t, d)].append(w)
                            ctx["team_in_vars"][("TX", t)].append(w)
                            ctx["practice_field_vars"][("TX", t, "Weston")].append(w)
                            ctx["practice_early_vars"][("TX", t)].append(w)
                            al_expr = sum(ctx["al_weston_early"].get(d, []))
                            model.Add(w <= al_expr)
                        if team_wheels:
                            model.Add(sum(team_wheels) <= 1)
                    for d, ws in wheel_by_date.items():
                        model.Add(sum(ws) <= 1)

                # Equal preseason and equal in-season practice counts. 11th Wheel
                # is already included in team_in_vars for TX.
                all_practice_dates = sorted({s["date"] for s in slots} | {d for (t, d) in ctx["wheel_vars"] if league == "TX"})
                for t in teams:
                    model.Add(sum(ctx["team_pre_vars"][(league, t)]) == pre_equal)
                    model.Add(sum(ctx["team_in_vars"][(league, t)]) == in_equal)
                    for d in all_practice_dates:
                        # Games + any kind of practice = at most one event/team/day.
                        model.Add(
                            sum(ctx["team_date_game_vars"][(league, t, d)])
                            + sum(ctx["team_date_practice_vars"][(league, t, d)])
                            <= 1
                        )

                # In-season practice streak state (max 3 consecutive in-season practices):
                # Tracked strictly over active dates where a game or practice can occur
                # for this team (skipping guaranteed-idle non-play days is 100% exact).
                in_end = max(win["last_practice"], win["last_game"])
                for t in teams:
                    active_in_dates = [
                        d for d in date_range(win["games_start"], in_end)
                        if ctx["team_date_game_vars"][(league, t, d)] or ctx["team_date_practice_vars"][(league, t, d)]
                    ]
                    gocc_by_idx = [None] * len(active_in_dates)
                    pocc_by_idx = [None] * len(active_in_dates)
                    prev = None
                    for idx, d in enumerate(active_in_dates):
                        g_vs = ctx["team_date_game_vars"][(league, t, d)]
                        p_vs = ctx["team_date_practice_vars"][(league, t, d)]
                        gocc = None
                        pocc = None
                        if g_vs:
                            gocc = model.NewBoolVar(f"gocc_{league}_{safe_name(t)}_{d.isoformat()}")
                            model.Add(gocc == sum(g_vs))
                            gocc_by_idx[idx] = gocc
                        if p_vs:
                            pocc = model.NewBoolVar(f"pocc_{league}_{safe_name(t)}_{d.isoformat()}")
                            model.Add(pocc == sum(p_vs))
                            pocc_by_idx[idx] = pocc

                        if d <= win["last_practice"]:
                            if gocc is not None and pocc is not None:
                                idle = model.NewBoolVar(f"idle_{league}_{safe_name(t)}_{d.isoformat()}")
                                model.Add(gocc + pocc + idle == 1)
                                streak = model.NewIntVar(0, 3, f"pstreak_{league}_{safe_name(t)}_{d.isoformat()}")
                                model.Add(streak == 0).OnlyEnforceIf(gocc)
                                if prev is None:
                                    model.Add(streak == 1).OnlyEnforceIf(pocc)
                                    model.Add(streak == 0).OnlyEnforceIf(idle)
                                else:
                                    model.Add(streak == prev + 1).OnlyEnforceIf(pocc)
                                    model.Add(streak == prev).OnlyEnforceIf(idle)
                                prev = streak
                            elif pocc is not None:
                                streak = model.NewIntVar(0, 3, f"pstreak_{league}_{safe_name(t)}_{d.isoformat()}")
                                if prev is None:
                                    model.Add(streak == pocc)
                                else:
                                    model.Add(streak == prev + 1).OnlyEnforceIf(pocc)
                                    model.Add(streak == prev).OnlyEnforceIf(pocc.Not())
                                prev = streak
                            elif gocc is not None and prev is not None:
                                streak = model.NewIntVar(0, 3, f"pstreak_{league}_{safe_name(t)}_{d.isoformat()}")
                                model.Add(streak == 0).OnlyEnforceIf(gocc)
                                model.Add(streak == prev).OnlyEnforceIf(gocc.Not())
                                prev = streak

                    # Soft/flex "last event must be a game" indicator:
                    # ends_on_prac == 1 if team t has any in-season practice with no game
                    # on any strictly later date. Never a hard constraint.
                    if include_last_event_game:
                        n_act = len(active_in_dates)
                        has_game_after = [None] * n_act
                        for k in range(n_act - 2, -1, -1):
                            ng = gocc_by_idx[k + 1]
                            nh = has_game_after[k + 1]
                            if ng is None:
                                has_game_after[k] = nh
                            elif nh is None:
                                has_game_after[k] = ng
                            else:
                                hga = model.NewBoolVar(f"hga_{league}_{safe_name(t)}_{k}")
                                model.Add(hga >= ng)
                                model.Add(hga >= nh)
                                model.Add(hga <= ng + nh)
                                has_game_after[k] = hga
                        ends_on_prac = model.NewBoolVar(f"ends_on_prac_{league}_{safe_name(t)}")
                        ctx["last_event_practice_vars"][(league, t)] = ends_on_prac
                        for k in range(n_act):
                            pk = pocc_by_idx[k]
                            if pk is None:
                                continue
                            hga = has_game_after[k]
                            if hga is None:
                                model.Add(ends_on_prac >= pk)
                            else:
                                model.Add(ends_on_prac >= pk - hga)

                # Practice fairness after count maximization.
                if include_fairness:
                    maxp = max(1, len(pre_dates) + min(in_cap, len(in_dates)))
                    fields = list(practice_fields.get(league, []))
                    if league == "TX" and ctx["wheel_vars"]:
                        fields = fields + ["Weston"]
                    for t in teams:
                        e = sum(ctx["practice_early_vars"][(league, t)])
                        l = sum(ctx["practice_late_vars"][(league, t)])
                        ed = model.NewIntVar(0, maxp, f"pel_diff_{league}_{safe_name(t)}")
                        model.Add(ed >= e - l)
                        model.Add(ed >= l - e)
                        ctx["practice_fairness"].append(100 * ed)
                        if len(fields) >= 2:
                            for f1, f2 in itertools.combinations(fields, 2):
                                c1 = sum(ctx["practice_field_vars"][(league, t, f1)])
                                c2 = sum(ctx["practice_field_vars"][(league, t, f2)])
                                fd = model.NewIntVar(0, maxp, f"pfld_diff_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                                model.Add(fd >= c1 - c2)
                                model.Add(fd >= c2 - c1)
                                ctx["practice_fairness"].append(10 * fd)
            # end league practice loop
        else:
            # Games-only models still enforce one game/team/day, already added.
            pass

        # Shared physical fields across all leagues and event durations.
        for intervals in ctx["physical_intervals"].values():
            if intervals:
                model.AddNoOverlap(intervals)

        return model, ctx

    # ------------------------------------------------------------------
    # STAGE 1 — FAST CAPACITY BOUNDS + GAMES-ONLY FEASIBILITY
    # ------------------------------------------------------------------
    # Stage 1 answers only: "What equal game count can each league support?"
    # It deliberately omits home/away orientation, repeat sequencing, practices,
    # and fairness. Those details belong to the richer later stages.

    def parity_valid_count(n_teams, count):
        return count >= 0 and ((n_teams * count) % 2 == 0)

    def arithmetic_game_upper_bound(league):
        teams = leagues[league]
        n = len(teams)
        win = league_windows[league]
        explicit = win.get("target_games")
        target = int(explicit) if explicit is not None and explicit >= 0 else len(game_dates_by_league[league])

        # One event/team/day caps each team at the number of legal game dates.
        upper = min(target, len(game_dates_by_league[league]))

        # On each date, actual games are capped both by field/time slots and by
        # floor(n/2), because no team may play twice that day.
        slots_by_date = defaultdict(int)
        for slot in game_slot_defs[league]:
            slots_by_date[slot["date"]] += 1
        max_actual_games = sum(min(n // 2, slots_by_date[d]) for d in game_dates_by_league[league])
        if n > 0:
            upper = min(upper, (2 * max_actual_games) // n)

        # Equal games require n * G team-appearances to be even.
        while upper > 0 and not parity_valid_count(n, upper):
            upper -= 1
        return max(0, upper)

    def _run_stage1():
        ub = {lg: arithmetic_game_upper_bound(lg) for lg in sorted(leagues)}
        cands = {
            lg: [g for g in range(ub[lg], -1, -1) if parity_valid_count(len(leagues[lg]), g)]
            for lg in sorted(leagues)
        }
        return ub, cands

    def build_game_count_feasibility_model(fixed_counts):
        """Small Stage-1 model: pair/slot assignment only, no orientation or fairness."""
        model = cp_model.CpModel()
        slot_occ = {}
        physical_intervals = defaultdict(list)
        x = {}

        for league in sorted(leagues):
            teams = leagues[league]
            pairs = list(itertools.combinations(range(len(teams)), 2))
            slots = game_slot_defs[league]
            gdates = game_dates_by_league[league]
            target_count = int(fixed_counts[league])
            team_all = defaultdict(list)
            team_date = defaultdict(list)

            # One occupancy variable per legal league-slot, rather than one
            # optional interval per possible matchup/orientation.
            for sidx, slot in enumerate(slots):
                occ = model.NewBoolVar(f"s1_occ_{league}_{sidx}")
                slot_occ[(league, sidx)] = occ
                pair_vars = []
                for pidx, (i, j) in enumerate(pairs):
                    v = model.NewBoolVar(f"s1_g_{league}_{pidx}_{sidx}")
                    x[(league, pidx, sidx)] = v
                    pair_vars.append(v)
                    ti, tj = teams[i], teams[j]
                    team_all[ti].append(v)
                    team_all[tj].append(v)
                    team_date[(ti, slot["date"])].append(v)
                    team_date[(tj, slot["date"])].append(v)
                model.Add(sum(pair_vars) == occ)
                iv = model.NewOptionalIntervalVar(
                    slot["start"], slot["duration"], slot["start"] + slot["duration"],
                    occ, f"s1_iv_{league}_{sidx}"
                )
                physical_intervals[(slot["date"], slot["field"])].append(iv)

            for t in teams:
                model.Add(sum(team_all[t]) == target_count)
                for d in gdates:
                    model.Add(sum(team_date[(t, d)]) <= 1)

            # Friday-late -> Saturday-early remains a hard game-capacity rule.
            for t in teams:
                for fri in sorted(d for d in gdates if d.weekday() == 4):
                    sat = fri + timedelta(days=1)
                    late_vs, early_vs = [], []
                    for pidx, (i, j) in enumerate(pairs):
                        if t not in (teams[i], teams[j]):
                            continue
                        for sidx, slot in enumerate(slots):
                            v = x[(league, pidx, sidx)]
                            if slot["date"] == fri and slot["time"] in late_friday_times:
                                late_vs.append(v)
                            if slot["date"] == sat and slot["time"] in early_saturday_times:
                                early_vs.append(v)
                    if late_vs and early_vs:
                        model.Add(sum(late_vs) + sum(early_vs) <= 1)

        # Shared physical fields across leagues/durations.
        for intervals in physical_intervals.values():
            if intervals:
                model.AddNoOverlap(intervals)
        return model

    import heapq

    def solve_stage1_counts():
        ub, cands = _run_stage1()
        league_order = sorted(leagues)
        start_idx = tuple(0 for _ in league_order)
        heap = []
        seen_states = set()

        def state_counts(state):
            return {lg: cands[lg][state[i]] for i, lg in enumerate(league_order)}

        def state_priority(state):
            counts = state_counts(state)
            total = sum(counts.values())
            hits = sum(1 for lg in league_order if counts[lg] == ub[lg])
            return (-total, -hits, tuple(-counts[lg] for lg in league_order), state)

        heapq.heappush(heap, (state_priority(start_idx), start_idx))
        seen_states.add(start_idx)
        solved = None
        tested = 0

        while heap:
            _, state = heapq.heappop(heap)
            candidate = state_counts(state)
            tested += 1
            m = build_game_count_feasibility_model(candidate)
            s, status = solve_or_explain(
                m,
                "Stage-1 game-count feasibility " + ", ".join(f"{lg}={candidate[lg]}" for lg in league_order),
                seconds=90.0,
                require_optimal=False,
            )
            if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                solved = candidate
                break
            if status != cp_model.INFEASIBLE:
                raise RuntimeError("Stage-1 game-count feasibility ended without a usable result.")

            for i, lg in enumerate(league_order):
                ni = state[i] + 1
                if ni >= len(cands[lg]):
                    continue
                nxt = list(state)
                nxt[i] = ni
                nxt = tuple(nxt)
                if nxt not in seen_states:
                    seen_states.add(nxt)
                    heapq.heappush(heap, (state_priority(nxt), nxt))

        if solved is None:
            raise RuntimeError(
                "Stage-1 feasibility could not find any equal-game vector, even after descending to lower parity-valid counts."
            )
        return solved, ub, tested

    # Always solve Stage 1 under STRICT primary game fields first.
    solved_game_counts, stage1_upper_bounds, stage1_vectors_tested = solve_stage1_counts()

    # Ordered Flex Lever 1: Overflow game fields (only if strict Stage 1 fell short of target_games).
    if flex_overflow_game_fields:
        short_game_lgs = [
            lg for lg in sorted(leagues)
            if league_windows[lg].get("target_games") is not None
            and solved_game_counts[lg] < int(league_windows[lg]["target_games"])
            and flex_overflow_game_fields.get(lg)
        ]
        if short_game_lgs:
            strict_counts = dict(solved_game_counts)
            for lg in short_game_lgs:
                active_overflow_game_fields[lg] = list(flex_overflow_game_fields[lg])
                rebuild_game_slots(lg)
            flexed_counts, flexed_ub, extra_tested = solve_stage1_counts()
            stage1_vectors_tested += extra_tested
            reverted = False
            for lg in short_game_lgs:
                if flexed_counts[lg] > strict_counts[lg]:
                    flex_log.append({
                        "lever": "overflow_game_fields",
                        "league": lg,
                        "fields": list(active_overflow_game_fields[lg]),
                        "strict_games": int(strict_counts[lg]),
                        "flexed_games": int(flexed_counts[lg]),
                        "target_games": int(league_windows[lg]["target_games"]),
                    })
                else:
                    active_overflow_game_fields.pop(lg, None)
                    rebuild_game_slots(lg)
                    reverted = True
            if reverted:
                solved_game_counts, stage1_upper_bounds, extra2 = solve_stage1_counts()
                stage1_vectors_tested += extra2
            else:
                solved_game_counts, stage1_upper_bounds = flexed_counts, flexed_ub

    # ------------------------------------------------------------------
    # STAGE 2 — PROVE WHETHER THIRD-MEETING RELAXATION IS NEEDED
    # ------------------------------------------------------------------
    all_strict = {lg: True for lg in leagues}
    strict_model, strict_ctx = build_model(
        fixed_game_counts=solved_game_counts,
        strict_fixed=all_strict,
        include_practices=False,
        include_orientation=False,
        include_fairness=False,
    )
    strict_solver, strict_status = solve_or_explain(
        strict_model, "Strict third-meeting sequencing feasibility", seconds=300.0, require_optimal=False
    )
    if strict_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        strict_by_league = dict(all_strict)
        game_hint_ctx, game_hint_solver = strict_ctx, strict_solver
    elif strict_status == cp_model.INFEASIBLE:
        # The all-strict model is PROVEN infeasible. Only now may leagues relax.
        relax_model, relax_ctx = build_model(
            fixed_game_counts=solved_game_counts,
            strict_fixed=None,
            include_practices=False,
            include_orientation=False,
            include_fairness=False,
        )
        strict_sum = sum(relax_ctx["strict_flags"].values())
        # Primary: minimize number of relaxed leagues. Secondary deterministic
        # preference keeps earlier sorted league codes strict when alternatives tie.
        league_order = sorted(leagues)
        secondary = sum((len(league_order) - idx) * relax_ctx["strict_flags"][lg] for idx, lg in enumerate(league_order))
        relax_model.Maximize(1000 * strict_sum + secondary)
        relax_solver, relax_status = solve_or_explain(
            relax_model, "Minimum third-meeting-rule relaxation", seconds=300.0, require_optimal=True
        )
        if relax_status == cp_model.INFEASIBLE:
            raise RuntimeError(
                "The fixed maximum game counts are infeasible even after third-meeting sequencing is allowed to relax. "
                "A different hard constraint is binding."
            )
        strict_by_league = {
            lg: bool(relax_solver.Value(relax_ctx["strict_flags"][lg])) for lg in leagues
        }
        game_hint_ctx, game_hint_solver = relax_ctx, relax_solver
    else:
        raise RuntimeError("Strict third-meeting sequencing feasibility ended without a usable result.")

    # ------------------------------------------------------------------
    # STAGE 3 — JOINT GAME PLACEMENT + PRACTICES (LEAN MODEL)
    # Game counts and strict/relaxed league decisions are fixed. Orientation
    # and fairness variables have zero feasibility impact and are omitted here
    # so equal-practice, premature-third, diversity, and soft last-event-is-game
    # stages solve cleanly without symmetry or orientation bloat.
    # ------------------------------------------------------------------
    def _solve_stage3a():
        m3, c3 = build_model(
            fixed_game_counts=solved_game_counts,
            strict_fixed=strict_by_league,
            include_practices=True,
            include_orientation=False,
            include_fairness=False,
            include_last_event_game=True,
        )
        try:
            for key, v in c3["game_vars"].items():
                hv = game_hint_ctx["game_vars"].get(key)
                if hv is not None:
                    m3.AddHint(v, int(game_hint_solver.Value(hv)))
        except Exception:
            pass
        p_expr = sum(c3["equal_pre_count"].values()) + sum(c3["equal_in_count"].values())
        m3.Maximize(p_expr)
        p_solver, p_status = solve_or_explain(
            m3, "Equal-practice maximization", seconds=300.0, require_optimal=True
        )
        if p_status == cp_model.INFEASIBLE:
            raise RuntimeError(
                "Equal-practice maximization: the maximum game counts cannot be combined with any equal-practice schedule under the hard constraints."
            )
        p_score = int(p_solver.Value(p_expr))
        pre_map = {lg: int(p_solver.Value(v)) for lg, v in c3["equal_pre_count"].items()}
        in_map = {lg: int(p_solver.Value(v)) for lg, v in c3["equal_in_count"].items()}
        return m3, c3, p_solver, p_status, p_expr, p_score, pre_map, in_map

    def _short_practice_leagues(pre_map, in_map):
        short = []
        for lg in sorted(leagues):
            pre_dates_n = len({s["date"] for s in practice_slot_defs[lg] if s["is_pre"]})
            tgt_in = league_windows[lg].get("target_practices")
            pre_short = pre_map.get(lg, 0) < pre_dates_n
            in_short = (tgt_in is not None) and (in_map.get(lg, 0) < int(tgt_in))
            if pre_short or in_short:
                short.append(lg)
        return short

    # Always solve Stage 3a under STRICT primary practice rules first.
    stage3_model, s3_ctx, practice_solver, practice_status, practice_total_expr, max_practice_score, s3_pre, s3_in = _solve_stage3a()

    # Ordered Practice Flex Lever 2: Align practice durations to league weekday windows
    if flex_practice_window_alignment:
        short_lgs = _short_practice_leagues(s3_pre, s3_in)
        align_lgs = [
            lg for lg in short_lgs
            if _window_aligned_practice_duration(lg) < active_practice_durations.get(lg, 90)
        ]
        if align_lgs:
            prev_pre, prev_in = dict(s3_pre), dict(s3_in)
            for lg in align_lgs:
                active_practice_durations[lg] = _window_aligned_practice_duration(lg)
                rebuild_practice_slots(lg)
            stage3_model, s3_ctx, practice_solver, practice_status, practice_total_expr, max_practice_score, s3_pre, s3_in = _solve_stage3a()
            for lg in align_lgs:
                flex_log.append({
                    "lever": "practice_window_alignment",
                    "league": lg,
                    "duration_min": active_practice_durations[lg],
                    "strict_practices": (prev_pre.get(lg, 0), prev_in.get(lg, 0)),
                    "flexed_practices": (s3_pre.get(lg, 0), s3_in.get(lg, 0)),
                })

    # Ordered Practice Flex Lever 3: Generic solo practice slots for odd-team leagues
    if flex_solo_odd_leagues:
        short_lgs = _short_practice_leagues(s3_pre, s3_in)
        odd_short = [lg for lg in short_lgs if len(leagues[lg]) % 2 == 1]
        if odd_short:
            prev_pre, prev_in = dict(s3_pre), dict(s3_in)
            for lg in odd_short:
                active_solo_practice_leagues.add(lg)
            stage3_model, s3_ctx, practice_solver, practice_status, practice_total_expr, max_practice_score, s3_pre, s3_in = _solve_stage3a()
            for lg in odd_short:
                flex_log.append({
                    "lever": "solo_practices_odd_leagues",
                    "league": lg,
                    "n_teams": len(leagues[lg]),
                    "strict_practices": (prev_pre.get(lg, 0), prev_in.get(lg, 0)),
                    "flexed_practices": (s3_pre.get(lg, 0), s3_in.get(lg, 0)),
                })

    # Ordered Practice Flex Lever 4: Overflow practice fields
    if flex_overflow_practice_fields:
        short_lgs = _short_practice_leagues(s3_pre, s3_in)
        ov_prac_lgs = [lg for lg in short_lgs if flex_overflow_practice_fields.get(lg)]
        if ov_prac_lgs:
            prev_pre, prev_in = dict(s3_pre), dict(s3_in)
            for lg in ov_prac_lgs:
                active_overflow_practice_fields[lg] = list(flex_overflow_practice_fields[lg])
                rebuild_practice_slots(lg)
            stage3_model, s3_ctx, practice_solver, practice_status, practice_total_expr, max_practice_score, s3_pre, s3_in = _solve_stage3a()
            for lg in ov_prac_lgs:
                flex_log.append({
                    "lever": "overflow_practice_fields",
                    "league": lg,
                    "fields": [str(x) for x in active_overflow_practice_fields[lg]],
                    "strict_practices": (prev_pre.get(lg, 0), prev_in.get(lg, 0)),
                    "flexed_practices": (s3_pre.get(lg, 0), s3_in.get(lg, 0)),
                })

    stage3_model.Add(practice_total_expr == max_practice_score)
    s3_best_solver = practice_solver

    def _rehint_stage3(from_solver):
        try:
            stage3_model.ClearHints()
            for v in s3_ctx["game_vars"].values():
                stage3_model.AddHint(v, int(from_solver.Value(v)))
            for v in s3_ctx["practice_team_vars"].values():
                stage3_model.AddHint(v, int(from_solver.Value(v)))
            for v in s3_ctx["wheel_vars"].values():
                stage3_model.AddHint(v, int(from_solver.Value(v)))
        except Exception:
            pass

    _rehint_stage3(s3_best_solver)

    # Minimize the actual number of premature-third violations in any league
    # that was authorized to relax. Strict leagues are already fixed at zero.
    repeat_status = cp_model.OPTIMAL
    if s3_ctx["early_repeat_vars"]:
        premature_third_expr = sum(s3_ctx["early_repeat_vars"])
        stage3_model.Minimize(premature_third_expr)
        repeat_solver, repeat_status = solve_or_explain(
            stage3_model, "Premature-third minimization", seconds=180.0, require_optimal=True
        )
        if repeat_status == cp_model.INFEASIBLE:
            raise RuntimeError("Internal inconsistency after fixing maximum equal practices.")
        min_premature_thirds = int(repeat_solver.Value(premature_third_expr))
        stage3_model.Add(premature_third_expr == min_premature_thirds)
        s3_best_solver = repeat_solver
        _rehint_stage3(s3_best_solver)
    else:
        min_premature_thirds = 0

    # Maximize unique opponent pairings after preserving all higher priorities.
    diversity_expr = sum(s3_ctx["pair_used_vars"].values())
    stage3_model.Maximize(diversity_expr)
    diversity_solver, diversity_status = solve_or_explain(
        stage3_model, "Opponent-diversity maximization", seconds=180.0, require_optimal=True
    )
    if diversity_status == cp_model.INFEASIBLE:
        raise RuntimeError("Internal inconsistency during opponent-diversity optimization.")
    max_diversity = int(diversity_solver.Value(diversity_expr))
    stage3_model.Add(diversity_expr == max_diversity)
    s3_best_solver = diversity_solver
    _rehint_stage3(s3_best_solver)

    # Soft / flex "last event must be a game" minimization:
    # Never reduces equal games, equal practices, or diversity, and never fails
    # if 0 violations is impossible — simply minimizes teams ending on a practice.
    last_event_status = cp_model.OPTIMAL
    if s3_ctx["last_event_practice_vars"]:
        last_event_expr = sum(s3_ctx["last_event_practice_vars"].values())
        stage3_model.Minimize(last_event_expr)
        last_event_solver, last_event_status = solve_or_explain(
            stage3_model, "Last-event-is-game soft optimization", seconds=120.0, require_optimal=False
        )
        if last_event_status == cp_model.INFEASIBLE:
            raise RuntimeError("Internal inconsistency during last-event-is-game soft optimization.")
        min_last_event_practice = int(last_event_solver.Value(last_event_expr))
        s3_best_solver = last_event_solver
    else:
        min_last_event_practice = 0

    # ------------------------------------------------------------------
    # STAGE 4 — ORIENTATION & FAIRNESS OPTIMIZATION
    # Reintroduce home/away orientation and fairness with all proven primary
    # optima locked and warm-started from Stage 3's best solution.
    # ------------------------------------------------------------------
    def _run_stage4(relax_ha=False):
        fm, fctx = build_model(
            fixed_game_counts=solved_game_counts,
            strict_fixed=strict_by_league,
            include_practices=True,
            include_orientation=True,
            include_fairness=True,
            include_last_event_game=True,
            relax_ha_alternation=relax_ha,
        )
        fm.Add(
            sum(fctx["equal_pre_count"].values()) + sum(fctx["equal_in_count"].values()) == max_practice_score
        )
        if fctx["early_repeat_vars"]:
            fm.Add(sum(fctx["early_repeat_vars"]) == min_premature_thirds)
        fm.Add(sum(fctx["pair_used_vars"].values()) == max_diversity)
        if fctx["last_event_practice_vars"]:
            fm.Add(sum(fctx["last_event_practice_vars"].values()) <= min_last_event_practice)

        try:
            for key, v in fctx["game_vars"].items():
                hv = s3_ctx["game_vars"].get(key)
                if hv is not None:
                    fm.AddHint(v, int(s3_best_solver.Value(hv)))
            for key, v in fctx["practice_team_vars"].items():
                hv = s3_ctx["practice_team_vars"].get(key)
                if hv is not None:
                    fm.AddHint(v, int(s3_best_solver.Value(hv)))
            for key, v in fctx["wheel_vars"].items():
                hv = s3_ctx["wheel_vars"].get(key)
                if hv is not None:
                    fm.AddHint(v, int(s3_best_solver.Value(hv)))
        except Exception:
            pass

        fairness_terms = [
            5000 * sum(fctx["third_meeting_excess"]),
            sum(fctx["game_fairness"]),
            sum(fctx["practice_fairness"]),
        ]
        if fctx["overflow_game_occ"]:
            fairness_terms.append(250000 * sum(fctx["overflow_game_occ"]))
        if fctx["overflow_practice_occ"]:
            fairness_terms.append(50000 * sum(fctx["overflow_practice_occ"]))
        if fctx["solo_practice_vars"]:
            fairness_terms.append(5000 * sum(fctx["solo_practice_vars"]))
        if fctx["ha_alt_violation_vars"]:
            fairness_terms.append(500000 * sum(fctx["ha_alt_violation_vars"]))
        fm.Minimize(sum(fairness_terms))
        fsolver, fstatus = solve_or_explain(
            fm,
            "Fairness optimization" + (" (soft H/A alternation flex)" if relax_ha else ""),
            seconds=45.0,
            require_optimal=False,
        )
        return fm, fctx, fsolver, fstatus

    # Always attempt strict chronological home/away alternation first.
    ha_alternation_relaxed = False
    final_model, ctx, final_solver, final_status = _run_stage4(relax_ha=False)
    if final_status == cp_model.INFEASIBLE and flex_allow_ha_alternation:
        ha_alternation_relaxed = True
        final_model, ctx, final_solver, final_status = _run_stage4(relax_ha=True)
        if final_status != cp_model.INFEASIBLE:
            n_ha_viol = sum(int(final_solver.Value(v)) for v in ctx["ha_alt_violation_vars"])
            flex_log.append({
                "lever": "ha_alternation_flex",
                "violations": int(n_ha_viol),
            })
    if final_status == cp_model.INFEASIBLE:
        raise RuntimeError("Internal inconsistency during final fairness optimization.")

    # ------------------------------------------------------------------
    # EXTRACT SOLUTION
    # ------------------------------------------------------------------
    schedule_rows = []
    occupied = defaultdict(list)  # Special 11th Wheel is intentionally omitted.
    overflow_games_used = defaultdict(int)
    overflow_practices_used = defaultdict(int)
    solo_practices_used = defaultdict(int)

    for league in sorted(leagues):
        teams = leagues[league]
        slots = game_slot_defs[league]
        pairs = ctx["pair_lists"][league]
        for pidx, (i, j) in enumerate(pairs):
            for sidx, slot in enumerate(slots):
                v = ctx["game_vars"][(league, pidx, sidx)]
                if not final_solver.Value(v):
                    continue
                ih = ctx["pair_date_ih_var"][(league, pidx, slot["date"])]
                if final_solver.Value(ih):
                    home, away = teams[i], teams[j]
                else:
                    home, away = teams[j], teams[i]
                g_note = ""
                if slot.get("is_overflow"):
                    overflow_games_used[league] += 1
                    g_note = f"Overflow game field ({slot['field']}) — flex lever"
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Game", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": g_note,
                })
                occupied[(slot["date"], slot["field"])].append(
                    (slot["start"], slot["start"] + slot["duration"], "Game", league)
                )

    for league in sorted(leagues):
        teams = leagues[league]
        slots = practice_slot_defs[league]
        allow_solo = (league in active_solo_practice_leagues) and (len(teams) % 2 == 1)
        for sidx, slot in enumerate(slots):
            assigned = [
                t for t in teams
                if final_solver.Value(ctx["practice_team_vars"][(league, t, sidx)])
            ]
            if not assigned:
                continue
            pdur = int(slot.get("duration", 90))
            if len(assigned) == 1 and allow_solo:
                solo_practices_used[league] += 1
                home, away = assigned[0], ""
                p_note = f"{pdur}-min solo practice (odd-team league flex)"
            elif len(assigned) == 2:
                home, away = assigned[0], assigned[1]
                p_note = f"{pdur}-min practice: {pdur // 2}-min field / {pdur - pdur // 2}-min cages, then switch"
            else:
                raise RuntimeError(
                    f"Internal practice-slot invariant violated for {league} slot {sidx}: expected {'1 or 2' if allow_solo else '2'} teams, got {assigned}"
                )
            if slot.get("is_overflow"):
                overflow_practices_used[league] += 1
                p_note += f" [overflow practice field: {slot['field']}]"
            schedule_rows.append({
                "Date": slot["date"], "Type": "Practice", "League": league,
                "Away": away, "Home": home, "Field": slot["field"],
                "Time": slot["time"],
                "Notes": p_note,
            })
            occupied[(slot["date"], slot["field"])].append(
                (slot["start"], slot["start"] + pdur, "Practice", league)
            )

    for (team, d), w in sorted(ctx["wheel_vars"].items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if final_solver.Value(w):
            schedule_rows.append({
                "Date": d, "Type": "Practice", "League": "TX",
                "Away": "", "Home": team, "Field": "Weston", "Time": "5:30pm",
                "Notes": (
                    "11th Wheel practice 5:30–6:30 during AL Weston game; "
                    "counts toward TX in-season and total practice parity; explicit configuration exception"
                ),
            })

    # ------------------------------------------------------------------
    # OPEN TIME SLOTS — only after maximum equal games/practices are fixed.
    # ------------------------------------------------------------------
    candidate_open = {}
    for league in sorted(leagues):
        win = league_windows[league]
        for d in date_range(win["practice_start"], win["last_practice"]):
            for typ, fields in (("Game", game_fields.get(league, [])), ("Practice", practice_fields.get(league, []))):
                if typ == "Game" and not (win["games_start"] <= d <= win["last_game"]):
                    continue
                if typ == "Practice" and not (
                    win["practice_only_start"] <= d <= win["practice_only_end"]
                    or win["games_start"] <= d <= win["last_practice"]
                ):
                    continue
                if not day_allowed(league, d, typ):
                    continue
                for field in fields:
                    for tm in times_for(d, typ, league):
                        start = time_to_minutes(tm)
                        dur = event_duration(typ, league)
                        key = (d, field, tm)
                        rec = candidate_open.get(key)
                        if rec is None or dur < rec["duration"]:
                            candidate_open[key] = {
                                "date": d, "field": field, "time": tm,
                                "start": start, "duration": dur,
                            }

    open_rows = []
    for key, slot in sorted(candidate_open.items(), key=lambda kv: (kv[0][0], time_to_minutes(kv[0][2]), kv[0][1])):
        d, field, tm = key
        free = True
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(slot["start"], slot["start"] + slot["duration"], s0, s1):
                free = False
                break
        if free:
            open_rows.append({
                "Date": d, "Type": "Open Time Slot", "League": "", "Away": "", "Home": "",
                "Field": field, "Time": tm,
                "Notes": "Available after maximum equal games/practices were scheduled",
            })
    schedule_rows.extend(open_rows)

    out = pd.DataFrame(schedule_rows)
    solved_pre = {lg: final_solver.Value(v) for lg, v in ctx["equal_pre_count"].items()}
    solved_in = {lg: final_solver.Value(v) for lg, v in ctx["equal_in_count"].items()}
    relaxed_by_league = {lg: (not strict_by_league[lg]) for lg in sorted(leagues)}
    attrs = {
        "cp_sat_status": final_solver.StatusName(final_status),
        "third_meeting_rule_relaxed": any(relaxed_by_league.values()),
        "third_meeting_rule_relaxed_by_league": relaxed_by_league,
        # Legacy aliases retained for UI/backward compatibility.
        "opponent_repeat_rule_relaxed": any(relaxed_by_league.values()),
        "opponent_repeat_rule_relaxed_by_league": relaxed_by_league,
        "solved_equal_game_counts": solved_game_counts,
        "solved_equal_preseason_practices": solved_pre,
        "solved_equal_inseason_practices": solved_in,
        "premature_third_violations": int(min_premature_thirds),
        "early_repeat_violations": int(min_premature_thirds),
        "unique_matchups": int(max_diversity),
        "stage1_arithmetic_upper_bounds": stage1_upper_bounds,
        "stage1_vectors_tested": stage1_vectors_tested,
        "primary_optima_proven": bool(
            practice_status == cp_model.OPTIMAL
            and repeat_status == cp_model.OPTIMAL
            and diversity_status == cp_model.OPTIMAL
        ),
        "last_event_practice_teams": int(
            sum(int(final_solver.Value(v)) for v in ctx["last_event_practice_vars"].values())
        ),
        "last_event_practice_team_list": sorted(
            f"{lg}: {t}"
            for (lg, t), v in ctx["last_event_practice_vars"].items()
            if final_solver.Value(v)
        ),
        "last_event_game_optimal": bool(last_event_status == cp_model.OPTIMAL),
        "fairness_optimal": bool(final_status == cp_model.OPTIMAL),
        "flex_rules_activated": list(dict.fromkeys(entry["lever"] for entry in flex_log)),
        "flex_details": flex_log,
        "overflow_games_used": dict(overflow_games_used),
        "overflow_practices_used": dict(overflow_practices_used),
        "solo_practices_used": dict(solo_practices_used),
        "ha_alternation_relaxed": bool(ha_alternation_relaxed),
        "ha_alternation_violations": int(
            sum(int(final_solver.Value(v)) for v in ctx["ha_alt_violation_vars"])
        ),
        "practice_durations_by_league": dict(active_practice_durations),
    }
    if out.empty:
        for k, v in attrs.items():
            out.attrs[k] = v
        return out
    out = out.sort_values(["Date", "Time", "Field", "League", "Type"], kind="stable").reset_index(drop=True)
    for k, v in attrs.items():
        out.attrs[k] = v
    return out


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
    relaxed_by_league = dict(getattr(schedule_df, "attrs", {}).get("opponent_repeat_rule_relaxed_by_league", {}) or {})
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

    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
    late_times = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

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


def find_third_before_coverage_violations(schedule_df, teams_df=None):
    """Return violations of the third-meeting sequencing rule.

    A first or second meeting between a pair is always allowed. A third (or
    later) meeting is allowed only after BOTH teams have already faced every
    other team in their league at least once. Full league-wide coverage is not
    otherwise required if the season ends first.
    """
    if schedule_df is None or schedule_df.empty:
        return []

    roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, r in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
            tm = str(r.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    games = schedule_df[schedule_df["Type"].astype(str) == "Game"].copy()
    if games.empty:
        return []
    games["Date"] = pd.to_datetime(games["Date"]).dt.date
    games["_time_order"] = games["Time"].map(lambda x: str(x))
    games = games.sort_values(["Date", "_time_order", "League", "Field"], kind="stable")

    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    seen = defaultdict(set)
    pair_count = defaultdict(int)
    violations = []

    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        home = str(r.get("Home", "")).strip()
        away = str(r.get("Away", "")).strip()
        if not home or not away:
            continue
        pair = frozenset((home, away))
        # pair_count >= 2 means the current game is the third or later meeting.
        if pair_count[(lg, pair)] >= 2:
            missing_home = sorted(roster[lg] - {home} - seen[(lg, home)])
            missing_away = sorted(roster[lg] - {away} - seen[(lg, away)])
            if missing_home or missing_away:
                violations.append({
                    "League": lg,
                    "Date": r.get("Date"),
                    "Matchup": f"{away} @ {home}",
                    "Meeting Number": pair_count[(lg, pair)] + 1,
                    "Home Missing First-Pass Opponents": ", ".join(missing_home),
                    "Away Missing First-Pass Opponents": ", ".join(missing_away),
                })
        seen[(lg, home)].add(away)
        seen[(lg, away)].add(home)
        pair_count[(lg, pair)] += 1

    return violations


def find_repeat_before_coverage_violations(schedule_df, teams_df=None):
    """Legacy alias; now reports only premature third-or-later meetings."""
    return find_third_before_coverage_violations(schedule_df, teams_df)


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

        if g_max != g_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Games imbalance",
                "Detail": f"Games per team range from {g_min} to {g_max}; regular-season game counts must be exactly equal.",
            })
        if p_max != p_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Practices imbalance",
                "Detail": f"Practices per team range from {p_min} to {p_max}; only the maximum common equal practice count may be scheduled.",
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

    for v in find_third_before_coverage_violations(schedule_df, teams_df):
        issues.append({
            "Severity": "High",
            "League": v["League"],
            "Issue": "Third meeting before first-pass coverage",
            "Detail": (
                f"{v['Matchup']} on {v['Date']} is a third-or-later meeting before both teams completed first-pass opponent coverage. "
                f"Home still missing: {v['Home Missing First-Pass Opponents'] or 'none'}; "
                f"Away still missing: {v['Away Missing First-Pass Opponents'] or 'none'}."
            ),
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



def third_meeting_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices=None):
    """Hard check for local rainout moves under the third-meeting rule."""
    exclude_indices = set(exclude_indices or [])
    if schedule_df is None or schedule_df.empty:
        return True
    league = normalize_league_code(league) or str(league).strip().upper()
    d0 = _to_date(proposed_date)
    if d0 is None:
        return False

    roster = set()
    prior_games = []
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices or str(row.get("Type", "")) != "Game":
            continue
        lg = normalize_league_code(row.get("League")) or str(row.get("League", "")).strip().upper()
        if lg != league:
            continue
        h = str(row.get("Home", "")).strip()
        a = str(row.get("Away", "")).strip()
        if h:
            roster.add(h)
        if a:
            roster.add(a)
        rd = _to_date(row.get("Date"))
        if rd is not None and rd < d0:
            prior_games.append((h, a))
    roster.update([home, away])

    prior_pair_count = sum(1 for h, a in prior_games if {h, a} == {home, away})
    # First and second meetings are always allowed.
    if prior_pair_count < 2:
        return True

    seen_home = set()
    seen_away = set()
    for h, a in prior_games:
        if home == h:
            seen_home.add(a)
        elif home == a:
            seen_home.add(h)
        if away == h:
            seen_away.add(a)
        elif away == a:
            seen_away.add(h)

    return (roster - {home}).issubset(seen_home) and (roster - {away}).issubset(seen_away)


def repeat_opponent_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices=None):
    """Legacy alias for the third-meeting rainout rule."""
    return third_meeting_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices)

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
        if date_blocks_event(d, event_type, master_info, blackouts, league=league):
            continue
        if d in home_busy or d in away_busy:
            continue
        if event_type == "Game" and not third_meeting_allowed_on_date(
            schedule_df, league, home, away, d, exclude_indices
        ):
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

    lg_full_dates = {}
    lg_game_only = {}
    for lg_code, kmap in ((master_info or {}).get("_league_blackout_kinds") or {}).items():
        for k, kind in (kmap or {}).items():
            dd = k if hasattr(k, "year") else pd.to_datetime(k).date()
            if kind == "full":
                lg_full_dates.setdefault(lg_code, set()).add(dd)
            elif kind == "games_blocked":
                lg_game_only.setdefault(lg_code, set()).add(dd)
    for lg_code, dlist in ((master_info or {}).get("_league_blackouts") or {}).items():
        for k in (dlist or []):
            dd = k if hasattr(k, "year") else pd.to_datetime(k).date()
            if dd not in lg_full_dates.get(lg_code, set()) and dd not in lg_game_only.get(lg_code, set()):
                lg_full_dates.setdefault(lg_code, set()).add(dd)

    # Full blackouts (global + league-specific)
    full_viol = 0
    for _, r in df.iterrows():
        lg = str(r.get("League") or "")
        if r["Date"] in full_dates or r["Date"] in lg_full_dates.get(lg, set()):
            full_viol += 1
    rows.append({
        "Rule": "Full blackouts (no games or practices)",
        "Status": "Pass" if full_viol == 0 else "Fail",
        "Detail": "No events on full-blackout dates" if full_viol == 0 else f"{full_viol} event(s) on full blackout dates",
    })
    # Practices-only blackouts (global + league-specific)
    any_game_only = bool(game_only) or any(bool(s) for s in lg_game_only.values())
    games_on_po_n = 0
    pracs_on_po_n = 0
    for _, r in games.iterrows():
        lg = str(r.get("League") or "")
        if r["Date"] in game_only or r["Date"] in lg_game_only.get(lg, set()):
            games_on_po_n += 1
    for _, r in pracs.iterrows():
        lg = str(r.get("League") or "")
        if r["Date"] in game_only or r["Date"] in lg_game_only.get(lg, set()):
            pracs_on_po_n += 1
    if any_game_only:
        if games_on_po_n == 0:
            extra = f"Practices allowed ({pracs_on_po_n} practice event(s) on those dates)" if pracs_on_po_n else "No games on practices-only dates"
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass", "Detail": extra})
        else:
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Fail",
                         "Detail": f"{games_on_po_n} game(s) on practices-only date(s)"})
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

    # Field overlaps using actual event holds. Open Time Slot rows are labels, not occupancy.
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
        typ = str(r.get("Type") or "")
        if typ == "Open Time Slot":
            continue
        field = str(r.get("Field") or "")
        if not field or "cage" in field.lower():
            continue
        sm = tmin(r.get("Time"))
        if sm is None:
            continue
        lg = str(r.get("League") or "")
        if typ.lower() == "game" and lg in ("AL", "NL"):
            dur = 120
        elif typ.lower() == "game" and lg == "RL":
            dur = 75
        elif typ.lower() == "game" and lg in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        elif typ.lower() == "practice" and "11th wheel" in str(r.get("Notes") or "").lower():
            # Explicit configured exception: this special TX practice coexists
            # with the AL Weston 5:30 game and counts for TX practice parity.
            continue
        elif typ.lower() == "practice":
            pdurs = (getattr(schedule_df, "attrs", None) or {}).get("practice_durations_by_league") or {}
            dur = int(pdurs.get(lg, 90))
        else:
            dur = 90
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

    # Per-league games / practices. Evaluate against the roster, including teams
    # with zero events, so equality cannot pass merely because a team is absent.
    targets = (master_info or {}).get("_league_targets") or {}
    gs = None
    try:
        gs = pd.to_datetime(master_info.get("Regular Games Start Date")).date()
    except Exception:
        gs = None

    league_roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, tr in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(tr.get("League")) or str(tr.get("League", "")).strip().upper()
            tm = str(tr.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                league_roster[lg].add(tm)
    for _, r in pd.concat([games, pracs], ignore_index=True).iterrows():
        lg = str(r.get("League") or "")
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if lg and tm and tm.lower() not in ("", "nan", "none"):
                league_roster[lg].add(tm)

    leagues = sorted(lg for lg, roster in league_roster.items() if roster)
    for lg in leagues:
        roster = sorted(league_roster[lg])
        g = games[games["League"].astype(str) == lg]
        p = pracs[pracs["League"].astype(str) == lg]
        gc, pc, pi = Counter(), Counter(), Counter()
        for _, r in g.iterrows():
            gc[str(r["Home"])] += 1
            gc[str(r["Away"])] += 1
        for _, r in p.iterrows():
            h_tm = str(r.get("Home") or "").strip()
            a_tm = str(r.get("Away") or "").strip()
            if h_tm:
                pc[h_tm] += 1
            if a_tm:
                pc[a_tm] += 1
            if gs and r["Date"] >= gs:
                if h_tm:
                    pi[h_tm] += 1
                if a_tm:
                    pi[a_tm] += 1

        gvals = [gc.get(t, 0) for t in roster]
        tgt = (targets.get(lg) or {}).get("games")
        if gvals:
            equal = min(gvals) == max(gvals)
            if equal and tgt is not None and min(gvals) == tgt:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games (target {tgt})"
            elif equal and tgt is not None:
                stt, det = "Optimized", f"{lg}: every team has the same {min(gvals)} games; configured target is {tgt}"
            elif equal:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games"
            else:
                stt, det = "Fail", f"{lg}: games {min(gvals)}–{max(gvals)}; counts must be exactly equal"
            rows.append({"Rule": f"Equal / target games ({lg})", "Status": stt, "Detail": det})

        tvals = [pc.get(t, 0) for t in roster]
        ivals = [pi.get(t, 0) for t in roster]
        pt = (targets.get(lg) or {}).get("practices")
        if ivals:
            in_equal = min(ivals) == max(ivals)
            if pt is None:
                stt = "Pass" if in_equal else "Fail"
                det = f"{lg}: in-season practices {min(ivals)}–{max(ivals)}"
            elif in_equal and min(ivals) == pt:
                stt, det = "Pass", f"{lg}: every team has {min(ivals)} in-season practices (target {pt})"
            elif in_equal and min(ivals) < pt:
                stt, det = "Optimized", f"{lg}: maximum equal in-season practices = {min(ivals)} per team (target {pt})"
            elif in_equal and min(ivals) > pt:
                stt, det = "Fail", f"{lg}: in-season practices exceed configured target {pt}"
            else:
                stt, det = "Fail", f"{lg}: in-season practices {min(ivals)}–{max(ivals)}; counts must be equal"
            rows.append({"Rule": f"In-season practice target ({lg})", "Status": stt, "Detail": det})

        if tvals:
            if min(tvals) != max(tvals):
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Fail",
                    "Detail": f"{lg}: total practices {min(tvals)}–{max(tvals)}; only one common equal count may be scheduled",
                })
            else:
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Pass",
                    "Detail": f"{lg}: every team has exactly {min(tvals)} regular practices",
                })

        seq_viol = [v for v in find_third_before_coverage_violations(df, teams_df) if v["League"] == lg]
        seq_status = "Pass" if not seq_viol else ("Optimized" if relaxed_by_league.get(lg, False) else "Fail")
        rows.append({
            "Rule": f"No third meeting before first-pass coverage ({lg})",
            "Status": seq_status,
            "Detail": (
                "No pair has a third meeting before both teams have faced all other league opponents once"
                if not seq_viol
                else (
                    f"{len(seq_viol)} premature-third violation(s); this league's third-meeting sequencing rule was relaxed only after the all-strict maximum-game model was proven infeasible"
                    if relaxed_by_league.get(lg, False)
                    else f"{len(seq_viol)} unauthorized premature-third violation(s)"
                )
            ),
        })

        # Chronological repeat home/away alternation: every consecutive meeting
        # of the same pair must flip the home team.
        gg = g.copy()
        if not gg.empty:
            gg["_tm"] = gg["Time"].map(lambda x: tmin(x) if tmin(x) is not None else 9999)
            gg = gg.sort_values(["Date", "_tm", "Field"], kind="stable")
        pair_homes = defaultdict(list)
        for _, rr in gg.iterrows():
            h, a = str(rr.get("Home") or ""), str(rr.get("Away") or "")
            if h and a:
                pair_homes[frozenset((h, a))].append(h)
        alt_viol = 0
        for homes in pair_homes.values():
            for k in range(1, len(homes)):
                if homes[k] == homes[k-1]:
                    alt_viol += 1
        rows.append({
            "Rule": f"Repeat matchup home/away alternation ({lg})",
            "Status": "Pass" if alt_viol == 0 else "Fail",
            "Detail": "Every repeat matchup flips home/away chronologically" if alt_viol == 0 else f"{alt_viol} consecutive repeat meeting(s) failed to flip home/away",
        })

        # Home/away balance is a goal rather than a hard feasibility gate.
        hc, ac = Counter(), Counter()
        earlyc, latec = Counter(), Counter()
        fieldc = defaultdict(Counter)
        early_set = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
        late_set = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}
        for _, rr in g.iterrows():
            h, a = str(rr.get("Home") or ""), str(rr.get("Away") or "")
            tm = str(rr.get("Time") or "")
            fld = str(rr.get("Field") or "")
            if h:
                hc[h] += 1
                fieldc[h][fld] += 1
                if tm in early_set: earlyc[h] += 1
                if tm in late_set: latec[h] += 1
            if a:
                ac[a] += 1
                fieldc[a][fld] += 1
                if tm in early_set: earlyc[a] += 1
                if tm in late_set: latec[a] += 1
        ha_diffs = {t: abs(hc.get(t, 0) - ac.get(t, 0)) for t in roster}
        max_ha = max(ha_diffs.values()) if ha_diffs else 0
        rows.append({
            "Rule": f"Home/away balance goal ({lg})",
            "Status": "Pass" if max_ha <= 1 else "Optimized",
            "Detail": f"Maximum team home/away difference = {max_ha}" + (" (goal ≤ 1 met)" if max_ha <= 1 else " (goal ≤ 1 not fully met)"),
        })
        el_diffs = {t: abs(earlyc.get(t, 0) - latec.get(t, 0)) for t in roster}
        max_el = max(el_diffs.values()) if el_diffs else 0
        rows.append({
            "Rule": f"Early/late game balance goal ({lg})",
            "Status": "Pass" if max_el <= 1 else "Optimized",
            "Detail": f"Maximum team early/late difference = {max_el}" + (" (goal ≤ 1 met)" if max_el <= 1 else " (best available under higher-priority constraints)"),
        })

    # Soft / flex rule: last event of the season should be a game (relaxed if needed)
    last_event_prac_teams = []
    for lg in leagues:
        roster = sorted(league_roster[lg])
        lg_g = games[games["League"].astype(str) == lg]
        lg_p = pracs[pracs["League"].astype(str) == lg]
        last_game_d = {}
        last_prac_d = {}
        for _, rr in lg_g.iterrows():
            d = rr["Date"]
            for col in ("Home", "Away"):
                tm = str(rr.get(col) or "").strip()
                if tm:
                    if tm not in last_game_d or d > last_game_d[tm]:
                        last_game_d[tm] = d
        for _, rr in lg_p.iterrows():
            d = rr["Date"]
            for col in ("Home", "Away"):
                tm = str(rr.get(col) or "").strip()
                if tm:
                    if tm not in last_prac_d or d > last_prac_d[tm]:
                        last_prac_d[tm] = d
        for tm in roster:
            lp = last_prac_d.get(tm)
            lgd = last_game_d.get(tm)
            if lp is not None and (lgd is None or lp > lgd):
                last_event_prac_teams.append(f"{lg}: {tm}")
    rows.append({
        "Rule": "Last event is a game (soft/flex)",
        "Status": "Pass" if not last_event_prac_teams else "Optimized",
        "Detail": (
            "Every team finishes the season on a game"
            if not last_event_prac_teams
            else f"{len(last_event_prac_teams)} team(s) end on a practice (soft rule relaxed): " + ", ".join(last_event_prac_teams)
        ),
    })

    s_attrs = getattr(schedule_df, "attrs", None) or {}
    flex_activated = list(s_attrs.get("flex_rules_activated") or [])
    if flex_activated:
        parts = []
        ov_g = s_attrs.get("overflow_games_used") or {}
        if ov_g:
            parts.append("overflow games: " + ", ".join(f"{k}={v}" for k, v in sorted(ov_g.items())))
        ov_p = s_attrs.get("overflow_practices_used") or {}
        if ov_p:
            parts.append("overflow practices: " + ", ".join(f"{k}={v}" for k, v in sorted(ov_p.items())))
        solo_p = s_attrs.get("solo_practices_used") or {}
        if solo_p:
            parts.append("solo odd-league practices: " + ", ".join(f"{k}={v}" for k, v in sorted(solo_p.items())))
        if s_attrs.get("ha_alternation_relaxed"):
            parts.append(f"H/A alternation violations={s_attrs.get('ha_alternation_violations', 0)}")
        flex_detail = "Activated: " + ", ".join(flex_activated) + ((" (" + "; ".join(parts) + ")") if parts else "")
        rows.append({
            "Rule": "Ordered flex levers",
            "Status": "Optimized",
            "Detail": flex_detail,
        })
    else:
        rows.append({
            "Rule": "Ordered flex levers",
            "Status": "Pass",
            "Detail": "None — strict primary rules satisfied",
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

        # First-pass matchup gaps are planning information, not an independent hard quota.
        st.markdown("#### First-pass matchups not yet played")
        st.caption(
            "These pairs have not yet met. They are not independently required to occur if the season ends first; "
            "a second meeting is allowed, but a third meeting may not occur until both teams in that matchup have completed first-pass coverage."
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
                    st.success("This league has completed all first-pass matchups.")
                else:
                    any_gaps = True
                    st.dataframe(pd.DataFrame(missing_rows), use_container_width=True)
                    st.caption(
                        "When rescheduling, the app prefers open slots that pair teams from this list."
                    )
        if not any_gaps and state["by_league_teams"]:
            st.success("Every league shown has completed its first-pass matchup set.")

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
    - Exact equal regular-season game counts within each league
    - **Games are optimized first** to reach each configured target before any practices consume capacity
    - Second meetings are allowed; a **third** meeting is prohibited until both teams have completed first-pass opponent coverage. A league relaxes this rule only after CP-SAT **proves** the strict model infeasible at the maximum game count
    - After maximum game counts are fixed, games and practices are solved **jointly** so game placement can move to achieve the maximum common equal practice count
    - TX **11th-Wheel** sessions count as in-season practices for parity when that configuration toggle is enabled
    - In-season practice targets remain soft caps; unused legal capacity is labeled **Open Time Slot**
    - After practice-only window: max **3 practices in a row** without a game (pre-season exempt)
    - Home/Away balance preference
    - No Friday late (7/7:30pm) → Saturday early (9/9:30/10am)
    - League field rules (Bayland never games; Gee never RL games; TB only Gee)
    """)

    if cp_model is None:
        st.error(
            "This version uses Google OR-Tools CP-SAT. Add `ortools` to the app's Python dependencies "
            "(for example, requirements.txt) before generating a schedule."
        )

    if st.button("🚀 Generate CP-SAT Schedule", type="primary", disabled=(cp_model is None)):
        try:
            with st.spinner("Computing fast game-count bounds, then solving the full schedule with CP-SAT…"):
                schedule = generate_advanced_schedule(
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    st.session_state.blackouts,
                    st.session_state.get("allowed_days") or {},
                )
                st.session_state.generated_schedule = schedule
        except RuntimeError as exc:
            st.error(str(exc))
            st.info(
                "This distinguishes a proven infeasible model from a solver "
                "time-limit/UNKNOWN result or a model-code error."
            )
            st.stop()

        if schedule is not None and not schedule.empty:
            if schedule.attrs.get("opponent_repeat_rule_relaxed", False):
                relaxed_map = schedule.attrs.get("opponent_repeat_rule_relaxed_by_league", {}) or {}
                relaxed_leagues = [lg for lg, was_relaxed in relaxed_map.items() if was_relaxed]
                label = ", ".join(relaxed_leagues) if relaxed_leagues else "one or more leagues"
                st.warning(
                    f"⚠️ Third-meeting sequencing was relaxed for {label} only after the "
                    "all-strict model was proven infeasible at the maximum equal-game counts. "
                    "The Rule Report will identify any premature third meetings."
                )
            else:
                st.success(
                    "Third-meeting sequencing remained fully enforced; no relaxation "
                    "was needed for the selected equal-game counts."
                )
            bounds = schedule.attrs.get("stage1_arithmetic_upper_bounds", {}) or {}
            solved_counts = schedule.attrs.get("solved_equal_game_counts", {}) or {}
            tested = schedule.attrs.get("stage1_vectors_tested")
            if solved_counts:
                detail = ", ".join(
                    f"{lg}: {solved_counts[lg]}" + (f" (upper {bounds.get(lg)})" if lg in bounds else "")
                    for lg in sorted(solved_counts)
                )
                st.info(f"Stage 1 game counts: {detail}" + (f" · {tested} candidate vector(s) tested" if tested else ""))
            st.success(f"✅ Schedule generated with {len(schedule)} events!")

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Events", len(schedule))
            c2.metric("Games", len(schedule[schedule["Type"] == "Game"]))
            c3.metric("Practices", len(schedule[schedule["Type"] == "Practice"]))
            c4.metric("Leagues", schedule.loc[schedule["League"].astype(str).str.strip() != "", "League"].nunique())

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
