"""Language detection for ingested documents and student questions."""

import re
from functools import lru_cache

from lingua import Language, LanguageDetectorBuilder


@lru_cache(maxsize=1)
def get_language_detector():
    """Create the language detector once and reuse it."""
    return LanguageDetectorBuilder.from_languages(
        Language.ENGLISH,
        Language.FRENCH,
    ).build()


def detect_language(text: str) -> str:
    """Detect whether the text is English or French."""
    detector = get_language_detector()
    language = detector.detect_language_of(text)
    if language == Language.ENGLISH:
        return "en"
    if language == Language.FRENCH:
        return "fr"
    raise ValueError("Unable to detect the document language as English or French.")


def answer_language(question: str) -> str:
    """Prefer an explicit output language over the language of the original message."""
    request = re.search(r"\b(?:in|en)\s+(english|anglais|french|fran[çc]ais)\b", question, re.I)
    if request:
        return "English" if request[1].lower() in {"english", "anglais"} else "French"
    try:
        return {"fr": "French", "en": "English"}[detect_language(question)]
    except ValueError:
        # A formula or code fragment alone may contain no identifiable prose.
        return "the language of the student question"
