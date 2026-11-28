"""Embed bounded public thumbnails from provider-owned image hosts in offline reports."""
import asyncio
from urllib.parse import urlsplit

import httpx

from .models import now, safe_url


IMAGE_HOSTS = {"peertube": {"framatube.org"}, "twitch": {"jtvnw.net"}, "tumblr": {"media.tumblr.com"},
               "vimeo": {"vimeocdn.com"}, "steam-community": {"steamstatic.com"}, "soundcloud": {"sndcdn.com"},
               "github": {"avatars.githubusercontent.com"},
               "bluesky": {"cdn.bsky.app"}, "x": {"pbs.twimg.com"},
               "telegram": {"telesco.pe"}, "pinterest": {"i.pinimg.com"}, "reddit": {"styles.redditmedia.com", "b.thumbs.redditmedia.com"},
               "threads": {"cdninstagram.com", "fbcdn.net"}, "instagram": {"cdninstagram.com", "fbcdn.net"},
               "snapchat": {"sc-cdn.net"}, "facebook": {"fbcdn.net"},
               "youtube": {"yt3.ggpht.com", "yt3.googleusercontent.com"}}


async def collect_images(profiles, client, *, cutoff=None, concurrency=3):
    if cutoff is not None and asyncio.get_running_loop().time() >= cutoff:
        return {}
    slots = asyncio.Semaphore(concurrency)
    urls = set()
    for row in profiles:
        url = safe_url(row.get("image_url"))
        hosts = IMAGE_HOSTS.get(row["provider"], set())
        host = urlsplit(url).netloc.lower()
        if url and any(host == domain or host.endswith("." + domain) for domain in hosts):
            urls.add(url)
    async def fetch(url):
        try:
            async with asyncio.timeout_at(cutoff), slots, asyncio.timeout(3):
                async with client.stream("GET", url, headers={"Accept":"image/png,image/jpeg"},
                                         follow_redirects=False) as response:
                    mime = response.headers.get("content-type", "").partition(";")[0].lower()
                    if response.status_code != 200 or mime not in {"image/png", "image/jpeg"}:
                        return None
                    data = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=16384):
                        data.extend(chunk)
                        if len(data) > 192 * 1024:
                            return None
                    magic = b"\x89PNG\r\n\x1a\n" if mime == "image/png" else b"\xff\xd8\xff"
                    if data.startswith(magic):
                        return url, (mime, bytes(data), now())
        except (httpx.HTTPError, TimeoutError):
            return None
    results = await asyncio.gather(*(fetch(url) for url in sorted(urls)[:4]))
    return dict(item for item in results if item)
