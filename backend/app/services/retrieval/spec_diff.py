import re
from dataclasses import dataclass

from app.services.text_normalizer import normalize_for_indexing


@dataclass(frozen=True)
class SpecToken:
    category: str
    canonical: str
    display: str


@dataclass(frozen=True)
class SpecDiffResult:
    has_diff: bool
    penalty: float
    summary: str | None
    query_only: list[str]
    doc_only: list[str]


_ASIL_RE = re.compile(r"\bASIL\s*[- ]?\s*([ABCD])\b", re.IGNORECASE)
_QM_RE = re.compile(r"\bQM\b")
_RESOLUTION_RE = re.compile(r"\b(\d{3,5})\s*[x×]\s*(\d{3,5})\b", re.IGNORECASE)
_RATIO_RE = re.compile(r"(?<![\d:])(\d{1,2})\s*:\s*(\d{1,2})(?![\d:])")

# Communication / diagnostic signal identifier patterns
_ATT_VAR_SIGNAL_RE = re.compile(
    r"\bAtt_var@\s*([A-Za-z][A-Za-z0-9_.]*(?:\([^)]+\))?[A-Za-z0-9_]*)",
    re.IGNORECASE,
)
_DOT_SIGNAL_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9]+_[A-Z0-9_]+\.[A-Z0-9_]+)(?![A-Za-z0-9_])"
)
_SIGNAL_NAME_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+)(?![A-Za-z0-9_])"
)
_SIGNAL_CATS: frozenset[str] = frozenset({"signal", "signal_var"})

# Noise patterns masked before numeric extraction
_SECTION_LABEL_RE = re.compile(
    r"\b(?:section|sec\.?|chapter|clause|table|tab\.?|figure|fig\.?|rev\.?|revision|"
    r"annex|appendix|page|p\.?|version|ver\.?)\s*[#:]?\s*\d+(?:\.\d+)*\b",
    re.IGNORECASE,
)
_MULTI_DOT_SECTION_RE = re.compile(r"(?<![A-Za-z0-9])\d+\.\d+\.\d+(?:\.\d+)*(?![A-Za-z0-9])")
_DATE_RE = re.compile(r"\b(?:19|20)\d{2}[-/]\d{1,2}(?:[-/]\d{1,2})?\b")
_MULTI_HYPHEN_CODE_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+){2,}\b")
_STD_SPACE_CODE_RE = re.compile(
    r"\b(?:[A-Za-z]{2,6}\s+\d{3,6}(?:[-.]\d+)+|[A-Za-z]\d{1,3}\s+\d{3,6})\b"
)
_GLUED_ALNUM_CODE_RE = re.compile(r"\b[A-Za-z]+\d+(?:[._-][A-Za-z0-9]+)*\b")

# Ordered longest/most-specific first
_UNIT_PATTERNS: list[tuple[str, str]] = [
    (r"°\s*C|deg\.?\s*C", "°C"),
    (r"°\s*F|deg\.?\s*F", "°F"),
    (r"cd\s*/\s*m[²2]|nits|nit", "cd/m²"),
    (r"dB[uµ]V", "dBµV"),
    (r"dBA", "dBA"),
    (r"dB", "dB"),
    (r"MOhm|MΩ", "MΩ"),
    (r"kOhm|kΩ", "kΩ"),
    (r"Ohm|Ω", "Ω"),
    (r"kV", "kV"),
    (r"mV", "mV"),
    (r"[uµ]V", "µV"),
    (r"VDC|VAC|V", "V"),
    (r"mA", "mA"),
    (r"[uµ]A", "µA"),
    (r"A", "A"),
    (r"kW", "kW"),
    (r"mW", "mW"),
    (r"W", "W"),
    (r"[uµ]F", "µF"),
    (r"nF", "nF"),
    (r"pF", "pF"),
    (r"GHz", "GHz"),
    (r"MHz", "MHz"),
    (r"kHz", "kHz"),
    (r"Hz", "Hz"),
    (r"Gbps", "Gbps"),
    (r"Mbps", "Mbps"),
    (r"kbps", "kbps"),
    (r"fps", "fps"),
    (r"hours|hour|hrs|hr", "h"),
    (r"mins|min", "min"),
    (r"seconds|second|sec|s", "s"),
    (r"ms", "ms"),
    (r"[uµ]s", "µs"),
    (r"ns", "ns"),
    (r"lux|lx", "lx"),
    (r"lm", "lm"),
    (r"ppi", "ppi"),
    (r"dpi", "dpi"),
    (r"bpp", "bpp"),
    (r"bits|bit", "bit"),
    (r"mm", "mm"),
    (r"cm", "cm"),
    (r"[uµ]m", "µm"),
    (r"nm", "nm"),
    (r"inches|inch|\"", "\""),
    (r"kN", "kN"),
    (r"N[·.]?m", "Nm"),
    (r"N", "N"),
    (r"kg", "kg"),
    (r"g", "g"),
    (r"MPa", "MPa"),
    (r"kPa", "kPa"),
    (r"Pa", "Pa"),
    (r"bar", "bar"),
    (r"ppm", "ppm"),
    (r"%", "%"),
    (r"°|deg", "°"),
]

