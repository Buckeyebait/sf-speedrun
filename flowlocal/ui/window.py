"""SF SpeedRun main window: sidebar (Dashboard / Dictionary / Settings),
header with branding + shortcut reminder + live status, swappable content.

Closing the window hides it (the menu-bar dictation service keeps running);
"Open SF SpeedRun" from the menu bar brings it back.
"""
import objc
from AppKit import (
    NSAppearance,
    NSApplication,
    NSBackingStoreBuffered,
    NSButton,
    NSColor,
    NSFont,
    NSFontWeightBold,
    NSFontWeightSemibold,
    NSImage,
    NSImageView,
    NSMakeRect,
    NSMenu,
    NSMenuItem,
    NSObject,
    NSVisualEffectView,
    NSWindow,
    NSWindowStyleMaskClosable,
    NSWindowStyleMaskFullSizeContentView,
    NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskTitled,
)

from .. import paths
from .dashboard import DashboardSection
from .dictionary import DictionarySection
from .settingsview import SettingsSection
from .widgets import (
    WINDOW_BG,
    FlippedView,
    StatusPillView,
    make_label,
    symbol_image,
)

WIN_W, WIN_H = 980, 700
SIDEBAR_W = 190
HEADER_H = 100
SECTIONS = ["dashboard", "dictionary", "settings"]
SECTION_TITLES = {"dashboard": "Dashboard", "dictionary": "Dictionary", "settings": "Settings"}
SECTION_SYMBOLS = {
    "dashboard": "gauge",
    "dictionary": "character.book.closed",
    "settings": "gearshape",
}


def _install_edit_menu():
    """rumps apps have no Edit menu, and AppKit routes ⌘C/⌘V/⌘X/⌘A/⌘Z through
    the main menu — without this, copy/paste silently does nothing in our own
    text fields (dictionary dialog, Settings). First-responder actions, so
    they always target whichever field has focus."""
    app = NSApplication.sharedApplication()
    main = app.mainMenu()
    if main is None:
        main = NSMenu.alloc().init()
        app.setMainMenu_(main)
    for i in range(main.numberOfItems()):
        if main.itemAtIndex_(i).title() == "Edit":
            return  # already installed
    holder = NSMenuItem.alloc().init()
    holder.setTitle_("Edit")
    edit = NSMenu.alloc().initWithTitle_("Edit")
    for title, action, key in [
        ("Undo", "undo:", "z"),
        ("Redo", "redo:", "Z"),  # uppercase key equivalent = ⇧⌘Z
        ("Cut", "cut:", "x"),
        ("Copy", "copy:", "c"),
        ("Paste", "paste:", "v"),
        ("Select All", "selectAll:", "a"),
    ]:
        edit.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, key))
    holder.setSubmenu_(edit)
    main.addItem_(holder)


class _WindowDelegate(NSObject):
    def windowShouldClose_(self, window):
        window.orderOut_(None)
        # Back to a pure menu-bar presence: no Dock icon, no Cmd-Tab entry.
        NSApplication.sharedApplication().setActivationPolicy_(1)  # Accessory
        return False  # hide, don't quit — dictation keeps running


