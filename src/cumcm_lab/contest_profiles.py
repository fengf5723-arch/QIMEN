"""Declarative competition rule profiles, dynamic rule overrides, detection, and official naming."""
from __future__ import annotations

from dataclasses import dataclass
import importlib, json, re
from pathlib import Path
from typing import Any, Literal, Mapping

ContestLanguage = Literal["en", "zh"]
BookPagePolicy = Literal["apmcm_m_marker", "publisher_cite_page", "none"]
AiDeclarationPolicy = Literal["after_references_required", "placeholder_warning", "none"]
DELIVERY_SUPPORTED_CONTESTS: tuple[str, ...] = ("apmcm", "cumcm", "mcm-icm", "mathorcup")
_BOOK_POLICIES = frozenset({"apmcm_m_marker", "publisher_cite_page", "none"})
_AI_POLICIES = frozenset({"after_references_required", "placeholder_warning", "none"})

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
        problem, team = _sanitize_problem_and_team(problem_code, team_number)
        return {
            "paper_pdf": self.paper_pdf_template.format(problem=problem, team=team),
            "support_zip": self.support_zip_template.format(problem=problem, team=team),
            "ai_pdf": self.ai_pdf_template.format(problem=problem, team=team),
        }

CONTEST_PROFILES: dict[str, ContestProfile] = {
    "apmcm": ContestProfile("apmcm", "APMCM", ("apmcm", "亚太", "亚太杯", "亚太赛", "亚太数模", "亚太地区大学生数学建模竞赛", "asia and pacific mathematical contest in modeling"), "en", True, 25, None, True, ("APMCM0000",), "apmcm_m_marker", "placeholder_warning", "{problem}apmcm{team}.pdf", "{problem}apmcm{team}fj.zip", "{problem}apmcm{team}ai.pdf"),
    "cumcm": ContestProfile("cumcm", "CUMCM", ("cumcm", "国赛", "高教社", "高教社杯", "全国大学生数学建模竞赛", "china undergraduate mathematical contest in modeling"), "zh", False, None, None, False, ("CUMCM0000", "T0000"), "none", "none"),
    "mcm-icm": ContestProfile("mcm-icm", "MCM/ICM", ("mcm-icm", "mcmicm", "mcm", "icm", "mcm/icm", "mcm_icm", "comap", "美赛", "美国大学生数学建模竞赛", "mathematical contest in modeling", "interdisciplinary contest in modeling"), "en", True, None, 25, False, ("MCM0000", "ICM0000"), "none", "placeholder_warning", "{team}.pdf", "{team}_support.zip", "{team}_ai.pdf"),
    "mathorcup": ContestProfile("mathorcup", "MathorCup", ("mathorcup", "mathor", "mathor杯", "高校数学建模挑战赛", "数学应用挑战赛"), "zh", False, 30, None, True, ("MC0000",), "publisher_cite_page", "after_references_required"),
    "huaweibei": ContestProfile("huaweibei", "HuaweiBei", ("huaweibei", "huawei-cup", "huaweicup", "gmcm", "npmcm", "cpipc", "华为杯", "研赛", "研究生数模", "中国研究生数学建模竞赛"), "zh", False, None, None, False, ("GMCM0000",), "none", "none"),
    "huashubei": ContestProfile("huashubei", "HuashuBei", ("huashubei", "huashu-cup", "huashucup", "huashu", "cmcm", "华数杯", "华数杯全国大学生数学建模竞赛"), "zh", False, None, None, False, ("HSB0000",), "none", "none"),
}
ALL_PLACEHOLDER_TEAM_TOKENS: tuple[str, ...] = tuple(dict.fromkeys(tok for p in CONTEST_PROFILES.values() for tok in p.placeholder_team_tokens))
_compact_alias_key = lambda v: re.sub(r"[\s_\-/]+", "", v.strip().casefold())
_EXACT_ALIAS_MAP: dict[str, str] = {_compact_alias_key(a): cid for cid, p in CONTEST_PROFILES.items() for a in (cid, p.display_name, *p.aliases)}
_PATH_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("mathorcup", re.compile(r"(?:^|[^a-z])mathor(?:cup)?(?:\d+|[^a-z]|$)", re.I), ""),
    ("apmcm", re.compile(r"(?:^|[^a-z])[a-d]?apmcm(?:\d+|[^a-z]|$)", re.I), ""),
    ("huaweibei", re.compile(r"(?:^|[^a-z])(?:huaweibei|gmcm|npmcm)(?:\d+|[^a-z]|$)", re.I), "华为杯"),
    ("huashubei", re.compile(r"(?:^|[^a-z])huashu(?:bei|cup)?(?:\d+|[^a-z]|$)", re.I), "华数杯"),
    ("cumcm", re.compile(r"(?:^|[^a-z])cumcm(?:\d+|[^a-z]|$)", re.I), "国赛"),
    ("mcm-icm", re.compile(r"(?:^|[^a-z])(?:mcm[-_]?icm|comap)(?:\d+|[^a-z]|$)", re.I), "美赛"),
)
_CONTEST_NAME_MACRO_RE = re.compile(r"\\(?:new|renew|provide)command\*?\s*\{\\contestname\}\s*\{([^}]*)\}", re.I)
_DOC_CLASS_OR_PKG_RE = re.compile(r"\\(?:documentclass|LoadClass(?:WithOptions)?|usepackage|RequirePackage(?:WithOptions)?)\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}", re.I)
_CLASS_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("mathorcup", ("mathorcup",)), ("apmcm", ("apmcmthesis", "apmcm")),
    ("huaweibei", ("gmcmthesis", "huaweibei", "npmcm")), ("huashubei", ("huashubei", "huashucup", "cmcmthesis")),
    ("cumcm", ("cumcmthesis", "qimen-cumcm")),
)

