"""A gentle word when a customer swears at Asterisk (owner, 30 Dec 2026).
Pure rules, no database and no AI — used by features.chat_endpoint.

* DECIDED HERE, not by the model: the same message always gets the same
  answer, and the reminder's wording is ours, never improvised.
* NOBODY IS REFUSED HELP. "Where is my f***ing order" is an upset customer with
  a real question: they get the reminder AND the answer. Only a message that is
  nothing but abuse gets the reminder alone (and costs no AI call).
* SOFT, then a little firmer, then a person to talk to. Never a block.
* A FALSE ALARM IS WORSE THAN A MISS: telling a law student off for asking about
  a book on sexual offences would be an insult of our own. So words that are
  also ordinary, legal or a surname are left out on purpose: rape, sex, abuse,
  prostitution, "cum laude", Kamini, bastard ("bastard child" is in old statutes), Dick, Lund, Randi,
  MC / BC, kutta (we sell pet books), and criticism such as "useless" or
  "pathetic service", which a customer is entitled to say.
"""
from __future__ import annotations

import re

# Letters people swap to get past a filter: f*ck, sh!t, b1tch, a$$hole.
_ENGLISH = (
    r"f+(?:[u*@#v]+c*k+|c+k+)(?:s|ed|er|ers|in|ing|off|u|you)?", r"mother\s*-?\s*f[u*@#]*c*k\w*", r"(?:bull|horse)?sh[i1!*]+t(?:ty|s|head|hole)?",
    r"b[i1!*]+tch(?:es|y)?", r"a(?:ss|\$\$|\*\*)\s*-?\s*holes?", r"dick\s*heads?", r"c[u*]nts?", r"wtf", r"stfu", r"sluts?", r"wank(?:er|ers)", r"pricks?",
)
_HINDI = (
    r"chu+t[iy]+[aey]+(?:pa|panti)?", r"m[ao]+da+r\s*-?\s*ch[o0]+d\w*", r"b(?:e?h?en|ehan|hain)\s*-?\s*ch[o0]+d\w*", r"bh?[o0]s+d[iy]\s*-?\s*\w{0,4}",
    r"ga+ndu+", r"(?<!bullish )(?<!bearish )hara+mi+(?!\s+(?:pattern|candle|cross))", r"hara+m\s*-?\s*kh?or", r"kam[ie]+n(?:a|e|ey|ay)", r"la+[uvw]+d[au]+", r"lo+du+", r"jh?a+ntu?",
)
_DEVANAGARI = ("चूतिय", "चुतिय", "मादरचोद", "भेनचोद", "बहनचोद", "बहेनचोद", "भोसड़", "भोसड", "गांडू", "गाण्डू", "हरामी", "हरामखोर", "कमीने", "कमीना", "लौड़")
# Only when aimed at someone: "The Idiot" and "a stupid question of mine" are fine.
_AIMED = (
    r"(?:you(?:'re| are)?|u(?: r)?|ur|your|tum|tu|aap)\b[^.?!\n]{0,20}\b(?:idiots?|stupid|morons?|dumb|bewakoo?f|bevkoo?f|gadh[ae])",
    r"(?:stupid|idiot(?:ic)?|dumb|moronic|bloody)\s+(?:bot|ai|asterisk|robot|machine|company|people|fools?|idiots?)", r"shut\s*(?:the\s+\w+\s+)?up", r"go\s+to\s+hell",
)
_wrap = lambda xs: r"(?<![\w])(?:" + "|".join(xs) + r")(?![\w])"  # noqa: E731
_RX_EN, _RX_HI, _RX_AIM = (re.compile(_wrap(x), re.I) for x in (_ENGLISH, _HINDI, _AIMED))
_RX_DEV = re.compile(r"[\u0900-\u097F]*(?:" + "|".join(_DEVANAGARI) + r")[\u0900-\u097F]*")
_FILLER = set("""a an the you your u ur r are is am i me my we it its this that these those and or of to in on at for so very all just be go up off
bloody damn hell ai bot asterisk robot machine stupid idiot dumb hey hi hello man bro sir ye yeh tu tum tera teri tere ke ki ka ko hai ho h saale sale sala saala abe oye kya
get lost please oh ok okay such what with from again always really company people""".split())


def is_harsh(text: str) -> bool:
    t = text or ""
    return any(rx.search(t) for rx in (_RX_EN, _RX_HI, _RX_DEV, _RX_AIM))


def only_abuse(text: str) -> bool:
    """Nothing left to answer once the harsh words and small words are out."""
    t = text or ""
    for rx in (_RX_DEV, _RX_HI, _RX_EN, _RX_AIM):
        t = rx.sub(" ", t)
    return not [w for w in re.findall(r"[\w']+", t.lower()) if w not in _FILLER and len(w) > 1]


def _language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text or ""):
        return "hi"
    return "hinglish" if _RX_HI.search(text or "") else "en"


_NOTES = {
    "en": ("I understand this may be frustrating, and I do want to help. Could I kindly ask that we keep the language polite?",
           "A gentle reminder: please avoid harsh words here. I'm still happy to help you.",
           "I'd like to help, so please let us keep this respectful. If you would rather speak to a person, call +91 88003 37299 or write to info@oakbridge.in."),
    "hinglish": ("Main samajh sakta hoon ki aap pareshan hain, aur main madad karna chahta hoon. Kripya shaleen bhasha ka prayog karein.",
                 "Ek vinamra nivedan: kripya apshabdon ka prayog na karein. Main abhi bhi aapki madad ke liye yahan hoon.",
                 "Main madad karna chahta hoon, isliye kripya sammaan se baat karein. Kisi vyakti se baat karne ke liye +91 88003 37299 par call karein ya info@oakbridge.in par likhein."),
    "hi": ("मैं समझता हूँ कि आप परेशान हैं, और मैं मदद करना चाहता हूँ। कृपया शालीन भाषा का प्रयोग करें।",
           "एक विनम्र निवेदन: कृपया अपशब्दों का प्रयोग न करें। मैं अब भी आपकी मदद के लिए यहाँ हूँ।",
           "मैं मदद करना चाहता हूँ, इसलिए कृपया सम्मान से बात करें। किसी व्यक्ति से बात करने के लिए +91 88003 37299 पर कॉल करें या info@oakbridge.in पर लिखें।"),
}
_ASK = {"en": "How can I help you with our books, your order or the site?", "hinglish": "Bataiye, kitaabon, order ya website ke baare mein kya madad karoon?",
        "hi": "बताइए, किताबों, ऑर्डर या वेबसाइट के बारे में क्या मदद करूँ?"}


def note(message: str, earlier: list) -> str:
    """The reminder for this message, "" if it needs none. `earlier` = what the
    customer wrote before in this chat; each harsh one makes it a step firmer."""
    if not is_harsh(message):
        return ""
    return _NOTES[_language(message)][min(sum(1 for x in earlier or [] if is_harsh(x)), 2)]


def alone(message: str, earlier: list) -> str:
    """The whole answer to a message that is only abuse."""
    n = note(message, earlier)
    return n if "info@oakbridge.in" in n else f"{n} {_ASK[_language(message)]}"
