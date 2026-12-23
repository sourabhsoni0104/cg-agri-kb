"""Legacy Devanagari font text layers -> Unicode.

Many Chhattisgarh and IMD documents were typeset in Kruti Dev, a pre Unicode
font that draws Devanagari glyphs on ASCII code points. The PDF then carries a
perfectly extractable text layer that reads `fdlkuksa dks lykg` instead of
`किसानों को सलाह`. A character count router sees a healthy digital PDF; a
language model sees nonsense.

Two remedies exist: OCR the rendered page, or convert the code points back.
Conversion is exact where the mapping is known, costs milliseconds, and keeps
digits that OCR misreads (docs/pipeline/challenge.md measures both). This module
implements the widely used Kruti Dev 010 mapping, plus the two reordering
rules the font needs:

  - the short i matra (ि, typed 'f') is stored BEFORE its consonant cluster
  - the reph (र्, typed 'Z') is stored AFTER the syllable it belongs to

Detection is deliberately conservative: a page is only called Kruti Dev when
its most frequent tokens are Kruti spellings of Hindi function words.
"""

from __future__ import annotations

import re

# Ordered: multi character sequences must be replaced before their prefixes.
_PAIRS: list[tuple[str, str]] = [
    ("ñ", "॰"), ("Q+Z", "QZ+"), ("sas", "sa"), ("aa", "a"), (")Z", "र्द्ध"), ("ZZ", "Z"),
    ("‘", "\""), ("’", "\""), ("“", "'"), ("”", "'"),
    ("å", "०"), ("ƒ", "१"), ("„", "२"), ("…", "३"), ("†", "४"), ("‡", "५"), ("ˆ", "६"),
    ("‰", "७"), ("Š", "८"), ("‹", "९"),
    ("¶+", "फ़्"), ("d+", "क़"), ("[+k", "ख़"), ("[+", "ख़्"), ("x+", "ग़"), ("T+", "ज़्"),
    ("t+", "ज़"), ("M+", "ड़"), ("<+", "ढ़"), ("Q+", "फ़"), (";+", "य़"), ("j+", "ऱ"), ("u+", "ऩ"),
    ("Ùk", "त्त"), ("Ù", "त्त्"), ("ä", "क्त"), ("–", "दृ"), ("—", "कृ"), ("é", "न्न"), ("™", "न्न्"),
    ("=kk", "=k"), ("f=k", "f="),
    ("à", "ह्न"), ("á", "ह्य"), ("â", "हृ"), ("ã", "ह्म"), ("ºz", "ह्र"), ("º", "ह्"), ("í", "द्द"),
    ("{k", "क्ष"), ("{", "क्ष्"), ("=", "त्र"), ("«", "त्र्"), ("Nî", "छ्य"), ("Vî", "ट्य"),
    ("Bî", "ठ्य"), ("Mî", "ड्य"), ("<î", "ढ्य"), ("|", "द्य"), ("K", "ज्ञ"), ("}", "द्व"),
    ("J", "श्र"), ("Vª", "ट्र"), ("Mª", "ड्र"), ("<ªª", "ढ्र"), ("Nª", "छ्र"), ("Ø", "क्र"),
    ("Ý", "फ्र"), ("nzZ", "र्द्र"), ("æ", "द्र"), ("ç", "प्र"), ("Á", "प्र"), ("xz", "ग्र"),
    ("#", "रु"), (":", "रू"),
    ("v‚", "ऑ"), ("vks", "ओ"), ("vkS", "औ"), ("vk", "आ"), ("v", "अ"), ("b±", "ईं"), ("Ã", "ई"),
    ("bZ", "ई"), ("b", "इ"), ("m", "उ"), ("Å", "ऊ"), (",s", "ऐ"), (",", "ए"), ("_", "ऋ"),
    ("ô", "क्क"), ("d", "क"), ("Dk", "क"), ("D", "क्"), ("[k", "ख"), ("[", "ख्"), ("x", "ग"),
    ("Xk", "ग"), ("X", "ग्"), ("Ä", "घ"), ("?k", "घ"), ("?", "घ्"), ("³", "ङ"), ("pkS", "चै"),
    ("p", "च"), ("Pk", "च"), ("P", "च्"), ("N", "छ"), ("t", "ज"), ("Tk", "ज"), ("T", "ज्"),
    (">", "झ"), ("÷", "झ्"), ("¥", "ञ"), ("ê", "ट्ट"), ("ë", "ट्ठ"), ("V", "ट"), ("B", "ठ"),
    ("ì", "ड्ड"), ("ï", "ड्ढ"), ("M", "ड"), ("<", "ढ"), (".k", "ण"), (".", "ण्"), ("r", "त"),
    ("Rk", "त"), ("R", "त्"), ("Fk", "थ"), ("F", "थ्"), (")", "द्ध"), ("n", "द"), ("/k", "ध"),
    ("èk", "ध"), ("/", "ध्"), ("è", "ध्"), ("Ë", "ध्"), ("u", "न"), ("Uk", "न"), ("U", "न्"),
    ("i", "प"), ("Ik", "प"), ("I", "प्"), ("Q", "फ"), ("¶", "फ्"), ("c", "ब"), ("Ck", "ब"),
    ("C", "ब्"), ("Hk", "भ"), ("H", "भ्"), ("e", "म"), ("Ek", "म"), ("E", "म्"), (";", "य"),
    ("¸", "य्"), ("j", "र"), ("y", "ल"), ("Yk", "ल"), ("Y", "ल्"), ("G", "ळ"), ("o", "व"),
    ("Ok", "व"), ("O", "व्"), ("'k", "श"), ("'", "श्"), ("\"k", "ष"), ("\"", "ष्"), ("l", "स"),
    ("Lk", "स"), ("L", "स्"), ("g", "ह"),
    ("È", "ीं"), ("z", "्र"), ("Ì", "द्द"), ("Í", "ट्ट"), ("Î", "ट्ठ"), ("Ï", "ड्ड"), ("Ñ", "कृ"),
    ("Ò", "भ"), ("Ó", "्य"), ("Ô", "ड्ढ"), ("Ö", "झ्"), ("Ê", "ीZ"), ("±", "Zं"),
    ("¼", "("), ("½", ")"), ("¿", "{"), ("À", "}"), ("¾", "="), ("A", "।"), ("-", "."), ("&", "-"),
    ("Œ", "॰"), ("]", ","), ("@", "/"),
    ("‚", "ॉ"), ("ks", "ो"), ("kS", "ौ"), ("k", "ा"), ("h", "ी"), ("q", "ु"), ("w", "ू"),
    ("`", "ृ"), ("s", "े"), ("S", "ै"), ("a", "ं"), ("¡", "ँ"), ("%", "ः"), ("W", "ॅ"),
    ("•", "ऽ"), ("·", "ऽ"), ("~", "्"), ("+", "़"),
]

