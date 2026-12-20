"""Public job boards. Only fixed employer URLs leave the server."""
import html
import re
from functools import lru_cache
from threading import Lock
from time import monotonic

import httpx

from app.services.skill_extractor import extract_skills

BOARDS = {"canonical": "Canonical", "grafanalabs": "Grafana Labs", "gitlab": "GitLab"}
_lock = Lock()
_cache = {}


def listings(board, rows):
    for row in rows:
        if not isinstance(row, dict):
            continue
        url = row.get("absolute_url") or ""
        if not re.fullmatch(
            rf"https://(?:job-boards|boards)\.greenhouse\.io/{board}/jobs/[0-9]+(?:\?[^\s]*)?",
            str(url),
        ):
            continue
        title = str(row.get("title") or "").strip()
        location = (row.get("location") or {}).get("name") or ""
        body = html.unescape(str(row.get("content") or ""))
        body = re.sub(r"(?i)</(?:li|p|h[1-6]|div)>|<br\s*/?>", "\n", body)
        body = html.unescape(re.sub(r"<[^>]*>", "", body)).strip()
        if title and len(body) >= 20:
            yield dict(title=title, company=BOARDS[board], location=location,
                       url=url, description=body)


def read_boards():
    jobs, unavailable = [], []
    with _lock:
        for board, company in BOARDS.items():
            cached = _cache.get(board)
            if not cached or monotonic() >= cached[0]:
                try:
                    response = httpx.get(
                        f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true",
                        timeout=6,
                    )
                    response.raise_for_status()
                    rows = response.json()["jobs"]
                    if not isinstance(rows, list):
                        raise ValueError
                    cached = (monotonic() + 900, list(listings(board, rows)))
                    _cache[board] = cached
                except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                    unavailable.append(company)
                    continue
            jobs.extend(cached[1])
    return jobs, unavailable


@lru_cache(maxsize=256)
def _skill_pattern(skill):
    return re.compile(r"(?<![\w+#])" + re.escape(skill) + r"(?![\w+#])", re.I)


def rank_jobs(skills, jobs, location=""):
    ranked = []
    patterns = [(s, _skill_pattern(s)) for s in skills if len(s) > 1]
    for job in jobs:
        if location.strip().casefold() not in job["location"].casefold():
            continue
        text = job["title"] + "\n" + job["description"]
        folded = text.casefold()
        shared = sorted(s for s, pattern in patterns if s.casefold() in folded and pattern.search(text))
        if shared:
            ranked.append({**job, "shared": shared})
    ranked.sort(key=lambda row: (-len(row["shared"]), row["title"], row["company"]))
    return ranked[:10]


def search_jobs(text, location):
    skills = extract_skills(text)["all_skills"]
    if not skills:
        return {"items": [], "unavailable": [], "skills_found": False}
    jobs, unavailable = read_boards()
    return {"items": rank_jobs(skills, jobs, location),
            "unavailable": unavailable, "skills_found": True}
