"""Very common requests that need no AI, in English, Urdu, Hindi and Roman Urdu. Only whole phrases match:
"notepad kholo" is instant, "notepad kholo aur list likho" goes to Claude."""

from __future__ import annotations

import re

STOP = {"stop", "stop it", "stop karo", "stop kar do", "cancel", "ruko", "ruk jao", "ruk jaao", "rukho", "bas", "bas karo",
        "bus karo", "roko", "chup", "chup karo", "chup ho jao", "band karo", "khamosh",
        "رکو", "رک جاؤ", "رک جاو", "رک جائو", "روکو", "رکیے", "بس", "بس کرو", "سٹاپ", "اسٹاپ", "سٹاپ کرو", "اسٹاپ کرو",
        "چپ", "چپ کرو", "چپ ہو جاؤ", "چپ ہو جاو", "بند کرو", "خاموش",
        "रुको", "रुक जाओ", "रोको", "रुकिए", "बस", "बस करो", "स्टॉप", "स्टॉप करो", "चुप", "चुप करो", "चुप हो जाओ", "बंद करो"}
SAME = {"سٹاپ": "stop", "اسٹاپ": "stop", "स्टॉप": "stop"}
QUIET = {"stop listening", "sunna band karo", "sunna band kar do", "سننا بند کرو", "سننا بند کر دو", "सुनना बंद करो", "सुनना बंद कर दो"}
DO = r"(?: (?:karo|kar do|kardo|kijiye|jao|jaao|کرو|کر دو|کیجیے|جاؤ|करो|कर दो|कीजिए|जाओ))?"
SCROLL = r"(?:scroll|اسکرول|سکرول|स्क्रॉल)"
DOWN = r"(?:down|neeche|neechay|niche|nichay|نیچے|नीचे)"
UP = r"(?:up|upar|ooper|oopar|uper|اوپر|ऊपर)"
OPEN = r"(?:kholo|khol do|kholdo|kholiye|open karo|open kar do|کھولو|کھول دو|کھولیں|اوپن کرو|खोलो|खोल दो|खोलिए|ओपन करो)"
NAMES = {"یوٹیوب": "youtube", "یو ٹیوب": "youtube", "यूट्यूब": "youtube", "گوگل": "google", "गूगल": "google",
         "جی میل": "gmail", "जीमेल": "gmail", "فیس بک": "facebook", "फेसबुक": "facebook", "نوٹ پیڈ": "notepad",
         "नोटपैड": "notepad", "کروم": "google chrome", "क्रोम": "google chrome", "chrome": "google chrome",
         "کیلکولیٹر": "calculator", "कैलकुलेटर": "calculator", "ورڈ": "word", "वर्ड": "word", "ایکسل": "excel",
         "एक्सेल": "excel", "واٹس ایپ": "whatsapp", "واٹس اپ": "whatsapp", "व्हाट्सएप": "whatsapp", "व्हाट्सऐप": "whatsapp"}
SITES = {"youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
         "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
         "linkedin": "https://www.linkedin.com", "chatgpt": "https://chatgpt.com", "github": "https://github.com"}


def clean(text: str) -> str:
    text = re.sub(r"[.,!?؟۔।،'\"]+", " ", text.lower())
    text = re.sub(r"^(?:please|zara|ab|acha|ok|okay|ذرا|اب|اچھا|ज़रा|अब|अच्छा) ", "", " ".join(text.split()))
    return re.sub(r" (?:please|plz|پلیز|प्लीज़)$", "", text)


def is_stop(text: str) -> bool:
    return clean(text) in STOP


def ends_stop(text: str) -> list[str]:
    """The words of a "stop" at the end of what was heard, as said over a reply that is being read aloud."""
    words = clean(text).split()
    for n in (3, 2, 1):
        if len(words) >= n and " ".join(words[-n:]) in STOP:
            return words[-n:]
    return []


def is_quiet(text: str) -> bool:
    return clean(text) in QUIET


