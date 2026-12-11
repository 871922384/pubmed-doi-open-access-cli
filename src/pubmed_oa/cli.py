"""Command-line interface for pubmed-oa / doi2bib."""

from __future__ import annotations

import argparse
import sys
import time
from typing import Any, Sequence

from .clients import ApiError, Resolver
from .formatters import format_bibtex, format_bibtex_many, format_json, format_json_many, format_ris, format_ris_many, format_summary
from .identifiers import IdentifierError

__all__ = ["main", "doi2bib_main", "build_parser"]

PROG = "pubmed-oa"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=(
            "Resolve DOI / PMID / PMCID metadata, export BibTeX or RIS, and search "
            "legal Open Access biomedical literature through Crossref, Europe PMC "
            "and OpenAlex. No API key, no third-party runtime dependencies."
        ),
        epilog=(
            "Examples:\n"
            "  pubmed-oa resolve 10.1371/journal.pmed.0020124\n"
            "  pubmed-oa bibtex PMID:16060722\n"
            "  doi2bib 10.1371/journal.pmed.0020124\n"
            "  pubmed-oa search-oa 'malaria vaccine' --limit 5 --bibtex\n"
            "  pubmed-oa batch dois.txt --format ris --delay 0.2 --out refs.ris\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version="%(prog)s 1.0.0")
    parser.add_argument(
        "--timeout",
        type=float,
        default=20.0,
        metavar="SECONDS",
        help="HTTP timeout per request (default: 20)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    resolve = subparsers.add_parser("resolve", help="show metadata and legal OA links")
    resolve.add_argument("identifier", metavar="ID", help="DOI, PMID or PMCID")
    resolve.add_argument("--json", action="store_true", help="print structured JSON")

    bibtex = subparsers.add_parser("bibtex", help="export one record as BibTeX")
    bibtex.add_argument("identifier", metavar="ID", help="DOI, PMID or PMCID")
    bibtex.add_argument("-o", "--out", metavar="FILE", help="write to FILE instead of stdout")

    ris = subparsers.add_parser("ris", help="export one record as RIS")
    ris.add_argument("identifier", metavar="ID", help="DOI, PMID or PMCID")
    ris.add_argument("-o", "--out", metavar="FILE", help="write to FILE instead of stdout")

    search = subparsers.add_parser(
        "search-oa", help="search Europe PMC for Open Access biomedical papers"
    )
    search.add_argument("query", nargs="+", metavar="QUERY", help="search terms")
    search.add_argument("--limit", type=int, default=10, help="maximum records (1-100)")
    search.add_argument("--json", action="store_true", help="print structured JSON")
    search.add_argument("--bibtex", action="store_true", help="print BibTeX entries")
    search.add_argument("-o", "--out", metavar="FILE", help="write to FILE instead of stdout")

    batch = subparsers.add_parser("batch", help="resolve a file of identifiers")
    batch.add_argument("file", metavar="FILE", help="one DOI/PMID/PMCID per line; # comments allowed")
    batch.add_argument(
        "--format",
        choices=("bibtex", "ris", "bib"),
        default="bibtex",
        help="export format (default: bibtex)",
    )
    batch.add_argument(
        "--delay",
        type=float,
        default=0.2,
        metavar="SECONDS",
        help="pause between records for polite API use (default: 0.2)",
    )
    batch.add_argument("-o", "--out", metavar="FILE", help="write to FILE instead of stdout")
    return parser


def _write(text: str, out: str | None) -> None:
    if not text.endswith("\n"):
        text += "\n"
    if out:
        with open(out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)


def _search_line(index: int, work: dict[str, Any]) -> str:
    lines = [f"[{index}] {work.get('title') or 'Untitled'}"]
    authors = [str(person.get("name") or "").strip() for person in work.get("authors") or []]
    authors = [name for name in authors if name]
    if authors:
        shown = authors[:4]
        suffix = f" (+{len(authors) - 4} more)" if len(authors) > 4 else ""
        lines.append("    Authors: " + "; ".join(shown) + suffix)
    journal = str(work.get("journal") or "").strip()
    year = work.get("year")
    meta = ", ".join(part for part in (journal, str(year) if year else "") if part)
    if meta:
        lines.append("    " + meta)
    ids = []
    if work.get("doi"):
        ids.append("DOI " + str(work["doi"]))
    if work.get("pmid"):
        ids.append("PMID " + str(work["pmid"]))
    if work.get("pmcid"):
        ids.append("PMCID " + str(work["pmcid"]))
    if ids:
        lines.append("    " + " | ".join(ids))
    links = list(work.get("oa_urls") or [])
    for link in links[:2]:
        lines.append(f"    OA [{link.get('kind', 'html').upper()}] {link.get('url')}")
    return "\n".join(lines)


def _read_batch(path: str) -> list[str]:
    values: list[str] = []
    with open(path, "r", encoding="utf-8-sig") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            values.append(stripped)
    return values


def _run(args: argparse.Namespace) -> int:
    resolver = Resolver(delay=args.delay if args.command == "batch" else 0.0)
    timeout = getattr(args, "timeout", 20.0)
    if timeout != resolver.http.timeout:
        resolver.http.timeout = timeout
        for client in (resolver.crossref, resolver.europepmc, resolver.openalex):
            client.http.timeout = timeout

    if args.command == "resolve":
        work = resolver.resolve(args.identifier)
        print(format_json(work) if args.json else format_summary(work))
        return 0

    if args.command == "bibtex":
        work = resolver.resolve(args.identifier)
        _write(format_bibtex(work), args.out)
        return 0

    if args.command == "ris":
        work = resolver.resolve(args.identifier)
        _write(format_ris(work), args.out)
        return 0

    if args.command == "search-oa":
        if args.json and args.bibtex:
            raise ValueError("--json and --bibtex are mutually exclusive")
        if not 1 <= args.limit <= 100:
            raise ValueError("--limit must be between 1 and 100")
        query = " ".join(args.query)
        works = resolver.search_oa(query, limit=args.limit)
        if args.json:
            text = format_json_many(works)
        elif args.bibtex:
            text = format_bibtex_many(works)
        else:
            text = "\n\n".join(_search_line(index, work) for index, work in enumerate(works, 1))
            if not text:
                text = "No Open Access records found."
        _write(text, args.out)
        return 0

    if args.command == "batch":
        identifiers = _read_batch(args.file)
        if not identifiers:
            print("error: no identifiers found in file", file=sys.stderr)
            return 2
        works = []
        failures = 0
        for index, raw in enumerate(identifiers):
            if index and args.delay:
                time.sleep(max(0.0, args.delay))
            try:
                works.append(resolver.resolve(raw))
            except (IdentifierError, ApiError) as exc:
                failures += 1
                print(f"warning: {raw}: {exc}", file=sys.stderr)
        if not works:
            print("error: every identifier failed", file=sys.stderr)
            return 1
        if args.format in {"ris"}:
            text = format_ris_many(works)
        else:
            text = format_bibtex_many(works)
        _write(text, args.out)
        if failures:
            print(f"warning: {failures} of {len(identifiers)} identifiers failed", file=sys.stderr)
            return 1
        return 0

    raise ValueError(f"unknown command: {args.command}")


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except IdentifierError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ApiError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"error: file not found: {exc.filename}", file=sys.stderr)
        return 2
    except BrokenPipeError:  # pragma: no cover - shell pipe behaviour
        return 0
    except KeyboardInterrupt:  # pragma: no cover - interactive
        print("interrupted", file=sys.stderr)
        return 130


def doi2bib_main(argv: Sequence[str] | None = None) -> int:
    """``doi2bib`` is the same CLI, defaulting to the bibtex subcommand."""
    args = list(sys.argv[1:] if argv is None else argv)
    commands = {"resolve", "bibtex", "ris", "search-oa", "batch", "-h", "--help", "--version"}
    if not args or args[0] not in commands:
        args = ["bibtex", *args]
    return main(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
