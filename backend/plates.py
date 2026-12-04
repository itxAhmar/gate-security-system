# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
plates.py
One place that knows what a Pakistani number plate looks like, so the AI
(OCR), the registration forms, the search box and the reports all agree.

Supported shapes (all stored in one canonical form with hyphens):
    LEA-4521      1-3 letters + 2-4 digits           (Punjab, Sindh, KPK, Balochistan, ICT ...)
    A-123         single-letter older series
    LEA-21-1234   2-3 letters + 2-digit year + 3-4 digits (newer Punjab / ICT style)
The province is NOT inferred from the plate (SRS 3.3: the province never decides entry);
it is an optional field that staff can fill in (FR-24).
"""
import re

PLATE_HINT = "Use a plate like LEA-4521, ABC-123 or LEA-21-1234 (letters, then digits)"

PROVINCES = ["", "Punjab", "Sindh", "Khyber Pakhtunkhwa", "Balochistan", "Islamabad (ICT)",
             "Azad Kashmir", "Gilgit-Baltistan", "Other"]

# visually similar characters, used when a letter is expected but a digit was read (and vice versa)
LETTER_FROM_DIGIT = {"0": "O", "1": "I", "2": "Z", "4": "A", "5": "S", "6": "G", "8": "B"}
DIGIT_FROM_LETTER = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2",
                     "A": "4", "S": "5", "G": "6", "B": "8"}


def clean(raw) -> str:
    """'  lea - 45 21 ' -> 'LEA4521'"""
    return re.sub(r"[^A-Za-z0-9]", "", str(raw or "")).upper()


def canonical(letters: str, digits: str) -> str:
    """Join the two parts in the standard form. 5-6 digits mean 'year + serial'."""
    if len(digits) >= 5:
        return f"{letters}-{digits[:2]}-{digits[2:]}"
    return f"{letters}-{digits}"


def is_valid_shape(letters: str, digits: str) -> bool:
    if not (1 <= len(letters) <= 3) or not letters.isalpha():
        return False
    if not digits.isdigit():
        return False
    n = len(digits)
    if 2 <= n <= 4:
        return True
    return 5 <= n <= 6 and len(letters) >= 2      # year format needs a normal 2-3 letter series


def normalize(raw):
    """Text typed by a person (or already clean) -> canonical plate, or None.
    Inside the digit part a typed O/I is read as 0/1 (nobody types a letter there on purpose)."""
    s = clean(raw)
    m = re.match(r"^([A-Z]{1,3})([0-9OI]{2,6})$", s)
    if not m:
        return None
    if not any(ch.isdigit() for ch in m.group(2)):
        return None                                   # 'ABC-OI' is not a plate
    letters, digits = m.group(1), m.group(2).replace("O", "0").replace("I", "1")
    if not is_valid_shape(letters, digits):
        return None
    return canonical(letters, digits)


def normalize_ocr(raw):
    """Raw OCR text -> canonical plate or None. Tries every legal letters/digits split and keeps the
    one that needs the FEWEST look-alike corrections, so an already clean read is never altered."""
    s = clean(raw)
    n = len(s)
    if n < 3 or n > 9:
        return None
    best = None   # (corrections, -letters, text)
    for k in (3, 2, 1):
        d = n - k
        if d < 2 or d > 6:
            continue
        letters, digits, fixes, ok = [], [], 0, True
        real_letters = real_digits = 0
        for ch in s[:k]:
            if ch.isalpha():
                letters.append(ch); real_letters += 1
            elif ch in LETTER_FROM_DIGIT:
                letters.append(LETTER_FROM_DIGIT[ch]); fixes += 1
            else:
                ok = False; break
        if not ok:
            continue
        for ch in s[k:]:
            if ch.isdigit():
                digits.append(ch); real_digits += 1
            elif ch in DIGIT_FROM_LETTER:
                digits.append(DIGIT_FROM_LETTER[ch]); fixes += 1
            else:
                ok = False; break
        if not ok:
            continue
        # Mostly-corrected text is noise ("HELLO", "1234567"), not a plate: most characters must be genuine.
        if real_letters < max(1, k - 1) or real_digits < (d + 1) // 2:
            continue
        L, D = "".join(letters), "".join(digits)
        if not is_valid_shape(L, D):
            continue
        cand = (fixes, -k, canonical(L, D))
        if best is None or cand < best:
            best = cand
    return best[2] if best else None


def search_key(q) -> str:
    """For partial plate search: 'lea-45' -> 'LEA45' (compared against the plate without hyphens)."""
    return clean(q)


def like_escape(s: str) -> str:
    """Escape SQL LIKE wildcards so a search for '_' or '%' is taken literally (use with ESCAPE '\\')."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
