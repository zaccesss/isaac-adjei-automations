"""Optional AI field extraction: Groq then Gemini then OpenRouter, each trying several free models."""

import re
import time
import json
import requests
from .filters import CATEGORIES, detect_category
from . import config

# ─── AI FIELD EXTRACTION (Groq -> Gemini -> OpenRouter, optional) ────────────
# when a new role carries a description, an LLM is asked to pick the correct category tab and extract
# the fields the ATS did not provide (salary, work mode, opening and closing dates, visa
# sponsorship, CV and cover letter requirements).
# it only ever fills genuinely empty scraper-owned fields, keeps the company-based FAANG+/Quant
# categories from the regex, never overrides an ATS value and never touches user-owned columns. Groq
# is tried first, then Gemini, then OpenRouter, each itself trying several free models before
# moving on, so a rate limit or outage on any single model or provider still leaves a working
# fallback. The whole step is skipped when none of the three keys is set.


# the exact category tabs the dashboard groups by - the model must pick one of these or null. The names
# come from filters.CATEGORIES, the list detect_category also answers from, so the two cannot drift.
AI_CATEGORIES = set(CATEGORIES)
# the same names as a JSON list for the prompts, in the dashboard's order
CATEGORY_PROMPT_LIST = "[" + ",".join(f'"{name}"' for name in CATEGORIES) + "]"
# what each tab means, shared with the re-categorise script so both prompts describe the tabs alike
CATEGORY_GUIDE = (
    "Accessibility for accessibility, assistive technology or inclusive design roles, Embedded for "
    "firmware/FPGA/RTOS/robotics, Hardware for circuit/electronics/PCB/chip design, Quant Developer for "
    "trading or quant roles, Other Engineering for mechanical, civil, aerospace, chemical, energy or "
    "manufacturing engineering with no computing or electronics work, Startups only when the advert "
    "itself says the employer is an early-stage start-up and no narrower tab fits, FAANG+ only for "
    "Google/Meta/Amazon/Apple/Microsoft/Netflix/OpenAI/Anthropic/DeepMind"
)
_AI_WORK_MODES = {
    "remote": "Remote", "hybrid": "Hybrid", "on-site": "On-site",
    "on site": "On-site", "onsite": "On-site", "in-office": "On-site", "in office": "On-site",
}
_AI_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_AI_NULLISH = {"", "null", "none", "n/a", "na", "not specified", "unspecified", "not stated"}


def _ai_label(v):
    """Coerce a model value to the 'Yes'/'No'/'Optional' labels the app stores or None."""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("yes", "true", "required"):
            return "Yes"
        if s in ("no", "false", "not required"):
            return "No"
        if s == "optional":
            return "Optional"
    return None


def _validate_ai(data: dict) -> dict:
    """Validate and coerce raw model output into clean, scraper-owned values."""
    out = {}
    if not isinstance(data, dict):
        return out
    cat = data.get("category")
    if isinstance(cat, str) and cat.strip() in AI_CATEGORIES:
        out["category"] = cat.strip()
    if isinstance(data.get("sponsors_visa"), bool):
        out["sponsors_visa"] = data["sponsors_visa"]
    sal = data.get("salary")
    if isinstance(sal, str) and sal.strip().lower() not in _AI_NULLISH:
        out["salary_range"] = sal.strip()[:120]
    wm = data.get("work_mode")
    if isinstance(wm, str) and wm.strip().lower() in _AI_WORK_MODES:
        out["work_mode"] = _AI_WORK_MODES[wm.strip().lower()]
    dl = data.get("deadline")
    if isinstance(dl, str) and _AI_DATE_RE.match(dl.strip()):
        out["deadline"] = dl.strip()
    cl = _ai_label(data.get("cover_letter_required"))
    if cl is not None:
        out["cover_letter_required"] = cl
    cv = _ai_label(data.get("cv_required"))
    if cv is not None:
        out["cv_required"] = cv
    od = data.get("opening_date")
    if isinstance(od, str) and _AI_DATE_RE.match(od.strip()):
        out["opening_date"] = od.strip()
    return out


