"""Declarative competition rule profiles, normalization, detection, and official naming."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Literal

ContestLanguage = Literal["en", "zh"]
BookPagePolicy = Literal["apmcm_m_marker", "publisher_cite_page", "none"]
AiDeclarationPolicy = Literal["after_references_required", "placeholder_warning", "none"]

DELIVERY_SUPPORTED_CONTESTS: tuple[str, ...] = ("apmcm", "cumcm", "mcm-icm", "mathorcup")


@dataclass(frozen=True)
class ContestProfile:
    """Immutable declarative specification of a mathematical modeling contest's rules."""

    contest_id: str
    display_name: str
    aliases: tuple[str, ...]
    language: ContestLanguage
    english_only: bool
    default_max_body_pages: int | None
    default_max_total_pages: int | None
    recommends_toc: bool
    placeholder_team_tokens: tuple[str, ...]
    book_page_policy: BookPagePolicy
    ai_declaration_policy: AiDeclarationPolicy
    paper_pdf_template: str = "{team}_{problem}.pdf"
    support_zip_template: str = "{team}_{problem}_support.zip"
    ai_pdf_template: str = "{team}_{problem}_ai.pdf"

    def format_official_filenames(self, problem_code: str, team_number: str) -> dict[str, str]:
        """Render official submission filenames for this contest profile."""
        problem, team = _sanitize_problem_and_team(problem_code, team_number)
        return {
            "paper_pdf": self.paper_pdf_template.format(problem=problem, team=team),
            "support_zip": self.support_zip_template.format(problem=problem, team=team),
            "ai_pdf": self.ai_pdf_template.format(problem=problem, team=team),
        }


CONTEST_PROFILES: dict[str, ContestProfile] = {
    "apmcm": ContestProfile(
        contest_id="apmcm",
        display_name="APMCM",
        aliases=(
            "apmcm",
            "亚太",
            "亚太杯",
            "亚太赛",
            "亚太数模",
            "亚太地区大学生数学建模竞赛",
            "asia and pacific mathematical contest in modeling",
        ),
        language="en",
        english_only=True,
        default_max_body_pages=25,
        default_max_total_pages=None,
        recommends_toc=True,
        placeholder_team_tokens=("APMCM0000",),
        book_page_policy="apmcm_m_marker",
        ai_declaration_policy="placeholder_warning",
        paper_pdf_template="{problem}apmcm{team}.pdf",
        support_zip_template="{problem}apmcm{team}fj.zip",
        ai_pdf_template="{problem}apmcm{team}ai.pdf",
    ),
    "cumcm": ContestProfile(
        contest_id="cumcm",
        display_name="CUMCM",
        aliases=(
            "cumcm",
            "国赛",
            "高教社",
            "高教社杯",
            "全国大学生数学建模竞赛",
            "china undergraduate mathematical contest in modeling",
        ),
        language="zh",
        english_only=False,
        default_max_body_pages=None,
        default_max_total_pages=None,
        recommends_toc=False,
        placeholder_team_tokens=("CUMCM0000", "T0000"),
        book_page_policy="none",
        ai_declaration_policy="none",
    ),
    "mcm-icm": ContestProfile(
        contest_id="mcm-icm",
        display_name="MCM/ICM",
        aliases=(
            "mcm-icm",
            "mcmicm",
            "mcm",
            "icm",
            "mcm/icm",
            "mcm_icm",
            "comap",
            "美赛",
            "美国大学生数学建模竞赛",
            "mathematical contest in modeling",
            "interdisciplinary contest in modeling",
        ),
        language="en",
        english_only=True,
        default_max_body_pages=None,
        default_max_total_pages=25,
        recommends_toc=False,
        placeholder_team_tokens=("MCM0000", "ICM0000"),
        book_page_policy="none",
        ai_declaration_policy="placeholder_warning",
        paper_pdf_template="{team}.pdf",
        support_zip_template="{team}_support.zip",
        ai_pdf_template="{team}_ai.pdf",
    ),
    "mathorcup": ContestProfile(
        contest_id="mathorcup",
        display_name="MathorCup",
        aliases=(
            "mathorcup",
            "mathor",
            "mathor杯",
            "高校数学建模挑战赛",
            "数学应用挑战赛",
        ),
        language="zh",
        english_only=False,
        default_max_body_pages=30,
        default_max_total_pages=None,
        recommends_toc=True,
        placeholder_team_tokens=("MC0000",),
        book_page_policy="publisher_cite_page",
        ai_declaration_policy="after_references_required",
    ),
    "huaweibei": ContestProfile(
        contest_id="huaweibei",
        display_name="HuaweiBei",
        aliases=(
            "huaweibei",
            "huawei-cup",
            "huaweicup",
            "gmcm",
            "npmcm",
            "cpipc",
            "华为杯",
            "研赛",
            "研究生数模",
            "中国研究生数学建模竞赛",
        ),
        language="zh",
        english_only=False,
        default_max_body_pages=None,
        default_max_total_pages=None,
        recommends_toc=False,
        placeholder_team_tokens=("GMCM0000",),
        book_page_policy="none",
        ai_declaration_policy="none",
    ),
    "huashubei": ContestProfile(
        contest_id="huashubei",
        display_name="HuashuBei",
        aliases=(
            "huashubei",
            "huashu-cup",
            "huashucup",
            "huashu",
            "cmcm",
            "华数杯",
            "华数杯全国大学生数学建模竞赛",
        ),
        language="zh",
        english_only=False,
        default_max_body_pages=None,
        default_max_total_pages=None,
        recommends_toc=False,
        placeholder_team_tokens=("HSB0000",),
        book_page_policy="none",
        ai_declaration_policy="none",
    ),
}

