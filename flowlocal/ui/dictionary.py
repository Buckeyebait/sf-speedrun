"""Dictionary manager: add / edit / delete / search personal corrections.

SQLite is the canonical store; every change rebuilds the active Cleaner so the
very next dictation uses it — no restart. This is post-transcription text
correction, not speech-model training.
"""
import objc
from AppKit import (
    NSAlert,
    NSButton,
    NSColor,
    NSMakeRect,
    NSObject,
    NSScrollView,
    NSSearchField,
    NSTableColumn,
    NSTableView,
    NSTextField,
    NSView,
)

from ..store import DictionaryValidationError, MAX_FIELD_LEN
from .widgets import FlippedView, make_label

MARGIN = 24


class DictionarySection(NSObject):
    def __new__(cls, app, frame):
        return cls.alloc().initWithApp_frame_(app, frame)

    def initWithApp_frame_(self, app, frame):
        self = objc.super(DictionarySection, self).init()
        if self is None:
            return None
        self.app = app
        self._entries = []
        x, y, w, h = frame
        self.view = FlippedView.alloc().initWithFrame_(NSMakeRect(x, y, w, h))
        inner_w = w - 2 * MARGIN

        self.view.addSubview_(
            make_label(
                "When SF SpeedRun hears the phrase on the left, it writes the one on "
                "the right. Changes apply to the next dictation immediately.",
                (MARGIN, 8, inner_w, 32), size=11.5, color=NSColor.secondaryLabelColor(),
                wraps=True,
            )
        )

        self.search = NSSearchField.alloc().initWithFrame_(NSMakeRect(MARGIN, 46, 260, 24))
        self.search.setPlaceholderString_("Search entries")
        self.search.setDelegate_(self)
        self.view.addSubview_(self.search)

        # -- table -----------------------------------------------------------------
        scroll = NSScrollView.alloc().initWithFrame_(
            NSMakeRect(MARGIN, 82, inner_w, h - 82 - 64)
        )
        scroll.setHasVerticalScroller_(True)
        scroll.setBorderType_(1)
        self.table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, inner_w, 100))
        for ident, title, width in [
            ("heard", "Heard as", (inner_w - 60) / 2),
            ("replacement", "Replace with", (inner_w - 60) / 2),
        ]:
            col = NSTableColumn.alloc().initWithIdentifier_(ident)
            col.setWidth_(width)
            col.headerCell().setStringValue_(title)
            self.table.addTableColumn_(col)
        self.table.setRowHeight_(24.0)
        self.table.setUsesAlternatingRowBackgroundColors_(True)
        if self.table.respondsToSelector_("setStyle:"):
            self.table.setStyle_(4)  # NSTableViewStylePlain (see dashboard.py)
        self.table.setDelegate_(self)
        self.table.setDataSource_(self)
        self.table.setDoubleAction_("editClicked:")
        self.table.setTarget_(self)
        scroll.setDocumentView_(self.table)
        self.view.addSubview_(scroll)

        self.empty_label = make_label(
            "No entries yet. Add one for a name or product the model mishears — "
            "e.g. “wispr flow” → “Wispr Flow”.",
            (MARGIN + 16, 122, inner_w - 32, 40),
            size=12.0, color=NSColor.secondaryLabelColor(), wraps=True,
        )
        self.view.addSubview_(self.empty_label)

        # -- buttons ------------------------------------------------------------------
        btn_y = h - 54
        for i, (title, action, width) in enumerate(
            [
                ("Add…", "addClicked:", 80),
                ("Edit…", "editClicked:", 80),
                ("Delete", "deleteClicked:", 80),
                ("Export JSON…", "exportClicked:", 120),
            ]
        ):
            btn = NSButton.alloc().initWithFrame_(NSMakeRect(MARGIN + i * 92, btn_y, width, 26))
            btn.setTitle_(title)
            btn.setBezelStyle_(1)
            btn.setTarget_(self)
            btn.setAction_(action)
            self.view.addSubview_(btn)
        return self

    # -- data -----------------------------------------------------------------------

    @objc.python_method
    def refresh(self):
        if self.app.store is None:
            self._entries = []
        else:
            try:
                self._entries = self.app.store.dictionary_entries(str(self.search.stringValue()))
            except Exception:
                import traceback

                traceback.print_exc()
                self._entries = []
        self.empty_label.setHidden_(bool(self._entries) or bool(str(self.search.stringValue())))
        self.table.reloadData()

    def controlTextDidChange_(self, notification):
        self.refresh()

    def numberOfRowsInTableView_(self, table):
        return len(self._entries)

    def tableView_viewForTableColumn_row_(self, table, column, row):
        if row >= len(self._entries):
            return None
        text = self._entries[row][str(column.identifier())]
        return make_label(text, (2, 3, column.width() - 4, 18), size=12.0)

    # -- actions -----------------------------------------------------------------------

    def addClicked_(self, sender):
        self._entry_dialog("Add Dictionary Entry", "", "", entry_id=None)

    def editClicked_(self, sender):
        row = self.table.selectedRow()
        if row < 0 or row >= len(self._entries):
            return
        e = self._entries[row]
        self._entry_dialog("Edit Dictionary Entry", e["heard"], e["replacement"], entry_id=e["id"])

    def deleteClicked_(self, sender):
        row = self.table.selectedRow()
        if row < 0 or row >= len(self._entries) or self.app.store is None:
            return
        e = self._entries[row]
        try:
            self.app.store.delete_entry(e["id"])
        except Exception:
            import traceback

            traceback.print_exc()
        self.app.rebuild_cleaner()
        self.refresh()

    def exportClicked_(self, sender):
        if self.app.store is None:
            return
        from AppKit import NSSavePanel

        panel = NSSavePanel.savePanel()
        panel.setNameFieldStringValue_("sfspeedrun-dictionary.json")
        if panel.runModal() == 1:  # NSModalResponseOK
            try:
                self.app.store.export_dictionary(str(panel.URL().path()))
            except Exception:
                self._error("Export failed — see the log for details.")

    # -- add/edit dialog -------------------------------------------------------------------

    @objc.python_method
    def _entry_dialog(self, title, heard, replacement, entry_id):
        if self.app.store is None:
            return
        alert = NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(
            f"Case-insensitive, whole words/phrases only, max {MAX_FIELD_LEN} characters."
        )
        alert.addButtonWithTitle_("Save")
        alert.addButtonWithTitle_("Cancel")

        accessory = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 340, 64))
        accessory.addSubview_(make_label("Heard as", (0, 40, 90, 18), size=11.0))
        heard_field = NSTextField.alloc().initWithFrame_(NSMakeRect(96, 36, 240, 24))
        heard_field.setStringValue_(heard)
        heard_field.setPlaceholderString_("e.g. a pie")
        accessory.addSubview_(heard_field)
        accessory.addSubview_(make_label("Replace with", (0, 6, 90, 18), size=11.0))
        repl_field = NSTextField.alloc().initWithFrame_(NSMakeRect(96, 2, 240, 24))
        repl_field.setStringValue_(replacement)
        repl_field.setPlaceholderString_("e.g. API")
        accessory.addSubview_(repl_field)
        alert.setAccessoryView_(accessory)
        alert.window().setInitialFirstResponder_(heard_field)

        if alert.runModal() != 1000:  # NSAlertFirstButtonReturn
            return
        try:
            if entry_id is None:
                self.app.store.add_entry(str(heard_field.stringValue()), str(repl_field.stringValue()))
            else:
                self.app.store.update_entry(
                    entry_id, str(heard_field.stringValue()), str(repl_field.stringValue())
                )
        except DictionaryValidationError as e:
            self._error(str(e))
            return
        except Exception:
            self._error("Could not save the entry — see the log for details.")
            return
        self.app.rebuild_cleaner()
        self.refresh()

    @objc.python_method
    def _error(self, message):
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Dictionary")
        alert.setInformativeText_(message)
        alert.addButtonWithTitle_("OK")
        alert.runModal()
