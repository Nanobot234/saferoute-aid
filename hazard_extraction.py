"""Turn a free-text field report into a structured, reviewable hazard.

Rule-based and offline. It reads English and a small set of Roman Urdu phrases.
Nothing here can mark a hazard as verified: only a dispatcher can do that.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class Hazard:
    # The first five fields are the original record layout; keep their order.
    location: str
    hazard: str
    passable_by_truck: bool
    severity: str
    confidence: str = "low"  # "low" or "medium"
    description: str = ""
    verification_status: str = "unverified"  # "unverified", "suspected", "reported_clear"
    needs_review: bool = True
    review_reasons: list[str] = field(default_factory=list)
    location_found: bool = False
    other_hazards: list[str] = field(default_factory=list)
    other_locations: list[str] = field(default_factory=list)
    language: str = "en"  # "en", "roman-urdu", "unsupported-script"
    method: str = "rule-based"
    report_timestamp: str = ""  # when the app received the report, not when the event happened
    original_text: str = ""


SEVERITIES = ("low", "medium", "high", "critical")


# Roman Urdu spellings vary, so shared words are written once.
UR_ROAD = r"(?:ra{1,2}sta(?:h)?|ra{1,2}st[ey]|sa(?:r|d)a?k|road)"
UR_WATER = r"pa{1,2}ni"
UR_RISE = r"(?:bh(?:a)?r|jama|kha?r[ae]|cha?r[h]?|chadh)"
UR_BROKE = r"(?:t[ou]{1,2}t|gir\s+(?:ga|gy))"
UR_TREE = r"(?:da?ra?kh?t|ped|per)"
UR_BAND = r"(?:band(?:h)?|bnd)"
TREES = r"(?:trees?)"


def _rx(*patterns: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(patterns) + r")\b", re.IGNORECASE)


# Order matters: the first type found becomes the primary hazard.
HAZARD_PATTERNS = {
    "bridge damage": _rx(
        r"(?:foot)?bridge\s+(?:(?:is|was|has|have|got|been|completely|partly)\s+){0,3}(?:damage[d]?|collapsed?|collapsing|broken|destroyed|down|cracked|gone|gave\s+way|(?:washed|swept)\s+(?:out|away))",
        r"(?:damaged|collapsed|broken|destroyed)\s+(?:foot)?bridge",
        r"pul\s+" + UR_BROKE + r"\w*",
    ),
    "flooding": _rx(
        r"flood(?:s|ed|ing)?", r"under\s?water", r"submerged", r"inundated",
        r"water\s+(?:over|across|on)\s+(?:the\s+)?road", r"(?:into|like)\s+a\s+river",
        r"(?:burst|broken?|breached|over)\s+(?:its|their|the)\s+banks?", r"overflow(?:s|ed|ing)?",
        r"sail[a]+b", r"selab", UR_WATER + r"\s+(?:ka\s+level\s+)?" + UR_RISE + r"\w*", UR_ROAD + r"\s+(?:par|pe)\s+" + UR_WATER,
    ),
    "landslide": _rx(r"land\s?slid(?:e|es|ing)", r"landslip", r"mud\s?slide", r"rock\s?fall", r"mitti\s+ka\s+(?:toda|tooda)"),
    "fighting": _rx(
        r"fighting", r"gun\s?fire", r"gun\s?shots?", r"shooting", r"shots\s+fired", r"clashes", r"armed\s+(?:men|group)",
        r"firing", r"l(?:a)?r[a]+i", r"lad[a]+i", r"golia?n",
    ),
    "washout": _rx(r"wash\s?out", r"(?:washed|swept)\s+(?:out|away)"),
    "road damage": _rx(
        r"pot\s?holes?", r"crater", r"sink\s?hole", r"deep\s+mud",
        r"road\s+(?:(?:is|was|badly|completely)\s+){0,2}(?:damaged|broken|destroyed)",
        r"(?:sarak|sadak|rasta|raasta)\s+(?:toot|tut)\w*",
    ),
    "fallen tree": _rx(
        TREES + r"\s+(?:(?:is|are|has|have|had|been|came)\s+){0,2}(?:down|fallen|fell|blocking|lying\s+across)",
        r"(?:fallen|uprooted|downed)\s+" + TREES, TREES + r"\s+(?:across|on)\s+the\s+(?:road|track|street)",
        UR_TREE + r"\s+(?:\w+\s+)?(?:gir|gira|gire|giray|giri)",
    ),
    "road obstruction": _rx(r"debris", r"rubble", r"boulders?", r"obstruction", r"obstructed", r"rukawat", r"malba"),
    "blockade": _rx(
        r"blockade[d]?", r"road\s?block(?:ed|s)?", r"blocked", r"barricade[sd]?", r"road\s+(?:is\s+)?(?:closed|closure)",
        UR_ROAD + r"\s+" + UR_BAND, UR_ROAD + r"\s+(?:khula|saa?f)\s+(?:nahi|nahin|nai)",
    ),
    "checkpoint": _rx(r"check\s?point", r"check\s?post", r"naka\s?bandi"),
}
HAZARD_TYPES = (*HAZARD_PATTERNS, "unknown")

BLOCKING = _rx(
    r"impassable", r"not\s+passable", r"(?:cannot|can't|cant|can\s+not|unable\s+to|not\s+able\s+to)\s+(?:pass|cross|get\s+(?:through|across))",
    r"no\s+way\s+through", r"stuck", r"blocked", r"collapsed", r"road\s+(?:is\s+)?closed", r"(?:into|like)\s+a\s+river",
    UR_ROAD + r"\s+" + UR_BAND, r"pul\s+" + UR_BROKE + r"\w*",
    TREES + r"\s+(?:(?:is|are|has|have|had|been)\s+){0,2}(?:down|fallen|fell)\s+across", r"(?:nahi|nahin)\s+(?:guzar|ja)\s+sakt\w+",
)
AVOID = _rx(r"avoid", r"(?:do\s+not|don't|dont)\s+(?:use|take|go)", r"mat\s+(?:ja|jao|jana|jayein)")
HIGH = _rx(r"heavy", r"danger(?:ous)?", r"severe", r"khatra", r"khatarnak", r"(?:bohat|bahut|zyada)\s+pani")
LOW = _rx(r"minor", r"small", r"slight", r"passable\s+with\s+care", r"thora")

UNCERTAIN = _rx(
    r"possibly", r"possible", r"maybe", r"may\s+(?:be|have)", r"might", r"could\s+be", r"perhaps", r"apparently",
    r"allegedly", r"reportedly", r"reported(?:ly)?", r"unconfirmed", r"unverified", r"not\s+(?:sure|confirmed|verified)",
    r"rumou?rs?", r"heard", r"i\s+think", r"(?:do\s+not|don't|dont)\s+think", r"word\s+is", r"check\s+(?:if|whether)", r"(?<!no )doubt(?:ful)?", r"seems?", r"likely", r"suspected", r"(?:people|someone|they)\s+(?:say|says|said)",
    r"sha(?:y)?[ae]d", r"shaid", r"suna\s+(?:hai|he|h)", r"sunne\s+mein", r"lagta\s+(?:hai|he)", r"ho\s+sakta", r"afwah",
)

VAGUE = _rx(r"somewhere", r"unclear", r"not\s+clear\s+where", r"some\s+place", r"kahin")

# "I don't think the road is blocked": doubt aimed at the statement that follows.
# A verb is required so "don't think we can pass, blocked" is not read as all-clear.
DOUBTED_BEFORE = re.compile(
    r"(?:\b(?:don't|dont|do\s+not)\s+think|(?<!no )\bdoubt)\s+(?:that\s+)?(?:the\s+)?"
    r"(?:(?:\w+\s+){0,2}?(?:is|are|has|have|there\s+is)\s+(?:been\s+)?(?:any\s+)?)?$",
    re.IGNORECASE,
)

# A negator directly before a term ("no flooding", "no longer blocked").
NEGATED_BEFORE = re.compile(
    r"\b(?:no|not|never|isn't|isnt|wasn't|wasnt|aren't|haven't|havent|without|koi)\b"
    r"(?:\s+(?:any|longer|a|an|the|sign|signs|report|reports|reported|of|more|currently|yet|being|need|to))*\s*$"
    r"|\b(?:haven't|havent|not)\s+seen\s+(?:any\s+)?$",
    re.IGNORECASE,
)
# A negator or clearance directly after a term ("flooding has receded", "rasta band nahi").
NEGATED_AFTER = re.compile(
    r"^\s*(?:(?:has|have|is|was|are|were)\s+(?:now\s+)?(?:been\s+)?(?:cleared|gone|receded|subsided|removed|lifted)\b|(?:cleared|receded|subsided|lifted)\b|(?:(?:hai|he)\s+)?(?:nahi|nahin|nai)\b(?=(?:\s+(?:hai|he|hua|tha))?\s*(?:[.,;!]|$)))",
    re.IGNORECASE,
)
REPORTED_CLEAR = _rx(
    r"(?:road|route|bridge|way)\s+(?:(?:is|has\s+been)\s+)?(?:now\s+)?(?:open|clear|fine|ok|okay|passable|reopened)",
    r"now\s+(?:open|clear|passable)", r"re-?opened",
    r"(?:" + UR_ROAD + r"|pul)\s+(?:khula|khul\s+(?:gaya|gya)|saa?f|theek)",
    r"no\s+(?:danger|hazards?|problems?)", r"koi\s+(?:khatra|masla|rukawat)\s+(?:nahi|nahin|nai)",
    r"(?:pul|" + UR_TREE + r"|" + UR_WATER + r")\s+(?:nahi|nahin|nai)\s+(?:t[ou]{1,2}t|gir|bhar|cha?r)\w*", UR_WATER + r"\s+utar\s+(?:gaya|gya)",
)

ROMAN_URDU_WORDS = {
    "sailab", "selab", "pani", "pul", "sarak", "sadak", "rasta", "raasta", "band", "shayad", "shaid", "suna", "hai", "hain",
    "nahi", "nahin", "paas", "darya", "nadi", "raste", "darakht", "yahan", "koi", "khatra", "charh", "gir", "bhar", "paani",
    "bnd", "bandh", "pe", "pedh", "ped", "utar", "he", "qareeb", "kareeb", "lagta", "khula", "larai", "ladai", "golian", "gaya", "gayi", "mein", "toot",
}

# ---------------------------------------------------------------- locations

# Words that are never (part of) a place name, even when capitalized.
NOT_PLACE = {
    "the", "a", "an", "this", "that", "these", "those", "here", "there", "it", "is", "are", "was", "were", "be", "and", "or",
    "but", "not", "no", "we", "i", "you", "they", "he", "she", "today", "tonight", "yesterday", "tomorrow", "morning",
    "afternoon", "evening", "night", "noon", "midnight", "now", "currently", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday", "january", "february", "march", "april", "june", "july", "august", "september", "october",
    "november", "december", "heavy", "minor", "severe", "small", "big", "avoid", "warning", "alert", "urgent", "please", "help",
    "danger", "dangerous", "update", "report", "reported", "reportedly", "possibly", "possible", "maybe", "perhaps",
    "apparently", "allegedly", "heard", "driver", "drivers", "people", "someone", "us", "our", "my", "trucks", "truck",
    "vehicles", "flood", "floods", "flooded", "flooding", "water", "blocked", "blockade", "collapsed", "damaged", "damage",
    "broken", "landslide", "fighting", "gunfire", "washout", "washed", "closed", "closure", "open", "clear", "passable",
    "impassable", "stuck", "main", "dirt", "all", "some", "any", "least", "about", "around", "sailab", "selab", "shayad",
    "pani", "paani", "hai", "hain", "gaya", "gayi", "band", "toot", "suna", "mein", "par", "nahi", "darya", "nadi", "raste",
    "rasta", "raasta", "yahan", "wahan", "idhar", "udhar", "koi",
}
LANDMARK = (
    r"(?:road|rd|street|avenue|highway|bridge|market|school|hospital|clinic|church|mosque|roundabout|junction|crossing|"
    r"station|village|town|camp|river|dam|trail|path|depot|checkpoint|pul|chowk|bazaar|bazar|flyover|underpass)"
)
# Case-sensitive on purpose: a name starts with a capital or a digit.
TOKEN = r"(?:[A-Z][\w'-]*|\d+[A-Za-z]?\b)"
NAME = rf"{TOKEN}(?:[ \t]+{TOKEN}){{0,4}}"
LOWER_LANDMARK = rf"(?:(?!(?:the|is|are|side|of|and)\b)[a-z'-]+[ \t]+){{0,3}}?(?i:{LANDMARK})\b(?:[ \t]+(?i:{LANDMARK})\b)*"
PLACE = rf"(?:(?i:the)[ \t]+)?(?:{NAME}(?:[ \t]+(?i:{LANDMARK})\b)?|{LOWER_LANDMARK})"
DIRECTION = r"(?i:(?:\d+(?:\.\d+)?\s*(?:km|kms|m|miles?|meters?|metres?)\s+)?(?:(?:just|right)\s+)?(?:north|south|east|west)(?:[- ]?(?:east|west))?\s+of)"
PREPOSITION = r"(?i:near|at|next\s+to|close\s+to|beside|behind|outside|opposite|in\s+front\s+of|around|along|on|in|by)"

LOCATION_PATTERNS = [
    re.compile(rf"\b(?i:between)[ \t]+{PLACE}[ \t]+(?i:and)[ \t]+{PLACE}"),
    re.compile(rf"\b{DIRECTION}[ \t]+(?P<place>{PLACE})"),
    re.compile(rf"\b{PREPOSITION}[ \t]+(?P<place>{PLACE})"),
]
ROMAN_LOCATION = re.compile(rf"(?P<place>(?:{NAME})(?:[ \t]+(?i:{LANDMARK}))?)[ \t]+(?i:(?:ke|kay)\s+(?:paas|pas|qareeb|kareeb|nazdeek)|mein|par|pe)\b")
NAMED_LANDMARK = re.compile(rf"\b(?P<place>(?:{TOKEN}[ \t]+){{1,3}}(?i:{LANDMARK}))\b")
ROAD_CODE = re.compile(r"\b(?P<place>[AMNBE]-?\d{1,3})\b")
# "Kibuye side". A lowercase name is accepted only here, and never an ordinary word.
SIDE = re.compile(r"\b(?P<place>[A-Za-z][\w'-]{2,}[ \t]+(?i:side))\b")
NOT_SIDE_NAME = {
    "other", "another", "left", "right", "this", "that", "one", "each", "either", "both", "far", "near", "our", "your", "their",
    "his", "her", "its", "the", "any", "same", "opposite", "upper", "lower", "wrong", "safe", "driver", "passenger", "road",
    "river", "bridge", "hill", "market", "town", "village", "north", "south", "east", "west", "northern", "southern", "eastern",
    "western", "from", "which", "what", "every", "bad", "good", "flip", "down",
} | NOT_PLACE
RELATION_PREFIX = re.compile(rf"^(?:{DIRECTION}|{PREPOSITION}|(?i:between))\s+")
RELATION_SUFFIX = re.compile(r"\s+(?:side|(?:ke|kay)\s+(?:paas|pas|qareeb|kareeb|nazdeek)|mein|par|pe)$", re.IGNORECASE)


def _clean_name(phrase: str) -> str:
    """Drop non-place words from both ends; return '' if no name is left."""
    words = phrase.split()
    while words and words[0].lower() in NOT_PLACE:
        words.pop(0)
    while words and words[-1].lower() in NOT_PLACE:
        words.pop()
    # A lone number ("at 5") is a time or a count, not a place.
    # A bare "road" or "bridge", or a lone number ("at 5"), does not identify a place.
    generic = all(w[0].isdigit() or re.fullmatch(LANDMARK, w, re.IGNORECASE) for w in words)
    return "" if generic else " ".join(words)


def _candidates(text: str, roman: bool) -> list[tuple[int, int, str]]:
    patterns = [*LOCATION_PATTERNS, *([ROMAN_LOCATION] if roman else []), NAMED_LANDMARK, SIDE, ROAD_CODE]
    found: list[tuple[int, int, str]] = []
    for pattern in patterns:  # listed from most to least specific
        for match in pattern.finditer(text):
            if "place" in match.groupdict():
                raw = match.group("place")
                name = _clean_name(raw)
                if not name or (pattern is SIDE and raw.split()[0].lower() in NOT_SIDE_NAME):
                    continue
                article = re.match(r"(?i:the)\s+", raw)
                start = match.start("place") + max(raw.find(name), 0)
                end = start + len(name)
                if pattern is ROMAN_LOCATION:
                    phrase = name + text[match.end("place"):match.end()]
                elif pattern in LOCATION_PATTERNS:
                    lead = text[match.start():match.start("place")]
                    phrase = lead + (article.group(0) if article else "") + name
                    start = match.start()
                else:
                    phrase = name
            else:  # "between X and Y"
                start, end, phrase = match.start(), match.end(), match.group(0)
            if not any(start < e and end > s for s, e, _ in found):
                found.append((start, end, phrase.strip()))
    return found


def place_name(location: str) -> str:
    """Strip 'south of', 'near', 'ke paas' and so on, for geocoding."""
    name = RELATION_SUFFIX.sub("", RELATION_PREFIX.sub("", location))
    return re.sub(r"^(?i:the)\s+", "", name).strip()


# ---------------------------------------------------------------- extraction


def normalize(text: str) -> str:
    """Tidy unicode, quotes and spacing. The original text is stored separately."""
    text = unicodedata.normalize("NFKC", text).replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", text).strip()


def _is_negated(text: str, match: re.Match[str]) -> bool:
    before = re.split(r"[.,;:!?]|\bbut\b", text[: match.start()])[-1]
    return bool(DOUBTED_BEFORE.search(before) or NEGATED_BEFORE.search(before) or NEGATED_AFTER.search(text[match.end():]))


def _split_matches(pattern: re.Pattern[str], text: str) -> tuple[bool, bool]:
    """Return (has an affirmed match, has a negated match)."""
    flags = [_is_negated(text, m) for m in pattern.finditer(text)]
    return (False in flags, True in flags)


def _detect_language(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if letters and sum(ord(c) > 0x24F for c in letters) > len(letters) / 2:
        return "unsupported-script"
    words = set(re.findall(r"[a-z]+", text.lower()))
    hits = words & ROMAN_URDU_WORDS
    return "roman-urdu" if len(hits) >= 2 or hits & {"sailab", "selab", "shayad"} else "en"


def _assess(hazard: Hazard, uncertain: bool, conflicting: bool, ambiguous: bool, vague: bool) -> Hazard:
    """Set status, confidence and review reasons from what was extracted."""
    reasons = []
    if hazard.verification_status == "reported_clear":
        reasons.append("report suggests the hazard is absent or has cleared")
    elif uncertain or conflicting:
        hazard.verification_status = "suspected"
    if uncertain:
        reasons.append("uncertain or second-hand wording")
    if conflicting:
        reasons.append("report contains both hazard and all-clear wording")
    if hazard.hazard == "unknown":
        reasons.append("hazard type not recognised")
    if not hazard.location_found:
        reasons.append("no location found in report; dispatch area used")
    if ambiguous:
        reasons.append("location is ambiguous")
    if vague:
        reasons.append("vague wording")
    if hazard.language == "unsupported-script":
        reasons.append("script or language is not supported")
    hazard.review_reasons = reasons
    hazard.needs_review = bool(reasons)
    hazard.confidence = "low" if reasons else "medium"  # rules never claim "high"
    return hazard


def _extract(text: str, location_hint: str, now: datetime | None) -> tuple[Hazard, bool, bool, bool, bool]:
    clean = normalize(text)
    language = _detect_language(clean)

    found, negated_types = [], []
    for name, pattern in HAZARD_PATTERNS.items():
        affirmed, negated = _split_matches(pattern, clean)
        if affirmed:
            found.append(name)
        elif negated:
            negated_types.append(name)

    blocking = _split_matches(BLOCKING, clean)[0]
    avoid = _split_matches(AVOID, clean)[0]
    says_clear = _split_matches(REPORTED_CLEAR, clean)[0]
    affirmed_any = bool(found) or blocking or avoid
    cleared = not affirmed_any and (bool(negated_types) or (says_clear and "?" not in clean))
    conflicting = affirmed_any and (says_clear or bool(negated_types))

    if cleared:
        severity = "low"
    elif blocking:
        severity = "critical"
    elif avoid or _split_matches(HIGH, clean)[0]:
        severity = "high"
    elif _split_matches(LOW, clean)[0]:
        severity = "low"
    else:
        severity = "medium"

    places = _candidates(clean, language == "roman-urdu")
    ambiguous = any(re.match(rf"\s+(?:or|ya)\s+{TOKEN}", clean[end:]) for _, end, _ in places)

    types = found or negated_types
    hazard = Hazard(
        location=places[0][2] if places else location_hint,
        hazard=types[0] if types else "unknown",
        passable_by_truck=cleared or not (blocking or avoid),
        severity=severity,
        description=clean,
        verification_status="reported_clear" if cleared else "unverified",
        location_found=bool(places),
        other_hazards=types[1:],
        other_locations=[p for _, _, p in places[1:]],
        language=language,
        report_timestamp=(now or datetime.now(UTC)).isoformat(timespec="seconds"),
        original_text=text,
    )
    uncertain = bool(UNCERTAIN.search(clean)) or "?" in clean
    return hazard, uncertain, conflicting, ambiguous, bool(VAGUE.search(clean))


def parse_locally(text: str, location_hint: str, now: datetime | None = None) -> Hazard:
    """Transparent offline extraction; output must always be reviewed."""
    return _assess(*_extract(text, location_hint, now))


def parse_with_llm(text: str, location_hint: str, now: datetime | None = None) -> Hazard:
    """Optional model extraction. Local uncertainty checks always still apply."""
    from openai import OpenAI

    prompt = (
        "Extract a road hazard from this field report. Return only JSON with keys location, hazard, passable_by_truck, severity. "
        f"hazard must be one of {list(HAZARD_TYPES)}. Severity must be low, medium, high, or critical. "
        "location must be copied exactly from the report, or be null if the report names none. "
        f"Report: {text!r}"
    )
    response = OpenAI().chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        messages=[{"role": "system", "content": "You extract logistics hazards. Never invent certainty."}, {"role": "user", "content": prompt}],
        response_format={"type": "json_object"}, temperature=0,
    )
    data = json.loads(response.choices[0].message.content or "{}")
    if not isinstance(data, dict):
        raise TypeError("model did not return a JSON object")

    hazard, uncertain, conflicting, ambiguous, vague = _extract(text, location_hint, now)
    hazard.method = "llm"
    # Accept a model location only if those words really are in the report.
    location = normalize(str(data.get("location") or ""))
    if location and re.search(rf"(?<!\w){re.escape(location)}(?!\w)", hazard.description, re.IGNORECASE):
        hazard.location, hazard.location_found = location, True
    if hazard.verification_status != "reported_clear":
        kind = str(data.get("hazard", "")).lower()
        if kind in HAZARD_PATTERNS:
            hazard.hazard = kind
        severity = str(data.get("severity", "")).lower()
        if severity in SEVERITIES:
            hazard.severity = severity
        # bool("false") is True, so compare the text instead.
        hazard.passable_by_truck = str(data.get("passable_by_truck", "false")).strip().lower() == "true"
    return _assess(hazard, uncertain, conflicting, ambiguous, vague)


# ---------------------------------------------------------------- routing policy


def routing_decision(hazard: Hazard, verified: bool) -> tuple[str | None, bool]:
    """Return (severity, passable) to apply to roads; severity None means no penalty.

    Only a dispatcher's verification can close a road or apply more than a medium penalty.
    """
    if hazard.verification_status == "reported_clear":
        return ("high", False) if verified else (None, True)
    if verified:
        return hazard.severity, hazard.passable_by_truck
    return ("low" if hazard.severity == "low" else "medium"), True


def dispatch_sms(hazard: Hazard, verified: bool, km: float, passes_point: bool) -> str:
    severity, _ = routing_decision(hazard, verified)
    kind = "road" if hazard.hazard == "unknown" else hazard.hazard
    if verified:
        lead = f"Avoid confirmed {kind} point."
    elif severity is None:
        lead = "UNVERIFIED report that the road is clear. No penalty applied."
    else:
        lead = f"UNVERIFIED {kind} report."
    route = f"Route STILL PASSES the reported point; {km:.1f} km." if passes_point else f"Use safety route; {km:.1f} km."
    return f"SAFEROUTE: {lead} {route} Confirm locally before movement."
