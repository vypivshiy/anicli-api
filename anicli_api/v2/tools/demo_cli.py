from __future__ import annotations

import argparse
import asyncio
import os
import sys
from typing import Optional, Sequence

from anicli_api.v2.client import Client, SyncClient
from anicli_api.v2.models import Videos


def build_parser() -> argparse.ArgumentParser:
    """Build command-line argument parser for the v2 demonstration CLI."""
    parser = argparse.ArgumentParser(
        prog="demo_cli",
        description="anicli-api v2 verification demo CLI for AnimeVost and AnimeGo extractors.",
    )
    parser.add_argument(
        "--source",
        default="all",
        choices=["all", "animevost", "animego"],
        help="Source extractor to run (default: all)",
    )
    parser.add_argument(
        "--mode",
        default="both",
        choices=["sync", "async", "both"],
        help="Execution mode (default: both)",
    )
    parser.add_argument(
        "--query",
        default="Lain",
        help="Anime search query (default: 'Lain')",
    )
    parser.add_argument(
        "--shikimori-id",
        type=int,
        default=356,
        help="Shikimori ID for title resolution (default: 356 [Fate/stay night])",
    )
    parser.add_argument(
        "--proxy",
        default=os.environ.get("ANICLI_PROXY"),
        help="Optional SOCKS5/HTTP proxy URL (e.g. 'socks5://10.1.1.16:1080')",
    )
    return parser


def format_videos(videos: Videos, indent: str = "   ") -> str:
    """Format extracted Videos collection into a readable text block."""
    lines = [
        f"{indent}Player: {videos.player or 'default'}",
        f"{indent}Headers: {videos.headers}",
        f"{indent}Total Streams: {len(videos)}",
    ]
    if videos.best:
        lines.append(f"{indent}Best Stream: [{videos.best.quality}p] ({videos.best.format}) {videos.best.url}")
    if videos.worst:
        lines.append(f"{indent}Worst Stream: [{videos.worst.quality}p] ({videos.worst.format}) {videos.worst.url}")
    lines.append(f"{indent}Streams:")
    for idx, s in enumerate(videos, 1):
        lines.append(f"{indent}  {idx}. [{s.quality}p] [{s.format.upper()}] URL: {s.url}")
        if s.headers:
            lines.append(f"{indent}     Stream Headers: {s.headers}")
        if s.extra:
            lines.append(f"{indent}     Extra: {s.extra}")
    if videos.extra:
        lines.append(f"{indent}Videos Extra: {videos.extra}")
    return "\n".join(lines)


def print_videos(videos: Videos, indent: str = "   ") -> None:
    """Print formatted videos information to stdout."""
    print(format_videos(videos, indent=indent))


# Backward compatibility aliases
format_media = format_videos
print_media = print_videos


def run_animevost_sync(query: str, proxy: Optional[str] = None) -> None:
    """Execute synchronous AnimeVost extraction pipeline."""
    print("\n" + "=" * 60)
    print("== [AnimeVost] Sync Pipeline Demo ==")
    if proxy:
        print(f"  Proxy: {proxy}")
    print("=" * 60)
    with SyncClient() as client:
        provider = client.provider("animevost", proxy=proxy)
        print(f"1. Searching for: {query!r}")
        results = provider.search(query)
        print(f"   Found {len(results)} search result(s).")
        if not results:
            print("   [!] No search results found.")
            return

        target = results[0]
        print(f"   First result: '{target.title}' (ID: {target.id})")

        print("2. Retrieving Anime details...")
        anime = provider.get_anime(target)
        print(f"   Title: {anime.title}")
        print(f"   URL: {anime.url}")
        if anime.genres:
            print(f"   Genres: {', '.join(anime.genres)}")

        print("3. Retrieving Episodes...")
        episodes = provider.get_episodes(anime)
        print(f"   Found {len(episodes)} episode(s).")
        if not episodes:
            print("   [!] No episodes found.")
            return

        ep = episodes[0]
        print(f"   First episode: '{ep.title}' (ordinal: {ep.ordinal})")

        print("4. Retrieving Sources...")
        sources = provider.get_sources(ep)
        print(f"   Found {len(sources)} source(s).")
        if not sources:
            print("   [!] No sources found.")
            return

        src = sources[0]
        print(f"   First source: '{src.title}' ({src.url})")

        print("5. Resolving Playable Media...")
        videos = provider.extract_video(src)
        print_videos(videos)


