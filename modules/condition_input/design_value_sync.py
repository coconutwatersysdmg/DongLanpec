"""Synchronize the existing design table without importing the data-space app.

External changes update clean cells. Different edits to the same cell block a
save; the main application's cached page must never silently win over MySQL.
"""
from __future__ import annotations

import pymysql
from PyQt5 import sip
from PyQt5.QtCore import QObject, QRunnable, QThreadPool, QTimer, Qt, pyqtSignal
from PyQt5.QtWidgets import QApplication, QAbstractItemView, QTableWidgetItem

ID = '设计数据参数ID'
FIELDS = ('参数名称', '参数单位', '壳程数值', '管程数值')
TABLE = '产品设计活动表_设计数据表'


def text(value):
    return '' if value is None else str(value)


def rows_by_id(rows):
    result = {}
    for row in rows:
        key = text(row.get(ID))
        if not key or key in result:
            raise ValueError('设计数据记录标识缺失或重复，请重新加载条件输入。')
        result[key] = dict(row)
    return result


def read_rows(config, product):
    options = dict(config, cursorclass=pymysql.cursors.DictCursor,
                   connect_timeout=2, read_timeout=3, write_timeout=3)
    connection = pymysql.connect(**options)
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT `设计数据参数ID`,`参数名称`,`参数单位`,`壳程数值`,`管程数值` '
                           'FROM `' + TABLE + '` WHERE `产品ID`=%s', (product,))
            return rows_by_id(cursor.fetchall())
    finally:
        connection.close()


def table_rows(table):
    headers = [text(table.horizontalHeaderItem(c).data(Qt.UserRole) or table.horizontalHeaderItem(c).text())
               if table.horizontalHeaderItem(c) else '' for c in range(table.columnCount())]
    result = []
    for row in range(table.rowCount()):
        values = {}
        for col, name in enumerate(headers):
            item = table.item(row, col)
            if item is not None:
                raw = item.data(Qt.UserRole) if name in (ID, '参数名称') else None
                values[name] = text(raw if raw is not None else item.text())
        result.append(values)
    return rows_by_id(result), headers


def merge_values(baseline, local, remote):
    updates, conflicts = {}, []
    for key, row in local.items():
        if key not in baseline:
            continue
        if key not in remote:
            conflicts.append('%s：原记录已删除，请重新加载。' % row.get('参数名称', key))
            continue
        for field in FIELDS:
            if field not in row:
                continue
            old, current, latest = (text(value.get(field)) for value in (baseline[key], row, remote[key]))
            if latest == old:
                continue
            if current not in (old, latest):
                conflicts.append('%s · %s：本页=%s；原库=%s' % (row.get('参数名称', key), field, current, latest))
            else:
                updates[(key, field)] = latest
    return updates, conflicts


def merge_into_viewer(viewer, remote, *, for_save=False):
    baseline = getattr(viewer, '_design_source_values', None)
    if baseline is None:
        if for_save:
            raise ValueError('缺少设计数据加载快照，请重新打开条件输入后保存。')
        return 0
    table = viewer.tableWidget_design_data
    local, headers = table_rows(table)
    updates, conflicts = merge_values(baseline, local, remote)
    # Do not advance a conflicted cell's baseline; a later save must still reject it.
    previous = table.blockSignals(True)
    try:
        for row in range(table.rowCount()):
            id_col = headers.index(ID)
            item = table.item(row, id_col)
            key = text(item.data(Qt.UserRole) if item.data(Qt.UserRole) is not None else item.text())
            for col, field in enumerate(headers):
                if (key, field) not in updates:
                    continue
                value = updates[(key, field)]
                cell = table.item(row, col)
                if cell is None:
                    cell = QTableWidgetItem(); table.setItem(row, col, cell)
                old_name = text(local[key].get('参数名称')).replace('\n', '').replace('\r', '').strip()
                cell.setText(value); cell.setToolTip(value)
                if field == '参数名称':
                    cell.setData(Qt.UserRole, value)
                baseline[key][field] = remote[key].get(field)
                # Patch only externally updated baseline cells. Other unsaved
                # UI edits must remain dirty in the main page's original snapshot.
                snapshot = getattr(viewer, '_initial_table_snapshots', {}).get('design_data')
                if snapshot and '参数名称' in headers:
                    name_col = headers.index('参数名称')
                    patched = []
                    for original in snapshot.get('rows', []):
                        values = list(original)
                        if text(values[name_col]).replace('\n', '').replace('\r', '').strip() == old_name:
                            values[col] = value
                        patched.append(tuple(values))
                    snapshot['rows'] = sorted(patched)
    finally:
        table.blockSignals(previous)
    viewer._design_external_conflicts = conflicts
    if conflicts:
        message = '设计数据存在外部修改冲突，未覆盖任一方输入。请重新加载后编辑：\n' + '\n'.join(conflicts[:8])
        if for_save:
            raise ValueError(message)
    else:
        message = '已读取原库的最新设计数据；其他未保存输入仍保留。' if updates else ''
    if message and getattr(viewer, 'line_tip', None) is not None:
        viewer.line_tip.setText(message); viewer.line_tip.setToolTip(message)
    return len(updates)


