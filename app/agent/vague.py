"""Requests that name nothing to choose by ("something nice", "kuch accha"): Genie suggests and asks, never adds.

A message is vague when it asks for food and every other word in it is filler. Any word outside these two lists
(a dish, a cuisine, a taste, a meal, a number) means there is something to go on, and the model reads it.
"""

import re

from app import rules

_ASKS = set("""something anything whatever food order hungry eat recommend suggest recommendation surprise suggestion
    kuch khana khaana mangwa mangwao mangao khilao bhook bhookh कुछ खाना भूख""".split())
_FILLER = set("""a an the me i im am want wanna get some please pls plz for to now just can you u could would will like
    nice good great tasty yummy delicious best with is there whats what any of or and but do de dedo dena bhej bhejo lao
    laga lagi lag rahi karo kar mujhe mere liye hai hain thoda sa si bhi yaar bro bhai accha acha achha badhiya badiya
    mast sahi chahiye chaiye hey hi hello genie feeling so really very today tonight my we us
    अच्छा चाहिए मंगवा दो मुझे लगी है""".split())


def is_vague(message: str) -> bool:
    if re.search(r"\d", message):
        return False
    # An allergy said alongside is a limit, not a choice: "order something, dairy puts me in hospital".
    clauses = [c for c in re.split(r"[.,;!?\n।]+", message) if c.strip() and not rules.stated_allergies(c)]
    words = re.findall(r"[a-z\u0900-\u097F]+", " ".join(clauses).lower().replace("'", "").replace("\u2019", ""))
    return any(word in _ASKS for word in words) and all(word in _ASKS or word in _FILLER for word in words)
