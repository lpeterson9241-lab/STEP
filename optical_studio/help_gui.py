"""In-app read-only help. No optical engine imports or network access."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLineEdit,
    QListWidget, QTextBrowser, QLabel, QPushButton, QSplitter, QMessageBox)
from .help_notes import load_topics, search_topics
from .theme import DIALOG_STYLE


class NotesDialog(QDialog):
    def __init__(self, parent=None, topic=None):
        super().__init__(parent)
        self.setWindowTitle('Notes & Help — Satellite Studio')
        self.resize(960, 680)
        self.setStyleSheet(DIALOG_STYLE + '''QTextBrowser {background:#152531;color:#eef6fa;
            border:1px solid #456070;padding:10px;}''')
        self.topics = load_topics()
        self.matches = []
        layout = QVBoxLayout(self)
        intro = QLabel('Offline operating guide. Search by keyword or select a topic. Your project and settings are not changed.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search notes: aspheric, STEP, wavelength, output…')
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.count = QLabel()
        layout.addWidget(self.count)
        splitter = QSplitter(Qt.Horizontal)
        self.listing = QListWidget()
        self.listing.setMinimumWidth(220)
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        splitter.addWidget(self.listing)
        splitter.addWidget(self.browser)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([280, 660])
        layout.addWidget(splitter, 1)
        bar = QHBoxLayout()
        copy = QPushButton('Copy topic text')
        close = QPushButton('Close')
        bar.addWidget(copy)
        bar.addStretch()
        bar.addWidget(close)
        layout.addLayout(bar)
        from PySide6.QtWidgets import QApplication
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.browser.toPlainText()))
        close.clicked.connect(self.accept)
        self.listing.currentRowChanged.connect(self.show_topic)
        self.search.textChanged.connect(self.filter_topics)
        self.filter_topics('')
        if topic:
            for i, entry in enumerate(self.matches):
                if entry.title.casefold().startswith(topic.casefold()):
                    self.listing.setCurrentRow(i)
                    break

    def filter_topics(self, query):
        old = self.listing.currentItem()
        previous = old.text() if old else None
        self.matches = search_topics(self.topics, query)
        self.listing.blockSignals(True)
        self.listing.clear()
        self.listing.addItems([entry.title for entry in self.matches])
        self.listing.blockSignals(False)
        self.count.setText(f'{len(self.matches)} of {len(self.topics)} topics')
        if self.matches:
            i = next((i for i, entry in enumerate(self.matches) if entry.title == previous), 0)
            self.listing.setCurrentRow(i)
            self.show_topic(i)
        else:
            self.browser.setPlainText('No matching topics. Try fewer or different keywords.')

    def show_topic(self, row):
        if 0 <= row < len(self.matches):
            self.browser.setMarkdown(self.matches[row].markdown)
            self.browser.verticalScrollBar().setValue(0)


def show_notes(parent, topic=None):
    try:
        dialog = NotesDialog(parent, topic)
    except OSError as exc:
        QMessageBox.warning(parent, 'Operating notes unavailable', str(exc))
        return
    dialog.exec()
