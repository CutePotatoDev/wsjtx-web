"""Waits for the browser tests: until something is true, not for a fixed time.

`call` is a test's DevTools call: await call("Method", **parameters).
"""
import asyncio
import time

# The page has caught up: connected, history shown, controls and waterfall live.
MAIN = ("!window.__old && document.readyState === 'complete'"
        " && !document.body.classList.contains('loading')"
        " && document.getElementById('link')?.className === 'good'"
        " && !!status && !document.getElementById('file-menu').disabled"
        " && !document.querySelector('[data-action=monitorButton]').disabled"
        " && !document.getElementById('fall').hidden"
        " && !!document.querySelector('[data-graph=bars]:not(:disabled)')")
DEBUG_PAGE = ("!window.__old && document.readyState === 'complete'"
              " && document.getElementById('raw').rows.length > 3")


async def value(call, expression):
    result = await call("Runtime.evaluate", returnByValue=True, expression=expression)
    # while a page is being replaced the answer can be an error: not true yet
    return (result or {}).get("result", {}).get("value")


async def until(call, condition, seconds=30, what=""):
    end = time.monotonic() + seconds
    while not await value(call, f"Boolean({condition})"):
        if time.monotonic() > end:
            raise AssertionError(f"waited {seconds} s for {what or condition}")
        await asyncio.sleep(0.1)


async def load(call, url, ready=MAIN, seconds=40):
    await value(call, "window.__old = true")      # not to take the old page for the new
    await call("Page.navigate", url=url)
    await until(call, ready, seconds, f"{url} to be ready")
    await asyncio.sleep(0.4)                      # let the layout settle


async def reload(call, first="", ready=MAIN, seconds=40):
    """Run `first` in the page, then reload it."""
    await value(call, f"{first}; window.__old = true; location.reload()")
    await until(call, ready, seconds, "the reloaded page to be ready")
    await asyncio.sleep(0.4)
