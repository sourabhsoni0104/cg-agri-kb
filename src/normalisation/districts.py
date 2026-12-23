"""District normalisation for Chhattisgarh.

Load bearing. Every extractor calls this before writing a row.

Two problems this solves:

1. Transliteration drift. The same district appears as Kawardha and Kabirdham,
   Korea and Koriya, Janjgir-Champa and Janjgir Champa, plus Devanagari spellings.
   Without canonicalisation the same district becomes several entities and every
   district level aggregate silently undercounts.

2. The 2022 reorganisation. Chhattisgarh created several new districts in 2022,
   carved out of existing ones. A dataset published before that reports a
   district set that no longer matches the current one. Joining across that
   boundary without an explicit predecessor mapping either drops rows or double
   counts them, and neither failure is visible in the output.

WARNING: district codes here are project internal, not official LGD codes, and
the predecessor mapping must be confirmed against the state gazette notifications
before any pre 2022 data is loaded. Treat it as a working table pending
verification.
"""

from __future__ import annotations

import csv
import pathlib
import re
import unicodedata
from dataclasses import dataclass

_CSV = pathlib.Path(__file__).with_name("districts.csv")
_PLACES = pathlib.Path(__file__).with_name("places.csv")
REORGANISATION_YEAR = 2022


@dataclass(frozen=True)
class District:
    code: str
    name: str
    name_hi: str
    created_year: int
    predecessor_code: str | None


def _key(text: str) -> str:
    """Fold a district string to a comparison key.

    Strips accents, punctuation and spacing so that Janjgir-Champa,
    Janjgir Champa and JANJGIRCHAMPA all collapse to one key.
    """
    if text is None:
        return ""
    t = unicodedata.normalize("NFKC", str(text)).strip().casefold()
    return "".join(ch for ch in t if ch.isalnum())


_ATTACHED = re.compile(r"^\s*(.+?)\s*\((?:attached|affiliated|associated)\s+(?:to|with)\s+(.+?)\)\s*$", re.I)
_DIRECTION = re.compile(r"^\s*(?:उत्तर|दक्षिण|पूर्व|पश्चिम|पू\.|प\.|द\.|उ\.|north|south|east|west)\s*", re.I)
_NASAL_HALF = re.compile(r"[ङञणनम]\u094d(?=[\u0915-\u0939])")


def _fuzzy_key(text: str) -> str:
    """Comparison key for OCR damaged names: NFC, casefold, nasal half
    consonant before a consonant written as anusvara (दन्तेवाड़ा = दंतेवाड़ा),
    nukta and candrabindu folded, then only letters and signs kept."""
    if text is None:
        return ""
    t = unicodedata.normalize("NFC", str(text)).casefold()
    t = _NASAL_HALF.sub("\u0902", t)
    # OCR confuses ां with ॉ, and drops or adds the anusvara freely: fold both.
    t = t.replace("\u093c", "").replace("\u0901", "").replace("\u0902", "").replace("\u0949", "\u093e")
    return "".join(ch for ch in t if ch.isalnum() or "\u0900" <= ch <= "\u097f")