def _sanitize_problem_and_team(problem_code: str, team_number: str) -> tuple[str, str]:
    return (re.sub(r"[^A-Za-z0-9]", "", str(problem_code or "")).upper() or "A", re.sub(r"[^A-Za-z0-9_-]", "", str(team_number or "").strip()) or "0000")

def normalize_contest_name(contest: str | None, *, default: str | None = None) -> str | None:
    if contest is None or not (raw := str(contest).strip()): return default
    low = raw.casefold()
    if (compact := _compact_alias_key(low)) in _EXACT_ALIAS_MAP: return _EXACT_ALIAS_MAP[compact]
    if (alpha := re.sub(r"[^a-z]+", "", low)) and alpha in _EXACT_ALIAS_MAP: return _EXACT_ALIAS_MAP[alpha]
    words = set(re.findall(r"[a-z]+", low))
    if "apmcm" in alpha or "亚太" in low: return "apmcm"
    if "mathorcup" in alpha or "mathor" in alpha: return "mathorcup"
    if any(k in alpha for k in ("huaweibei", "huaweicup", "gmcm", "npmcm", "cpipc")) or any(k in low for k in ("华为杯", "研赛", "研究生")): return "huaweibei"
    if any(k in alpha for k in ("huashubei", "huashucup", "huashu")) or "cmcm" in words or "华数杯" in low: return "huashubei"
    if "cumcm" in alpha or any(k in low for k in ("国赛", "高教社", "全国大学生数学建模")): return "cumcm"
    if "mcmicm" in alpha or bool(words & {"mcm", "icm", "comap"}) or alpha.startswith(("mcm", "icm", "comap")) or "美赛" in low: return "mcm-icm"
    return re.sub(r"[\s_]+", "-", low).strip("-") or default

def get_contest_profile(contest: str | None) -> ContestProfile | None:
    norm = normalize_contest_name(contest, default=None)
    return CONTEST_PROFILES.get(norm) if norm is not None else None

def _match_path_token(name: str) -> str | None:
    if not name: return None
    low = name.casefold()
    if low.startswith("mathorcup"): return "mathorcup"
    for cid, pat, zh in _PATH_RULES:
        if pat.search(name) or (zh and zh in low): return cid
    return None