def _build_ai_prompt(snippet: str, title: str, company: str) -> str:
    return (
        "From the job advert below, extract these facts and reply with a JSON object using exactly "
        "these keys. Use null whenever the advert does not state a value - never guess.\n"
        f'{{"category": one of {CATEGORY_PROMPT_LIST}, '
        '"sponsors_visa": true|false|null, "salary": string|null, '
        '"work_mode": "Remote"|"Hybrid"|"On-site"|null, "deadline": "YYYY-MM-DD"|null, '
        '"opening_date": "YYYY-MM-DD"|null, "cv_required": true|false|null, '
        '"cover_letter_required": true|false|null}\n'
        f"category is the single best-fit tab: {CATEGORY_GUIDE}. sponsors_visa is "
        "true only if it explicitly offers visa sponsorship, false only if it explicitly rules it "
        "out. salary is the stated pay verbatim. deadline is the closing date and opening_date is when "
        "applications open. cv_required is true only if a CV or resume is explicitly required, "
        "false only if the advert explicitly says none is needed.\n\n"
        f"ROLE: {title}\nCOMPANY: {company}\n\nADVERT:\n{snippet}"
    )


# ═══ MODEL LIST ═════════════════════════════════════════════════════════════
# every model id this job calls lives between this marker and END MODEL LIST, so a refresh of the ids
# is one edit in one place: _GROQ_MODELS, _OPENROUTER_MODELS and _GEMINI_MODEL below. The ids are
# supplied from the dashboard's own model review; change them here only.
# free-tier model ids per provider, most-capable first, verified live against each provider's own
# catalog. Several per provider (not just one) so a single model being rate-limited or temporarily
# pulled from the free tier does not bench the whole provider - GitHub Models is gone entirely
# (retired 2026-07-30), so that provider is dropped rather than pointed at a dead endpoint.
_GROQ_MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")
_OPENROUTER_MODELS = (
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3.5-lightning:free",
)
_GEMINI_MODEL = "gemini-3.8-flash"
# ═══ END MODEL LIST ═════════════════════════════════════════════════════════


def _try_chat_models(url: str, headers: dict, models: tuple, prompt: str, timeout: int):
    """Try each OpenAI-compatible chat/completions model in turn, returning the first real reply.
    A model that errors or comes back empty (rate-limited, temporarily pulled from the free tier)
    just falls through to the next one in the same provider, rather than failing the whole call."""
    last_exc = None
    for model in models:
        try:
            resp = requests.post(
                url,
                headers=headers,
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You extract structured facts from job adverts and reply with JSON only."},
                        {"role": "user", "content": prompt},
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0,
                    "max_tokens": 220,
                },
                timeout=timeout,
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
    if not config.GROQ_API_KEY:
        return None
    headers = {"Authorization": f"Bearer {config.GROQ_API_KEY}", "Content-Type": "application/json"}
    return _try_chat_models("https://api.groq.com/openai/v1/chat/completions", headers, _GROQ_MODELS, prompt, 30)


def _call_gemini(prompt: str):
    if not config.GOOGLE_AI_API_KEY:
        return None
    resp = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{_GEMINI_MODEL}:generateContent",
        # the key travels in a header so an exception's URL text can never carry it.
        headers={"x-goog-api-key": config.GOOGLE_AI_API_KEY},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


def _call_openrouter(prompt: str):
    if not config.OPENROUTER_API_KEY:
        return None
    headers = {"Authorization": f"Bearer {config.OPENROUTER_API_KEY}", "Content-Type": "application/json"}
    return _try_chat_models("https://openrouter.ai/api/v1/chat/completions", headers, _OPENROUTER_MODELS, prompt, 30)


_AI_PROVIDERS = (("Groq", _call_groq), ("Gemini", _call_gemini), ("OpenRouter", _call_openrouter))


