"""Pure business rules: no database, no framework. Everything safety-related is decided here."""

import math
import re
from datetime import UTC, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
CITY_ALIASES = {
    "bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi",
    "madras": "Chennai", "poona": "Pune",
}

KNOWN_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}

# Read in this order, and matched words are removed, so "peanut butter" is not also read as dairy.
# When unsure, block more.
_ALLERGEN_WORDS = [
    (r"\bpeanut ?butters?\b|\bground ?nuts?\b|\bpea ?nut\w*|\bm(?:oo|u)(?:ng?|m) ?(?:ph|f)all?[iy]\b"
     r"|\bsing ?dana\b|मू[ंँ]गफली|पीनट", ["peanut"]),
    (r"\btree ?nuts?\b|\bcashew\w*(?: ?nuts?\b)?|\bkaa?ju\b|\balmond\w*|\bbaa?daa?m\b|\bakh?roo?t\b|\bwal ?nut\w*"
     r"|\bpista\w*|\bhazel ?nut\w*|\bpecans?\b|\bmacadamias?\b|\bpine ?nuts?\b|काजू|बादाम|अखरोट|पिस्ता", ["tree_nut"]),
    (r"\bshell ?fish\w*|\bprawns?\b|\bshrimps?\b|\bcrabs?\b|\blobsters?\b|\bcrustaceans?\b"
     r"|\bjh(?:i|ee)n?ga\b|\bkekda\b|झींगा|केकड़ा", ["shellfish"]),
    (r"\bsea ?foods?\b", ["shellfish", "fish"]),
    (r"\bdairy\w*|\blactose\w*|\bbutter ?milk\b|\bmilk\w*|\bdoo?dh\b|\bdudh\b|\bpan(?:ee|i)r\b|\bcheese\b|\bbutter\b"
     r"|\bghee\b|\bghi\b|\bcurds?\b|\bmakk?h?an\b|\bchh?aa?s\b|\blassi\b|\braita\b"
     r"|\byogh?urt\b|\bdahi\b|\bcream\b|\bcasein\b|\bwhey\b|\bmalai\b|\bkho[iy]?a\b|\bmawa\b"
     r"|दूध|पनीर|घी|दही|मक्खन|खोया|मलाई|छाछ|डेयरी|लैक्टोज", ["dairy"]),
    (r"\bgluten\w*|\bwheat\w*|\bmaida\b|\bbarley\b|\brye\b|\ba(?:tt|at|att)a\b|\bge(?:h|nh)(?:u|oo)n?\b|\bsuji\b|\bsooji\b|\bsemolina\b"
     r"|\bra[vw]a\b|\bco?eliacs?\b|गेहू[ंँ]?|मैदा|आटा|सूजी|ग्लूटेन", ["gluten"]),
    (r"\beggs?\b|\band(?:a|e|aa)\b|अंडा|अंडे", ["egg"]),
    (r"\bsoy ?a? ?beans?\b|\bsoya?\b|\btofu\b|सोया", ["soy"]),
    (r"\bnuts?\b|नट्स", ["peanut", "tree_nut"]),
    # Not tracked by the menu data. Translated so the dish-name check can still find them.
    (r"\bmach?hh?li\b|मछली", ["fish"]),
    (r"\btil\b|तिल", ["sesame"]),
]
# Words that carry no food meaning in "I am allergic to ...". Whatever else is left is kept as an allergen.
_FILLER = set("""a alergic alergy allergen allergens allergic allergies allergy am an and any anything are at
    avoid bad be can cannot cant contain containing contains disease do dont eat eating food foods for free from
    get had has have i in intolerance intolerant is it items kind kindly me mild my na nil no none not nothing
    of oil on or please products protein reaction sauce seed seeds sensitive sensitivity severe severely
    strictly the to too type very with without based aur bagair bhi bina hai hain ho hoon hu hun ka ke ki ko koi
    kuch mat mera meri mujhe nahi nahin na se wala और का की के को मुझे से है हूं हूँ नहीं बिना एलर्जी""".split())


# Higher number = stricter. A request can move a user up this ladder, never down.
DIET_RANK = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}
DIET_ALIASES = {"non-veg": "nonveg", "non veg": "nonveg", "vegetarian": "veg", "non-vegetarian": "nonveg"}


def utcnow() -> datetime:
    return datetime.now(UTC)


def normalize_city(value: str) -> str | None:
    key = value.strip().lower()
    return CITY_ALIASES.get(key) or next((c for c in CITIES if c.lower() == key), None)


def normalize_diet(value: str) -> str:
    key = value.strip().lower()
    return DIET_ALIASES.get(key, key)


def normalize_allergens(values: list[str] | None) -> list[str]:
    """Turn free text ("cashew nuts", "gluten-free", "allergic to shell fish") into allergen labels.

    Words we do not recognise are kept: they are checked against dish names, and because the menu data
    does not track them, an order then needs a second yes.
    """
    found: set[str] = set()
    for raw in values or []:
        text = " ".join(re.sub(r"[^\w\s\u0900-\u097F]+|_", " ", raw.lower()).split())
        for pattern, labels in _ALLERGEN_WORDS:
            text, hits = re.subn(pattern, " ", text)
            if hits:
                found.update(labels)
        for said in text.split():
            word = said[:-1] if len(said) > 3 and said.endswith("s") else said
            if len(word) > 2 and not {said, word} & _FILLER and not word.isdigit():
                found.add(word)
    return sorted(found)


_ALLERGY = r"(?:al{1,2}[ea]rg(?:y|ic|ies)|intoler[ae]n(?:t|ce)|sensitivit(?:y|ies)|एलर्जी)"
_AFTER_ALLERGY = re.compile(rf"{_ALLERGY}(?:\s+(?:to|from|of|is|are)\s+|\s*:\s*)", re.I)
_BEFORE_ALLERGY = re.compile(rf"[\s-]+(?:(?:se|से)\s+)?(?:(?:bahut|bohot|severe|बहुत)\s+)?{_ALLERGY}", re.I)
_FREE = re.compile(r"[\s-]+free\b", re.I)
_WITHOUT = re.compile(r"\b(?:no|zero|without|avoid|bina|(?:can't|cant|cannot) (?:eat|have))\s+", re.I)
_JOIN = re.compile(r"\s*(?:,|/|&|\band\b|\bor\b|\baur\b|\bya\b|और)\s*", re.I)
# Negation right before: "not allergic", "I don't have a ...". "not too spicy and ..." does not count.
_NEGATED = re.compile(
    r"\b(?:not|never|no longer|no|don'?t|do not|doesn'?t|haven'?t|isn'?t|aren'?t|used to)\s+"
    r"(?:(?:have|had|be|been|got|any|a|an|the|really|very|actually|think|i'm|am|at all)\s+)*$", re.I)
