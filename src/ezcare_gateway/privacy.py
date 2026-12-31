"""Deterministic local recognizers. A masked record retains its original sensitivity."""

import json
import re
import unicodedata
from dataclasses import dataclass

FLAGS = re.IGNORECASE | re.MULTILINE


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    kind: str


def _normalized(text):
    result, indices = [], []
    for index, char in enumerate(text):
        for value in unicodedata.normalize("NFKC", char):
            if unicodedata.category(value) == "Cf":
                continue
            digit = unicodedata.decimal(value, None)
            result.append(str(digit) if digit is not None else value)
            indices.append(index)
    return "".join(result), indices


def _field(label, value):
    return re.compile(rf"(?<!\w)(?:{label})[ \t]*[:=][ \t]*(?P<value>{value})", FLAGS)


LINE = r"[^\n\r;|]{2,120}?(?= {2,}|[\n\r;|]|$)"
CODE = r"[A-Z0-9][A-Z0-9./ -]{1,48}?(?= {2,}|[\n\r;|,]|$)"
LAB_UNIT = re.compile(r"^\s*(?:cells|copies|cfu|iu|miu|mg|mmol|g|ng|pg)\s*/", FLAGS)
PATTERNS = (
    ("PATIENT_NAME", _field(r"(?:patient|member|beneficiary)\s*(?:full\s*)?name|name of patient|"
                           r"रोगी का नाम|मरीज़ का नाम|मरीज का नाम|நோயாளியின் பெயர்|நோயாளி பெயர்", LINE)),
    ("PATIENT_NAME", re.compile(r"\bmy name is (?P<value>[A-Z][A-Za-z'-]{1,24}(?: +[A-Z][A-Za-z'-]{1,24}){0,3})\b")),
    ("DATE_OF_BIRTH", _field(r"date of birth|d\.?o\.?b\.?|birth date|जन्म तिथि|जन्म दिनांक|பிறந்த தேதி", LINE)),
    ("ADDRESS", _field(r"(?:home |residential |patient |mailing )?address|पता|முகவரி", LINE)),
    ("ADDRESS", re.compile(r"\b(?:i live at|my home address is|my address is) (?P<value>[^\n;|]{4,100})", FLAGS)),
    ("PATIENT_ID", _field(r"uhid|mrn|patient\s*(?:id|no\.?|number)|registration\s*(?:id|no\.?|number)|"
                          r"hospital id|रोगी आईडी|मरीज आईडी|நோயாளி எண்", CODE)),
    ("REPORT_ID", _field(r"(?:report|sample|specimen|accession|bar\s*code|qr\s*code)\s*(?:id|no\.?|number|value)?", CODE)),
    ("INSURANCE_ID", _field(r"(?:insurance|policy|membership)\s*(?:id|no\.?|number)", CODE)),
    ("GOVERNMENT_ID", _field(r"aadhaar|aadhar|आधार|ஆதார்|pan(?: number)?|passport(?: number)?|"
                             r"government\s*id|voter id|driving licen[cs]e", CODE)),
    ("GOVERNMENT_ID", re.compile(r"(?<![\w./])(?P<value>[2-9]\d{3}[- ]\d{4}[- ]\d{4})(?![\w./])")),
    ("EMAIL_ADDRESS", re.compile(
        r"(?<![\w.+-])(?P<value>[\w.+-]+\s*(?:@|\[at\]|\(at\)|\bat\b)\s*[\w-]+"
        r"(?:\s*(?:\.|\[dot\]|\(dot\)|\bdot\b)\s*[\w-]+)*"
        r"\s*(?:\.|\[dot\]|\(dot\)|\bdot\b)\s*[a-z]{2,24})(?![\w.-])", FLAGS)),
    ("PHONE_NUMBER", _field(r"(?:patient |mobile |contact )?(?:phone|mobile|telephone|contact number)|"
                            r"फ़ोन|फोन|मोबाइल|தொலைபேசி|கைபேசி", r"(?:\+?\d[ .()\-]?){7,15}")),
    ("PHONE_NUMBER", re.compile(r"(?<![\w./])(?P<value>(?:\+91[- .]?)?[6-9]\d{4}[- .]?\d{5})(?![\w./])")),
    ("PRECISE_LOCATION", re.compile(
        r"(?<!\w)(?P<value>[+-]?\d{1,2}\.\d{3,}\s*,\s*[+-]?\d{1,3}\.\d{3,})(?![\w.])")),
    ("PAYMENT_INFO", _field(r"card\s*(?:number|no\.?)|account\s*(?:number|no\.?)|upi\s*id|"
                           r"transaction\s*(?:id|reference)|ifsc|cvv", CODE)),
    ("CREDENTIAL", _field(r"password|passcode|otp|api[ _-]?key|access[ _-]?token|client[ _-]?secret|"
                          r"पासवर्ड|கடவுச்சொல்", r"[^\s;|,]{1,160}")),
    ("CREDENTIAL", re.compile(r"\b(?:bearer\s+|(?=gsk_))(?P<value>[A-Za-z0-9._~-]{12,200})\b", FLAGS)),
)

