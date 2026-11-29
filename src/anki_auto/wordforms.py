"""词形生成与例句高亮定位（规则手册 §8.2）。"""

from __future__ import annotations

import re

_VOWELS = set("aeiou")

# 不规则动词 / 少数形容词与名词形式。独立维护，新增案例直接加在这里。
IRREGULAR_FORMS: dict[str, list[str]] = {
    "be": ["am", "is", "are", "was", "were", "been", "being"],
    "bear": ["bore", "borne", "born"],
    "beat": ["beaten"],
    "become": ["became"],
    "begin": ["began", "begun"],
    "bend": ["bent"],
    "bind": ["bound"],
    "bite": ["bit", "bitten"],
    "bleed": ["bled"],
    "blow": ["blew", "blown"],
    "break": ["broke", "broken"],
    "breed": ["bred"],
    "bring": ["brought"],
    "build": ["built"],
    "burn": ["burnt"],
    "buy": ["bought"],
    "catch": ["caught"],
    "choose": ["chose", "chosen"],
    "cling": ["clung"],
    "come": ["came"],
    "creep": ["crept"],
    "deal": ["dealt"],
    "dig": ["dug"],
    "do": ["does", "did", "done"],
    "draw": ["drew", "drawn"],
    "dream": ["dreamt"],
    "drink": ["drank", "drunk"],
    "drive": ["drove", "driven"],
    "eat": ["ate", "eaten"],
    "fall": ["fell", "fallen"],
    "feed": ["fed"],
    "feel": ["felt"],
    "fight": ["fought"],
    "find": ["found"],
    "flee": ["fled"],
    "fly": ["flew", "flown"],
    "forbid": ["forbade", "forbidden"],
    "forget": ["forgot", "forgotten"],
    "forgive": ["forgave", "forgiven"],
    "freeze": ["froze", "frozen"],
    "get": ["got", "gotten"],
    "give": ["gave", "given"],
    "go": ["went", "gone"],
    "grind": ["ground"],
    "grow": ["grew", "grown"],
    "hang": ["hung"],
    "have": ["has", "had"],
    "hear": ["heard"],
    "hide": ["hid", "hidden"],
    "hold": ["held"],
    "keep": ["kept"],
    "kneel": ["knelt"],
    "know": ["knew", "known"],
    "lay": ["laid"],
    "lead": ["led"],
    "lean": ["leant"],
    "leap": ["leapt"],
    "learn": ["learnt"],
    "leave": ["left"],
    "lend": ["lent"],
    "lie": ["lay", "lain"],
    "light": ["lit"],
    "lose": ["lost"],
    "make": ["made"],
    "mean": ["meant"],
    "meet": ["met"],
    "mistake": ["mistook", "mistaken"],
    "overcome": ["overcame"],
    "overtake": ["overtook", "overtaken"],
    "pay": ["paid"],
    "prove": ["proven"],
    "ride": ["rode", "ridden"],
    "ring": ["rang", "rung"],
    "rise": ["rose", "risen"],
    "run": ["ran"],
    "say": ["said"],
    "see": ["saw", "seen"],
    "seek": ["sought"],
    "sell": ["sold"],
    "send": ["sent"],
    "sew": ["sewn"],
    "shake": ["shook", "shaken"],
    "shine": ["shone"],
    "shoot": ["shot"],
    "show": ["shown"],
    "shrink": ["shrank", "shrunk"],
    "sing": ["sang", "sung"],
    "sink": ["sank", "sunk"],
    "sit": ["sat"],
    "sleep": ["slept"],
    "slide": ["slid"],
    "speak": ["spoke", "spoken"],
    "speed": ["sped"],
    "spell": ["spelt"],
    "spend": ["spent"],
    "spill": ["spilt"],
    "spin": ["spun"],
    "spit": ["spat"],
    "spring": ["sprang", "sprung"],
    "stand": ["stood"],
    "steal": ["stole", "stolen"],
    "stick": ["stuck"],
    "sting": ["stung"],
    "stink": ["stank", "stunk"],
    "strike": ["struck", "stricken"],
    "swear": ["swore", "sworn"],
    "sweep": ["swept"],
    "swell": ["swollen"],
    "swim": ["swam", "swum"],
    "swing": ["swung"],
    "take": ["took", "taken"],
    "teach": ["taught"],
    "tear": ["tore", "torn"],
    "tell": ["told"],
    "think": ["thought"],
    "throw": ["threw", "thrown"],
    "understand": ["understood"],
    "undertake": ["undertook", "undertaken"],
    "wake": ["woke", "woken"],
    "wear": ["wore", "worn"],
    "weave": ["wove", "woven"],
    "weep": ["wept"],
    "win": ["won"],
    "wind": ["wound"],
    "withdraw": ["withdrew", "withdrawn"],
    "write": ["wrote", "written"],
}

