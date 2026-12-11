"""Polite, dependency-free clients for public scholarly metadata APIs.

Only four official HTTPS endpoints are ever contacted:

* ``api.crossref.org``      - DOI metadata and licence statements
* ``www.ebi.ac.uk``         - Europe PMC search and OA full-text links
* ``api.openalex.org``      - OpenAlex works and OA locations
* ``doaj.org``              - DOAJ article metadata for OA journals
* ``www.ncbi.nlm.nih.gov``  - canonical PubMed Central record links

No scraping, no browser automation, no access-control circumvention, and no
full-text downloads: the clients read public metadata and official OA links
only.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any, Iterable, Mapping

from .identifiers import Identifier, parse_identifier

__all__ = [
    "ALLOWED_HOSTS",
    "USER_AGENT",
    "ApiError",
    "HttpClient",
    "CrossrefClient",
    "EuropePmcClient",
    "OpenAlexClient",
    "DoajClient",
    "Resolver",
    "parse_crossref",
    "parse_europepmc_record",
    "parse_openalex_work",
    "parse_doaj_article",
    "strip_markup",
]

VERSION = "1.0.0"
USER_AGENT = (
    f"pubmed-doi-open-access-cli/{VERSION} "
    "(+https://github.com/871922384/pubmed-doi-open-access-cli; "
    "+https://jikeyan.cn/)"
)
ALLOWED_HOSTS = frozenset(
    {
        "api.crossref.org",
        "www.ebi.ac.uk",
        "api.openalex.org",
        "doaj.org",
        "www.ncbi.nlm.nih.gov",
    }
)
DEFAULT_TIMEOUT = 20.0


class ApiError(RuntimeError):
    """A structured error raised for transport, HTTP or payload failures."""

    def __init__(
        self,
        message: str,
        *,
        url: str | None = None,
        status: int | None = None,
        source: str | None = None,
    ) -> None:
        super().__init__(message)
        self.url = url
        self.status = status
        self.source = source

    def __str__(self) -> str:
        parts = [super().__str__()]
        if self.source:
            parts.append(f"source={self.source}")
        if self.status:
            parts.append(f"status={self.status}")
        return " | ".join(parts)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def strip_markup(value: str | None) -> str:
    """Turn JATS/HTML fragments into plain text with collapsed whitespace."""
    if not value:
        return ""
    if "<" in value and ">" in value:
        parser = _TextExtractor()
        parser.feed(value)
        parser.close()
        value = "".join(parser.parts)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def _first(values: Iterable[Any] | None) -> str:
    if not values:
        return ""
    for value in values:
        if isinstance(value, str) and value.strip():
            return strip_markup(value)
    return ""


def _as_int(value: Any) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _split_pages(page: str | None) -> tuple[str, str]:
    if not page:
        return "", ""
    page = page.strip()
    match = re.match(r"^([A-Za-z]?\d+[A-Za-z0-9]*)\s*[-\u2013]\s*([A-Za-z]?\d+[A-Za-z0-9]*)$", page)
    if match:
        return match.group(1), match.group(2)
    return page, ""


def _dedupe_links(links: Iterable[Mapping[str, str]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for link in links:
        url = (link.get("url") or "").strip()
        if not url.startswith("https://"):
            continue
        if url in seen:
            continue
        seen.add(url)
        result.append(
            {
                "source": link.get("source", ""),
                "url": url,
                "kind": link.get("kind", "html"),
            }
        )
    return result


def _authors_from_names(names: Iterable[str]) -> list[dict[str, str]]:
    return [{"family": "", "given": "", "name": str(name).strip()} for name in names if str(name).strip()]


class HttpClient:
    """Minimal JSON-over-HTTPS client with a fixed, polite User-Agent."""

    def __init__(self, *, timeout: float = DEFAULT_TIMEOUT, user_agent: str = USER_AGENT) -> None:
        self.timeout = timeout
        self.user_agent = user_agent

    def fetch_json(
        self, url: str, params: Mapping[str, Any] | None = None, *, source: str = ""
    ) -> Any:
        if params:
            query = urllib.parse.urlencode(params, doseq=True)
            url = f"{url}{'&' if '?' in url else '?'}{query}"
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
            raise ApiError(f"refused non-official URL: {url}", url=url, source=source)
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:  # pragma: no cover - defensive
                detail = ""
            raise ApiError(
                f"HTTP {exc.code} from {parsed.hostname}{detail and ': ' + detail}",
                url=url,
                status=exc.code,
                source=source or parsed.hostname,
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ApiError(
                f"network error contacting {parsed.hostname}: {exc}",
                url=url,
                source=source or parsed.hostname,
            ) from exc
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(
                f"invalid JSON from {parsed.hostname}",
                url=url,
                source=source or parsed.hostname,
            ) from exc


# ---------------------------------------------------------------------------
# Crossref
# ---------------------------------------------------------------------------


def parse_crossref(message: Mapping[str, Any]) -> dict[str, Any]:
    """Normalise a Crossref ``message`` object into the shared work shape."""
    authors: list[dict[str, str]] = []
    for person in message.get("author") or []:
        if not isinstance(person, Mapping):
            continue
        family = strip_markup(person.get("family"))
        given = strip_markup(person.get("given"))
        name = strip_markup(person.get("name"))
        if family or given:
            authors.append({"family": family, "given": given, "name": f"{given} {family}".strip()})
        elif name:
            authors.append({"family": "", "given": "", "name": name})

    issued = message.get("issued") or {}
    parts = issued.get("date-parts") or [[]]
    year = _as_int(parts[0][0]) if parts and parts[0] else None
    pages = message.get("page") or ""
    first_page, last_page = _split_pages(pages)
    licenses = []
    for item in message.get("license") or []:
        url = (item.get("URL") or "").strip() if isinstance(item, Mapping) else ""
        if url.startswith("https://"):
            licenses.append({"url": url, "content_version": item.get("content-version", "")})

    return {
        "title": _first(message.get("title")),
        "authors": authors,
        "journal": _first(message.get("container-title")),
        "publisher": strip_markup(message.get("publisher")),
        "year": year,
        "volume": strip_markup(message.get("volume")),
        "issue": strip_markup(message.get("issue")),
        "pages": pages,
        "first_page": first_page,
        "last_page": last_page,
        "doi": (message.get("DOI") or "").lower(),
        "pmid": "",
        "pmcid": "",
        "issn": _first(message.get("ISSN")),
        "abstract": strip_markup(message.get("abstract")),
        "url": message.get("URL") or "",
        "type": strip_markup(message.get("type")),
        "oa_status": "unknown",
        "oa_urls": [],
        "licenses": licenses,
        "keywords": [strip_markup(s) for s in message.get("subject") or [] if strip_markup(s)],
        "sources": ["Crossref"],
    }


class CrossrefClient:
    BASE = "https://api.crossref.org/works/"

    def __init__(self, http: HttpClient | None = None) -> None:
        self.http = http or HttpClient()

    def work_by_doi(self, doi: str) -> dict[str, Any]:
        payload = self.http.fetch_json(
            self.BASE + urllib.parse.quote(doi, safe="/"), source="Crossref"
        )
        message = payload.get("message") if isinstance(payload, Mapping) else None
        if not isinstance(message, Mapping):
            raise ApiError("Crossref response missing 'message'", source="Crossref")
        work = parse_crossref(message)
        work["doi"] = work["doi"] or doi.lower()
        return work


# ---------------------------------------------------------------------------
# Europe PMC
# ---------------------------------------------------------------------------


def parse_europepmc_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Normalise one Europe PMC ``resultType=core`` record."""
    authors: list[dict[str, str]] = []
    author_list = (record.get("authorList") or {}).get("author") or []
    for person in author_list:
        if not isinstance(person, Mapping):
            continue
        family = strip_markup(person.get("lastName"))
        given = strip_markup(person.get("firstName"))
        name = strip_markup(person.get("fullName"))
        if family or given:
            authors.append({"family": family, "given": given, "name": name or f"{given} {family}".strip()})
        elif name:
            authors.append({"family": "", "given": "", "name": name})
    if not authors:
        authors = _authors_from_names(
            part.strip() for part in str(record.get("authorString") or "").rstrip(".").split(",")
        )

    journal_info = record.get("journalInfo") or {}
    journal = ((journal_info.get("journal") or {}).get("title")) or record.get("journalTitle") or ""
    year = _as_int(record.get("pubYear")) or _as_int(journal_info.get("yearOfPublication"))
    pages = record.get("pageInfo") or ""
    first_page, last_page = _split_pages(pages)
    doi = (record.get("doi") or "").lower()
    pmid = str(record.get("pmid") or "")
    pmcid = str(record.get("pmcid") or "")

    oa_links: list[dict[str, str]] = []
    for item in (record.get("fullTextUrlList") or {}).get("fullTextUrl") or []:
        if not isinstance(item, Mapping):
            continue
        availability = str(item.get("availability") or "").strip().lower()
        code = str(item.get("availabilityCode") or "").strip().upper()
        if code not in {"OA", "F"} and availability not in {"open access", "free"}:
            continue
        style = str(item.get("documentStyle") or "").strip().lower()
        kind = "pdf" if "pdf" in style else "html"
        oa_links.append(
            {
                "source": strip_markup(str(item.get("site") or "").replace("_", " "))
                or "Europe PMC",
                "url": item.get("url") or "",
                "kind": kind,
            }
        )
    if pmcid:
        oa_links.append(
            {
                "source": "PubMed Central",
                "url": f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}/",
                "kind": "html",
            }
        )

    is_oa = str(record.get("isOpenAccess") or "").upper() == "Y"
    return {
        "title": strip_markup(record.get("title")),
        "authors": authors,
        "journal": strip_markup(journal),
        "publisher": "",
        "year": year,
        "volume": strip_markup(journal_info.get("volume")),
        "issue": strip_markup(journal_info.get("issue")),
        "pages": pages,
        "first_page": first_page,
        "last_page": last_page,
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "issn": strip_markup((journal_info.get("journal") or {}).get("issn")),
        "abstract": strip_markup(record.get("abstractText")),
        "url": f"https://europepmc.org/article/{record.get('source') or 'MED'}/{record.get('id') or pmid or pmcid}",
        "type": _first((record.get("pubTypeList") or {}).get("pubType")),
        "oa_status": "open" if is_oa else "closed",
        "oa_urls": _dedupe_links(oa_links),
        "licenses": [{"url": record["license"], "content_version": ""}]
        if str(record.get("license") or "").startswith("https://")
        else [],
        "keywords": [strip_markup(k) for k in record.get("keywordList", {}).get("keyword", []) or []],
        "sources": ["Europe PMC"],
    }


