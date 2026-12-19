"""SSRF-protected website and YouTube URL fetcher and readable content extractor."""

import ipaddress
import logging
import re
import socket
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from ...config import Settings
from .base import ExtractedSegment, ExtractionError, ExtractionResult

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "169.254.169.254",
}


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        return _is_disallowed_ip(ip_obj.ipv4_mapped)
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_external_url(raw_url: str) -> str:
    """Validate scheme, hostname, and resolved IP addresses against SSRF targets."""
    cleaned = raw_url.strip()
    parsed = urlparse(cleaned)

    if parsed.scheme.lower() not in {"http", "https"}:
        raise ExtractionError(
            f"Unsupported URL scheme '{parsed.scheme or 'none'}'. Only http and https are allowed.",
            status_code=400,
        )

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ExtractionError("URL must include a valid hostname.", status_code=400)

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith((".local", ".internal", ".localhost")):
        raise ExtractionError("Access to local or internal network hosts is blocked.", status_code=400)

    # Reject literal private/loopback IPs immediately
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_disallowed_ip(literal_ip):
            raise ExtractionError("Access to private, loopback, or link-local IP addresses is blocked.", status_code=400)
        return cleaned

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ExtractionError(f"Could not resolve hostname '{hostname}'.", status_code=400) from exc

    if not addr_info:
        raise ExtractionError(f"No DNS addresses found for '{hostname}'.", status_code=400)

    for _family, _socktype, _proto, _canonname, sockaddr in addr_info:
        ip_str = sockaddr[0].split("%")[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if _is_disallowed_ip(ip_obj):
            raise ExtractionError(
                "Destination resolves to a private, loopback, or link-local IP address.",
                status_code=400,
            )

    return cleaned


def _extract_readable_html(html_text: str) -> tuple[str | None, str]:
    soup = BeautifulSoup(html_text, "html.parser")
    title_tag = soup.find("title")
    page_title = title_tag.get_text(" ", strip=True) if title_tag else None

    for tag_name in ("script", "style", "noscript", "svg", "nav", "footer", "aside", "form", "iframe"):
        for tag in soup.find_all(tag_name):
            tag.decompose()

    for selector in (
        "[role='banner']",
        "[role='navigation']",
        "[aria-label*='cookie' i]",
        "[class*='cookie' i]",
        "[id*='cookie' i]",
        "[class*='consent' i]",
        "[class*='advert' i]",
        "[class*='promo' i]",
    ):
        for noisy in soup.select(selector):
            noisy.decompose()

    main_container = soup.find("main") or soup.find("article") or soup.body or soup
    blocks: list[str] = []
    for elem in main_container.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "th"]):
        txt = elem.get_text(" ", strip=True)
        if txt and len(txt) > 1:
            blocks.append(txt)

    if not blocks:
        fallback_txt = main_container.get_text("\n", strip=True)
        return page_title, fallback_txt

    # Deduplicate consecutive identical blocks while preserving order
    deduped: list[str] = []
    for blk in blocks:
        if not deduped or deduped[-1] != blk:
            deduped.append(blk)

    return page_title, "\n".join(deduped)