def before_save(viewer, config):
    if getattr(viewer, 'design_data_source', '') == '设计活动库':
        viewer._design_sync_generation = getattr(viewer, '_design_sync_generation', 0) + 1
        merge_into_viewer(viewer, read_rows(config, viewer.product_id), for_save=True)


def loaded(viewer, rows):
    viewer._design_source_values = rows_by_id(rows)
    viewer._design_sync_generation = getattr(viewer, '_design_sync_generation', 0) + 1


def saved(viewer):
    viewer._design_source_values = table_rows(viewer.tableWidget_design_data)[0]
    viewer._design_sync_generation = getattr(viewer, '_design_sync_generation', 0) + 1


def check_locked_row(viewer, existing):
    key = text(existing.get(ID))
    expected = getattr(viewer, '_design_source_values', {}).get(key)
    if expected is None or any(text(existing.get(field)) != text(expected.get(field)) for field in FIELDS):
        raise ValueError('设计数据在保存期间已被外部修改，未使用旧界面覆盖，请重新读取：' + text(existing.get('参数名称')))


class _Signals(QObject):
    done = pyqtSignal(object, object)


class _Read(QRunnable):
    def __init__(self, function):
        super().__init__(); self.function = function; self.signals = _Signals()

    def run(self):
        try: self.signals.done.emit(self.function(), None)
        except Exception as exc: self.signals.done.emit(None, str(exc))


class DesignValueMonitor(QObject):
    def __init__(self, viewer, config):
        super().__init__(viewer)
        self.viewer, self.config, self.job = viewer, config, None
        self.timer = QTimer(self); self.timer.setInterval(2000); self.timer.timeout.connect(self.poll); self.timer.start()
        QApplication.instance().applicationStateChanged.connect(self.activated)

    def activated(self, state):
        if state == Qt.ApplicationActive: QTimer.singleShot(0, self.poll)

    def poll(self):
        viewer = self.viewer
        if (self.job is not None or not viewer.isVisible() or getattr(viewer, '_is_loading_data', True)
                or viewer.design_data_source != '设计活动库' or QApplication.activeModalWidget() is not None
                or viewer.tableWidget_design_data.state() == QAbstractItemView.EditingState):
            return
        product, generation = viewer.product_id, getattr(viewer, '_design_sync_generation', 0)
        self.job = _Read(lambda: read_rows(self.config, product))
        def done(rows, error):
            self.job = None
            if sip.isdeleted(viewer): return
            if product != viewer.product_id or generation != getattr(viewer, '_design_sync_generation', 0): return
            if error:
                if getattr(viewer, 'line_tip', None) is not None:
                    viewer.line_tip.setText('最新设计数据读取失败；保存前将重新核对原库。')
                return
            # An editor may have opened while the query was running.
            if (QApplication.activeModalWidget() is None
                    and viewer.tableWidget_design_data.state() != QAbstractItemView.EditingState):
                try:
                    merge_into_viewer(viewer, rows)
                except ValueError as exc:
                    if getattr(viewer, 'line_tip', None) is not None:
                        viewer.line_tip.setText('设计数据同步未完成：' + str(exc))
        self.job.signals.done.connect(done)
        QThreadPool.globalInstance().start(self.job)
