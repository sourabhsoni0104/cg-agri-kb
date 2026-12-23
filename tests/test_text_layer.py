import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.tools.legacy_font import krutidev_to_unicode, kruti_score

# Lines copied verbatim from the IMD Raipur bulletin text layer (pages 8-9).
KRUTI = "fdlkuksa dks [kjhQ dh eDdk dh Qly esa feêh p<+kus dh lykg nh tkrh gSA"
EXPECTED = "किसानों को खरीफ की मक्का की फसल में मिट्टी चढ़ाने की सलाह दी जाती है।"


def test_kruti_line_converts_exactly():
    assert krutidev_to_unicode(KRUTI) == EXPECTED


def test_i_matra_reordered_before_consonant():
    # 'f' is stored before its consonant: fd -> कि
    assert krutidev_to_unicode("fdlku") == "किसान"


def test_reph_moved_in_front_of_syllable():
    # Z is stored after the syllable it belongs to: o"kkZ -> वर्षा
    assert krutidev_to_unicode('o"kkZ') == "वर्षा"


def test_unicode_and_english_lines_left_untouched():
    mixed = "DATE 8/1/2025\nएएमएफयू जगदलपुर (बस्तर, सुकमा)\n" + KRUTI
    out = krutidev_to_unicode(mixed).splitlines()
    assert out[0] == "DATE 8/1/2025"
    assert out[1] == "एएमएफयू जगदलपुर (बस्तर, सुकमा)"
    assert out[2] == EXPECTED


def test_english_tokens_inside_kruti_line_preserved():
    out = krutidev_to_unicode("File No.:GENCOR-35/1843/2026-HOME SECTION. ;r% jkT; ljdkj")
    assert out.startswith("File No.:GENCOR-35/1843/2026-HOME SECTION.")


def test_kruti_score_separates_kruti_from_english():
    english = " ".join(["the state government is satisfied that it is necessary"] * 4)
    assert kruti_score(" ".join([KRUTI] * 3)) > 0.15
    assert kruti_score(english) == 0.0
