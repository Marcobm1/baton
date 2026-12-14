"""LE-18 test helper: where an option written n-th in the YAML is drawn on the page.

The page sends the place he saw an option at, not its YAML index. Tests keep talking
in YAML indices (``answer: 2`` is the right one) and turn them into places here, with
the app's own ``OptionOrder``, the way a person picks by the text they read."""

from __future__ import annotations

from pathlib import Path

from baton.learn_order import OptionOrder
from baton.learning import Question, load_course


def question_in(course_root, question_id: str) -> tuple[str, str, Question]:
    """``(subject, topic, question)`` for a check or quiz question of the course in ``course_root``."""
    for topic in load_course(course_root).topics():
        for question in [q for part in topic.parts if hasattr(part, "checks") for q in part.checks] + topic.quiz:
            if question.id == question_id:
                return topic.subject, topic.id, question
    raise KeyError(question_id)


def find_question(client, question_id: str) -> tuple[str, str, Question]:
    """``question_in`` for the client's course."""
    return question_in(client.app.state.ctx.settings.learning_dir, question_id)


def place_in(data_dir: Path, course_root, question_id: str, yaml_index: int) -> int:
    """Where the option written ``yaml_index``-th is drawn, for the install in ``data_dir``
    (a browser test: the same database, so the same salt as the app it drives)."""
    subject, topic, question = question_in(course_root, question_id)
    return OptionOrder(data_dir).order(subject, topic, question).index(yaml_index) + 1


def places(client, question_id: str, chosen):
    """``chosen`` (YAML indices: an int, a digit string or a list of them) as the places the
    page draws them at, in the same shape. Anything that is not an option of the question
    (``9``, ``"a"``, ``None``) is passed on untouched, so tests of bad input still send it."""
    try:
        subject, topic, question = find_question(client, question_id)
    except KeyError:
        return chosen
    order = client.app.state.ctx.learn_order.order(subject, topic, question)

    def one(value):
        try:
            number = int(str(value))
        except ValueError:
            return value
        if isinstance(value, bool) or not 1 <= number <= len(order):
            return value
        place = order.index(number) + 1
        return str(place) if isinstance(value, str) else place

    if isinstance(chosen, (list, tuple)):
        return [one(v) for v in chosen]
    return chosen if chosen is None else one(chosen)


def option_text(client, question_id: str, yaml_index: int) -> str:
    """The text of the option written ``yaml_index``-th (for picking it by text in a browser)."""
    return find_question(client, question_id)[2].options[yaml_index - 1]