def detect_contest_from_tex(text: str, path: Path | str | None = None) -> str | None:
    path_obj = Path(path) if path is not None else None
    if path_obj is not None and (by_stem := _match_path_token(path_obj.stem) or _match_path_token(path_obj.name)): return by_stem
    src = re.sub(r"(?<!\\)%[^\n]*", "", text or "") if "%" in (text or "") else (text or "")
    if src:
        for match in _DOC_CLASS_OR_PKG_RE.finditer(src):
            for item in (raw.strip() for raw in match.group(1).casefold().split(",")):
                for cid, keys in _CLASS_KEYWORDS:
                    if any(k in item for k in keys): return cid
                if re.search(r"(?:^|[^a-z])i?mcmthesis(?:[^a-z]|$)", item): return "mcm-icm"
        if r"\papertrack" in src: return "mathorcup"
        for match in _CONTEST_NAME_MACRO_RE.finditer(src):
            if (norm := normalize_contest_name(match.group(1), default=None)) in CONTEST_PROFILES: return norm
        if r"\baominghao" in src: return "apmcm"
        for cid in ("huaweibei", "huashubei", "mcm-icm"):
            if any(tok in src for tok in CONTEST_PROFILES[cid].placeholder_team_tokens): return cid
        if any(k in src for k in (r"\teamcontrolnumber", r"\problemchosen", r"\problemchoice")): return "apmcm"
    if path_obj is not None:
        for parent in list(path_obj.parents)[:2]:
            if parent.name and not parent.name.casefold().startswith(("test_", "pytest")) and (by_parent := _match_path_token(parent.name)) is not None:
                return by_parent
    return None

