"""Turn a spoken transcript into a proposed Rental Buddy command.

This is a deterministic parser, not a model. Every field it produces is traced
to words the speaker actually said, and anything no rule claimed is handed back
in ``unread`` instead of being dropped. Nothing here performs an action: the
result is a proposal that the interface must show and the renter must confirm,
which is why ``needs_confirmation`` is a constant in the contract.

Why the server parses speech when ``parseBrief`` in the console already parses
typed text: dictation arrives as number *words*. "Thirty-five hundred a month"
and "at least six hundred square feet" carry no digits for a regular expression
to find, so the transcript is normalised here first. Typed briefs keep using the
client-side parser, which is already covered by its own captured cases.

Building names are resolved only against the packaged rental database. A name
the database does not contain returns zero matches and an ambiguity, because
moving the map to a building we hold no evidence for would be an invented fact.
"""

from __future__ import annotations

import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .config import rent_db_path

SCHEMA_VERSION = "rental-buddy-voice-1.0"

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {"hundred": 100, "thousand": 1000}

# Spoken amenity words mapped onto the layers the map actually has. A word that
# is not here is left in `unread` rather than guessed into the nearest layer.
_AMENITY_WORDS: dict[str, tuple[str, ...]] = {
    "transit": ("bus", "buses", "bus stop", "bus stops", "transit", "public transport"),
    "rail": ("mrt", "train", "trains", "station", "stations", "rail", "subway", "metro"),
    "grocery": ("grocery", "groceries", "supermarket", "supermarkets", "fairprice",
                "ntuc", "cold storage", "giant"),
    "restaurant": ("restaurant", "restaurants", "food", "eateries", "dining",
                   "hawker", "hawkers", "coffee shop", "cafes", "cafe"),
    "fitness": ("gym", "gyms", "fitness", "studio", "studios", "yoga", "pilates"),
    "school": ("school", "schools", "education", "primary school", "secondary school"),
}

_FOCUS_VERBS = r"(?:go to|take me to|fly to|show me|show|open|focus on|look at|navigate to)"

# Words that mean the phrase after a focus verb is a request for amenities
# rather than a building name.
_NOT_A_BUILDING = {
    "me", "the", "a", "an", "some", "all", "what", "whats", "everything",
    "nearby", "near", "around", "here", "there", "this", "that", "it",
    "places", "things", "options", "results", "properties", "buildings",
}


def _spoken_numbers_to_digits(text: str) -> str:
    """Rewrite spoken number runs as digits, leaving everything else alone.

    "thirty-five hundred" and "three thousand five hundred" both become 3500.
    The rewritten text is used only for numeric fields; building and workplace
    names are read from the original transcript, so "Marina One Residences"
    never becomes "Marina 1 Residences".
    """
    tokens = re.split(r"(\W+)", text.lower().replace("-", " "))
    output: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if not run:
            return
        total = 0
        current = 0
        seen = False
        for word in run:
            if word in _UNITS:
                current += _UNITS[word]
                seen = True
            elif word in _TENS:
                current += _TENS[word]
                seen = True
            elif word == "hundred":
                current = (current or 1) * 100
                seen = True
            elif word == "thousand":
                total += (current or 1) * 1000
                current = 0
                seen = True
        output.append(str(total + current) if seen else " ".join(run))
        output.append(" ")  # The separator consumed while the run was open.
        run.clear()

    for token in tokens:
        word = token.strip()
        if word in _UNITS or word in _TENS or word in _SCALES:
            run.append(word)
        elif word == "and" and run:
            # "three thousand and five hundred" — keep the run alive.
            continue
        elif not word:
            if not run:
                output.append(token)
        else:
            flush()
            output.append(token)
    flush()
    return "".join(output)


def _number(raw: str | None) -> int | None:
    """Read a digit run that may carry thousands separators."""
    if not raw:
        return None
    try:
        return int(float(str(raw).replace(",", "")))
    except ValueError:
        return None