ALL_PLACEHOLDER_TEAM_TOKENS: tuple[str, ...] = tuple(
    dict.fromkeys(
        token
        for profile in CONTEST_PROFILES.values()
        for token in profile.placeholder_team_tokens
    )
)


def _compact_alias_key(value: str) -> str:
    return re.sub(r"[\s_\-/]+", "", value.strip().casefold())


_EXACT_ALIAS_MAP: dict[str, str] = {
    _compact_alias_key(alias): cid
    for cid, profile in CONTEST_PROFILES.items()
    for alias in (cid, profile.display_name, *profile.aliases)
}

_APMCM_PATH_RE = re.compile(r"(?:^|[^a-z])[a-d]?apmcm(?:\d+|[^a-z]|$)", re.IGNORECASE)
_MATHORCUP_PATH_RE = re.compile(r"(?:^|[^a-z])mathor(?:cup)?(?:\d+|[^a-z]|$)", re.IGNORECASE)
_HUAWEIBEI_PATH_RE = re.compile(r"(?:^|[^a-z])(?:huaweibei|gmcm|npmcm)(?:\d+|[^a-z]|$)", re.IGNORECASE)
_HUASHUBEI_PATH_RE = re.compile(r"(?:^|[^a-z])huashu(?:bei|cup)?(?:\d+|[^a-z]|$)", re.IGNORECASE)
_CUMCM_PATH_RE = re.compile(r"(?:^|[^a-z])cumcm(?:\d+|[^a-z]|$)", re.IGNORECASE)
_MCM_ICM_PATH_RE = re.compile(
    r"(?:^|[^a-z])(?:mcm[-_]?icm|comap)(?:\d+|[^a-z]|$)",
    re.IGNORECASE,
)

_CONTEST_NAME_MACRO_RE = re.compile(
    r"\\(?:new|renew|provide)command\*?\s*\{\\contestname\}\s*\{([^}]*)\}",
    re.IGNORECASE,
)
_DOC_CLASS_OR_PKG_RE = re.compile(
    r"\\(?:documentclass|LoadClass(?:WithOptions)?|usepackage|RequirePackage(?:WithOptions)?)"
    r"\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}",
    re.IGNORECASE,
)