# 不规则复数
IRREGULAR_PLURALS: dict[str, list[str]] = {
    "addendum": ["addenda"],
    "alga": ["algae"],
    "analysis": ["analyses"],
    "appendix": ["appendices"],
    "axis": ["axes"],
    "bacterium": ["bacteria"],
    "basis": ["bases"],
    "cactus": ["cacti"],
    "criterion": ["criteria"],
    "crisis": ["crises"],
    "curriculum": ["curricula"],
    "datum": ["data"],
    "diagnosis": ["diagnoses"],
    "emphasis": ["emphases"],
    "erratum": ["errata"],
    "formula": ["formulae", "formulas"],
    "fungus": ["fungi"],
    "hypothesis": ["hypotheses"],
    "index": ["indices", "indexes"],
    "larva": ["larvae"],
    "layman": ["laymen"],
    "matrix": ["matrices"],
    "medium": ["media"],
    "memorandum": ["memoranda"],
    "millennium": ["millennia"],
    "nucleus": ["nuclei"],
    "oasis": ["oases"],
    "ovum": ["ova"],
    "parenthesis": ["parentheses"],
    "phenomenon": ["phenomena"],
    "radius": ["radii"],
    "referendum": ["referenda"],
    "spectrum": ["spectra"],
    "stimulus": ["stimuli"],
    "stratum": ["strata"],
    "syllabus": ["syllabi"],
    "synthesis": ["syntheses"],
    "thesis": ["theses"],
    "vertebra": ["vertebrae"],
    "vertex": ["vertices"],
    "vita": ["vitae"],
}


def _is_consonant(ch: str) -> bool:
    return ch.isalpha() and ch not in _VOWELS


def make_forms(word: str) -> set[str]:
    """生成单词可能的屈折形式（小写）。"""
    w = word.strip().lower()
    if not w:
        return set()

    forms: set[str] = {w}
    forms.update({w + "s", w + "es", w + "ed", w + "d", w + "ing"})

    if w.endswith("e"):
        forms.update({w[:-1] + "ing", w[:-1] + "ed"})
    if w.endswith("y") and len(w) > 1 and w[-2] not in _VOWELS:
        forms.update({w[:-1] + "ies", w[:-1] + "ied"})
    # 闭音节双写：commit → committed / committing
    if (
        len(w) >= 3
        and _is_consonant(w[-1])
        and w[-2] in _VOWELS
        and _is_consonant(w[-3])
    ):
        forms.update({w + w[-1] + "ed", w + w[-1] + "ing"})

    for extra in IRREGULAR_FORMS.get(w, []) + IRREGULAR_PLURALS.get(w, []):
        forms.add(extra.lower())

    return {form for form in forms if form}


def find_highlight(english: str, word: str) -> tuple[str, int, int] | None:
    """在英文句中定位生词或其词形，返回 (命中文本, 起点, 终点)。

    按长度倒序尝试，保证优先匹配更长的词形；同长度按字母序保证确定性。
    """
    for form in sorted(make_forms(word), key=lambda f: (-len(f), f)):
        match = re.search(r"\b" + re.escape(form) + r"\b", english, re.IGNORECASE)
        if match:
            return match.group(0), match.start(), match.end()
    return None


def same_wordform(text: str, word: str) -> bool:
    return text.strip().lower() in make_forms(word)