_UNIT_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(rf"^(?:{pat})$", re.IGNORECASE), canon) for pat, canon in _UNIT_PATTERNS
]
_UNIT_ALT = "|".join(pat for pat, _ in _UNIT_PATTERNS)

_RANGE_WITH_UNIT_RE = re.compile(
    rf"(?<![A-Za-z0-9_])([+-]?\d+(?:[.,]\d+)?)\s*(?:to|~|-)\s*([+-]?\d+(?:[.,]\d+)?)"
    rf"\s*({_UNIT_ALT})(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_UNIT_QTY_RE = re.compile(
    rf"(?<![A-Za-z0-9_])(±|\+/-|[+-])?\s*(\d+(?:[.,]\d+)?)\s*({_UNIT_ALT})(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_BARE_NUM_RE = re.compile(r"(?<![A-Za-z0-9_.-])([+-]?\d+(?:[.,]\d+)?)(?![A-Za-z0-9_.-])")

# Units where a space/no-space format looks natural
_TIGHT_UNITS: frozenset[str] = frozenset({"%", "\"", "°C", "°F", "°"})


def _mask_span(chars: list[str], start: int, end: int) -> None:
    for idx in range(start, end):
        chars[idx] = " "


def _format_num(raw: str) -> str:
    cleaned = raw.replace(",", ".").strip()
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]
    try:
        val = float(cleaned)
    except ValueError:
        return cleaned
    if val == 0.0:
        return "0"
    if val.is_integer():
        return str(int(val))
    return f"{val:.6f}".rstrip("0").rstrip(".")


def _canonical_unit(raw_unit: str) -> str:
    stripped = raw_unit.strip()
    for pat, canon in _UNIT_MAP:
        if pat.match(stripped):
            return canon
    return stripped


def _make_unit_token(sign: str | None, raw_num: str, raw_unit: str) -> SpecToken:
    canon_unit = _canonical_unit(raw_unit)
    prefix = ""
    if sign in {"±", "+/-"}:
        prefix = "±"
    elif sign == "-" and not raw_num.startswith("-"):
        raw_num = f"-{raw_num}"
    num_str = _format_num(raw_num)
    canon = f"{prefix}{num_str}{canon_unit}"
    sep = "" if canon_unit in _TIGHT_UNITS else " "
    display = f"{prefix}{num_str}{sep}{canon_unit}"
    return SpecToken(category=f"unit:{canon_unit}", canonical=canon, display=display)


def _apply_pattern(
    chars: list[str],
    pattern: re.Pattern[str],
    handler,
) -> None:
    text = "".join(chars)
    for match in pattern.finditer(text):
        handler(match)
        _mask_span(chars, match.start(), match.end())


