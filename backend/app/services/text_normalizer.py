import re
import unicodedata

# Common English and French stopwords to reduce noise in BM25 and highlight terms.
# Technical abbreviations (sw, hw, me, ee, om, te, os, dc, ac, v, a) are intentionally excluded.
STOPWORDS: frozenset[str] = frozenset(
    {
        # English
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
        "can", "could", "did", "do", "does", "for", "from", "had", "has", "have",
        "in", "into", "is", "it", "its", "may", "might", "must", "no", "not", "of",
        "on", "or", "shall", "should", "such", "than", "that", "the", "their",
        "them", "then", "there", "these", "they", "this", "to", "under", "was",
        "were", "when", "where", "which", "while", "will", "with", "within", "without",
        # French
        "au", "aux", "avec", "ce", "ces", "cette", "dans", "de", "des", "doit",
        "doivent", "du", "elle", "en", "est", "et", "etre", "être", "il", "ils",
        "la", "le", "les", "leur", "leurs", "lors", "mais", "ne", "ou", "par",
        "pas", "pour", "plus", "que", "qui", "sa", "sans", "se", "selon", "ses",
        "son", "sont", "sur", "un", "une", "vos", "votre",
    }
)

# Preserves codes like SMT8.2, UTE-80-811, 2560x1440, -40°C, 9.5V, B14, 6860, ISO, 10605
_TOKEN_RE = re.compile(
    r"(?:-\d+(?:[.,]\d+)?\s*°\s*[cCfF]"
    r"|\d+(?:[.,]\d+)?\s*(?:kV|mV|V|mA|A|kHz|MHz|Hz|ms|µs|us|ns|mm|cm|px|dB|N|%|°C)\b"
    r"|\b\d+x\d+\b"
    r"|[A-Za-zÀ-ÖØ-öø-ÿ0-9]+(?:[._/-][A-Za-zÀ-ÖØ-öø-ÿ0-9]+)*)",
    re.UNICODE,
)

# Repair obvious mid-word line breaks from PDF/DOORS table copy-paste, e.g. "REQUIREME\nT"
_BROKEN_WORD_RE = re.compile(r"\b([A-Za-z]{4,})\n([A-Za-z]{1,2})\b")
_STICKY_BOUNDARY_RE = re.compile(r"([a-z0-9\"])([A-Z][a-z]{2,})")
_STICKY_SUFFIX_LOWER_RE = re.compile(r"(_[A-Za-z])([a-z]{2,})\b")
_STICKY_SUFFIX_UPPER_RE = re.compile(r"(_[A-Za-z])([A-Z]{2,})\b")
_WHITESPACE_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")

PRESERVED_SHORT_TECH: frozenset[str] = frozenset(
    {"sw", "hw", "me", "ee", "om", "te", "os", "dc", "ac", "io", "id", "2d", "3d"}
)


def normalize_for_indexing(text: str) -> str:
    """Clean copy-paste artifacts for embedding/BM25 without altering displayed original text."""
    if not text:
        return ""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    cleaned = cleaned.replace("\t", " ")
    # Fix broken mid-word newlines (e.g. "REQUIREME\nT" -> "REQUIREMENT")
    cleaned = _BROKEN_WORD_RE.sub(r"\1\2", cleaned)
    # Normalize unicode quotation marks / dashes
    cleaned = cleaned.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    cleaned = cleaned.replace("–", "-").replace("—", "-").replace("−", "-")
    # Collapse spaces line by line and remove excessive blank lines
    lines = [_WHITESPACE_RE.sub(" ", line).strip() for line in cleaned.split("\n")]
    cleaned = "\n".join(line for line in lines if line)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def _strip_accents(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenize English/French engineering text while keeping standards codes and specs."""
    normalized = normalize_for_indexing(text)
    if not normalized:
        return []
    # Separate stuck boundaries such as `17"_Xcan`, `17"_Xis`, `17"_XPCBA`
    expanded = _STICKY_SUFFIX_LOWER_RE.sub(r"\1 \2", normalized)
    expanded = _STICKY_SUFFIX_UPPER_RE.sub(r"\1 \2", expanded)
    expanded = _STICKY_BOUNDARY_RE.sub(r"\1 \2", expanded)
    tokens: list[str] = []
    for raw_tok in _TOKEN_RE.findall(expanded):
        tok = raw_tok.lower().strip("._/")
        if not re.match(r"^-\d", tok):
            tok = tok.strip("-")
        else:
            tok = tok.rstrip("-")
        tok = re.sub(r"\s+", "", tok)
        if not tok:
            continue
        # Keep comma-decimal european numbers aligned: 9,5v -> 9.5v
        if re.match(r"^\d+,\d+", tok):
            tok = tok.replace(",", ".")
        plain = _strip_accents(tok)
        if tok in STOPWORDS or plain in STOPWORDS:
            continue
        if len(tok) == 1 and not tok.isdigit():
            continue
        if len(tok) == 2 and tok not in PRESERVED_SHORT_TECH and not any(c.isdigit() for c in tok):
            continue
        tokens.append(tok)
        # Also index sub-parts of hyphenated/dotted codes (e.g. UTE-80-811 -> ute, 80, 811)
        if any(sep in tok for sep in ("-", "/", "_")):
            for part in re.split(r"[-/_]+", tok):
                if len(part) >= 2 and part not in STOPWORDS and part != tok:
                    tokens.append(part)
    return tokens


def find_matched_terms(query: str, document: str, max_terms: int = 12) -> list[str]:
    """Return distinct significant overlapping terms between query and document for highlighting."""
    q_tokens = tokenize_for_bm25(query)
    if not q_tokens:
        return []
    d_tokens = set(tokenize_for_bm25(document))
    d_plain = {_strip_accents(t) for t in d_tokens}

    matched: list[str] = []
    seen: set[str] = set()
    for tok in q_tokens:
        if len(tok) < 2 and not tok.isdigit():
            continue
        plain = _strip_accents(tok)
        if plain in seen:
            continue
        if tok in d_tokens or plain in d_plain:
            seen.add(plain)
            matched.append(tok)
            if len(matched) >= max_terms:
                break
    return matched