# Hinglish negates afterwards: "doodh se allergy nahi hai".
_NEGATED_AFTER = re.compile(r"^\s*(?:nahi|nahin|nhi|nai|नहीं)(?:\s+(?:hai|h|है))?\s*(?:,|$)", re.I)
# A question or a wish for this meal, not a standing allergy: "is paneer free?", "no milk today".
_PASSING = re.compile(r"^\s*(?:is|are|there|kya|क्या)\b|\b(?:today|tonight|right now|this time|aaj|abhi|filter)\b", re.I)
_REQUEST = re.compile(r"\s*(?:can|could|would|will) (?:you|u|i|we)\b", re.I)
_NO_PROBLEM = re.compile(r"(?:\w+\s+)?(?:problem|issue|restriction)", re.I)  # "I have no dairy problem"
# "no paneer" is a wish about today's dish, not an allergy to all dairy.
_INGREDIENT = re.compile(r"paneer|cheese|butter|ghee|cream|curd|dahi|malai|atta|maida|rava", re.I)
# The menu data has no label for these, but someone who says "allergic" still means it.
_NAMED_UNTRACKED = frozenset({"fish", "sesame", "mustard", "mushroom", "coconut", "onion", "garlic"})

# A complaint about a food counts like the word "allergy": "milk makes me sick", "I can't digest lactose".
_BODY = r"(?:stomach|tummy|gut|skin|face|throat|lips?|tongue|eyes?)"
_ILL = (r"(?:sick|ill|unwell|nauseous|bloated|itchy|gassy|hives|cramps|(?:an? )?rash(?:es)?|(?:an )?upset stomach"
        r"|(?:a )?stomach ?ache|loose motions?|diarrh\w+|vomit\w*|throw up|break out|swell(?: up)?)")
_REACTS_TO = re.compile(  # the food comes after
    r"\b(?:can'?t|cannot|can not|unable to|not able to)\s+(?:handle|digest|tolerate|stomach|drink|consume|take)\s+"
    r"|\b(?:react(?:s|ed|ion)?(?:\s+(?:very|really))?(?:\s+(?:badly|strongly))?|sensitive|sensitivity)\s+(?:to|towards)\s+"
    rf"|\b(?:{_ILL}|swells|itches)\s+(?:if|when|after|from)\s+(?:i\s+(?:eat|have|drink|take)\s+)?"
    r"|\b(?:stay|keep)\s+(?:me\s+)?away\s+from\s+"
    r"|\b(?:i'?m|i am)\s+(?:completely\s+|totally\s+|now\s+)?off\s+"
    r"|\b(?:epi[ -]?pen|anaphyla(?:xis|ctic))\s+(?:for|from|to)\s+"
    r"|\b(?:hospitali[sz]ed|(?:severe|bad|serious)\s+reaction)\s+(?:from|after|by|to)\s+"
    r"|\bi(?:'ll| will| could| can| would)?\s+(?:die|end up in (?:the )?hospital)\s+if\s+"
    r"(?:i\s+(?:eat|have)\s+|there(?:'s| is)\s+(?:any\s+)?)",
    re.I)
_UPSETS_ME = re.compile(  # the food comes first
    rf"\s+(?:really\s+|always\s+)?(?:makes?|gives?|made|gave)\s+(?:me\s+(?:really\s+|very\s+|so\s+|quite\s+)?{_ILL}"
    rf"|my\s+{_BODY}\s+(?:swell|itch|burn|hurt|break out)\w*)"
    rf"|\s+(?:really\s+|always\s+)?(?:upsets?|hurts?|irritates?|bothers?)\s+(?:me\b|my\s+{_BODY})"
    r"|\s+(?:doesn'?t|does not|don'?t|do not)\s+(?:suit|agree with)\s+(?:me\b|my\b)"
    r"|\s+(?:is|are)\s+(?:a\s+)?(?:big\s+)?(?:problem|issue|no[- ]go)\s+for\s+me\b"
    r"|\s+(?:se\s+)?(?:problem|dikkat|reaction)\s+(?:hai|hota|hoti)\b"
    r"|\s+(?:mujhe\s+)?(?:hazam|pachta|pachti|digest|suit)\s+(?:bilkul\s+)?(?:nahi|nahin|nhi)\b"
    r"|\s+(?:nahi|nahin|nhi)\s+(?:pachta|pachti|hazam|suit|kha\s+sak\w+|pee?\s+sak\w+)"
    r"|\s+(?:can|could|will|would|might)\s+(?:literally\s+|actually\s+)?(?:kill|hospitali[sz]e)\s+me\b"
    r"|\s+(?:(?:can|could|will|would|might)\s+)?(?:literally\s+|actually\s+)?"
    r"(?:puts?|lands?|sends?)\s+me\s+(?:in|into|to)\s+"
    r"(?:the\s+|a\s+)?(?:hospital|er\b|e\.r\.|emergency(?:\s+room)?|icu\b)"
    r"|\s+(?:is|are)\s+(?:really\s+|very\s+|extremely\s+|seriously\s+)?"
    r"(?:dangerous|deadly|fatal|unsafe|life[- ]threatening)"
    r"\s+(?:for|to)\s+me\b"
    r"|\s+(?:triggers?|gives?\s+me)\s+(?:an?\s+|my\s+)?(?:anaphyla\w+|(?:severe\s+|bad\s+)?(?:allergic\s+)?reaction)\b"
    r"|\s+(?:makes?|made)\s+my\s+throat\s+(?:close|clos|tighten)\w*"
    r"|\s+(?:khaa?ne\s+|peene\s+)?se\s+(?:meri\s+)?(?:tabiyat|halat|haalat)\s+(?:kharab|bigad)\w*"
    r"|\s+(?:khaa?ne\s+|peene\s+)?se\s+(?:mujhe\s+)?hospital\b"
    r"|\s+(?:is|are)\s+(?:completely\s+|totally\s+)?off[- ]limits\b"
    r"|\s+(?:peene\s+|khane\s+)?se\s+(?:mujhe\s+)?(?:gas|ulti|khujli|rash(?:es)?|pet\s+kharab|pet\s+me(?:in)?\s+dard)\b"
    r"|\s+(?:हज़म|हजम|पचता|पचती)\s+नहीं|\s+नहीं\s+(?:पचता|पचती|खा\s+सक\w+)", re.I)
# A standing choice. Like "no ...", these leave a single ingredient ("skip the cheese") as a wish about one dish.
_DOES_WITHOUT = re.compile(
    r"\bi\s+(?:do not|don'?t|never)\s+(?:do|eat|consume|drink)\s+|\bnothing\s+(?:with|containing|that has)\s+"
    r"|\b(?:leave out|skip|exclude)\s+(?:the\s+|all\s+|any\s+|anything\s+(?:with|containing)\s+)?", re.I)
_DO_NOT_ADD = re.compile(r"\s+(?:mat|nahi|nahin)\s+(?:daalna|dalna|daalo|dalo|daaliye|daliye)\b"
                         r"|\s+(?:nahi|nahin|nhi)\s+(?:khaa?t[ai]|peet[ai])\b", re.I)
_ASKS = re.compile(r"\s*(?:is|are|does|do|did|will|would|can i|could i|what|which|kya)\b.*\?\s*$", re.I | re.S)
_COELIAC = re.compile(r"\bco?eliac\b", re.I)
_VEGAN = re.compile(
    r"\b(?:i am|i'm|im|we are|we're|main|mai|mein|hum)\s+(?:a\s+|also\s+|strictly\s+|strict\s+|pure\s+)?vegan\b"
    r"|\bvegan\s+(?:only|food|meals?|lunch|dinner|breakfast|khana|options?|please|pls)\b"
    r"|\b(?:something|anything|only)\s+vegan\b", re.I)
