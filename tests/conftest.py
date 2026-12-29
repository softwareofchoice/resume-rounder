import pytest

from app import config, tailor
from app.assess import Job
from app.outline import Entry, Outline, Section

RESUME = """\
Zoë Łukasz
zoe@example.com | LinkedIn
Experience
Backend Engineer, Acme & Sons <R&D>    Jan 2022 – Present
Chicago, IL
• Built a Python service that cut billing
errors by 30%.
• Helped with meetings.
• Moved 40 reports to PostgreSQL, saving 6 hours a week
Skills
Languages: Python, SQL
Links:
linkedin.com/in/zoe
"""
JOB = Job(title="Data Engineer", company="Resend", url="https://e.com/1", description="Python")


@pytest.fixture
def outline():
    return Outline(
        name="Zoë Łukasz",
        contact=["zoe@example.com", "linkedin.com/in/zoe"],
        sections=[
            Section(
                heading="Experience",
                lines=[],
                entries=[
                    Entry(
                        title="Backend Engineer",
                        organization="Acme & Sons <R&D>",
                        location="Chicago, IL",
                        dates="Jan 2022 – Present",
                        details=[],
                        bullets=[
                            "Built a Python service that cut billing errors by 30%.",
                            "Helped with meetings.",
                            "Moved 40 reports to PostgreSQL, saving 6 hours a week",
                        ],
                    )
                ],
            ),
            Section(heading="Skills", lines=["Languages: Python, SQL"], entries=[]),
        ],
    )


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A config folder like job-listing-app's, and an empty data folder."""
    path = tmp_path / "config.yaml"
    path.write_text("resume: r.txt\nyears_of_experience: 4\nsearch: {titles: [x]}\nboards:\n")
    (tmp_path / "r.txt").write_text(RESUME, encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    monkeypatch.setattr(tailor, "CONFIG_PATH", path)
    monkeypatch.setattr(tailor, "DATA", tmp_path / "data")
    return tmp_path
