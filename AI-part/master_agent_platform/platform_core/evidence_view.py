"""Evidence controls shared by the module editors, with explicit unavailable states."""
import json
from pathlib import Path
from PyQt5.QtCore import QObject, Qt, QUrl
from PyQt5.QtGui import QDesktopServices, QImage, QPixmap
from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLabel, QPlainTextEdit, QScrollArea, QPushButton, QToolButton
from .source_evidence import field_evidence, product_reference, resolve_document


def evidence_dialog(parent, evidence, row):
    dialog = QDialog(parent)
    dialog.setWindowTitle('产品原文参考' if evidence['kind'] == 'reference' else '字段依据')
    dialog.resize(960, 720)
    layout = QVBoxLayout(dialog)
    label = QLabel(evidence['message'])
    label.setWordWrap(True)
    label.setObjectName('evidenceMessage')
    layout.addWidget(label)
    text = QPlainTextEdit(json.dumps(dict(location=evidence, record=row), ensure_ascii=False, indent=2))
    text.setReadOnly(True)
    text.setMaximumHeight(160)
    details = QToolButton()
    details.setText('详细记录')
    details.setCheckable(True)
    details.setChecked(evidence['kind'] == 'basis')
    details.toggled.connect(text.setVisible)
    layout.addWidget(details, 0, Qt.AlignLeft)
    layout.addWidget(text)
    text.setVisible(details.isChecked())
    if evidence['kind'] in ('document', 'reference'):
        location = Path(evidence['path']).name
        if evidence.get('page'): location += f" · 文件页 {evidence['page']}"
        if evidence.get('original_page'): location += f" · 原文页 {evidence['original_page']}"
        page_label = QLabel(location)
        page_label.setObjectName('evidenceLocation')
        layout.addWidget(page_label)
        if evidence.get('snippet'):
            quote = QLabel(evidence['snippet'])
            quote.setTextFormat(Qt.PlainText)
            quote.setWordWrap(True)
            quote.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addWidget(quote)
        image = QLabel()
        image.setObjectName('evidencePreview')
        scroll = QScrollArea()
        scroll.setWidget(image)
        scroll.setAlignment(Qt.AlignCenter)
        layout.addWidget(scroll, 1)
        if Path(evidence['path']).suffix.lower() == '.pdf':
            def render(full_page=False):
                try:
                    import fitz
                    with fitz.open(evidence['path']) as document:
                        page = document[evidence['page']-1]
                        clip, scale = page.rect, 1.1
                        if evidence.get('bbox'):
                            mark = fitz.Rect(evidence['bbox'])
                            page.draw_rect(mark + (-1, -1, 1, 1), color=(.9, .12, .2), width=1.2)
                            if not full_page:
                                clip &= mark + (-130, -55, 130, 55)
                                scale = min(3.0, 830 / clip.width, 580 / clip.height)
                        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
                        frame = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                        image.setPixmap(QPixmap.fromImage(frame))
                        image.adjustSize()
                except (OSError, ValueError, RuntimeError) as exc:
                    image.setText('该记录页预览失败：'+str(exc))
                    image.adjustSize()
            if evidence.get('bbox'):
                whole_page = QToolButton()
                whole_page.setText('查看整页')
                whole_page.setCheckable(True)
                whole_page.toggled.connect(render)
                layout.addWidget(whole_page, 0, Qt.AlignLeft)
            render()
        else: image.setText('已记录文件来源；无页内预览。')
        if evidence.get('warning'): layout.addWidget(QLabel(evidence['warning']))
        button = QPushButton('外部打开此文件（不保证跳页）')
        button.setObjectName('openEvidenceFile')
        def open_file():
            fresh = resolve_document(dict(sources=[dict(path=evidence['path'], sha256=evidence['sha256'])]),
                dict(source_path=evidence['path'], page=evidence['page']))
            if fresh['kind'] == 'document': QDesktopServices.openUrl(QUrl.fromLocalFile(fresh['path']))
            else: label.setText(fresh['message']); button.setEnabled(False)
        button.clicked.connect(open_file)
        layout.addWidget(button)
    return dialog


class EvidenceActions(QObject):
    def __init__(self, parent, button, reference_button, selected, get_data):
        super().__init__(parent)
        self.button, self.reference_button = button, reference_button
        self.selected, self.get_data = selected, get_data
        button.clicked.connect(self.show_field)
        reference_button.clicked.connect(self.show_reference)

    def refresh(self, *args):
        row, changed = self.selected()
        data = self.get_data()
        evidence = field_evidence(data, row, changed, verify=False)
        available = evidence['kind'] in ('basis', 'document')
        self.button.setEnabled(available)
        self.button.setText('查看形成依据' if evidence['kind'] == 'basis' else '查看抽取依据' if available else '暂无字段依据')
        self.button.setToolTip(evidence['message'])
        reference = product_reference(data, verify=False)
        self.reference_button.setToolTip(reference['message'])
        self.reference_button.setEnabled(reference['kind'] == 'reference')

    def bind_table(self, table):
        table.currentCellChanged.connect(self.refresh)
        table.itemChanged.connect(self.refresh)
        if hasattr(table, 'rows_refreshed'): table.rows_refreshed.connect(self.refresh)

    def show_field(self):
        row, changed = self.selected()
        evidence = field_evidence(self.get_data(), row, changed)
        evidence_dialog(self.parent(), evidence, row).exec_()

    def show_reference(self):
        evidence = product_reference(self.get_data())
        evidence_dialog(self.parent(), evidence, {}).exec_()