# "no peanut chikki" or "no egg fried rice" turns down a dish; it does not report an allergy.
_A_DISH = re.compile(
    r"(?:(?!(?:and|or|aur|ya|in|on|with|ke|ka|ki|wala|wali|se)\b)\w+[ -]){1,2}?"
    r"(?:chikki|biryani|rice|rolls?|curry|masala|noodles|salad|tikka"
    r"|thali|custard|paratha|toast|shake|dosa|manchurian|bhaji|puri|chaat|fry)\b", re.I)


def _known(words: list[str], extra: frozenset = frozenset()) -> list[str]:
    """Labels, if every word is an allergen or filler. ["nut"] counts; ["paneer", "biryani"] does not."""
    found = normalize_allergens([" ".join(words)])
    return found if found and set(unlisted(found)) <= extra else []


def _allergen_list(text: str, *, backwards: bool = False, extra: frozenset = frozenset()) -> set[str]:
    """Read "peanuts, soy and egg" from the start of the text (or its end), stopping at the first other thing."""
    found: set[str] = set()
    items = _JOIN.split(text)
    for item in reversed(items) if backwards else items:
        words = item.split()
        sizes = range(min(3, len(words)), 0, -1)
        labels = next((k for n in sizes if (k := _known(words[-n:] if backwards else words[:n], extra))), [])
        if not labels:
            break
        found.update(labels)
        if len(words) > 3:
            break
    return found


def _negated_before(text: str) -> bool:
    """Is the allergen list at the end of the text negated? "I don't have a dairy" -> yes."""
    words = text.split()
    while words and (words[-1].lower() in ("and", "or") or _known(words[-1:], _NAMED_UNTRACKED)):
        words.pop()
    return bool(_NEGATED.search(" ".join(words) + " "))


def stated_allergies(message: str) -> list[str]:
    """Allergies written plainly in a message. A backstop for when the model drops them, like stated_limits.

    A saved allergy cannot be removed, so this only fires on clear wording. The model reads the rest.
    """
    found: set[str] = set()
    for clause in re.split(r"(?<=\?)|[.;!\n।]+|\bbut\b", message.replace("\u2019", "'")):
        for match in _AFTER_ALLERGY.finditer(clause):
            rest = clause[match.end():]
            if not _NEGATED.search(clause[:match.start()]) and not re.match(r"\s*(?:not|nahi)\b", rest, re.I):
                found |= _allergen_list(rest, extra=_NAMED_UNTRACKED)
        for match in _BEFORE_ALLERGY.finditer(clause):
            before = clause[:match.start()]
            if not _negated_before(before) and not _NEGATED_AFTER.match(clause[match.end():]):
                found |= _allergen_list(before, backwards=True, extra=_NAMED_UNTRACKED)
        if not _ASKS.match(clause):  # "does milk make you sick?" is not a report
            for match in _REACTS_TO.finditer(clause):
                if not _NEGATED.search(clause[:match.start()]):
                    found |= _allergen_list(clause[match.end():], extra=_NAMED_UNTRACKED)
            for match in _UPSETS_ME.finditer(clause):
                before = clause[:match.start()]
                if not _negated_before(before) and not _NEGATED_AFTER.match(clause[match.end():]):
                    found |= _allergen_list(before, backwards=True, extra=_NAMED_UNTRACKED)
            if (match := _COELIAC.search(clause)) and not _NEGATED.search(clause[:match.start()]):
                found.add("gluten")
        # A question asks about food; "can you ...?" asks for it, so that one still counts.
        if _PASSING.search(clause) or (clause.endswith("?") and not _REQUEST.match(clause)):
            continue
        for match in _FREE.finditer(clause):
            before = clause[:match.start()]
            last = before.split()[-1:]
            if last and _known(last) and not _INGREDIENT.match(last[0]) and not _negated_before(before):
                found |= _allergen_list(before, backwards=True)
        for match in (*_WITHOUT.finditer(clause), *_DOES_WITHOUT.finditer(clause)):
            rest = clause[match.end():]
            first = " ".join(rest.split()[:2])
            if not (re.search(_ALLERGY, first, re.I) or _INGREDIENT.match(first) or _NO_PROBLEM.match(rest)
                    or _A_DISH.match(rest) or _NEGATED.search(clause[:match.start()])):
                found |= _allergen_list(rest)
        for match in _DO_NOT_ADD.finditer(clause):
            before = clause[:match.start()]
            last = before.split()[-1:]
            if last and not _INGREDIENT.match(last[0]):
                found |= _allergen_list(before, backwards=True)
        if (match := _VEGAN.search(clause)) and not _NEGATED.search(clause[:match.start()]):
            found |= {"dairy", "egg"}  # the menu has no vegan label, so both are left out
    return sorted(found)


_MENTIONS = {
    "dairy": r"\b(?:dairy|lactose|milk|doodh|dudh)\b|दूध",
    "peanut": r"\b(?:pea ?nuts?|ground ?nuts?|moong ?fali|nuts?)\b|मू[ंँ]गफली",
    "tree_nut": r"\b(?:tree ?nuts?|cashews?|almonds?|walnuts?|pistachios?|kaju|badam|nuts?)\b|काजू|बादाम",
    "gluten": r"\b(?:gluten|wheat|gehu)\b|गेहू[ंँ]",
    "egg": r"\b(?:eggs?|anda|ande)\b|अंडा|अंडे",
    "soy": r"\bsoya?\b|सोया",
    "shellfish": r"\b(?:shell ?fish|prawns?|shrimps?|crabs?)\b|झींगा",
}
_ASKED_FOR = re.compile(r"\b(?:with|extra|add|love|like|want|more)\s+(?:some\s+|a\s+|the\s+)?$", re.I)


def mentioned_allergens(text: str) -> set[str]:
    """Allergens named in a message, leaving out ones the user is plainly asking to eat ("extra egg")."""
    return {label for label, pattern in _MENTIONS.items()
            if any(not _ASKED_FOR.search(text[:m.start()]) for m in re.finditer(pattern, text, re.I))}


def unlisted(allergens: list[str]) -> list[str]:
    """Allergens the menu data has no label for, so we cannot promise a dish is free of them."""
    return [a for a in allergens if a not in KNOWN_ALLERGENS]


def stricter_diet(*diets: str | None) -> str:
    return max((d for d in diets if d), key=DIET_RANK.__getitem__)


def violation(dish, diet: str, allergens: list[str]) -> str | None:
    """Why this dish must not be ordered, or None if it is safe."""
    hits = sorted(set(dish.allergens) & set(allergens))
    # The data has no label for e.g. "fish" or "sesame", so the dish name is the only evidence left.
    hits += [a for a in unlisted(allergens) if re.search(rf"\b{re.escape(a)}(?:e?s)?\b", dish.name, re.I)]
    if hits:
        return f"contains {', '.join(hits)}"
    if diet in ("veg", "jain") and dish.veg_type != "veg":
        return f"is not vegetarian ({dish.veg_type})"
    if diet == "jain" and not dish.jain_friendly:
        return "is not Jain-friendly"
    if diet == "eggetarian" and dish.veg_type == "nonveg":
        return "is non-vegetarian"
    return None


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine: straight-line distance on a sphere."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def eta_minutes(prep_minutes: int, km: float, kmph: float) -> int:
    return prep_minutes + math.ceil(km / kmph * 60)