def extract_spec_tokens(text: str) -> list[SpecToken]:
    """Extract normalized engineering specs and critical numeric values from requirement text."""
    normalized = normalize_for_indexing(text)
    if not normalized:
        return []

    chars = list(normalized)
    tokens: list[SpecToken] = []

    # 1. Safety levels (extract before alphanumeric code masking)
    def _on_asil(m: re.Match[str]) -> None:
        lvl = m.group(1).upper()
        tokens.append(SpecToken(category="asil", canonical=f"ASIL {lvl}", display=f"ASIL {lvl}"))

    _apply_pattern(chars, _ASIL_RE, _on_asil)
    _apply_pattern(
        chars,
        _QM_RE,
        lambda _m: tokens.append(SpecToken(category="asil", canonical="QM", display="QM")),
    )

    # 2. Resolution and aspect ratios
    _apply_pattern(
        chars,
        _RESOLUTION_RE,
        lambda m: tokens.append(
            SpecToken(
                category="resolution",
                canonical=f"{m.group(1)}x{m.group(2)}",
                display=f"{m.group(1)}x{m.group(2)}",
            )
        ),
    )
    _apply_pattern(
        chars,
        _RATIO_RE,
        lambda m: tokens.append(
            SpecToken(
                category="ratio",
                canonical=f"{int(m.group(1))}:{int(m.group(2))}",
                display=f"{int(m.group(1))}:{int(m.group(2))}",
            )
        ),
    )

    # 2.5. Communication / diagnostic signal identifiers (before noise/number masking)
    def _on_signal_var(m: re.Match[str]) -> None:
        val = m.group(1).rstrip(".,;:")
        if val:
            tokens.append(SpecToken(category="signal_var", canonical=val.upper(), display=val))

    def _on_signal_name(m: re.Match[str]) -> None:
        val = m.group(1)
        tokens.append(SpecToken(category="signal", canonical=val.upper(), display=val))

    _apply_pattern(chars, _ATT_VAR_SIGNAL_RE, _on_signal_var)
    _apply_pattern(chars, _DOT_SIGNAL_RE, _on_signal_var)
    _apply_pattern(chars, _SIGNAL_NAME_RE, _on_signal_name)

    # 3. Mask obvious non-spec references before unit/number extraction
    _apply_pattern(chars, _SECTION_LABEL_RE, lambda _m: None)
    _apply_pattern(chars, _MULTI_DOT_SECTION_RE, lambda _m: None)
    _apply_pattern(chars, _DATE_RE, lambda _m: None)
    _apply_pattern(chars, _MULTI_HYPHEN_CODE_RE, lambda _m: None)
    _apply_pattern(chars, _STD_SPACE_CODE_RE, lambda _m: None)

    # 4. Ranges with shared trailing unit (e.g. "-40 to +85°C", "9.0 - 16.0 V")
    def _on_range(m: re.Match[str]) -> None:
        tokens.append(_make_unit_token(None, m.group(1), m.group(3)))
        tokens.append(_make_unit_token(None, m.group(2), m.group(3)))

    _apply_pattern(chars, _RANGE_WITH_UNIT_RE, _on_range)

    # 5. Quantities with explicit engineering units
    def _on_unit(m: re.Match[str]) -> None:
        tokens.append(_make_unit_token(m.group(1), m.group(2), m.group(3)))

    _apply_pattern(chars, _UNIT_QTY_RE, _on_unit)

    # 6. Mask glued alphanumeric IDs (e.g. SMT8.2, CAN1, PCBA2) before bare numbers
    _apply_pattern(chars, _GLUED_ALNUM_CODE_RE, lambda _m: None)

    # 7. Remaining standalone numeric values (excluding years 1990..2099)
    def _on_bare(m: re.Match[str]) -> None:
        num_str = _format_num(m.group(1))
        if re.fullmatch(r"\d{4}", num_str):
            year = int(num_str)
            if 1990 <= year <= 2099:
                return
        tokens.append(SpecToken(category="number", canonical=num_str, display=num_str))

    _apply_pattern(chars, _BARE_NUM_RE, _on_bare)

    # Deduplicate by (category, canonical) while preserving order
    deduped: list[SpecToken] = []
    seen: set[tuple[str, str]] = set()
    for tok in tokens:
        key = (tok.category, tok.canonical)
        if key not in seen:
            seen.add(key)
            deduped.append(tok)
    return deduped