class EuropePmcClient:
    BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

    def __init__(self, http: HttpClient | None = None) -> None:
        self.http = http or HttpClient()

    def search(self, query: str, *, limit: int = 10, open_access: bool = False) -> list[dict[str, Any]]:
        if not query.strip():
            raise ValueError("query must not be empty")
        limit = max(1, min(int(limit), 100))
        full_query = f"({query}) AND (OPEN_ACCESS:y)" if open_access else query
        payload = self.http.fetch_json(
            self.BASE,
            {
                "query": full_query,
                "format": "json",
                "resultType": "core",
                "pageSize": str(limit),
            },
            source="Europe PMC",
        )
        results = ((payload.get("resultList") or {}).get("result")) if isinstance(payload, Mapping) else None
        if results is None:
            raise ApiError("Europe PMC response missing resultList", source="Europe PMC")
        return [parse_europepmc_record(item) for item in results if isinstance(item, Mapping)]

    def first_by_query(self, query: str) -> dict[str, Any] | None:
        records = self.search(query, limit=1)
        return records[0] if records else None

    def by_pmid(self, pmid: str) -> dict[str, Any] | None:
        return self.first_by_query(f"EXT_ID:{pmid} AND SRC:MED")

    def by_pmcid(self, pmcid: str) -> dict[str, Any] | None:
        return self.first_by_query(f"PMCID:{pmcid}")

    def by_doi(self, doi: str) -> dict[str, Any] | None:
        return self.first_by_query(f'DOI:"{doi}"')


