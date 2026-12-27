"""Asking versus acting: "Shall I add it?" after the user asked for food.

Adding to the cart orders nothing; the user still has to say yes to the order shown. So when a request was for
food, a fitting dish was found and the reply only asks permission to add it, the model is told once to add it.
Detection is narrow on purpose: any doubt and the question stands.
"""

import re

# One dish, asked about by pronoun or by name. A choice between dishes is a real question.
_MAY_I_ADD = re.compile(
    r"\b(?:shall|should|can|may) i (?:go ahead and )?add (?:it|this|that)\b"
    r"|\b(?:would you like|do you want|want) (?:me )?to add (?:it|this|that)\b"
    r"|\b(?:shall|should) i (?:go ahead and )?add (?:the |a |an )?(?:(?!\b(?:or|and)\b)[\w'&() -]){2,40}?"
    r" to (?:your|the) cart\b"
    r"|\b(?:cart (?:mein|me) )?add kar (?:doon|dun|du|doo|dein|den)\b"
    r"|(?:कार्ट में )(?:डाल|जोड़) ?(?:दूँ|दूं|दें)", re.I)
# The user wants to hear about food, not to have it put in the cart.
_ONLY_ASKING = re.compile(
    r"[?？]|\b(?:suggest|recommend|options?|ideas?|which|what|show|list|help me|tell me|batao|bata do|sujhao)\b"
    r"|बताओ|बताइए|सुझा", re.I)
# The reply says that what it found differs from what was asked, so the user should decide.
_NOT_WHAT_WAS_ASKED = re.compile(
    r"\b(?:instead|closest|alternative|similar|however|unfortunately|but|only|although|though)\b"
    r"|\bcould(?: not|n['’]t) find\b|\bdid(?: not|n['’]t) find\b|\b(?:over|above|exceeds?) (?:your|the)\b"
    r"|\bthere(?: is| are|['’]s) no\b|\b(?:do|does)(?: not|n['’]t) (?:have|serve|offer)\b|\bnot available\b"
    r"|\b(?:more|longer) than\b|\b(?:lekin|magar|nahi|nahin)\b|लेकिन|नहीं", re.I)


def only_needs_adding(message: str, reply: str) -> bool:
    return bool(_MAY_I_ADD.search(reply)) and not _ONLY_ASKING.search(message) and not _NOT_WHAT_WAS_ASKED.search(reply)
