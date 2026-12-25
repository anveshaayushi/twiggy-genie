"""What a reply to "Reply yes ..." means. Whole messages only: "yes but make it two" is an edit, not a yes."""

import re

YES = {"yes", "y", "ya", "yess", "yeah", "yep", "yup", "ok yes", "yes ok", "confirm", "confirmed",
       "yes confirm", "do it", "yes do it", "place it", "yes place it", "ok place it", "place the order",
       "yes place the order", "order it", "yes order it", "go ahead", "yes go ahead", "ok go ahead",
       "sure go ahead", "place karo", "haan place karo", "haan", "ha", "haan kar do", "kar do", "हाँ", "हां"}
# Could be a yes, could be "I see". Money is at stake, so the app asks again instead of guessing.
UNSURE = {"ok", "okay", "k", "sure", "fine", "alright", "cool", "hmm", "theek hai", "thik hai", "theek", "accha", "👍"}
# Politeness around an answer does not change it: "yes thanks", "haan bhai", "no thank you".
_POLITE = {"please", "pls", "plz", "thanks", "thank", "you", "ji", "bhai"}
NO = {"no", "n", "nope", "nah", "cancel", "dont", "don't", "stop", "nahi", "nahin", "नहीं"}
YES_CANCEL = YES | {"cancel", "cancel it", "yes cancel", "yes cancel it", "cancel the order", "cancel my order"}


def read(message: str, *, cancelling: bool = False) -> str | None:
    """"yes", "no", "unsure", or None when the message is about something else."""
    if "?" in message or "？" in message:
        return None  # "yes?" is a question
    said = " ".join(re.sub(r"[.!,।]+", " ", message.lower().replace("\u2019", "'")).split())
    if said in UNSURE:
        return "unsure"
    said = re.sub(r"[\U0001F3FB-\U0001F3FF\uFE0F]", "", said)  # skin tones
    if said in UNSURE:
        return "unsure"
    words = re.sub(r"[^\w\s'\u0900-\u097F]+", " ", said).split()  # emoji after a word change nothing
    words = [w for w in words if w not in _POLITE]
    said = words[0] if words and len(set(words)) == 1 else " ".join(words)  # "yes yes yes"
    if said in (YES_CANCEL if cancelling else YES):
        return "yes"
    if said in NO:
        return "no"
    return "unsure" if said in UNSURE else None
