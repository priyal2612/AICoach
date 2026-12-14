"""Seeds demo candidates, jobs and a curated resource catalog. Safe to re-run."""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand

from standalone.models import Job, Profile

RESUME = """Asha Verma
Summary
Backend developer with 2 years of experience building REST services for small teams.
Experience
Software Engineer, Acme Pvt Ltd (2023 - 2025)
- Built REST APIs in Python and Django for an internal HR tool used by 300 employees.
- Wrote SQL reports in PostgreSQL that the finance team uses every week.
- Helped the team move deployments to Docker containers.
Intern, Nimbus Labs (2022 - 2023)
- Worked on bug fixes and small features in a Flask application.
Education
B.Tech Computer Science, 2022
Skills
Python, Django, SQL, Git, Docker, Flask
Contact: asha@example.com, +91 90000 00000
"""

JOBS = [
    ("Backend Developer (Python)", "Orbit Systems", "Pune",
     "Backend Developer\nWe need 3+ years of experience building APIs. Must have Python, Django, SQL and Docker. "
     "Nice to have: AWS, Kubernetes, system design. You will own services end to end."),
    ("Data Analyst", "Insight Co", "Hyderabad",
     "Data Analyst\n2+ years in analytics. Must have SQL, Excel and Power BI. Nice to have Python, statistics and Tableau."),
    ("Frontend Engineer", "Pixel Labs", "Bengaluru",
     "Frontend Engineer\n3+ years. Must have JavaScript, React, HTML and CSS. Nice to have TypeScript and REST APIs."),
    # sample design-lead postings (local demo data, not real openings)
    ("Lead Product Designer", "PhonePe", "Bengaluru",
     "Lead Product Designer\n7+ years in product design. Lead a team of 4 designers: mentoring, hiring and running "
     "design critiques. Strong stakeholder management with product and engineering. Figma, design systems."),
    ("Lead Product Designer", "Swiggy", "Bengaluru",
     "Lead Product Designer\n6+ years. Own design quality through design reviews and design ops. Mentor designers, "
     "take part in hiring, align stakeholders on product strategy. User research and prototyping."),
    ("Senior Product Designer", "Razorpay", "Bengaluru",
     "Senior Product Designer\n4+ years of product design. Figma, prototyping, user research, accessibility. "
     "Work with stakeholders across product and engineering; mentor junior designers."),
]


class Command(BaseCommand):
    def handle(self, *a, **kw):
        from standalone.auth import guest_user

        guest_user()  # the POC web app signs everyone in as the guest
        U = get_user_model()
        for name, plan, role in (("asha", "free", "Backend Developer"), ("ravi", "pro", "Data Analyst")):
            u, created = U.objects.get_or_create(username=name, defaults={"email": f"{name}@example.com"})
            p, _ = Profile.objects.get_or_create(user=u)
            if created or not p.skills:
                if name == "asha":
                    p.headline, p.current_role, p.target_role = "Backend developer, 2 yrs, Python + Django", "Software Engineer", role
                    p.years_experience, p.education, p.location = 2, "B.Tech CSE", "Pune"
                    p.skills = [
                        {"name": "Python", "level": "intermediate", "evidence": "2 yrs building Django REST APIs at Acme"},
                        {"name": "Django", "level": "intermediate", "evidence": "internal HR tool, 300 users"},
                        {"name": "SQL", "level": "intermediate", "evidence": "weekly finance reports in PostgreSQL"},
                        {"name": "Git", "level": "intermediate", "evidence": "daily team workflow"},
                        {"name": "Docker", "level": "beginner", "evidence": "helped containerise deployments"},
                    ]
                    p.resume_text = RESUME
                else:
                    p.headline, p.current_role, p.target_role = "Analyst, 4 yrs, SQL + Excel", "Business Analyst", role
                    p.years_experience, p.education, p.location = 4, "B.Com", "Hyderabad"
                    p.skills = [{"name": "SQL", "level": "advanced", "evidence": "4 yrs of reporting"},
                                {"name": "Excel", "level": "advanced", "evidence": "dashboards for sales"},
                                {"name": "Power BI", "level": "intermediate", "evidence": "monthly KPI pack"}]
                p.plan = plan
                p.save()
            self.stdout.write(f"X-User-Id: {name} (or {u.pk})  plan={plan}")
        # the Coach's learning-resource catalog is seeded by its own app
        call_command("seed_coach_catalog", verbosity=0)
        for title, company, loc, desc in JOBS:
            Job.objects.get_or_create(title=title, company=company, defaults={"location": loc, "description": desc})
        self.stdout.write(self.style.SUCCESS("seeded"))
