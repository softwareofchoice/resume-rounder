from io import BytesIO

import docx
import pytest

from app import render
from app.assess import Bullet, RatedEntry, RatedSection
from app.tailor import shorten

TEXT = "Built a Python service that handles 2 million events a day and cut errors by 30%, "


def resume(entries, bullets):
    def entry(number):
        points = [
            Bullet(id=n, text=TEXT * 2, score=90 - n - number, reason="Because.", removed=False)
            for n in range(bullets)
        ]
        return RatedEntry(
            title=f"Engineer {number}",
            organization="Acme",
            location="",
            dates="2020",
            details=[],
            bullets=points,
        )

    section = RatedSection(
        heading="Experience", lines=[], entries=[entry(n) for n in range(entries)]
    )
    return "Sam Example", ["sam@example.com"], [section]


def removed(sections):
    return [bullet for entry in sections[0].entries for bullet in entry.bullets if bullet.removed]


def test_levels_go_from_roomy_to_tight():
    used = [render.fit(*resume(1, bullets))[0] for bullets in range(10, 28)]
    positions = [render.LEVELS.index((item.size, item.edge, item.space)) for item in used]
    assert positions == sorted(positions)
    assert positions[0] == 0 and len(set(positions)) > 3


def test_avoids_short_last_lines():
    _, _, sections = parts = resume(1, 1)
    # At the widest margin, one word of this goes onto a second line.
    text = (
        "Built a Python service that handles 2 million events a day and cut errors by 30% for all"
    )
    bullet = sections[0].entries[0].bullets[0]
    size, edge, space = render.LEVELS[0]
    widest = render.Layout(size, render.MARGINS[0], edge, space)
    while render.build_pdf(widest, *parts)[2] == 0 or bullet.text.startswith(TEXT):
        text += " x"
        bullet.text = text
    layout = render.fit(*parts)[0]
    assert layout.margin < widest.margin
    assert render.build_pdf(layout, *parts)[2] == 0


def test_removes_nothing_more_when_it_fits():
    _, _, sections = parts = resume(4, 5)
    shorten(*parts)
    assert not removed(sections)


@pytest.mark.parametrize("bullets", [1, 4, 6])
def test_word_uses_the_same_layout(bullets):
    parts = resume(4, bullets)
    layout, _, pages = render.fit(*parts)
    assert pages == 1
    document = docx.Document(BytesIO(render.word(*parts)))
    assert document.styles["Normal"].font.size.pt == layout.size
    assert document.sections[0].left_margin.inches == pytest.approx(layout.margin, abs=0.01)


def test_leaves_out_the_lowest_scores_when_too_long():
    _, _, sections = parts = resume(4, 12)
    assert render.pdf(*parts)[1] == 2
    shorten(*parts)
    assert render.pdf(*parts)[1] == 1
    left_out = removed(sections)
    kept = [b.score for e in sections[0].entries for b in e.bullets if not b.removed]
    assert left_out and max(b.score for b in left_out) <= min(kept)
    assert left_out[0].reason == "Because. Left out to fit one page."


def test_keeps_two_points_for_each_entry_even_when_too_long():
    _, _, sections = parts = resume(20, 3)
    shorten(*parts)
    assert len(removed(sections)) == 20
    assert render.pdf(*parts)[1] == 2
