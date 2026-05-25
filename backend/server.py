"""FastAPI backend for the Demographic Reaction Engine.

Exposes:
  POST /api/react  — body {pitch, count}. Samples `count` personas from the
                     Nemotron pool, fans out one Gemini call per persona, then
                     aggregates the reactions server-side and returns a
                     ready-to-render payload: {pitch, result, agents}.
  GET  /api/meta   — small handshake giving the frontend the pool size for
                     the agent-count slider, so the SPA never has to bundle
                     the 22MB persona JSON.

In production, also serves the built React SPA — looked up at ./dist
(Docker layout) or ../web-app/dist (local repo layout).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types

from aggregation import (
    aggregate,
    ethnicity_of,
    income_bracket_of,
    occupation_category_of,
)

load_dotenv(Path(__file__).parent / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("reaction-engine")

# Concurrency cap for fan-out — at agentCount=1000 we'd otherwise launch 1000
# simultaneous Gemini requests, which will trip rate limits.
MAX_CONCURRENT_AGENT_CALLS = int(os.environ.get("AGENT_FANOUT_CONCURRENCY", "25"))

# Hard cap on how many personas a single request may sample, to keep Gemini
# spend bounded even if the client asks for more.
MAX_AGENTS_PER_REQUEST = int(os.environ.get("MAX_AGENTS_PER_REQUEST", "5000"))

# Cap on the persona narrative shipped back to the frontend — the UI only
# renders an excerpt, so there's no point sending the full multi-paragraph
# text in every per-agent record.
_PERSONA_EXCERPT_CHARS = 320

# ── Nemotron persona pool ────────────────────────────────────────────

_AGENTS_JSON_CANDIDATES = [
    Path(__file__).parent / "data" / "nemotron-agents.json",
    Path(__file__).parent.parent / "web-app" / "src" / "data" / "nemotron-agents.json",
]


def _load_personas() -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Return (id → persona, ordered ids) so sampling can use a list index."""
    for candidate in _AGENTS_JSON_CANDIDATES:
        if candidate.is_file():
            log.info("Loading Nemotron personas from %s", candidate)
            with candidate.open("r", encoding="utf-8") as fh:
                raw = json.load(fh)
            by_id = {row["id"]: row for row in raw if "id" in row}
            return by_id, list(by_id.keys())
    log.warning(
        "nemotron-agents.json not found in expected locations; sampling will fail."
    )
    return {}, []


_PERSONAS, _PERSONA_IDS = _load_personas()


def _sample_personas(count: int) -> list[dict[str, Any]]:
    """Return `count` distinct personas, sampled randomly from the pool."""
    if not _PERSONA_IDS:
        return []
    n = max(1, min(count, len(_PERSONA_IDS), MAX_AGENTS_PER_REQUEST))
    sampled_ids = random.sample(_PERSONA_IDS, n)
    return [_PERSONAS[i] for i in sampled_ids]


def _persona_for_frontend(persona: dict[str, Any]) -> dict[str, Any]:
    """Pick + derive only the fields the SPA actually renders, so the API
    response stays a fraction of the persona record's full weight."""
    narrative = (persona.get("persona") or "")[:_PERSONA_EXCERPT_CHARS]
    return {
        "id": persona["id"],
        "name": persona.get("name", ""),
        "gender": persona.get("gender", ""),
        "age": persona.get("age", 0),
        "ageGroup": persona.get("ageGroup", ""),
        "education": persona.get("education", ""),
        "occupation": persona.get("occupation", ""),
        "state": persona.get("state", ""),
        "region": persona.get("region", ""),
        "city": persona.get("city", ""),
        "maritalStatus": persona.get("maritalStatus", ""),
        "persona": narrative,
        "incomeBracket": income_bracket_of(persona),
        "occupationCategory": occupation_category_of(persona),
        "ethnicity": ethnicity_of(persona),
    }


