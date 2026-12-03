from knowledge import MAX_CARDS, MAX_SECTION_CHARS, find_cards, render_cards

PEOPLE_PATHS = (
    "/etc/secrets/people.json",
    "people.json",
)


def find_people(text, limit=MAX_CARDS, include_private=True):
    """Возвращает до `limit` карточек людей, упомянутых в тексте."""
    return find_cards(text, PEOPLE_PATHS, "people", limit=limit, include_private=include_private)


def render_people_section(people, max_chars=MAX_SECTION_CHARS):
    return render_cards(people, "СПРАВКА О ЛЮДЯХ", max_chars)


def build_people_section(text, include_private=True):
    """Готовый блок для system prompt или пустая строка, если никто не упомянут."""
    people = find_people(text, include_private=include_private)
    return render_people_section(people)
