"""Seed data the coach needs to work: the curated learning-resource catalog. Safe to re-run.
(In KonnectNXT, apps register their seeds in seeds.py too.)"""

from __future__ import annotations

from django.utils import timezone

from coach.models import CatalogResource

# Well-known public learning sites. verified_at is set by the seed; re-verify with a link checker before launch.
CATALOG = [
    ("python", "beginner", "The Python Tutorial (official)", "https://docs.python.org/3/tutorial/", "docs", "python.org", "free", 15),
    ("python", "beginner", "CS50's Introduction to Programming with Python", "https://cs50.harvard.edu/python/", "course", "Harvard CS50", "free", 40),
    ("python", "beginner", "Kaggle Learn: Python", "https://www.kaggle.com/learn/python", "course", "Kaggle", "free", 5),
    ("python", "intermediate", "Real Python tutorials", "https://realpython.com/", "docs", "Real Python", "freemium", 20),
    ("python", "beginner", "roadmap.sh Python roadmap", "https://roadmap.sh/python", "docs", "roadmap.sh", "free", 2),
    ("sql", "beginner", "SQLBolt interactive lessons", "https://sqlbolt.com/", "practice", "SQLBolt", "free", 6),
    ("sql", "beginner", "Kaggle Learn: Intro to SQL", "https://www.kaggle.com/learn/intro-to-sql", "course", "Kaggle", "free", 3),
    ("django,python", "intermediate", "Django official tutorial", "https://docs.djangoproject.com/en/5.2/intro/tutorial01/", "docs", "Django", "free", 10),
    ("javascript,html,css", "beginner", "MDN Learn web development", "https://developer.mozilla.org/en-US/docs/Learn_web_development", "docs", "MDN", "free", 30),
    ("javascript", "beginner", "javascript.info", "https://javascript.info/", "docs", "javascript.info", "free", 30),
    ("git", "beginner", "Pro Git book", "https://git-scm.com/book/en/v2", "book", "git-scm", "free", 12),
    ("docker", "beginner", "Docker Get Started", "https://docs.docker.com/get-started/", "docs", "Docker", "free", 4),
    ("data structures,algorithms", "intermediate", "LeetCode", "https://leetcode.com/", "practice", "LeetCode", "freemium", 40),
    ("machine learning,python", "beginner", "Kaggle Learn: Intro to Machine Learning", "https://www.kaggle.com/learn/intro-to-machine-learning", "course", "Kaggle", "free", 3),
    ("pandas,data analysis,python", "beginner", "Kaggle Learn: Pandas", "https://www.kaggle.com/learn/pandas", "course", "Kaggle", "free", 4),
]


def seed_catalog() -> int:
    for tags, level, title, url, typ, provider, cost, hrs in CATALOG:
        CatalogResource.objects.get_or_create(
            url=url, defaults={"skill_tags": "," + tags + ",", "level": level, "title": title, "type": typ,
                               "provider": provider, "cost": cost, "est_hours": hrs, "verified_at": timezone.now()})
    return len(CATALOG)
