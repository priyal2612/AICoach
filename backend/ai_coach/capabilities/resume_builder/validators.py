"""Truthfulness checks for anything the Coach writes in the candidate's name (resumes, improved answers).

A generated text may only state facts found in the candidate's own material. Deterministically checkable claims -
numbers and percentages, years, skills (the skills dictionary), email addresses and links - are compared with the
source; a number that appears only in the output is replaced by a placeholder, and unsupported skills are reported
so the candidate decides. Free-text claims (an employer's name) are covered by the prompt and by the candidate's
review, which the UI asks for before export.
"""

from __future__ import annotations

import re

from platform_core.host import skills

NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(\s?%|\s?x\b|k\b)?", re.I)
YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
LINK = re.compile(r"(https?://\S+|[\w.+-]+@[\w-]+\.[\w.]+)")


def _numbers(text: str) -> set[str]:
    return {m.group(1).replace(",", "") for m in NUMBER.finditer(text)}


def unsupported_claims(output: str, source: str) -> list[str]:
    """Claims in `output` that `source` does not support."""
    out: list[str] = []
    src_numbers = _numbers(source)
    out += [f"number {n}" for n in sorted(_numbers(output) - src_numbers) if n not in ("1", "2", "3")]
    out += [f"year {y}" for y in sorted(set(YEAR.findall(output)) - set(YEAR.findall(source)))]
    have = set(skills.find_skills(source))
    out += [f"skill {s}" for s in skills.find_skills(output) if s not in have]
    out += [f"link {link}" for link in sorted(set(LINK.findall(output)) - set(LINK.findall(source)))]
    return out


def enforce(markdown: str, source: str) -> tuple[str, list[str]]:
    """Replace invented numbers and years with placeholders; return the cleaned text and what was not supported."""
    problems = unsupported_claims(markdown, source)
    src_numbers, src_years = _numbers(source), set(YEAR.findall(source))

    def number(m: re.Match[str]) -> str:
        value = m.group(1).replace(",", "")
        if YEAR.fullmatch(value):
            return m.group(0) if value in src_years else "[add year]"
        return m.group(0) if value in src_numbers or value in ("1", "2", "3") else "[add number]"

    return NUMBER.sub(number, markdown), problems
