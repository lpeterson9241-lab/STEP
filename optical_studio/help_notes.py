"""Lightweight, Qt-independent loading and searching of bundled operating notes."""
from dataclasses import dataclass
from pathlib import Path
import re

NOTES_PATH = Path(__file__).with_name('OPERATING_NOTES.md')

@dataclass(frozen=True)
class Topic:
    title: str
    markdown: str


def load_topics(path=NOTES_PATH):
    """Split on level-two headings outside fenced code blocks."""
    result = []
    title = None
    lines = []
    fenced = False
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if line.lstrip().startswith('```'):
            fenced = not fenced
        match = re.fullmatch(r'##\s+(.+)', line) if not fenced else None
        if match:
            if title is not None:
                result.append(Topic(title, '\n'.join(lines).strip()))
            title, lines = match.group(1), [line]
        elif title is not None:
            lines.append(line)
    if title is not None:
        result.append(Topic(title, '\n'.join(lines).strip()))
    return result


def search_topics(topics, query=''):
    """Case-insensitive AND search across topic titles and text."""
    words = query.casefold().split()
    return [topic for topic in topics if all(w in (topic.title+'\n'+topic.markdown).casefold() for w in words)]
