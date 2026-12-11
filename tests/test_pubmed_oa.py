"""Offline unit tests for pubmed-doi-open-access-cli.

Run the default (offline) suite:

    python3 -m unittest discover -s tests -v

Run the optional live smoke test against the real public APIs:

    LIVE=1 python3 -m unittest tests.test_pubmed_oa.LiveApiSmoke -v
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import tempfile
import unittest
import urllib.error
from importlib.metadata import distribution
from pathlib import Path
from unittest import mock

from pubmed_oa import cli
from pubmed_oa.clients import (
    ALLOWED_HOSTS,
    ApiError,
    EuropePmcClient,
    HttpClient,
    Resolver,
    parse_crossref,
    parse_doaj_article,
    parse_europepmc_record,
    parse_openalex_work,
    strip_markup,
)
from pubmed_oa.formatters import (
    format_bibtex,
    format_bibtex_many,
    format_json,
    format_ris,
    format_ris_many,
    format_summary,
    make_citation_key,
)
from pubmed_oa.identifiers import (
    IdentifierError,
    detect_identifier,
    normalize_doi,
    normalize_pmcid,
    normalize_pmid,
    parse_identifier,
)

ROOT = Path(__file__).resolve().parents[1]
SITEMAP_DIR = Path(
    os.environ.get(
        "JIKEYAN_SITEMAP_DIR",
        "/Users/rex/code/astro_junshian/site-icon18/dist/jikeyan",
    )
)

CROSSREF_MESSAGE = {
    "DOI": "10.1371/JOURNAL.PMED.0020124",
    "title": ["Why <i>Most</i> Published Research Findings Are False"],
    "author": [
        {"given": "John P. A.", "family": "Ioannidis"},
        {"given": "Jane", "family": "Doe"},
        {"name": "The CONSORT Group"},
    ],
    "container-title": ["PLoS Medicine"],
    "publisher": "Public Library of Science (PLoS)",
    "issued": {"date-parts": [[2005, 8, 30]]},
    "volume": "2",
    "issue": "8",
    "page": "e124",
    "ISSN": ["1549-1676", "1549-1277"],
    "abstract": "<jats:p>Background &amp; methods: 5% of claims fail.</jats:p>",
    "URL": "https://doi.org/10.1371/journal.pmed.0020124",
    "type": "journal-article",
    "subject": ["Medicine"],
    "license": [{"URL": "https://creativecommons.org/licenses/by/4.0/", "content-version": "vor"}],
}

EPMC_RECORD = {
    "id": "16060722",
    "source": "MED",
    "pmid": "16060722",
    "pmcid": "PMC1182327",
    "doi": "10.1371/journal.pmed.0020124",
    "title": "Why most published research findings are false.",
    "authorString": "Ioannidis JP.",
    "authorList": {
        "author": [
            {"fullName": "Ioannidis JP", "firstName": "John P. A.", "lastName": "Ioannidis"}
        ]
    },
    "journalInfo": {
        "journal": {"title": "PLoS medicine", "issn": "1549-1277"},
        "volume": "2",
        "issue": "8",
        "yearOfPublication": 2005,
    },
    "pubYear": "2005",
    "pageInfo": "e124",
    "isOpenAccess": "Y",
    "license": "https://creativecommons.org/licenses/by/4.0/",
    "abstractText": "<h4>Background</h4><p>Most findings are false.</p>",
    "pubTypeList": {"pubType": ["Journal Article"]},
    "fullTextUrlList": {
        "fullTextUrl": [
            {
                "availability": "Open access",
                "availabilityCode": "OA",
                "documentStyle": "html",
                "site": "Europe_PMC",
                "url": "https://europepmc.org/articles/PMC1182327",
            },
            {
                "availability": "Open access",
                "availabilityCode": "OA",
                "documentStyle": "pdf",
                "site": "Europe_PMC",
                "url": "https://europepmc.org/articles/PMC1182327?pdf=render",
            },
            {
                "availability": "Subscription required",
                "availabilityCode": "S",
                "documentStyle": "html",
                "site": "Publisher",
                "url": "https://example.org/subscription-only",
            },
        ]
    },
}

OPENALEX_WORK = {
    "id": "https://openalex.org/W2044931278",
    "title": "Why Most Published Research Findings Are False",
    "publication_year": 2005,
    "doi": "https://doi.org/10.1371/journal.pmed.0020124",
    "ids": {
        "pmid": "https://pubmed.ncbi.nlm.nih.gov/16060722",
        "pmcid": "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1182327",
    },
    "authorships": [
        {"author": {"display_name": "John P. A. Ioannidis"}},
    ],
    "primary_location": {
        "is_oa": True,
        "source": {"display_name": "PLoS Medicine", "issn_l": "1549-1676"},
        "landing_page_url": "https://doi.org/10.1371/journal.pmed.0020124",
    },
    "best_oa_location": {
        "is_oa": True,
        "pdf_url": "https://journals.plos.org/plosmedicine/article/file?id=10.1371/journal.pmed.0020124&type=printable",
        "landing_page_url": "https://doi.org/10.1371/journal.pmed.0020124",
        "source": {"display_name": "PLoS Medicine"},
    },
    "locations": [
        {
            "is_oa": True,
            "landing_page_url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC1182327/",
            "source": {"display_name": "PubMed Central"},
        },
        {
            "is_oa": False,
            "landing_page_url": "https://example.org/closed",
            "source": {"display_name": "Closed"},
        },
    ],
    "open_access": {"is_oa": True, "oa_status": "gold"},
    "biblio": {"volume": "2", "issue": "8", "first_page": "e124", "last_page": ""},
    "type": "article",
    "keywords": [{"display_name": "Meta-research"}],
}

DOAJ_ARTICLE = {
    "bibjson": {
        "title": "Why most published research findings are false.",
        "year": 2005,
        "author": [{"name": "John P. A. Ioannidis"}],
        "journal": {
            "title": "PLoS Medicine",
            "volume": "2",
            "number": "8",
            "publisher": "Public Library of Science",
        },
        "identifier": [
            {"type": "doi", "id": "10.1371/journal.pmed.0020124"},
            {"type": "pissn", "id": "1549-1277"},
        ],
        "link": [
            {
                "type": "fulltext",
                "content_type": "HTML",
                "url": "https://doi.org/10.1371/journal.pmed.0020124",
            }
        ],
        "start_page": "e124",
        "abstract": "<p>A meta-research essay.</p>",
        "keywords": ["Meta-research"],
    }
}


def sample_work() -> dict:
    return {
        "title": "Why Most Published Research Findings Are False",
        "authors": [
            {"family": "Ioannidis", "given": "John P. A.", "name": "John P. A. Ioannidis"},
            {"family": "Doe", "given": "Jane", "name": "Jane Doe"},
        ],
        "journal": "PLoS Medicine",
        "publisher": "Public Library of Science",
        "year": 2005,
        "volume": "2",
        "issue": "8",
        "pages": "e124",
        "first_page": "e124",
        "last_page": "",
        "doi": "10.1371/journal.pmed.0020124",
        "pmid": "16060722",
        "pmcid": "PMC1182327",
        "issn": "1549-1676",
        "abstract": "Most findings are false.",
        "url": "https://doi.org/10.1371/journal.pmed.0020124",
        "type": "journal-article",
        "oa_status": "open",
        "oa_urls": [
            {
                "source": "Europe PMC",
                "url": "https://europepmc.org/articles/PMC1182327",
                "kind": "html",
            }
        ],
        "licenses": [{"url": "https://creativecommons.org/licenses/by/4.0/", "content_version": "vor"}],
        "keywords": ["Medicine"],
        "sources": ["Crossref", "Europe PMC"],
    }


class TestIdentifiers(unittest.TestCase):
    def test_normalize_doi_from_url(self):
        self.assertEqual(
            normalize_doi("https://doi.org/10.1371/JOURNAL.PMED.0020124"),
            "10.1371/journal.pmed.0020124",
        )

    def test_normalize_doi_from_prefix_and_trailing_period(self):
        self.assertEqual(
            normalize_doi("doi: 10.1056/NEJMoa2021436."), "10.1056/nejmoa2021436"
        )

    def test_normalize_doi_strips_quotes(self):
        self.assertEqual(normalize_doi('"10.1000/xyz123"'), "10.1000/xyz123")

    def test_invalid_doi(self):
        with self.assertRaises(IdentifierError):
            normalize_doi("10.1234")

    def test_normalize_pmid(self):
        self.assertEqual(normalize_pmid("PMID: 16060722"), "16060722")
        self.assertEqual(normalize_pmid("16060722"), "16060722")

    def test_normalize_pmid_rejects_letters(self):
        with self.assertRaises(IdentifierError):
            normalize_pmid("PMID: 16A")

    def test_normalize_pmcid(self):
        self.assertEqual(normalize_pmcid("pmc1182327"), "PMC1182327")
        self.assertEqual(normalize_pmcid("PMCID: PMC1182327"), "PMC1182327")

    def test_parse_detects_all_three(self):
        self.assertEqual(parse_identifier("10.1000/xyz").kind, "doi")
        self.assertEqual(parse_identifier("PMID: 123").kind, "pmid")
        self.assertEqual(parse_identifier("PMC123").kind, "pmcid")

    def test_parse_doi_url(self):
        parsed = parse_identifier("https://dx.doi.org/10.1000/ABC")
        self.assertEqual((parsed.kind, parsed.value), ("doi", "10.1000/abc"))
        self.assertEqual(parsed.url, "https://doi.org/10.1000/abc")

    def test_parse_rejects_garbage(self):
        with self.assertRaises(IdentifierError):
            parse_identifier("not an identifier")

    def test_parse_rejects_empty(self):
        with self.assertRaises(IdentifierError):
            parse_identifier("   ")

    def test_detect_identifier_returns_none(self):
        self.assertIsNone(detect_identifier("ftp://example.org/x"))

    def test_pmcid_url_is_official(self):
        parsed = parse_identifier("PMC1182327")
        self.assertEqual(
            parsed.url, "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1182327/"
        )


class TestFormatters(unittest.TestCase):
    def test_bibtex_structure(self):
        text = format_bibtex(sample_work())
        self.assertTrue(text.startswith("@article{ioannidis2005most,"))
        self.assertIn("author = {Ioannidis, John P. A. and Doe, Jane}", text)
        self.assertIn("journal = {PLoS Medicine}", text)
        self.assertIn("pages = {e124}", text)
        self.assertTrue(text.rstrip().endswith("}"))

    def test_bibtex_escapes_special_characters(self):
        work = sample_work()
        work["title"] = "Effect of 5% NaCl & H_2O on A#1 ~ B^2"
        text = format_bibtex(work)
        self.assertIn(r"5\% NaCl \& H\_2O on A\#1 \textasciitilde{} B\textasciicircum{}2", text)

    def test_bibtex_omits_missing_fields(self):
        work = sample_work()
        for key in ("volume", "issue", "pages", "issn", "pmid", "pmcid", "abstract", "doi"):
            work[key] = ""
        text = format_bibtex(work)
        self.assertNotIn("volume =", text)
        self.assertNotIn("number =", text)
        self.assertNotIn("doi =", text)

    def test_bibtex_no_authors(self):
        work = sample_work()
        work["authors"] = []
        text = format_bibtex(work)
        self.assertNotIn("author =", text)
        self.assertIn("@article{anonymous2005most,", text)

    def test_bibtex_unicode_preserved(self):
        work = sample_work()
        work["title"] = "COVID-19 and Müller cells"
        text = format_bibtex(work)
        self.assertIn("Müller", text)

    def test_citation_key_is_stable(self):
        work = sample_work()
        self.assertEqual(make_citation_key(work), make_citation_key(work))
        self.assertEqual(make_citation_key(work), "ioannidis2005most")

    def test_citation_key_collision_suffix(self):
        used = set()
        work = sample_work()
        first = make_citation_key(work, used)
        second = make_citation_key(work, used)
        third = make_citation_key(work, used)
        self.assertEqual((first, second, third), ("ioannidis2005most", "ioannidis2005mosta", "ioannidis2005mostb"))

    def test_bibtex_many_deduplicates_keys(self):
        text = format_bibtex_many([sample_work(), sample_work()])
        self.assertEqual(text.count("@article{"), 2)
        self.assertIn("@article{ioannidis2005mosta,", text)

    def test_ris_structure(self):
        text = format_ris(sample_work())
        lines = text.splitlines()
        self.assertEqual(lines[0], "TY  - JOUR")
        self.assertEqual(lines[-1], "ER  - ")
        self.assertIn("AU  - Ioannidis, John P. A.", lines)
        self.assertIn("TI  - Why Most Published Research Findings Are False", lines)
        self.assertIn("PY  - 2005", lines)
        self.assertIn("AN  - PMID:16060722", lines)
        self.assertIn("AN  - PMCID:PMC1182327", lines)

    def test_ris_pages_and_keywords(self):
        text = format_ris(sample_work())
        self.assertIn("SP  - e124", text)
        self.assertNotIn("EP  - ", text)
        self.assertIn("KW  - Medicine", text)

    def test_ris_many_separates_records(self):
        text = format_ris_many([sample_work(), sample_work()])
        self.assertEqual(text.count("TY  - JOUR"), 2)
        self.assertEqual(text.count("ER  - "), 2)

    def test_ris_flattens_newlines(self):
        work = sample_work()
        work["abstract"] = "line one\nline two"
        text = format_ris(work)
        self.assertIn("AB  - line one line two", text)

    def test_json_roundtrip(self):
        data = json.loads(format_json(sample_work()))
        self.assertEqual(data["doi"], "10.1371/journal.pmed.0020124")
        self.assertEqual(data["identifier"], {})
        self.assertEqual(data["query"], "")

    def test_summary_contains_links_and_ids(self):
        text = format_summary(sample_work())
        self.assertIn("Open access: open", text)
        self.assertIn("https://europepmc.org/articles/PMC1182327", text)
        self.assertIn("PMID 16060722", text)

    def test_summary_closed_paper_has_no_links(self):
        work = sample_work()
        work["oa_urls"] = []
        work["oa_status"] = "closed"
        text = format_summary(work)
        self.assertIn("Open access: closed", text)
        self.assertNotIn("Official OA links", text)


class TestParsers(unittest.TestCase):
    def test_strip_markup(self):
        self.assertEqual(strip_markup("<jats:p>A &amp; B</jats:p>"), "A & B")
        self.assertEqual(strip_markup(None), "")

    def test_crossref_parse(self):
        work = parse_crossref(CROSSREF_MESSAGE)
        self.assertEqual(work["title"], "Why Most Published Research Findings Are False")
        self.assertEqual(work["year"], 2005)
        self.assertEqual(work["doi"], "10.1371/journal.pmed.0020124")
        self.assertEqual(work["authors"][0]["family"], "Ioannidis")
        self.assertEqual(work["authors"][2]["name"], "The CONSORT Group")
        self.assertIn("Background & methods", work["abstract"])
        self.assertEqual(work["oa_status"], "unknown")

    def test_crossref_license_is_not_treated_as_fulltext(self):
        work = parse_crossref(CROSSREF_MESSAGE)
        self.assertEqual(work["oa_urls"], [])
        self.assertEqual(len(work["licenses"]), 1)

    def test_crossref_page_split(self):
        message = dict(CROSSREF_MESSAGE)
        message["page"] = "123-130"
        work = parse_crossref(message)
        self.assertEqual((work["first_page"], work["last_page"]), ("123", "130"))

    def test_europepmc_parse_oa(self):
        work = parse_europepmc_record(EPMC_RECORD)
        self.assertEqual(work["pmid"], "16060722")
        self.assertEqual(work["pmcid"], "PMC1182327")
        self.assertEqual(work["oa_status"], "open")
        urls = [item["url"] for item in work["oa_urls"]]
        self.assertIn("https://europepmc.org/articles/PMC1182327", urls)
        self.assertIn("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1182327/", urls)
        self.assertNotIn("https://example.org/subscription-only", urls)

    def test_europepmc_closed_record(self):
        record = dict(EPMC_RECORD)
        record["isOpenAccess"] = "N"
        record["pmcid"] = ""
        record["fullTextUrlList"] = {
            "fullTextUrl": [
                {
                    "availability": "Subscription required",
                    "availabilityCode": "S",
                    "documentStyle": "html",
                    "site": "Publisher",
                    "url": "https://example.org/closed",
                }
            ]
        }
        work = parse_europepmc_record(record)
        self.assertEqual(work["oa_status"], "closed")
        self.assertEqual(work["oa_urls"], [])

    def test_europepmc_site_label(self):
        work = parse_europepmc_record(EPMC_RECORD)
        self.assertEqual(work["oa_urls"][0]["source"], "Europe PMC")

    def test_openalex_parse(self):
        work = parse_openalex_work(OPENALEX_WORK)
        self.assertEqual(work["pmid"], "16060722")
        self.assertEqual(work["pmcid"], "PMC1182327")
        self.assertEqual(work["oa_status"], "gold")
        self.assertEqual(work["year"], 2005)
        urls = [item["url"] for item in work["oa_urls"]]
        self.assertIn("https://pmc.ncbi.nlm.nih.gov/articles/PMC1182327/", urls)
        self.assertNotIn("https://example.org/closed", urls)

    def test_openalex_biblio(self):
        work = parse_openalex_work(OPENALEX_WORK)
        self.assertEqual(work["volume"], "2")
        self.assertEqual(work["pages"], "e124")

    def test_doaj_parse(self):
        work = parse_doaj_article(DOAJ_ARTICLE)
        self.assertEqual(work["doi"], "10.1371/journal.pmed.0020124")
        self.assertEqual(work["oa_status"], "open")
        self.assertEqual(work["oa_urls"][0]["url"], "https://doi.org/10.1371/journal.pmed.0020124")
        self.assertEqual(work["issn"], "1549-1277")
        self.assertEqual(work["abstract"], "A meta-research essay.")


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def read(self) -> bytes:
        return self.payload

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class TestHttpClient(unittest.TestCase):
    def test_refuses_unknown_host(self):
        client = HttpClient()
        with self.assertRaises(ApiError) as ctx:
            client.fetch_json("https://evil.example/works/1")
        self.assertIn("non-official", str(ctx.exception))

    def test_refuses_http_scheme(self):
        client = HttpClient()
        with self.assertRaises(ApiError):
            client.fetch_json("http://api.crossref.org/works/1")

    def test_user_agent_is_identifiable(self):
        client = HttpClient()
        self.assertIn("pubmed-doi-open-access-cli/1.0.0", client.user_agent)
        self.assertIn("github.com/871922384", client.user_agent)

    def test_http_error_is_wrapped(self):
        error = urllib.error.HTTPError(
            "https://api.crossref.org/works/x", 404, "Not Found", {}, io.BytesIO(b"missing")
        )
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(ApiError) as ctx:
                HttpClient().fetch_json("https://api.crossref.org/works/x", source="Crossref")
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(ctx.exception.source, "Crossref")

    def test_network_error_is_wrapped(self):
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(ApiError) as ctx:
                HttpClient().fetch_json("https://api.openalex.org/works/1")
        self.assertIn("network error", str(ctx.exception))

    def test_invalid_json_is_wrapped(self):
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse(b"<html>oops</html>")):
            with self.assertRaises(ApiError) as ctx:
                HttpClient().fetch_json("https://api.crossref.org/works/1")
        self.assertIn("invalid JSON", str(ctx.exception))

    def test_successful_json_and_params(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["ua"] = request.get_header("User-agent")
            return FakeResponse(b'{"ok": true}')

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            data = HttpClient().fetch_json(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                {"query": "malaria vaccine", "pageSize": "2"},
                source="Europe PMC",
            )
        self.assertEqual(data, {"ok": True})
        self.assertIn("query=malaria+vaccine", captured["url"])
        self.assertIn("pubmed-doi-open-access-cli", captured["ua"])

    def test_allowed_hosts_are_official(self):
        self.assertEqual(
            ALLOWED_HOSTS,
            {
                "api.crossref.org",
                "www.ebi.ac.uk",
                "api.openalex.org",
                "doaj.org",
                "www.ncbi.nlm.nih.gov",
            },
        )


class TestClients(unittest.TestCase):
    def test_europepmc_search_builds_open_access_query(self):
        captured = {}

        def fake_fetch(url, params=None, source=""):
            captured["params"] = params
            return {"resultList": {"result": [EPMC_RECORD]}}

        client = EuropePmcClient(http=mock.Mock(fetch_json=fake_fetch))
        records = client.search("malaria vaccine", limit=5, open_access=True)
        self.assertEqual(len(records), 1)
        self.assertIn("OPEN_ACCESS:y", captured["params"]["query"])
        self.assertEqual(captured["params"]["pageSize"], "5")

    def test_europepmc_limit_is_bounded(self):
        captured = {}

        def fake_fetch(url, params=None, source=""):
            captured["params"] = params
            return {"resultList": {"result": []}}

        client = EuropePmcClient(http=mock.Mock(fetch_json=fake_fetch))
        client.search("x", limit=500)
        self.assertEqual(captured["params"]["pageSize"], "100")

    def test_resolver_merges_crossref_and_europepmc(self):
        resolver = Resolver()
        resolver.crossref.work_by_doi = mock.Mock(return_value=parse_crossref(CROSSREF_MESSAGE))
        resolver.europepmc.by_doi = mock.Mock(return_value=parse_europepmc_record(EPMC_RECORD))
        resolver.openalex.work_by_doi = mock.Mock(side_effect=AssertionError("should not be called"))
        work = resolver.resolve("10.1371/journal.pmed.0020124")
        self.assertEqual(work["pmid"], "16060722")
        self.assertEqual(work["oa_status"], "open")
        self.assertEqual(work["sources"], ["Crossref", "Europe PMC"])
        self.assertIn("identifier", work)
        self.assertEqual(work["identifier"]["kind"], "doi")

    def test_resolver_pmid_prefers_crossref_metadata(self):
        resolver = Resolver()
        epmc = parse_europepmc_record(EPMC_RECORD)
        resolver.europepmc.by_pmid = mock.Mock(return_value=epmc)
        resolver.crossref.work_by_doi = mock.Mock(return_value=parse_crossref(CROSSREF_MESSAGE))
        work = resolver.resolve("PMID: 16060722")
        self.assertEqual(work["title"], "Why Most Published Research Findings Are False")
        self.assertEqual(work["pmcid"], "PMC1182327")

    def test_resolver_falls_back_to_openalex_on_crossref_404(self):
        resolver = Resolver()
        resolver.crossref.work_by_doi = mock.Mock(side_effect=ApiError("missing", status=404))
        resolver.europepmc.by_doi = mock.Mock(return_value=None)
        resolver.doaj.by_doi = mock.Mock(return_value=None)
        resolver.openalex.work_by_doi = mock.Mock(return_value=parse_openalex_work(OPENALEX_WORK))
        work = resolver.resolve("10.1371/journal.pmed.0020124")
        self.assertEqual(work["doi"], "10.1371/journal.pmed.0020124")
        self.assertEqual(work["oa_status"], "gold")

    def test_resolver_uses_doaj_when_no_oa_link(self):
        resolver = Resolver()
        crossref = parse_crossref(CROSSREF_MESSAGE)
        resolver.crossref.work_by_doi = mock.Mock(return_value=crossref)
        resolver.europepmc.by_doi = mock.Mock(return_value=None)
        resolver.doaj.by_doi = mock.Mock(return_value=parse_doaj_article(DOAJ_ARTICLE))
        work = resolver.resolve("10.1371/journal.pmed.0020124")
        self.assertIn("DOAJ", work["sources"])
        self.assertEqual(work["oa_urls"][0]["url"], "https://doi.org/10.1371/journal.pmed.0020124")

    def test_search_oa_returns_records(self):
        resolver = Resolver()
        resolver.europepmc.search = mock.Mock(return_value=[parse_europepmc_record(EPMC_RECORD)])
        records = resolver.search_oa("malaria", limit=3)
        self.assertEqual(len(records), 1)
        resolver.europepmc.search.assert_called_once_with("malaria", limit=3, open_access=True)


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class TestCli(unittest.TestCase):
    def test_resolve_human_output(self):
        with mock.patch.object(cli.Resolver, "resolve", return_value=sample_work()):
            code, out, err = run_cli(["resolve", "10.1371/journal.pmed.0020124"])
        self.assertEqual(code, 0)
        self.assertIn("Title: Why Most", out)
        self.assertIn("Official OA links:", out)
        self.assertEqual(err, "")

    def test_resolve_json_output(self):
        with mock.patch.object(cli.Resolver, "resolve", return_value=sample_work()):
            code, out, _ = run_cli(["resolve", "PMID:16060722", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["pmid"], "16060722")

    def test_bibtex_command(self):
        with mock.patch.object(cli.Resolver, "resolve", return_value=sample_work()):
            code, out, _ = run_cli(["bibtex", "PMC1182327"])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("@article{"))

    def test_bibtex_out_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "refs.bib"
            with mock.patch.object(cli.Resolver, "resolve", return_value=sample_work()):
                code, out, _ = run_cli(["bibtex", "10.1000/x", "--out", str(target)])
            self.assertEqual(code, 0)
            self.assertEqual(out, "")
            self.assertIn("@article{", target.read_text(encoding="utf-8"))

    def test_ris_command(self):
        with mock.patch.object(cli.Resolver, "resolve", return_value=sample_work()):
            code, out, _ = run_cli(["ris", "16060722"])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("TY  - JOUR"))
        self.assertIn("ER  - ", out)

    def test_search_oa_human(self):
        with mock.patch.object(cli.Resolver, "search_oa", return_value=[sample_work()]):
            code, out, _ = run_cli(["search-oa", "malaria", "vaccine", "--limit", "2"])
        self.assertEqual(code, 0)
        self.assertIn("[1] Why Most", out)

    def test_search_oa_json(self):
        with mock.patch.object(cli.Resolver, "search_oa", return_value=[sample_work()]):
            code, out, _ = run_cli(["search-oa", "malaria", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)), 1)

    def test_search_oa_bibtex(self):
        with mock.patch.object(cli.Resolver, "search_oa", return_value=[sample_work()]):
            code, out, _ = run_cli(["search-oa", "malaria", "--bibtex"])
        self.assertEqual(code, 0)
        self.assertIn("@article{", out)

    def test_search_oa_empty_result(self):
        with mock.patch.object(cli.Resolver, "search_oa", return_value=[]):
            code, out, _ = run_cli(["search-oa", "nothing-matches-this"])
        self.assertEqual(code, 0)
        self.assertIn("No Open Access records found", out)

    def test_search_limit_validation(self):
        with mock.patch.object(cli.Resolver, "search_oa", return_value=[]):
            code, _, err = run_cli(["search-oa", "x", "--limit", "0"])
        self.assertEqual(code, 2)
        self.assertIn("--limit", err)

    def test_json_and_bibtex_mutually_exclusive(self):
        with mock.patch.object(cli.Resolver, "search_oa", return_value=[]):
            code, _, err = run_cli(["search-oa", "x", "--json", "--bibtex"])
        self.assertEqual(code, 2)
        self.assertIn("mutually exclusive", err)

    def test_batch_bibtex(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "ids.txt"
            source.write_text(
                "# comment\n10.1000/a\n\nPMID: 2\nPMC3\n", encoding="utf-8"
            )
            with mock.patch.object(cli.Resolver, "resolve", return_value=sample_work()):
                code, out, err = run_cli(
                    ["batch", str(source), "--delay", "0", "--format", "bib"]
                )
        self.assertEqual(code, 0)
        self.assertEqual(out.count("@article{"), 3)
        self.assertEqual(err, "")

    def test_batch_ris_to_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "ids.txt"
            source.write_text("10.1000/a\n", encoding="utf-8")
            target = Path(tmp) / "refs.ris"
            with mock.patch.object(cli.Resolver, "resolve", return_value=sample_work()):
                code, _, _ = run_cli(
                    ["batch", str(source), "--delay", "0", "--format", "ris", "--out", str(target)]
                )
            self.assertEqual(code, 0)
            self.assertIn("TY  - JOUR", target.read_text(encoding="utf-8"))

    def test_batch_partial_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "ids.txt"
            source.write_text("10.1000/ok\nbad-id\n", encoding="utf-8")

            def fake_resolve(raw):
                if raw == "bad-id":
                    raise IdentifierError("bad")
                return sample_work()

            with mock.patch.object(cli.Resolver, "resolve", side_effect=fake_resolve):
                code, out, err = run_cli(["batch", str(source), "--delay", "0"])
        self.assertEqual(code, 1)
        self.assertIn("@article{", out)
        self.assertIn("1 of 2", err)

    def test_batch_all_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "ids.txt"
            source.write_text("bad\n", encoding="utf-8")
            with mock.patch.object(cli.Resolver, "resolve", side_effect=IdentifierError("bad")):
                code, _, err = run_cli(["batch", str(source), "--delay", "0"])
        self.assertEqual(code, 1)
        self.assertIn("every identifier failed", err)

    def test_batch_missing_file(self):
        code, _, err = run_cli(["batch", "/no/such/file.txt"])
        self.assertEqual(code, 2)
        self.assertIn("file not found", err)

    def test_batch_empty_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "empty.txt"
            source.write_text("# only comments\n", encoding="utf-8")
            code, _, err = run_cli(["batch", str(source)])
        self.assertEqual(code, 2)
        self.assertIn("no identifiers", err)

    def test_invalid_identifier_exit_code(self):
        code, _, err = run_cli(["resolve", "not-an-id"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_api_error_exit_code(self):
        with mock.patch.object(
            cli.Resolver, "resolve", side_effect=ApiError("boom", source="Crossref")
        ):
            code, _, err = run_cli(["resolve", "10.1000/x"])
        self.assertEqual(code, 1)
        self.assertIn("boom", err)

    def test_doi2bib_defaults_to_bibtex(self):
        argv = ["10.1000/x"]
        with mock.patch.object(cli, "main", return_value=0) as fake:
            code = cli.doi2bib_main(argv)
        self.assertEqual(code, 0)
        fake.assert_called_once_with(["bibtex", "10.1000/x"])


class TestRepositoryHygiene(unittest.TestCase):
    def test_pyproject_is_valid_pep621(self):
        dist = distribution("pubmed-doi-open-access-cli")
        self.assertEqual(dist.metadata["Name"], "pubmed-doi-open-access-cli")
        self.assertEqual(dist.version, "1.0.0")
        self.assertEqual(dist.metadata["Requires-Python"], ">=3.10")
        self.assertEqual(list(dist.requires or []), [])
        scripts = {
            entry.name: entry.value
            for entry in dist.entry_points
            if entry.group == "console_scripts"
        }
        self.assertEqual(scripts["pubmed-oa"], "pubmed_oa.cli:main")
        self.assertEqual(scripts["doi2bib"], "pubmed_oa.cli:doi2bib_main")

    def test_readme_has_python_api_and_five_commands(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for command in ("resolve", "bibtex", "ris", "search-oa", "batch"):
            self.assertIn(f"pubmed-oa {command}", text)
        self.assertIn("from pubmed_oa import Resolver", text)
        for language in ("English", "简体中文", "日本語", "Español", "Deutsch", "한국어", "Français", "Português"):
            self.assertIn(language, text)

    def test_citation_and_license_exist(self):
        self.assertIn("cff-version: 1.2.0", (ROOT / "CITATION.cff").read_text(encoding="utf-8"))
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text(encoding="utf-8"))

    def test_no_forbidden_claim_terms(self):
        patterns = [
            r"sci[-\s]?hub",
            r"impact\s+factor\s*(of|:|=)?\s*\d",
            r"JCR\s+(quartile|Q[1-4])",
            r"中科院分区",
            r"official(ly)?\s+(integrat|partner|endors|affiliat)",
            r"官方(认证|集成|背书|合作)",
            r"bypass\s+(the\s+)?paywall",
            r"绕过付费墙",
            r"medical\s+advice",
            r"hospital\s+endorse",
            r"salary|wage",
        ]
        files = [ROOT / "README.md", ROOT / "CITATION.cff", ROOT / "LICENSE", ROOT / "pyproject.toml"]
        files += sorted((ROOT / "src" / "pubmed_oa").glob("*.py"))
        for path in files:
            text = path.read_text(encoding="utf-8")
            for pattern in patterns:
                with self.subTest(path=path.name, pattern=pattern):
                    self.assertIsNone(
                        re.search(pattern, text, re.IGNORECASE),
                        f"forbidden term in {path}: {pattern}",
                    )

    def test_open_access_links_are_https(self):
        work = parse_europepmc_record(EPMC_RECORD)
        for link in work["oa_urls"]:
            self.assertTrue(link["url"].startswith("https://"))

    @unittest.skipUnless(SITEMAP_DIR.is_dir(), "local jikeyan sitemap mirror not available")
    def test_every_jikeyan_url_exists_in_sitemap(self):
        sitemap_urls: set[str] = set()
        for path in sorted(SITEMAP_DIR.glob("sitemap-*.xml")):
            sitemap_urls.update(re.findall(r"<loc>(https://[^<]+)</loc>", path.read_text(encoding="utf-8")))
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        found = set(
            re.findall(r"https://(?:www\.)?(?:jikeyan\.cn|global\.jikeyan\.cn)/[^\s)>\]\"'`]*", text)
        )
        found = {url.rstrip(".,;:") for url in found}
        self.assertGreaterEqual(len(found), 8, "README should link the jikeyan.cn tool ecosystem")
        for url in sorted(found):
            if "global.jikeyan.cn" in url:
                candidate = url.replace("https://global.jikeyan.cn", "https://jikeyan.cn")
                candidate = candidate.replace("https://www.global.jikeyan.cn", "https://jikeyan.cn")
            else:
                candidate = url
            with self.subTest(url=url):
                self.assertIn(candidate, sitemap_urls, f"dead jikeyan URL: {url}")


@unittest.skipUnless(os.environ.get("LIVE") == "1", "set LIVE=1 to run real API smoke tests")
class LiveApiSmoke(unittest.TestCase):
    DOI = "10.1371/journal.pmed.0020124"
    PMID = "16060722"
    PMCID = "PMC1182327"

    def test_resolve_doi_live(self):
        work = Resolver().resolve(self.DOI)
        self.assertIn("Published Research Findings", work["title"])
        self.assertEqual(work["pmid"], self.PMID)
        self.assertEqual(work["pmcid"], self.PMCID)
        self.assertEqual(work["oa_status"], "open")
        self.assertTrue(work["oa_urls"])
        self.assertTrue(all(link["url"].startswith("https://") for link in work["oa_urls"]))

    def test_resolve_pmid_and_pmcid_live(self):
        resolver = Resolver()
        by_pmid = resolver.resolve(f"PMID:{self.PMID}")
        by_pmcid = resolver.resolve(self.PMCID)
        self.assertEqual(by_pmid["doi"], self.DOI)
        self.assertEqual(by_pmcid["doi"], self.DOI)

    def test_search_oa_live(self):
        records = Resolver().search_oa("malaria vaccine", limit=3)
        self.assertTrue(records)
        for record in records:
            self.assertTrue(record["title"])
            self.assertEqual(record["oa_status"], "open")
            self.assertTrue(record["oa_urls"])
            for link in record["oa_urls"]:
                self.assertTrue(link["url"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()