class MainWindowController(NSObject):
    """Owns the NSWindow and the three sections. Main thread only."""

    def __new__(cls, app):
        return cls.alloc().initWithApp_(app)

    def initWithApp_(self, app):
        self = objc.super(MainWindowController, self).init()
        if self is None:
            return None
        self.app = app
        self._current = "dashboard"
        _install_edit_menu()

        mask = (
            NSWindowStyleMaskTitled
            | NSWindowStyleMaskClosable
            | NSWindowStyleMaskMiniaturizable
            | NSWindowStyleMaskFullSizeContentView
        )
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, WIN_W, WIN_H), mask, NSBackingStoreBuffered, False
        )
        self.window.setTitle_(paths.APP_NAME)
        # The design (Dashboard design/) commits to dark. Forcing the window's
        # appearance makes every semantic NSColor resolve dark regardless of
        # the system setting, which is what makes the hardcoded near-black
        # palette in widgets.py safe.
        self.window.setAppearance_(NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
        self.window.setBackgroundColor_(WINDOW_BG)
        # Modern sidebar-app chrome: content extends under a transparent
        # titlebar; the sidebar owns the top-left corner (traffic lights float).
        self.window.setTitlebarAppearsTransparent_(True)
        self.window.setTitleVisibility_(1)  # NSWindowTitleHidden
        self.window.setReleasedWhenClosed_(False)
        self._delegate = _WindowDelegate.alloc().init()
        self.window.setDelegate_(self._delegate)

        root = FlippedView.alloc().initWithFrame_(NSMakeRect(0, 0, WIN_W, WIN_H))
        self.window.setContentView_(root)

        self._build_sidebar(root)
        self._build_header(root)

        content_frame = (SIDEBAR_W, HEADER_H, WIN_W - SIDEBAR_W, WIN_H - HEADER_H)
        self.sections = {
            "dashboard": DashboardSection(self.app, content_frame),
            "dictionary": DictionarySection(self.app, content_frame),
            "settings": SettingsSection(self.app, self, content_frame),
        }
        for section in self.sections.values():
            section.view.setHidden_(True)
            root.addSubview_(section.view)

        self.window.center()
        self._select("dashboard")
        return self

    # -- chrome -----------------------------------------------------------------

    @objc.python_method
    def _build_sidebar(self, root):
        # Native translucent sidebar material behind everything.
        effect = NSVisualEffectView.alloc().initWithFrame_(NSMakeRect(0, 0, SIDEBAR_W, WIN_H))
        effect.setMaterial_(7)  # NSVisualEffectMaterialSidebar
        effect.setBlendingMode_(0)  # behind window
        effect.setState_(1)  # active
        root.addSubview_(effect)

        sidebar = FlippedView.alloc().initWithFrame_(NSMakeRect(0, 0, SIDEBAR_W, WIN_H))
        root.addSubview_(sidebar)

        # Logo + wordmark (below the traffic lights).
        logo_path = str(paths.bundled_resource("logo.png"))
        logo_img = NSImage.alloc().initWithContentsOfFile_(logo_path)
        if logo_img is not None:
            logo = NSImageView.alloc().initWithFrame_(NSMakeRect(16, 42, 40, 40))
            logo.setImage_(logo_img)
            logo.setImageScaling_(3)  # proportionally up or down
            logo.setWantsLayer_(True)
            logo.layer().setCornerRadius_(9.0)
            logo.layer().setMasksToBounds_(True)
            sidebar.addSubview_(logo)
        sidebar.addSubview_(
            make_label("SF SpeedRun", (64, 46, SIDEBAR_W - 70, 20), size=15.0, weight="bold")
        )
        sidebar.addSubview_(
            make_label(
                "On-device dictation", (64, 66, SIDEBAR_W - 70, 14),
                size=10.0, color=NSColor.secondaryLabelColor(),
            )
        )

        self._nav_buttons = {}
        y = 112
        for name in SECTIONS:
            btn = NSButton.alloc().initWithFrame_(NSMakeRect(12, y, SIDEBAR_W - 24, 32))
            btn.setTitle_(f"  {SECTION_TITLES[name]}")
            img = symbol_image(SECTION_SYMBOLS[name])
            if img is not None:
                btn.setImage_(img)
                btn.setImagePosition_(2)  # NSImageLeft — tints with the title
            btn.setBordered_(False)
            btn.setAlignment_(0)  # left
            btn.setWantsLayer_(True)  # _select paints the selection capsule on it
            btn.layer().setCornerRadius_(7.0)
            btn.setTarget_(self)
            btn.setAction_("navClicked:")
            btn.setTag_(SECTIONS.index(name))
            sidebar.addSubview_(btn)
            self._nav_buttons[name] = btn
            y += 38

        sidebar.addSubview_(
            make_label(
                "All audio and data\nstay on this Mac.",
                (16, WIN_H - 48, SIDEBAR_W - 32, 32), size=10.0,
                color=NSColor.tertiaryLabelColor(), wraps=True,
            )
        )

    @objc.python_method
    def _build_header(self, root):
        header = FlippedView.alloc().initWithFrame_(
            NSMakeRect(SIDEBAR_W, 0, WIN_W - SIDEBAR_W, HEADER_H)
        )
        root.addSubview_(header)
        w = WIN_W - SIDEBAR_W

        # Mock layout: big page title, shortcut reminder as its subtitle,
        # status pill top-right.
        self.section_title = make_label("Dashboard", (24, 18, 400, 34), size=26.0, weight="bold")
        header.addSubview_(self.section_title)

        self.shortcut_label = make_label(
            self.app.shortcut_summary(), (24, 58, w - 220, 18),
            size=12.5, color=NSColor.secondaryLabelColor(),
        )
        header.addSubview_(self.shortcut_label)

        self.status_pill = StatusPillView.alloc().initWithFrame_(
            NSMakeRect(w - 160, 26, 136, 26)
        )
        header.addSubview_(self.status_pill)

    # -- navigation ---------------------------------------------------------------

    def navClicked_(self, sender):
        self._select(SECTIONS[sender.tag()])

    @objc.python_method
    def _select(self, name):
        self._current = name
        for section_name, section in self.sections.items():
            section.view.setHidden_(section_name != name)
        self.section_title.setStringValue_(SECTION_TITLES[name])
        for btn_name, btn in self._nav_buttons.items():
            selected = btn_name == name
            # Mock selection: soft capsule highlight, white text — not a
            # colored label. Brand red stays reserved for data and the logo.
            btn.layer().setBackgroundColor_(
                NSColor.whiteColor().colorWithAlphaComponent_(0.10).CGColor()
                if selected else NSColor.clearColor().CGColor()
            )
            btn.setContentTintColor_(
                NSColor.labelColor() if selected else NSColor.secondaryLabelColor()
            )
            btn.setFont_(
                NSFont.systemFontOfSize_weight_(
                    13, NSFontWeightBold if selected else NSFontWeightSemibold
                )
            )
        self.sections[name].refresh()

    # -- surface used by the app -----------------------------------------------------

    @objc.python_method
    def show(self, section: str = "dashboard"):
        if section in self.sections:
            self._select(section)
        # While the dashboard is open, behave like a regular app (Outlook-style):
        # Dock icon + Cmd-Tab entry. Closing the window flips back to
        # menu-bar-only (see _WindowDelegate.windowShouldClose_).
        NSApplication.sharedApplication().setActivationPolicy_(0)  # Regular
        if self.window.isMiniaturized():
            self.window.deminiaturize_(None)  # makeKeyAndOrderFront_ won't
        self.window.makeKeyAndOrderFront_(None)
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    @objc.python_method
    def refresh_data(self):
        """A dictation landed or history changed — refresh the visible section."""
        if self.window.isVisible():
            self.sections[self._current].refresh()

    @objc.python_method
    def refresh_status(self, state: str):
        self.status_pill.setState_(state)

    @objc.python_method
    def refresh_header(self):
        self.shortcut_label.setStringValue_(self.app.shortcut_summary())
