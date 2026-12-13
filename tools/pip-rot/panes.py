"""Two horizontal tabbed panes, with focus defining the active action context."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QSplitter, QTabWidget


class FilePanes(QSplitter):
    active_changed = Signal()
    tab_changed = Signal(object)
    close_requested = Signal(object, int)

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.groups = []
        self.active = None
        self.setChildrenCollapsible(False)
        self.setHandleWidth(8)
        self.add_pane()
        QApplication.instance().focusChanged.connect(self.focus_changed)

    def add_pane(self):
        if len(self.groups) >= 2:
            return self.groups[1]
        pane = QTabWidget()
        pane.setDocumentMode(True)
        pane.setTabsClosable(True)
        pane.setMovable(True)
        pane.setMinimumWidth(180)
        pane.tabBar().setAcceptDrops(True)
        pane.tabBar().setChangeCurrentOnDrag(True)
        pane.setStyleSheet('QTabWidget::pane { border: 0; border-top: 2px solid transparent; } '
                           'QTabWidget[activePane="true"]::pane { border-top-color: palette(highlight); }')
        pane.tabCloseRequested.connect(lambda index: self.close_requested.emit(pane, index))
        pane.currentChanged.connect(lambda _: self.tab_changed.emit(pane))
        pane.tabBarClicked.connect(lambda _: self.activate(pane))
        self.groups.append(pane)
        self.addWidget(pane)
        if self.active is None:
            self.active = pane
        self.paint_active()
        return pane

    def focus_changed(self, _old, widget):
        if widget is not None:
            for pane in self.groups:
                if widget is pane or pane.isAncestorOf(widget):
                    self.activate(pane)
                    break

    def activate(self, pane):
        if pane in self.groups and pane is not self.active:
            self.active = pane
            self.paint_active()
            self.active_changed.emit()

    def paint_active(self):
        for index, pane in enumerate(self.groups):
            active = pane is self.active
            pane.setProperty('activePane', active and len(self.groups) > 1)
            pane.setAccessibleName(('Left' if index == 0 else 'Right') + (' pane (active)' if active else ' pane'))
            pane.style().unpolish(pane)
            pane.style().polish(pane)
            pane.update()

    def owner(self, tab):
        return next((pane for pane in self.groups if pane.indexOf(tab) >= 0), None)

    def all_tabs(self):
        return [pane.widget(index) for pane in self.groups for index in range(pane.count())]

    def focus_pane(self, index):
        if 0 <= index < len(self.groups):
            self.activate(self.groups[index])
            tab = self.active.currentWidget()
            if tab is not None:
                tab.tree.setFocus()

    def remove_pane(self, pane):
        self.groups.remove(pane)
        if self.active is pane:
            self.active = self.groups[0]
        pane.setParent(None)
        pane.deleteLater()
        self.paint_active()
        self.active_changed.emit()

    @staticmethod
    def move_tab(source, index, destination):
        tab = source.widget(index)
        title, tooltip = source.tabText(index), source.tabToolTip(index)
        source.removeTab(index)
        added = destination.addTab(tab, title)
        destination.setTabToolTip(added, tooltip)

    def unsplit(self):
        if len(self.groups) == 1:
            return
        keep = self.active
        current = keep.currentWidget()
        other = next(pane for pane in self.groups if pane is not keep)
        while other.count():
            self.move_tab(other, 0, keep)
        self.remove_pane(other)
        keep.setCurrentWidget(current)
        self.focus_pane(0)

    def snapshot(self):
        return {'counts': [pane.count() for pane in self.groups],
                'active': self.groups.index(self.active),
                'tabs': [pane.currentIndex() for pane in self.groups],
                'sizes': self.sizes()}

    def restore(self, state):
        counts = state.get('counts', [])
        if len(counts) == 1 and counts[0] == len(self.all_tabs()):
            index = state.get('tabs', [0])[0]
            self.active.setCurrentIndex(max(0, min(index, self.active.count() - 1)))
            return
        if len(counts) != 2 or any(not isinstance(count, int) or count < 1 for count in counts):
            return
        if sum(counts) != len(self.all_tabs()):
            return
        left = self.groups[0]
        right = self.add_pane()
        while left.count() > counts[0]:
            self.move_tab(left, counts[0], right)
        for pane, index in zip(self.groups, state.get('tabs', [])):
            pane.setCurrentIndex(max(0, min(index, pane.count() - 1)))
        self.activate(self.groups[min(max(state.get('active', 0), 0), 1)])
        if len(state.get('sizes', [])) == 2:
            self.setSizes(state['sizes'])
