"""fetch_nemotron.py

One-time script to fetch 20,000 balanced records from the NVIDIA
Nemotron-Personas-USA dataset (1M rows) via the HuggingFace
datasets-server API. Provides increased variability for simulations.

Run with: python backend/scripts/fetch_nemotron.py
Output:   web-app/src/data/nemotron-agents.json
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

# ── Constants ──────────────────────────────────────────────────────

TOTAL_RECORDS = 20_000
DATASET_SIZE = 1_000_000
BATCH_SIZE = 100  # HF API max per request
API_BASE = "https://datasets-server.huggingface.co/rows"
DATASET = "nvidia/Nemotron-Personas-USA"
CONFIG = "default"
SPLIT = "train"

STATE_NAMES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
    "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
    "DC": "District of Columbia", "PR": "Puerto Rico", "VI": "Virgin Islands",
}

STATE_REGIONS: dict[str, str] = {
    "CT": "Northeast", "ME": "Northeast", "MA": "Northeast", "NH": "Northeast", "RI": "Northeast",
    "VT": "Northeast", "NJ": "Northeast", "NY": "Northeast", "PA": "Northeast",
    "IL": "Midwest", "IN": "Midwest", "MI": "Midwest", "OH": "Midwest", "WI": "Midwest",
    "IA": "Midwest", "KS": "Midwest", "MN": "Midwest", "MO": "Midwest", "NE": "Midwest",
    "ND": "Midwest", "SD": "Midwest",
    "DE": "South", "FL": "South", "GA": "South", "MD": "South", "NC": "South", "SC": "South",
    "VA": "South", "DC": "South", "WV": "South", "AL": "South", "KY": "South", "MS": "South",
    "TN": "South", "AR": "South", "LA": "South", "OK": "South", "TX": "South",
    "AZ": "West", "CO": "West", "ID": "West", "MT": "West", "NV": "West", "NM": "West",
    "UT": "West", "WY": "West", "AK": "West", "CA": "West", "HI": "West", "OR": "West", "WA": "West",
    "PR": "South", "VI": "South",
}

_SMALL_WORDS = {"or", "and", "of", "the", "in", "for", "a", "an"}


# ── Mapping helpers ────────────────────────────────────────────────


def map_age_group(age: int) -> str:
    if age <= 24:
        return "18-24"
    if age <= 34:
        return "25-34"
    if age <= 44:
        return "35-44"
    if age <= 54:
        return "45-54"
    if age <= 64:
        return "55-64"
    return "65+"


def map_education(level: str) -> str:
    return {
        "high_school": "High School or less",
        "less_than_high_school": "High School or less",
        "some_college": "Some College / Associate",
        "associates": "Some College / Associate",
        "bachelors": "Bachelor's Degree",
        "masters": "Postgraduate / Advanced",
        "doctorate": "Postgraduate / Advanced",
        "professional": "Postgraduate / Advanced",
    }.get(level, "High School or less")


def map_marital_status(status: str) -> str:
    return {
        "never_married": "Single",
        "married_present": "Married",
        "married_absent": "Married",
        "divorced": "Divorced",
        "widowed": "Widowed",
        "separated": "Separated",
    }.get(status, "Single")


def snake_case_to_title_case(s: str) -> str:
    words = s.split("_")
    titled = []
    for word in words:
        lower = word.lower()
        if lower in _SMALL_WORDS:
            titled.append(lower)
        else:
            titled.append(word[:1].upper() + word[1:].lower() if word else word)
    out = " ".join(titled)
    return out[:1].upper() + out[1:] if out else out


def extract_name_from_persona(persona: str) -> str:
    # Nemotron personas typically start with "FirstName LastName is a..." or "FirstName LastName,"
    import re

    match = re.match(r"^([A-Z][a-zA-ZéèñÉÈÑ'\-]+)\s+([A-Z][a-zA-ZéèñÉÈÑ'\-]+)", persona)
    if match:
        return f"{match.group(1)} {match.group(2)}"
    return "Unknown Person"


def map_row(row: dict[str, Any], index: int) -> dict[str, Any]:
    state_abbr = (row.get("state") or "CA").upper()
    state_name = STATE_NAMES.get(state_abbr, row.get("state") or "Unknown")
    region = STATE_REGIONS.get(state_abbr, "West")
    name = extract_name_from_persona(
        row.get("persona") or row.get("professional_persona") or ""
    )
    occupation = snake_case_to_title_case(row.get("occupation") or "worker")
    gender = "Male" if row.get("sex") == "Male" else "Female"
    age = int(row.get("age") or 0)
    age_group = map_age_group(age)
    education = map_education(row.get("education_level") or "")
    marital_status = map_marital_status(row.get("marital_status") or "")
    city = row.get("city") or "Unknown"

    statement = (
        f"A {age}-year-old {gender.lower()} {occupation.lower()} "
        f"from {city if city != 'Unknown' else 'unknown city'}, {state_name}."
    )

    return {
        "id": f"agent-{index + 1:05d}",
        "name": name,
        "gender": gender,
        "age": age,
        "ageGroup": age_group,
        "education": education,
        "occupation": occupation,
        "state": state_name,
        "region": region,
        "city": city,
        "maritalStatus": marital_status,
        "persona": (row.get("persona") or "")[:500],
        "culturalBackground": (row.get("cultural_background") or "")[:500],
        "professionalPersona": (row.get("professional_persona") or "")[:500],
        "statement": statement,
    }


# ── Fetching logic ────────────────────────────────────────────────


def fetch_batch(client: httpx.Client, offset: int, length: int) -> list[dict[str, Any]]:
    url = (
        f"{API_BASE}?dataset={quote(DATASET, safe='')}"
        f"&config={CONFIG}&split={SPLIT}&offset={offset}&length={length}"
    )
    resp = client.get(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "demographic-reaction-engine/1.0",
        },
        timeout=30.0,
    )
    if resp.status_code >= 400:
        raise RuntimeError(
            f"HF API error at offset {offset}: {resp.status_code} {resp.reason_phrase}"
        )
    data = resp.json()
    return [r["row"] for r in data.get("rows", [])]


def generate_random_offsets(count: int, batch_size: int, dataset_size: int) -> list[int]:
    offsets: set[int] = set()
    num_batches = (count + batch_size - 1) // batch_size

    while len(offsets) < num_batches:
        offset = random.randint(0, dataset_size - batch_size - 1)
        too_close = any(abs(existing - offset) < batch_size for existing in offsets)
        if not too_close:
            offsets.add(offset)

    return sorted(offsets)


# ── Balance validation ────────────────────────────────────────────


def _print_distribution(label: str, agents: list[dict[str, Any]], key: str, *, sort_by_count: bool = True) -> None:
    counts: dict[str, int] = {}
    for a in agents:
        counts[a[key]] = counts.get(a[key], 0) + 1
    total = len(agents)
    items = sorted(counts.items(), key=lambda kv: (-kv[1] if sort_by_count else kv[0]))
    print(f"\n📊 {label}:")
    for k, v in items:
        print(f"   {k}: {v} ({v / total * 100:.1f}%)")


def validate_balance(agents: list[dict[str, Any]]) -> None:
    _print_distribution("Gender Distribution", agents, "gender")
    _print_distribution("Education Distribution", agents, "education")
    _print_distribution("Region Distribution", agents, "region")
    _print_distribution("Age Group Distribution", agents, "ageGroup", sort_by_count=False)
    _print_distribution("Marital Status Distribution", agents, "maritalStatus")


# ── Main ──────────────────────────────────────────────────────────


def main() -> None:
    print("🚀 Nemotron-Personas-USA Data Fetcher")
    print(f"   Target: {TOTAL_RECORDS:,} records from {DATASET_SIZE:,} available")
    print("")

    offsets = generate_random_offsets(TOTAL_RECORDS, BATCH_SIZE, DATASET_SIZE)
    total_batches = len(offsets)
    print(f"📡 Will fetch {total_batches} batches of {BATCH_SIZE} from random offsets...\n")

    all_rows: list[dict[str, Any]] = []
    seen_uuids: set[str] = set()
    failed_batches = 0

    with httpx.Client() as client:
        for i, offset in enumerate(offsets):
            batch_num = i + 1
            try:
                rows = fetch_batch(client, offset, BATCH_SIZE)
                for row in rows:
                    uuid = row.get("uuid")
                    if uuid and uuid not in seen_uuids:
                        seen_uuids.add(uuid)
                        all_rows.append(row)

                if batch_num % 20 == 0 or batch_num == total_batches:
                    print(
                        f"   ✅ Batch {batch_num}/{total_batches} — "
                        f"{len(all_rows):,} unique records so far (offset: {offset:,})"
                    )

                if i < total_batches - 1:
                    time.sleep(0.15)
            except Exception as err:
                failed_batches += 1
                print(
                    f"   ❌ Batch {batch_num} failed at offset {offset}: {err}",
                    file=sys.stderr,
                )
                if failed_batches > 20:
                    print("\n⚠️  Too many failures. Stopping early.", file=sys.stderr)
                    break
                time.sleep(2.0)

    print(
        f"\n📦 Fetched {len(all_rows):,} unique raw records "
        f"({failed_batches} batches failed)"
    )

    trimmed = all_rows[:TOTAL_RECORDS]
    print(f"   Trimmed to {len(trimmed):,} records")

    print("\n🔄 Mapping to Agent interface...")
    agents = [map_row(row, idx) for idx, row in enumerate(trimmed)]

    validate_balance(agents)

    # Always write into web-app/src/data/, regardless of where the script is invoked from.
    repo_root = Path(__file__).resolve().parent.parent.parent
    out_path = repo_root / "web-app" / "src" / "data" / "nemotron-agents.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # No indentation, compact separators — matches the TS output (~40% size saving)
    out_path.write_text(json.dumps(agents, separators=(",", ":"), ensure_ascii=False))

    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"\n✅ Wrote {len(agents):,} agents to {out_path}")
    print(f"   File size: {size_mb:.2f} MB")
    print("\n🎉 Done! You can now run the backend with: cd backend && python server.py")


if __name__ == "__main__":
    try:
        main()
    except Exception as err:
        print(f"Fatal error: {err}", file=sys.stderr)
        sys.exit(1)
