"""Automated tests for Lane Signal 45 reaction-time features.

Uses Playwright (sync API) with the installed Chrome channel, loading the
game via a file:// URL.  Run with:
    python -m pytest tests/test_reaction.py -v
"""

import os
import re
import pathlib
import pytest
from playwright.sync_api import sync_playwright, Page

HTML_PATH = pathlib.Path(__file__).resolve().parent.parent / "lane-signal-45.html"
FILE_URL = HTML_PATH.as_uri()


@pytest.fixture(scope="module")
def browser_ctx():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--no-sandbox", "--disable-gpu"],
        )
        ctx = browser.new_context()
        yield ctx
        ctx.close()
        browser.close()


@pytest.fixture()
def page(browser_ctx):
    p = browser_ctx.new_page()
    p.goto(FILE_URL)
    yield p
    p.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def wait_for_phase(page: Page, phase: str, timeout: float = 10_000):
    """Wait until #phase[data-phase] equals *phase*."""
    page.wait_for_function(
        f"document.getElementById('phase').dataset.phase === '{phase}'",
        timeout=timeout,
    )


def skip_practice(page: Page):
    """Click Start and complete the three practice cues automatically."""
    page.click("#start")
    for _ in range(3):
        wait_for_phase(page, "go")
        # Read which lane has cue='go' and click it
        lane = page.evaluate(
            "document.querySelector('[data-cue=go]').dataset.lane"
        )
        page.click(f"[data-lane='{lane}']")
        # Wait for hit feedback then next cue or 'ready'
        page.wait_for_function(
            "document.getElementById('phase').dataset.phase !== 'go'",
            timeout=5000,
        )
    # Wait for play state to begin
    wait_for_phase(page, "wait", timeout=5000)


def hit_one_go_cue(page: Page):
    """Wait for a GO cue and hit the correct lane. Returns True on success."""
    try:
        wait_for_phase(page, "go", timeout=5000)
    except Exception:
        return False
    lane = page.evaluate(
        "document.querySelector('[data-cue=go]')?.dataset.lane"
    )
    if lane is None:
        return False
    page.click(f"[data-lane='{lane}']")
    return True


def force_finish(page: Page):
    """Fast-forward the game clock so the run finishes immediately."""
    page.evaluate("clockStart -= 45000")
    # Trigger a cue cycle to let the game notice time is up
    try:
        wait_for_phase(page, "done", timeout=5000)
    except Exception:
        # If not done yet, press any lane to trigger the time check
        page.evaluate("""
            if(typeof press==='function' && (state==='play'||state==='practice'))
                press(0);
        """)
        wait_for_phase(page, "done", timeout=5000)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestReactionTimeMeasurement:
    """Reaction time is measured from GO display to accepted input."""

    def test_hit_records_reaction_time(self, page):
        """A single hit during play records a positive reaction time."""
        skip_practice(page)
        hit_one_go_cue(page)
        rt_len = page.evaluate("reactionTimes.length")
        assert rt_len >= 1, "Expected at least one reaction time recorded"
        rt_val = page.evaluate("reactionTimes[0]")
        assert isinstance(rt_val, (int, float))
        assert rt_val > 0, "Reaction time must be positive"

    def test_reaction_time_is_integer_ms(self, page):
        """Stored reaction times are whole milliseconds."""
        skip_practice(page)
        hit_one_go_cue(page)
        val = page.evaluate("reactionTimes[0]")
        assert val == int(val), "Reaction time should be a whole number"

    def test_miss_does_not_record_reaction_time(self, page):
        """Missing a cue (timeout) should NOT add a reaction time."""
        skip_practice(page)
        # Wait for GO and let it expire
        wait_for_phase(page, "go", timeout=5000)
        wait_for_phase(page, "miss", timeout=3000)
        assert page.evaluate("reactionTimes.length") == 0

    def test_false_start_does_not_record(self, page):
        """Pressing during WAIT should not record a reaction time."""
        skip_practice(page)
        wait_for_phase(page, "wait", timeout=5000)
        # Press any lane during wait
        page.click("[data-lane='0']")
        assert page.evaluate("reactionTimes.length") == 0


