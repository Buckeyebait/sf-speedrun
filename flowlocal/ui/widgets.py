"""Small reusable AppKit pieces: flipped container, labels, stat cards,
status pill, and the 14-day bar chart.

Themed to the dark design in `Dashboard design/` (2026-07-16): the main
window forces dark appearance (see window.py), so semantic NSColors resolve
to their dark values and the custom near-black palette below is safe to
hardcode. Any window/panel using these widgets must set dark appearance.
"""
import objc
from AppKit import (
    NSBezierPath,
    NSColor,
    NSFont,
    NSFontWeightBold,
    NSFontWeightMedium,
    NSFontWeightRegular,
    NSFontWeightSemibold,
    NSImage,
    NSImageView,
    NSMakeRect,
    NSTextField,
    NSView,
)


def symbol_image(name: str):
    """SF Symbol as a template NSImage (tints via contentTintColor), or None
    if the symbol name doesn't exist on this macOS version — callers must
    treat the icon as optional decoration."""
    try:
        return NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
    except Exception:
        return None

WEIGHTS = {
    "regular": NSFontWeightRegular,
    "medium": NSFontWeightMedium,
    "semibold": NSFontWeightSemibold,
    "bold": NSFontWeightBold,
}


def _rgb(r, g, b, a=1.0):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(r / 255, g / 255, b / 255, a)


# Palette from the reference mock (Dashboard design/, 2026-07-16).
WINDOW_BG = _rgb(22, 24, 30)          # near-black, slightly blue
CARD_FILL = _rgb(33, 36, 43)          # panels sit one step lighter
CARD_BORDER = _rgb(255, 255, 255, 0.09)  # hairline

def accent():
    return NSColor.systemRedColor()


class FlippedView(NSView):
    """Container whose y axis grows downward — lets layout code read top-down."""

    def isFlipped(self):
        return True


def make_label(text, frame, size=13.0, weight="regular", color=None, align_right=False, wraps=False):
    label = NSTextField.alloc().initWithFrame_(NSMakeRect(*frame))
    label.setStringValue_(str(text))
    label.setBezeled_(False)
    label.setDrawsBackground_(False)
    label.setEditable_(False)
    label.setSelectable_(False)
    label.setFont_(NSFont.systemFontOfSize_weight_(size, WEIGHTS[weight]))
    label.setTextColor_(color or NSColor.labelColor())
    if align_right:
        label.setAlignment_(1)  # NSTextAlignmentRight (macOS keeps the legacy value 1)
    # Multi-line labels need word-wrap (0); single-line ones truncate with an
    # ellipsis (4) instead of overflowing their frame.
    label.cell().setLineBreakMode_(0 if wraps else 4)
    return label


class CardBackgroundView(FlippedView):
    """Rounded card: dark panel fill, hairline border (mock palette)."""

    def drawRect_(self, rect):
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            self.bounds(), 12.0, 12.0
        )
        CARD_FILL.setFill()
        path.fill()
        CARD_BORDER.setStroke()
        path.setLineWidth_(1.0)
        path.stroke()


def make_stat_card(frame, title, symbol=None):
    """Returns (card_view, value_label, sub_label). Mock layout: caption
    top-left, accent-red SF Symbol top-right, large value, secondary line."""
    card = CardBackgroundView.alloc().initWithFrame_(NSMakeRect(*frame))
    w = frame[2]
    img = symbol_image(symbol) if symbol else None
    if img is not None:
        icon = NSImageView.alloc().initWithFrame_(NSMakeRect(w - 30, 12, 16, 16))
        icon.setImage_(img)
        icon.setContentTintColor_(accent())
        card.addSubview_(icon)
    caption = make_label(
        title.upper(), (14, 13, w - 46, 14), size=10.5,
        weight="semibold", color=NSColor.secondaryLabelColor(),
    )
    value = make_label("—", (14, 30, w - 28, 32), size=26.0, weight="bold")
    sub = make_label(
        "", (14, 64, w - 28, 15), size=11.0, color=NSColor.secondaryLabelColor()
    )
    card.addSubview_(caption)
    card.addSubview_(value)
    card.addSubview_(sub)
    return card, value, sub