# ---------------------------------------------------------------------------
# OpenAlex
# ---------------------------------------------------------------------------


def _openalex_id_tail(value: str) -> str:
    segment = str(value or "").rstrip("/").rsplit("/", 1)[-1]
    match = re.search(r"(\d+)$", segment)
    return match.group(1) if match else ""


def parse_openalex_work(work: Mapping[str, Any]) -> dict[str, Any]:
    """Normalise an OpenAlex work object, keeping only official OA locations."""
    authors: list[dict[str, str]] = []
    for authorship in work.get("authorships") or []:
        if not isinstance(authorship, Mapping):
            continue
        person = authorship.get("author") or {}
        name = strip_markup(person.get("display_name"))
        if name:
            authors.append({"family": "", "given": "", "name": name})

    source = ((work.get("primary_location") or {}).get("source") or {})
    biblio = work.get("biblio") or {}
    first_page = str(biblio.get("first_page") or "")
    last_page = str(biblio.get("last_page") or "")
    ids = work.get("ids") or {}
    doi = (work.get("doi") or "").replace("https://doi.org/", "").lower()

    oa_links: list[dict[str, str]] = []
    seen_locations: set[str] = set()
    for location in [work.get("best_oa_location"), work.get("primary_location")] + list(
        work.get("locations") or []
    ):
        if not isinstance(location, Mapping) or not location.get("is_oa"):
            continue
        for key, kind in (("pdf_url", "pdf"), ("landing_page_url", "html")):
            url = (location.get(key) or "").strip()
            if url.startswith("https://") and url not in seen_locations:
                seen_locations.add(url)
                oa_links.append(
                    {
                        "source": strip_markup((location.get("source") or {}).get("display_name"))
                        or "OpenAlex",
                        "url": url,
                        "kind": kind,
                    }
                )

    oa_status = str((work.get("open_access") or {}).get("oa_status") or "unknown")
    return {
        "title": strip_markup(work.get("title") or work.get("display_name")),
        "authors": authors,
        "journal": strip_markup(source.get("display_name")),
        "publisher": strip_markup(source.get("host_organization_name")),
        "year": _as_int(work.get("publication_year")),
        "volume": str(biblio.get("volume") or ""),
        "issue": str(biblio.get("issue") or ""),
        "pages": f"{first_page}-{last_page}" if first_page and last_page else first_page,
        "first_page": first_page,
        "last_page": last_page,
        "doi": doi,
        "pmid": _openalex_id_tail(ids.get("pmid", "")),
        "pmcid": "PMC" + _openalex_id_tail(ids.get("pmcid", ""))
        if _openalex_id_tail(ids.get("pmcid", ""))
        else "",
        "issn": _first((source.get("issn_l"),)),
        "abstract": "",
        "url": work.get("id") or "",
        "type": work.get("type") or "",
        "oa_status": oa_status,
        "oa_urls": _dedupe_links(oa_links),
        "licenses": [],
        "keywords": [
            strip_markup(item.get("display_name") if isinstance(item, Mapping) else str(item))
            for item in (work.get("keywords") or [])
            if strip_markup(item.get("display_name") if isinstance(item, Mapping) else str(item))
        ],
        "sources": ["OpenAlex"],
    }


