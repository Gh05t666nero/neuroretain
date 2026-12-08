"""Bank soal latihan demo: soal pilihan ganda satu jawaban dari berkas soal mentah.

Teks soal hanya hidup di memori server dan dikirim ke peramban di mesin yang sama; modul ini
tidak menulisnya ke berkas atau log.
"""

import csv
import html
from html.parser import HTMLParser
from pathlib import Path

MULTIPLE_CHOICE = "Multiple Choice (select 1)"
OPTION_SEPARATOR = " || "
# Soal bergambar, bertabel, berumus, atau bertautan dilewati: tidak bisa tampil utuh tanpa
# memuat sumber luar atau mesin rumus.
RICH = ("<img", "<table", "<math", "$$", "\\(", "http://", "https://")
ALLOWED_TAGS = frozenset(
    ("p", "br", "b", "strong", "i", "em", "u", "sup", "sub", "ul", "ol", "li", "span", "div")
)


class _Cleaner(HTMLParser):
    """Rebuild HTML from allowed tags only, without attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.hidden = 0  # kedalaman di dalam <script>/<style>

    def handle_starttag(self, tag, attrs) -> None:
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in ALLOWED_TAGS and not self.hidden:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag) -> None:
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in ALLOWED_TAGS and tag != "br" and not self.hidden:
            self.out.append(f"</{tag}>")

    def handle_data(self, data) -> None:
        if not self.hidden:
            self.out.append(html.escape(data))


def clean_html(text: str) -> str:
    """Return ``text`` with every tag outside the allow-list and every attribute removed."""
    cleaner = _Cleaner()
    cleaner.feed(text)
    cleaner.close()
    return "".join(cleaner.out).strip()


def load_practice(path: str | Path, known: dict[int, list[int]]) -> dict[int, dict]:
    """Read the practice items that can be shown and graded reliably.

    Args:
        path: the raw problems CSV.
        known: problem id -> skill ids, for the items the model knows.

    Returns:
        problem id -> ``problem_id``, ``skill_ids``, ``body_html``, ``options`` and ``answer``
        (index of the correct option). A row is kept only when it is a first-part
        single-answer multiple choice item, is plain, and its key matches exactly one option.
    """
    items: dict[int, dict] = {}
    with open(path, encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            problem_id = int(row["problem_id"])
            body, raw_options = row["Problem Body"], row["Multiple Choice Options"]
            if (
                row["Problem Type"] != MULTIPLE_CHOICE
                or row["Problem Part"] != "1"
                or problem_id not in known
                or problem_id in items
                or any(mark in body or mark in raw_options for mark in RICH)
            ):
                continue
            options = [clean_html(option) for option in raw_options.split(OPTION_SEPARATOR)]
            key = clean_html(row["Multiple Choice Answers"])
            if len(options) < 2 or "" in options or options.count(key) != 1:
                continue
            items[problem_id] = {
                "problem_id": problem_id,
                "skill_ids": known[problem_id],
                "body_html": clean_html(body),
                "options": options,
                "answer": options.index(key),
            }
    return items
