"""Dashboard section: stat cards, 14-day usage chart, recent activity table."""
from datetime import date, datetime, timedelta

import objc
from AppKit import (
    NSButton,
    NSColor,
    NSMakeRect,
    NSObject,
    NSScrollView,
    NSTableColumn,
    NSTableView,
    NSView,
)

from .. import stats
from .widgets import (
    BarChartView,
    CardBackgroundView,
    FlippedView,
    make_label,
    make_stat_card,
)

MARGIN = 24
# Widths must total comfortably under the scroll view's clip width (~740pt
# incl. scroller) — macOS 11+ adds per-column intercell spacing on top.
COLUMNS = [
    ("time", "When", 110),
    ("transcript", "Transcript", 250),
    ("words", "Words", 46),
    ("wpm", "WPM", 44),
    ("dur", "Length", 50),
    ("actions", "", 118),
]


class DashboardSection(NSObject):
    def __new__(cls, app, frame):
        return cls.alloc().initWithApp_frame_(app, frame)

    def initWithApp_frame_(self, app, frame):
        self = objc.super(DashboardSection, self).init()
        if self is None:
            return None
        self.app = app
        self._rows = []
        x, y, w, h = frame
        self.view = FlippedView.alloc().initWithFrame_(NSMakeRect(x, y, w, h))

        # -- stat cards ---------------------------------------------------------
        inner_w = w - 2 * MARGIN
        card_gap = 12
        card_w = (inner_w - 3 * card_gap) / 4
        self._cards = {}
        for i, (key, title, symbol) in enumerate(
            [
                ("words", "Total Words", "text.alignleft"),
                ("wpm", "Average WPM", "speedometer"),
                ("saved", "Time Saved", "clock.arrow.circlepath"),
                ("streak", "Current Streak", "flame"),
            ]
        ):
            card, value, sub = make_stat_card(
                (MARGIN + i * (card_w + card_gap), 8, card_w, 88), title, symbol
            )
            self.view.addSubview_(card)
            self._cards[key] = (value, sub)

        # -- chart ----------------------------------------------------------------
        self.chart = BarChartView.alloc().initWithFrame_(
            NSMakeRect(MARGIN, 112, inner_w, 184)
        )
        self.view.addSubview_(self.chart)

        # -- recent activity (mock: title + rows inside one card) -------------------
        card_top = 312
        container = CardBackgroundView.alloc().initWithFrame_(
            NSMakeRect(MARGIN, card_top, inner_w, h - card_top - 20)
        )
        self.view.addSubview_(container)
        container.addSubview_(
            make_label("Recent activity", (16, 14, 300, 18), size=13.5, weight="semibold")
        )
        card_h = h - card_top - 20
        scroll = NSScrollView.alloc().initWithFrame_(
            NSMakeRect(1, 44, inner_w - 2, card_h - 45)
        )
        scroll.setHasVerticalScroller_(True)
        scroll.setBorderType_(0)  # the card supplies the border
        scroll.setDrawsBackground_(False)
        self.table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, inner_w, 100))
        for ident, title, width in COLUMNS:
            col = NSTableColumn.alloc().initWithIdentifier_(ident)
            col.setWidth_(width)
            col.headerCell().setStringValue_(title)
            self.table.addTableColumn_(col)
        self.table.setRowHeight_(34.0)
        self.table.setBackgroundColor_(NSColor.clearColor())
        self.table.setUsesAlternatingRowBackgroundColors_(False)
        self.table.setGridStyleMask_(2)  # NSTableViewSolidHorizontalGridLineMask
        self.table.setGridColor_(NSColor.whiteColor().colorWithAlphaComponent_(0.08))
        self.table.setAllowsColumnReordering_(False)
        if self.table.respondsToSelector_("setStyle:"):
            self.table.setStyle_(4)  # NSTableViewStylePlain — the macOS 11+ inset
            # style pads every column and pushes the actions column off-screen
        self.table.setDelegate_(self)
        self.table.setDataSource_(self)
        scroll.setDocumentView_(self.table)
        container.addSubview_(scroll)

        self.empty_label = make_label(
            "Nothing here yet — hold your shortcut, speak, and your first "
            "dictation will appear instantly.",
            (16, 52, inner_w - 32, 40),
            size=12.0, color=NSColor.secondaryLabelColor(), wraps=True,
        )
        container.addSubview_(self.empty_label)
        return self

    # -- refresh -------------------------------------------------------------------

    @objc.python_method
    def refresh(self):
        store = self.app.store
        words_v, words_s = self._cards["words"]
        wpm_v, wpm_s = self._cards["wpm"]
        saved_v, saved_s = self._cards["saved"]
        streak_v, streak_s = self._cards["streak"]

        if store is None:
            for v, s in self._cards.values():
                v.setStringValue_("—")
                s.setStringValue_("history unavailable")
            self._rows = []
            self.table.reloadData()
            return

        typing_wpm = float(self.app.settings["typing_wpm"] or stats.DEFAULT_TYPING_WPM)
        today = date.today()
        try:
            summary = store.summary(typing_wpm)  # count/words/seconds/saved in one query
            usage = store.usage_days()
            day_totals = store.day_totals(since=today - timedelta(days=13))
            self._rows = store.recent_dictations(12)
        except Exception:
            import traceback

            traceback.print_exc()
            return

        saved = summary["saved_minutes"]
        streak = stats.current_streak(usage, today)

        words_v.setStringValue_(f"{summary['words']:,}")
        words_s.setStringValue_(f"{summary['count']} dictations")
        wpm_v.setStringValue_(f"{stats.average_wpm(summary['words'], summary['seconds']):.0f}")
        wpm_s.setStringValue_("speaking speed")
        saved_v.setStringValue_(stats.format_duration(saved) if saved > 0 else "0 min")
        # Under half an hour the baseline is the useful context; past that, a
        # relatable equivalent lands better than a number.
        if saved >= 30:
            saved_s.setStringValue_(f"≈ {max(1, round(saved / 15))} coffee breaks back")
        else:
            saved_s.setStringValue_(f"vs typing at {typing_wpm:.0f} WPM")
        streak_v.setStringValue_(f"{streak}")
        streak_s.setStringValue_("day streak" if streak == 1 else "days in a row")

        self.chart.setSeries_(stats.daily_series(day_totals, today))
        self.empty_label.setHidden_(bool(self._rows))
        self.table.reloadData()

    # -- table data source / delegate --------------------------------------------------

    def numberOfRowsInTableView_(self, table):
        return len(self._rows)

    def tableView_viewForTableColumn_row_(self, table, column, row):
        if row >= len(self._rows):
            return None
        r = self._rows[row]
        ident = str(column.identifier())
        if ident == "actions":
            container = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 118, 34))
            copy_btn = NSButton.alloc().initWithFrame_(NSMakeRect(0, 6, 54, 21))
            copy_btn.setTitle_("Copy")
            copy_btn.setBezelStyle_(1)  # rounded
            copy_btn.setControlSize_(2)  # small
            copy_btn.setTag_(r["id"])
            copy_btn.setTarget_(self)
            copy_btn.setAction_("copyRow:")
            container.addSubview_(copy_btn)
            del_btn = NSButton.alloc().initWithFrame_(NSMakeRect(58, 6, 54, 21))
            del_btn.setTitle_("Delete")
            del_btn.setBezelStyle_(1)
            del_btn.setControlSize_(2)
            del_btn.setContentTintColor_(NSColor.systemRedColor())  # mock: red Delete
            del_btn.setTag_(r["id"])
            del_btn.setTarget_(self)
            del_btn.setAction_("deleteRow:")
            container.addSubview_(del_btn)
            return container

        if ident == "time":
            text = self._format_time(r["created_at"])
        elif ident == "transcript":
            text = r["transcript"]
        elif ident == "words":
            text = str(r["word_count"])
        elif ident == "wpm":
            text = f"{r['wpm']:.0f}"
        elif ident == "dur":
            text = f"{r['recording_seconds']:.1f}s"
        else:
            text = ""
        label = make_label(text, (0, 8, column.width(), 18), size=12.0)
        if ident != "transcript":
            label.setTextColor_(NSColor.secondaryLabelColor())
        return label

    @staticmethod
    def _format_time(created_at: str) -> str:
        try:
            dt = datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return created_at
        clock = dt.strftime("%I:%M %p").lstrip("0")
        return f"{dt.strftime('%b')} {dt.day}, {clock}"

    # -- row actions ---------------------------------------------------------------------

    def copyRow_(self, sender):
        for r in self._rows:
            if r["id"] == sender.tag():
                self.app.copy_text(r["transcript"])
                return

    def deleteRow_(self, sender):
        if self.app.store is None:
            return
        from AppKit import NSAlert

        alert = NSAlert.alloc().init()
        alert.setMessageText_("Delete this dictation?")
        alert.setInformativeText_(
            "It is removed from history and the statistics permanently."
        )
        alert.addButtonWithTitle_("Delete")
        alert.addButtonWithTitle_("Cancel")
        if alert.runModal() != 1000:  # NSAlertFirstButtonReturn
            return
        try:
            self.app.store.delete_dictation(sender.tag())
        except Exception:
            import traceback

            traceback.print_exc()
        self.refresh()
