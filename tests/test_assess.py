from conftest import JOB

from app.assess import Assessment, Verdict, apply, build_prompt


def verdict(number, score, remove):
    return Verdict(id=number, score=score, remove=remove, reason="Because.")


def test_removes_weak_points_and_puts_the_best_first(outline):
    rated = apply(
        outline,
        Assessment(bullets=[verdict(1, 70, False), verdict(2, 5, True), verdict(3, 900, False)]),
    )
    bullets = rated[0].entries[0].bullets
    assert [(item.id, item.score, item.removed) for item in bullets] == [
        (3, 100, False),
        (1, 70, False),
        (2, 5, True),
    ]


def test_keeps_the_best_two_when_all_are_weak(outline):
    rated = apply(outline, Assessment(bullets=[verdict(n, n, True) for n in (1, 2, 3)]))
    assert [item.id for item in rated[0].entries[0].bullets if not item.removed] == [3, 2]


def test_keeps_points_the_model_forgot(outline):
    rated = apply(outline, Assessment(bullets=[verdict(1, 80, False), verdict(99, 1, True)]))
    bullets = rated[0].entries[0].bullets
    assert [(item.id, item.score, item.removed) for item in bullets] == [
        (1, 80, False),
        (2, None, False),
        (3, None, False),
    ]


def test_prompt_numbers_every_point(outline):
    prompt = build_prompt(JOB, outline)
    assert "[3] Moved 40 reports" in prompt
    assert prompt.endswith("Judge bullet points 1 to 3.")
