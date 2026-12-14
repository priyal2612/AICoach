"""Small skills dictionary (stand-in for the Elasticsearch skills index) + redaction."""
import re

# canonical: (aliases, prerequisites, related)
SKILL_DATA = {
    "python": (["py", "python3", "python 3"], [], ["django", "flask", "fastapi", "pandas", "numpy"]),
    "sql": (["mysql", "postgres", "postgresql"], [], ["data analysis", "excel"]),
    "javascript": (["js", "ecmascript", "es6"], ["html", "css"], ["typescript", "react", "node.js"]),
    "typescript": (["ts"], ["javascript"], ["react", "node.js"]),
    "react": (["reactjs", "react.js"], ["javascript", "html", "css"], ["typescript"]),
    "node.js": (["node", "nodejs"], ["javascript"], ["rest apis"]),
    "java": ([], [], ["spring boot", "data structures"]),
    "spring boot": (["spring"], ["java"], ["rest apis"]),
    "django": ([], ["python"], ["rest apis", "sql"]),
    "flask": ([], ["python"], ["rest apis"]),
    "fastapi": ([], ["python"], ["rest apis"]),
    "pandas": ([], ["python"], ["numpy", "data analysis"]),
    "numpy": ([], ["python"], ["pandas"]),
    "machine learning": (["ml"], ["python", "statistics"], ["pandas", "numpy"]),
    "statistics": (["stats"], [], ["data analysis"]),
    "data analysis": (["data analytics", "analytics"], ["excel", "sql"], ["power bi", "tableau", "pandas"]),
    "excel": (["ms excel", "spreadsheets"], [], ["data analysis"]),
    "power bi": (["powerbi"], ["excel"], ["data analysis"]),
    "tableau": ([], ["excel"], ["data analysis"]),
    "git": (["github"], [], ["devops"]),
    "docker": ([], ["linux"], ["kubernetes", "devops"]),
    "kubernetes": (["k8s"], ["docker"], ["devops"]),
    "aws": (["amazon web services"], ["linux"], ["devops"]),
    "linux": ([], [], ["devops"]),
    "html": ([], [], ["css"]),
    "css": ([], ["html"], ["javascript"]),
    "rest apis": (["rest", "restful", "rest api", "api design"], [], ["django", "node.js"]),
    "system design": ([], ["rest apis", "sql"], ["data structures"]),
    "data structures": (["dsa"], [], ["algorithms"]),
    "algorithms": ([], ["data structures"], []),
    "devops": (["ci/cd", "cicd"], ["linux", "git"], ["docker", "kubernetes"]),
    "communication": ([], [], []),
    # design and leadership (product design lead tracks)
    "product design": (["ux design", "ui/ux", "ux/ui", "interaction design"], [], ["user research", "figma"]),
    "figma": ([], [], ["prototyping", "design systems"]),
    "prototyping": (["prototypes"], [], ["figma"]),
    "user research": (["ux research", "usability testing"], [], ["product design"]),
    "design systems": (["design system"], ["product design"], ["figma"]),
    "design critique": (["design crit", "design crits", "design reviews", "design review"], ["product design"], []),
    "design ops": (["designops", "design operations"], [], ["design critique"]),
    "accessibility": (["a11y", "wcag"], [], ["product design"]),
    "mentoring": (["mentorship", "coaching designers", "mentor"], [], ["people management"]),
    "hiring": (["hiring and interviewing", "interviewing", "recruiting"], [], ["people management"]),
    "people management": (["team management", "managing a team", "line management"], [], ["mentoring", "hiring"]),
    "stakeholder management": (["stakeholder alignment", "cross-functional collaboration", "stakeholders"], [],
                               ["communication"]),
    "product strategy": (["design strategy", "roadmapping"], [], ["stakeholder management"]),
}

_ALIAS = {}
for _name, (_aliases, _p, _r) in SKILL_DATA.items():
    _ALIAS[_name] = _name
    for _a in _aliases:
        _ALIAS[_a] = _name
_PATTERN = re.compile(
    r"(?<![\w.])(" + "|".join(sorted((re.escape(a) for a in _ALIAS), key=len, reverse=True)) + r")(?![\w])",
    re.IGNORECASE,
)


def normalize(text):
    return _ALIAS.get((text or "").strip().lower())


def find_skills(text):
    """Canonical skills mentioned in text, in order of first appearance."""
    seen, out = set(), []
    for m in _PATTERN.finditer(text or ""):
        c = _ALIAS[m.group(1).lower()]
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def skill_info(name):
    c = normalize(name)
    if not c:
        return None
    _, pre, rel = SKILL_DATA[c]
    return {"id": c, "prerequisites": pre, "related": rel}


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s\-().]{8,}\d(?!\w)")
_CTC = re.compile(r"(?i)\b(ctc|current salary|expected salary|salary)\b[^.\n]{0,40}")


def redact(text):
    """Name/email/phone/CTC never reach a provider."""
    text = _EMAIL.sub("[email]", text or "")
    # a phone has 10-15 digits; this keeps date ranges like "2024 - 2026" and "(2019 - 2021)" intact
    text = _PHONE.sub(lambda m: "[phone]" if 10 <= sum(c.isdigit() for c in m.group()) <= 15 else m.group(), text)
    return _CTC.sub("[comp-redacted]", text)