def within_hours(open_hours: str, now: datetime) -> bool:
    """open_hours is "HH:MM-HH:MM" in IST and may wrap past midnight ("18:00-02:00")."""
    opens, closes = (time.fromisoformat(part) for part in open_hours.split("-"))
    current = now.astimezone(IST).time()
    if opens <= closes:
        return opens <= current < closes
    return current >= opens or current < closes


def next_opening(open_hours: list[str], now: datetime) -> str | None:
    """The next opening time, "HH:MM" in IST, among restaurants that are all closed right now."""
    local = now.astimezone(IST)
    minute = local.hour * 60 + local.minute
    starts = {time.fromisoformat(hours.split("-")[0]) for hours in open_hours}
    first = min(starts, key=lambda t: (t.hour * 60 + t.minute - minute) % 1440, default=None)
    return first.strftime("%H:%M") if first else None


_CUE = (r"\b(under|below|within|less than|not more than|no more than|at most|up ?to|max(?:imum)?(?: of)?"
        r"|budget(?: of| is)?)")
_CURRENCY = r"(?:₹|rs\.?|inr|rupees?)"
_NUMBER = r"(\d+(?:,\d{3})*)(?![\d,]*\d)"
_PER_ITEM = r"(?!\s*(?:/|each\b|per\b|a head\b|apiece\b))"  # "300 each" is not a limit on the total
_OTHER_UNIT = (r"(?!\s*(?:-|–|to\b)\s*\d)(?!\s*(?:%|(?:min|mins|mts|minutes?|h|hrs?|hours?|secs?|seconds?|days?|weeks?"
               r"|km|kms|m|meters?|metres?|g|gm|gms|grams?|kg|ml|cals?|kcal|calories|people|persons?|pax|ppl|pieces?"
               r"|pcs|plates?|servings?|items?|stars?|rating)\b))")
_MONEY_WITH_CURRENCY = [
    re.compile(rf"{_CUE}\s*{_CURRENCY}\s*{_NUMBER}{_PER_ITEM}", re.I),
    re.compile(rf"{_CUE}\s*{_NUMBER}\s*(?:₹|(?:rs|inr|rupees?|bucks)\b){_PER_ITEM}", re.I),
]
_MONEY_BARE = re.compile(rf"{_CUE}\s*{_NUMBER}{_PER_ITEM}{_OTHER_UNIT}", re.I)
# "I only have ₹300": the money in hand is the limit. It needs a currency word and must end the thought or go on
# to spending it, so "I have a ₹200 coupon" or "I have ₹50 off" is not read as a limit.
_AMOUNT = rf"(?:{_CURRENCY}\s*{_NUMBER}|{_NUMBER}\s*(?:₹|(?:rs|inr|rupees?|rupaye|bucks)\b))"
_SPENDING = r"(?=\s*(?:[.,;!]|$|only\b|to spend\b|for (?:lunch|dinner|breakfast|food|this|it)\b))"
_IN_HAND = re.compile(
    rf"\b(?:i|we)(?:['\u2019]ve)?\s+(?:only |just )?(?:have got |have |got )(?:only |just )?{_AMOUNT}{_SPENDING}"
    rf"|\bmere paas\s+(?:sirf |bas )?{_AMOUNT}(?=\s*(?:[.,;!]|$|hai\b|hain\b|he\b))", re.I)
_MONEY_HINGLISH = re.compile(rf"{_NUMBER}\s*(?:₹|rs|rupees|rupaye)?\s*(?:ke andar|se kam|tak)\b", re.I)
_MINUTES = re.compile(
    r"\b(?:in|within|under|less than)\s+(?:\d{1,3}\s*(?:-|–|to)\s*)?(\d{1,3})\s*(?:min|mins|mts|minutes)\b", re.I)
_HOUR = re.compile(r"\b(?:in|within|under|less than)\s+(half an|an|one|1)\s+hour\b", re.I)


_BROWSE = re.compile(r"\b(?:show|list|see|what|which|any|find|suggest)\b[^.!?]*"
                     r"\b(?:dishes|items|options|things|ones|restaurants|places)\s+(?:\w+\s+){0,2}$", re.I)
_NEW_CAP = re.compile(
    rf"\b(?:raise|increase|stretch|bump|extend|change)\s+(?:it|that|this|(?:the |my )?(?:\w+ )?(?:budget|limit|cap))?"
    rf"\s*(?:up )?(?:to\s+)?{_CURRENCY}?\s*{_NUMBER}{_OTHER_UNIT}"
    rf"|{_NUMBER}\s*(?:₹|(?:rs|inr|rupees?|bucks)\b)?\s*(?:is|also)\s+(?:fine|ok|okay|alright)\b", re.I)
_NO_PRICE_CAP = re.compile(
    r"\b(?:forget|ignore|drop|remove|no|without)\s+(?:the |my |any |a )?(?:price |money )?(?:budget|limit|cap)\b"
    r"|\b(?:price|cost|money|budget)\s+(?:doesn['\u2019]?t matter|is not an issue|is no issue|no bar)", re.I)
_NO_TIME_CAP = re.compile(r"\b(?:no (?:rush|hurry)|take your time|time (?:doesn['\u2019]?t matter|is not an issue)"
                          r"|(?:forget|ignore|drop|remove) the time(?: limit)?)\b", re.I)


def new_price_cap(message: str) -> int | None:
    """"raise it to 500", "500 is fine". Only meaningful when a cap is already set."""
    match = _NEW_CAP.search(spoken_numbers(message))
    value = int((match.group(1) or match.group(2)).replace(",", "")) if match else 0
    return value if 50 <= value <= 1_000_000 else None


_MINS = r"(\d{1,3})\s*(?:min|mins|mts|minutes)"
_FINE = r"\s+(?:(?:is|bhi)\s+)?(?:also\s+)?(?:fine|ok|okay|alright|chalega|works)\b"
_NEW_TIME_CAP = re.compile(
    rf"\b(?:make|raise|increase|stretch|bump|extend|change)\s+(?:it|that|the (?:time|delivery)(?: limit)?)\s+"
    rf"(?:to\s+)?{_MINS}\b|\b{_MINS}{_FINE}|\b(half an|an|one|1)\s+hour{_FINE}", re.I)


def new_time_cap(message: str) -> int | None:
    """"40 minutes is fine", "make it 40 minutes". Only meaningful when a time limit is already set."""
    match = None if "?" in message or "\uff1f" in message else _NEW_TIME_CAP.search(message)
    if not match:
        return None
    if hour := match.group(3):
        return 30 if hour.lower().startswith("half") else 60
    value = int(match.group(1) or match.group(2))
    return value if 10 <= value <= 240 else None


