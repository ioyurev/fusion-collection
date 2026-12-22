from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from fusion_common import FUS_EXT_FILTER, resolve_ui_icon
from loguru import logger as log
from PySide6 import QtCore, QtGui, QtWidgets

from fusion_collection.calibration_manager import (
    get_calibration_manager,
    get_thermocouple_manager,
)
from fusion_collection.config import StandMode, config
from fusion_collection.hardware import ModuleConfigMismatch, get_serial_ports
from fusion_collection.recovery import pack_staging_dir_to_fus, remove_staging_dir
from fusion_collection.ui_helpers import STAND_MODE_LABELS, configure_dialog_buttons

if TYPE_CHECKING:
    from fusion_collection.recovery import PendingSession


class ModuleConfigWarningDialog(QtWidgets.QDialog):
    """Окно предупреждения при несоответствии конфигурации модулей ADAM требованиям программы."""

    def __init__(
        self,
        mismatches: list[ModuleConfigMismatch],
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.mismatches = mismatches
        self.setWindowTitle("Несоответствие конфигурации модулей ADAM")
        self.setWindowFlag(QtCore.Qt.WindowType.WindowCloseButtonHint, False)
        self.resize(680, 480)

        layout = QtWidgets.QVBoxLayout(self)
        header = QtWidgets.QLabel(
            "<b>Внимание!</b> Текущая конфигурация подключённых модулей ADAM "
            "не соответствует требованиям для корректной работы программы:"
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        text_box = QtWidgets.QTextEdit()
        text_box.setReadOnly(True)
        blocks: list[str] = []
        for item in mismatches:
            issues_str = "\n".join(f"  ⚠ {iss}" for iss in item.issues)
            blocks.append(
                f"=== {item.module_label} ===\n"
                f"Обнаруженные расхождения:\n{issues_str}\n\n"
                f"[Текущая конфигурация в модуле]\n{item.current_summary}\n\n"
                f"[Требуемая конфигурация программы]\n{item.expected_summary}\n"
            )
        text_box.setPlainText("\n" + ("-" * 60 + "\n").join(blocks))
        layout.addWidget(text_box, 1)

        prompt = QtWidgets.QLabel(
            "Применить требуемую конфигурацию к указанным модулям сейчас? "
            "(Для модулей ADAM-4011 перенастройка занимает ~7 секунд)."
        )
        prompt.setWordWrap(True)
        layout.addWidget(prompt)

        btns = QtWidgets.QDialogButtonBox()
        self.btn_apply = btns.addButton(
            "Применить требуемую конфигурацию",
            QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole,
        )
        btns.addButton(
            "Оставить без изменений",
            QtWidgets.QDialogButtonBox.ButtonRole.RejectRole,
        )
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)


class ConfigDialog(QtWidgets.QDialog):
    """Окно настройки стенда (выбор режима ВТА/ДТА, COM-порта, адресов ADAM и термопар)."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Конфигурация установки")
        self.setWindowFlag(QtCore.Qt.WindowType.WindowCloseButtonHint, False)
        self.resize(520, 390)
        tc_names = get_thermocouple_manager().list_names()

        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self.cb_mode = QtWidgets.QComboBox()
        for m_val, m_lbl in STAND_MODE_LABELS.items():
            self.cb_mode.addItem(m_lbl, m_val)
        idx_m = self.cb_mode.findData(config.mode)
        if idx_m >= 0:
            self.cb_mode.setCurrentIndex(idx_m)

        self.le_instrument = QtWidgets.QLineEdit(config.instrument)
        self.le_instrument.setPlaceholderText("не указано")

        self.cb_port = QtWidgets.QComboBox()
        ports = get_serial_ports()
        if config.comport not in ports:
            ports.insert(0, config.comport)
        self.cb_port.addItems(ports)
        self.cb_port.setCurrentText(config.comport)

        self.sb_addr_t1 = QtWidgets.QSpinBox()
        self.sb_addr_t1.setRange(0, 255)
        self.sb_addr_t1.setValue(config.adam4011_t1_address)

        self.sb_addr_t2 = QtWidgets.QSpinBox()
        self.sb_addr_t2.setRange(0, 255)
        self.sb_addr_t2.setValue(config.adam4011_t2_address)

        self.sb_addr_ao = QtWidgets.QSpinBox()
        self.sb_addr_ao.setRange(0, 255)
        self.sb_addr_ao.setValue(config.adam4021_address)

        self.cb_tc1 = QtWidgets.QComboBox()
        self.cb_tc1.addItems(tc_names)
        self.cb_tc1.setCurrentText(config.thermocouple_t1)

        self.cb_tc2 = QtWidgets.QComboBox()
        self.cb_tc2.addItems(tc_names)
        self.cb_tc2.setCurrentText(config.thermocouple_t2)

        self.sb_speed = QtWidgets.QSpinBox()
        self.sb_speed.setRange(-100, 100)
        self.sb_speed.setValue(config.default_speed)

        self.chk_antialias = QtWidgets.QCheckBox(
            "Сглаживание линий графиков (антиалиазинг)"
        )
        self.chk_antialias.setChecked(config.antialias)

        self.chk_test = QtWidgets.QCheckBox("Тестовый режим (эмуляция без приборов)")
        self.chk_test.setChecked(config.is_test_mode)

        form.addRow("Режим стенда:", self.cb_mode)
        form.addRow("Название прибора / установки:", self.le_instrument)
        form.addRow("COM-порт:", self.cb_port)
        form.addRow("Адрес ADAM-4011 (Канал 1):", self.sb_addr_t1)
        form.addRow("Адрес ADAM-4011 (Канал 2, ДТА):", self.sb_addr_t2)
        form.addRow("Адрес ADAM-4021 (ЦАП печи, ВТА):", self.sb_addr_ao)
        form.addRow("Термопара канала 1:", self.cb_tc1)
        form.addRow("Термопара канала 2 (ДТА):", self.cb_tc2)
        form.addRow("Скорость нагрева по умолч. (мВ/с):", self.sb_speed)
        form.addRow("", self.chk_antialias)
        form.addRow("", self.chk_test)
        layout.addLayout(form)

        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        configure_dialog_buttons(box, "Сохранить", "Отмена")
        box.accepted.connect(self._apply)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

        self._on_mode_changed()
        self.cb_mode.currentIndexChanged.connect(self._on_mode_changed)

    def _on_mode_changed(self, _index: int = 0) -> None:
        is_vta = self.cb_mode.currentData() == StandMode.VTA
        self.sb_addr_ao.setEnabled(is_vta)
        self.sb_speed.setEnabled(is_vta)
        self.sb_addr_t2.setEnabled(not is_vta)
        self.cb_tc2.setEnabled(not is_vta)

    def _apply(self) -> None:
        config.mode = StandMode(self.cb_mode.currentData())
        config.instrument = self.le_instrument.text().strip()
        config.comport = self.cb_port.currentText().strip() or "COM1"
        config.adam4011_t1_address = int(self.sb_addr_t1.value())
        config.adam4011_t2_address = int(self.sb_addr_t2.value())
        config.adam4021_address = int(self.sb_addr_ao.value())
        config.thermocouple_t1 = self.cb_tc1.currentText()
        config.thermocouple_t2 = self.cb_tc2.currentText()
        config.default_speed = int(self.sb_speed.value())
        config.antialias = self.chk_antialias.isChecked()
        config.is_test_mode = self.chk_test.isChecked()
        config.update()
        self.accept()


class NewMeasurementDialog(QtWidgets.QDialog):
    """Диалог параметров новой сессии записи измерения (с паспортом SCRAM/ICTAC)."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Новое измерение")
        self.setWindowFlag(QtCore.Qt.WindowType.WindowCloseButtonHint, False)
        self.resize(480, 390)

        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self._save_dir = (
            Path(config.last_save_dir)
            if Path(config.last_save_dir).is_dir()
            else Path.cwd()
        )
        self.le_operator = QtWidgets.QLineEdit(config.operator)
        self.le_sample = QtWidgets.QLineEdit()
        self.le_sample.setPlaceholderText("обязательное поле")

        file_row = QtWidgets.QHBoxLayout()
        self.le_filepath = QtWidgets.QLineEdit()
        self.le_filepath.setPlaceholderText(
            "обязательное поле — укажите путь или нажмите «Обзор»"
        )
        btn_browse = QtWidgets.QPushButton(
            resolve_ui_icon(
                QtGui.QIcon.ThemeIcon.FolderOpen,
                QtWidgets.QStyle.StandardPixmap.SP_DirOpenIcon,
            ),
            "Обзор",
        )
        btn_browse.clicked.connect(self._browse_file)
        file_row.addWidget(self.le_filepath, 1)
        file_row.addWidget(btn_browse)

        self.sb_mass = QtWidgets.QDoubleSpinBox()
        self.sb_mass.setRange(0.0, 100000.0)
        self.sb_mass.setDecimals(2)
        self.sb_mass.setSpecialValueText("не указана")
        self.sb_mass.setSuffix(" мг")

        self.le_crucible = QtWidgets.QLineEdit(config.crucible)
        self.le_crucible.setPlaceholderText("например: Pt, Al2O3, кварц")
        self.le_atmosphere = QtWidgets.QLineEdit(config.atmosphere)
        self.le_atmosphere.setPlaceholderText("например: Ar, вакуум, воздух")

        self.chk_cal = QtWidgets.QCheckBox("Применять калибровку температуры")
        self.chk_cal.setChecked(config.calibration_enabled)

        self.cb_cal = QtWidgets.QComboBox()
        cal_names = get_calibration_manager().list_names()
        self.cb_cal.addItems(cal_names)
        if config.last_selected_calibration:
            self.cb_cal.setCurrentText(config.last_selected_calibration)
        if not cal_names:
            self.chk_cal.setChecked(False)
            self.chk_cal.setEnabled(False)
            self.chk_cal.setToolTip(
                "Нет сохранённых профилей — создайте калибровку в «Настройки → Управление калибровками»"
            )
        self.cb_cal.setEnabled(self.chk_cal.isChecked() and bool(cal_names))
        self.chk_cal.toggled.connect(self.cb_cal.setEnabled)

        self.txt_comment = QtWidgets.QPlainTextEdit()
        self.txt_comment.setMaximumHeight(70)

        form.addRow("Оператор:", self.le_operator)
        form.addRow("Образец *:", self.le_sample)
        form.addRow("Файл .fus *:", file_row)
        form.addRow("Масса образца:", self.sb_mass)
        form.addRow("Тигель:", self.le_crucible)
        form.addRow("Атмосфера:", self.le_atmosphere)
        form.addRow("", self.chk_cal)
        form.addRow("Калибровка:", self.cb_cal)
        form.addRow("Примечание:", self.txt_comment)
        layout.addLayout(form)

        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        configure_dialog_buttons(box, "Создать", "Отмена")
        box.accepted.connect(self._on_accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def _suggest_path(self, sample_text: str) -> Path:
        safe_smp = "".join(
            ch if (ch.isalnum() or ch in (" ", "-", "_")) else "_" for ch in sample_text
        ).strip()
        fname = f"{config.last_save_measurement_index:03d}_{safe_smp or 'sample'}.fus"
        return self._save_dir / fname

    def _browse_file(self) -> None:
        smp = self.le_sample.text().strip() or "sample"
        default_p = self.le_filepath.text().strip() or str(self._suggest_path(smp))
        fname, _ = QtWidgets.QFileDialog.getSaveFileName(  # noqa: PU001 — Qt QFileDialog API returns (path, filter)
            self, "Выбрать файл нового измерения (.fus)", default_p, FUS_EXT_FILTER
        )
        if fname:
            out = Path(fname)
            if out.suffix.lower() != ".fus":
                out = out.with_suffix(".fus")
            self._save_dir = out.parent
            self.le_filepath.setText(str(out))

    def _on_accept(self) -> None:
        if not self.le_sample.text().strip():
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Укажите название образца.")
            return
        if not self.le_filepath.text().strip():
            QtWidgets.QMessageBox.warning(
                self, "Ошибка", "Укажите путь к создаваемому файлу .fus."
            )
            return
        out_p = Path(self.le_filepath.text().strip())
        if out_p.suffix.lower() != ".fus":
            out_p = out_p.with_suffix(".fus")
            self.le_filepath.setText(str(out_p))
        config.last_save_dir = out_p.parent
        config.operator = self.le_operator.text().strip()
        config.crucible = self.le_crucible.text().strip()
        config.atmosphere = self.le_atmosphere.text().strip()
        config.calibration_enabled = self.chk_cal.isChecked()
        if self.chk_cal.isChecked():
            config.last_selected_calibration = self.cb_cal.currentText()
        config.update()
        self.accept()


def prompt_recover_session(
    parent: QtWidgets.QWidget,
    pending: PendingSession,
) -> None:
    """Показывает диалог восстановления незавершённой записи измерения из AppData."""
    box = QtWidgets.QMessageBox(parent)
    box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
    box.setWindowTitle("Незавершённая запись измерения")
    target_str = str(pending.target_path) if pending.target_path else "не указан"
    box.setText(
        "Обнаружена незавершённая запись измерения после предыдущего сеанса:\n"
        f"• Образец: {pending.sample or '—'}\n"
        f"• Оператор: {pending.operator or '—'}\n"
        f"• Записано точек: {pending.row_count}\n"
        f"• Целевой файл: {target_str}\n\n"
        "Восстановить данные и сохранить их в файл .fus?"
    )
    btn_recover = box.addButton(
        "Восстановить в .fus",
        QtWidgets.QMessageBox.ButtonRole.AcceptRole,
    )
    btn_delete = box.addButton(
        "Удалить запись",
        QtWidgets.QMessageBox.ButtonRole.DestructiveRole,
    )
    box.addButton(
        "Отложить",
        QtWidgets.QMessageBox.ButtonRole.RejectRole,
    )
    box.exec()
    clicked = box.clickedButton()

    if clicked == btn_delete:
        log.bind(
            staging_dir=str(pending.staging_dir),
            sample=pending.sample,
            rows=pending.row_count,
        ).info("User deleted pending recovery session")
        remove_staging_dir(
            pending.staging_dir,
            remove_empty_target_stub=True,
            target_path=pending.target_path,
        )
        return

    if clicked != btn_recover:
        return

    dest = pending.target_path
    need_prompt = (
        dest is None
        or not dest.parent.is_dir()
        or (dest.is_file() and dest.stat().st_size > 1)
    )
    if need_prompt:
        suggested = str(
            dest
            if dest is not None and dest.parent.is_dir()
            else (config.last_save_dir / f"{pending.sample or 'recovered'}.fus")
        )
        fname, _ = QtWidgets.QFileDialog.getSaveFileName(  # noqa: PU001 — Qt QFileDialog API returns (path, filter)
            parent,
            "Сохранить восстановленное измерение (.fus)",
            suggested,
            FUS_EXT_FILTER,
        )
        if not fname:
            return
        dest = Path(fname)
        if dest.suffix.lower() != ".fus":
            dest = dest.with_suffix(".fus")

    assert dest is not None  # noqa: S101 — сужение типа Optional для mypy
    try:
        pack_staging_dir_to_fus(pending.staging_dir, dest)
    except (OSError, ValueError) as exc:
        log.opt(exception=True).bind(
            staging_dir=str(pending.staging_dir),
            target=str(dest),
            error=repr(exc),
        ).error("Failed to recover pending session to .fus")
        QtWidgets.QMessageBox.critical(
            parent,
            "Ошибка восстановления",
            f"Не удалось восстановить измерение в файл '{dest}':\n{exc}",
        )
        return

    log.bind(
        staging_dir=str(pending.staging_dir),
        target=str(dest),
        sample=pending.sample,
        rows=pending.row_count,
    ).info("Recovered interrupted measurement to .fus")
    remove_staging_dir(pending.staging_dir)
    QtWidgets.QMessageBox.information(
        parent,
        "Измерение восстановлено",
        f"Данные успешно восстановлены и сохранены в файл:\n{dest}",
    )