def match(text: str, apps: dict[str, str]) -> list[dict] | None:
    """Steps to run now, or None when Claude should handle it."""
    t = clean(text)
    for words, direction in ((DOWN, "down"), (UP, "up")):
        if re.fullmatch(rf"{SCROLL} {words}{DO}|{words} {SCROLL}{DO}|{words} (?:karo|jao|کرو|جاؤ|करो|जाओ)", t):
            return [{"do": "scroll", "direction": direction, "amount": 5}]
    m = re.fullmatch(rf"open (.+)|(.+?) (?:ko |کو |को )?{OPEN}", t)
    if m:
        name = (m[1] or m[2]).strip()
        name = NAMES.get(name, name)
        if name in SITES:
            return [{"do": "open", "text": SITES[name]}]
        app = next((a for a in apps if a.lower() == name), None)
        if app:
            return [{"do": "open", "text": app}]
    return None


VOL = r"(?:the )?(?:volume|sound|awaz|aawaz|awaaz|آواز|والیوم|आवाज़|आवाज|वॉल्यूम)"
MORE = (r"(?:up|barhao|badhao|barha do|badha do|tez karo|tez kar do|zyada karo|ooncha karo|بڑھاؤ|بڑھا دو|تیز کرو|تیز کر دو|"
        r"زیادہ کرو|اونچی کرو|बढ़ाओ|बढ़ा दो|तेज़ करो|तेज करो|ज़्यादा करो)")
LESS = (r"(?:down|kam karo|kam kar do|ghatao|dheemi karo|dheema karo|halki karo|کم کرو|کم کر دو|دھیمی کرو|ہلکی کرو|"
        r"कम करो|कम कर दो|धीमी करो)")
MUTE = (r"(?:mute|mute karo|mute kar do|mute (?:the )?(?:volume|sound)|"
        rf"{VOL} (?:band karo|band kar do|بند کرو|بند کر دو|बंद करो|बंद कर दो)|میوٹ کرو|म्यूट करो)")
UNMUTE = (r"(?:unmute|unmute karo|unmute kar do|unmute (?:the )?(?:volume|sound)|"
          rf"{VOL} (?:khol do|kholo|wapas lao|on karo|کھول دو|کھولو|खोल दो|खोलो)|ان میوٹ کرو|अनम्यूट करो)")
SHOT = r"(?:take )?(?:a )?(?:screenshot|screen shot|اسکرین شاٹ|سکرین شاٹ|स्क्रीनशॉट)(?: (?:lo|le lo|lelo|lena|le do|لو|لے لو|लो|ले लो))?"
LOCK = (r"(?:lock (?:the )?(?:screen|pc|computer|laptop)|(?:screen|pc|computer|laptop|سکرین|اسکرین|پی سی|कंप्यूटर|पीसी) "
        r"(?:lock karo|lock kar do|لاک کرو|لاک کر دو|लॉक करो|लॉक कर दो)|lock karo|lock kar do|لاک کرو|لاک کر دو|लॉक करो)")
CLOSE = r"(?:band karo|band kar do|close karo|close kar do|بند کرو|بند کر دو|बंद करो|बंद कर दो)"
NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60,
           "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "panch": 5, "paanch": 5, "chhe": 6, "che": 6, "saat": 7,
           "aath": 8, "nau": 9, "das": 10, "pandrah": 15, "bees": 20, "tees": 30, "chalees": 40, "pachas": 50,
           "ایک": 1, "دو": 2, "تین": 3, "چار": 4, "پانچ": 5, "چھ": 6, "سات": 7, "آٹھ": 8, "نو": 9, "دس": 10, "پندرہ": 15,
           "بیس": 20, "تیس": 30, "चालीस": 40, "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7,
           "आठ": 8, "नौ": 9, "दस": 10, "पंद्रह": 15, "बीस": 20, "तीस": 30}