# A sweet limit on the 0-3 scale of app/taste.py. "Not too sweet" rules out only the very sweet dishes,
# "no sweets" also the clearly sweet ones, "no sugar" anything with some sweetness.
_NO_SUGAR = re.compile(
    r"\b(?:no|without|avoid(?:ing)?|zero)\s+(?:added\s+)?sugar\b(?!\s+(?:rush|spike|crash|limit))"
    r"|\bsugar[- ]?free\b", re.I)
_NO_SWEETS = re.compile(
    r"\b(?:no|without|avoid(?:ing)?|skip(?: the)?)\s+(?:sweets?|sweet (?:food|dish|dishes)|desserts?)\b"
    r"(?!\s+limit)|\b(?:nothing|not anything)\s+sweet\b|\bmeetha\s+(?:nahi|nahin|mat)\b|\bno\s+meetha\b", re.I)
_LESS_SWEET = re.compile(
    r"\bnot\s+(?:too|very|so|overly)\s+sweet\b|\bnot\s+too\s+much\s+(?:sugar|sweet)\b"
    r"|\b(?:less|low|lower|limit(?:ed)?)\s+(?:on\s+)?(?:the\s+)?(?:sugar|sweetness)\b"
    r"|\bsugar\s+(?:rush|spike|crash|limit)\b|\bsweet\s+limit\b|\b(?:mildly|lightly|slightly)\s+sweet\b"
    r"|\bkam\s+(?:meetha|mitha|sugar)\b|\b(?:zyada|jyada|bahut)\s+(?:meetha|mitha)\s+(?:nahi|nahin|mat)\b", re.I)
_SWEET_IS_FINE = re.compile(
    r"\b(?:sweets?|sugar|desserts?|meetha)\s+(?:is |are |bhi )?(?:also )?(?:fine|ok|okay|alright|allowed|chalega)\b"
    r"(?!\s*[?\uff1f])|\b(?:remove|drop|lift|forget|clear|cancel|ignore)\s+(?:the\s+|my\s+)?"
    r"(?:sweet|sugar)(?:ness)?\s+limit\b|\bno\s+(?:sweet|sugar)(?:ness)?\s+limit\b|\bany\s+sweetness\b"
    r"|\b(?:don'?t|do not)\s+(?:care|mind|worry)\b[^.,;]{0,20}\b(?:sugar|sweet)\w*(?:\s+(?:rush|limit))?", re.I)


def stated_sweet_limit(message: str) -> int | None:
    """"No sugar" -> 0, "no sweets" -> 1, "not too sweet" -> 2, anything else -> None."""
    text = _SWEET_IS_FINE.sub(" ", message.replace("\u2019", "'"))
    for level, pattern in enumerate((_NO_SUGAR, _NO_SWEETS, _LESS_SWEET)):
        if pattern.search(text):
            return level
    return None


def drops_sweet_limit(message: str) -> bool:
    return bool(_SWEET_IS_FINE.search(message.replace("\u2019", "'"))) and stated_sweet_limit(message) is None


def drops_price_cap(message: str) -> bool:
    return bool(_NO_PRICE_CAP.search(message))


def drops_time_cap(message: str) -> bool:
    return bool(_NO_TIME_CAP.search(message))


_DIET_WORD = r"(jain|egg(?:e|i)tarian|shakahari|vegan|(?:pure |strict(?:ly)? )?veg(?:etarian|gie)?)"
_I_AM = re.compile(rf"\b(?:i am|i'm|im|we are|we're|main|mai|mein|hum)\s+(?:a |an |all |also |strictly |strict |pure )*"
                   rf"{_DIET_WORD}\b", re.I)
_DIET_FOOD = re.compile(rf"(?<!not )(?<!no )\b{_DIET_WORD}\s+(?:only|food|meals?|lunch|dinner|breakfast|khana)\b"
                        rf"|(?<!not )\b(?:only|pure|strictly|sirf|shudh)\s+{_DIET_WORD}\b"
                        rf"|^\s*(?:something |anything )?{_DIET_WORD}(?: please| pls)?\s*[.!]*$", re.I)
_EATS_EGG = re.compile(
    r"\b(?:eat|have|take|with|except(?: for)?)\s+eggs?\b|\beggs? (?:is|are) (?:fine|ok|okay)\b", re.I)
_NO_EGG = re.compile(r"\b(?:don'?t|do not|never|no|can'?t|cannot)\s+(?:eat|have|take)?\s*eggs?\b", re.I)
_MEAT = re.compile(r"\b(?:chicken|mutton|fish|prawns?|crab|meat|rogan josh|non[- ]?veg\w*)\b", re.I)
_MEAT_IS_FINE = re.compile(r"\bnon[- ]?veg(?:etarian)?\s+(?:is |bhi )?(?:also )?(?:fine|ok|okay|chalega)\b", re.I)


def stated_diet(message: str) -> str | None:
    """A diet written plainly in a message: "I am vegetarian", "jain food". A backstop like stated_limits.

    "veg biryani" names a dish and "one jain meal and a chicken biryani" is for two people, so neither counts.
    """
    text = message.replace("\u2019", "'")
    if _MEAT_IS_FINE.search(text):
        return "nonveg"
    said = _I_AM.search(text)
    if not said:
        if _MEAT.search(text) or text.rstrip().endswith("?") and not _REQUEST.match(text):
            return None
        said = _DIET_FOOD.search(text)
    if not said:
        return None
    word = next(g for g in said.groups() if g).lower()
    if word == "jain":
        return "jain"
    if word.startswith("egg") or (_EATS_EGG.search(text) and not _NO_EGG.search(text)):
        return "eggetarian"
    return "veg"


_UNITS = {"ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7,
          "aath": 8, "nau": 9, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9}
_TENS = {"bees": 20, "pachees": 25, "tees": 30, "chalees": 40, "chalis": 40, "pachas": 50, "pachaas": 50}
_HUNDREDS = re.compile(rf"\b(?:(sadhe|saadhe)\s+)?({'|'.join(_UNITS)}|dhai|dedh)\s+(?:sau|hundred)\b", re.I)
_BARE_HUNDRED = re.compile(r"\bsau\b(?=\s*(?:₹|rs|rupees|rupaye)?\s*(?:ke andar|se kam|tak)\b)", re.I)
_SPOKEN_MINUTES = re.compile(rf"\b({'|'.join(_TENS)})\s+(?=min)", re.I)


def spoken_numbers(text: str) -> str:
    """Write amounts said in words as digits: "teen sau ke andar" -> "300 ke andar"."""
    def hundreds(match: re.Match) -> str:
        word = match[2].lower()
        value = {"dhai": 2.5, "dedh": 1.5}.get(word) or _UNITS[word] + (0.5 if match[1] else 0)
        return str(int(value * 100))

    text = _HUNDREDS.sub(hundreds, text)
    text = _BARE_HUNDRED.sub("100", text)
    return _SPOKEN_MINUTES.sub(lambda m: f"{_TENS[m[1].lower()]} ", text)


