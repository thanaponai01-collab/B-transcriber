"""The numeral rule of PUBLIC_SETS.md round 5: Thai digits to Arabic, then every digit run (commas inside it
dropped, a decimal point read as "จุด" followed by each digit) to Thai number words. Applied the same way to a
reference and to every hypothesis before scoring."""
import re
from pythainlp.util import num_to_thaiword

_THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
_RUN = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def _words(run: str) -> str:
    whole, _, frac = run.replace(",", "").partition(".")
    out = num_to_thaiword(int(whole))
    if frac:
        out += "จุด" + "".join(num_to_thaiword(int(d)) for d in frac)
    return out


def numerals_as_words(s: str) -> str:
    return _RUN.sub(lambda m: _words(m.group()), s.translate(_THAI_DIGITS))
