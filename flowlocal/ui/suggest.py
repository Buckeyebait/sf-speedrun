"""Floating, non-activating suggestion panel: "Add to dictionary?"

Appears top-right when the user corrects a dictation; never steals focus from
whatever they're typing in. Auto-dismisses after a few seconds. Main thread
only.
"""
import objc
from AppKit import (
    NSAppearance,
    NSButton,
    NSColor,
    NSMakeRect,
    NSObject,
    NSPanel,
    NSScreen,
    NSTimer,
    NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
)

from .widgets import CardBackgroundView, make_label

PANEL_W, PANEL_H = 340, 96
AUTO_DISMISS_SECONDS = 12.0


class SuggestionPanel(NSObject):
    """One suggestion at a time; showing a new one replaces the old."""

    def __new__(cls, on_add):
        return cls.alloc().initWithOnAdd_(on_add)

    def initWithOnAdd_(self, on_add):
        self = objc.super(SuggestionPanel, self).init()
        if self is None:
            return None
        self._on_add = on_add  # callable(heard, replacement)
        self._pair = None
        self._timer = None

        self.panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, PANEL_W, PANEL_H),
            NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel,
            2,  # NSBackingStoreBuffered
            False,
        )
        # CardBackgroundView hardcodes the dark palette (widgets.py) — the
        # panel must resolve semantic colors dark too, whatever the system is.
        self.panel.setAppearance_(NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
        self.panel.setLevel_(3)  # NSFloatingWindowLevel — above normal windows
        self.panel.setOpaque_(False)
        self.panel.setBackgroundColor_(NSColor.clearColor())
        self.panel.setHidesOnDeactivate_(False)
        self.panel.setCollectionBehavior_(1)  # can join all Spaces
        # Buttons must respond to the first click without the panel stealing
        # key status from whatever the user is typing in.
        self.panel.setBecomesKeyOnlyIfNeeded_(True)

        card = CardBackgroundView.alloc().initWithFrame_(NSMakeRect(0, 0, PANEL_W, PANEL_H))
        self.panel.setContentView_(card)

        card.addSubview_(
            make_label(
                "ADD TO DICTIONARY?", (16, 12, PANEL_W - 32, 14), size=10.5,
                weight="semibold", color=NSColor.secondaryLabelColor(),
            )
        )
        self.pair_label = make_label(
            "", (16, 30, PANEL_W - 32, 20), size=13.0, weight="semibold"
        )
        card.addSubview_(self.pair_label)

        add_btn = NSButton.alloc().initWithFrame_(NSMakeRect(16, 58, 80, 26))
        add_btn.setTitle_("Add")
        add_btn.setBezelStyle_(1)
        add_btn.setKeyEquivalent_("\r")
        add_btn.setTarget_(self)
        add_btn.setAction_("addClicked:")
        card.addSubview_(add_btn)

        dismiss_btn = NSButton.alloc().initWithFrame_(NSMakeRect(102, 58, 80, 26))
        dismiss_btn.setTitle_("Dismiss")
        dismiss_btn.setBezelStyle_(1)
        dismiss_btn.setTarget_(self)
        dismiss_btn.setAction_("dismissClicked:")
        card.addSubview_(dismiss_btn)
        return self

    # -- public -----------------------------------------------------------------

    @objc.python_method
    def show(self, heard: str, replacement: str):
        self._pair = (heard, replacement)
        self.pair_label.setStringValue_(f"“{heard}”  →  “{replacement}”")

        screen = NSScreen.mainScreen()
        if screen is not None:
            vis = screen.visibleFrame()
            x = vis.origin.x + vis.size.width - PANEL_W - 20
            y = vis.origin.y + vis.size.height - PANEL_H - 20
            self.panel.setFrameOrigin_((x, y))
        self.panel.orderFrontRegardless()  # visible without stealing focus

        self._cancel_timer()
        self._timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            AUTO_DISMISS_SECONDS, self, "timedOut:", None, False
        )

    @objc.python_method
    def close(self):
        self._cancel_timer()
        self._pair = None
        self.panel.orderOut_(None)

    # -- actions -----------------------------------------------------------------

    def addClicked_(self, sender):
        pair = self._pair
        self.close()
        if pair:
            self._on_add(*pair)

    def dismissClicked_(self, sender):
        self.close()

    def timedOut_(self, timer):
        self._timer = None
        self.close()

    @objc.python_method
    def _cancel_timer(self):
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
