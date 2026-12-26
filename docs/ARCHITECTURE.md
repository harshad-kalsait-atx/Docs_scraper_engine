# Architecture

## Overview

```mermaid
flowchart TB
    user([User])

    subgraph entry [Entry points]
        cli["cli.py<br/>command line"]
        app["app.py, app_pages/<br/>dashboard"]
    end

    scraper["scraper.py<br/>Scraper: one whole run"]

    subgraph search [search]
        searcher["Searcher"]
        guard["guard<br/>refuses personal-ID queries"]
        strategies["DocumentSearch / ImageSearch"]
        client["EngineClient<br/>rate limits, unique links"]
        server["SearxngServer<br/>starts and stops Docker"]
    end

    subgraph download [download]
        downloader["Downloader<br/>parallel, retries, file checks"]
    end

    subgraph storage [storage]
        tables["ResultsTable / Manifest"]
        book["LinkBook"]
    end

    searxng[("SearXNG<br/>in Docker")]
    engines(["Search engines"])
    sites(["Websites"])
    files[("downloads/")]

    user --> cli & app
    cli --> scraper
    app --> scraper
    app -- "manages links" --> book
    scraper --> server & searcher & downloader & tables & book
    searcher --> guard & strategies
    strategies --> client
    client --> searxng
    server -. controls .-> searxng
    searxng --> engines
    downloader --> sites
    downloader --> tables
    downloader --> files
    tables --> files
    book --> files
```

Every part also uses `core/` (settings, file types, data models, errors, logging), left out above to
keep the diagram readable. `core/` itself depends on none of the other parts.

The command line and the dashboard run the same `Scraper`, so both start SearXNG and fill
`links.xlsx` in the same way. `ui.py` holds what the dashboard pages share.

## What happens in one run

```mermaid
sequenceDiagram
    actor User
    participant CLI as cli.py
    participant S as Scraper
    participant X as SearxngServer
    participant F as Searcher
    participant D as Downloader
    participant L as LinkBook

    User->>CLI: python scrape.py "keyword"
    CLI->>S: search(keywords, types, max)
    S->>X: start SearXNG if needed
    S->>F: search_many()
    F->>F: guard check, then parallel searches
    F-->>S: links and skipped keywords
    S->>X: stop SearXNG if we started it
    S->>S: write results.json / results.csv
    CLI->>S: download(results)
    S->>D: download_many()
    D->>D: fetch, check type, remove duplicates, save
    D->>D: append to manifest.json / manifest.csv
    D-->>S: one record per link
    S->>L: record_run(): downloaded / not_downloaded
    L-->>S: links.xlsx updated
    S-->>CLI: records
    CLI-->>User: summary and file locations
```

## Classes

```mermaid
classDiagram
    class Scraper {
        +search(keywords, types, max_results, per_engine)
        +download(results, progress)
        +download_recorded(results, progress)
        +record_links(results, downloaded)
    }
    class Searcher {
        +search_many(keywords, types, max_results, per_engine)
    }
    class SearchStrategy {
        <<abstract>>
        +find(keyword, type_key)
    }
    class EngineClient {
        +available(engines)
        +request(engine, query, page)
        +claim(url, engine)
        +report(engines)
    }
    class SearxngServer {
        +engines(timeout)
    }
    class Downloader {
        +download(result)
        +download_many(results, progress)
    }
    class RecordTable {
        <<base>>
    }
    class ResultsTable {
        +replace(results)
    }
    class Manifest {
        +append(records)
    }
    class LinkBook {
        +record_run(results, downloaded)
        +mark_downloaded(urls)
        +remove(links)
        +sheets()
    }
    class Record {
        <<base>>
        +to_dict()
        +columns()
    }
    class FileType {
        +accepts_url(url)
        +matches(data, content_type)
        +pick_extension(data, urls)
    }

    Scraper *-- Searcher
    Scraper *-- Downloader
    Scraper *-- ResultsTable
    Scraper *-- LinkBook
    Scraper ..> SearxngServer
    Searcher ..> SearchStrategy
    SearchStrategy <|-- DocumentSearch
    SearchStrategy <|-- ImageSearch
    SearchStrategy o-- EngineClient
    EngineClient ..> SearxngServer
    DocumentSearch ..> FileType
    Downloader ..> FileType
    Downloader *-- Manifest
    RecordTable <|-- ResultsTable
    RecordTable <|-- Manifest
    Record <|-- Result
    Record <|-- DownloadRecord
    ResultsTable ..> Result
    Manifest ..> DownloadRecord
```

## Where to change what

| To… | Change |
|---|---|
| add a file type | `FILE_TYPES` in `core/file_types.py` |
| add a setting | `DEFAULTS` and the constants in `core/config.py`, then `config.toml` |
| search in a new way | add a `SearchStrategy` in `search/strategies.py` and choose it in `Searcher.search_many` |
| write another JSON + CSV output | add a `RecordTable` in `storage/tables.py` |
| change the Excel columns or sheets | `storage/link_book.py` |
| explain an error better | `explain_error` in `core/runlog.py` |
| change a dashboard page | `app_pages/`, and `ui.py` for the look |
| change which queries are refused | `search/guard.py` |