def _rental_filters(numeric: str, source: str, ambiguities: list[dict[str, str]]) -> dict[str, Any]:
    """Read the five console parameters. A parameter not spoken stays None."""
    filters: dict[str, Any] = {
        "monthly_budget": None,
        "minimum_sqft": None,
        "bedrooms": None,
        "workplace": None,
        "maximum_commute_minutes": None,
    }

    # Size first: "600 square feet" would otherwise be read as a budget by the
    # bare-number branch of the budget rule.
    size = re.search(r"\b(\d[\d,]*)\s*(?:sq\s?ft|sqft|sf|square feet|square foot|square feats)\b", numeric)
    if size:
        value = _number(size.group(1))
        if value and value >= 50:
            filters["minimum_sqft"] = value
        else:
            ambiguities.append({"field": "minimum_sqft", "reason": "value_out_of_range",
                                "spoken": size.group(0)})

    budget = re.search(
        r"(?:s?\$|sgd)\s?(\d[\d,]*)|"
        r"\b(?:budget|under|below|up to|max(?:imum)?|around|about|spend)\s+(?:s?\$|sgd)?\s?(\d[\d,]*)|"
        r"\b(\d[\d,]*)\s*(?:dollars|bucks|a month|per month|monthly|/mo|pcm)\b",
        numeric,
    )
    if budget:
        raw = next((group for group in budget.groups() if group), None)
        value = _number(raw)
        if value and value >= 200:
            filters["monthly_budget"] = value
        elif value:
            ambiguities.append({"field": "monthly_budget", "reason": "value_out_of_range",
                                "spoken": budget.group(0)})

    bedrooms = re.search(r"\b(\d)\s?(?:br|bed|beds|bedroom|bedrooms)\b|\b(studio)\b", numeric)
    if bedrooms:
        if bedrooms.group(2):
            filters["bedrooms"] = 1
        else:
            value = int(bedrooms.group(1))
            if 1 <= value <= 4:
                filters["bedrooms"] = value
            else:
                ambiguities.append({"field": "bedrooms", "reason": "value_out_of_range",
                                    "spoken": bedrooms.group(0)})

    commute = re.search(r"\b(?:within\s+|under\s+|less than\s+)?(\d{1,3})\s*(?:min|mins|minute|minutes)\b", numeric)
    if commute:
        value = int(commute.group(1))
        if 5 <= value <= 180:
            filters["maximum_commute_minutes"] = value
        else:
            ambiguities.append({"field": "maximum_commute_minutes", "reason": "value_out_of_range",
                                "spoken": commute.group(0)})

    # Workplace comes from the original transcript so the name keeps its words.
    workplace = re.search(
        r"\b(?:near|close to|next to|beside|work(?:ing)?\s+(?:at|near|in)|commut(?:e|ing) to|office (?:at|in|near))\s+([^,.;]+)",
        source, re.IGNORECASE,
    )
    if workplace:
        name = _trim_place(workplace.group(1))
        if name and not _looks_like_amenity_request(name):
            filters["workplace"] = name

    return filters


def _trim_place(raw: str) -> str:
    name = raw.strip()
    # Cut a trailing constraint: "SGInnovate within twenty minutes".
    name = re.split(
        r"\s+(?:within|under|below|in|for|with|and|at least|no more than)\s+",
        name, maxsplit=1, flags=re.IGNORECASE,
    )[0]
    name = re.sub(r"[\s,.;]+$", "", name).strip()
    # A run of digits means "near" referred to a distance, not a place.
    if not name or name[0].isdigit() or len(name) > 60:
        return ""
    return name


def _looks_like_amenity_request(phrase: str) -> bool:
    words = [word for word in re.split(r"\W+", phrase.lower()) if word]
    if not words:
        return True
    for word in words:
        if word in _NOT_A_BUILDING:
            continue
        if any(word in variants for variants in _AMENITY_WORDS.values()):
            continue
        return False
    return True


