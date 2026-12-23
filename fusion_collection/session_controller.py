from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger as log
from PySide6 import QtWidgets

from fusion_collection.config import config
from fusion_collection.dialogs import NewMeasurementDialog, prompt_recover_session
from fusion_collection.recovery import find_pending_sessions, prune_invalid_sessions

if TYPE_CHECKING:
    from fusion_collection.main_window import MainWindow


def check_pending_recovery(win: MainWindow) -> None:
    active_dir = win.session.active_staging_dir
    prune_invalid_sessions(active_dir=active_dir)
    for item in find_pending_sessions(active_dir=active_dir):
        prompt_recover_session(win, item)


def confirm_discard_or_save(win: MainWindow) -> bool:
    if not win.session.has_unsaved_data:
        return True
    ans = QtWidgets.QMessageBox.question(
        win,
        "Несохранённое измерение",
        "В текущей сессии есть несохранённые данные измерения.\n"
        "Сохранить их в файл .fus перед продолжением?",
        QtWidgets.QMessageBox.StandardButton.Save
        | QtWidgets.QMessageBox.StandardButton.Discard
        | QtWidgets.QMessageBox.StandardButton.Cancel,
        QtWidgets.QMessageBox.StandardButton.Save,
    )
    if ans == QtWidgets.QMessageBox.StandardButton.Cancel:
        return False
    if ans == QtWidgets.QMessageBox.StandardButton.Save:
        win.session.stop_recording()
        save_recorded_session(win)
        return not win.session.has_unsaved_data
    if ans == QtWidgets.QMessageBox.StandardButton.Discard:
        win.session.discard_recording()
    return True


def start_new_measurement_dialog(win: MainWindow) -> None:
    if not confirm_discard_or_save(win):
        return
    dlg = NewMeasurementDialog(parent=win)
    if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return
    win.session.release_unused_reservation()
    mass_val = float(dlg.sb_mass.value())
    win.session = win._create_monitoring_session(  # noqa: SLF001
        sample=dlg.le_sample.text().strip(),
        operator=dlg.le_operator.text().strip(),
        comment=dlg.txt_comment.toPlainText().strip(),
        sample_mass_mg=mass_val if mass_val > 0.0 else None,
        crucible=dlg.le_crucible.text().strip(),
        atmosphere=dlg.le_atmosphere.text().strip(),
    )
    target_path = Path(dlg.le_filepath.text().strip())
    try:
        win.session.reserve_file(target_path)
    except OSError as exc:
        log.opt(exception=True).bind(path=str(target_path), error=repr(exc)).error(
            "Failed to reserve measurement file (.fus)"
        )
        QtWidgets.QMessageBox.critical(
            win,
            "Ошибка резервирования файла",
            f"Не удалось создать и заблокировать файл '{target_path}':\n{exc}",
        )
        return
    log.bind(
        mode=str(win.session.mode),
        sample=win.session.sample,
        operator=win.session.operator,
        sample_mass_mg=win.session.sample_mass_mg,
        crucible=win.session.crucible,
        atmosphere=win.session.atmosphere,
        sensor_t1=(win.session.sensor_t1.name if win.session.sensor_t1 else None),
        sensor_t2=(win.session.sensor_t2.name if win.session.sensor_t2 else None),
        calibration=(
            win.session.calibration_t1.name if win.session.calibration_t1 else None
        ),
        reserved_path=str(target_path),
        comment=win.session.comment,
    ).info("Created and reserved new measurement session (.fus)")
    win.lbl_sample.setText(f"<b>{win.session.sample}</b>")
    win._update_file_link_label()  # noqa: SLF001
    win.lbl_operator.setText(win.session.operator)
    win._update_calibration_labels()  # noqa: SLF001
    win.lbl_time.setText("00:00")
    win.plot_panel.clear()
    win.plot_panel.set_recording_active(False)
    win.btn_rec_start.setEnabled(True)
    win.btn_rec_stop.setEnabled(False)
    win._refresh_recording_status()  # noqa: SLF001