def _sanitize_problem_and_team(problem_code: str, team_number: str) -> tuple[str, str]:
    problem = re.sub(r"[^A-Za-z0-9]", "", str(problem_code or "")).upper() or "A"
    team = re.sub(r"[^A-Za-z0-9_-]", "", str(team_number or "").strip()) or "0000"
    return problem, team


def normalize_contest_name(
    contest: str | None,
    *,
    default: str | None = None,
) -> str | None:
    """Normalize a contest identifier or human alias to a canonical contest ID."""
    if contest is None:
        return default
    raw = str(contest).strip()
    if not raw:
        return default

    low = raw.casefold()
    compact = _compact_alias_key(low)
    if compact in _EXACT_ALIAS_MAP:
        return _EXACT_ALIAS_MAP[compact]

    alpha = re.sub(r"[^a-z]+", "", low)
    if alpha and alpha in _EXACT_ALIAS_MAP:
        return _EXACT_ALIAS_MAP[alpha]

    word_tokens = set(re.findall(r"[a-z]+", low))

    # Match compound acronyms before shorter substrings (e.g. apmcm/gmcm/cumcm before mcm).
    if "apmcm" in alpha or "亚太" in low:
        return "apmcm"
    if "mathorcup" in alpha or "mathor" in alpha:
        return "mathorcup"
    if (
        "huaweibei" in alpha
        or "huaweicup" in alpha
        or "gmcm" in alpha
        or "npmcm" in alpha
        or "cpipc" in alpha
        or "华为杯" in low
        or "研赛" in low
        or "研究生" in low
    ):
        return "huaweibei"
    if (
        "huashubei" in alpha
        or "huashucup" in alpha
        or "huashu" in alpha
        or "cmcm" in word_tokens
        or "华数杯" in low
    ):
        return "huashubei"
    if "cumcm" in alpha or "国赛" in low or "高教社" in low or "全国大学生数学建模" in low:
        return "cumcm"
    if (
        "mcmicm" in alpha
        or bool(word_tokens & {"mcm", "icm", "comap"})
        or alpha.startswith(("mcm", "icm", "comap"))
        or "美赛" in low
    ):
        return "mcm-icm"

    slug = re.sub(r"[\s_]+", "-", low).strip("-")
    return slug or default


def get_contest_profile(contest: str | None) -> ContestProfile | None:
    """Return the registered ``ContestProfile`` for ``contest`` (or None if unknown/empty)."""
    norm = normalize_contest_name(contest, default=None)
    if norm is None:
        return None
    return CONTEST_PROFILES.get(norm)


def _match_path_token(name: str) -> str | None:
    if not name:
        return None
    low = name.casefold()
    if low.startswith("mathorcup") or _MATHORCUP_PATH_RE.search(name):
        return "mathorcup"
    if _APMCM_PATH_RE.search(name):
        return "apmcm"
    if _HUAWEIBEI_PATH_RE.search(name) or "华为杯" in low:
        return "huaweibei"
    if _HUASHUBEI_PATH_RE.search(name) or "华数杯" in low:
        return "huashubei"
    if _CUMCM_PATH_RE.search(name) or "国赛" in low:
        return "cumcm"
    if _MCM_ICM_PATH_RE.search(name) or "美赛" in low:
        return "mcm-icm"
    return None


def _strip_tex_comments(text: str) -> str:
    if "%" not in text:
        return text
    return re.sub(r"(?<!\\)%[^\n]*", "", text)