class OpenAlexClient:
    BASE = "https://api.openalex.org/works/"

    def __init__(self, http: HttpClient | None = None) -> None:
        self.http = http or HttpClient()

    def _get(self, path: str) -> dict[str, Any]:
        payload = self.http.fetch_json(self.BASE + path, source="OpenAlex")
        if not isinstance(payload, Mapping):
            raise ApiError("OpenAlex response is not an object", source="OpenAlex")
        return parse_openalex_work(payload)

    def work_by_doi(self, doi: str) -> dict[str, Any]:
        return self._get("doi:" + urllib.parse.quote(doi, safe="/"))

    def work_by_pmid(self, pmid: str) -> dict[str, Any]:
        return self._get("pmid:" + urllib.parse.quote(pmid, safe=""))

    def work_by_pmcid(self, pmcid: str) -> dict[str, Any]:
        return self._get("pmcid:" + urllib.parse.quote(pmcid, safe=""))


# ---------------------------------------------------------------------------
# DOAJ
# ---------------------------------------------------------------------------


def parse_doaj_article(article: Mapping[str, Any]) -> dict[str, Any]:
    """Normalise one DOAJ article result (``bibjson`` container)."""
    bib = article.get("bibjson") or {}
    journal = bib.get("journal") or {}
    authors = _authors_from_names(
        person.get("name", "") for person in bib.get("author") or [] if isinstance(person, Mapping)
    )
    doi = ""
    issn = ""
    for item in bib.get("identifier") or []:
        if not isinstance(item, Mapping):
            continue
        if item.get("type") == "doi":
            doi = str(item.get("id") or "").lower()
        elif item.get("type") in {"pissn", "eissn"} and not issn:
            issn = str(item.get("id") or "")

    links: list[dict[str, str]] = []
    for item in bib.get("link") or []:
        if not isinstance(item, Mapping):
            continue
        if str(item.get("type") or "").lower() != "fulltext":
            continue
        content_type = str(item.get("content_type") or "").lower()
        links.append(
            {
                "source": strip_markup(journal.get("title")) or "DOAJ",
                "url": item.get("url") or "",
                "kind": "pdf" if "pdf" in content_type else "html",
            }
        )

    first_page = str(bib.get("start_page") or "")
    last_page = str(bib.get("end_page") or "")
    return {
        "title": strip_markup(bib.get("title")),
        "authors": authors,
        "journal": strip_markup(journal.get("title")),
        "publisher": strip_markup(journal.get("publisher")),
        "year": _as_int(bib.get("year")),
        "volume": str(journal.get("volume") or ""),
        "issue": str(journal.get("number") or ""),
        "pages": f"{first_page}-{last_page}" if first_page and last_page else first_page,
        "first_page": first_page,
        "last_page": last_page,
        "doi": doi,
        "pmid": "",
        "pmcid": "",
        "issn": issn or strip_markup(journal.get("issn")),
        "abstract": strip_markup(bib.get("abstract")),
        "url": links[0]["url"] if links else (f"https://doi.org/{doi}" if doi else ""),
        "type": "article",
        "oa_status": "open",
        "oa_urls": _dedupe_links(links),
        "licenses": [],
        "keywords": [strip_markup(str(k)) for k in bib.get("keywords") or [] if strip_markup(str(k))],
        "sources": ["DOAJ"],
    }


