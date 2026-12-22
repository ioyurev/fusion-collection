from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from fusion_common import (
    AdditivePolynomialCalibration,
    CalibrationType,
    Standard,
    resolve_ui_icon,
)
from PySide6 import QtCore, QtGui, QtWidgets

from fusion_collection.calibration_manager import (
    REFERENCE_STANDARDS,
    get_calibration_manager,
)
from fusion_collection.config import config
from fusion_collection.ui_helpers import (
    CALIBRATION_TYPE_LABELS,
    apply_plot_theme,
    configure_dialog_buttons,
    confirm_delete_item,
    parse_float_forgiving,
)


class CalibrationEditorDialog(QtWidgets.QDialog):
    """Окно создания и редактирования калибровки температуры по стандартным образцам."""

    def __init__(
        self,
        calibration: AdditivePolynomialCalibration | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Редактор калибровки температуры")
        self.setWindowFlag(QtCore.Qt.WindowType.WindowCloseButtonHint, False)
        self.resize(980, 560)
        self.result_calibration: AdditivePolynomialCalibration | None = None
        self._curve_color: str = "#0284C7"

        main_layout = QtWidgets.QHBoxLayout(self)
        left_col = QtWidgets.QVBoxLayout()

        form = QtWidgets.QFormLayout()
        self.le_name = QtWidgets.QLineEdit(calibration.name if calibration else "")
        self.cb_type = QtWidgets.QComboBox()
        for cal_t, cal_lbl in CALIBRATION_TYPE_LABELS.items():
            self.cb_type.addItem(cal_lbl, cal_t)
        if calibration:
            idx_t = self.cb_type.findData(calibration.calibration_type)
            if idx_t >= 0:
                self.cb_type.setCurrentIndex(idx_t)
        self.le_desc = QtWidgets.QLineEdit(
            calibration.description if calibration else ""
        )
        form.addRow("Название:", self.le_name)
        form.addRow("Тип полинома:", self.cb_type)
        form.addRow("Описание:", self.le_desc)
        left_col.addLayout(form)

        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Стандарт", "T теор (°C)", "T эксп (°C)"])
        self.table.horizontalHeader().setStretchLastSection(True)
        left_col.addWidget(self.table, 1)

        row_btns = QtWidgets.QHBoxLayout()
        self.cb_std_preset = QtWidgets.QComboBox()
        self._populate_standards_combobox()
        st = QtWidgets.QStyle.StandardPixmap
        ti = QtGui.QIcon.ThemeIcon
        btn_add = QtWidgets.QPushButton(
            resolve_ui_icon(ti.ListAdd, st.SP_FileDialogNewFolder),
            "Добавить эталон",
        )
        btn_custom = QtWidgets.QPushButton(
            resolve_ui_icon(ti.DocumentNew, st.SP_FileIcon),
            "Свой стандарт",
        )
        btn_del = QtWidgets.QPushButton(
            resolve_ui_icon(ti.ListRemove, st.SP_TrashIcon),
            "Удалить выбранный",
        )
        btn_add.clicked.connect(self._add_preset_standard)
        btn_custom.clicked.connect(self._add_custom_standard)
        btn_del.clicked.connect(self._remove_selected_rows)
        row_btns.addWidget(self.cb_std_preset, 1)
        row_btns.addWidget(btn_add)
        row_btns.addWidget(btn_custom)
        row_btns.addWidget(btn_del)
        left_col.addLayout(row_btns)

        self.lbl_formula = QtWidgets.QLabel("Tскор = Tэксп")
        left_col.addWidget(self.lbl_formula)

        self.txt_stats = QtWidgets.QTextEdit()
        self.txt_stats.setReadOnly(True)
        self.txt_stats.setMaximumHeight(130)
        left_col.addWidget(self.txt_stats)

        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Save
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        configure_dialog_buttons(box, "Сохранить", "Отмена")
        box.accepted.connect(self._on_save)
        box.rejected.connect(self.reject)
        left_col.addWidget(box)

        plot_col = QtWidgets.QVBoxLayout()
        self.plot_curve = pg.PlotWidget(title="Поправка ΔT = Tтеор − Tэксп")
        self.plot_curve.showGrid(x=True, y=True, alpha=0.3)
        self.plot_curve.setLabel("bottom", "T эксп, °C")
        self.plot_curve.setLabel("left", "Поправка ΔT, °C")
        self.plot_resid = pg.PlotWidget(title="Остатки калибровки (°C)")
        self.plot_resid.showGrid(x=True, y=True, alpha=0.3)
        self.plot_resid.setLabel("bottom", "T эксп, °C")
        self.plot_resid.setLabel("left", "Остаток, °C")
        plot_col.addWidget(self.plot_curve, 1)
        plot_col.addWidget(self.plot_resid, 1)

        main_layout.addLayout(left_col, 1)
        main_layout.addLayout(plot_col, 1)

        style_hints = QtGui.QGuiApplication.styleHints()
        style_hints.colorSchemeChanged.connect(self._apply_theme)
        self._apply_theme(style_hints.colorScheme())

        if calibration:
            for std in calibration.standards:
                self._add_standard_row(std)

        self.table.itemChanged.connect(self._recalculate_preview)
        self.cb_type.currentIndexChanged.connect(self._recalculate_preview)
        self._recalculate_preview()

    def _apply_theme(self, scheme: QtCore.Qt.ColorScheme) -> None:
        self._curve_color = apply_plot_theme(self.plot_curve, scheme)
        apply_plot_theme(self.plot_resid, scheme)

    def _populate_standards_combobox(self) -> None:
        self.cb_std_preset.clear()
        merged = {**REFERENCE_STANDARDS, **config.custom_standards}
        for std_label, std_temp in merged.items():
            self.cb_std_preset.addItem(
                f"{std_label} ({std_temp} °C)", (std_label, std_temp)
            )

    def _add_preset_standard(self) -> None:
        data = self.cb_std_preset.currentData()
        if isinstance(data, tuple) and len(data) == 2:
            name_s, temp_f = data
            self._add_standard_row(
                Standard(name=str(name_s), t_theor=float(temp_f), t_exp=float(temp_f))
            )

    def _add_custom_standard(self) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Добавить свой стандарт")
        dlg.setWindowFlag(QtCore.Qt.WindowType.WindowCloseButtonHint, False)
        form = QtWidgets.QFormLayout(dlg)
        le_name = QtWidgets.QLineEdit()
        sb_theor = QtWidgets.QDoubleSpinBox()
        sb_theor.setRange(-273.15, 4000.0)
        sb_theor.setDecimals(2)
        sb_theor.setValue(500.0)
        sb_exp = QtWidgets.QDoubleSpinBox()
        sb_exp.setRange(-273.15, 4000.0)
        sb_exp.setDecimals(2)
        sb_exp.setValue(500.0)
        chk_save = QtWidgets.QCheckBox("Сохранить в справочник эталонов")
        chk_save.setChecked(True)
        form.addRow("Название стандарта:", le_name)
        form.addRow("T теор (°C):", sb_theor)
        form.addRow("T эксп (°C):", sb_exp)
        form.addRow("", chk_save)
        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        configure_dialog_buttons(btns, "Добавить", "Отмена")
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        std_name = le_name.text().strip() or "Custom"
        t_th = float(sb_theor.value())
        t_ex = float(sb_exp.value())
        if chk_save.isChecked():
            config.custom_standards[std_name] = t_th
            config.update()
            self._populate_standards_combobox()
        self._add_standard_row(Standard(name=std_name, t_theor=t_th, t_exp=t_ex))

    def _add_standard_row(self, std: Standard) -> None:
        self.table.blockSignals(True)
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QtWidgets.QTableWidgetItem(std.name))
        self.table.setItem(row, 1, QtWidgets.QTableWidgetItem(str(std.t_theor)))
        self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(str(std.t_exp)))
        self.table.blockSignals(False)
        self._recalculate_preview()

    def _remove_selected_rows(self) -> None:
        rows = sorted({item.row() for item in self.table.selectedItems()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        self._recalculate_preview()

    def _collect_calibration(self) -> AdditivePolynomialCalibration:
        standards: list[Standard] = []
        for row in range(self.table.rowCount()):
            i0 = self.table.item(row, 0)
            i1 = self.table.item(row, 1)
            i2 = self.table.item(row, 2)
            if not (i0 and i1 and i2):
                continue
            standards.append(
                Standard(
                    name=i0.text().strip(),
                    t_theor=parse_float_forgiving(i1.text()),
                    t_exp=parse_float_forgiving(i2.text()),
                )
            )
        cal_type = CalibrationType(self.cb_type.currentData())
        return AdditivePolynomialCalibration.from_standards(
            name=self.le_name.text().strip() or "Calibration",
            standards=standards,
            calibration_type=cal_type,
            description=self.le_desc.text().strip(),
        )

    def _recalculate_preview(self) -> None:
        self.plot_curve.clear()
        self.plot_resid.clear()
        try:
            cal = self._collect_calibration()
            stats = cal.calculate_statistics()
            self.lbl_formula.setText(cal.to_formula_str())
            r2_s = f"{stats.r_squared:.4f}" if stats.r_squared is not None else "N/A"
            sec_s = f"{stats.sec:.3f} °C" if stats.sec is not None else "N/A (n ≤ p)"
            unc_s = (
                f"±{stats.expanded_uncertainty:.3f} °C"
                if stats.expanded_uncertainty is not None
                else "N/A"
            )
            rng = cal.valid_temp_range
            rng_s = f"{rng[0]:.1f} .. {rng[1]:.1f} °C" if rng else "—"  # noqa: MI001
            self.txt_stats.setPlainText(
                f"Диапазон реперов: {rng_s}\n"
                f"R²: {r2_s} | SEC: {sec_s} | U (k=2): {unc_s}\n"
                f"Макс. ошибка: {stats.max_abs_error:.3f} °C"
            )
            t_exp = np.array([s.t_exp for s in cal.standards], dtype=float)
            delta_actual = np.array(stats.delta_t_actual, dtype=float)
            self.plot_curve.plot(
                t_exp, delta_actual, pen=None, symbol="o", symbolBrush="r"
            )
            x_grid = np.linspace(
                float(t_exp.min()) - 20.0, float(t_exp.max()) + 20.0, 200
            )
            y_grid = np.asarray(cal.apply(x_grid), dtype=float) - x_grid
            self.plot_curve.plot(
                x_grid, y_grid, pen=pg.mkPen(self._curve_color, width=2)
            )
            self.plot_resid.addItem(
                pg.InfiniteLine(
                    pos=0.0,
                    angle=0,
                    pen=pg.mkPen("#94A3B8", width=1, style=QtCore.Qt.PenStyle.DashLine),
                )
            )
            self.plot_resid.plot(
                t_exp,
                np.array(stats.residuals, dtype=float),
                pen=None,
                symbol="o",
                symbolBrush="#16A34A",
            )
        except ValueError as exc:
            self.lbl_formula.setText("Недостаточно точек для расчёта")
            self.txt_stats.setPlainText(str(exc))

    def _on_save(self) -> None:
        if not self.le_name.text().strip():
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Укажите имя калибровки.")
            return
        try:
            self.result_calibration = self._collect_calibration()
            self.accept()
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Ошибка", str(exc))


class CalibrationManagerDialog(QtWidgets.QDialog):
    """Окно управления списком калибровок температуры."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Управление калибровками температуры")
        self.resize(480, 380)
        self.mgr = get_calibration_manager()

        layout = QtWidgets.QHBoxLayout(self)
        self.list_widget = QtWidgets.QListWidget()
        self.list_widget.itemDoubleClicked.connect(lambda _item: self._edit_selected())
        layout.addWidget(self.list_widget, 1)

        btn_col = QtWidgets.QVBoxLayout()
        st = QtWidgets.QStyle.StandardPixmap
        ti = QtGui.QIcon.ThemeIcon
        btn_new = QtWidgets.QPushButton(
            resolve_ui_icon(ti.ListAdd, st.SP_FileIcon), "Создать"
        )
        btn_edit = QtWidgets.QPushButton(
            resolve_ui_icon(ti.DocumentProperties, st.SP_FileDialogDetailedView),
            "Редактировать",
        )
        btn_del = QtWidgets.QPushButton(
            resolve_ui_icon(ti.EditDelete, st.SP_TrashIcon), "Удалить"
        )
        btn_imp = QtWidgets.QPushButton(
            resolve_ui_icon(ti.DocumentOpen, st.SP_DialogOpenButton), "Импорт JSON"
        )
        btn_exp = QtWidgets.QPushButton(
            resolve_ui_icon(ti.DocumentSaveAs, st.SP_DialogSaveButton), "Экспорт JSON"
        )
        btn_close = QtWidgets.QPushButton(
            resolve_ui_icon(ti.WindowClose, st.SP_DialogCloseButton), "Закрыть"
        )

        btn_new.clicked.connect(self._create_new)
        btn_edit.clicked.connect(self._edit_selected)
        btn_del.clicked.connect(self._delete_selected)
        btn_imp.clicked.connect(self._import_json)
        btn_exp.clicked.connect(self._export_json)
        btn_close.clicked.connect(self.accept)

        for b in (btn_new, btn_edit, btn_del, btn_imp, btn_exp):
            btn_col.addWidget(b)
        btn_col.addStretch()
        btn_col.addWidget(btn_close)
        layout.addLayout(btn_col)
        self._refresh()

    def _refresh(self) -> None:
        self.mgr.load_all()
        self.list_widget.clear()
        self.list_widget.addItems(self.mgr.list_names())

    def _create_new(self) -> None:
        dlg = CalibrationEditorDialog(parent=self)
        if (
            dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted
            and dlg.result_calibration
        ):
            self.mgr.save_calibration(dlg.result_calibration)
            self._refresh()

    def _edit_selected(self) -> None:
        items = self.list_widget.selectedItems()
        if not items:
            return
        first_item, *_ = items
        cal = self.mgr.load_calibration(first_item.text())
        dlg = CalibrationEditorDialog(calibration=cal, parent=self)
        if (
            dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted
            and dlg.result_calibration
        ):
            self.mgr.save_calibration(dlg.result_calibration)
            self._refresh()

    def _delete_selected(self) -> None:
        items = self.list_widget.selectedItems()
        if not items:
            return
        first_item, *_ = items
        name = first_item.text()
        if not confirm_delete_item(
            self,
            "Удаление калибровки",
            f"Удалить профиль калибровки «{name}» с диска?\nЭто действие необратимо.",
        ):
            return
        self.mgr.delete_calibration(name)
        self._refresh()

    def _import_json(self) -> None:
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(  # noqa: PU001 — Qt QFileDialog API returns (path, filter)
            self, "Импорт калибровки", config.last_cal_dir, "JSON (*.json)"
        )
        if not fname:
            return
        try:
            src = Path(fname)
            raw = json.loads(src.read_text(encoding="utf-8"))
            cal = AdditivePolynomialCalibration.model_validate(raw)
            self.mgr.save_calibration(cal)
            config.last_cal_dir = str(src.parent)
            config.update()
            self._refresh()
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка импорта", str(exc))

    def _export_json(self) -> None:
        items = self.list_widget.selectedItems()
        if not items:
            return
        first_item, *_ = items
        cal = self.mgr.load_calibration(first_item.text())
        default_out = (
            str(Path(config.last_cal_dir) / f"{cal.name}.json")
            if config.last_cal_dir
            else f"{cal.name}.json"
        )
        fname, _ = QtWidgets.QFileDialog.getSaveFileName(  # noqa: PU001 — Qt QFileDialog API returns (path, filter)
            self, "Экспорт калибровки", default_out, "JSON (*.json)"
        )
        if fname:
            dest = Path(fname)
            dest.write_text(cal.model_dump_json(indent=2), encoding="utf-8")
            config.last_cal_dir = str(dest.parent)
            config.update()
