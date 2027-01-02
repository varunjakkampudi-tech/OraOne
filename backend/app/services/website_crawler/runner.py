"""Crawl orchestration: seed, workers, processing and finalisation."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse, urldefrag

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.crawl_frontier import CrawlFrontier, FrontierStatus
from app.database.models.crawl_job import CrawlJob, CrawlJobStatus
from app.database.models.document_chunk import DocumentChunk
from app.database.models.website import CrawlMode, Website, WebsiteStatus
from app.database.models.webhook import WebhookEventType
from app.database.models.website_page import PageStatus, WebsitePage
from app.services import crawler_queue, webhook_outbox
from app.services.document_processing import (
    ExtractedPage,
    _embed_chunks,
    chunk_pages,
    compute_checksum,
)
from app.database.rls import service_session
from app.services.website_content import classify_url, html_to_markdown
from app.services.website_crawler.discovery import (
    _auth_headers,
    load_robots,
    _looks_like_page,
    _path_allowed,
    _same_site,
    discover_sitemap_urls,
)
from app.services.website_crawler.engine import (
    _Engine,
    _add_log,
    _bump,
    _flush_counts,
    _log,
    _maker,
    _next_crawl_at,
)
from app.services.website_crawler.safety import (
    CLAIM_BATCH,
    FETCH_TIMEOUT,
    HARD_PAGE_CAP,
    HEARTBEAT_EVERY,
    MAX_ROBOTS_CRAWL_DELAY,
    MAX_WORKERS,
    STALE_LEASE_SECONDS,
    USER_AGENT,
    URLValidationError,
    _fetch,
    is_safe_render_request,
    validate_url,
)

log = logging.getLogger("app.crawler")


async def run_crawl(job_id) -> None:
    """Public entry point — seed + run a distributed crawl for ``job_id``."""
    Maker = _maker()
    async with service_session(Maker, reason="crawl_run") as session:
        await _seed_and_run(session, job_id)


async def _seed_and_run(session: AsyncSession, job_id) -> None:
    import httpx

    job = await session.get(CrawlJob, job_id)
    if job is None:
        return
    website = await session.get(Website, job.website_id)
    if website is None or website.deleted_at is not None:
        job.status = CrawlJobStatus.failed
        job.error = "Website not found."
        job.finished_at = datetime.now(timezone.utc)
        await session.commit()
        return

    base = website.base_url
    mode = website.crawl_mode
    include = list(website.include_paths or [])
    exclude = list(website.exclude_paths or [])
    allowed = list(website.allowed_domains or [])
    max_pages = min(website.max_pages or HARD_PAGE_CAP, HARD_PAGE_CAP)
    max_depth = website.max_depth if mode in (CrawlMode.entire, CrawlMode.folder) else 0
    base_path = urlparse(base).path or "/"
    max_workers = website.max_concurrency or MAX_WORKERS
    max_workers = max(1, min(max_workers, MAX_WORKERS))

    headers, basic = _auth_headers(website.auth_config or {})
    # robots.txt goes through the pinned SSRF-safe fetch, without site
    # credentials (they are only for the configured origin's pages).
    robots = None
    if website.respect_robots:
        async with httpx.AsyncClient(timeout=FETCH_TIMEOUT) as robots_client:
            robots = await load_robots(robots_client, base)
    robots_delay = 0.0
    if robots is not None:
        try:
            cd = robots.crawl_delay(USER_AGENT)
            requested = float(cd) if cd else 0.0
            robots_delay = min(requested, MAX_ROBOTS_CRAWL_DELAY)
            if requested > MAX_ROBOTS_CRAWL_DELAY:
                await _add_log(
                    session,
                    job,
                    None,
                    "robots",
                    "info",
                    f"robots.txt requested Crawl-delay {requested:g}s — capped to "
                    f"{MAX_ROBOTS_CRAWL_DELAY:g}s to keep the crawl responsive.",
                )
        except Exception:  # noqa: BLE001
            robots_delay = 0.0
    politeness = max(0.0, (website.crawl_delay_ms or 0) / 1000.0)

    # ── resume detection: a paused job keeps its frontier, so just continue ──
    already = await session.scalar(
        select(func.count())
        .select_from(CrawlFrontier)
        .where(CrawlFrontier.job_id == job_id)
    )
    resuming = bool(already)

    job.status = CrawlJobStatus.crawling
    job.started_at = job.started_at or datetime.now(timezone.utc)
    job.worker_count = max_workers
    job.heartbeat_at = datetime.now(timezone.utc)
    website.status = WebsiteStatus.crawling
    website.error = None
    await session.commit()

    try:
        if resuming:
            # return any rows leased by the previous (now-stopped) run.
            await crawler_queue.requeue_stale(
                session, job_id=job_id, older_than_seconds=0
            )
            await session.commit()
        else:
            async with httpx.AsyncClient(
                timeout=FETCH_TIMEOUT, headers=headers, auth=basic, max_redirects=5
            ) as client:
                seeds: list[tuple[str, int]] = []
                # Sitemaps declared in robots.txt (what Googlebot reads) take
                # priority over guessing /sitemap.xml — many big sites split
                # their URLs across several declared sitemaps.
                robots_sitemaps: list[str] = []
                if robots is not None:
                    try:
                        robots_sitemaps = [s for s in (robots.site_maps() or []) if s]
                    except Exception:  # noqa: BLE001
                        robots_sitemaps = []
                if mode == CrawlMode.sitemap:
                    urls = await discover_sitemap_urls(
                        client,
                        base,
                        max_pages,
                        extra_roots=robots_sitemaps,
                        allowed_domains=allowed,
                    )
                    seeds = [(u, 0) for u in (urls or [base])]
                elif mode == CrawlMode.single:
                    seeds = [(base, 0)]
                else:
                    sm = await discover_sitemap_urls(
                        client,
                        base,
                        max_pages,
                        extra_roots=robots_sitemaps,
                        allowed_domains=allowed,
                    )
                    seeds = [(base, 0)] + [(u, 1) for u in sm]
                await crawler_queue.enqueue(
                    session,
                    job_id=job_id,
                    website_id=website.id,
                    organization_id=website.organization_id,
                    items=seeds,
                )
                await session.commit()

        engine = _Engine(
            website=website,
            job_id=job_id,
            mode=mode,
            base=base,
            base_path=base_path,
            include=include,
            exclude=exclude,
            allowed=allowed,
            max_pages=max_pages,
            max_depth=max_depth,
            robots=robots,
            robots_delay=robots_delay,
            politeness=politeness,
            render_js=bool(website.render_js),
            max_workers=max_workers,
        )

        controller = asyncio.create_task(_controller(engine, headers, basic))
        workers = [
            asyncio.create_task(_worker(i, engine, headers, basic))
            for i in range(max_workers)
        ]
        await asyncio.gather(*workers)
        engine.stop.set()
        await controller

        await _finalize(session, job_id, engine)
    except Exception as e:  # noqa: BLE001
        log.exception("crawl_failed site=%s err=%s", job.website_id, e)
        await session.rollback()
        fresh_job = await session.get(CrawlJob, job_id)
        fresh_site = await session.get(Website, job.website_id)
        if fresh_job is not None:
            fresh_job.status = CrawlJobStatus.failed
            fresh_job.error = f"{type(e).__name__}: {e}"[:1000]
            fresh_job.finished_at = datetime.now(timezone.utc)
        if fresh_site is not None:
            fresh_site.status = WebsiteStatus.failed
            fresh_site.error = f"{type(e).__name__}: {e}"[:1000]
        await session.commit()


async def _controller(engine: "_Engine", headers, basic) -> None:
    """Adaptive concurrency + control signals + live telemetry.

    Every tick it: (1) reads the live job/website status so a pause or cancel
    from the API propagates to the workers, (2) reclaims URLs leased by a dead
    worker, (3) nudges ``target`` concurrency up/down from the rolling error
    rate + latency, and (4) writes progress (frontier size, concurrency) back
    to the ``crawl_jobs`` row for the UI.
    """
    Maker = _maker()
    async with service_session(Maker, reason="crawl_worker") as session:
        while not engine.stop.is_set():
            try:
                await asyncio.sleep(HEARTBEAT_EVERY)
                # (1) control signals — fresh scalar reads see other sessions' commits
                jstatus = await session.scalar(
                    select(CrawlJob.status).where(CrawlJob.id == engine.job_id)
                )
                wstatus = await session.scalar(
                    select(Website.status).where(Website.id == engine.website_id)
                )
                if jstatus == CrawlJobStatus.cancelled:
                    engine.control = CrawlJobStatus.cancelled
                elif (
                    jstatus == CrawlJobStatus.paused or wstatus == WebsiteStatus.paused
                ):
                    engine.control = CrawlJobStatus.paused
                # (2) recover stale leases
                await crawler_queue.requeue_stale(
                    session,
                    job_id=engine.job_id,
                    older_than_seconds=STALE_LEASE_SECONDS,
                )
                # flush buffered page counters so the UI sees live progress
                await _flush_counts(engine)
                # (3) adapt concurrency
                recent = list(engine.recent)
                if recent:
                    err_rate = sum(1 for ok, _ in recent if not ok) / len(recent)
                    avg_lat = sum(lat for _, lat in recent) / len(recent)
                else:
                    err_rate, avg_lat = 0.0, 0.0
                st = await crawler_queue.stats(session, engine.job_id)
                pending = st["pending"] + st["claimed"]
                if err_rate > 0.30 or avg_lat > 8.0:
                    engine.target = max(1, engine.target - 1)
                elif err_rate < 0.10 and avg_lat < 3.0 and pending > engine.target:
                    engine.target = min(engine.max_workers, engine.target + 1)
                # (4) telemetry
                await session.execute(
                    update(CrawlJob)
                    .where(CrawlJob.id == engine.job_id)
                    .values(
                        concurrency=engine.target,
                        frontier_size=pending,
                        pages_total=min(st["total"], engine.max_pages),
                        heartbeat_at=datetime.now(timezone.utc),
                    )
                )
                await session.commit()
            except Exception as e:  # noqa: BLE001 — never let telemetry kill a crawl
                log.warning("controller_tick_error job=%s err=%s", engine.job_id, e)
                await session.rollback()


async def _worker(index: int, engine: "_Engine", headers, basic) -> None:
    """One crawl worker: claims URLs from the frontier and processes them."""
    import httpx

    Maker = _maker()
    worker_id = f"w{index}-{os.getpid()}"
    async with service_session(Maker, reason="crawl_fetch_worker") as session:
        async with httpx.AsyncClient(
            timeout=FETCH_TIMEOUT, headers=headers, auth=basic, max_redirects=5
        ) as client:
            while not engine.stop.is_set():
                if engine.control in (CrawlJobStatus.paused, CrawlJobStatus.cancelled):
                    break
                # adaptive parking: only the first ``target`` workers fetch.
                if index >= engine.target:
                    await asyncio.sleep(0.2)
                    continue
                # respect the page cap (count in-flight to avoid overshoot).
                if engine.processed + engine.inflight >= engine.max_pages:
                    if engine.inflight == 0:
                        engine.stop.set()
                    await asyncio.sleep(0.1)
                    continue

                claimed = await crawler_queue.claim_batch(
                    session,
                    job_id=engine.job_id,
                    worker_id=worker_id,
                    limit=CLAIM_BATCH,
                )
                await session.commit()
                if not claimed:
                    pending = await crawler_queue.pending_count(session, engine.job_id)
                    if pending == 0 and engine.inflight == 0:
                        engine.stop.set()
                        break
                    await asyncio.sleep(0.25)
                    continue

                for fid, url, depth in claimed:
                    if engine.control in (
                        CrawlJobStatus.paused,
                        CrawlJobStatus.cancelled,
                    ):
                        # hand the URL back so a resume can pick it up.
                        await crawler_queue.mark(
                            session, frontier_id=fid, status=FrontierStatus.pending
                        )
                        continue
                    try:
                        await _process_one(engine, session, client, fid, url, depth)
                    except Exception as e:  # noqa: BLE001 — one bad URL must not kill the worker
                        await session.rollback()
                        await crawler_queue.mark(
                            session,
                            frontier_id=fid,
                            status=FrontierStatus.error,
                            error=str(e),
                        )
                        _bump(engine, failed=1)
                        await _log(
                            session,
                            job_id=engine.job_id,
                            website_id=engine.website_id,
                            url=url,
                            status="error",
                            level="error",
                            message=str(e)[:500],
                        )
                await session.commit()
                await _flush_counts(engine)


async def _politeness(engine: "_Engine", url: str) -> None:
    """Per-host rate limiting: honour the larger of user delay / robots Crawl-delay."""
    delay = max(engine.politeness, engine.robots_delay)
    if delay <= 0:
        return
    host = urlparse(url).hostname or ""
    now = time.monotonic()
    last = engine.host_last.get(host, 0.0)
    wait = last + delay - now
    if wait > 0:
        await asyncio.sleep(wait)
        now = time.monotonic()
    engine.host_last[host] = now


async def _fetch_page(engine: "_Engine", client, url: str) -> tuple[int, str, str]:
    """Fetch a page, optionally rendering JavaScript first (graceful fallback)."""
    if engine.render_js:
        html = await _render_html(engine, url)
        if html is not None:
            return 200, "text/html", html
    return await _fetch(client, url)


async def _render_html(engine: "_Engine", url: str) -> Optional[str]:
    """Render a page with a headless browser if Playwright is installed.

    Returns ``None`` (so the caller falls back to static fetch) when no renderer
    is available or rendering fails — JS rendering is a best-effort enhancement,
    never a hard dependency.
    """
    try:
        from playwright.async_api import async_playwright
    except Exception:  # noqa: BLE001
        if not engine.render_warned:
            log.warning(
                "js_render_unavailable site=%s — install Playwright to enable JS "
                "rendering; falling back to static HTML.",
                engine.website_id,
            )
            engine.render_warned = True
        return None
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page(user_agent=USER_AGENT)

                async def guard_request(route, request) -> None:
                    # Playwright follows redirects independently of httpx. Keep
                    # every navigation/resource request behind the same SSRF
                    # policy, including redirect targets and DNS-rebinding hops.
                    if is_safe_render_request(request.url):
                        await route.continue_()
                        return
                    await route.abort("blockedbyclient")

                await page.route("**/*", guard_request)
                await page.goto(
                    url, wait_until="networkidle", timeout=int(FETCH_TIMEOUT * 1000)
                )
                return await page.content()
            finally:
                await browser.close()
    except Exception as e:  # noqa: BLE001
        log.warning("js_render_failed url=%s err=%s", url, e)
        return None


async def _process_one(
    engine: "_Engine", session, client, fid, url: str, depth: int
) -> None:
    """Validate scope → fetch → extract → persist → enqueue links for one URL."""
    url, _ = urldefrag(url)
    base, mode = engine.base, engine.mode

    # ── scope / safety filters ──
    if not _looks_like_page(url) or not _same_site(url, base, engine.allowed):
        await crawler_queue.mark(
            session, frontier_id=fid, status=FrontierStatus.skipped
        )
        return
    if mode == CrawlMode.folder and not (urlparse(url).path or "/").startswith(
        engine.base_path
    ):
        await crawler_queue.mark(
            session, frontier_id=fid, status=FrontierStatus.skipped
        )
        return
    if not _path_allowed(url, engine.include, engine.exclude):
        await crawler_queue.mark(
            session, frontier_id=fid, status=FrontierStatus.skipped
        )
        await _log(
            session,
            job_id=engine.job_id,
            website_id=engine.website_id,
            url=url,
            status="excluded",
            level="info",
            message="Skipped by include/exclude rules.",
        )
        return
    if engine.robots is not None and not engine.robots.can_fetch(USER_AGENT, url):
        await crawler_queue.mark(
            session, frontier_id=fid, status=FrontierStatus.skipped
        )
        await _log(
            session,
            job_id=engine.job_id,
            website_id=engine.website_id,
            url=url,
            status="robots",
            level="info",
            message="Disallowed by robots.txt.",
        )
        return
    try:
        validate_url(url)
    except URLValidationError as e:
        await crawler_queue.mark(
            session, frontier_id=fid, status=FrontierStatus.skipped
        )
        await _log(
            session,
            job_id=engine.job_id,
            website_id=engine.website_id,
            url=url,
            status="unsafe",
            level="warn",
            message=str(e),
        )
        return

    # ── fetch (with politeness) ──
    await _politeness(engine, url)
    engine.inflight += 1
    t0 = time.monotonic()
    payload: tuple[int, str, str] | Exception
    try:
        payload = await _fetch_page(engine, client, url)
        fetch_ok = True
    except Exception as e:  # noqa: BLE001
        payload, fetch_ok = e, False
    finally:
        engine.inflight -= 1
    latency = time.monotonic() - t0

    if not fetch_ok:
        engine.recent.append((False, latency))
        await crawler_queue.mark(
            session, frontier_id=fid, status=FrontierStatus.error, error=str(payload)
        )
        _bump(engine, failed=1)
        await _log(
            session,
            job_id=engine.job_id,
            website_id=engine.website_id,
            url=url,
            status="fetch_error",
            level="error",
            message=str(payload)[:500],
        )
        return

    assert isinstance(payload, tuple)
    status_code, ctype, text = payload
    if status_code != 200 or "html" not in ctype.lower():
        engine.recent.append((False, latency))
        await crawler_queue.mark(session, frontier_id=fid, status=FrontierStatus.error)
        _bump(engine, failed=1)
        await _log(
            session,
            job_id=engine.job_id,
            website_id=engine.website_id,
            url=url,
            status=str(status_code),
            level="warn",
            message=f"Skipped (status={status_code}, type={ctype[:60]}).",
        )
        return

    engine.recent.append((True, latency))
    engine.processed += 1
    extracted = html_to_markdown(text, url)

    # follow links (entire / folder modes) — enqueue into the durable frontier.
    if mode in (CrawlMode.entire, CrawlMode.folder) and depth < engine.max_depth:
        seen: set[str] = set()
        links: list[tuple[str, int]] = []
        for link in extracted.get("links") or []:
            link, _ = urldefrag(link)
            if link and link not in seen:
                seen.add(link)
                links.append((link, depth + 1))
        if links:
            await crawler_queue.enqueue(
                session,
                job_id=engine.job_id,
                website_id=engine.website_id,
                organization_id=engine.org_id,
                items=links,
            )

    markdown = extracted["markdown"]
    if not markdown or len(markdown) < 40:
        await crawler_queue.mark(session, frontier_id=fid, status=FrontierStatus.done)
        _bump(engine, skipped=1)
        await _log(
            session,
            job_id=engine.job_id,
            website_id=engine.website_id,
            url=url,
            status="empty",
            level="info",
            message="No meaningful content extracted.",
        )
        return

    checksum = compute_checksum(markdown.encode("utf-8"))
    n_chunks = await _persist_page(
        session, engine.website, url, depth, extracted, checksum
    )
    await crawler_queue.mark(session, frontier_id=fid, status=FrontierStatus.done)
    if n_chunks < 0:
        _bump(engine, skipped=1)
        await _log(
            session,
            job_id=engine.job_id,
            website_id=engine.website_id,
            url=url,
            status="unchanged",
            level="info",
            message="Content unchanged; embeddings reused.",
        )
    else:
        engine.chunks_total += n_chunks
        _bump(engine, completed=1, chunks=n_chunks)
        await _log(
            session,
            job_id=engine.job_id,
            website_id=engine.website_id,
            url=url,
            status="crawled",
            level="info",
            message=f"Indexed ({n_chunks} chunks).",
        )


async def _finalize(session: AsyncSession, job_id, engine: "_Engine") -> None:
    """Write the terminal job/website state once all workers have stopped."""
    # Drain any counter deltas still buffered in memory before the terminal write.
    await _flush_counts(engine)
    website = await session.get(Website, engine.website_id)
    if website is None:
        return
    # Fresh scalar read (the ORM job row in this session is stale): the
    # completed event fires only on the transition into ``completed``.
    prior_job_status = await session.scalar(
        select(CrawlJob.status).where(CrawlJob.id == job_id)
    )
    now = datetime.now(timezone.utc)

    # Job columns are mutated concurrently by the controller/workers in their own
    # sessions, so this session's cached row is stale. Build the terminal state
    # and persist it with an explicit UPDATE rather than ORM dirty-tracking
    # (which would skip columns whose stale in-memory value already matches).
    job_values: dict = {"concurrency": 0}

    if engine.control == CrawlJobStatus.cancelled:
        website.status = (
            WebsiteStatus.ready if website.pages_count else WebsiteStatus.pending
        )
        job_values["status"] = CrawlJobStatus.cancelled
        job_values["finished_at"] = now
    elif engine.control == CrawlJobStatus.paused:
        website.status = WebsiteStatus.paused
        job_values["status"] = CrawlJobStatus.paused
        job_values["heartbeat_at"] = now
    else:
        # completed — prune pages that no longer exist on the site.
        seen = set(
            (
                await session.scalars(
                    select(CrawlFrontier.url)
                    .where(CrawlFrontier.job_id == job_id)
                    .where(CrawlFrontier.status.in_(tuple(FrontierStatus.TERMINAL)))
                )
            ).all()
        )
        await _mark_deleted_pages(session, website, seen)
        website.status = WebsiteStatus.ready
        website.last_crawled_at = now
        website.next_crawl_at = _next_crawl_at(website.crawl_frequency)
        job_values["status"] = CrawlJobStatus.completed
        job_values["finished_at"] = now

    live = await session.scalar(
        select(func.count(WebsitePage.id))
        .where(WebsitePage.website_id == website.id)
        .where(WebsitePage.status != PageStatus.deleted)
    )
    website.pages_count = int(live or 0)
    job_values["frontier_size"] = await crawler_queue.pending_count(session, job_id)
    await session.execute(
        update(CrawlJob).where(CrawlJob.id == job_id).values(**job_values)
    )
    if (
        job_values["status"] == CrawlJobStatus.completed
        and prior_job_status != CrawlJobStatus.completed
    ):
        # Same transaction as the terminal job/website write above.
        # Paused, cancelled and failed crawls do not fire this event.
        webhook_outbox.enqueue(
            session,
            organization_id=website.organization_id,
            event=WebhookEventType.WEBSITE_CRAWLED,
            data={
                "website_id": str(website.id),
                "crawl_job_id": str(job_id),
                "status": CrawlJobStatus.completed,
                "pages_count": website.pages_count,
                "chunks_created": engine.chunks_total,
            },
        )
    await session.commit()
    log.info(
        "crawl_finalized site=%s status=%s pages=%d chunks=%d",
        website.id,
        job_values["status"],
        website.pages_count,
        engine.chunks_total,
    )


async def _persist_page(
    session: AsyncSession,
    website: Website,
    url: str,
    depth: int,
    extracted: dict,
    checksum: str,
) -> int:
    """Upsert a WebsitePage + its chunks. Returns chunk count, or -1 if
    the page was unchanged (skipped)."""
    existing = await session.scalar(
        select(WebsitePage)
        .where(WebsitePage.website_id == website.id)
        .where(WebsitePage.url == url)
    )

    if (
        existing is not None
        and existing.checksum == checksum
        and existing.status != PageStatus.deleted
    ):
        existing.last_crawled_at = datetime.now(timezone.utc)
        existing.status = PageStatus.crawled
        return -1

    markdown = extracted["markdown"]
    plain = extracted["text"]
    word_count = len(re.findall(r"[A-Za-z0-9']+", plain))
    title = extracted["title"] or url
    classification = classify_url(url)

    page = existing
    if page is None:
        page = WebsitePage(
            website_id=website.id,
            organization_id=website.organization_id,
            knowledge_base_id=website.knowledge_base_id,
            url=url,
            version=1,
        )
        session.add(page)
        await session.flush()
    else:
        page.version = (page.version or 1) + 1

    page.title = title[:512]
    page.description = extracted.get("description") or None
    page.content = plain
    page.markdown = markdown
    page.checksum = checksum
    page.status = PageStatus.crawled
    page.status_code = 200
    page.language = extracted.get("language")
    page.content_type = "text/html"
    page.classification = classification
    page.word_count = word_count
    page.depth = depth
    page.last_crawled_at = datetime.now(timezone.utc)
    page.page_metadata = {
        "canonical": extracted.get("canonical"),
        "links_found": len(extracted.get("links") or []),
    }

    # chunk + embed (paid embeddings metered against the org's AI caps;
    # exhaustion stores chunks without vectors instead of spending uncounted)
    epage = ExtractedPage(page=1, text=markdown, section=title)
    chunks = chunk_pages([epage], source_file=url)
    chunk_texts = [c.content for c in chunks]
    from app.providers.embeddings import get_embedding_provider

    provider = get_embedding_provider()
    if getattr(provider, "name", "") == "hash" or not chunk_texts:
        embeddings = await asyncio.to_thread(_embed_chunks, chunk_texts)
    else:
        from app.services import usage_service

        reservation = await usage_service.reserve_ai_call(
            session,
            website.organization_id,
            model=getattr(provider, "model", "embedding"),
            prompt_tokens=max(1, sum(len(t) for t in chunk_texts) // 4),
            max_output_tokens=0,
            count_message=False,
            purpose="website_embedding",
        )
        if reservation is None:
            embeddings = [None] * len(chunk_texts)
        else:
            embeddings = await asyncio.to_thread(_embed_chunks, chunk_texts)
            await usage_service.settle_ai_call(
                session, reservation, actual_tokens=reservation.token_estimate
            )

    await session.execute(
        delete(DocumentChunk).where(DocumentChunk.website_page_id == page.id)
    )
    for c, emb in zip(chunks, embeddings):
        meta = dict(c.metadata)
        meta.update(
            {
                "url": url,
                "title": title,
                "source_type": "website",
                "classification": classification,
            }
        )
        session.add(
            DocumentChunk(
                website_page_id=page.id,
                organization_id=website.organization_id,
                project_id=website.project_id,
                knowledge_base_id=website.knowledge_base_id,
                chunk_index=c.index,
                content=c.content,
                chunk_metadata=meta,
                embedding=emb,
            )
        )
    page.chunk_count = len(chunks)
    return len(chunks)


async def _mark_deleted_pages(
    session: AsyncSession, website: Website, seen: set[str]
) -> None:
    """Pages that exist in the DB but weren't seen this crawl are marked
    deleted and their chunks removed from search."""
    rows = (
        await session.scalars(
            select(WebsitePage)
            .where(WebsitePage.website_id == website.id)
            .where(WebsitePage.status != PageStatus.deleted)
        )
    ).all()
    for page in rows:
        if page.url not in seen:
            page.status = PageStatus.deleted
            page.chunk_count = 0
            await session.execute(
                delete(DocumentChunk).where(DocumentChunk.website_page_id == page.id)
            )
