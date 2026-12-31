from ytfetcher.models.channel import (
    VideoTranscript,
    Transcript,
    FailedTranscript,
    TranscriptFetchResult
)
from ytfetcher.config.http_config import HTTPConfig
from ytfetcher.exceptions import TranscriptFetchError
from ytfetcher.utils.state import should_disable_progress
from ytfetcher.utils.constants import PERMANENTLY_FAILED_EXCEPTIONS
from youtube_transcript_api.proxies import ProxyConfig
from youtube_transcript_api._errors import (
    CouldNotRetrieveTranscript,
    IpBlocked
)
from youtube_transcript_api import YouTubeTranscriptApi
from concurrent import futures
from requests.adapters import HTTPAdapter
from requests.exceptions import RequestException
from tqdm import tqdm
from typing import Iterable
from collections import Counter
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)
import requests
import logging
import re
import threading

logger = logging.getLogger(__name__)

class TimeoutSession(requests.Session):
    def __init__(self, compact_watch_page: bool = False):
        super().__init__()
        self.compact_watch_page = compact_watch_page

    def request(self, method, url, **kwargs):
        kwargs.setdefault('timeout', 10)
        if (self.compact_watch_page and method.upper() == "GET" and
                url.startswith("https://www.youtube.com/watch?") and "stream" not in kwargs):
            with super().request(method, url, stream=True, **kwargs) as response:
                if (response.status_code != 200 or response.history or
                        "text/html" not in response.headers.get("Content-Type", "")):
                    _ = response.content
                    return response
                content = self._read_watch_page(response)
            # Close the unread socket before marking the buffered response consumed.
            response._content = content
            response._content_consumed = True
            return response
        return super().request(method, url, **kwargs)

    @staticmethod
    def _read_watch_page(response: requests.Response) -> bytes:
        # youtube-transcript-api 1.2.x reads the page configuration, then
        # requests the player and captions separately. Never trim those responses.
        parts = response.iter_content(chunk_size=16384)
        data = bytearray()
        for part in parts:
            data.extend(part)
            # The script can contain a large page payload after this field.
            # Require the complete field, even when it straddles two chunks.
            if (b"ytcfg.set(" in data and
                    re.search(rb'"INNERTUBE_API_KEY":\s*"[^"]+"', data)):
                break
            if len(data) >= 131072:
                # Unknown layout: finish the same request without re-downloading.
                data.extend(b"".join(parts))
                break
        return bytes(data)