_CONSONANT = "कखगघङचछजझञटठडढणतथदधनपफबभमयरलळवशषसह"
_MATRA = "ािीुूृेैोौंःँॅॉ़"
_CLUSTER = re.compile(f"[{_CONSONANT}]़?(?:्[{_CONSONANT}]़?)*")

# Kruti Dev spellings of high frequency Hindi function words.
_KRUTI_MARKERS = {"dk", "ds", "dh", "esa", "gS", "gSA", "fd", "ij", "ls", "dks", "vkSj",
                  "rFkk", "fy,", "djsa", "djs", "gks", "ugha", ";k", ",oa", "nh", "tkrh"}


def kruti_score(text: str) -> float:
    """Fraction of ASCII tokens that are Kruti Dev function words. English
    prose scores ~0; Kruti Dev Hindi prose scores 0.15 to 0.35."""
    toks = [t for t in re.split(r"\s+", text) if t and t.isascii()]
    if len(toks) < 20:
        return 0.0
    return sum(t.strip(".,;:()") in _KRUTI_MARKERS for t in toks) / len(toks)


def _fix_i_matra(s: str) -> str:
    # 'f' precedes the cluster it attaches to. Move it after the cluster.
    out, i = [], 0
    while i < len(s):
        if s[i] == "f":
            m = _CLUSTER.match(s, i + 1)
            if m:
                out.append(m.group(0) + "ि")
                i = m.end()
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def _fix_reph(s: str) -> str:
    # 'Z' follows the syllable whose first consonant carries the reph. Walk back
    # over matras and the consonant cluster, then insert र् in front.
    while "Z" in s:
        z = s.index("Z")
        j = z - 1
        while j >= 0 and s[j] in _MATRA:
            j -= 1
        while j >= 0 and s[j] in _CONSONANT:
            if j >= 2 and s[j - 1] == "्" and s[j - 2] in _CONSONANT:
                j -= 2
            else:
                break
        j = max(j, 0)
        s = s[:j] + "र्" + s[j:z] + s[z + 1:]
    return s


