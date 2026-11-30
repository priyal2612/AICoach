"""Deterministic resume checks (no model): sections, length, contact lines, date gaps, ATS risks and keyword
coverage against a job description. They feed the model's review and set part of the final score."""

from __future__ import annotations

import itertools
import re
from typing import Any

from platform_core.host import skills

SECTIONS = {
    "summary": r"\b(summary|objective|profile)\b",
    "experience": r"\b(experience|employment|work history)\b",
    "education": r"\beducation\b",
    "skills": r"\bskills\b",
    "projects": r"\bprojects?\b",
}
REQUIRED = ("summary", "experience", "education", "skills")


def checks(text: str, jd_text: str = "") -> dict[str, Any]:
    words = len(text.split())
    present = [k for k, rx in SECTIONS.items() if re.search(rx, text, re.I)]
    years = sorted({int(y) for y in re.findall(r"\b(19[89]\d|20[0-4]\d)\b", text)})
    out: dict[str, Any] = {
        "word_count": words,
        "length_ok": 200 <= words <= 900,
        "sections_present": present,
        "sections_missing": [k for k in REQUIRED if k not in present],
        "has_email": bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)),
        "has_phone": bool(re.search(r"\+?\d[\d\s\-()]{8,}\d", text)),
        "date_gaps": [f"{a}-{b}" for a, b in itertools.pairwise(years) if b - a > 2],
        "ats_risks": [r for r, hit in (("tables or pipe characters", text.count("|") > 6),
                                       ("very long lines", any(len(line) > 220 for line in text.splitlines())))
                      if hit],
    }
    if jd_text:
        want, have = skills.find_skills(jd_text), set(skills.find_skills(text))
        out["jd_keywords_missing"] = [s for s in want if s not in have]
        out["keyword_coverage"] = round(len(set(want) & have) / len(want), 2) if want else 1.0
    return out


def rule_score(c: dict[str, Any]) -> float:
    """0-100 from the deterministic checks alone."""
    score = 100.0
    score -= 12 * len(c["sections_missing"])
    score -= 0 if c["length_ok"] else 10
    score -= 0 if c["has_email"] else 8
    score -= 5 * len(c["ats_risks"]) + 3 * len(c["date_gaps"])
    if "keyword_coverage" in c:
        score -= 30 * (1 - c["keyword_coverage"])
    return max(0.0, round(score, 1))


def blended_score(model_score: float, c: dict[str, Any]) -> float:
    """The final score: mostly the model's judgement, anchored by the rules (the model can't hide a missing section)."""
    return round(0.7 * model_score + 0.3 * rule_score(c), 1)