def _amenity_layers(lower: str) -> list[str]:
    found: list[str] = []
    for layer, words in _AMENITY_WORDS.items():
        if any(re.search(rf"\b{re.escape(word)}\b", lower) for word in words):
            found.append(layer)
    return found


def _radius(numeric: str) -> int | None:
    match = re.search(r"\b(\d[\d,.]*)\s*(km|kilometre|kilometres|kilometer|kilometers|m|metre|metres|meter|meters)\b", numeric)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    metres = int(value * 1000) if match.group(2).startswith(("km", "kilo")) else int(value)
    return metres if 100 <= metres <= 5000 else None


def _building_query(source: str) -> str | None:
    match = re.search(rf"\b{_FOCUS_VERBS}\s+([^,.;?]+)", source, re.IGNORECASE)
    if not match:
        return None
    phrase = match.group(1).strip()
    # Drop a trailing amenity clause: "Marina One Residences and show groceries".
    phrase = re.split(
        r"\s+(?:and|then|also|plus|with)\s+", phrase, maxsplit=1, flags=re.IGNORECASE
    )[0]
    phrase = re.sub(
        r"\s+(?:nearby|near me|near here|around here|close by|around)\s*$", "", phrase, flags=re.IGNORECASE
    )
    phrase = _trim_place(phrase)
    if not phrase or _looks_like_amenity_request(phrase):
        return None
    return phrase


_CONNECTORS = {"AT", "THE", "OF", "AND", "ON", "IN"}