_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_ENGLISH_LINE = re.compile(r"^[A-Z0-9\s/:.,()\-]+$")


def _english_words() -> frozenset[str]:
    import pathlib
    p = pathlib.Path("/usr/share/dict/words")
    if not p.exists():
        return frozenset()
    return frozenset(w.strip().lower() for w in p.read_text(errors="ignore").split()
                     if len(w.strip()) >= 3)


_EN_WORDS: frozenset[str] | None = None
_ACRONYM = re.compile(r"^[A-Z][A-Z0-9][A-Z0-9.:/\-]*$|[A-Z]{3,}|^(?:[A-Z][:/.\-])+[A-Z]$")


def _is_english_token(tok: str) -> bool:
    """English typed inside a Kruti line: file numbers and acronyms
    (GENCOR-35/1843/2026-HOME, GSDP) and capitalised dictionary words
    (Gross, Domestic). Kruti spells half forms with capitals (Hkkjr = भारत),
    so a capital alone is not evidence; the word must also be in the
    dictionary."""
    global _EN_WORDS
    core = tok.strip("()[]{},;\"'`*^")
    if not core:
        return False
    if _ACRONYM.search(core):
        return True
    if _EN_WORDS is None:
        _EN_WORDS = _english_words()
    w = core.rstrip(".:")
    return w[:1].isupper() and w[1:].islower() and w.lower() in _EN_WORDS


def _convert_token(tok: str) -> str:
    s = tok
    for a, b in _PAIRS:
        if a in s:
            s = s.replace(a, b)
    return s


def _is_kruti_line(line: str) -> bool:
    """Lines already in Unicode Devanagari, and all caps English lines such as
    `DATE 8/1/2025`, share a page with Kruti lines and must be left alone."""
    s = line.strip()
    if not s or _DEVANAGARI.search(s) or _ENGLISH_LINE.match(s):
        return False
    return True


def krutidev_to_unicode(text: str) -> str:
    """Convert a Kruti Dev 010 text layer to Unicode Devanagari, line by line.

    Mixed pages are the norm in these bulletins: a Unicode district header
    above a Kruti Dev body, with English labels in between. Only Kruti lines
    are converted."""
    out_lines = []
    for line in text.splitlines():
        if not _is_kruti_line(line):
            out_lines.append(line)
            continue
        # Split on whitespace but keep it, so layout survives conversion.
        parts = re.split(r"(\s+|[()])", line)
        s = "".join(p if (not p or p.isspace() or p in "()" or _is_english_token(p)) else _convert_token(p)
                    for p in parts)
        s = _fix_i_matra(s)
        s = _fix_reph(s)
        # Normalise the aa + e/ai sequences the mapping can leave behind.
        s = s.replace("ाे", "ो").replace("ाै", "ौ").replace("्ा", "")
        out_lines.append(s)
    return "\n".join(out_lines)