async def run_animevost_async(query: str, proxy: Optional[str] = None) -> None:
    """Execute asynchronous AnimeVost extraction pipeline."""
    print("\n" + "=" * 60)
    print("== [AnimeVost] Async Pipeline Demo ==")
    if proxy:
        print(f"  Proxy: {proxy}")
    print("=" * 60)
    async with Client() as client:
        provider = client.provider("animevost", proxy=proxy)
        print(f"1. Searching for: {query!r}")
        results = await provider.search(query)
        print(f"   Found {len(results)} search result(s).")
        if not results:
            print("   [!] No search results found.")
            return

        target = results[0]
        print(f"   First result: '{target.title}' (ID: {target.id})")

        print("2. Retrieving Anime details...")
        anime = await provider.get_anime(target)
        print(f"   Title: {anime.title}")
        print(f"   URL: {anime.url}")
        if anime.genres:
            print(f"   Genres: {', '.join(anime.genres)}")

        print("3. Retrieving Episodes...")
        episodes = await provider.get_episodes(anime)
        print(f"   Found {len(episodes)} episode(s).")
        if not episodes:
            print("   [!] No episodes found.")
            return

        ep = episodes[0]
        print(f"   First episode: '{ep.title}' (ordinal: {ep.ordinal})")

        print("4. Retrieving Sources...")
        sources = await provider.get_sources(ep)
        print(f"   Found {len(sources)} source(s).")
        if not sources:
            print("   [!] No sources found.")
            return

        src = sources[0]
        print(f"   First source: '{src.title}' ({src.url})")

        print("5. Resolving Playable Media...")
        videos = await provider.extract_video(src)
        print_videos(videos)


def run_animego_sync(query: str, shikimori_id: int, proxy: Optional[str] = None) -> None:
    """Execute synchronous AnimeGo extraction pipeline and Shikimori resolution."""
    print("\n" + "=" * 60)
    print("== [AnimeGo] Sync Pipeline Demo ==")
    if proxy:
        print(f"  Proxy: {proxy}")
    print("=" * 60)
    with SyncClient() as client:
        provider = client.provider("animego", proxy=proxy)
        print(f"1. Searching for: {query!r}")
        results = provider.search(query)
        print(f"   Found {len(results)} search result(s).")
        if not results:
            print("   [!] No search results found.")
        else:
            target = results[0]
            print(f"   First result: '{target.title}' (ID: {target.id})")

            print("2. Retrieving Anime details...")
            anime = provider.get_anime(target)
            print(f"   Title: {anime.title}")
            print(f"   URL: {anime.url}")

            print("3. Retrieving Episodes...")
            episodes = provider.get_episodes(anime)
            print(f"   Found {len(episodes)} episode(s).")
            if not episodes:
                print("   [!] No episodes found.")
            else:
                ep = episodes[0]
                print(f"   First episode: '{ep.title}' (ordinal: {ep.ordinal})")

                print("4. Retrieving Sources...")
                sources = provider.get_sources(ep)
                print(f"   Found {len(sources)} source(s).")
                if not sources:
                    print("   [!] No sources found.")
                else:
                    src = sources[0]
                    print(f"   First source: '{src.title}' ({src.url})")

                    print("5. Resolving Playable Media...")
                    videos = provider.extract_video(src)
                    print_videos(videos)

        print("\n6. Resolving by Shikimori ID...")
        print(f"   Querying Shikimori ID: {shikimori_id}...")
        try:
            shiki_anime = provider.get_by_shikimori_id(shikimori_id)
            print(f"   Resolved Anime: '{shiki_anime.title}'")
            print(f"   URL: {shiki_anime.url}")
            if "shikimori_id" in shiki_anime.extra:
                print(f"   Shikimori ID in extra: {shiki_anime.extra['shikimori_id']}")
        except Exception as e:
            print(f"   [!] Shikimori resolution failed: {e}")


