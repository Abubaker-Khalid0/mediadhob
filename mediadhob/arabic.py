"""Keep Arabic titles readable and searchable in the terminal interface."""

import re
import unicodedata

ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
ALEF_RE = re.compile(r"[إأآٱ]")
RLI = "\u2067"
PDI = "\u2069"


def has_arabic(text):
    return bool(ARABIC_RE.search(str(text or "")))


def normalize_search(text):
    value = unicodedata.normalize("NFKC", str(text or "")).casefold().strip()
    value = TASHKEEL_RE.sub("", value)
    value = ALEF_RE.sub("ا", value)
    value = value.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return value


def isolate(text):
    """Wrap Arabic runs so mixed Arabic/English lines keep the right direction."""
    value = str(text or "")
    if not has_arabic(value):
        return value
    if value.startswith(RLI) and value.endswith(PDI):
        return value
    return f"{RLI}{value}{PDI}"


def display_text(text, fallback=""):
    value = str(text or "").strip() or str(fallback or "")
    return isolate(value)
