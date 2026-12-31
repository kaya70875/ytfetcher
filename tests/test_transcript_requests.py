from io import BytesIO
from unittest.mock import patch

import pytest
import requests

from ytfetcher import DLSnippet, VideoTranscript, YTFetcher
from ytfetcher._transcript_fetcher import TimeoutSession, TranscriptFetcher
from ytfetcher._youtube_dl import VideoListFetcher
from ytfetcher.config import FetchOptions, HTTPConfig
from ytfetcher.models.channel import FailedTranscript, Transcript


FIRST, SECOND = "abcdefghijk", "X-12345_789"
WATCH = "https://www.youtube.com/watch?v=" + FIRST
SCRIPT = b'<script>ytcfg.set({"INNERTUBE_API_KEY":"example"});</script>'


def transcript(vid):
    return VideoTranscript(video_id=vid, transcripts=[
        Transcript(text="test " + vid, start=0.25, duration=2.625)
    ])


@pytest.mark.parametrize("cache", [True, False])
def test_transcripts_skip_metadata_and_fetch_unique_ids_once(tmp_path, cache):
    options = FetchOptions(cache_enabled=cache, cache_path=str(tmp_path))
    ids = [FIRST, SECOND, FIRST]
    with patch.object(VideoListFetcher, "fetch") as metadata, patch.object(
        TranscriptFetcher, "_fetch_single", side_effect=transcript
    ) as request:
        expected = [transcript(vid) for vid in ids]
        assert YTFetcher.from_video_ids(ids, options).fetch_transcripts() == expected
        if cache:
            assert YTFetcher.from_video_ids(ids, options).fetch_transcripts() == expected
        assert request.call_count == 2
        metadata.assert_not_called()


def test_repeated_transient_failure_retried_once():
    options = FetchOptions(cache_enabled=False, recovery_delay=0)
    fetcher = YTFetcher.from_video_ids([FIRST, FIRST], options)
    failure = FailedTranscript(video_id=FIRST, reason="TransientNetworkError")
    with patch.object(TranscriptFetcher, "_fetch_single", side_effect=[failure, transcript(FIRST)]) as request:
        assert fetcher.fetch_transcripts() == [transcript(FIRST)] * 2
        assert not fetcher.get_failed_transcripts()
        assert request.call_count == 2


def test_filters_still_use_metadata():
    options = FetchOptions(cache_enabled=False, filters=[lambda s: s.title == "include"])
    fetcher = YTFetcher.from_video_ids([FIRST, SECOND], options)
    snippets = [DLSnippet(video_id=FIRST, title="skip"), DLSnippet(video_id=SECOND, title="include")]
    with patch.object(VideoListFetcher, "fetch", return_value=snippets) as metadata, patch.object(
        TranscriptFetcher, "_fetch_single", side_effect=transcript
    ) as request:
        assert fetcher.fetch_transcripts() == [transcript(SECOND)]
        request.assert_called_once_with(SECOND)
        metadata.assert_called_once()


def test_full_result_after_transcripts_still_includes_metadata(tmp_path):
    options = FetchOptions(cache_path=str(tmp_path))
    fetcher = YTFetcher.from_video_ids([FIRST], options)
    snippet = DLSnippet(video_id=FIRST, title="Original")
    with patch.object(VideoListFetcher, "fetch", return_value=[snippet]) as metadata, patch.object(
        TranscriptFetcher, "_fetch_single", side_effect=transcript
    ) as request:
        result = fetcher.fetch_transcripts()
        metadata.assert_not_called()
        full = fetcher.fetch_youtube_data()
        assert full[0].metadata == snippet
        assert full[0].transcripts == result[0].transcripts
        request.assert_called_once_with(FIRST)
        metadata.assert_called_once()


def html_response(body):
    response = requests.Response()
    response.status_code = 200
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.raw = BytesIO(body)
    return response


def test_compact_page_reads_complete_config_across_chunks_and_closes_socket():
    response = html_response(b"<script>ytcfg.set({});</script>" + b" " * 16340 + SCRIPT + b" " * 20000 + b"tail")
    fetcher = TranscriptFetcher([FIRST], http_config=HTTPConfig(compact_watch_page=True))
    with fetcher._session as session, patch.object(requests.Session, "request", return_value=response) as send:
        result = session.get(WATCH)
        assert SCRIPT in result.content
        assert "tail" not in result.text
        assert response.raw.closed
        assert send.call_count == 1 and send.call_args.kwargs["stream"]


@pytest.mark.parametrize("case", ["unknown", "incomplete", "redirect", "error", "not_html"])
def test_compact_page_preserves_other_responses_without_second_request(case):
    start = {"unknown": b"unrecognized", "incomplete": SCRIPT.split(b'example')[0]}.get(case, SCRIPT)
    body = start + b" " * 150000 + b"tail"
    response = html_response(body)
    if case == "redirect":
        response.history = [requests.Response()]
    elif case == "error":
        response.status_code = 429
    elif case == "not_html":
        response.headers["Content-Type"] = "application/json"
    with TimeoutSession(True) as session, patch.object(requests.Session, "request", return_value=response) as send:
        assert session.get(WATCH).content == body
        assert send.call_count == 1


@pytest.mark.parametrize("enabled,method,url", [
    (False, "GET", WATCH),
    (True, "GET", "https://www.youtube.com/api/timedtext"),
    (True, "POST", "https://www.youtube.com/youtubei/v1/player"),
])
def test_regular_requests_do_not_enable_streaming(enabled, method, url):
    with TimeoutSession(enabled) as session, patch.object(requests.Session, "request") as send:
        session.request(method, url)
        send.assert_called_once_with(method, url, timeout=10)