class DoajClient:
    BASE = "https://doaj.org/api/search/articles/"

    def __init__(self, http: HttpClient | None = None) -> None:
        self.http = http or HttpClient()

    def search(self, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
        if not query.strip():
            raise ValueError("query must not be empty")
        limit = max(1, min(int(limit), 100))
        payload = self.http.fetch_json(
            self.BASE + urllib.parse.quote(query, safe=""),
            {"pageSize": str(limit)},
            source="DOAJ",
        )
        results = payload.get("results") if isinstance(payload, Mapping) else None
        if results is None:
            raise ApiError("DOAJ response missing 'results'", source="DOAJ")
        return [parse_doaj_article(item) for item in results if isinstance(item, Mapping)]

    def by_doi(self, doi: str) -> dict[str, Any] | None:
        records = self.search(f"doi:{doi}", limit=1)
        return records[0] if records else None


# ---------------------------------------------------------------------------
# Resolver
# ---------------------------------------------------------------------------


def _merge(primary: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    merged = dict(primary)
    for key, value in extra.items():
        if key in {"sources", "oa_urls", "licenses"}:
            continue
        if key == "oa_status":
            if merged.get("oa_status") in {None, "", "unknown", "closed"} and value not in {
                None,
                "",
                "unknown",
            }:
                merged[key] = value
            continue
        if not merged.get(key) and value:
            merged[key] = value
    merged["oa_urls"] = _dedupe_links(list(primary.get("oa_urls") or []) + list(extra.get("oa_urls") or []))
    merged["licenses"] = list(primary.get("licenses") or []) + [
        item for item in extra.get("licenses") or [] if item not in (primary.get("licenses") or [])
    ]
    merged["sources"] = list(dict.fromkeys(list(primary.get("sources") or []) + list(extra.get("sources") or [])))
    if not merged.get("oa_urls") and merged.get("oa_status") == "closed":
        merged["oa_status"] = "closed"
    return merged


class Resolver:
    """Resolve any identifier to one merged, citable metadata record."""

    def __init__(
        self,
        *,
        http: HttpClient | None = None,
        crossref: CrossrefClient | None = None,
        europepmc: EuropePmcClient | None = None,
        openalex: OpenAlexClient | None = None,
        doaj: DoajClient | None = None,
        delay: float = 0.0,
    ) -> None:
        shared = http or HttpClient()
        self.http = shared
        self.crossref = crossref or CrossrefClient(shared)
        self.europepmc = europepmc or EuropePmcClient(shared)
        self.openalex = openalex or OpenAlexClient(shared)
        self.doaj = doaj or DoajClient(shared)
        self.delay = max(0.0, delay)

    def resolve(self, raw: str) -> dict[str, Any]:
        identifier = parse_identifier(raw)
        if identifier.kind == "doi":
            work = self._resolve_doi(identifier.value)
        else:
            work = self._resolve_pubmed(identifier)
        work["query"] = str(identifier)
        work["identifier"] = {"kind": identifier.kind, "value": identifier.value}
        return work

    def _resolve_doi(self, doi: str) -> dict[str, Any]:
        work: dict[str, Any] | None = None
        try:
            work = self.crossref.work_by_doi(doi)
        except ApiError as exc:
            if exc.status not in {404, None}:
                raise
        if work is None:
            work = self.openalex.work_by_doi(doi)
        self._pause()

        epmc = self.europepmc.by_doi(doi)
        if epmc:
            work = _merge(work, epmc)
        self._pause()

        if not work.get("oa_urls"):
            try:
                doaj = self.doaj.by_doi(doi)
            except ApiError as exc:
                if exc.status != 404:
                    raise
                doaj = None
            if doaj:
                work = _merge(work, doaj)
            self._pause()

        if not work.get("oa_urls") or work.get("oa_status") in {None, "", "unknown"}:
            try:
                work = _merge(work, self.openalex.work_by_doi(doi))
            except ApiError as exc:
                if exc.status != 404:
                    raise
        return work

    def _resolve_pubmed(self, identifier: Identifier) -> dict[str, Any]:
        if identifier.kind == "pmid":
            work = self.europepmc.by_pmid(identifier.value)
            fallback = lambda: self.openalex.work_by_pmid(identifier.value)
            needs_extra = lambda record: not record.get("pmcid")
        else:
            work = self.europepmc.by_pmcid(identifier.value)
            fallback = lambda: self.openalex.work_by_pmcid(identifier.value)
            needs_extra = lambda record: not record.get("doi")
        used_fallback = False
        if work is None:
            work = fallback()
            used_fallback = True
        self._pause()
        if work.get("doi"):
            try:
                crossref = self.crossref.work_by_doi(work["doi"])
            except ApiError as exc:
                if exc.status != 404:
                    raise
                crossref = None
            if crossref:
                work = _merge(crossref, work)
            self._pause()
        if not used_fallback and needs_extra(work):
            work = _merge(work, fallback())
        return work

    def search_oa(self, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
        return self.europepmc.search(query, limit=limit, open_access=True)

    def resolve_many(self, raw_values: Iterable[str]) -> list[dict[str, Any]]:
        results = []
        for index, raw in enumerate(raw_values):
            if index and self.delay:
                time.sleep(self.delay)
            results.append(self.resolve(raw))
        return results

    def _pause(self) -> None:
        if self.delay:
            time.sleep(self.delay)