# ── Gemini client ────────────────────────────────────────────────────

_ai_client: genai.Client | None = None


def get_gemini_client() -> genai.Client:
    global _ai_client
    if _ai_client is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY environment variable is required to simulate reactions."
            )
        _ai_client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(headers={"User-Agent": "aistudio-build"}),
        )
    return _ai_client


# ── Per-agent reaction schema ────────────────────────────────────────

AGENT_REACTION_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "score": {
            "type": "INTEGER",
            "description": (
                "This persona's stance toward the pitch, on a scale from -100 "
                "(strong opposition / hate) to +100 (strong approval / love). "
                "0 is neutral."
            ),
        },
        "quote": {
            "type": "STRING",
            "description": (
                "A 1-3 sentence first-person reaction in this persona's authentic, "
                "raw voice. Reference their lived experience, occupation, region, "
                "or relationships where natural."
            ),
        },
        "concerns": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "1-3 specific concerns or objections this persona has.",
        },
        "benefits": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "1-3 specific benefits or appeals this persona perceives.",
        },
    },
    "required": ["score", "quote", "concerns", "benefits"],
}


# ── URL extraction & scraping (unchanged from prior single-call flow) ───

_URL_RE = re.compile(r"(https?://[^\s]+)", re.IGNORECASE)
_TITLE_RE = re.compile(r"<title[^>]*>([\s\S]*?)</title>", re.IGNORECASE)
_META_DESC_RES = [
    re.compile(
        r"<meta[^>]*name=[\"']description[\"'][^>]*content=[\"']([\s\S]*?)[\"']",
        re.IGNORECASE,
    ),
    re.compile(
        r"<meta[^>]*content=[\"']([\s\S]*?)[\"'][^>]*name=[\"']description[\"']",
        re.IGNORECASE,
    ),
    re.compile(
        r"<meta[^>]*property=[\"']og:description[\"'][^>]*content=[\"']([\s\S]*?)[\"']",
        re.IGNORECASE,
    ),
]
_STRIP_BLOCKS = [
    re.compile(r"<script[^>]*>[\s\S]*?</script>", re.IGNORECASE),
    re.compile(r"<style[^>]*>[\s\S]*?</style>", re.IGNORECASE),
    re.compile(r"<nav[^>]*>[\s\S]*?</nav>", re.IGNORECASE),
    re.compile(r"<footer[^>]*>[\s\S]*?</footer>", re.IGNORECASE),
]
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_TRAILING_PUNCT_RE = re.compile(r"[.,;:()]+$")

_SCRAPE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
}


async def _scrape_one(client: httpx.AsyncClient, raw_url: str) -> str:
    clean_url = _TRAILING_PUNCT_RE.sub("", raw_url)
    try:
        log.info("Analyzing Web Link: live fetching content from %s...", clean_url)
        resp = await client.get(clean_url, headers=_SCRAPE_HEADERS, timeout=6.0)
        if resp.status_code >= 400:
            return (
                f"URL: {clean_url}\n"
                f"Status: Could not fetch due to HTTP Error {resp.status_code}."
            )

        html = resp.text
        title_match = _TITLE_RE.search(html)
        title = title_match.group(1).strip() if title_match else "Unknown Page Title"

        description = ""
        for pattern in _META_DESC_RES:
            m = pattern.search(html)
            if m:
                description = m.group(1).strip()
                break

        body = html
        for blk in _STRIP_BLOCKS:
            body = blk.sub("", body)
        body = _TAG_RE.sub(" ", body)
        body = _WS_RE.sub(" ", body).strip()
        if len(body) > 2000:
            body = body[:2000] + "... [truncated]"

        return (
            f"--- WEB PAGE ANALYSIS FOR {clean_url} ---\n"
            f"Title: {title}\n"
            f"Meta Description: {description}\n"
            f"Core Extracted Text Output:\n"
            f"{body}\n"
            "--------------------------------"
        )
    except Exception as err:
        log.exception("Failed to scrape %s", clean_url)
        return (
            f"URL: {clean_url}\n"
            "Status: Could not load live page contents due to network limits or bot "
            f"blockers. Generic info returned. Error: {err}"
        )