_MINUTES_HINGLISH = re.compile(r"\b(\d{1,3})\s*(?:min|mins|mts|minute|minutes)\s+(?:ke andar|mein|me|tak)\b", re.I)
_SERIOUS_ALLERGY = re.compile(
    r"\b(?:severe|serious|bad|deadly|dangerous)\s+(?:food\s+)?allerg\w+|\bfood\s+allergy\b"
    r"|\banaphyla\w+|\bepi[- ]?pen\b"
    r"|\b(?:puts?|lands?|sends?)\s+me\s+(?:in|into|to)\s+(?:the\s+)?(?:hospital|emergency|icu)\b"
    r"|\bi(?:'m| am)\s+(?:very\s+|severely\s+|highly\s+)?allergic\b", re.I)


def unnamed_allergy(message: str) -> bool:
    """A serious allergy is mentioned but no food can be read from it, so nothing should be chosen yet."""
    found = _SERIOUS_ALLERGY.search(message.replace("\u2019", "'"))
    return bool(found) and not _NEGATED.search(message[:found.start()]) and not stated_allergies(message)


def stated_limits(message: str) -> dict[str, int]:
    """Price and time limits written plainly in a message. A backstop for when the model drops them.

    It only acts when the meaning is clear: a wrong limit would block a good order.
    """
    message = spoken_numbers(message)

    def number(text: str) -> int:
        return int(text.replace(",", ""))

    def browsing(match: re.Match) -> bool:
        # "show me dishes under 200" filters a list. It does not cap the order that may follow.
        return bool(_BROWSE.search(message[:match.start()]))

    money = [number(m.group(2)) for pattern in _MONEY_WITH_CURRENCY for m in pattern.finditer(message)
             if not browsing(m)]
    for match in _MONEY_BARE.finditer(message):
        if browsing(match):
            continue
        value = number(match.group(2))
        # A bare small number is more likely a count or a time than rupees.
        if value >= (100 if match.group(1).lower() == "within" else 50):
            money.append(value)
    money += [v for m in _MONEY_HINGLISH.finditer(message) if (v := number(m.group(1))) >= 50]
    money += [v for m in _IN_HAND.finditer(message) if (v := number(next(g for g in m.groups() if g))) >= 50]

    found = {}
    if money := [v for v in money if 0 < v <= 1_000_000]:
        found["max_total"] = min(money)
    if minutes := _MINUTES.search(message) or _MINUTES_HINGLISH.search(message):
        found["max_eta_minutes"] = int(minutes.group(1))
    elif hour := _HOUR.search(message):
        found["max_eta_minutes"] = 30 if hour.group(1).lower().startswith("half") else 60
    return found


# --- Changing a limit that was set earlier --------------------------------------------------------------
# "I can wait 30 minutes instead", "10 more minutes is fine", "400 kar do". stated_limits reads a limit given
# with an order; this reads the ways people move one afterwards. Only the price and time limits are handled, one
# never touches the other, and diet and allergies are not limits that can be moved.

_CUR = r"(?:₹|rs\.?|inr|rupees?|rupaye|bucks)"
_MU = r"(?:min|mins|mts|minute|minutes)\b"
_HOUR_WORDS = re.compile(
    r"\b(?:(half an|half|aadha|aadhe|adha|adhe)|an|one|1|ek)\s+(?:hour|ghanta|ghante)\b", re.I)
_EN_MINUTES = {"ten": 10, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "thirty five": 35,
               "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90}
_EN_MINUTES_RE = re.compile(rf"\b({'|'.join(sorted(_EN_MINUTES, key=len, reverse=True))})\s+(?={_MU})", re.I)


def _plain_limits(message: str) -> str:
    """Numbers in digits, hours in minutes: what the change patterns below read."""
    text = spoken_numbers(message.replace("\u2019", "'").lower())
    text = _HOUR_WORDS.sub(lambda m: "30 min" if m[1] else "60 min", text)
    text = _EN_MINUTES_RE.sub(lambda m: f"{_EN_MINUTES[m[1].lower()]} ", text)
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)


def _patterns(*patterns: str) -> list[re.Pattern]:
    return [re.compile(p, re.I) for p in patterns]


_OK = (r"(?:is\s+(?:also\s+)?(?:fine|ok|okay|good|cool|alright|acceptable|doable|manageable)|instead|works|will do|"
       r"is enough|chalega|"
       r"chal jayega|bhi (?:chalega|theek|thik)|tak (?:chalega|theek|ok)|(?:fine|ok|okay)\b)")
_CANNOT = r"\b(?:can'?t|cannot|can not|not able to|won'?t|don'?t want to|do not want to)\s+"
_NO_MORE_THAN = re.compile(rf"{_CANNOT}(wait|spend|pay|go)\s+(?:for\s+)?(?:more than|over|above|beyond|longer than)\s+"
                           rf"{_CUR}?\s*(\d{{1,6}})\b(\s*{_MU})?", re.I)

_MOVE = r"(?:change|set|update|increase|raise|extend|make|stretch|bump|push|cut|lower|reduce|bring)"
_TIME = _patterns(
    rf"\bwait(?:ing)?\s+(?:for\s+|up ?to\s+|till\s+|until\s+|about\s+|around\s+|max(?:imum)?\s+)?(\d{{1,3}})\s*{_MU}"
    r"(?!\s*(?:more|extra|longer))",
    rf"\b(\d{{1,3}})\s*{_MU}\s+(?:tak\s+|ka\s+)?(?:wait|ruk\w*|inte[zj]aa?r)\b",
    rf"\b{_MOVE}\s+(?:the\s+|my\s+)?(?:delivery\s+)?(?:time|eta|wait)(?:\s+limit)?\s+(?:(?:down|up)\s+)?"
    r"(?:to\s+|at\s+)?(\d{1,3})\b",
    r"\btime\s+(?:badha|badhao|kam)\s*(?:ke|kar)\s+(\d{1,3})\b",
    r"\b(?:time|eta)\s+limit\s*(?:to|is|=|:|of)?\s*(\d{1,3})\b",
    rf"\b{_MOVE}\s+(?:it|that)\s+(?:(?:down|up)\s+)?to\s+(\d{{1,3}})\s*{_MU}",
    rf"\btime\s+(\d{{1,3}})\s*{_MU}\s+(?:kar|rakh)",
    rf"\b(\d{{1,3}})\s*{_MU}\s+{_OK}",
    rf"\b(?:actually|sorry|rather|i meant|i mean|make that|make it),?\s+(?:(?:make it|do|say|around)\s+)?"
    rf"(\d{{1,3}})\s*{_MU}(?!\s*(?:more|extra|longer|less|is too))",
    rf"\b(\d{{1,3}})\s*{_MU}\s+(?:kar\s*(?:do|dena|dijiye)|rakh(?:o|iye|\s*do))",
)
_TIME_BARE = re.compile(rf"^\s*(?:(?:ok|okay|no|then),?\s+)?(\d{{1,3}})\s*{_MU}(?:,?\s+(?:please|pls))?\s*[.!]*$", re.I)
_TIME_MORE = _patterns(
    rf"\b(?:another|extra|additional|add)\s+(\d{{1,3}})\s*{_MU}",
    rf"\b(\d{{1,3}})\s*(?:more|extra|additional)\s+{_MU}",
    rf"\b(\d{{1,3}})\s*{_MU}\s+(?:more|extra|longer|aur|zyada|jyada)\b(?!\s+than)",
    r"\b(?:increase|extend|stretch|raise|bump)\s+(?:the\s+|my\s+)?(?:delivery\s+)?(?:time|eta|wait)(?:\s+limit)?"
    r"\s+by\s+(\d{1,3})\b",
    rf"\b(?:increase|extend|stretch|raise|bump)\s+(?:it|that)\s+by\s+(\d{{1,3}})\s*{_MU}",
)
_TIME_MORE += _patterns(rf"\baur\s+(\d{{1,3}})\s*{_MU}")
_TIME_LESS = _patterns(
    rf"\b(\d{{1,3}})\s*{_MU}\s+(?:less|faster|sooner|earlier|kam)\b",
    r"\b(?:reduce|cut|lower|decrease)\s+(?:the\s+|my\s+)?(?:delivery\s+)?(?:time|eta|wait)(?:\s+limit)?\s+by\s+"
    r"(\d{1,3})\b",
)
_TIME_VAGUE = re.compile(
    r"\bwait(?:ing)?\s+(?:a\s+(?:bit|little|while)(?:\s+(?:more|longer))?|longer|more|some more)\b(?!\s*\d)"
    r"|\bthoda\s+(?:late|der)\s+(?:bhi\s+)?(?:chalega|ok|theek|thik)\b"
    r"|\b(?:more|extra) time (?:is )?(?:fine|ok|okay)\b"
    r"|\bthoda\s+(?:aur\s+|zyada\s+|jyada\s+|extra\s+)?(?:wait|ruk\w*|time)\b"
    r"|\b(?:increase|extend|raise|stretch)\s+(?:the\s+|my\s+)?(?:delivery\s+)?(?:time|eta|wait)(?:\s+limit)?\b"
    r"(?!\s*(?:to|by|from|\d))"
    rf"|{_CANNOT}wait\s+(?:that\s+long\b|\d)", re.I)