class StatusDotView(NSView):
    """Small colored circle reflecting the live dictation state."""

    def initWithFrame_(self, frame):
        self = objc.super(StatusDotView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._color = NSColor.systemGrayColor()
        return self

    def setColor_(self, color):
        self._color = color
        self.setNeedsDisplay_(True)

    def drawRect_(self, rect):
        self._color.setFill()
        NSBezierPath.bezierPathWithOvalInRect_(self.bounds()).fill()


class StatusPillView(NSView):
    """Tinted capsule showing the live dictation state: colored dot + label on
    a soft wash of the same color. One view instead of a bare dot and a bare
    label — reads as a status badge, adapts to light/dark via system colors."""

    def initWithFrame_(self, frame):
        self = objc.super(StatusPillView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._state = "loading"
        return self

    def setState_(self, state):
        self._state = state
        self.setNeedsDisplay_(True)

    def drawRect_(self, rect):
        bounds = self.bounds()
        color = state_color(self._state)
        pill = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            bounds, bounds.size.height / 2, bounds.size.height / 2
        )
        # Mock: neutral dark capsule, the state lives in the dot color.
        NSColor.whiteColor().colorWithAlphaComponent_(0.07).setFill()
        pill.fill()
        CARD_BORDER.setStroke()
        pill.setLineWidth_(1.0)
        pill.stroke()
        dot_r = 3.5
        dot_y = bounds.size.height / 2 - dot_r
        color.setFill()
        NSBezierPath.bezierPathWithOvalInRect_(
            NSMakeRect(10, dot_y, dot_r * 2, dot_r * 2)
        ).fill()
        from AppKit import NSFontAttributeName, NSForegroundColorAttributeName
        from Foundation import NSString

        label = STATE_LABELS.get(self._state, self._state)
        attrs = {
            NSFontAttributeName: NSFont.systemFontOfSize_weight_(11.0, WEIGHTS["semibold"]),
            NSForegroundColorAttributeName: NSColor.labelColor(),
        }
        NSString.stringWithString_(label).drawAtPoint_withAttributes_(
            (23, bounds.size.height / 2 - 7), attrs
        )


STATE_COLORS = {
    "loading": "systemOrangeColor",
    "ready": "systemGreenColor",
    "recording": "systemRedColor",
    "transcribing": "systemBlueColor",
    "paused": "systemGrayColor",
    "error": "systemRedColor",
}

STATE_LABELS = {
    "loading": "Loading model…",
    "ready": "Ready",
    "recording": "Recording…",
    "transcribing": "Transcribing…",
    "paused": "Paused",
    "error": "Error",
}


def state_color(state):
    return getattr(NSColor, STATE_COLORS.get(state, "systemGrayColor"))()


class BarChartView(CardBackgroundView):
    """Daily word totals for the trailing 14 days. Deliberately simple: bars,
    a baseline, day-of-month labels, and a peak value — no chart framework."""

    def initWithFrame_(self, frame):
        self = objc.super(BarChartView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._series = []  # list of (date, words)
        return self

    def setSeries_(self, series):
        self._series = list(series)
        self.setNeedsDisplay_(True)

    def drawRect_(self, rect):
        objc.super(BarChartView, self).drawRect_(rect)  # card background
        bounds = self.bounds()
        pad_l, pad_r, pad_top, pad_bottom = 18.0, 18.0, 40.0, 30.0
        plot_w = bounds.size.width - pad_l - pad_r
        plot_h = bounds.size.height - pad_top - pad_bottom
        if not self._series or plot_w <= 0 or plot_h <= 0:
            return

        self._draw_text("LAST 14 DAYS", 16, 14, 10.5, "semibold", NSColor.secondaryLabelColor())

        values = [v for _, v in self._series]
        peak = max(values)
        if peak <= 0:
            self._draw_text(
                "No dictations yet — hold your shortcut and speak",
                pad_l, pad_top + plot_h / 2 - 8, 12.0, "regular",
                NSColor.secondaryLabelColor(),
            )
            return

        # Baseline (bottom of the plot; flipped view -> larger y is lower).
        baseline_y = pad_top + plot_h
        NSColor.separatorColor().setStroke()
        line = NSBezierPath.bezierPath()
        line.moveToPoint_((pad_l, baseline_y))
        line.lineToPoint_((pad_l + plot_w, baseline_y))
        line.setLineWidth_(1.0)
        line.stroke()

        # Dashed 7-day average line, labeled on the right like the mock.
        recent = values[-7:]
        avg = sum(recent) / len(recent) if recent else 0
        if avg > 0:
            avg_y = baseline_y - (avg / peak) * (plot_h - 6)
            NSColor.secondaryLabelColor().colorWithAlphaComponent_(0.55).setStroke()
            dashed = NSBezierPath.bezierPath()
            dashed.setLineDash_count_phase_([4.0, 4.0], 2, 0.0)
            dashed.moveToPoint_((pad_l, avg_y))
            dashed.lineToPoint_((pad_l + plot_w, avg_y))
            dashed.setLineWidth_(1.0)
            dashed.stroke()
            self._draw_text(
                "7-day average", pad_l + plot_w - 78, avg_y - 14, 9.5, "regular",
                NSColor.secondaryLabelColor(),
            )

        n = len(self._series)
        slot = plot_w / n
        bar_w = min(34.0, slot * 0.62)
        for i, (day, words) in enumerate(self._series):
            slot_x = pad_l + i * slot
            x = slot_x + (slot - bar_w) / 2
            h = max(3.0, (words / peak) * (plot_h - 6)) if words > 0 else 0.0
            today = i == n - 1
            if h > 0:
                radius = min(5.0, bar_w / 3.0, h / 2.0)
                bar = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    NSMakeRect(x, baseline_y - h, bar_w, h), radius, radius
                )
                # Mock: history is quiet gray, today alone is brand red —
                # and only today gets its value called out.
                (accent() if today else NSColor.whiteColor().colorWithAlphaComponent_(0.26)).setFill()
                bar.fill()
                if today:
                    value = f"{words:,}"
                    self._draw_text(
                        value, slot_x + slot / 2 - 3.0 * len(value),
                        baseline_y - h - 16, 10.5, "semibold", NSColor.labelColor(),
                    )
            label = f"{day.day}"
            self._draw_text(
                label, slot_x + slot / 2 - 3.2 * len(label), baseline_y + 7, 10.0,
                "semibold" if today else "regular",
                NSColor.secondaryLabelColor() if today else NSColor.tertiaryLabelColor(),
            )

    @objc.python_method
    def _draw_text(self, text, x, y, size, weight, color):
        from AppKit import NSFontAttributeName, NSForegroundColorAttributeName
        from Foundation import NSString

        attrs = {
            NSFontAttributeName: NSFont.systemFontOfSize_weight_(size, WEIGHTS[weight]),
            NSForegroundColorAttributeName: color,
        }
        NSString.stringWithString_(text).drawAtPoint_withAttributes_((x, y), attrs)