def detect_contest_from_tex(text: str, path: Path | str | None = None) -> str | None:
    """Infer the canonical contest ID from TeX source macros/classes and file path."""
    path_obj = Path(path) if path is not None else None
    if path_obj is not None:
        by_stem = _match_path_token(path_obj.stem) or _match_path_token(path_obj.name)
        if by_stem is not None:
            return by_stem

    src = _strip_tex_comments(text or "")
    if src:
        # 1. Explicit documentclass / package names
        for match in _DOC_CLASS_OR_PKG_RE.finditer(src):
            pkg_blob = match.group(1).casefold()
            for raw_item in pkg_blob.split(","):
                item = raw_item.strip()
                if "mathorcup" in item:
                    return "mathorcup"
                if "apmcmthesis" in item or "apmcm" in item:
                    return "apmcm"
                if "gmcmthesis" in item or "huaweibei" in item or "npmcm" in item:
                    return "huaweibei"
                if "huashubei" in item or "huashucup" in item or "cmcmthesis" in item:
                    return "huashubei"
                if "cumcmthesis" in item or "qimen-cumcm" in item:
                    return "cumcm"
                if re.search(r"(?:^|[^a-z])i?mcmthesis(?:[^a-z]|$)", item):
                    return "mcm-icm"

        # 2.Contest-unique track macro for MathorCup
        if r"\papertrack" in src:
            return "mathorcup"

        # 3. Explicit \contestname{...} macro definition
        for match in _CONTEST_NAME_MACRO_RE.finditer(src):
            norm_macro = normalize_contest_name(match.group(1), default=None)
            if norm_macro in CONTEST_PROFILES:
                return norm_macro

        # 4. Template-specific control number / problem macros
        if r"\baominghao" in src:
            return "apmcm"
        if any(tok in src for tok in CONTEST_PROFILES["huaweibei"].placeholder_team_tokens):
            return "huaweibei"
        if any(tok in src for tok in CONTEST_PROFILES["huashubei"].placeholder_team_tokens):
            return "huashubei"
        if any(tok in src for tok in CONTEST_PROFILES["mcm-icm"].placeholder_team_tokens):
            return "mcm-icm"
        if r"\teamcontrolnumber" in src or r"\problemchosen" in src or r"\problemchoice" in src:
            return "apmcm"

    if path_obj is not None:
        for parent in list(path_obj.parents)[:2]:
            p_name = parent.name
            if not p_name or p_name.casefold().startswith(("test_", "pytest")):
                continue
            by_parent = _match_path_token(p_name)
            if by_parent is not None:
                return by_parent

    return None


def has_placeholder_team_token(
    text: str,
    contest: str | None = None,
    *,
    include_global: bool = False,
) -> bool:
    """Return True if ``text`` still contains a blacklisted placeholder team number."""
    if not text:
        return False
    if contest is None:
        return any(tok in text for tok in ALL_PLACEHOLDER_TEAM_TOKENS)
    profile = get_contest_profile(contest)
    if profile is not None:
        if any(tok in text for tok in profile.placeholder_team_tokens):
            return True
        if not include_global:
            return False
    return any(tok in text for tok in ALL_PLACEHOLDER_TEAM_TOKENS)


def format_official_filenames(
    contest: str,
    problem_code: str,
    team_number: str,
) -> dict[str, str]:
    """Generate official delivery filenames (paper_pdf, support_zip, ai_pdf) for ``contest``."""
    contest_norm = normalize_contest_name(contest, default="apmcm") or "apmcm"
    profile = CONTEST_PROFILES.get(contest_norm)
    if profile is not None:
        return profile.format_official_filenames(problem_code, team_number)
    problem, team = _sanitize_problem_and_team(problem_code, team_number)
    stem = f"{team}_{problem}"
    return {
        "paper_pdf": f"{stem}.pdf",
        "support_zip": f"{stem}_support.zip",
        "ai_pdf": f"{stem}_ai.pdf",
    }


__all__ = [
    "ALL_PLACEHOLDER_TEAM_TOKENS",
    "AiDeclarationPolicy",
    "BookPagePolicy",
    "CONTEST_PROFILES",
    "ContestLanguage",
    "ContestProfile",
    "DELIVERY_SUPPORTED_CONTESTS",
    "detect_contest_from_tex",
    "format_official_filenames",
    "get_contest_profile",
    "has_placeholder_team_token",
    "normalize_contest_name",
]