class DistrictNormaliser:
    def __init__(self, csv_path: pathlib.Path = _CSV):
        self._by_code: dict[str, District] = {}
        self._lookup: dict[str, str] = {}
        self._variants: list[tuple[str, str]] = []

        with open(csv_path, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                pred = row["predecessor_district_code"].strip() or None
                d = District(
                    code=row["district_code"].strip(),
                    name=row["district_name"].strip(),
                    name_hi=row["district_name_hi"].strip(),
                    created_year=int(row["created_year"]),
                    predecessor_code=pred,
                )
                self._by_code[d.code] = d
                for variant in (d.code, d.name, d.name_hi,
                                *filter(None, row["aliases"].split(";"))):
                    k = _key(variant)
                    if k:
                        self._lookup[k] = d.code
                        self._variants.append((variant, d.code))

    def __len__(self) -> int:
        return len(self._by_code)

    def resolve(self, raw: str) -> District | None:
        """Return the canonical district, or None if it cannot be resolved.

        Returning None is correct. The caller sends unresolved rows to
        quarantine rather than guessing, because a wrong district is worse
        than a rejected row.
        """
        return self._by_code.get(self._lookup.get(_key(raw), ""), None)

    def resolve_for_year(self, raw: str, data_year: int) -> District | None:
        """Resolve a district as reported in a dataset of a given year.

        A district created in 2022 cannot appear in 2019 data. If a caller
        asks for one anyway, the row is suspect and is not silently accepted.
        """
        d = self.resolve(raw)
        if d is None:
            return None
        if d.created_year > data_year:
            return None
        return d

    def map_to_current(self, raw: str) -> tuple[District | None, bool]:
        """Map a possibly historical district onto the current set.

        Returns (district, is_split_attribution). The flag is True when the
        source district was later split, meaning the value carries an
        attribution assumption and should be marked as such in analysis.
        """
        d = self.resolve(raw)
        if d is None:
            return None, False
        successors = [x for x in self._by_code.values() if x.predecessor_code == d.code]
        return d, bool(successors)

    # ------------------------------------------------------------ OCR tolerant

    def resolve_fuzzy(self, raw: str, min_score: float = 80.0,
                      min_margin: float = 6.0) -> tuple[District | None, float, str]:
        """Resolve an OCR damaged name, or refuse.

        Exact lookup first. Otherwise every known variant is compared on a
        folded form (nasal half consonants written as anusvara, nukta and
        punctuation dropped), and the best candidate is accepted only when it
        scores at least `min_score` AND beats the best *different* district by
        `min_margin`. Two close candidates mean the OCR has destroyed the
        distinguishing letters, and a wrong district is worse than a
        quarantined row. Returns (district, score, method)."""
        d = self.resolve(raw)
        if d is not None:
            return d, 100.0, "exact"
        d = self.resolve_place(raw)
        if d is not None:
            return d, 100.0, "place"
        key = _fuzzy_key(raw)
        if len(key) < 3:
            return None, 0.0, "too_short"
        from rapidfuzz import fuzz
        best: dict[str, float] = {}
        for variant_key, code in self._fuzzy_index():
            s = fuzz.ratio(key, variant_key)
            if s > best.get(code, 0.0):
                best[code] = s
        ranked = sorted(best.items(), key=lambda kv: -kv[1])
        if not ranked:
            return None, 0.0, "no_candidates"
        (code, score), runner = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
        if score >= min_score and score - runner >= min_margin:
            return self._by_code[code], round(score, 1), "fuzzy"
        return None, round(score, 1), "ambiguous" if score >= min_score else "below_threshold"

    def resolve_among(self, raw: str, candidates: set[str], min_score: float = 55.0,
                      min_margin: float = 15.0) -> tuple[District | None, float]:
        """Resolve a damaged name against a closed set of districts only.

        Used by elimination in a district-wise table, which lists every
        district once: when most rows are resolved, an unreadable name can
        only be one of the few districts still missing from the table
        (रारगुजा among {Surguja, Surajpur} is Surguja). The bar is lower than
        `resolve_fuzzy` because the candidate set is small, but the winner
        must still beat the runner-up clearly."""
        from rapidfuzz import fuzz
        key = _fuzzy_key(raw)
        if len(key) < 2 or not candidates:
            return None, 0.0
        best: dict[str, float] = {}
        for variant_key, code in self._fuzzy_index():
            if code in candidates:
                best[code] = max(best.get(code, 0.0), fuzz.ratio(key, variant_key))
        ranked = sorted(best.items(), key=lambda kv: -kv[1])
        if not ranked:
            return None, 0.0
        (code, score), runner = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
        if score >= min_score and score - runner >= min_margin:
            return self._by_code[code], round(score, 1)
        return None, round(score, 1)

    def codes(self) -> list[str]:
        return [c for c in self._by_code if c != "CG-ALL"]

    def _fuzzy_index(self) -> list[tuple[str, str]]:
        if not hasattr(self, "_fz"):
            self._fz = [(_fuzzy_key(v), c) for v, c in self._variants]
        return self._fz

    def resolve_place(self, raw: str) -> District | None:
        """Town or mandi name -> district, from src/normalisation/places.csv
        (built from the Agmarknet market list, plus a manual reference list of
        Hindi forest division and union names) and the district names.

        CGMFP district unions follow forest divisions and carry direction
        prefixes (दक्षिण कोंडागांव, पूर्व भानुप्रतापपुर, प.भानुप्रतापपुर); the
        prefix is stripped before lookup."""
        d = self.resolve(raw)
        if d:
            return d
        # CGSWC branch names carry their parent: "Kuakonda (attached to
        # Dantewada)", "Awapalli (affiliated to Bijapur)". Try the town, then
        # the place it is attached to.
        m = _ATTACHED.match(str(raw or ""))
        if m:
            for part in (m.group(1), m.group(2)):
                d = self.resolve_place(part.strip())
                if d:
                    return d
            return None
        stripped = _DIRECTION.sub("", str(raw or "")).strip()
        if stripped and stripped != raw:
            d = self.resolve(stripped)
            if d:
                return d
            raw = stripped
        if not hasattr(self, "_places"):
            self._places = {}
            if _PLACES.exists():
                with open(_PLACES, encoding="utf-8") as fh:
                    for row in csv.DictReader(fh):
                        self._places[_key(row["place"])] = row["district_code"]
        code = self._places.get(_key(raw))
        if code:
            return self._by_code.get(code)
        # "Bilaspur (Lingiyadih)": a place with a locality in brackets.
        m = re.match(r"^\s*(.+?)\s*\((.+?)\)\s*$", str(raw or ""))
        if m:
            return self.resolve_place(m.group(1)) or self.resolve_place(m.group(2))
        return self._fuzzy_place(raw)

    def _fuzzy_place(self, raw: str, min_score: float = 90.0, min_margin: float = 5.0):
        """Spelling variants of known places (Bhairamgarh / Bharamgarh,
        Barmakela / Baramkela). Strict: a high score and a clear lead over
        the best match in any other district, else None."""
        k = _key(raw)
        if len(k) < 5:
            return None
        from rapidfuzz import fuzz
        best: dict[str, float] = {}
        for pk, code in self._places.items():
            sc = fuzz.ratio(k, pk)
            if sc > best.get(code, 0):
                best[code] = sc
        ranked = sorted(best.items(), key=lambda kv: -kv[1])
        if ranked and ranked[0][1] >= min_score and \
                (len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= min_margin):
            return self._by_code.get(ranked[0][0])
        return None

    def successors(self, code: str) -> list[District]:
        return [d for d in self._by_code.values() if d.predecessor_code == code]

    def created_after_reorganisation(self) -> list[District]:
        return [d for d in self._by_code.values()
                if d.created_year >= REORGANISATION_YEAR]


_default: DistrictNormaliser | None = None


def default() -> DistrictNormaliser:
    global _default
    if _default is None:
        _default = DistrictNormaliser()
    return _default
