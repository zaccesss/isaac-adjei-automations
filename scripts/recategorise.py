"""
One-off backfill: re-categorise existing scraped applications into the correct dashboard tabs using
the same Groq -> Gemini -> OpenRouter chain the scraper uses. Old rows have no stored description, so
it categorises from title + company only - still far better than the original regex, which dumped 74%
of roles into "Software Engineering" and never produced the Hardware or Startups tabs at all.

It keeps the reliable company-based FAANG+/Quant categories, updates ONLY the category column (never
status, notes, starred, applied_date or any user field) and is safe to re-run. Set
RECATEGORISE_DRY_RUN=1 to preview the changes without writing them.

Env required: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and at least one of GROQ_API_KEY /
GOOGLE_AI_API_KEY / OPENROUTER_API_KEY.
"""

import os
import sys
import json
import time

import requests

# reuse the scraper package's own category set and company lists rather than
# keeping a second copy here that could drift out of step with what the scraper
# stamps on insert. filters and ai import nothing heavier than requests, so this
# adds no dependency to the recategorise workflow.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jobs"))
from scraper.ai import AI_CATEGORIES as CATEGORIES  # noqa: E402
from scraper.filters import _FAANG, _QUANT_COMPANIES  # noqa: E402

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GOOGLE_AI_API_KEY = os.environ.get("GOOGLE_AI_API_KEY", "").strip()
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
DRY_RUN = bool(os.environ.get("RECATEGORISE_DRY_RUN", "").strip())
BATCH = 40

def company_category(company: str):
    """The high-confidence company-based tabs, kept exactly as the scraper's regex assigns them."""
    c = (company or "").lower()
    if any(f in c for f in _FAANG):
        return "FAANG+"
    if any(q in c for q in _QUANT_COMPANIES):
        return "Quant Developer"
    return None


def _headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }


def fetch_scraped() -> list[dict]:
    """Read every scraped row, paginating past PostgREST's 1000-row cap."""
    rows, offset = [], 0
    while True:
        resp = requests.get(
            f"{SUPABASE_URL}/rest/v1/applications",
            params={
                "select": "id,company,role,category",
                "status": "eq.scraped",
                "order": "id",
                "limit": 1000,
                "offset": offset,
            },
            headers=_headers(),
            timeout=30,
        )
        resp.raise_for_status()
        page = resp.json()
        rows.extend(page)
        if len(page) < 1000:
            return rows
        offset += 1000


def update_category(row_id, category: str) -> None:
    resp = requests.patch(
        f"{SUPABASE_URL}/rest/v1/applications",
        params={"id": f"eq.{row_id}"},
        headers=_headers(),
        json={"category": category},
        timeout=30,
    )
    resp.raise_for_status()


# free-tier model ids per provider, most-capable first, verified live against each provider's own
# catalog. Several per provider (not just one) so a single model being rate-limited or temporarily
# pulled from the free tier does not fail the whole provider - GitHub Models is gone entirely
# (retired 2026-07-30), so that provider is dropped rather than pointed at a dead endpoint.
_GROQ_MODELS = ("llama-3.3-70b-versatile", "openai/gpt-oss-120b", "openai/gpt-oss-20b")
_OPENROUTER_MODELS = (
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "inclusionai/ling-3.0-flash:free",
    "poolside/laguna-s-2.1:free",
    "poolside/laguna-xs-2.1:free",
)


def _try_chat_models(url: str, headers: dict, models: tuple, prompt: str):
    """Try each OpenAI-compatible chat/completions model in turn, returning the first real reply."""
    last_exc = None
    for model in models:
        try:
            resp = requests.post(
                url,
                headers=headers,
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You categorise job adverts and reply with JSON only."},
                        {"role": "user", "content": prompt},
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0,
                    "max_tokens": 900,
                },
                timeout=45,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            last_exc = e
            continue
    if last_exc:
        raise last_exc
    return None


def _call_groq(prompt: str):
    if not GROQ_API_KEY:
        return None
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    return _try_chat_models("https://api.groq.com/openai/v1/chat/completions", headers, _GROQ_MODELS, prompt)


