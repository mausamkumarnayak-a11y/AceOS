"""SSRF-protected website URL fetcher and readable content extractor."""

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from ...config import Settings
from .base import ExtractedSegment, ExtractionError, ExtractionResult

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

    for tag_name in ("script", "style", "noscript", "svg", "nav", "footer", "aside"):
        for tag in soup.find_all(tag_name):
            tag.decompose()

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


def extract_url(
    raw_url: str,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> ExtractionResult:
    """Fetch an external webpage safely (with redirect revalidation) and extract readable text."""
    current_url = validate_external_url(raw_url)
    headers = {"User-Agent": "AceOS-Bot/1.0 (+https://aceos.local)"}

    owns_client = http_client is None
    client = http_client or httpx.Client(
        follow_redirects=False,
        timeout=settings.url_timeout_seconds,
        headers=headers,
    )

    try:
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