UNITS = {1: r"seconds?|secs?|sekand|سیکنڈ|सेकंड", 60: r"minutes?|mins?|minat|منٹ|मिनट", 3600: r"hours?|hrs?|ghant[ae]|ghanton|گھنٹ[ےہا]|گھنٹوں|घंट[ेा]"}
COUNT = "|".join(sorted(map(re.escape, NUMBERS), key=len, reverse=True))
HALF = r"half an hour|aadha ghanta|adha ghanta|آدھا گھنٹہ|आधा घंटा"
NUM = rf"(?:\d+|{COUNT}) ?"
SEP = r",? (?:and |aur |اور |और )?"
HOURS, MINUTES, SECONDS = (rf"{NUM}(?:{UNITS[size]})" for size in (3600, 60, 1))
AND_A_HALF = r"(?: and a half| aur aadha)?"
DUR = (rf"(?:{HOURS}{AND_A_HALF}(?:{SEP}{MINUTES})?(?:{SEP}{SECONDS})?|{MINUTES}(?:{SEP}{SECONDS})?|{SECONDS}|{HALF}|"
       rf"an hour and a half|(?:a|an|one|ek) hour)")
AFTER = r"(?:baad|bad|mein|main|بعد|میں|बाद|में)"
YAAD = (r"(?:mujhe |مجھے |मुझे )?(?:yaad|yad|یاد|याद) (?:dilana|dilao|dila dena|dila do|karana|kara dena|دلانا|دلاؤ|دلا دینا|دلا دو|"
        r"کرانا|दिलाना|दिलाओ|दिला देना|दिला दो)")
TIMER = r"(?:timer|ٹائمر|टाइमर)"
SET = r"(?:lagao|laga do|set karo|set kar do|start karo|chalao|لگاؤ|لگا دو|लगाओ|लगा दो)"
CANCEL_WORDS = r"(?:cancel karo|cancel kar do|hatao|hata do|band karo|ختم کرو|ہٹا دو|हटा दो|बंद करो)"
CANCEL_TIMER = rf"(?:cancel (?:all )?(?:the |my )?timers?|(?:sab )?(?:timers?|ٹائمر|टाइमर) {CANCEL_WORDS})"
CANCEL_REMIND = rf"(?:cancel (?:all )?(?:the |my )?reminders?|(?:sab )?(?:reminders?|ریمائنڈر|रिमाइंडर) {CANCEL_WORDS})"
CANCEL_ALL = r"(?:cancel (?:all )?(?:the |my )?(?:reminders and timers|timers and reminders)|cancel everything)"
FRACTION = (r"(?:sa+r?d?h?(?:e|ay|ey)|sa+rhe|sarhay|sadhay|pau?n(?:e|ay|ey)|pone|sawa+|sava+|ساڑھے|پونے|سوا|साढ़े|साढे|पौने|सवा)")


def seconds(text: str) -> int:
    """'10 minutes', 'do ghante', '1 hour 30 minutes', 'an hour and a half', 'آدھا گھنٹہ' → seconds."""
    if re.fullmatch(HALF, text):
        return 1800
    if re.fullmatch(r"an hour and a half", text):
        return 5400
    total = 1800 if re.search(r" and a half| aur aadha", text) else 0
    for m in re.finditer(rf"(\d+|{COUNT}) ?({'|'.join(UNITS.values())})(?!\w)", text):
        n = int(m[1]) if m[1].isdigit() else NUMBERS[m[1]]
        total += n * next(size for size, unit in UNITS.items() if re.fullmatch(unit, m[2]))
    return total