PRIVATE_HEALTH = re.compile(
    r"\b(?:my|our|their|this patient.s)\b.{0,42}\b(?:report\w*|result\w*|reading\w*|symptom\w*|"
    r"prescription\w*|medications?|records?|chart|lab values?|diagnosis|appointment|allergies|"
    r"blood pressure|blood sugar|health history)\b|\b(?:i|my child|my parent)\s+(?:have|has|had|feel|take|"
    r"was diagnosed|am experiencing)\b|\b(?:anonymi[sz]ed|de[ -]?identified)\b.{0,65}"
    r"\b(?:patient|clinical case|record|case history|lab report)\b"
    r"|\b(?:the|a|one|that) patient(?:'s)?\b.{0,45}\b(?:medical record|chart|lab results?|"
    r"reported symptoms|prescribed|was diagnosed)\b|\[PATIENT_(?:NAME|ID)\]"
    r"|(?:मेरा|मेरी|मेरे|मुझे).{0,40}(?:रिपोर्ट|बुखार|दवा|खून)"
    r"|(?:என்|எனக்கு).{0,40}(?:அறிக்கை|காய்ச்சல்|மருந்து|இரத்த)",
    FLAGS,
)


def detect(text, *, names=()):
    normalized, indices = _normalized(text)
    found = []
    for kind, pattern in PATTERNS:
        for match in pattern.finditer(normalized):
            start, end = match.span("value")
            if kind in {"PHONE_NUMBER", "GOVERNMENT_ID"} and LAB_UNIT.match(normalized[end:]):
                continue
            found.append(Match(indices[start], indices[end - 1] + 1, kind))
    for name in names:
        name, _ = _normalized(name.strip())
        if len(name) >= 4:
            for item in re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", normalized, FLAGS):
                found.append(Match(indices[item.start()], indices[item.end() - 1] + 1, "PATIENT_NAME"))
    # Preserve the earlier labeled field when two recognizers cover the same span.
    ordered = sorted(found, key=lambda item: (item.start, -item.end))
    result = []
    for item in ordered:
        if not result or item.start >= result[-1].end:
            result.append(item)
        elif item.end > result[-1].end:
            previous = result.pop()
            result.append(Match(previous.start, item.end, previous.kind))
    return tuple(result)


def private_text(text):
    return bool(detect(text) or PRIVATE_HEALTH.search(_normalized(text)[0]))


def mask(text, *, names=()):
    matches = detect(text, names=names)
    if not matches:
        return text
    pieces = []
    start = 0
    for match in matches:
        pieces.extend((text[start:match.start], f"[{match.kind}]"))
        start = match.end
    return "".join((*pieces, text[start:]))


def minimize_content(text, *, names=()):
    """Apply recognizers to JSON values as well as plain prompts."""
    if not text.lstrip().startswith(("{", "[")):
        return mask(text, names=names)
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return mask(text, names=names)

    def minimize(item):
        if isinstance(item, str):
            return mask(item, names=names)
        if isinstance(item, list):
            return [minimize(child) for child in item]
        if isinstance(item, dict):
            return {key: minimize(child) for key, child in item.items()}
        return item

    return json.dumps(minimize(value), ensure_ascii=False)
