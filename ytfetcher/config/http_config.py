from ytfetcher.utils.headers import get_realistic_headers
from ytfetcher.exceptions import InvalidHeaders

class HTTPConfig:
    """
    Configuration object for HTTP client settings.

    This class provides a structured way to configure HTTP-related headers when making network requests. It ensures 
    that headers are valid and assigns default, realistic browser-like headers 
    if none are provided.

    Attributes:  
        headers (dict): 
            Dictionary of HTTP headers to be used in requests.
        compact_watch_page (bool):
            Opt in to reading only the initial configuration of supported watch
            pages during transcript retrieval.
    """
    def __init__(self, headers: dict | None = None, *, compact_watch_page: bool = False):
        self.headers = headers or get_realistic_headers()
        self.compact_watch_page = compact_watch_page

        if headers is not None and not isinstance(headers, dict):
            raise InvalidHeaders("Invalid headers.")