async def extract_and_fetch_urls(text: str) -> tuple[str, list[str]]:
    urls = _URL_RE.findall(text)
    if not urls:
        return "", []

    async with httpx.AsyncClient(follow_redirects=True) as client:
        results = []
        for u in urls[:2]:
            results.append(await _scrape_one(client, u))

    return "\n\n".join(results), [_TRAILING_PUNCT_RE.sub("", u) for u in urls]


# ── Per-agent prompting ──────────────────────────────────────────────


def _build_agent_prompt(persona: dict[str, Any], pitch: str, url_block: str) -> str:
    name = persona.get("name") or "Unknown"
    age = persona.get("age")
    gender = persona.get("gender") or "Unknown"
    state = persona.get("state") or "Unknown"
    city = persona.get("city") or "Unknown"
    region = persona.get("region") or "Unknown"
    education = persona.get("education") or "Unknown"
    occupation = persona.get("occupation") or "Unknown"
    marital = persona.get("maritalStatus") or "Unknown"
    income = persona.get("income")
    income_line = f"Annual income: ~${income:,}" if isinstance(income, int) else ""
    persona_narrative = (persona.get("persona") or "")[:500]
    cultural = (persona.get("culturalBackground") or "")[:500]
    professional = (persona.get("professionalPersona") or "")[:500]

    return f"""You are role-playing a specific US persona reacting to a pitch. Stay in character — your reaction must reflect *this person's* lived experience, values, anxieties, and tone, not a generic average.

PERSONA
- Name: {name}
- Age: {age} ({gender})
- Location: {city}, {state} ({region})
- Education: {education}
- Occupation: {occupation}
- Marital status: {marital}
{income_line}

Background: {persona_narrative}

Cultural background: {cultural}

Professional persona: {professional}

SUBJECT INTRODUCED TO YOU:
"{pitch}"

{url_block}

Respond strictly as this person. Provide:
- score: your honest stance from -100 (hate / strongly oppose) to +100 (love / strongly favor). 0 is neutral.
- quote: 1-3 sentences in your authentic first-person voice, raw and conversational. Mention details from your life (occupation, region, family, finances) where they naturally land.
- concerns: 1-3 specific objections you personally have.
- benefits: 1-3 specific things you personally find appealing or useful.

Output exactly conforming to the JSON schema."""


async def _react_one_agent(
    client: genai.Client,
    semaphore: asyncio.Semaphore,
    persona: dict[str, Any],
    pitch: str,
    url_block: str,
) -> dict[str, Any]:
    agent_id = persona["id"]
    prompt = _build_agent_prompt(persona, pitch, url_block)
    system_instruction = (
        f"You are simulating the inner voice of {persona.get('name', 'a US resident')} — "
        "a single specific US persona drawn from the NVIDIA Nemotron-Personas-USA dataset. "
        "React from their perspective only, with high demographic and cultural fidelity."
    )

    async with semaphore:
        try:
            response = await client.aio.models.generate_content(
                model="gemini-3.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=AGENT_REACTION_SCHEMA,
                    temperature=0.85,
                ),
            )
        except Exception as err:
            log.warning("Gemini call failed for %s: %s", agent_id, err)
            return {
                "agentId": agent_id,
                "error": str(err),
                "score": 0,
                "quote": "",
                "concerns": [],
                "benefits": [],
            }

    text = (response.text or "").strip()
    if not text:
        return {
            "agentId": agent_id,
            "error": "empty response",
            "score": 0,
            "quote": "",
            "concerns": [],
            "benefits": [],
        }

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as err:
        log.warning("Could not parse JSON for %s: %s", agent_id, err)
        return {
            "agentId": agent_id,
            "error": "bad json",
            "score": 0,
            "quote": "",
            "concerns": [],
            "benefits": [],
        }

    score = int(parsed.get("score") or 0)
    score = max(-100, min(100, score))
    return {
        "agentId": agent_id,
        "score": score,
        "quote": str(parsed.get("quote") or "").strip(),
        "concerns": [str(c) for c in (parsed.get("concerns") or []) if c],
        "benefits": [str(b) for b in (parsed.get("benefits") or []) if b],
    }


