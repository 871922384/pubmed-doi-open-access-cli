"""pubmed_oa: dependency-free biomedical citation and Open Access toolkit."""

from .clients import (
    ApiError,
    CrossrefClient,
    DoajClient,
    EuropePmcClient,
    HttpClient,
    OpenAlexClient,
    Resolver,
)
from .formatters import (
    format_bibtex,
    format_bibtex_many,
    format_json,
    format_ris,
    format_ris_many,
    format_summary,
    make_citation_key,
)
from .identifiers import (
    Identifier,
    IdentifierError,
    detect_identifier,
    normalize_doi,
    normalize_pmcid,
    normalize_pmid,
    parse_identifier,
)

__version__ = "1.0.0"

__all__ = [
    "ApiError",
    "CrossrefClient",
    "DoajClient",
    "EuropePmcClient",
    "HttpClient",
    "Identifier",
    "IdentifierError",
    "OpenAlexClient",
    "Resolver",
    "detect_identifier",
    "format_bibtex",
    "format_bibtex_many",
    "format_json",
    "format_ris",
    "format_ris_many",
    "format_summary",
    "make_citation_key",
    "normalize_doi",
    "normalize_pmcid",
    "normalize_pmid",
    "parse_identifier",
    "__version__",
]
