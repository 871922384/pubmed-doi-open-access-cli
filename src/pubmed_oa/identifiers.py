"""Identifier normalisation for DOI, PMID and PMCID values.

The module accepts the messy forms people paste into a terminal and returns one
canonical representation per identifier type. It never performs network access.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

IdentifierKind = Literal["doi", "pmid", "pmcid"]

DEFAULT_DOI_RESOLVER = "https://doi.org/"

_DOI_BODY = re.compile(r"^10\.\d{4,9}/\S+$")
_PMID_BODY = re.compile(r"^\d{1,9}$")
_PMCID_BODY = re.compile(r"^PMC\d{1,9}$", re.IGNORECASE)


class IdentifierError(ValueError):
    """Raised when a string is not a recognisable DOI, PMID or PMCID."""


@dataclass(frozen=True)
class Identifier:
    """A normalised identifier and the kind it belongs to."""

    kind: IdentifierKind
    value: str

    @property
    def url(self) -> str:
        """Official landing-page URL for the identifier."""
        if self.kind == "doi":
            return DEFAULT_DOI_RESOLVER + self.value
        if self.kind == "pmcid":
            return f"https://www.ncbi.nlm.nih.gov/pmc/articles/{self.value}/"
        return f"https://pubmed.ncbi.nlm.nih.gov/{self.value}/"

    def __str__(self) -> str:
        return self.value


_DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi.org/",
    "dx.doi.org/",
    "doi:",
)


def normalize_doi(raw: str) -> str:
    """Return a bare, lowercase DOI such as ``10.1371/journal.pone.0000217``.

    Accepts ``https://doi.org/...``, ``doi:...``, ``DOI: ...`` and bare DOIs.
    Trailing punctuation copied from prose (``.``, ``,``, ``;``, ``)``) is
    trimmed.
    """
    value = _clean(raw)
    lowered = value.lower()
    for prefix in _DOI_PREFIXES:
        if lowered.startswith(prefix):
            value = value[len(prefix) :]
            break
    value = value.strip().strip("\"'<>")
    while value and value[-1] in ".,;:)]}":
        value = value[:-1].rstrip()
    if not _DOI_BODY.match(value):
        raise IdentifierError(f"not a valid DOI: {raw!r}")
    if any(ch.isspace() for ch in value):
        raise IdentifierError(f"not a valid DOI: {raw!r}")
    return value.lower()


def normalize_pmid(raw: str) -> str:
    """Return a bare numeric PMID string (``PMID: 12345`` -> ``12345``)."""
    value = _clean(raw)
    lowered = value.lower()
    for prefix in ("pmid:", "pmid", "pubmed:"):
        if lowered.startswith(prefix):
            value = value[len(prefix) :]
            break
    value = value.strip()
    if not _PMID_BODY.match(value):
        raise IdentifierError(f"not a valid PMID: {raw!r}")
    return str(int(value))


def normalize_pmcid(raw: str) -> str:
    """Return an uppercase PMCID (``pmc123456`` -> ``PMC123456``)."""
    value = _clean(raw)
    lowered = value.lower()
    for prefix in ("pmcid:", "pmcid", "pmc:"):
        if lowered.startswith(prefix):
            value = value[len(prefix) :]
            break
    value = value.strip()
    if not _PMCID_BODY.match(value):
        raise IdentifierError(f"not a valid PMCID: {raw!r}")
    return "PMC" + str(int(value[3:]))


def parse_identifier(raw: str) -> Identifier:
    """Detect and normalise any supported identifier.

    Detection order is DOI, PMCID, PMID. A bare number is treated as a PMID.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise IdentifierError("identifier must be a non-empty string")
    value = _clean(raw)
    lowered = value.lower()

    if (
        lowered.startswith("10.")
        or lowered.startswith("doi:")
        or lowered.startswith("doi.org/")
        or "doi.org/" in lowered
    ):
        return Identifier("doi", normalize_doi(value))
    if lowered.startswith("pmc") or lowered.startswith("pmcid"):
        return Identifier("pmcid", normalize_pmcid(value))
    if lowered.startswith("pmid") or lowered.startswith("pubmed"):
        return Identifier("pmid", normalize_pmid(value))
    if _PMID_BODY.match(value):
        return Identifier("pmid", normalize_pmid(value))
    if _DOI_BODY.match(value):
        return Identifier("doi", normalize_doi(value))
    raise IdentifierError(f"unrecognised identifier: {raw!r}")


def detect_identifier(raw: str) -> IdentifierKind | None:
    """Return the identifier kind, or ``None`` instead of raising."""
    try:
        return parse_identifier(raw).kind
    except IdentifierError:
        return None


def _clean(raw: str) -> str:
    return re.sub(r"\s+", "", raw.strip())