async def run_animego_async(query: str, shikimori_id: int, proxy: Optional[str] = None) -> None:
    """Execute asynchronous AnimeGo extraction pipeline and Shikimori resolution."""
    print("\n" + "=" * 60)
    print("== [AnimeGo] Async Pipeline Demo ==")
    if proxy:
        print(f"  Proxy: {proxy}")
    print("=" * 60)
    async with Client() as client:
        provider = client.provider("animego", proxy=proxy)
        print(f"1. Searching for: {query!r}")
        results = await provider.search(query)
        print(f"   Found {len(results)} search result(s).")
        if not results:
            print("   [!] No search results found.")
        else:
            target = results[0]
            print(f"   First result: '{target.title}' (ID: {target.id})")

            print("2. Retrieving Anime details...")
            anime = await provider.get_anime(target)
            print(f"   Title: {anime.title}")
            print(f"   URL: {anime.url}")

            print("3. Retrieving Episodes...")
            episodes = await provider.get_episodes(anime)
            print(f"   Found {len(episodes)} episode(s).")
            if not episodes:
                print("   [!] No episodes found.")
            else:
                ep = episodes[0]
                print(f"   First episode: '{ep.title}' (ordinal: {ep.ordinal})")

                print("4. Retrieving Sources...")
                sources = await provider.get_sources(ep)
                print(f"   Found {len(sources)} source(s).")
                if not sources:
                    print("   [!] No sources found.")
                else:
                    src = sources[0]
                    print(f"   First source: '{src.title}' ({src.url})")

                    print("5. Resolving Playable Media...")
                    videos = await provider.extract_video(src)
                    print_videos(videos)

        print("\n6. Resolving by Shikimori ID...")
        print(f"   Querying Shikimori ID: {shikimori_id}...")
        try:
            shiki_anime = await provider.get_by_shikimori_id(shikimori_id)
            print(f"   Resolved Anime: '{shiki_anime.title}'")
            print(f"   URL: {shiki_anime.url}")
            if "shikimori_id" in shiki_anime.extra:
                print(f"   Shikimori ID in extra: {shiki_anime.extra['shikimori_id']}")
        except Exception as e:
            print(f"   [!] Shikimori resolution failed: {e}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entry point for the demo CLI tool."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            pass

    parser = build_parser()
    args = parser.parse_args(argv)

    if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    sources_to_run = ["animevost", "animego"] if args.source == "all" else [args.source]
    modes_to_run = ["sync", "async"] if args.mode == "both" else [args.mode]

    try:
        if "sync" in modes_to_run:
            for src_name in sources_to_run:
                if src_name == "animevost":
                    vost_proxy = args.proxy if args.source == "animevost" else None
                    run_animevost_sync(args.query, proxy=vost_proxy)
                elif src_name == "animego":
                    run_animego_sync(args.query, args.shikimori_id, proxy=args.proxy)

        if "async" in modes_to_run:

            async def _run_all_async() -> None:
                for src_name in sources_to_run:
                    if src_name == "animevost":
                        vost_proxy = args.proxy if args.source == "animevost" else None
                        await run_animevost_async(args.query, proxy=vost_proxy)
                    elif src_name == "animego":
                        await run_animego_async(args.query, args.shikimori_id, proxy=args.proxy)

            asyncio.run(_run_all_async())

        print("\n[+] Verification demonstration completed.")
        return 0
    except Exception as exc:
        print(f"\n[!] Error during verification demonstration: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