def local(text: str) -> tuple | None:
    """Things done on this PC without the mouse or Claude: ("volume", "up"|"down"|"mute"), ("screenshot",), ("lock",),
    ("remind", seconds, what), ("timer", seconds), ("cancel",). None when this is not one of them."""
    t = clean(text)
    little = r"(?:(?:thora|thoda|thori|thodi|zara|a bit|a little|تھوڑا|تھوڑی|ذرا|थोड़ा|थोड़ी|ज़रा) )?"
    if re.fullmatch(rf"{VOL} {little}{MORE}{DO}|turn (?:up {VOL}|{VOL} up)|louder|{little}louder", t):
        return ("volume", "up")
    if re.fullmatch(rf"{VOL} {little}{LESS}{DO}|turn (?:down {VOL}|{VOL} down)|quieter|{little}quieter", t):
        return ("volume", "down")
    if re.fullmatch(MUTE, t):
        return ("volume", "mute")
    if re.fullmatch(UNMUTE, t):
        return ("volume", "unmute")
    if re.fullmatch(SHOT, t):
        return ("screenshot",)
    if re.fullmatch(LOCK, t):
        return ("lock",)
    if re.fullmatch(CANCEL_ALL, t):
        return ("cancel", "all")
    if re.fullmatch(CANCEL_TIMER, t):
        return ("cancel", "timer")
    if re.fullmatch(CANCEL_REMIND, t):
        return ("cancel", "remind")
    patterns = [
        rf"remind me (?:in|after) ({DUR})()",
        rf"remind me (?:to|that|about) (.+?) (?:in|after) ({DUR})",
        rf"remind me (?:in|after) ({DUR})( to| that| about)? (.+)",
        rf"({DUR}) {AFTER} {YAAD}(?: (?:ke|ki|kay|کہ|कि))?(?: (.+))?",
        rf"(.+?) (?:ke liye |ka |کے لیے |के लिए )?({DUR}) {AFTER} {YAAD}",
    ]
    for i, p in enumerate(patterns):
        m = re.fullmatch(p, t)
        if m:
            joined = i == 2 and bool(m[2])
            dur, what = (m[2], m[1]) if i in (1, 4) else (m[1], m[3]) if i == 2 else (m[1], m[2] or "")
            what = re.sub(r"^(?:mujhe|mujhay|مجھے|मुझे)\s*", "", what.strip())
            s = seconds(dur)
            what = re.sub(r",? or so$", "", what)
            bad = re.match(rf",? ?(?:and|aur|اور|और)(?: |$)|,? ?(?:or|ya|یا|या) (?:\d+|{COUNT}|{DUR})|(?:\d+|{COUNT})$|{DUR}", what) or \
                re.search(rf"(?:^| )(?:in|after) {DUR}|{DUR} {AFTER}|(?:^| ){FRACTION}$", what) or \
                (i == 2 and what and not joined and re.search(r"(?:^| )(?!1 |one |a |an )(?:\d+|\w+) ?(?:second|minute|hour)$", dur))
            if 0 < s <= 86400 and not bad:
                return ("remind", s, what)
    m = re.fullmatch(rf"(?:set |start )?(?:a )?{TIMER} (?:for |of )?({DUR})|(?:set |start )?(?:a )?({DUR}) {TIMER}"
                     rf"|({DUR}) (?:ka |کا |का )?{TIMER}(?: {SET})?|{TIMER} {SET} ({DUR})", t)
    if m:
        s = seconds(next(g for g in m.groups() if g))
        if 0 < s <= 86400:
            return ("timer", s)
    return None


def close(text: str, apps: dict[str, str]) -> list[dict] | None:
    """'close notepad', 'youtube band karo': the window is closed through the usual checks (closing asks first)."""
    m = re.fullmatch(rf"close (.+)|(.+?) (?:ko |کو |को )?{CLOSE}", clean(text))
    if not m:
        return None
    name = NAMES.get((m[1] or m[2]).strip(), (m[1] or m[2]).strip())
    if name in SITES and name != "google":
        return [{"do": "focus", "text": f"=site:{name}"}, {"do": "press", "keys": "ctrl+w", "risky": f"closes the {name} tab"}]
    app = next((a for a in apps if a.lower() == name), None)
    if app:
        return [{"do": "focus", "text": f"=app:{app}"}, {"do": "press", "keys": "alt+f4", "risky": f"closes {app}"}]
    return None


RUN = r"(?:run|start|chalao|chala do|shuru karo|چلاؤ|چلا دو|شروع کرو|चलाओ|चला दो|शुरू करो)"


def routine(text: str, routines: list[dict]) -> dict | None:
    """A routine is said by its name alone, or with "run" or "chalao"."""
    t = clean(text)
    for r in routines:
        name = clean(str(r.get("name", "")))
        if name and r.get("steps") and re.fullmatch(rf"(?:{RUN} )?(?:the )?{re.escape(name)}(?: routine)?(?: {RUN})?", t):
            return r
    return None