def _call_gemini(prompt: str):
    if not GOOGLE_AI_API_KEY:
        return None
    resp = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent",
        # the key travels in a header so an exception's URL text can never carry it.
        headers={"x-goog-api-key": GOOGLE_AI_API_KEY},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
        },
        timeout=45,
    )
    resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


def _call_openrouter(prompt: str):
    if not OPENROUTER_API_KEY:
        return None
    headers = {"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"}
    return _try_chat_models("https://openrouter.ai/api/v1/chat/completions", headers, _OPENROUTER_MODELS, prompt)


_PROVIDERS = (("Groq", _call_groq), ("Gemini", _call_gemini), ("OpenRouter", _call_openrouter))


def ai_categorise(batch: list[tuple]) -> dict:
    """batch = list of (index, role, company). Returns {index: category} for valid categories only."""
    lines = "\n".join(f"{i}. {role} | {company}" for i, role, company in batch)
    prompt = (
        "Categorise each job below into exactly one of these tabs:\n"
        '["Accessibility","AI and Machine Learning","Cyber Security","Data Science","DevOps and Infrastructure",'
        '"Embedded","FAANG+","Hardware","IT","Quant Developer","Software Engineering","Startups",'
        '"Tech Consulting"]\n'
        "Accessibility for accessibility, assistive technology or inclusive design roles, Embedded for firmware/FPGA/RTOS/robotics roles, Hardware for circuit/electronics/PCB/chip design, Quant "
        "Developer for trading or quant roles, Startups for clearly early-stage startup roles, FAANG+ "
        "only for Google/Meta/Amazon/Apple/Microsoft/Netflix/OpenAI/Anthropic/DeepMind.\n"
        'Reply with JSON {"results": [{"i": <number>, "category": <tab>}, ...]} covering every job.\n\n'
        f"JOBS (number | role | company):\n{lines}"
    )
    for name, fn in _PROVIDERS:
        try:
            content = fn(prompt)
        except Exception as exc:
            print(f"  ~ {name} failed: {exc}")
            continue
        if not content:
            continue
        try:
            data = json.loads(content)
        except Exception:
            continue
        out = {}
        for item in (data.get("results") or []):
            try:
                idx = int(item.get("i"))
            except (TypeError, ValueError):
                continue
            cat = item.get("category")
            if isinstance(cat, str) and cat.strip() in CATEGORIES:
                out[idx] = cat.strip()
        if out:
            return out
    return {}


def main() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        sys.exit("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
    if not (GROQ_API_KEY or GOOGLE_AI_API_KEY or OPENROUTER_API_KEY):
        sys.exit("Set at least one AI key (Groq / Google / OpenRouter).")

    rows = fetch_scraped()
    # only touch the "Software Engineering" catch-all - rows already sorted into a specific tab are
    # left exactly as they are, so a category that is already correct can never be changed.
    rows = [r for r in rows if (r.get("category") or "") == "Software Engineering"]
    print(f"Loaded {len(rows)} 'Software Engineering' rows to re-categorise. DRY_RUN={DRY_RUN}")

    changed = 0
    pending = []
    # first lock in the reliable company-based categories.
    for r in rows:
        cc = company_category(r.get("company"))
        if cc:
            if r.get("category") != cc:
                if not DRY_RUN:
                    update_category(r["id"], cc)
                changed += 1
                print(f"  {r.get('company')} | {r.get('role')}: {r.get('category')} -> {cc}")
        else:
            pending.append(r)

    # categorise the rest in batches through the AI.
    for start in range(0, len(pending), BATCH):
        chunk = pending[start:start + BATCH]
        result = ai_categorise([(i, c.get("role", ""), c.get("company", "")) for i, c in enumerate(chunk)])
        for i, c in enumerate(chunk):
            cat = result.get(i)
            if cat and cat != c.get("category"):
                if not DRY_RUN:
                    update_category(c["id"], cat)
                changed += 1
                print(f"  {c.get('company')} | {c.get('role')}: {c.get('category')} -> {cat}")
        print(f"  ...processed {min(start + BATCH, len(pending))}/{len(pending)}")
        time.sleep(5)

    print(f"Done. {changed} categor{'y' if changed == 1 else 'ies'} {'would change' if DRY_RUN else 'changed'}.")


if __name__ == "__main__":
    from lib.report_failure import guard

    with guard("recategorise"):
        main()