class TranscriptFetcher:
    """
    Synchronously fetches transcripts for a list of YouTube video IDs
    using the YouTube Transcript API.

    Transcripts are fetched concurrently using threads, while optionally
    supporting proxy configurations and custom HTTP settings.

    When `manually_created=True`, the fetcher only retrieves manually created
    transcripts and skips auto-generated ones. This is useful for videos where
    you only want creator-provided transcripts and not AI-generated ones.

    Args:
        video_ids (list[str]):
            List of YouTube video IDs to fetch transcripts for.

        http_config (HTTPConfig):
            Optional HTTP configuration (e.g., headers, timeout).

        proxy_config (ProxyConfig | None):
            Optional proxy configuration for the YouTube Transcript API.

        languages (Iterable[str] | None):
            A list of language codes in descending priority.
            For example, if this is set to ["de", "en"], it will first try
            to fetch the German transcript ("de") and then the English one
            ("en") if it fails. Defaults to None.

        manually_created (bool):
            If True, only fetch manually created transcripts (skips auto-generated).
            If False, fetches auto-generated transcripts. Defaults to False.
        
        max_concurrent_requests (int):
            Maximum number of concurrent network requests to make when fetching transcripts.
    """

    def __init__(
        self,
        video_ids: list[str],
        http_config: HTTPConfig | None = None,
        proxy_config: ProxyConfig | None = None,
        languages: Iterable[str] | None = None,
        manually_created: bool = False,
        max_concurrent_requests: int = 20
    ):
        """
        Initialize the TranscriptFetcher.

        Args:
            video_ids: List of YouTube video IDs to fetch transcripts for.
            http_config: Optional HTTP configuration (e.g., headers, timeout).
            proxy_config: Optional proxy configuration for the YouTube Transcript API.
            languages: List of language codes in descending priority. Defaults to ("en",).
            manually_created: If True, only fetch manually created transcripts
                and skip auto-generated ones. When True and no manual transcripts
                are found, logs an error. Defaults to False.
            max_concurrent_requests: Maximum number of concurrent network requests to make when fetching transcripts.
        """

        self.http_config = http_config or HTTPConfig()
        self.proxy_config = proxy_config
        self.video_ids = video_ids
        self.languages = languages
        self.manually_created = manually_created
        self.max_concurrent_requests = max_concurrent_requests

        if self.max_concurrent_requests < 1:
            raise ValueError("max_concurrent_requests must be at least 1.")

        self._network_warning_shown = threading.Event()
        self._warning_lock = threading.Lock()
        self._ip_blocked = threading.Event()

        self._session = TimeoutSession(compact_watch_page=self.http_config.compact_watch_page)
        self._session.headers.update(self.http_config.headers)

        adapter = HTTPAdapter(
            pool_connections=self.max_concurrent_requests,
            pool_maxsize=self.max_concurrent_requests
        )

        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

        if manually_created and not languages:
            raise TranscriptFetchError(
                "You must provide a language when using manually_created."
            )

    def fetch(self) -> TranscriptFetchResult:
        """
        Synchronously fetches transcripts for all provided video IDs.

        Transcripts are fetched using threads wrapped in ThreadPoolExecutor. Results are streamed as they are completed,
        and errors like `NoTranscriptFound`, `TranscriptsDisabled`, or `VideoUnavailable` are silently handled.

        Returns:
            list[VideoTranscript]: A list of successful transcripts from list of videos with video_id information.
        """

        logger.debug(
            "Starting transcript fetch: %d videos | languages=%s | manually_created=%s",
            len(self.video_ids),
            self.languages,
            self.manually_created,
        )

        if not self.video_ids:
            return TranscriptFetchResult(success=[], failed=[])

        try:
            with futures.ThreadPoolExecutor(max_workers=self.max_concurrent_requests) as executor:
                tasks, cancelled = self._submit_tasks(executor=executor)
                result = self._collect_results(tasks=tasks)
                result.failed.extend(cancelled)

                if not result.success and self.manually_created: 
                    logger.info(f"No manually created transcripts found for requested languages: {self.languages}")
            
                if len(self.video_ids) == len(result.failed):
                    summary = Counter(f.reason for f in result.failed)
                    logger.warning(
                        "All %d transcript fetches failed. Reasons: %s",
                        len(self.video_ids),
                        dict(summary)
                    )

                return result
        finally:
            self._session.close()

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=3, max=8),
        retry=retry_if_exception_type((RequestException))
    )
    def _fetch_single(self, video_id: str) -> VideoTranscript | FailedTranscript:
        """
        Fetches a single transcript and returns structured data.

        Handles known errors from the YouTube Transcript API gracefully.
        Logs warnings for unavailable or disabled transcripts.

        Parameters:
            video_id (str): The ID of the YouTube video to fetch.

        Returns:
            VideoTranscript | None: A dictionary with transcript and video_id,
                         or None if transcript is unavailable.
        """
        try:
            if self._ip_blocked.is_set():
                return FailedTranscript(
                    video_id=video_id,
                    reason='IpBlocked',
                    message="Cancelled due to IP block",
                    is_permanent_exception=False
                )
            yt_api = YouTubeTranscriptApi(http_client=self._session, proxy_config=self.proxy_config)
            transcript: list[Transcript] = self._decide_fetch_method(yt_api, video_id)

            if not transcript:
                logger.warning("No transcript found for video_id: %s", video_id)
                return FailedTranscript(
                    video_id=video_id,
                    reason="NoTranscriptFound",
                    message=None,
                    is_permanent_exception=True
                )

            cleaned_transcript = self._clean_transcripts(transcript)
            logger.debug("Transcript fetched for %s", video_id)
            return VideoTranscript(
                video_id=video_id,
                transcripts=cleaned_transcript
            )
        except IpBlocked as e:
            logger.error("YouTube is blocking your IP address. Please try using a proxy or wait before retrying.", exc_info=True)
            self._ip_blocked.set()
            raise
        except CouldNotRetrieveTranscript as e:
            logger.debug(str(e).replace(e.GITHUB_REFERRAL, ''), exc_info=True)
            return FailedTranscript(
                video_id=video_id,
                reason=type(e).__name__,
                message=None,
                is_permanent_exception=isinstance(e, PERMANENTLY_FAILED_EXCEPTIONS)
            )
        except RequestException as e:
            logger.debug("Network error while fetching transcript for %s: %s", video_id, str(e))
            with self._warning_lock:
                if not self._network_warning_shown.is_set():
                    self._network_warning_shown.set()
                    logger.warning(
                        "Network issues detected while fetching transcripts. This may be due to connectivity problems or rate limiting. "
                        "The fetcher will automatically retry failed requests up to 3 times with exponential backoff. "
                        "If you continue to see this warning, consider using a proxy or checking your network connection."
                    )
            raise
        except Exception as e:
            logger.exception("Unexpected error while fetching transcript for %s", video_id)
            raise

    def _decide_fetch_method(self, yt_api: YouTubeTranscriptApi, video_id: str) -> list[Transcript]:
        """
        Selects and executes the appropriate transcript retrieval strategy.

        Strategy selection is based on the instance configuration:

        - If `manually_created` is True, attempts to fetch only manually created
        transcripts for the configured languages.
        - If `languages` is None, fetches the first available transcript
        regardless of language or origin.
        - Otherwise, fetches a transcript matching the configured language
        priority using the API's built-in selection logic.

        Args:
            yt_api: Initialized YouTubeTranscriptApi instance.
            video_id: YouTube video ID to retrieve transcripts for.

        Returns:
            A list of validated Transcript objects if successful,
            otherwise an empty list when no suitable transcript is found.
        """
        if self.manually_created:
            return self._fetch_manual_transcript(yt_api=yt_api, video_id=video_id)
        
        elif self.languages is None:
            return self._fetch_first_available_transcript(yt_api=yt_api, video_id=video_id)
        
        return self._fetch_by_languages(yt_api=yt_api, video_id=video_id)
    
    def _fetch_manual_transcript(
        self,
        yt_api: YouTubeTranscriptApi,
        video_id: str
    ) -> list[Transcript]:
        """
        Fetches manually created transcripts for the given video.

        Attempts to retrieve a manually created transcript matching the
        configured language priority. If no such transcript exists,
        returns an empty list without raising an exception.

        Args:
            yt_api: Initialized YouTubeTranscriptApi instance.
            video_id: YouTube video ID.

        Returns:
            A list of validated Transcript objects if a manually created
            transcript is found, otherwise an empty list.
        """

        assert self.languages is not None, "languages must not be None here."

        transcript = (
            yt_api
            .list(video_id)
            .find_manually_created_transcript(language_codes=self.languages)
        )
        raw = transcript.fetch().to_raw_data()
        return self._convert_to_transcript_object(raw)

    def _fetch_first_available_transcript(
        self,
        yt_api: YouTubeTranscriptApi,
        video_id: str
    ) -> list[Transcript]:
        """
        Fetches the first available transcript for a video.

        Iterates through the transcript list returned by the API and
        retrieves the first transcript encountered, regardless of language
        or whether it is manually created or auto-generated.

        Args:
            yt_api: Initialized YouTubeTranscriptApi instance.
            video_id: YouTube video ID.

        Returns:
            A list of validated Transcript objects if any transcript
            is available, otherwise an empty list.
        """

        transcript_list = yt_api.list(video_id)
        for transcript in transcript_list:
            raw = transcript.fetch().to_raw_data()
            return self._convert_to_transcript_object(raw)
        
        return []
    def _fetch_by_languages(
        self,
        yt_api: YouTubeTranscriptApi,
        video_id: str
    ) -> list[Transcript]:
        """
        Fetches a transcript matching the configured language priority.

        Uses the YouTubeTranscriptApi `fetch` method to automatically
        select a transcript based on the provided language codes in
        descending priority.

        Args:
            yt_api: Initialized YouTubeTranscriptApi instance.
            video_id: YouTube video ID.

        Returns:
            A list of validated Transcript objects corresponding to
            the matched language selection.

        Raises:
            NoTranscriptFound: If no transcript matches the language criteria.
            Other API-related exceptions may propagate to the caller.
        """

        assert self.languages is not None, "languages must not be None here."

        raw = yt_api.fetch(
            video_id=video_id,
            languages=self.languages
        ).to_raw_data()

        return self._convert_to_transcript_object(raw)

    def _submit_tasks(self, executor: futures.ThreadPoolExecutor) -> tuple[dict[futures.Future, str], list[FailedTranscript]]:
        tasks = {}
        cancelled = []
        for video_id in self.video_ids:
            if self._ip_blocked.is_set():
                cancelled.append(FailedTranscript(
                    video_id=video_id,
                    reason="IpBlocked",
                    message="Cancelled due to IP block",
                    is_permanent_exception=False
                ))
            else:
                tasks[executor.submit(self._fetch_single, video_id)] = video_id
        return tasks, cancelled

    def _collect_results(self, tasks: dict[futures.Future, str]) -> TranscriptFetchResult:
        """
        Collects successful VideoTranscript objects from completed futures.

        Iterates over completed futures from the thread pool, extracts
        non-None results, and returns them as a list. Progress is displayed
        using a tqdm progress bar unless disabled.

        Args:
            tasks: List of Future objects representing in-progress transcript
                fetch operations.
        """
        success: list[VideoTranscript] = []
        failed: list[FailedTranscript] = []

        for future in tqdm(futures.as_completed(tasks), total=len(tasks), desc="Fetching transcripts", unit='transcript', disable=should_disable_progress()):
            video_id = tasks[future]
            try:
                result = future.result()
                if isinstance(result, VideoTranscript):
                    success.append(result)
                elif isinstance(result, FailedTranscript):
                    failed.append(result)
            except IpBlocked:
                logger.error('IP blocked. Stopping all operations.')
                failed.append(FailedTranscript(
                    video_id=video_id,
                    reason="IpBlocked",
                    message="Fetch stopped due to IP block",
                    is_permanent_exception=False
                ))
                self._cancel_tasks(tasks=tasks)
                break
            except RequestException as e:
                logger.debug(
                    "Failed to fetch transcript for %s after retries: %s",
                    video_id,
                    str(e)
                )
                failed.append(FailedTranscript(
                    video_id=video_id,
                    reason="TransientNetworkError",
                    message="Connection failed after retries"
                ))
            except Exception as e:
                logger.exception('Unexpected error while retrieving result from future.')
                failed.append(FailedTranscript(
                    video_id=video_id,
                    reason="UnexpectedError",
                    message=str(e)
                ))

        logger.info("Collected %d successful transcripts out of %d tasks", len(success), len(tasks))

        return TranscriptFetchResult(success=success, failed=failed)
    
    @staticmethod
    def _cancel_tasks(tasks: dict[futures.Future, str]):
        cancelled_count = 0
        for f, vid in tasks.items():
            if not f.done():
                cancelled = f.cancel()
                if not cancelled:
                    logger.debug("Task for %s still running and cannot be cancelled", vid)
                else:
                    cancelled_count += 1
        
        if cancelled_count:
            logger.info("Cancelled %d queued tasks due to IP block.", cancelled_count)

    @staticmethod
    def _clean_transcripts(transcripts: list[Transcript]) -> list[Transcript]:
        """
        Cleans unnecessary text from transcripts like [Music], [Applause], etc.
        Returns:
            list[Transcript]: list of Transcript objects.
        """
        for entry in transcripts:

            # Remove unnecessary text patterns like [Music], [Applause], etc.
            cleaned_text = re.sub(r'\[.*?\]', '', entry.text)

            # Remove leading '>>' markers (and optional spaces)
            cleaned_text = re.sub(r'^\s*>>\s*', '', cleaned_text)

            # Remove extra whitespace
            cleaned_text = ' '.join(cleaned_text.split())

            # Update the transcript text
            entry.text = cleaned_text

        return transcripts
    
    @staticmethod
    def _convert_to_transcript_object(transcript_dict: list[dict]) -> list[Transcript]:
        """
        Converts raw transcript dictionaries to Transcript model objects.

        Uses Pydantic model validation to ensure each dictionary conforms to
        the Transcript model schema. Assumes all input dictionaries are valid
        and complete.

        Args:
            transcript_dict: List of dictionaries containing raw transcript data
                with fields like text, start, and duration.

        Returns:
            List of validated Transcript model objects.
        """
        # No need for exception handling, transcripts should be complete.
        return [Transcript.model_validate(transcript) for transcript in transcript_dict]