_NOT_A_PRICE = rf"(?!\s*(?:{_MU}|%|/|each\b|per\b|plates?\b|portions?\b|pieces?\b|people\b|more\b|extra\b))"
_PRICE = _patterns(
    r"\b(?:i|we)(?:\s+(?:can|could|will|would)|(?:'m|\s+am)\s+(?:able|happy|willing|ready)\s+to)\s+"
    r"(?:spend|pay|go|stretch)\s+(?:(?:up ?to|to|till|until|around|about|max(?:imum)?)\s+)?"
    rf"{_CUR}?\s*(\d{{2,6}})\b{_NOT_A_PRICE}",
    r"\b(?:budget|price limit|spending limit|money limit)\s*(?:(?:to|is|=|:|of|at|now|ab|ko)\s*)*"
    rf"{_CUR}?\s*(\d{{2,6}})\b{_NOT_A_PRICE}",
    r"\b(?:change|set|update|increase|raise|extend|make|keep)\s+(?:the\s+|my\s+)?(?:price\s+|order\s+)?limit\s+"
    rf"(?:to\s+|at\s+)?{_CUR}?\s*(\d{{2,6}})\b{_NOT_A_PRICE}",
    rf"\b(\d{{2,6}})\s*(?:{_CUR}\s*)?is\s+(?:my|the)\s+(?:new\s+)?(?:budget|price limit)\b",
    rf"\b(?:lower|cut|reduce|bring)\s+(?:it|that|the budget|my budget|the limit)\s+(?:down\s+)?to\s+"
    rf"(?:{_CUR}\s*(\d{{2,6}})|(\d{{2,6}})\s*{_CUR})",
    rf"\b(\d{{2,6}})\s*(?:{_CUR}\s*)?se\s+(?:zyada|jyada|upar)\s+(?:nahi|nahin|nhi|mat)\b",
    r"\b(?:raise|increase|change|stretch|bump|move)\b[^.?!]{0,40}?\bfrom\s+"
    rf"{_CUR}?\s*\d{{2,6}}\s+to\s+{_CUR}?\s*(\d{{2,6}})\b{_NOT_A_PRICE}",
    rf"\b(?:not|nahi)\s+{_CUR}?\s*\d{{2,6}}\s*,?\s*(?:but\s+|make it\s+|it'?s\s+)?"
    rf"{_CUR}?\s*(\d{{2,6}})\b{_NOT_A_PRICE}",
    rf"\b(\d{{2,6}})\s*(?:{_CUR}\s*)?,?\s+(?:not|instead of)\s+{_CUR}?\s*\d{{2,6}}\b{_NOT_A_PRICE}",
)
_PRICE += _patterns(rf"\b(?:my|the)\s+limit\s+is\s+(?:now\s+)?{_CUR}?\s*(\d{{2,6}})\b{_NOT_A_PRICE}")
# These say a figure without saying what it is, so they are read only when a price limit is already set.
_PRICE_IF_SET = _patterns(
    rf"(?:{_CUR}\s*(\d{{2,6}})|\b(\d{{2,6}})\s*{_CUR})\s+{_OK}",
    r"(?:^|[,.;]\s*|\b(?:actually|make it|then|now|ok|okay|no|sorry)\s+)(\d{2,6})\s+"
    r"(?:instead|works|will do|chalega|is\s+(?:also\s+)?(?:fine|ok|okay|good))\b",
    r"\b(?:actually|sorry|rather|i meant|i mean|make that),?\s+(?:(?:make it|do|say|around)\s+)?"
    rf"{_CUR}?\s*(\d{{2,6}})\b{_NOT_A_PRICE}",
    rf"\b(\d{{2,6}})\s*(?:{_CUR}\s*)?(?:tak\s+)?(?:kar\s*(?:do|dena|dijiye)|rakh(?:o|iye|\s*do))",
    rf"^\s*(?:(?:ok|okay|no|then),?\s+)?(?:{_CUR}\s*(\d{{2,6}})|(\d{{2,6}})\s*{_CUR})(?:,?\s+(?:please|pls))?\s*[.!]*$",
    rf"^\s*(?:(?:ok|okay|no|then),?\s+)?{_CUR}?\s*(\d{{2,6}})\s*(?:{_CUR}\s+)?(?:max|maximum)\s*[.!]*$",
    rf"(?:\band|,)\s+(?:i\s+can\s+)?spend\s+(?:up ?to\s+)?{_CUR}?\s*(\d{{2,6}})\b{_NOT_A_PRICE}",
)
_PRICE_MORE = _patterns(
    rf"{_CUR}\s*(\d{{2,5}})\s+(?:more|extra|zyada|jyada)\b(?!\s+than)",
    rf"\b(\d{{2,5}})\s*{_CUR}\s+(?:more|extra|zyada|jyada)\b(?!\s+than)",
    rf"\b(\d{{2,5}})\s+(?:more|extra|zyada|jyada)\s+(?:is\s+)?{_OK}",
    r"\b(?:increase|raise|stretch|bump|extend)\s+(?:the\s+|my\s+)?(?:price\s+)?(?:budget|limit)\s+by\s+"
    rf"{_CUR}?\s*(\d{{1,5}})\b(?!\s*{_MU})",
    rf"\badd\s+{_CUR}?\s*(\d{{2,5}})\s*(?:{_CUR}\s*)?to\s+(?:the\s+|my\s+)?budget\b",
    rf"\b(?:another|extra|additional)\s+{_CUR}\s*(\d{{2,5}})\b",
    rf"\b(?:another|extra|additional)\s+(\d{{2,5}})\s*{_CUR}(?=\W|$)",
    r"\b(?:add|spend|pay|put in)\s+another\s+(\d{2,5})\b(?!\s*(?:min|mins|minutes|plates?|portions?|pieces?))",
    rf"\b(\d{{2,5}})\s*(?:{_CUR}\s*)?aur\s+(?:laga|kharch|de\s+s)\w*",
)
_PRICE_LESS = _patterns(
    r"\b(?:reduce|lower|cut|decrease)\s+(?:the\s+|my\s+)?(?:price\s+)?(?:budget|limit)\s+by\s+"
    rf"{_CUR}?\s*(\d{{1,5}})\b(?!\s*{_MU})",
    rf"(?:{_CUR}\s*(\d{{2,5}})|\b(\d{{2,5}})\s*{_CUR})\s+(?:less|kam)\b(?!\s+than)",
)
_PRICE_VAGUE = re.compile(
    r"\b(?:increase|raise|stretch|bump|extend)\s+(?:the\s+|my\s+)?(?:price\s+)?budget\b(?!\s*(?:to|by|from|\d|₹|rs))"
    r"|\b(?:spend|pay)\s+(?:a\s+(?:bit|little)\s+)?more\b(?!\s+than)"
    r"|\bbudget\s+(?:thoda\s+)?(?:badha|badhao|badha ?do|bada ?do)\b"
    r"|\bthoda\s+(?:zyada|jyada|aur)\s+(?:kharch|paise|spend)\b"
    r"|\bgo\s+(?:a\s+(?:bit|little)\s+|slightly\s+|a\s+(?:bit|little)\s+)?(?:higher|over (?:the |my )?budget)\b"
    rf"|{_CANNOT}(?:spend|pay)\s+(?:that much\b|(?:₹|rs\.?\s*)?\d)", re.I)
