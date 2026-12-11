"""Render normalised work metadata as BibTeX, RIS, JSON or a short summary.

The formatters are deliberately conservative: they emit the fields every common
reference manager understands, keep UTF-8 text intact, and use a deterministic
citation key so repeated exports produce identical output.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "make_citation_key",
    "format_bibtex",
    "format_bibtex_many",
    "format_ris",
    "format_ris_many",
    "format_json",
    "format_json_many",
    "format_summary",
]

_STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
    "without",
    "among",
    "after",
    "before",
    "during",
    "via",
    "using",
}

_LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def _ascii_slug(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value)
    ascii_text = folded.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", ascii_text.lower())


def _latex_escape(value: str) -> str:
    if not value:
        return ""
    out = value.replace("\\", "\x00")
    for char, replacement in _LATEX_ESCAPES.items():
        if char == "\\":
            continue
        out = out.replace(char, replacement)
    return out.replace("\x00", _LATEX_ESCAPES["\\"])


def _author_name(person: Mapping[str, Any]) -> str:
    family = str(person.get("family") or "").strip()
    given = str(person.get("given") or "").strip()
    if family and given:
        return f"{family}, {given}"
    if family:
        return family
    return str(person.get("name") or "").strip()


def _surname(person: Mapping[str, Any]) -> str:
    family = str(person.get("family") or "").strip()
    if family:
        return family
    name = str(person.get("name") or "").strip()
    if not name:
        return ""
    if "," in name:
        return name.split(",", 1)[0].strip()
    return name.split()[-1] if name.split() else name


def make_citation_key(work: Mapping[str, Any], used: set[str] | None = None) -> str:
    """Build a stable key such as ``smith2024effect``.

    Collisions inside one export are resolved with ``a``, ``b``, ... suffixes.
    """
    authors: Sequence[Mapping[str, Any]] = work.get("authors") or []
    surname = _surname(authors[0]) if authors else ""
    if not surname:
        surname = "anonymous"
    year = work.get("year")
    year_text = str(year) if year else "nd"

    keyword = ""
    for word in re.split(r"[^A-Za-z0-9]+", str(work.get("title") or "")):
        slug = _ascii_slug(word)
        if len(slug) >= 4 and slug not in _STOP_WORDS:
            keyword = slug
            break

    key = f"{_ascii_slug(surname) or 'anonymous'}{year_text}{keyword}"[:60]
    if used is None:
        return key
    candidate = key
    suffix = 0
    while candidate in used:
        suffix += 1
        candidate = f"{key}{chr(ord('a') + min(suffix - 1, 25))}"
    used.add(candidate)
    return candidate


def _bib_fields(work: Mapping[str, Any], key: str) -> list[tuple[str, str]]:
    fields: list[tuple[str, str]] = []
    authors = [name for name in (_author_name(person) for person in work.get("authors") or []) if name]
    if authors:
        fields.append(("author", " and ".join(authors)))
    fields.append(("title", str(work.get("title") or "Untitled")))
    if work.get("journal"):
        fields.append(("journal", str(work["journal"])))
    if work.get("year"):
        fields.append(("year", str(work["year"])))
    if work.get("volume"):
        fields.append(("volume", str(work["volume"])))
    if work.get("issue"):
        fields.append(("number", str(work["issue"])))
    if work.get("pages"):
        pages = str(work["pages"])
        fields.append(("pages", pages if "--" in pages else pages.replace("-", "--")))
    if work.get("publisher"):
        fields.append(("publisher", str(work["publisher"])))
    if work.get("doi"):
        fields.append(("doi", str(work["doi"])))
    if work.get("issn"):
        fields.append(("issn", str(work["issn"])))
    if work.get("pmid"):
        fields.append(("pmid", str(work["pmid"])))
    if work.get("pmcid"):
        fields.append(("pmcid", str(work["pmcid"])))
    if work.get("url"):
        fields.append(("url", str(work["url"])))
    if work.get("abstract"):
        fields.append(("abstract", str(work["abstract"])))
    if work.get("keywords"):
        fields.append(("keywords", ", ".join(str(k) for k in work["keywords"])))
    return fields


def format_bibtex(work: Mapping[str, Any], *, key: str | None = None) -> str:
    """Render one record as a standard ``@article`` entry."""
    citation_key = key or make_citation_key(work)
    lines = [f"@article{{{citation_key},"]
    fields = _bib_fields(work, citation_key)
    for index, (name, value) in enumerate(fields):
        escaped = _latex_escape(value)
        comma = "," if index < len(fields) - 1 else ""
        lines.append(f"  {name} = {{{escaped}}}{comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def format_bibtex_many(works: Iterable[Mapping[str, Any]]) -> str:
    used: set[str] = set()
    entries = [format_bibtex(work, key=make_citation_key(work, used)) for work in works]
    return "\n".join(entries)


def format_ris(work: Mapping[str, Any]) -> str:
    """Render one record as RIS 2.0 (``TY  - JOUR`` ... ``ER  - ``)."""

    def add(tag: str, value: Any) -> None:
        text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
        if text:
            lines.append(f"{tag}  - {text}")

    lines: list[str] = ["TY  - JOUR"]
    for person in work.get("authors") or []:
        add("AU", _author_name(person))
    add("TI", work.get("title"))
    add("JO", work.get("journal"))
    add("PY", work.get("year"))
    add("VL", work.get("volume"))
    add("IS", work.get("issue"))
    add("SP", work.get("first_page"))
    add("EP", work.get("last_page"))
    add("DO", work.get("doi"))
    add("UR", work.get("url"))
    add("AB", work.get("abstract"))
    for keyword in work.get("keywords") or []:
        add("KW", keyword)
    if work.get("issn"):
        add("SN", work.get("issn"))
    if work.get("pmid"):
        add("AN", f"PMID:{work['pmid']}")
    if work.get("pmcid"):
        add("AN", f"PMCID:{work['pmcid']}")
    add("DB", "PubMed")
    lines.append("ER  - ")
    return "\n".join(lines) + "\n"


def format_ris_many(works: Iterable[Mapping[str, Any]]) -> str:
    return "\n".join(format_ris(work) for work in works)


def _public(work: Mapping[str, Any]) -> dict[str, Any]:
    return {key: work[key] for key in work if key not in {"query", "identifier"}} | {
        "query": work.get("query", ""),
        "identifier": work.get("identifier", {}),
    }


def format_json(work: Mapping[str, Any]) -> str:
    """Render one record as UTF-8 JSON with stable key order."""
    return json.dumps(_public(work), ensure_ascii=False, indent=2)


def format_json_many(works: Iterable[Mapping[str, Any]]) -> str:
    return json.dumps([_public(work) for work in works], ensure_ascii=False, indent=2)


def format_summary(work: Mapping[str, Any]) -> str:
    """Human-readable multi-line summary with official OA links."""
    lines: list[str] = []
    lines.append(f"Title: {work.get('title') or 'Untitled'}")
    authors = [_author_name(person) for person in work.get("authors") or []]
    authors = [name for name in authors if name]
    if authors:
        shown = authors[:6]
        suffix = f" (+{len(authors) - 6} more)" if len(authors) > 6 else ""
        lines.append("Authors: " + "; ".join(shown) + suffix)
    journal_bits = [str(work.get("journal") or "").strip()]
    if work.get("year"):
        journal_bits.append(str(work["year"]))
    journal_line = ", ".join(bit for bit in journal_bits if bit)
    if journal_line:
        lines.append(f"Journal: {journal_line}")
    location = ""
    if work.get("volume"):
        location += str(work["volume"])
    if work.get("issue"):
        location += f"({work['issue']})"
    if work.get("pages"):
        location += f": {work['pages']}"
    if location:
        lines.append(f"Citation: {location}")
    if work.get("doi"):
        lines.append(f"DOI: {work['doi']}")
    ids = []
    if work.get("pmid"):
        ids.append(f"PMID {work['pmid']}")
    if work.get("pmcid"):
        ids.append(f"PMCID {work['pmcid']}")
    if ids:
        lines.append("IDs: " + " | ".join(ids))
    status = str(work.get("oa_status") or "unknown")
    lines.append(f"Open access: {status}")
    links = list(work.get("oa_urls") or [])
    if links:
        lines.append("Official OA links:")
        for link in links:
            kind = str(link.get("kind") or "html").upper()
            lines.append(f"  - [{kind}] {link.get('source') or 'OA source'}: {link.get('url')}")
    licenses = list(work.get("licenses") or [])
    if licenses:
        lines.append("Licences: " + ", ".join(str(item.get("url")) for item in licenses))
    if work.get("sources"):
        lines.append("Metadata sources: " + ", ".join(str(s) for s in work["sources"]))
    return "\n".join(lines)