def _normalize_project(name: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", name.upper()).strip()


def _comparable(name: str) -> str:
    """Normalized form with connector words removed.

    A spoken "The Sail at Marina Bay" and the database's "THE SAIL @ MARINA BAY"
    are the same building, but the symbol is dropped by normalization while the
    spoken "at" survives. Removing connectors from both sides lets them meet.
    """
    tokens = [token for token in _normalize_project(name).split() if token not in _CONNECTORS]
    return " ".join(tokens)


def resolve_building(query: str, database: Path | None = None, limit: int = 5) -> list[dict[str, Any]]:
    """Match a spoken name against canonical projects in the rental database.

    Read-only, and it never returns a coordinate a model produced: the caller
    gets project names that exist in our own evidence, or nothing at all.
    """
    key = _comparable(query)
    if not key:
        return []
    target = database or rent_db_path()
    if not Path(target).exists():
        return []
    try:
        connection = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT DISTINCT project, normalized_project, district "
            "FROM project_unit_rent_estimates"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()

    tokens = [token for token in key.split() if len(token) > 1]
    exact: list[dict[str, Any]] = []
    prefix: list[dict[str, Any]] = []
    token_hits: list[dict[str, Any]] = []
    for row in rows:
        normalized = _comparable(row["normalized_project"] or row["project"] or "")
        if not normalized:
            continue
        entry = {
            "project": row["project"],
            "normalized_project": row["normalized_project"],
            "district": row["district"],
        }
        if normalized == key:
            exact.append({**entry, "match": "exact"})
        elif normalized.startswith(key) or key.startswith(normalized):
            prefix.append({**entry, "match": "prefix"})
        elif tokens and all(token in normalized.split() for token in tokens):
            token_hits.append({**entry, "match": "token"})

    if exact:
        return exact[:limit]
    return (prefix + token_hits)[:limit]


def interpret(
    transcript: str,
    request_id: str | None = None,
    transcription: dict[str, Any] | None = None,
    database: Path | None = None,
) -> dict[str, Any]:
    """Build the proposed command described by contracts/voice-brief.schema.json."""
    source = str(transcript or "").strip()
    lower = source.lower()
    numeric = _spoken_numbers_to_digits(source)
    ambiguities: list[dict[str, str]] = []

    intents: list[str] = []
    if re.search(r"\b(?:cancel|stop|never mind|nevermind|forget it)\b", lower):
        intents.append("cancel")

    filters = _rental_filters(numeric, source, ambiguities)
    if any(value is not None for value in filters.values()):
        intents.append("set_rental_brief")

    query = _building_query(source)
    matches: list[dict[str, Any]] = []
    if query:
        intents.append("focus_building")
        matches = resolve_building(query, database)
        if not matches:
            ambiguities.append({
                "field": "building_query", "reason": "no_match_in_rental_database", "spoken": query,
            })
        elif len(matches) > 1:
            ambiguities.append({
                "field": "building_query", "reason": "several_matches", "spoken": query,
            })

    layers = _amenity_layers(lower)
    if layers:
        intents.append("show_nearby")

    if re.search(r"\b(?:what do we know|explain|tell me about|why|what's the evidence|whats the evidence)\b", lower):
        intents.append("explain_selection")

    return {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id or uuid.uuid4().hex,
        "transcript": source,
        "transcription": transcription or {},
        "intents": intents,
        "building_query": query,
        "building_matches": matches,
        "amenity_layers": layers,
        "radius_m": _radius(numeric),
        "rental_filters": filters,
        "needs_confirmation": True,
        "ambiguities": ambiguities,
        "unread": _unread(source, filters, query if matches else None, layers),
    }


def _unread(source: str, filters: dict[str, Any], query: str | None, layers: list[str]) -> str:
    """Whatever no rule claimed, reported back rather than silently discarded."""
    remainder = source.lower()
    for word in (query or "").lower().split():
        remainder = remainder.replace(word, " ")
    if filters.get("workplace"):
        for word in str(filters["workplace"]).lower().split():
            remainder = remainder.replace(word, " ")
    for layer in layers:
        for variant in _AMENITY_WORDS[layer]:
            remainder = remainder.replace(variant, " ")
    remainder = re.sub(r"\b\d[\d,.]*\b", " ", _spoken_numbers_to_digits(remainder))
    remainder = re.sub(
        r"\b(?:go|to|take|me|fly|show|open|focus|on|look|at|navigate|near|close|next|beside|"
        r"around|within|under|below|budget|dollars|bucks|a|an|the|and|or|of|in|for|with|please|"
        r"i|want|need|needs|looking|least|most|more|than|min|mins|minute|minutes|sqft|sq|ft|square|feet|foot|"
        r"bed|beds|bedroom|bedrooms|br|studio|month|monthly|per|my|is|am|would|like|nearby|"
        r"km|kilometre|kilometres|metres|meters|m|show|whats|what|s)\b",
        " ", remainder,
    )
    remainder = re.sub(r"[^a-z0-9\s]", " ", remainder)
    return " ".join(remainder.split())


# --- Fact guard over a model proposal ----------------------------------------
#
# The Nosana node runs a language model, so it can read a spoken sentence more
# flexibly than the rules above. It can also produce a number nobody said. This
# guard is what makes the model safe to use: every field it proposes must be
# traceable to words in the transcript, and anything else is dropped and
# reported rather than shown to the renter as their own requirement.

_GUARD_FIELDS = (
    "monthly_budget",
    "minimum_sqft",
    "bedrooms",
    "workplace",
    "maximum_commute_minutes",
)


def verify_proposal(
    transcript: str,
    proposed: dict[str, Any],
    database: Path | None = None,
) -> dict[str, Any]:
    """Keep only the parts of a model's proposal the transcript actually supports.

    Returns the accepted fields, the rejections with reasons, and the layers and
    building the proposal asked for. A rejection is not a failure to hide: it is
    shown, because "the model tried to add something you did not say" is exactly
    what the guard exists to catch.
    """
    source = str(transcript or "")
    numeric = _spoken_numbers_to_digits(source)
    spoken_numbers = {int(value.replace(",", "")) for value in re.findall(r"\d[\d,]*", numeric)}
    lower = source.lower()

    accepted: dict[str, Any] = {field: None for field in _GUARD_FIELDS}
    rejected: list[dict[str, Any]] = []

    for field in _GUARD_FIELDS:
        value = (proposed or {}).get(field)
        if value is None:
            continue
        if field == "workplace":
            name = str(value).strip()
            # Every word of a proposed place must appear in what was said.
            words = [word for word in re.split(r"\W+", name.lower()) if word]
            if words and all(word in lower for word in words):
                accepted[field] = name
            else:
                rejected.append({"field": field, "value": value, "reason": "not_in_transcript"})
            continue

        number = _number(str(value)) if not isinstance(value, (int, float)) else int(value)
        if number is None:
            rejected.append({"field": field, "value": value, "reason": "not_a_number"})
            continue
        if number not in spoken_numbers:
            # The single most important rule here: a number the renter never
            # said cannot become part of their search.
            rejected.append({"field": field, "value": value, "reason": "number_not_spoken"})
            continue
        if field == "monthly_budget" and number < 200:
            rejected.append({"field": field, "value": value, "reason": "value_out_of_range"})
        elif field == "minimum_sqft" and number < 50:
            rejected.append({"field": field, "value": value, "reason": "value_out_of_range"})
        elif field == "bedrooms" and not 1 <= number <= 4:
            rejected.append({"field": field, "value": value, "reason": "value_out_of_range"})
        elif field == "maximum_commute_minutes" and not 5 <= number <= 180:
            rejected.append({"field": field, "value": value, "reason": "value_out_of_range"})
        else:
            accepted[field] = number

    layers: list[str] = []
    for layer in (proposed or {}).get("amenities") or []:
        name = str(layer).strip().lower()
        if name not in _AMENITY_WORDS:
            rejected.append({"field": "amenities", "value": layer, "reason": "unknown_layer"})
        elif not any(re.search(rf"\b{re.escape(word)}\b", lower) for word in _AMENITY_WORDS[name]):
            rejected.append({"field": "amenities", "value": layer, "reason": "not_in_transcript"})
        else:
            layers.append(name)

    matches: list[dict[str, Any]] = []
    building = (proposed or {}).get("building")
    if building:
        name = str(building).strip()
        words = [word for word in re.split(r"\W+", name.lower()) if word]
        if not words or not all(word in lower for word in words):
            rejected.append({"field": "building", "value": building, "reason": "not_in_transcript"})
        else:
            matches = resolve_building(name, database)
            if not matches:
                rejected.append({
                    "field": "building", "value": building,
                    "reason": "no_match_in_rental_database",
                })

    return {
        "accepted": accepted,
        "rejected": rejected,
        "amenity_layers": layers,
        "building_matches": matches,
    }


def merge_with_rules(transcript: str, proposal: dict[str, Any] | None,
                     database: Path | None = None) -> dict[str, Any]:
    """Combine a guarded model proposal with the deterministic parse.

    The rules run regardless, so a model that is slow, unreachable, or wrong
    never leaves the renter with nothing. Where the guard accepted a model field
    it wins, because the model reads loose phrasing better; everywhere else the
    rules stand. The result records which source supplied each field so the
    console can show it and the sponsor evidence can be checked.
    """
    command = interpret(transcript, database=database)
    guard = verify_proposal(transcript, proposal or {}, database)

    sources: dict[str, str] = {}
    for field in _GUARD_FIELDS:
        if guard["accepted"].get(field) is not None:
            command["rental_filters"][field] = guard["accepted"][field]
            sources[field] = "nosana"
        elif command["rental_filters"].get(field) is not None:
            sources[field] = "rules"

    if guard["amenity_layers"]:
        command["amenity_layers"] = sorted(set(command["amenity_layers"]) | set(guard["amenity_layers"]))
    if guard["building_matches"] and not command["building_matches"]:
        command["building_matches"] = guard["building_matches"]
        if "focus_building" not in command["intents"]:
            command["intents"].append("focus_building")

    if any(value is not None for value in command["rental_filters"].values()):
        if "set_rental_brief" not in command["intents"]:
            command["intents"].append("set_rental_brief")

    command["field_sources"] = sources
    command["model_rejections"] = guard["rejected"]
    return command
