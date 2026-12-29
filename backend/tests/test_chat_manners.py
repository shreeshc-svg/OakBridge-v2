"""Harsh words in Asterisk's chat: a soft reminder, help all the same, and no
false alarms on law, names or criticism (chat_manners.py).

Run: python backend/tests/test_chat_manners.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import chat_manners as M  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


print("-- caught --")
for s in ("where is my fucking order", "f*ck you", "what the FUCK", "this is bullshit", "sh!t service", "you b1tch", "a$$hole", "wtf is this", "motherfucker",
          "chutiya bot", "madarchod", "behen chod", "bhosdike", "gandu hai kya", "harami log", "kamine", "तू चूतिया है", "you are an idiot", "stupid bot", "shut up",
          "you're so dumb", "tum bewakoof ho", "fck off"):
    check(M.is_harsh(s), s)
print("-- left alone --")
for s in ("Do you have books on rape laws and sexual harassment?", "POSH Act, sexual offences and child abuse", "The Idiot by Dostoevsky", "Is there a book by Philip K Dick?",
          "Prof. Lund on contracts", "Randi Singh", "MC of Delhi rules, BC commission", "kutta aur billi pet care book", "your service is pathetic and useless", "this is a stupid question of mine, sorry",
          "Scunthorpe", "chutney recipes", "Shiitake", "assessment and assignment", "classic assistant", "Harappan history", "Kaminaka", "Dickens", "bitumen contracts", "prickly pear",
          "legitimacy of a bastard child in Hindu law", "Fukushima liability", "constitution of India", "hello", "", "Laudato si", "shutter upgrade", "जमानत के नियम", "damn good book", "Kamini Rao books", "jantar mantar",
          "How do I shut my account?", "Can you tell me your nonsense-free guide to GST", "magna cum laude", "bullish harami pattern in trading"):
    check(not M.is_harsh(s), s or "(empty)")
print("-- what is said --")
check(M.only_abuse("fuck you stupid bot") and M.only_abuse("tu chutiya hai") and M.only_abuse("shut up"), "nothing but abuse: the reminder alone")
check(not M.only_abuse("where is my fucking order") and not M.only_abuse("madarchod mera order kahan hai"), "a real question inside: it is answered too")
n = [M.note("wtf", h) for h in ([], ["fuck"], ["fuck", "shit"], ["fuck", "shit", "wtf", "hi"])]
check(len(set(n)) == 3 and n[2] == n[3] and "+91 88003 37299" in n[2] and "kindly" in n[0], "soft, then a reminder, then a person to call; never more")
check(M.note("hello", ["fuck"]) == "", "back to normal: no more reminders")
check("Kripya" in M.note("chutiya", []) and "कृपया" in M.note("चूतिया", []), "answered in the customer's own language")
check(not any(M.is_harsh(x) for v in M._NOTES.values() for x in v), "the reminders themselves are clean")
check(M.alone("shut up", []).endswith("?") and M.alone("wtf", ["shit", "shit"]).endswith("info@oakbridge.in."), "alone, it still offers help")
f = open(os.path.join(os.path.dirname(HERE), "features.py"), encoding="utf-8").read()
ep = f[f.index("async def chat_endpoint("):]
check(ep.index("_INJECTION_RE.search") < ep.index("chat_manners.note(") < ep.index("await llm_chat("), "after the misuse check, before any AI call")
check(ep.index("_PROMPT_LEAK_MARKERS") < ep.index('f"{manners}'), "added after the answer has been checked")
print("\nALL PASSED" if not failed else f"\n{failed} check(s) failed")
sys.exit(1 if failed else 0)
