from pathlib import Path
import pytest
from optical_studio.help_notes import load_topics, search_topics, NOTES_PATH


def test_bundled_guide_and_root_copy():
    topics = load_topics()
    assert len(topics) >= 10
    assert len(set(t.title for t in topics)) == len(topics)
    assert all(t.markdown.startswith('## ' + t.title) for t in topics)
    assert (NOTES_PATH.parent.parent / 'OPERATING_NOTES.md').read_bytes() == NOTES_PATH.read_bytes()
    for prefix in ('Optical path', 'Native imaging settings', 'Sweep Studio'):
        assert any(t.title.startswith(prefix) for t in topics)


def test_search_and_no_matches():
    topics = load_topics()
    matches = search_topics(topics, 'ASPHERIC coefficients')
    assert any(t.title.startswith('Optical prescriptions') for t in matches)
    assert not search_topics(topics, 'nonexistentkeyword123')
    assert search_topics(topics, '  ') == topics


def test_fenced_headings_not_split(tmp_path):
    path = tmp_path / 'guide.md'
    path.write_text('# Guide\n## First\n```\n## example\n```\n## Second\nText', encoding='utf-8')
    topics = load_topics(path)
    assert [t.title for t in topics] == ['First', 'Second']
    assert '## example' in topics[0].markdown


def test_qt_notes_search_and_context():
    import os
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from optical_studio.help_gui import NotesDialog
    app = QApplication.instance() or QApplication([])
    dlg = NotesDialog(topic='Sweep Studio')
    assert 'Sweep Studio' in dlg.listing.currentItem().text()
    dlg.search.setText('aspheric coefficients')
    app.processEvents()
    assert dlg.listing.count() > 0
    dlg.search.setText('nonexistentkeyword123')
    app.processEvents()
    assert dlg.listing.count() == 0
    assert 'No matching topics' in dlg.browser.toPlainText()
    dlg.search.clear()
    assert dlg.listing.count() == len(dlg.topics)
    dlg.close()
