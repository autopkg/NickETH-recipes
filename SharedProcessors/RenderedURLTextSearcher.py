#!/usr/local/autopkg/python

import os
import re
import asyncio
import html

from autopkglib import Processor, ProcessorError

from playwright.async_api import async_playwright

__all__ = ["RenderedURLTextSearcher"]

class RenderedURLTextSearcher(Processor):
    """Uses Playwright to fetch and render a JavaScript-heavy URL, then performs a regex search."""

    input_variables = {
        "re_pattern": {
            "description": "Regular expression (Python) to match against the rendered page.",
            "required": True,
        },
        "url": {"description": "URL to fetch and render", "required": True},
        "result_output_var_name": {
            "description": (
                "The name of the output variable that will hold the match. "
                "Defaults to 'match'."
            ),
            "required": False,
            "default": "match",
        },
        "re_flags": {
            "description": (
                "Optional array of Python regex flags (e.g. IGNORECASE, MULTILINE)."
            ),
            "required": False,
        },
        "wait_until": {
            "description": (
                "Optional waitUntil option for Playwright (load, domcontentloaded, networkidle). Default: load"
            ),
            "required": False,
            "default": "load",
        },
        "headless": {
            "description": (
                "Optional headless option for Playwright (True/False). Default: True"
            ),
            "required": False,
            "default": True,
        },
        "time2load": {
            "description": "Optional wait time to load the page in milliseconds. Default: 2000",
            "required": False,
            "default": 2000,
        },
        "timeout": {
            "description": "Optional timeout in milliseconds. Default: 30000",
            "required": False,
            "default": 30000,
        },
        "user_agent": {
            "description": (
                "Optional user-agent. If not set, the browser's own user-agent is used "
                "(in headless mode only 'HeadlessChrome' is replaced by 'Chrome'), so it "
                "always matches the sec-ch-ua client hints."
            ),
            "required": False,
        },
        "browser_channel": {
            "description": (
                "Optional Playwright browser channel, e.g. 'chrome' or 'msedge', "
                "to use the installed Chrome/Edge instead of the bundled Chromium. "
                "Helps against bot protections (e.g. Akamai) that fingerprint Chromium."
            ),
            "required": False,
        },
        "offscreen_window": {
            "description": (
                "Optional (True/False). Runs a normal (headed) browser, but places its "
                "window outside the visible screen. Use this instead of headless for "
                "sites that block headless browsers. Needs an interactive desktop "
                "session. Overrides 'headless'. Default: False"
            ),
            "required": False,
            "default": False,
        },
        "user_data_dir": {
            "description": (
                "Optional folder for a persistent browser profile. Cookies set by bot "
                "protections (e.g. Akamai '_abck') are kept between processor steps and "
                "between runs. Use the same folder in all steps of a recipe. Do not "
                "point it to your normal Chrome profile."
            ),
            "required": False,
        },
        "warmup_url": {
            "description": (
                "Optional URL to open first in the same browser context, so that "
                "cookies set by bot protections are present when loading 'url'."
            ),
            "required": False,
        },
        "referer": {
            "description": (
                "Optional referer for loading 'url'. Defaults to 'warmup_url' if set."
            ),
            "required": False,
        },
        "retries": {
            "description": (
                "Optional number of reloads if the page looks blocked "
                "(HTTP 403/429 or title 'Access Denied'). Default: 1"
            ),
            "required": False,
            "default": 1,
        },
        "retry_delay": {
            "description": "Optional wait before a reload in milliseconds. Default: 5000",
            "required": False,
            "default": 5000,
        },
    }

    output_variables = {
        "result_output_var_name": {
            "description": "Matched value from the rendered page.",
        }
    }

    description = __doc__

    @staticmethod
    def as_bool(value) -> bool:
        """Accept real booleans and strings like 'False' (e.g. from 'autopkg run -k')."""
        if isinstance(value, str):
            return value.strip().lower() not in ("false", "0", "no", "off", "")
        return bool(value)

    @staticmethod
    def is_blocked(status, title: str) -> bool:
        """Typical signs of a bot protection block page."""
        return status in (403, 429) or "access denied" in (title or "").lower()

    def prepare_re_flags(self) -> int:
        """Compile regex flags."""
        flag_accumulator = 0
        for flag in self.env.get("re_flags", []):
            if hasattr(re, flag):
                flag_accumulator |= getattr(re, flag)
        return flag_accumulator

    async def launch(self, p, headless: bool, user_agent: str | None):
        """Start the browser. Returns (browser or None, context)."""
        args = ["--disable-blink-features=AutomationControlled"]
        if self.as_bool(self.env.get("offscreen_window", False)):
            headless = False
            args.append("--window-position=-32000,-32000")
        options = {
            "headless": headless,
            "args": args,
            # '--enable-automation' sets navigator.webdriver and shows the infobar
            "ignore_default_args": ["--enable-automation"],
        }
        channel = self.env.get("browser_channel")
        if channel:
            options["channel"] = channel
        context_options = {}
        if user_agent:
            context_options["user_agent"] = user_agent

        user_data_dir = self.env.get("user_data_dir")
        if user_data_dir:
            os.makedirs(user_data_dir, exist_ok=True)
            context = await p.chromium.launch_persistent_context(
                user_data_dir, **options, **context_options
            )
            return None, context

        browser = await p.chromium.launch(**options)
        context = await browser.new_context(**context_options)
        return browser, context

    async def goto(self, page, context, url, wait_until, timeout, referer=None):
        """page.goto; on a redirect loop clear the cookies (often a stale locale
        or bot protection cookie in the profile) and try once more."""
        try:
            return await page.goto(url, wait_until=wait_until, timeout=timeout, referer=referer)
        except Exception as e:
            if "ERR_TOO_MANY_REDIRECTS" not in str(e):
                raise
            self.output(f"Redirect loop at {url}, clearing cookies and retrying once")
            await context.clear_cookies()
            return await page.goto(url, wait_until=wait_until, timeout=timeout, referer=referer)

    @staticmethod
    async def close(browser, context):
        if browser:
            await browser.close()
        else:
            await context.close()

    async def fetch_page_content(self, url: str, wait_until: str, timeout: int, time2load: int, headless: bool) -> str:
        """Use Playwright to render and extract HTML from the given URL."""
        async with async_playwright() as p:
            user_agent = self.env.get("user_agent")
            browser, context = await self.launch(p, headless, user_agent)

            # Without an explicit user-agent keep the browser's own one, so that it
            # matches the real version in sec-ch-ua. Only headless mode needs a fix,
            # because its user-agent contains 'HeadlessChrome'.
            if not user_agent:
                probe = context.pages[0] if context.pages else await context.new_page()
                own_ua = await probe.evaluate("navigator.userAgent")
                if "HeadlessChrome" in own_ua:
                    await self.close(browser, context)
                    browser, context = await self.launch(
                        p, headless, own_ua.replace("HeadlessChrome", "Chrome")
                    )

            try:
                page = context.pages[0] if context.pages else await context.new_page()

                warmup_url = self.env.get("warmup_url")
                if warmup_url:
                    # The warmup only collects cookies: a failure here is not fatal
                    try:
                        await self.goto(page, context, warmup_url, wait_until, timeout)
                        await page.wait_for_timeout(time2load)
                    except Exception as e:
                        self.output(f"Warmup URL failed, continuing without it: {e}")
                        warmup_url = None
                        # The old tab may still be busy with an error page
                        old_page, page = page, await context.new_page()
                        await old_page.close()

                referer = self.env.get("referer") or warmup_url or None
                retries = int(self.env.get("retries", 1))
                retry_delay = int(self.env.get("retry_delay", 5000))

                for attempt in range(retries + 1):
                    response = await self.goto(
                        page, context, url, wait_until, timeout, referer=referer
                    )
                    await page.wait_for_timeout(time2load)
                    status = response.status if response else None
                    title = await page.title()
                    if not self.is_blocked(status, title) or attempt == retries:
                        break
                    self.output(
                        f"Page looks blocked (HTTP {status}, title '{title}'), "
                        f"retry {attempt + 1}/{retries} in {retry_delay} ms"
                    )
                    await page.wait_for_timeout(retry_delay)

                content = await page.content()

                # Debug info, used if the regex does not match
                try:
                    body_text = await page.inner_text("body", timeout=2000)
                except Exception:
                    body_text = ""
                self._debug_info = {
                    "status": status,
                    "final_url": page.url,
                    "title": title,
                    "user_agent": await page.evaluate("navigator.userAgent"),
                    "body_text": " ".join(body_text.split()),
                }
            finally:
                await self.close(browser, context)
            return content

    def debug_summary(self, content: str) -> str:
        """Describe what was actually loaded, to tell a blocked page from a changed one."""
        info = getattr(self, "_debug_info", {})
        lines = [
            f"  HTTP status: {info.get('status')}",
            f"  Final URL:   {info.get('final_url')}",
            f"  Page title:  {info.get('title')}",
            f"  User-agent:  {info.get('user_agent')}",
            f"  Content len: {len(content)}",
            f"  Body text:   {info.get('body_text', '')[:500]}",
        ]
        cache_dir = self.env.get("RECIPE_CACHE_DIR")
        if cache_dir:
            try:
                os.makedirs(cache_dir, exist_ok=True)
                dump_path = os.path.join(cache_dir, "RenderedURLTextSearcher_nomatch.html")
                with open(dump_path, "w", encoding="utf-8") as f:
                    f.write(content)
                lines.append(f"  Full HTML:   {dump_path}")
            except OSError as e:
                lines.append(f"  Could not save HTML: {e}")
        return "\n".join(lines)

    def re_search(self, content: str) -> tuple[str, dict[str, str]] | None:
        """Search for re_pattern in content"""
        re_pattern = re.compile(self.env["re_pattern"], flags=self.prepare_re_flags())
        match = re_pattern.search(content)

        if not match:
            raise ProcessorError(
                f"No match found on rendered URL: {self.env['url']}\n"
                + self.debug_summary(content)
            )

        return (match.group(match.lastindex or 0), match.groupdict())

    def main(self) -> None:
        url = self.env["url"]
        wait_until = self.env.get("wait_until", "load")
        headless = self.as_bool(self.env.get("headless", True))
        timeout = int(self.env.get("timeout", 30000))
        time2load = int(self.env.get("time2load", 2000))
        output_var_name = self.env.get("result_output_var_name", "match")

        try:
            content = asyncio.run(
                self.fetch_page_content(url, wait_until=wait_until, timeout=timeout, time2load=time2load, headless=headless)
            )
        except Exception as e:
            raise ProcessorError(f"Playwright error while loading {url}: {e}")

        groupmatch, groupdict = self.re_search(content)

        for key, value in groupdict.items():
            if isinstance(value, str):
                groupdict[key] = html.unescape(value)

        # Favor a named group over unnamed match
        if output_var_name not in groupdict:
            groupdict[output_var_name] = groupmatch

        for key, value in groupdict.items():
            self.env[key] = value
            self.output(f"Found match ({key}): {value}")

if __name__ == "__main__":
    processor = RenderedURLTextSearcher()
    processor.execute_shell()