def _load_override(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    data = importlib.import_module("yaml").safe_load(raw) if path.suffix.lower() in {".yaml", ".yml"} else json.loads(raw)
    if not isinstance(data, Mapping): raise ValueError(f"Contest profile config must be a JSON/YAML object: {path}")
    return dict(data)

def _discover_config(project_root: Path | str | None, config_path: Path | str | None) -> dict[str, Any]:
    root = Path(project_root).resolve() if project_root is not None else None
    if config_path is not None:
        cand = Path(config_path)
        cand = (root / cand).resolve() if (not cand.is_absolute() and root and (root / cand).is_file()) else cand.resolve()
        if not cand.is_file(): raise FileNotFoundError(f"Contest config file not found: {cand}")
        return _load_override(cand)
    if root is None or not root.exists(): return {}
    roots = [root, *([root.parent] if root.name.lower() in {"paper", "tex", "outputs", "drafts", "figures"} and root.parent != root else [])]
    for base in roots:
        for rel in ("contest-profile.json", "outputs/contest-profile.json", "contest-profile.yaml", "contest-profile.yml", "outputs/contest-profile.yaml", "outputs/contest-profile.yml"):
            if (cand := base / rel).is_file(): return _load_override(cand)
    return {}

def resolve_contest_profile(
    contest: str | None = None, *, project_root: Path | str | None = None, config_path: Path | str | None = None,
    max_body_pages: int | None = None, max_total_pages: int | None = None, english_only: bool | None = None,
) -> ContestProfile | None:
    """Resolve a contest profile with optional dynamic JSON/YAML file and CLI overrides."""
    ov = _discover_config(project_root, config_path)
    cfg_cid = ov.get("contest_id") or ov.get("contest")
    norm_cfg = normalize_contest_name(str(cfg_cid), default=None) if cfg_cid else None
    lookup = contest if (contest and str(contest).strip()) else (str(cfg_cid) if cfg_cid else None)
    norm_lookup = normalize_contest_name(lookup, default=None)
    base = (CONTEST_PROFILES.get(norm_cfg or "") if norm_cfg in CONTEST_PROFILES else None) or CONTEST_PROFILES.get(norm_lookup or "")
    if base is None and not ov and all(v is None for v in (max_body_pages, max_total_pages, english_only)): return None
    cid = (normalize_contest_name(str(ov["contest_id"]), default="custom") if ov.get("contest_id") else (base.contest_id if base else (norm_lookup or "custom"))) or "custom"
    display = str(ov.get("display_name") or (base.display_name if base else cid.upper()))
    raw_aliases = ov.get("aliases")
    aliases = tuple(dict.fromkeys([cid, *(str(a) for a in raw_aliases if str(a).strip())])) if isinstance(raw_aliases, (list, tuple)) else (base.aliases if (base and cid in base.aliases) else tuple(dict.fromkeys([cid, *(base.aliases if base else ())])))
    lang: ContestLanguage = "en" if (base and base.language == "en") else "zh"
    en_only = bool(base.english_only) if base else False
    if "language" in ov and str(ov["language"]).lower() in {"en", "zh"}:
        lang = "en" if str(ov["language"]).lower() == "en" else "zh"
        if "english_only" not in ov: en_only = lang == "en"
    if "english_only" in ov and ov["english_only"] is not None:
        en_only = bool(ov["english_only"])
        if "language" not in ov and en_only: lang = "en"
    if english_only is not None: en_only = bool(english_only); lang = "en" if en_only else lang
    body_lim = base.default_max_body_pages if base else None
    for k in ("default_max_body_pages", "max_body_pages"):
        if k in ov: body_lim = int(ov[k]) if ov[k] is not None else None
    body_lim = int(max_body_pages) if max_body_pages is not None else body_lim
    total_lim = base.default_max_total_pages if base else None
    for k in ("default_max_total_pages", "max_total_pages", "max_pages"):
        if k in ov: total_lim = int(ov[k]) if ov[k] is not None else None
    total_lim = int(max_total_pages) if max_total_pages is not None else total_lim
    rec_toc = bool(ov["recommends_toc"]) if "recommends_toc" in ov else (base.recommends_toc if base else False)
    rt = ov.get("placeholder_team_tokens")
    tokens = (rt.strip(),) if isinstance(rt, str) and rt.strip() else (tuple(str(t) for t in rt if str(t).strip()) if isinstance(rt, (list, tuple)) and rt else (base.placeholder_team_tokens if base else ("T0000",)))
    book_pol: BookPagePolicy = ov["book_page_policy"] if ov.get("book_page_policy") in _BOOK_POLICIES else (base.book_page_policy if base else "none")
    ai_pol: AiDeclarationPolicy = ov["ai_declaration_policy"] if ov.get("ai_declaration_policy") in _AI_POLICIES else (base.ai_declaration_policy if base else "none")
    return ContestProfile(
        cid, display, aliases, lang, en_only, body_lim, total_lim, rec_toc, tokens, book_pol, ai_pol,
        str(ov.get("paper_pdf_template") or (base.paper_pdf_template if base else "{team}_{problem}.pdf")),
        str(ov.get("support_zip_template") or (base.support_zip_template if base else "{team}_{problem}_support.zip")),
        str(ov.get("ai_pdf_template") or (base.ai_pdf_template if base else "{team}_{problem}_ai.pdf")),
    )

def has_placeholder_team_token(text: str, contest: str | None = None, *, include_global: bool = False, profile: ContestProfile | None = None) -> bool:
    if not text: return False
    active = profile if profile is not None else (get_contest_profile(contest) if contest is not None else None)
    if contest is None and active is None: return any(tok in text for tok in ALL_PLACEHOLDER_TEAM_TOKENS)
    if active is not None:
        if any(tok in text for tok in active.placeholder_team_tokens): return True
        if not include_global: return False
    return any(tok in text for tok in ALL_PLACEHOLDER_TEAM_TOKENS)

def format_official_filenames(contest: str, problem_code: str, team_number: str, *, profile: ContestProfile | None = None) -> dict[str, str]:
    active = profile or CONTEST_PROFILES.get(normalize_contest_name(contest, default="apmcm") or "apmcm")
    if active is not None: return active.format_official_filenames(problem_code, team_number)
    problem, team = _sanitize_problem_and_team(problem_code, team_number)
    return {"paper_pdf": f"{team}_{problem}.pdf", "support_zip": f"{team}_{problem}_support.zip", "ai_pdf": f"{team}_{problem}_ai.pdf"}

__all__ = [
    "ALL_PLACEHOLDER_TEAM_TOKENS", "AiDeclarationPolicy", "BookPagePolicy", "CONTEST_PROFILES",
    "ContestLanguage", "ContestProfile", "DELIVERY_SUPPORTED_CONTESTS", "detect_contest_from_tex",
    "format_official_filenames", "get_contest_profile", "has_placeholder_team_token",
    "normalize_contest_name", "resolve_contest_profile",
]