def ai_extract(ctx, text: str, title: str = "", company: str = "") -> dict:
    """Extract scraper-owned fields from a description, trying Groq -> Gemini -> OpenRouter in turn,
    each itself trying several free models first. A rate-limited provider is benched for the rest
    of the run so the others carry it. Returns {} on exhausted budget, no key or total failure, so
    the scraper degrades gracefully."""
    if ctx.ai_calls >= config.AI_BUDGET:
        return {}
    snippet = (text or "").strip()[:6000]
    if len(snippet) < 80:
        return {}
    if not (config.GROQ_API_KEY or config.GOOGLE_AI_API_KEY or config.OPENROUTER_API_KEY):
        return {}
    ctx.ai_calls += 1
    prompt = _build_ai_prompt(snippet, title, company)
    for name, fn in _AI_PROVIDERS:
        # a provider that hit its rate limit (or failed three calls running) is benched
        # for the rest of the run, so every later extraction goes straight to the
        # providers still answering instead of queueing behind a known-dead limit.
        if ctx.ai_provider_failures.get(name, 0) >= 3:
            continue
        try:
            content = fn(prompt)
        except Exception as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status == 429:
                ctx.ai_provider_failures[name] = 3
                print(f"  ~ AI provider {name} rate limited - benched for the rest of the run")
            else:
                ctx.ai_provider_failures[name] = ctx.ai_provider_failures.get(name, 0) + 1
                print(f"  ~ AI provider {name} failed: {e}")
            continue
        if not content:
            continue
        try:
            result = _validate_ai(json.loads(content))
        except Exception:
            continue
        ctx.ai_provider_failures[name] = 0
        time.sleep(1.5)
        return result
    time.sleep(1.5)
    return {}


def _ai_fill(ctx, job: dict) -> None:
    """Categorise a new job and fill its empty scraper-owned fields from the description, in place.
    The reliable company-based FAANG+/Quant categories from the regex are kept; the model sets the
    rest of the tabs and never overrides a value the ATS already provided."""
    regex_cat = detect_category(job["company"], job["role"])
    fields_complete = (
        job.get("sponsors_visa") is not None
       and job.get("salary_range")
       and job.get("work_mode")
       and job.get("deadline")
       and job.get("opening_date")
       and job.get("cv_required")
       and job.get("cover_letter_required") is not None
    )
    # skip the call only when the company-based category is high-confidence and nothing is missing.
    if regex_cat in ("FAANG+", "Quant Developer") and fields_complete:
        job["category"] = regex_cat
        return
    ai = ai_extract(ctx, job.get("description", ""), job.get("role", ""), job.get("company", ""))
    # keep the reliable company-based regex categories, otherwise take the model's tab.
    if regex_cat in ("FAANG+", "Quant Developer"):
        job["category"] = regex_cat
    elif ai.get("category"):
        job["category"] = ai["category"]
    if not ai:
        return
    if ai.get("sponsors_visa") is not None and job.get("sponsors_visa") is None:
        job["sponsors_visa"] = ai["sponsors_visa"]
    if ai.get("salary_range") and not job.get("salary_range"):
        job["salary_range"] = ai["salary_range"]
    if ai.get("work_mode") and not job.get("work_mode"):
        job["work_mode"] = ai["work_mode"]
    if ai.get("deadline") and not job.get("deadline"):
        job["deadline"] = ai["deadline"]
    if ai.get("cover_letter_required") is not None and job.get("cover_letter_required") is None:
        job["cover_letter_required"] = ai["cover_letter_required"]
    if ai.get("cv_required") and not job.get("cv_required"):
        job["cv_required"] = ai["cv_required"]
    if ai.get("opening_date") and not job.get("opening_date"):
        job["opening_date"] = ai["opening_date"]
    print(f"  * AI enriched {job.get('company')} | {job.get('role')} -> {job.get('category')} | {ai}")