def _extract_youtube_video_id(raw_url: str) -> str | None:
    parsed = urlparse(raw_url.strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in YOUTUBE_HOSTS:
        return None

    path_parts = [p for p in parsed.path.split("/") if p]
    if host in {"youtu.be", "www.youtu.be"} and path_parts:
        candidate = path_parts[0]
        return candidate if _VIDEO_ID_RE.match(candidate) else None

    qs = parse_qs(parsed.query)
    if "v" in qs and qs["v"]:
        candidate = qs["v"][0]
        return candidate if _VIDEO_ID_RE.match(candidate) else None

    if len(path_parts) >= 2 and path_parts[0] in {"shorts", "embed", "live", "v"}:
        candidate = path_parts[1]
        return candidate if _VIDEO_ID_RE.match(candidate) else None

    return None


def _fetch_youtube_transcript_text(video_id, settings=None):
    """Return (transcript_text, language_code) using youtube-transcript-api if available."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        from youtube_transcript_api.proxies import WebshareProxyConfig
    except ImportError:
        return None, None

    try:
        proxy = None
        if settings and settings.yt_proxy_user:
            proxy = WebshareProxyConfig(
                proxy_username=settings.yt_proxy_user,
                proxy_password=settings.yt_proxy_pass,
            )
        api = YouTubeTranscriptApi(proxy_config=proxy)
        fetched = None
        try:
            fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB", "hi"])
        except Exception:
            transcript_list = api.list(video_id)
            for tr in transcript_list:
                fetched = tr.fetch()
                break

        if not fetched:
            return None, None

        lines: list[str] = []
        for item in fetched:
            txt = getattr(item, "text", None) or (item.get("text") if isinstance(item, dict) else "")
            start = getattr(item, "start", None)
            if start is None and isinstance(item, dict):
                start = item.get("start", 0)
            cleaned = re.sub(r"\s+", " ", str(txt or "")).strip()
            if not cleaned:
                continue
            mins = int(float(start or 0) // 60)
            secs = int(float(start or 0) % 60)
            lines.append(f"[{mins:02d}:{secs:02d}] {cleaned}")

        if not lines:
            return None, None
        lang = getattr(fetched, "language_code", None) or getattr(fetched, "language", None)
        return "\n".join(lines), (str(lang) if lang else None)
    except Exception as exc:
        logging.getLogger("aceos.youtube").warning(
            "YouTube transcript fetch failed (%s)", type(exc).__name__
        )
        return None, None


def _extract_youtube_url(
    raw_url: str,
    video_id: str,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> ExtractionResult:
    """Extract YouTube video metadata (oEmbed) + transcript captions safely."""
    oembed_url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
    validate_external_url(oembed_url)

    owns_client = http_client is None
    client = http_client or httpx.Client(
        follow_redirects=True,
        timeout=settings.url_timeout_seconds,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )

    title: str | None = None
    author: str | None = None
    try:
        try:
            resp = client.get(oembed_url)
            if resp.status_code == 200:
                data = resp.json()
                title = (data.get("title") or "").strip() or None
                author = (data.get("author_name") or "").strip() or None
        except Exception:
            pass

        transcript_text, lang_code = _fetch_youtube_transcript_text(video_id, settings)

        if not transcript_text:
            raise ExtractionError(
                "YouTube video transcript/captions are unavailable for this video, so its spoken content could not be accessed. "
                "Instead, copy the transcript (video description > Show transcript) and use 'Paste a transcript', "
                "or upload the .srt/.vtt caption file.",
                status_code=422,
            )

        topic_heading = title or f"YouTube Video ({video_id})"
        full_text = f"Topic: {topic_heading}\n\nTranscript:\n{transcript_text}"
        note = f"YouTube transcript extracted ({lang_code or 'captions'})."
        status = "completed"

        return ExtractionResult(
            segments=[
                ExtractedSegment(
                    text=full_text,
                    page_number=1,
                    unit_label="YouTube video",
                )
            ],
            page_count=1,
            meta_label="YouTube video",
            title=(title or f"YouTube Video ({video_id})")[:255],
            extraction_status=status,
            extraction_note=note,
        )
    finally:
        if owns_client:
            client.close()


def _check_robots_txt(target_url: str, client: httpx.Client) -> None:
    """Respect robots.txt Disallow rules for User-agent: * when robots.txt is reachable."""
    from urllib.robotparser import RobotFileParser

    parsed = urlparse(target_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        resp = client.get(robots_url, timeout=2.0)
        if resp.status_code != 200 or not resp.text:
            return
        rp = RobotFileParser()
        rp.parse(resp.text.splitlines())
        if not rp.can_fetch("*", target_url):
            raise ExtractionError(
                "This webpage blocks automated access via robots.txt.",
                status_code=422,
            )
    except ExtractionError:
        raise
    except Exception:
        # Non-fatal if robots.txt is unreachable or absent
        return


def extract_url(
    raw_url: str,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> ExtractionResult:
    """Fetch an external webpage or YouTube video safely and extract readable text."""
    current_url = validate_external_url(raw_url)
    yt_video_id = _extract_youtube_video_id(current_url)
    if yt_video_id:
        return _extract_youtube_url(current_url, yt_video_id, settings, http_client=http_client)

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    owns_client = http_client is None
    client = http_client or httpx.Client(
        follow_redirects=False,
        timeout=settings.url_timeout_seconds,
        headers=headers,
    )

    try:
        _check_robots_txt(current_url, client)
        response_text: str | None = None
        content_type = ""
        final_url = current_url

        for _ in range(settings.max_url_redirects + 1):
            validate_external_url(final_url)
            try:
                with client.stream("GET", final_url) as resp:
                    if resp.status_code in {301, 302, 303, 307, 308}:
                        location = resp.headers.get("location")
                        if not location:
                            raise ExtractionError("Website returned an empty redirect.")
                        final_url = urljoin(final_url, location)
                        continue

                    if resp.status_code >= 400:
                        raise ExtractionError(
                            f"Website returned HTTP {resp.status_code}.",
                            status_code=422,
                        )

                    content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                    if content_type and content_type not in {
                        "text/html",
                        "application/xhtml+xml",
                        "text/plain",
                    }:
                        raise ExtractionError(
                            f"Unsupported website content type '{content_type}'.",
                            status_code=422,
                        )

                    chunks: list[bytes] = []
                    total_bytes = 0
                    for chunk in resp.iter_bytes():
                        total_bytes += len(chunk)
                        if total_bytes > settings.max_url_response_bytes:
                            raise ExtractionError(
                                "Webpage exceeds maximum allowed response size.",
                                status_code=413,
                            )
                        chunks.append(chunk)

                    raw_bytes = b"".join(chunks)
                    encoding = resp.encoding or "utf-8"
                    response_text = raw_bytes.decode(encoding, errors="replace")
                    break
            except ExtractionError:
                raise
            except httpx.TimeoutException as exc:
                raise ExtractionError("Website request timed out.") from exc
            except httpx.HTTPError as exc:
                raise ExtractionError("Failed to fetch website content.") from exc
        else:
            raise ExtractionError("Too many redirects while fetching website.")

        if not response_text or not response_text.strip():
            raise ExtractionError("Website returned empty content.")

        if content_type == "text/plain":
            page_title = urlparse(final_url).netloc
            extracted_text = response_text.strip()
        else:
            page_title, extracted_text = _extract_readable_html(response_text)

        if not extracted_text or not extracted_text.strip():
            raise ExtractionError("No readable article text could be extracted from the webpage.")

        parsed_final = urlparse(final_url)
        display_title = page_title or f"{parsed_final.netloc}{parsed_final.path}".rstrip("/")

        return ExtractionResult(
            segments=[
                ExtractedSegment(
                    text=extracted_text.strip(),
                    page_number=1,
                    unit_label="Web page",
                )
            ],
            page_count=1,
            meta_label="Website link",
            title=display_title[:255],
            extraction_status="completed",
            extraction_note=f"Fetched from {parsed_final.netloc}",
        )
    finally:
        if owns_client:
            client.close()
