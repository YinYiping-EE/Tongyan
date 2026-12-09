"""Recognize explicitly ordered project preferences in the same text used for semantic ranking."""
import re
from unicodedata import normalize

from .model_gateway import redact


PRIMARY = re.compile(r"(?<!不)(?:更?偏好|更喜欢|优先考虑|优先找|首选)|\b(?:prefer|first choice is)\b", re.I)
ALTERNATIVE = re.compile(
    r"[,，。;；]\s*|\.(?=\s|$)|\bbut\b|但(?:是|也)?|不过|备选(?:是|为)?|其次(?:是|为)?|\b(?:alternatively|as a fallback)\b",
    re.I,
)
ACCEPTABLE = re.compile(
    r"也(?:可以|能接受|愿意|行|没问题)|备选|其次|\b(?:also (?:fine|welcome|okay|ok)|fine too|alternatively|fallback|open to)\b",
    re.I,
)
NEGATED = re.compile(r"不(?:想|考虑|接受|做)|(?:排除|不要|不做)|\b(?:not interested|don't want|no)\b", re.I)

# Common equivalent terms for the deterministic preview. The semantic path still uses the full description.
TOPICS = (
    (r"(?<![A-Za-z0-9_])python(?![A-Za-z0-9_])", r"\mpython\M"),
    (r"计算机视觉|图像识别|computer vision|image classification",
     r"计算机视觉|图像识别|图像分类|computer vision|image (classification|recognition)"),
    (r"嵌入式|单片机|\bembedded(?: systems?)?\b", r"^hardware |嵌入式|单片机|embedded"),
    (r"数据采集|数据收集|data collection", r"数据采集|数据收集|采集数据|data collection|collect (the )?data"),
    (r"前端|front[ -]?end", r"前端|front[ -]?end"),
    (r"后端|back[ -]?end", r"后端|back[ -]?end"),
)


def ranked_topics(description):
    """Return ordered (tier, label, catalog pattern) matches explicitly stated by the user."""
    description = redact(normalize("NFKC", description))
    primary = PRIMARY.search(description)
    if not primary or re.search(r"\b(?:don't|do not|never)\s*$", description[:primary.start()], re.I):
        return []
    tail = description[primary.end():]
    separator = ALTERNATIVE.search(tail)
    preferred = tail[:separator.start()] if separator else tail
    remaining = tail[separator.start():] if separator else ""
    fallback = ""
    for clause in re.split(r"[。.!?！？;；]", remaining):
        if ACCEPTABLE.search(clause):
            fallback = clause
            break

    found = {}
    for tier, phrase in ((2, preferred), (1, fallback)):
        if NEGATED.search(phrase):
            continue
        for user_pattern, catalog_pattern in TOPICS:
            match = re.search(user_pattern, phrase, re.I)
            if match:
                found.setdefault(catalog_pattern, {"tier": tier, "label": match[0], "pattern": catalog_pattern})
    return list(found.values())