def analyze_spec_diff(query: str, document: str) -> SpecDiffResult:
    """Compare engineering numeric/spec values between customer query and historical doc."""
    q_tokens = extract_spec_tokens(query)
    d_tokens = extract_spec_tokens(document)
    if not q_tokens or not d_tokens:
        return SpecDiffResult(
            has_diff=False, penalty=0.0, summary=None, query_only=[], doc_only=[]
        )

    q_map: dict[tuple[str, str], str] = {(t.category, t.canonical): t.display for t in q_tokens}
    d_map: dict[tuple[str, str], str] = {(t.category, t.canonical): t.display for t in d_tokens}

    q_only_keys = [k for k in q_map if k not in d_map]
    d_only_keys = [k for k in d_map if k not in q_map]
    if not q_only_keys:
        return SpecDiffResult(
            has_diff=False, penalty=0.0, summary=None, query_only=[], doc_only=[]
        )

    q_only_by_cat: dict[str, list[str]] = {}
    for k in q_only_keys:
        q_only_by_cat.setdefault(k[0], []).append(q_map[k])

    d_only_by_cat: dict[str, list[str]] = {}
    for k in d_only_keys:
        d_only_by_cat.setdefault(k[0], []).append(d_map[k])

    conflicting_cats = [cat for cat in q_only_by_cat if cat in d_only_by_cat]
    if not conflicting_cats and not d_only_keys:
        return SpecDiffResult(
            has_diff=False, penalty=0.0, summary=None, query_only=[], doc_only=[]
        )

    if not conflicting_cats:
        q_has_sig = any(k[0] in _SIGNAL_CATS for k in q_only_keys)
        d_has_sig = any(k[0] in _SIGNAL_CATS for k in d_only_keys)
        q_has_non_sig = any(k[0] not in _SIGNAL_CATS for k in q_only_keys)
        d_has_non_sig = any(k[0] not in _SIGNAL_CATS for k in d_only_keys)
        sig_group = q_has_sig and d_has_sig
        non_sig_group = q_has_non_sig and d_has_non_sig
        if not sig_group and not non_sig_group:
            return SpecDiffResult(
                has_diff=False, penalty=0.0, summary=None, query_only=[], doc_only=[]
            )
        if not sig_group:
            q_only_keys = [k for k in q_only_keys if k[0] not in _SIGNAL_CATS]
            d_only_keys = [k for k in d_only_keys if k[0] not in _SIGNAL_CATS]
        elif not non_sig_group:
            q_only_keys = [k for k in q_only_keys if k[0] in _SIGNAL_CATS]
            d_only_keys = [k for k in d_only_keys if k[0] in _SIGNAL_CATS]

    # Prioritize direct same-category conflicts first
    ordered_q_only: list[str] = []
    ordered_d_only: list[str] = []
    for cat in conflicting_cats:
        ordered_q_only.extend(q_only_by_cat[cat])
        ordered_d_only.extend(d_only_by_cat[cat])
    for k in q_only_keys:
        if k[0] not in conflicting_cats:
            ordered_q_only.append(q_map[k])
    for k in d_only_keys:
        if k[0] not in conflicting_cats:
            ordered_d_only.append(d_map[k])

    query_only = ordered_q_only[:8]
    doc_only = ordered_d_only[:8]

    if conflicting_cats:
        parts: list[str] = []
        for cat in conflicting_cats[:4]:
            qv = ", ".join(q_only_by_cat[cat][:3])
            dv = ", ".join(d_only_by_cat[cat][:3])
            parts.append(f"新 {qv} ≠ 舊 {dv}")
        summary = "; ".join(parts)
    else:
        q_txt = ", ".join(query_only[:4])
        d_txt = ", ".join(doc_only[:4])
        summary = f"新: {q_txt} | 舊: {d_txt}"

    return SpecDiffResult(
        has_diff=True,
        penalty=0.0,
        summary=summary,
        query_only=query_only,
        doc_only=doc_only,
    )


def spec_diff_rank_score(raw_score: float, diff: SpecDiffResult) -> float:
    """Apply a minimal tie-break penalty for sorting so exact-spec matches win
    over mismatched-spec versions of the same requirement without letting
    low-relevance no-number noise docs displace a genuine Top-1 match."""
    if not diff.has_diff:
        return round(raw_score, 4)
    return round(max(0.0, raw_score - 0.02), 4)


def apply_spec_diff_penalty(raw_score: float, diff: SpecDiffResult) -> float:
    """Return unpenalized similarity score; spec differences are reported in Spec Diff Detail."""
    del diff
    return round(raw_score, 4)