class TestRunCompletionFeedback:
    """When a run completes, avg and fastest reaction times are shown."""

    def test_completion_shows_avg_and_fastest(self, page):
        """Status text includes avg and fastest ms after a run with hits."""
        skip_practice(page)
        hit_one_go_cue(page)
        hit_one_go_cue(page)
        force_finish(page)
        text = page.text_content("#status")
        assert "Avg" in text, f"Expected 'Avg' in: {text}"
        assert "fastest" in text, f"Expected 'fastest' in: {text}"
        # Ensure they are integer ms values
        avg_match = re.search(r"Avg\s+(\d+)\s+ms", text)
        fast_match = re.search(r"fastest\s+(\d+)\s+ms", text)
        assert avg_match, f"Avg ms not found in: {text}"
        assert fast_match, f"Fastest ms not found in: {text}"
        avg_val = int(avg_match.group(1))
        fast_val = int(fast_match.group(1))
        assert avg_val > 0
        assert fast_val > 0
        assert fast_val <= avg_val

    def test_no_hits_shows_no_reaction_time(self, page):
        """A run with zero hits says 'No reaction time' (no NaN/Infinity/0 ms)."""
        skip_practice(page)
        # Immediately finish without hitting anything
        force_finish(page)
        text = page.text_content("#status")
        assert "No reaction time" in text, f"Expected 'No reaction time' in: {text}"
        # Must never contain NaN, Infinity, or '0 ms'
        assert "NaN" not in text
        assert "Infinity" not in text
        assert not re.search(r"\b0\s+ms\b", text), f"Should not show 0 ms: {text}"


class TestPauseDuringGO:
    """Pausing during a GO cue must not count paused time in reaction."""

    def test_pause_excludes_paused_time(self, page):
        """Reaction time excludes time spent paused during GO."""
        skip_practice(page)
        wait_for_phase(page, "go", timeout=5000)
        # Pause immediately
        page.click("#booth-pause")
        wait_for_phase(page, "paused", timeout=3000)
        # Sleep 1 second while paused
        page.wait_for_timeout(1000)
        # Resume
        page.click("#booth-pause")  # toggles to resume
        # Now the GO cue should be restored; hit it
        wait_for_phase(page, "go", timeout=3000)
        lane = page.evaluate(
            "document.querySelector('[data-cue=go]')?.dataset.lane"
        )
        if lane is not None:
            page.click(f"[data-lane='{lane}']")
        rt_len = page.evaluate("reactionTimes.length")
        assert rt_len >= 1, "Should have recorded a reaction time"
        rt_val = page.evaluate("reactionTimes[0]")
        # The pause was 1000ms; reaction time should be well under that
        # (GO window is 900ms, so reaction should be < 900)
        assert rt_val < 900, (
            f"Reaction time {rt_val} ms should exclude the 1s pause"
        )


class TestScoreboardReactionTime:
    """Scoreboard rows include average reaction time."""

    def test_scoreboard_row_has_avg_rt(self, page):
        """After a run with hits, the operator scoreboard row shows avg ms."""
        skip_practice(page)
        hit_one_go_cue(page)
        force_finish(page)
        wait_for_phase(page, "done", timeout=3000)
        row_text = page.text_content("#booth-scores li:first-child")
        assert row_text is not None, "No scoreboard row found"
        assert re.search(r"avg\s+\d+\s+ms", row_text), (
            f"Expected 'avg N ms' in scoreboard row: {row_text}"
        )

    def test_scoreboard_row_no_hits_no_avg(self, page):
        """A run with 0 hits should not show avg ms on the scoreboard."""
        skip_practice(page)
        force_finish(page)
        wait_for_phase(page, "done", timeout=3000)
        row_text = page.text_content("#booth-scores li:first-child")
        assert row_text is not None, "No scoreboard row found"
        assert "avg" not in row_text.lower() or "ms" not in row_text.lower(), (
            f"Should not show avg ms for no-hit run: {row_text}"
        )

    def test_ranking_unchanged(self, page):
        """Ranking is still by points, then hits, then run order."""
        # Simulate two runs via JS to test ordering
        page.evaluate("""
            booth.record(10, 5, 200);
            booth.record(10, 5, 150);
            booth.record(8, 4, 100);
        """)
        rows = page.query_selector_all("#booth-scores li")
        texts = [r.text_content() for r in rows]
        # First two: 10 points, 5 hits — run 1 before run 2 (earlier run wins)
        assert "run 1" in texts[0]
        assert "run 2" in texts[1]
        # Third: 8 points
        assert "run 3" in texts[2]


class TestSpectatorDisplay:
    """Spectator display mirrors reaction time in scoreboard rows."""

    def test_spectator_shows_avg_rt(self, page, browser_ctx):
        """The spectator popup scoreboard row includes avg ms."""
        skip_practice(page)
        hit_one_go_cue(page)
        force_finish(page)
        wait_for_phase(page, "done", timeout=3000)

        # Open spectator display
        with browser_ctx.expect_page() as popup_info:
            page.click("#booth-display")
        spectator = popup_info.value
        spectator.wait_for_load_state()

        row = spectator.query_selector("ol li:first-child")
        assert row is not None, "No row in spectator scoreboard"
        text = row.text_content()
        assert re.search(r"avg\s+\d+\s+ms", text), (
            f"Expected 'avg N ms' in spectator row: {text}"
        )
        spectator.close()