def start_recording_clicked(win: MainWindow) -> None:
    if win.session.reserved_path is None:
        return
    try:
        cjc_val = win.acq_loop.refresh_cjc_once()
        win.session.update_cjc(cjc_val)
    except Exception as exc:  # noqa: BLE001
        log.opt(exception=True).bind(error=repr(exc)).error(
            "Aborting measurement recording start due to CJC read failure"
        )
        QtWidgets.QMessageBox.critical(
            win,
            "Ошибка измерения холодного спая (CJC)",
            f"Не удалось считать температуру холодного спая ($AA3):\n{exc}\n\n"
            "Запись измерения отменена.",
        )
        return
    win.plot_panel.clear()
    win.plot_panel.set_recording_active(True)
    win.session.start_recording()
    log.bind(
        mode=str(win.session.mode),
        sample=win.session.sample,
        reserved_path=str(win.session.reserved_path),
        cjc_temp_c=win.session.cjc_t1.temperature,
        e_cold_mv=win.session.cjc_t1.e_cold,
    ).info("Started measurement recording")
    win.btn_rec_start.setEnabled(False)
    win.btn_rec_stop.setEnabled(True)
    win._refresh_recording_status()  # noqa: SLF001


def stop_recording_clicked(win: MainWindow) -> None:
    if not win.session.recording_enabled:
        return
    pts = len(win.session.time_list)
    if pts > 0:
        box = QtWidgets.QMessageBox(win)
        box.setIcon(QtWidgets.QMessageBox.Icon.Question)
        box.setWindowTitle("Завершение записи измерения")
        box.setText(
            f"Остановить запись образца «{win.session.sample}» "
            f"(записано {pts} точек, {win.lbl_time.text()}) и сохранить файл .fus?"
        )
        btn_stop = box.addButton(
            "Остановить и сохранить",
            QtWidgets.QMessageBox.ButtonRole.AcceptRole,
        )
        btn_keep = box.addButton(
            "Продолжить запись",
            QtWidgets.QMessageBox.ButtonRole.RejectRole,
        )
        box.setDefaultButton(btn_keep)
        box.exec()
        if box.clickedButton() != btn_stop:
            return
    win.session.stop_recording()
    dur_s = 0.0
    if win.session.time_list:
        *_, dur_s = win.session.time_list
    log.bind(
        mode=str(win.session.mode),
        sample=win.session.sample,
        points=len(win.session.time_list),
        duration_sec=dur_s,
    ).info("Stopped measurement recording")
    win.plot_panel.set_recording_active(False)
    win.btn_rec_start.setEnabled(False)
    win.btn_rec_stop.setEnabled(False)
    win._refresh_recording_status()  # noqa: SLF001
    save_recorded_session(win, notify_user=True)


def save_recorded_session(win: MainWindow, notify_user: bool = False) -> None:
    if not win.session.time_list:
        if notify_user:
            QtWidgets.QMessageBox.warning(
                win,
                "Запись остановлена",
                "Запись остановлена, но ни одной точки не было накоплено.",
            )
        return
    if win.session.recording_enabled:
        win.session.stop_recording()
        win.plot_panel.set_recording_active(False)
        win.btn_rec_stop.setEnabled(False)
    try:
        locked_saved = win.session.finalize_locked_file()
        if locked_saved is not None:
            dur_s = 0.0
            if win.session.time_list:
                *_, dur_s = win.session.time_list
            log.bind(
                path=str(locked_saved),
                sample=win.session.sample,
                points=len(win.session.time_list),
                duration_sec=dur_s,
            ).info("Saved measurement file (.fus)")
            config.last_save_measurement_index += 1
            config.last_save_dir = locked_saved.parent
            config.update()
            if notify_user:
                QtWidgets.QMessageBox.information(
                    win,
                    "Измерение сохранено",
                    f"Запись завершена.\nДанные успешно сохранены в файл:\n{locked_saved}",
                )
    except (OSError, ValueError) as exc:
        log.opt(exception=True).bind(
            path=str(win.session.reserved_path), error=repr(exc)
        ).error("Failed to save measurement")
        if notify_user:
            QtWidgets.QMessageBox.critical(
                win,
                "Ошибка сохранения измерения",
                f"Не удалось сохранить данные измерения в файл:\n{exc}",
            )
