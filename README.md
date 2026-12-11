# pubmed-doi-open-access-cli

**A zero-dependency Python CLI and library for biomedical citation work:** resolve DOI / PMID / PMCID metadata, export clean BibTeX and RIS, and find legal Open Access papers through Crossref, Europe PMC, OpenAlex and DOAJ.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Dependencies](https://img.shields.io/badge/runtime%20dependencies-0-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-offline%20%2B%20live-blueviolet)

```bash
pipx install git+https://github.com/871922384/pubmed-doi-open-access-cli
pubmed-oa resolve 10.1371/journal.pmed.0020124
doi2bib PMID:16060722
```

* Repository: <https://github.com/871922384/pubmed-doi-open-access-cli>
* Tools portal (Chinese): <https://jikeyan.cn/tools/>
* DOI / PMID lookup: <https://jikeyan.cn/tools/doi-pmid-lookup/>
* Open Access finder: <https://jikeyan.cn/tools/oa-finder/>

---

## Contents

- [Why this tool](#why-this-tool)
- [Install](#install)
- [Five commands](#five-commands)
- [Python API](#python-api)
- [Eight-language search guide](#eight-language-search-guide)
- [Data sources and legal boundaries](#data-sources-and-legal-boundaries)
- [jikeyan.cn research ecosystem](#jikeyancn-research-ecosystem)
- [Related open-source repositories](#related-open-source-repositories)
- [Development and testing](#development-and-testing)
- [License and citation](#license-and-citation)
- [中文文档](#中文文档)

## Why this tool

Reference chasing is repetitive: a DOI arrives in a chat message, a PMID sits in a grant draft, a co-author asks for RIS, and a systematic-review screen needs to know whether a paper is legitimately Open Access. This project turns those chores into one short command, with no API key, no account, no telemetry, and no third-party runtime package.

- **One identifier, one record.** DOIs, PMIDs and PMCIDs are normalised, cross-checked and merged into a single metadata object.
- **Citation-ready output.** Deterministic BibTeX keys (`author2024keyword`), LaTeX-safe escaping, standard RIS, structured JSON and a short human summary.
- **Legal Open Access only.** Links come from publisher OA locations, Europe PMC, PubMed Central and DOAJ metadata. The tool never touches subscription full text and never circumvents access controls.
- **Built for scripts and agents.** Stable exit codes, `--json` output, polite rate limiting, and a small Python surface that is easy to wrap in an MCP server or pipeline.
- **Offline test suite.** The default tests use fixtures; a separate `LIVE=1` smoke test checks the real public APIs before a release.

## Install

Python 3.10 or newer. The package has **zero runtime dependencies**.

```bash
# Isolated CLI install from GitHub
pipx install git+https://github.com/871922384/pubmed-doi-open-access-cli

# Or with pip
pip install "git+https://github.com/871922384/pubmed-doi-open-access-cli"

# From a clone
git clone https://github.com/871922384/pubmed-doi-open-access-cli
cd pubmed-doi-open-access-cli
python3 -m pip install -e .
```

Two console entry points are installed:

| Command | Purpose |
| --- | --- |
| `pubmed-oa` | Full five-command interface |
| `doi2bib` | Shortcut that behaves like `pubmed-oa bibtex` |

## Five commands

| Command | What it does | Useful options |
| --- | --- | --- |
| `resolve <ID>` | Full metadata, identifiers, OA status and official OA links | `--json`, `--timeout` |
| `bibtex <ID>` | Standard `@article` BibTeX entry | `-o FILE` |
| `ris <ID>` | Standard `TY  - JOUR` RIS record | `-o FILE` |
| `search-oa <query>` | Europe PMC search restricted to Open Access records | `--limit`, `--json`, `--bibtex`, `-o FILE` |
| `batch <file>` | Resolve one identifier per line and export a citation file | `--format bibtex\|ris`, `--delay 0.2`, `-o FILE` |

### `resolve`

```bash
pubmed-oa resolve 10.1371/journal.pmed.0020124
pubmed-oa resolve PMID:16060722 --json
pubmed-oa resolve PMC1182327
```

```text
Title: Why Most Published Research Findings Are False
Authors: Ioannidis, John P. A.
Journal: PLoS Medicine, 2005
Citation: 2(8): e124
DOI: 10.1371/journal.pmed.0020124
IDs: PMID 16060722 | PMCID PMC1182327
Open access: open
Official OA links:
  - [HTML] Europe PMC: https://europepmc.org/articles/PMC1182327
  - [PDF] Europe PMC: https://europepmc.org/articles/PMC1182327?pdf=render
  - [HTML] PubMed Central: https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1182327/
Metadata sources: Crossref, Europe PMC
```

### `bibtex`

```bash
pubmed-oa bibtex 10.1371/journal.pmed.0020124
doi2bib 10.1371/journal.pmed.0020124        # identical output
```

```bibtex
@article{ioannidis2005most,
  author = {Ioannidis, John P. A.},
  title = {Why Most Published Research Findings Are False},
  journal = {PLoS Medicine},
  year = {2005},
  volume = {2},
  number = {8},
  pages = {e124},
  publisher = {Public Library of Science (PLoS)},
  doi = {10.1371/journal.pmed.0020124},
  issn = {1549-1676},
  pmid = {16060722},
  pmcid = {PMC1182327},
  url = {https://doi.org/10.1371/journal.pmed.0020124},
  abstract = {There is increasing concern that ...}   # abridged here
}
```

Special characters are escaped for LaTeX (`& % $ # _ ~ ^ \`), UTF-8 names are preserved, and keys are stable across exports. If two records in one batch would collide, suffixes `a`, `b`, `c` are added.

### `ris`

```bash
pubmed-oa ris PMID:16060722 -o refs.ris
```

```text
TY  - JOUR
AU  - Ioannidis, John P. A.
TI  - Why Most Published Research Findings Are False
JO  - PLoS Medicine
PY  - 2005
VL  - 2
IS  - 8
SP  - e124
DO  - 10.1371/journal.pmed.0020124
UR  - https://doi.org/10.1371/journal.pmed.0020124
AN  - PMID:16060722
AN  - PMCID:PMC1182327
DB  - PubMed
ER  - 
```

### `search-oa`

```bash
pubmed-oa search-oa "malaria vaccine" --limit 5
pubmed-oa search-oa "CAR-T toxicity" --limit 20 --bibtex -o car-t.bib
pubmed-oa search-oa "machine learning sepsis" --limit 10 --json
```

Europe PMC receives `(your query) AND (OPEN_ACCESS:y)`, so every returned record is flagged as Open Access by the index. Publisher, Europe PMC and PMC links are shown only when the record exposes an official OA location.

### `batch`

```bash
cat > ids.txt <<'EOF'
# one identifier per line; comments and blank lines are ignored
10.1371/journal.pmed.0020124
PMID:16060722
PMC1182327
EOF

pubmed-oa batch ids.txt --format bibtex --delay 0.2 -o library.bib
pubmed-oa batch ids.txt --format ris --delay 0.5 -o library.ris
```

The default pause between records is **0.2 s**. Failed lines are reported on stderr and do not abort the rest of the batch; the process exits `1` if any line failed.

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success |
| `1` | Upstream API/network failure, or partial batch failure |
| `2` | Invalid identifier, invalid option, or missing input file |
| `130` | Interrupted |

## Python API

```python
from pubmed_oa import Resolver, format_bibtex, format_json, format_ris, parse_identifier

resolver = Resolver()                      # polite defaults, 20 s timeout
work = resolver.resolve("PMID: 16060722")

print(work["title"])                       # Why Most Published Research Findings Are False
print(work["doi"], work["pmcid"])          # 10.1371/journal.pmed.0020124 PMC1182327
print(work["oa_status"])                   # open

print(format_bibtex(work))                 # BibTeX text
print(format_ris(work))                    # RIS text
print(format_json(work))                   # structured JSON

records = resolver.search_oa("malaria vaccine", limit=5)
for record in records:
    print(record["year"], record["title"], record["oa_urls"][:1])
```

Identifier helpers are usable on their own:

```python
from pubmed_oa import parse_identifier

ident = parse_identifier("https://doi.org/10.1371/JOURNAL.PMED.0020124")
assert ident.kind == "doi"
assert ident.value == "10.1371/journal.pmed.0020124"
assert ident.url == "https://doi.org/10.1371/journal.pmed.0020124"
```

Tune politeness or test with a custom transport:

```python
from pubmed_oa.clients import HttpClient, Resolver

resolver = Resolver(http=HttpClient(timeout=30), delay=0.5)
```

## Eight-language search guide

Europe PMC indexes English bibliographic metadata, so queries below stay in English; the localised terms help readers recognise "Open Access" in their own interface and documentation. The CLI itself is language-neutral and UTF-8 throughout.

| Language | “Open Access” | Example command |
| --- | --- | --- |
| English | Open Access | `pubmed-oa search-oa "breast cancer screening" --limit 10` |
| 简体中文 | 开放获取 | `pubmed-oa search-oa "lung cancer immunotherapy" --limit 10 --bibtex` |
| 日本語 | オープンアクセス | `pubmed-oa search-oa "diabetes remission" --limit 10` |
| Español | acceso abierto | `pubmed-oa search-oa "tuberculosis treatment" --limit 10` |
| Deutsch | Open Access | `pubmed-oa search-oa "sepsis biomarker" --limit 10 --json` |
| 한국어 | 오픈 액세스 | `pubmed-oa search-oa "gastric cancer survival" --limit 10` |
| Français | accès ouvert | `pubmed-oa search-oa "stroke rehabilitation" --limit 10` |
| Português | acesso aberto | `pubmed-oa search-oa "dengue surveillance" --limit 10` |

## Data sources and legal boundaries

| Source | Host | What is read | Key required |
| --- | --- | --- | --- |
| Crossref REST API | `api.crossref.org` | DOI metadata, bibliographic fields, licence statements | No |
| Europe PMC REST API | `www.ebi.ac.uk` | Search results, PMID/PMCID mapping, OA full-text links | No |
| OpenAlex API | `api.openalex.org` | Work metadata, OA status and OA landing/PDF locations | No |
| DOAJ API | `doaj.org` | Article metadata from Open Access journals | No |
| PubMed Central | `www.ncbi.nlm.nih.gov` | Canonical article URL constructed from a PMCID | No |

The HTTP client enforces an allow-list of those hosts, uses HTTPS only, sends an identifying `User-Agent`, and applies a timeout to every request.

**Boundaries this project keeps:**

- Reads public metadata and follows links that publishers or indexes already publish as Open Access.
- Does not download full-text PDFs, scrape article pages, automate browsers, or circumvent any access control.
- Does not provide journal ranking or evaluation data of any kind.
- Is not a diagnostic or treatment tool and processes no patient data.
- Does not claim any affiliation with, certification by, or endorsement from any reference manager or publisher. BibTeX and RIS are open, widely implemented exchange formats; files produced here can be imported by common tools, but no third-party product is involved in this project.
- Expects users to follow each API's terms of use. Batch mode defaults to a 0.2 s pause; keep it in place for large jobs.

## jikeyan.cn research ecosystem

The Chinese research portal publishes companion explainers and browser tools. Every link below was checked against the live sitemap mirror.

| Page | What it covers |
| --- | --- |
| <https://jikeyan.cn/tools/doi-pmid-lookup/> | DOI / PMID / PMCID lookup tool |
| <https://jikeyan.cn/tools/oa-finder/> | Open Access finder |
| <https://jikeyan.cn/tools/citation-deduplicator/> | Citation de-duplication |
| <https://jikeyan.cn/resources/crossref/> | Crossref metadata guide |
| <https://jikeyan.cn/resources/europe-pmc/> | Europe PMC guide |
| <https://jikeyan.cn/resources/openalex/> | OpenAlex guide |
| <https://jikeyan.cn/resources/doaj/> | DOAJ guide |
| <https://jikeyan.cn/resources/pubmed/> | PubMed guide |
| <https://jikeyan.cn/resources/pubmed-central-pmc/> | PubMed Central / PMCID guide |
| <https://jikeyan.cn/guides/europepmc-openalex-search-tips/> | Europe PMC + OpenAlex search tips |
| <https://jikeyan.cn/guides/jiyue-doi-pmid-citation-repair/> | DOI / PMID citation repair workflow |
| <https://jikeyan.cn/guides/jiyue-oa-search-six-sources/> | Six-source OA search workflow |
| <https://jikeyan.cn/guides/preprint-reading-compliance-guide/> | Preprint reading and compliance |
| <https://jikeyan.cn/journals/> | Journal reference pages |
| <https://jikeyan.cn/en/tools/> | English tools portal |

## Related open-source repositories

| Repository | Role |
| --- | --- |
| [jikeyan-research-mcp](https://github.com/871922384/jikeyan-research-mcp) | MCP server and structured research datasets for AI agents |
| [jikeyan-agent-skills](https://github.com/871922384/jikeyan-agent-skills) | Reusable agent skills for research workflows |
| [open-biomedical-oa-journals](https://github.com/871922384/open-biomedical-oa-journals) | Open biomedical journal metadata |
| [clinical-biostatistics-and-reporting-checklists](https://github.com/871922384/clinical-biostatistics-and-reporting-checklists) | Biostatistics and reporting checklist references |
| [medical-sample-size-calculator](https://github.com/871922384/medical-sample-size-calculator) | Sample-size calculators for clinical studies |
| [global-shift-calendars-2027-ics](https://github.com/871922384/global-shift-calendars-2027-ics) | Shift calendars in iCalendar format |

## Development and testing

```bash
git clone https://github.com/871922384/pubmed-doi-open-access-cli
cd pubmed-doi-open-access-cli
python3 -m pip install -e .

# Offline suite: fixtures, no network
python3 -m unittest discover -s tests -v

# Optional live smoke test before a release
LIVE=1 python3 -m unittest tests.test_pubmed_oa.LiveApiSmoke -v

# Build validation
python3 -m pip install build
python3 -m build
```

The offline suite covers identifier cleaning, all three metadata parsers plus DOAJ, BibTeX/RIS special characters and missing fields, every CLI branch, exit codes, batch files, repository compliance scanning, and a sitemap check for every `jikeyan.cn` URL referenced in this README. CI runs Python 3.10, 3.11 and 3.12 without network access; the live class is skipped unless `LIVE=1`.

```text
src/pubmed_oa/
├── identifiers.py   DOI / PMID / PMCID normalisation and detection
├── clients.py       HTTPS clients, parsers, merging resolver
├── formatters.py    BibTeX, RIS, JSON, human summary
└── cli.py           argparse interface and five subcommands
```

## License and citation

MIT. See [LICENSE](LICENSE) and [CITATION.cff](CITATION.cff).

```text
Jikeyan Research contributors. (2026). pubmed-doi-open-access-cli (v1.0.0).
https://github.com/871922384/pubmed-doi-open-access-cli
```

---

## 中文文档

**零第三方依赖的生物医学文献工具**：把 DOI、PMID 或 PMCID 变成规范的元数据、BibTeX / RIS 引文和合法开放获取链接。仅访问 Crossref、Europe PMC、OpenAlex、DOAJ 的公开接口，不需要 API Key，不上传任何数据。

* 工具页：<https://jikeyan.cn/tools/doi-pmid-lookup/>
* 开放获取检索：<https://jikeyan.cn/tools/oa-finder/>
* 英文工具入口：<https://jikeyan.cn/en/tools/>

### 安装

```bash
pipx install git+https://github.com/871922384/pubmed-doi-open-access-cli
# 或
pip install "git+https://github.com/871922384/pubmed-doi-open-access-cli"
```

要求 Python 3.10 及以上，运行时依赖为零。

### 五个子命令

| 命令 | 作用 | 常用参数 |
| --- | --- | --- |
| `pubmed-oa resolve <ID>` | 查询完整元数据、标识符与官方 OA 链接 | `--json` |
| `pubmed-oa bibtex <ID>` | 导出标准 BibTeX | `-o 文件` |
| `pubmed-oa ris <ID>` | 导出标准 RIS | `-o 文件` |
| `pubmed-oa search-oa <检索词>` | 在 Europe PMC 检索开放获取文献 | `--limit`、`--json`、`--bibtex` |
| `pubmed-oa batch <文件>` | 每行一个标识符，批量导出 `.bib` / `.ris` | `--format`、`--delay`、`-o` |

```bash
pubmed-oa resolve 10.1371/journal.pmed.0020124
doi2bib PMID:16060722                       # 等价于 pubmed-oa bibtex
pubmed-oa ris PMC1182327 -o refs.ris
pubmed-oa search-oa "malaria vaccine" --limit 5 --bibtex
pubmed-oa batch ids.txt --format ris --delay 0.2 -o library.ris
```

把 DOI 粘贴进终端即可，`https://doi.org/...`、`doi:...`、`PMID: 12345`、`PMC123456` 都会被自动清洗识别。

### Python 调用

```python
from pubmed_oa import Resolver, format_bibtex, parse_identifier

resolver = Resolver()
work = resolver.resolve("PMID: 16060722")
print(work["title"], work["doi"], work["oa_status"])
print(format_bibtex(work))
print(parse_identifier("PMC1182327").url)
```

### 数据源与合规边界

| 数据源 | 用途 |
| --- | --- |
| Crossref | DOI 元数据、期刊与许可声明 |
| Europe PMC | 文献检索、PMID / PMCID 映射、OA 链接 |
| OpenAlex | 作品元数据、OA 状态与官方 OA 地址 |
| DOAJ | 开放获取期刊文章元数据 |
| PubMed Central | 由 PMCID 生成的官方文章地址 |

- 只读取公开元数据，只展示出版方或索引方已公开的开放获取链接；不下载全文、不抓取文章页面、不规避任何访问控制。
- 不提供任何期刊评价或分区数据，不提供诊疗建议，不处理患者数据。
- 与任何文献管理软件、出版商均无隶属关系，也未获得其认证或认可；BibTeX 与 RIS 是通用交换格式，常见工具可直接导入。
- 请遵守各接口使用条款。批量模式默认间隔 0.2 秒，请勿改成高频请求。

### 生态与开发

配套页面：

- <https://jikeyan.cn/guides/europepmc-openalex-search-tips/>
- <https://jikeyan.cn/guides/jiyue-doi-pmid-citation-repair/>
- <https://jikeyan.cn/guides/jiyue-oa-search-six-sources/>
- <https://jikeyan.cn/resources/crossref/>
- <https://jikeyan.cn/resources/europe-pmc/>
- <https://jikeyan.cn/resources/openalex/>
- <https://jikeyan.cn/resources/doaj/>
- <https://jikeyan.cn/resources/pubmed-central-pmc/>
- <https://jikeyan.cn/journals/>

相关仓库：[jikeyan-research-mcp](https://github.com/871922384/jikeyan-research-mcp)、[jikeyan-agent-skills](https://github.com/871922384/jikeyan-agent-skills)、[open-biomedical-oa-journals](https://github.com/871922384/open-biomedical-oa-journals)、[clinical-biostatistics-and-reporting-checklists](https://github.com/871922384/clinical-biostatistics-and-reporting-checklists)、[medical-sample-size-calculator](https://github.com/871922384/medical-sample-size-calculator)、[global-shift-calendars-2027-ics](https://github.com/871922384/global-shift-calendars-2027-ics)。

测试：

```bash
python3 -m unittest discover -s tests -v          # 离线
LIVE=1 python3 -m unittest tests.test_pubmed_oa.LiveApiSmoke -v   # 发版前联网冒烟
```

MIT 许可。
