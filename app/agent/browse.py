"""A question about what there is ("what can I get under 200?") is not an order.

Genie answers it from a search and leaves the cart alone. Detection is deliberately narrow: a message that
also tells Genie to order, add or bring something is treated as an order.
"""

import re

_ASKING = re.compile(
    r"\bwhat(?:'s| is| are| all)?\b[^.!]{0,60}?\b(?:can|could|do) (?:i|you|they) (?:get|order|eat|have|serve)\b"
    r"|\bwhat(?:'s| is| are)\b[^.!]{0,60}?\b(?:there|available|on (?:the|their) menu|(?:places?|restaurants?))\b"
    r"|\bwhat\b[^.!]{0,30}?\b(?:is|are) there\b"
    r"|\bwhich (?:restaurants?|places?|dishes|options)\b"
    r"|\bshow me (?:the |some |all )?(?:options|menu|restaurants|places|dishes|what)\b"
    r"|^\s*(?:do (?:you|they) have|is there|are there)\b"
    r"|\bkya(?: kya)? (?:milega|milta|milenge|mil sakta|available|options)\b"
    r"|\bkaun ?s[aei] (?:restaurant|dish|option)"
    # Asking for an idea: "suggest a chinese dish", "what do you recommend?"
    r"|^\s*(?:(?:hey|hi|genie|please|pls|can you|could you|would you)[, ]+)*(?:suggest|recommend)\b"
    r"|\bwhat (?:do|would|can) you (?:suggest|recommend)\b|\bsuggest (?:karo|kro|kar do|kijiye)\b", re.I)

_TELLING = re.compile(
    r"\b(?:add|send|bring|book|buy) (?:me\b|us\b|a\b|an\b|one\b|two\b|some\b|the\b|it\b|that\b|this\b|\d)"
    r"|(?:^|[.!?,]\s*|\b(?:then|and|please|pls) )order\b"
    r"|\border (?:me\b|us\b|it\b|one\b|two\b|that\b|this\b|\d)"
    r"|\b(?:get|give) (?:me|us) (?:a |an |one |two |\d)"
    r"|\b(?:get|send|order) (?:one|it|that|this|something|anything)\b"
    r"|\bi(?:'ll| will)? (?:have|take)\b|\bi(?:'d| would)? (?:like|want)\b|\bi want\b"
    r"|\b(?:mangwa|mangao|mangwao|bhej|bhejo|laga)\b|\border kar", re.I)


def is_browsing(message: str) -> bool:
    text = " ".join(message.replace("\u2019", "'").split())
    return bool(_ASKING.search(text)) and not _TELLING.search(text)