# ── FastAPI app ──────────────────────────────────────────────────────

app = FastAPI(title="Demographic Reaction Engine")


@app.get("/api/meta")
async def meta() -> JSONResponse:
    return JSONResponse(
        content={
            "totalAgents": len(_PERSONA_IDS),
            "maxAgentsPerRequest": MAX_AGENTS_PER_REQUEST,
        }
    )


@app.post("/api/react")
async def react(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON.")

    pitch = body.get("pitch")
    raw_count = body.get("count")

    if not isinstance(pitch, str) or not pitch.strip():
        raise HTTPException(
            status_code=400,
            detail="The pitch parameter is required and must be a non-empty string.",
        )

    if not isinstance(raw_count, int) or raw_count <= 0:
        raise HTTPException(
            status_code=400,
            detail="count must be a positive integer (number of personas to simulate).",
        )

    if not _PERSONA_IDS:
        raise HTTPException(
            status_code=500,
            detail="No Nemotron personas are loaded on the server.",
        )

    personas = _sample_personas(raw_count)

    log.info(
        "Fanning out %d per-agent Gemini calls for pitch (%d chars), concurrency=%d",
        len(personas),
        len(pitch),
        MAX_CONCURRENT_AGENT_CALLS,
    )

    fetched_context, urls = await extract_and_fetch_urls(pitch)
    url_block = ""
    if urls:
        log.info("Integrated page analysis metadata for %d links.", len(urls))
        url_block = f"""WEB SCRAPER ACTIVE: The following webpage content was extracted from the linked URL(s) in the pitch. Treat this content as the actual subject under examination.

{fetched_context}
"""

    try:
        client = get_gemini_client()
    except RuntimeError as err:
        raise HTTPException(status_code=500, detail=str(err))

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_AGENT_CALLS)
    reactions = await asyncio.gather(
        *(_react_one_agent(client, semaphore, p, pitch, url_block) for p in personas)
    )

    succeeded = sum(1 for r in reactions if not r.get("error"))
    log.info(
        "Completed fan-out: %d/%d agents returned valid reactions",
        succeeded,
        len(reactions),
    )

    # Shape the response so the frontend can render without further computation.
    result = aggregate(pitch, personas, reactions)
    reactions_by_id = {r["agentId"]: r for r in reactions}
    agent_records = []
    for persona in personas:
        slim = _persona_for_frontend(persona)
        reaction = reactions_by_id.get(persona["id"], {})
        slim["score"] = int(reaction.get("score") or 0)
        slim["quote"] = str(reaction.get("quote") or "")
        agent_records.append(slim)

    return JSONResponse(
        content={
            "pitch": pitch,
            "result": result,
            "agents": agent_records,
        }
    )


# ── Static frontend (production) ─────────────────────────────────────

_HERE = Path(__file__).parent
_DIST_CANDIDATES = [_HERE / "dist", _HERE.parent / "web-app" / "dist"]
_DIST_PATH = next((p for p in _DIST_CANDIDATES if p.is_dir()), _DIST_CANDIDATES[0])

if _DIST_PATH.is_dir():
    app.mount(
        "/assets",
        StaticFiles(directory=_DIST_PATH / "assets"),
        name="assets",
    )

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str) -> FileResponse:
        candidate = _DIST_PATH / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_DIST_PATH / "index.html")


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "3000"))
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=False)
