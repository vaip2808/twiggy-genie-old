"""Did the user clearly say yes? Decided by code, not by the model.

Strict on purpose: every word must belong to a plain yes. "yes but no onions" or
"ok, what about dessert?" don't count, so Genie has to ask again.
"""

import re

_YES = {
    *("yes", "yeah", "yep", "yup", "y", "ok", "okay", "sure", "confirm", "confirmed"),
    *("proceed", "absolutely", "definitely", "order", "place", "ahead"),
    *("haan", "haa", "han", "bilkul", "theek", "thik", "chalega"),  # Hinglish
    *("हाँ", "हां", "जी", "ठीक"),
}
_FILLER = {
    *("please", "it", "the", "this", "that", "my", "go", "do", "now", "again", "is"),
    *("thanks", "thank", "you", "looks", "good", "great", "perfect", "fine", "i"),
    *("correct", "right", "and", "s", "am", "genie"),
    *("ji", "hai", "kar", "karo", "kardo", "kardo", "de", "sahi"),
    *("है", "कर", "दो", "करो"),
}


def is_clear_yes(message: str) -> bool:
    if "?" in message:
        return False
    if message.strip() in {"👍", "✅"}:
        return True
    # \w misses the vowel signs used in Hindi, so split on what isn't a word instead.
    words = re.split(r"[\s.,!;:'’\"()\-👍✅🙏]+", message.lower())
    words = [w for w in words if w]
    return any(w in _YES for w in words) and all(w in _YES | _FILLER for w in words)
