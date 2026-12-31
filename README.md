# YTFetcher

[![codecov](https://codecov.io/gh/kaya70875/ytfetcher/branch/main/graph/badge.svg)](https://codecov.io/gh/kaya70875/ytfetcher)
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/ytfetcher?period=total&units=INTERNATIONAL_SYSTEM&left_color=BLACK&right_color=GREEN&left_text=downloads)](https://pepy.tech/projects/ytfetcher)
[![PyPI version](https://img.shields.io/pypi/v/ytfetcher)](https://pypi.org/project/ytfetcher/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Fetch **YouTube transcripts, video metadata, and comments** in bulk from the command line or Python. Export channels, playlists, search results, or individual videos to JSON, CSV, or TXT.

![YTFetcher demo showing the command ytfetcher channel NASA -m 20 -f json, transcript progress, and a sample from data.json](docs/assets/ytfetcher-demo.gif)

## Installation

Use Python 3.11–3.13.

```bash
pip install ytfetcher
```

## Quick CLI Usage

Fetch metadata and available transcripts for up to 20 videos from NASA’s YouTube channel.

```bash
ytfetcher channel NASA -m 20 -f json
```

YTFetcher writes `data.json` to the current directory. Replace `NASA` with another channel handle, change `-m` to set the video limit, or use `-f csv` or `-f txt` to switch formats.

[Python API](#basic-usage-python-api) · [More CLI examples](#cli-advanced) · [Export options](#exporting) · [Comments](#fetching-comments)

<details>
<summary>Table of contents</summary>

- [Installation](#installation)
- [Quick CLI Usage](#quick-cli-usage)
- [Basic Usage (Python API)](#basic-usage-python-api)
- [Features](#features)
- [Fetching Specific Channel Tabs (Videos / Shorts / Streams)](#fetching-specific-channel-tabs-videos--shorts--streams)
- [Using Different Fetchers](#using-different-fetchers)
- [YTFetcher Options](#ytfetcher-options)
- [Retrieve Different Languages](#retrieve-different-languages)
- [Controlling Transcript Concurrency](#controlling-transcript-concurrency)
- [Filtering](#filtering)
- [Converting Fetch Results to Rows](#converting-fetch-results-to-rows)
- [SQLite Cache](#sqlite-cache)
- [Failed Transcripts & Retry Behavior](#failed-transcripts--retry-behavior)
- [Fetching Only Manually Created Transcripts](#fetching-only-manually-created-transcripts)
- [Exporting](#exporting)
- [Fetching Comments](#fetching-comments)
- [Other Methods](#other-methods)
- [Proxy Configuration](#proxy-configuration)
- [Advanced HTTP Configuration (Optional)](#advanced-http-configuration-optional)
- [CLI (Advanced)](#cli-advanced)
- [Docker Quick Start](#docker-quick-start)
- [Contributing](#contributing)
- [Running Tests](#running-tests)
- [Running Type Check](#running-type-check)
- [Related Projects](#related-projects)
- [License](#license)
- [Contributors](#contributors)

</details>

---

## Basic Usage (Python API)

Use `from_channel()` to fetch the same data in Python. This example limits the request to two videos and prints the first transcript segment when available.

```python
from ytfetcher import YTFetcher

fetcher = YTFetcher.from_channel(channel_handle="NASA", max_results=2)
channel_data = fetcher.fetch_youtube_data()

for video in channel_data:
    print(video.metadata.title if video.metadata else video.video_id)
    if video.transcripts:
        print(video.transcripts[0].text)
```

`fetch_youtube_data()` returns a list of `ChannelData` objects. Each contains video metadata, transcript segments with timestamps, and a list of comments that is empty by default.

<details>
<summary>Example result</summary>

```python
[
    ChannelData(
        video_id="video1",
        transcripts=[
            Transcript(text="We have liftoff!", start=0.0, duration=2.4),
        ],
        metadata=DLSnippet(
            video_id="video1",
            title="A Journey to the Moon",
            url="https://youtu.be/video1",
            duration=120,
            view_count=1000,
        ),
        comments=[],
    ),
]
```

</details>

To include comments and preview the results in your terminal, use `fetch_with_comments()` and `PreviewRenderer`.

```python
from ytfetcher.services import PreviewRenderer

channel_data = fetcher.fetch_with_comments(max_comments=10)
preview = PreviewRenderer()
preview.render(data=channel_data, limit=4)
```

The preview shows up to four videos, with up to four transcript segments and four comments per video.

---

## Features

- Fetch videos from a channel, playlist, search query, or list of video IDs.
- Filter by title, duration, or view count before fetching transcripts.
- Choose transcript languages in order of preference and keep or omit timestamps.
- Include video metadata and comments, or fetch just the fields you need.
- Run transcript requests concurrently and reuse results with the SQLite cache.
- Export to JSON, CSV, or TXT from the CLI or Python.

---

## Fetching Specific Channel Tabs (Videos / Shorts / Streams)

Use the `tab` parameter in `from_channel()` to select which section of a channel to fetch.

Available options:
- `'videos'` (default)
- `'shorts'`
- `'streams'`

If not specified, the fetcher defaults to the **Videos** tab.

```python
# Fetch regular videos (default)
YTFetcher.from_channel(channel_handle="handle")

# Fetch Shorts
YTFetcher.from_channel(channel_handle="handle", tab="shorts")

# Fetch live streams
YTFetcher.from_channel(channel_handle="handle", tab="streams")
```
---

## Using Different Fetchers

`ytfetcher` supports various fetching options that includes:

- Fetching from a playlist id with `from_playlist_id` method.
- Fetching from video id's with `from_video_ids` method.
- Fetching from a search query with `from_search` method.

### Fetching from Playlist ID

Use `from_playlist_id` to retrieve metadata and transcripts for every video within a public or unlisted YouTube playlist.

```python
from ytfetcher import YTFetcher

fetcher = YTFetcher.from_playlist_id(
    playlist_id="playlistid1254"
)

# Rest is same ...
```

### Fetching With Custom Video IDs

If you already have specific video identifiers, `from_video_ids` allows you to target them directly.
This is the most efficient way to fetch data when you have an external list of URLs or IDs.

```python
from ytfetcher import YTFetcher

fetcher = YTFetcher.from_video_ids(
    video_ids=['video1', 'video2', 'video3']
)

# Rest is same ...
```

### Fetching With Search Query

The `from_search` method allows you to discover videos based on a keyword or phrase, similar to using the YouTube search bar. You can control the breadth of the search using the `max_results` parameter.

```py
from ytfetcher import YTFetcher

# Searches for the top 10 videos matching 'Artificial Intelligence'
fetcher = YTFetcher.from_search(
    query="Artificial Intelligence",
    max_results=10
)
```

---

## YTFetcher Options

YTFetcher provides a simple interface for customizing your fetching process with several optional parameters:

- **languages**: Specify preferred transcript languages (e.g., `["en", "tr"]`).
- **filters**: Apply filters to video metadata before transcripts are fetched.
- **manually_created** Fetch only manually created transcripts for more precise transcripts.
- **proxy_config** Provide custom proxy settings for preventing bans.
- **http_config** Define custom http headers.
- **cache_enabled** Enable or disable SQLite transcript cache. Enabled by default.
- **cache_path** Choose where cache file (`cache.sqlite3`) is stored.
- **max_concurrent_requests** Control how many transcript requests run at the same time.

These options can be passed to any of the fetcher methods (`from_channel`, `from_video_ids`, `from_playlist_id`, or `from_search`) to tailor the fetching process for your needs. You can use `FetchOptions` dataclass from `ytfetcher.config` for easily configure your options.

See below for examples of usages.

## Retrieve Different Languages

By default, YTFetcher uses the first available transcript. Set `languages` to request specific languages in order of preference.

```python
from ytfetcher import YTFetcher
from ytfetcher.config import FetchOptions

options = FetchOptions(languages=["tr", "en"])
fetcher = YTFetcher.from_channel(channel_handle="TheOffice", max_results=50, options=options)
```

Use `--languages` to set the same preference in the CLI.

```bash
ytfetcher channel TheOffice -m 50 -f csv --languages tr en
```

`ytfetcher` first tries to fetch the `Turkish` transcript. If it's not available, it falls back to `English`.

---

## Controlling Transcript Concurrency

By default, `ytfetcher` fetches up to 20 transcripts concurrently. You can lower this value for slower networks or stricter rate limits, or raise it when your network and proxy setup can handle more parallel requests.

```python
from ytfetcher import YTFetcher
from ytfetcher.config import FetchOptions

options = FetchOptions(
    max_concurrent_requests=10
)

fetcher = YTFetcher.from_channel(
    channel_handle="TheOffice",
    max_results=50,
    options=options
)
```

The same setting is available in the CLI with `--max-concurrency`:

```bash
ytfetcher channel TheOffice -m 50 -f json --max-concurrency 10
```

---

## Filtering

`ytfetcher` allows you to filter videos **before** fetching transcripts, which helps you focus on specific content and save processing time. Filters are applied to video metadata (duration, view count, title) and work with all fetcher methods.

### Available Filter Functions

The following filter functions are available in `ytfetcher.filters`:

- **`min_duration(sec: float)`** - Filter videos with duration greater than or equal to specified seconds
- **`max_duration(sec: float)`** - Filter videos with duration less than or equal to specified seconds
- **`min_views(n: int)`** - Filter videos with view count greater than or equal to specified number
- **`max_views(n: int)`** - Filter videos with view count less than or equal to specified number
- **`filter_by_title(search_query: str)`** - Filter videos whose title contains the search query (case-insensitive)

### Using Filters in Python API

Pass a list of filter functions to the `filters` parameter when creating a fetcher:

```python
from ytfetcher import YTFetcher
from ytfetcher.config import FetchOptions
from ytfetcher.filters import min_duration, min_views, filter_by_title

options = FetchOptions(
    filters=[
        min_views(5000),
        min_duration(600),  # At least 10 minutes
        filter_by_title("tutorial")
    ]
)

fetcher = YTFetcher.from_channel(
    channel_handle="TheOffice",
    max_results=50,
    options=options
)
```

### Using Filters in CLI

You can use filter arguments directly in the CLI:

```bash
# Filter by minimum views
ytfetcher channel TheOffice -m 50 -f json --min-views 1000

# Filter by minimum duration (in seconds)
ytfetcher channel TheOffice -m 50 -f csv --min-duration 300

# Filter by title substring
ytfetcher channel TheOffice -m 50 -f json --includes-title "episode"

# Combine multiple filters
ytfetcher channel TheOffice -m 50 -f json --min-views 1000 --min-duration 300 --includes-title "tutorial"
```

---

## Converting Fetch Results to Rows

If you want a flat, row-based structure for ML workflows (Pandas, HuggingFace datasets, JSON/Parquet), you can use the helper in `ytfetcher.utils` to join transcript segments. It accepts any fetch result returned by the public API, including `ChannelData`, `VideoTranscript`, `VideoComments`, and `DLSnippet` lists.

```python
from ytfetcher import YTFetcher
from ytfetcher.utils import channel_data_to_rows

fetcher = YTFetcher.from_channel(channel_handle="TheOffice", max_results=2)
channel_data = fetcher.fetch_with_comments(max_comments=5)

rows = channel_data_to_rows(channel_data, include_comments=True)
```

When comments are available, pass `include_comments=True` to include comment text in the output rows.

---

## SQLite Cache

`ytfetcher` now uses a local SQLite cache for transcripts. This significantly speeds up repeated fetches by reusing transcripts that were already fetched with the same transcript options.

### Python API cache options

```python
from ytfetcher import YTFetcher
from ytfetcher.config import FetchOptions

options = FetchOptions(
    cache_enabled=True,
    cache_path="./.ytfetcher_cache"
)

fetcher = YTFetcher.from_channel(
    channel_handle="TheOffice",
    max_results=20,
    options=options,
)
```

Disable cache when needed:

```python
from ytfetcher.config import FetchOptions

options = FetchOptions(cache_enabled=False)
```

Control cache expiration with TTL (days):

```python
from ytfetcher.config import FetchOptions

# Keep cached transcripts for 3 days
options = FetchOptions(cache_ttl=3)

# Disable expiration entirely
options = FetchOptions(cache_ttl=0)
```

### CLI cache options

Use `--no-cache` to skip reading/writing cache for a command:

```bash
ytfetcher channel TheOffice -m 20 --no-cache -f json
```

Set a custom cache directory:

```bash
ytfetcher channel TheOffice -m 20 --cache-path ./my_cache -f json
```

Set cache TTL in days (`0` disables expiration):

```bash
ytfetcher channel TheOffice -m 20 --cache-ttl 3 -f json
```

Clear cached transcripts:

```bash
ytfetcher cache --clean
```

Or clear a custom cache path:

```bash
ytfetcher cache --clean --cache-path ./my_cache
```

---

## Failed Transcripts & Retry Behavior

`ytfetcher` keeps transcript failures in a structured list and retries transient failures once automatically.

- Transient failures (for example temporary YouTube-side issues) are retried after a short delay.
- Permanent failures are tracked and can be inspected after any fetch operation.
- When cache is enabled, transient failures are not persisted as permanent cache failures.

```python
from ytfetcher import YTFetcher

fetcher = YTFetcher.from_channel(channel_handle="TheOffice", max_results=20)
results = fetcher.fetch_youtube_data()

failed = fetcher.get_failed_transcripts()
for item in failed:
    print(item.video_id, item.reason, item.message)
```

Use this when you want to audit gaps in your dataset and decide whether to re-run or skip problematic videos.

---

## Fetching Only Manually Created Transcripts

To exclude automatically generated captions, enable `manually_created` and specify at least one language.

```python
from ytfetcher import YTFetcher
from ytfetcher.config import FetchOptions

options = FetchOptions(manually_created=True, languages=["en"])
fetcher = YTFetcher.from_channel(channel_handle="TEDx", options=options)
```

In the CLI, pair `--manually-created` with `--languages`.

```bash
ytfetcher channel TEDx -f csv --manually-created --languages en
```

## Exporting

Use the exporter classes to export `ChannelData` or any other supported fetch result in **csv**, **json**, or **txt**.

```python
from ytfetcher.services import JSONExporter # OR you can import other exporters: TXTExporter, CSVExporter

channel_data = fetcher.fetch_youtube_data()

exporter = JSONExporter(
    channel_data=channel_data,
    allowed_metadata_list=['title'],   # You can customize this
    timing=True,                       # Include transcript start/duration
    filename='my_export',              # Base filename
    output_dir='./exports'             # Optional output directory
)

exporter.write()
```

### Exporting With CLI

You can also specify arguments when exporting which allows you to decide whether to exclude `timings` and choose desired `metadata`.

```bash
ytfetcher channel TheOffice -m 20 -f json --no-timing --metadata title description
```

This command will **exclude** `timings` from transcripts and keep only `title` and `description` as metadata.

---

## Fetching Comments

`ytfetcher` allows you fetch comments in bulk with additional metadata and transcripts or just comments alone.

Performance: Comment fetching is a resource-intensive process. The speed of extraction depends significantly on the user's internet connection and the total volume of comments being retrieved.

### Fetch Comments With Transcripts And Metadata

To fetch comments alongside with transcripts and metadata you can use `fetch_with_comments` method.

```python
fetcher = YTFetcher.from_channel("TheOffice", max_results=5)

channel_data_with_comments = fetcher.fetch_with_comments(max_comments=10)
```

This will simply fetch **top 10 comments** for every video alongside with transcript data.

Here's an example structure:

```python
[
    ChannelData(
        video_id='id1',
        transcripts=list[Transcript(...)],
        metadata=DLSnippet(...),
        comments=list[Comment(
            text='Comment one.',
            like_count=20,
            author='@author',
            time_text='8 days ago'
        )]
    )
]
```

### Fetch Only Comments

To fetch comments without transcripts you can use `fetch_comments` method.

```python
fetcher = YTFetcher.from_channel("TheOffice", max_results=5)

comments = fetcher.fetch_comments(max_comments=20)
```

This will return a list of `VideoComments` objects like this:

```python
[
    VideoComments(
        video_id='id1',
        comments=[
            Comment(
                text='Comment one.',
                like_count=20,
                author='@author',
                time_text='8 days ago'
            )
        ]
    )
]
```

### Fetching Comments With CLI

Fetching comments in `ytfetcher` with CLI is very easy.

To fetch comments with transcripts you can use the `--comments` mode. Use `--max-comments` to choose how many comments to fetch per video:

```bash
ytfetcher channel TheOffice -m 20 --comments --max-comments 10 -f json
```

To fetch only comments you can use the `--comments-only` mode:

```bash
ytfetcher channel TheOffice -m 20 --comments-only --max-comments 10 -f json
```

## Other Methods

You can also fetch only transcript data or metadata with video IDs using `fetch_transcripts` and `fetch_snippets`.

### Fetch Transcripts

```python
fetcher = YTFetcher.from_channel(channel_handle="TheOffice", max_results=2)
data = fetcher.fetch_transcripts()

print(data)
```

`fetch_transcripts()` returns `list[VideoTranscript]`. Each item contains the `video_id` and that video's transcript segments.

When you pass bare 11-character IDs to `from_video_ids()`, `fetch_transcripts()` skips
the metadata lookup unless you set filters. An unavailable video can therefore
appear in `get_failed_transcripts()` even if metadata extraction would have
skipped it. Duplicate IDs share one transcript lookup per batch. You can still
call `fetch_snippets()` or `fetch_youtube_data()` to get metadata.

### Fetch Snippets

```python
data = fetcher.fetch_snippets()
print(data)
```

`fetch_snippets()` returns `list[DLSnippet]` with video metadata only.

---

## Proxy Configuration

`YTFetcher` supports proxy usage for fetching YouTube transcripts:

```python
from ytfetcher import YTFetcher
from ytfetcher.config import GenericProxyConfig, WebshareProxyConfig, FetchOptions

options = FetchOptions(
    proxy_config=GenericProxyConfig() | WebshareProxyConfig()
)

fetcher = YTFetcher.from_channel(
    channel_handle="TheOffice",
    max_results=3,
    options=options
)
```

---

## Advanced HTTP Configuration (Optional)

`YTfetcher` already uses custom headers for mimic real browser behavior but if you want to change it, you can use a custom `HTTPConfig` class.

```python
from ytfetcher import YTFetcher
from ytfetcher.config import HTTPConfig, FetchOptions

custom_config = HTTPConfig(
    headers={"User-Agent": "ytfetcher/1.0"}
)

options = FetchOptions(
    http_config=custom_config
)

fetcher = YTFetcher.from_channel(
    channel_handle="TheOffice",
    max_results=10,
    options=options
)
```

---

### Reducing transcript traffic (experimental)

```python
from ytfetcher import YTFetcher
from ytfetcher.config import FetchOptions, HTTPConfig

options = FetchOptions(http_config=HTTPConfig(compact_watch_page=True))
results = YTFetcher.from_video_ids(["tKTZoB2Vjuk"], options=options).fetch_transcripts()
```

This option defaults to `False`. It stops reading supported watch pages after
the configuration field used by `youtube-transcript-api` 1.2.2. Player and
caption responses are still read in full. Unrecognized pages are read in full
on the same request. Early closing can require a new connection, and a proxy
may bill for bytes already buffered. Check provider usage before estimating
savings. Disable this option if the page format or client library changes.

---

## CLI (Advanced)

### CLI Overview

Run `ytfetcher --help` to list commands. Add `--help` after a command to see its options.

```bash
ytfetcher --help
ytfetcher channel --help
```

| Command | Purpose |
| --- | --- |
| `channel` | Fetch videos, Shorts, or streams from a channel. |
| `video` | Fetch one or more videos by ID. |
| `playlist` | Fetch videos from a playlist. |
| `search` | Fetch videos matching a search query. |
| `cache` | [Manage the local transcript cache](#cli-cache-options). |

### Basic Usage

```bash
ytfetcher channel <CHANNEL_HANDLE> -m <MAX_RESULTS> -f <FORMAT>
```

### Fetching Different Channel Tabs (Videos / Shorts / Streams)

Use `--tab` to choose which channel feed should be fetched.

```bash
# Default: videos
ytfetcher channel TheOffice -m 20 --tab videos -f json

# Fetch from the Shorts tab
ytfetcher channel TheOffice -m 20 --tab shorts -f json

# Fetch from the Live/Streams tab
ytfetcher channel TheOffice -m 20 --tab streams -f json
```

### Fetching by Video IDs

```bash
ytfetcher video video_id1 video_id2 ... -f json
```

### Fetching From Playlist Id

```bash
ytfetcher playlist playlistid123 -f csv -m 25
```

### Fetching with Search Method
```bash
ytfetcher search "AI Getting Jobs" -f json -m 25
```

### Using Webshare Proxy

```bash
ytfetcher channel <CHANNEL_HANDLE> -f json --webshare-proxy-username "<USERNAME>" --webshare-proxy-password "<PASSWORD>"
```

### Using Custom Proxy

```bash
ytfetcher channel <CHANNEL_HANDLE> -f json --http-proxy "http://user:pass@host:port" --https-proxy "https://user:pass@host:port"
```

### Controlling Transcript Concurrency

```bash
ytfetcher channel TheOffice -m 50 -f json --max-concurrency 10
```

Use `--max-concurrency` to control how many transcript requests run at the same time. The default is `20`.

---

## Docker Quick Start

The recommended way to run or develop YTFetcher is using Docker to ensure a clean, stable environment without needing local Python or dependency management.

```bash
docker-compose build
```

Use `docker-compose run` to execute your desired command inside the container.

```bash
docker-compose run ytfetcher poetry run ytfetcher channel TheOffice -m 20 -f json
```
---

## Contributing

```bash
git clone https://github.com/kaya70875/ytfetcher.git
cd ytfetcher
poetry install
```

---

## Running Tests

```bash
poetry run pytest
```

---

## Running Type Check

You should be passing all type checks to contribute `ytfetcher`.

```bash
poetry run mypy ytfetcher
```

---

## Related Projects

- [youtube-transcript-api](https://github.com/jdepoix/youtube-transcript-api)

---

## License

This project is licensed under the MIT License — see the [LICENSE](./LICENSE) file for details.

## Contributors

Thanks to everyone who has contributed to **ytfetcher** ❤️

[![Contributors](https://contrib.rocks/image?repo=kaya70875/ytfetcher)](https://github.com/kaya70875/ytfetcher/graphs/contributors)

---

⭐ If you find this useful, please star the repo or open an issue with feedback!
