"""Playwright 瀏覽器抓取（選用）：處理需要 JavaScript 才會出現內容、或擋掉一般 HTTP 請求的網站。

- 瀏覽器在第一次需要時才啟動（大多數日子可能完全用不到）。
- 同一個 context 內的頁面共用 cookie；圖片／影片／字型一律不載入以加快速度。
- 遇到 JavaScript 型的驗證頁（如 "Just a moment..."）會等它自動通過；
  不會也無法解 CAPTCHA，過不了就以 BrowserError 回報。
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from .antibot import looks_blocked

log = logging.getLogger(__name__)

_HIDE_WEBDRIVER = "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"


class BrowserError(Exception):
    """瀏覽器無法啟動、載入失敗，或被防爬蟲驗證頁擋住。"""


@dataclass(frozen=True)
class BrowserOptions:
    timeout: float = 30.0            # 頁面載入逾時（秒）
    settle_timeout: float = 5.0      # 等待網路閒置的上限（很多網站永遠不會閒置，逾時就直接往下）
    selector_timeout: float = 10.0   # 等待指定 selector 出現的上限
    challenge_wait: float = 15.0     # 等待 JS 驗證頁自動通過的上限
    concurrency: int = 2
    headless: bool = True
    verify_ssl: bool = True
    locale: str = "zh-TW"
    timezone: str = "Asia/Taipei"
    block_resources: tuple[str, ...] = ("image", "media", "font")


class BrowserPool:
    def __init__(self, options: BrowserOptions | None = None):
        self.opt = options or BrowserOptions()
        self._sem = asyncio.Semaphore(self.opt.concurrency)
        self._start_lock = asyncio.Lock()
        self._pw = None
        self._browser = None
        self._context = None
        self._PWTimeout: type[Exception] = TimeoutError
        self._PWError: type[Exception] = Exception

    # ---------- 生命週期 ----------
    async def _ensure(self) -> None:
        if self._context is not None:
            return
        async with self._start_lock:
            if self._context is not None:
                return
            try:
                from playwright.async_api import Error as PWError
                from playwright.async_api import TimeoutError as PWTimeout
                from playwright.async_api import async_playwright
            except ImportError as exc:
                raise BrowserError("未安裝 playwright（pip install playwright）") from exc
            self._PWError, self._PWTimeout = PWError, PWTimeout

            try:
                self._pw = await async_playwright().start()
                self._browser = await self._pw.chromium.launch(
                    headless=self.opt.headless,
                    args=["--no-sandbox", "--disable-dev-shm-usage",
                          "--disable-blink-features=AutomationControlled"],
                )
                # 沿用真實瀏覽器版本的 User-Agent，只拿掉 "Headless" 字樣
                probe = await self._browser.new_page()
                ua = (await probe.evaluate("navigator.userAgent")).replace("HeadlessChrome", "Chrome")
                await probe.close()

                ctx = await self._browser.new_context(
                    user_agent=ua,
                    locale=self.opt.locale,
                    timezone_id=self.opt.timezone,
                    ignore_https_errors=not self.opt.verify_ssl,
                    viewport={"width": 1366, "height": 900},
                )
                await ctx.add_init_script(_HIDE_WEBDRIVER)
                await ctx.route("**/*", self._route)
                self._context = ctx
            except Exception as exc:  # noqa: BLE001
                await self.close()
                raise BrowserError(
                    f"無法啟動瀏覽器：{type(exc).__name__}: {str(exc)[:150]}"
                    "（Actions 請確認有執行 `playwright install --with-deps chromium`）"
                ) from exc

    async def _route(self, route) -> None:
        if route.request.resource_type in self.opt.block_resources:
            await route.abort()
        else:
            await route.continue_()

    async def close(self) -> None:
        for closer in (
            getattr(self._context, "close", None),
            getattr(self._browser, "close", None),
            getattr(self._pw, "stop", None),
        ):
            if closer is None:
                continue
            try:
                await closer()
            except Exception:  # noqa: BLE001 - 關閉階段的錯誤不重要
                pass
        self._context = self._browser = self._pw = None

    # ---------- 抓取 ----------
    async def get_html(self, url: str, *, wait_selector: str | None = None, scroll: bool = False) -> str:
        """回傳 JavaScript 執行完之後的完整 HTML。"""
        async with self._sem:
            await self._ensure()
            page = await self._context.new_page()
            try:
                return await self._load(page, url, wait_selector, scroll)
            except BrowserError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise BrowserError(f"{type(exc).__name__}: {str(exc)[:200]}") from exc
            finally:
                try:
                    await page.close()
                except Exception:  # noqa: BLE001
                    pass

    async def _load(self, page, url: str, wait_selector: str | None, scroll: bool) -> str:
        o = self.opt

        # 追蹤「最後一次主頁面導覽」的狀態碼：JS 驗證頁通過後會自己跳轉，
        # 最初的 403/503 不能代表最終頁面。
        nav: dict[str, int | None] = {"status": None}

        def on_response(resp) -> None:
            try:
                if resp.request.is_navigation_request() and resp.frame == page.main_frame:
                    nav["status"] = resp.status
            except Exception:  # noqa: BLE001
                pass

        page.on("response", on_response)
        try:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=o.timeout * 1000)
        except self._PWTimeout as exc:
            raise BrowserError(f"載入逾時：{url}") from exc
        if nav["status"] is None and resp is not None:
            nav["status"] = resp.status

        try:
            await page.wait_for_load_state("networkidle", timeout=o.settle_timeout * 1000)
        except self._PWTimeout:
            pass
        if wait_selector:
            try:
                await page.wait_for_selector(wait_selector, timeout=o.selector_timeout * 1000)
            except self._PWTimeout:
                log.debug("等不到 selector %s：%s", wait_selector, url)
        if scroll:
            for _ in range(4):
                await page.evaluate("window.scrollTo(0, document.body ? document.body.scrollHeight : 0)")
                await page.wait_for_timeout(400)

        html = await self._content(page)
        challenged = False
        deadline = asyncio.get_running_loop().time() + o.challenge_wait
        while looks_blocked(html) and asyncio.get_running_loop().time() < deadline:
            challenged = True
            await page.wait_for_timeout(1000)
            html = await self._content(page)
        if looks_blocked(html):
            raise BrowserError(f"被防爬蟲驗證頁擋住（等待 {o.challenge_wait:.0f} 秒仍未通過）：{url}")
        status = nav["status"]
        if not challenged and status is not None and status >= 400:
            raise BrowserError(f"HTTP {status}：{url}")
        return html

    async def _content(self, page) -> str:
        for _ in range(5):
            try:
                return await page.content()
            except self._PWError as exc:          # 頁面正在跳轉（驗證通過後重新載入）
                if "navigating" not in str(exc).lower():
                    raise
                await page.wait_for_timeout(500)
        return await page.content()

    async def post_form(self, url: str, data: dict[str, str]) -> str:
        """送出表單（共用瀏覽器的 cookie，但不經過頁面渲染）。"""
        async with self._sem:
            await self._ensure()
            try:
                resp = await self._context.request.post(url, form=data, timeout=self.opt.timeout * 1000)
                if resp.status >= 400:
                    raise BrowserError(f"POST {url} 回應 HTTP {resp.status}")
                return await resp.text()
            except BrowserError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise BrowserError(f"{type(exc).__name__}: {str(exc)[:200]}") from exc
