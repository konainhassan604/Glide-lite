"""Calling Glide by name. The recogniser may write the name in any script, so names are compared by sound."""

from __future__ import annotations

import re

SOUNDS = {"ا": "", "آ": "", "أ": "", "إ": "", "ع": "", "ء": "", "ئ": "", "ؤ": "", "و": "", "ی": "", "ي": "", "ے": "", "ى": "",
          "ہ": "h", "ھ": "h", "ه": "h", "ح": "h", "ة": "", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t", "ط": "t", "ث": "s", "س": "s",
          "ص": "s", "ش": "s", "ج": "j", "چ": "c", "خ": "k", "ک": "k", "ك": "k", "ق": "k", "گ": "g", "غ": "g", "د": "d", "ڈ": "d",
          "ذ": "z", "ز": "z", "ض": "z", "ظ": "z", "ژ": "z", "ر": "r", "ڑ": "r", "ف": "f", "ل": "l", "م": "m", "ن": "n", "ں": "n",
          "क": "k", "ख": "k", "ग": "g", "घ": "g", "च": "c", "छ": "c", "ज": "j", "झ": "j", "ट": "t", "ठ": "t", "त": "t", "थ": "t",
          "ड": "d", "ढ": "d", "द": "d", "ध": "d", "न": "n", "ण": "n", "प": "p", "फ": "f", "ब": "b", "भ": "b", "म": "m", "र": "r",
          "ल": "l", "व": "", "य": "", "श": "s", "ष": "s", "स": "s", "ह": "h", "ं": "n", "़": ""}
LATIN = [("ch", "c"), ("sh", "s"), ("kh", "k"), ("gh", "g"), ("ph", "f"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("x", "ks"), ("q", "k"), ("v", "")]


def sound(word: str) -> str:
    """Its consonants: "Noor", "نور" and "नूर" all give "nr"."""
    word = word.lower()
    for a, b in LATIN:
        word = word.replace(a, b)
    out = "".join(SOUNDS.get(c, c if c in "bcdfghjklmnprstz" else "") for c in word)
    return re.sub(r"(.)\1+", r"\1", out[:1] + out[1:].replace("h", ""))


def latin(word: str) -> str:
    """A Latin-script word the way it sounds, vowels included: "John", "Jon" and "Joan" give "jon"; "Noor", "Nur"
    and "Nour" give "nor"; "Jaan" gives "jan". Empty for words in other scripts."""
    word = re.sub(r"[^a-z]", "", word.lower())
    if not word or not word.isascii():
        return ""
    word = re.sub(r"(.)\1+", r"\1", word.replace("oa", "o").replace("ou", "o").replace("ee", "i"))
    word = word[:1] + word[1:].replace("h", "")
    return word.translate(str.maketrans("uey", "oii"))


def same(word: str, part: str) -> bool:
    """One spoken word is the name (or one word of it). In Latin script the vowels must agree too: a name heard
    all day from songs and videos ("jaan" for "John") must not set Glide off."""
    a, b = latin(word), latin(part)
    if a and b:
        return a == b
    return sound(word) == sound(part)


def usable(name: str) -> bool:
    """Names with fewer than two consonants sound like too many other words."""
    return len("".join(map(sound, name.split()))) >= 2


def called(text: str, name: str) -> str | None:
    """What was said besides the name, or None when the name was not used near the start or the end."""
    words, parts = text.split(), [sound(w) for w in name.split()]
    if not parts or not usable(name):
        return None
    size, total = len(parts), len(words)
    for i in [*range(0, min(3, total)), *range(max(3, total - size - 1), total)]:
        group = [re.sub(r"\W+", "", w) for w in words[i:i + size]]
        if len(group) == size and all(same(w, n) for w, n in zip(group, name.split())):
            return " ".join(words[:i] + words[i + size:]).strip(" ,.!?،۔")
    return None