# "make it 60" with both limits set could mean either.
_MAKE_IT = re.compile(rf"^\s*(?:(?:ok|okay|no|actually|then),?\s+)*(?:make|change)\s+(?:it|that)\s+(?:to\s+)?"
                      rf"({_CUR})?\s*(\d{{2,6}})(\s*{_CUR})?(?:,?\s+(?:please|pls|instead))?\s*[.!]*$", re.I)


def _figure(patterns: list[re.Pattern], text: str) -> int | None:
    """The last figure any of the patterns reads: a correction comes after what it corrects."""
    found = [(m.start(), int(next(g for g in m.groups() if g))) for p in patterns for m in p.finditer(text)]
    return max(found)[1] if found else None


def limit_changes(message: str, caps: dict) -> tuple[dict[str, int], str]:
    """What this message does to the price and time limits in force (`caps`, where None means not set).

    Returns (new values, what to ask). The second is "" unless the message clearly wants a limit moved without
    saying to what, in which case it is "max_total", "max_eta_minutes" or "which:<figure>" and nothing changes
    for that limit until the user answers.
    """
    text = _plain_limits(message)
    if text.rstrip().endswith(("?", "？")) and not _REQUEST.match(text):
        return {}, ""
    price, time_ = caps.get("max_total"), caps.get("max_eta_minutes")
    new: dict[str, int] = {}

    if m := _NO_MORE_THAN.search(text):
        is_time = m[1].lower() == "wait" or bool(m[3])
        new["max_eta_minutes" if is_time else "max_total"] = int(m[2])
    if "max_eta_minutes" not in new and not re.search(rf"{_CANNOT}wait", text):
        # "another 10 minutes is ok" moves the limit by ten; it does not set it to ten.
        if time_ and (more := _figure(_TIME_MORE, text)):
            value = time_ + more
        elif time_ and (less := _figure(_TIME_LESS, text)):
            value = time_ - less
        else:
            value = _figure(_TIME, text)
            if value is None and time_:
                value = _figure([_TIME_BARE], text)
        if value is not None:
            new["max_eta_minutes"] = value
    if "max_total" not in new and not re.search(rf"{_CANNOT}(?:spend|pay|go)", text):
        if price and (more := _figure(_PRICE_MORE, text)):
            value = price + more
        elif price and (less := _figure(_PRICE_LESS, text)):
            value = price - less
        else:
            value = _figure(_PRICE, text)
            if value is None and price:
                value = _figure(_PRICE_IF_SET, text)
                if value is not None and value < 50:
                    value = None
        if value is not None:
            new["max_total"] = value
    if not new and (m := _MAKE_IT.match(text)):
        figure, money = int(m[2]), bool(m[1] or m[3])
        if price and figure >= 50 and (money or not time_ or figure > 240):
            new["max_total"] = figure
        elif time_ and figure <= 240 and not money and (not price or figure < 50):
            new["max_eta_minutes"] = figure
        elif price and time_ and not money:
            return {}, f"which:{figure}"

    if (eta := new.get("max_eta_minutes")) is not None and not 10 <= eta <= 240:
        del new["max_eta_minutes"]
    if (total := new.get("max_total")) is not None and not 50 <= total <= 1_000_000:
        del new["max_total"]

    ask = ""
    if not new:
        if time_ and _TIME_VAGUE.search(text):
            ask = "max_eta_minutes"
        elif price and _PRICE_VAGUE.search(text):
            ask = "max_total"
    return new, ask


_ANSWER = re.compile(rf"^\s*(?:(?:ok|okay|yes|haan),?\s+)?(?:(?:make it|under|up ?to|about|around)\s+)?"
                     rf"({_CUR})?\s*(\d{{1,6}})\s*({_CUR}|{_MU})?(?:\s+(?:is fine|is ok|instead|tak|please|pls))*"
                     r"\s*[.!]*$", re.I)


def limit_answer(message: str, asked: str) -> dict[str, int]:
    """The reply to "How many minutes can you wait?" and the like: a figure on its own is enough."""
    text = _plain_limits(message).strip()
    if asked.startswith("which:"):
        figure = int(asked.split(":")[1])
        if re.match(rf"^(?:{_MU}|time)\b", text):
            return {"max_eta_minutes": figure}
        if re.match(rf"^(?:{_CUR}|budget|price|money)(?:\b|$)", text):
            return {"max_total": figure}
        return {}
    if m := _ANSWER.match(text):
        unit, value = (m[3] or "").lower(), int(m[2])
        if asked == "max_eta_minutes" and not (m[1] or unit and not unit.startswith(("m",))) and 10 <= value <= 240:
            return {asked: value}
        if asked == "max_total" and not unit.startswith(("min", "mts")) and 50 <= value <= 1_000_000:
            return {asked: value}
    return {}


def figures_said(message: str) -> set[int]:
    """Every price or time figure a message states, however it is worded."""
    changes, _ = limit_changes(message, {})
    return set(stated_limits(message).values()) | set(changes.values())
