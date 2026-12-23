from __future__ import annotations

from fusion_common import (
    AdditivePolynomialCalibration,
    CalibrationSpec,
    IdentityCalibration,
    SensorSpec,
    make_vr_thermocouple,
    make_xa_thermocouple,
)
from loguru import logger as log
from PySide6 import QtCore, QtGui, QtWidgets

from fusion_collection import session_controller as sessions
from fusion_collection.acquisition import AcquisitionLoop, LiveSample
from fusion_collection.calibration_dialogs import CalibrationManagerDialog
from fusion_collection.calibration_manager import (
    get_calibration_manager,
    get_thermocouple_manager,
)
from fusion_collection.config import CONFIG_PATH, config
from fusion_collection.dialogs import (
    ConfigDialog,
    ModuleConfigWarningDialog,
)
from fusion_collection.hardware import HardwareManager
from fusion_collection.main_window_ui import MainWindowUi
from fusion_collection.session import MeasurementSession
from fusion_collection.thermocouple_dialogs import ThermocoupleManagerDialog
from fusion_collection.ui_helpers import CALIBRATION_TYPE_LABELS
from fusion_collection.version import VERSION


def _format_mm_ss(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


_OPEN_TC_ERROR_HTML = '<span style="color: #d35400;"><b>Ошибка</b></span>'


def format_open_tc_warning(open_tc_1: bool, open_tc_2: bool) -> str:
    """Формирует канальный текст предупреждения об обрыве термопары без вывода ЭДС."""
    if open_tc_1 and open_tc_2:
        return "⚠ ВНИМАНИЕ: Обрыв цепи термопар (Канал 1 и Канал 2)!"
    if open_tc_1:
        return "⚠ ВНИМАНИЕ: Обрыв цепи термопары (Канал 1)!"
    if open_tc_2:
        return "⚠ ВНИМАНИЕ: Обрыв цепи термопары (Канал 2)!"
    return ""


class MainWindow(MainWindowUi):
    """Главное окно Fusion Collection с постоянным мониторингом в реальном времени."""

    def __init__(self) -> None:
        super().__init__()
        self.resize(1024, 680)
        log.bind(
            version=VERSION,
            config_path=str(CONFIG_PATH),
            **config.model_dump(mode="json"),
        ).info("Fusion Collection MainWindow initialized")
        self.hardware = HardwareManager()
        self.acq_loop = AcquisitionLoop(self.hardware, parent=self)
        self.session: MeasurementSession = self._create_monitoring_session()

        self._setup_menubar()
        self._build_ui()
        self.acq_loop.sample_ready.connect(self._on_live_sample)
        self.acq_loop.error_occurred.connect(self._on_loop_error)
        self._startup_timer = QtCore.QTimer(self)
        self._startup_timer.setSingleShot(True)
        self._startup_timer.setInterval(50)
        self._startup_timer.timeout.connect(self._startup_sequence)
        self._startup_timer.start()

    def _resolve_sensor(self, name: str, fallback: SensorSpec) -> SensorSpec:
        mgr = get_thermocouple_manager()
        try:
            return mgr.load_sensor(name)
        except KeyError:
            log.bind(requested_sensor=name, fallback_sensor=fallback.name).warning(
                "Configured thermocouple profile not found, using default ГОСТ profile"
            )
            return fallback

    def _resolve_active_calibration(self) -> CalibrationSpec:
        if not config.calibration_enabled or not config.last_selected_calibration:
            return IdentityCalibration()
        try:
            return get_calibration_manager().load_calibration(
                config.last_selected_calibration
            )
        except (KeyError, OSError, ValueError) as exc:
            log.bind(
                calibration=config.last_selected_calibration, error=str(exc)
            ).warning("Failed to load active calibration, disabling calibration")
            return IdentityCalibration()

    def _create_monitoring_session(
        self,
        sample: str = "—",
        operator: str = "",
        comment: str = "",
        sample_mass_mg: float | None = None,
        crucible: str = "",
        atmosphere: str = "",
    ) -> MeasurementSession:
        tc1 = self._resolve_sensor(config.thermocouple_t1, make_vr_thermocouple())
        tc2 = self._resolve_sensor(config.thermocouple_t2, make_xa_thermocouple())
        cal = self._resolve_active_calibration()
        return MeasurementSession(
            mode=config.mode,
            sample=sample,
            operator=operator or config.operator,
            comment=comment,
            sample_mass_mg=sample_mass_mg,
            crucible=crucible,
            atmosphere=atmosphere,
            sensor_t1=tc1,
            sensor_t2=tc2,
            calibration_t1=cal,
        )

    def _setup_menubar(self) -> None:
        super()._setup_menubar()
        self.act_new.triggered.connect(self._start_new_measurement_dialog)
        self.act_cfg.triggered.connect(self._open_config_dialog)
        self.act_tc.triggered.connect(self._open_tc_manager)
        self.act_cal.triggered.connect(self._open_cal_manager)

    def _build_ui(self) -> None:
        self._build_ui_layout()
        self.lbl_tc1.setText(
            self.session.sensor_t1.display_short_name
            if self.session.sensor_t1
            else config.thermocouple_t1
        )
        self.lbl_tc2.setText(
            self.session.sensor_t2.display_short_name
            if self.session.sensor_t2
            else config.thermocouple_t2
        )
        self._update_calibration_labels()
        self.lbl_sample.setText(
            f"<b>{self.session.sample}</b>"
            if self.session.reserved_path is not None
            else "—"
        )
        self.lbl_operator.setText(self.session.operator or config.operator)
        self.lbl_file.linkActivated.connect(self._open_reserved_file_folder)
        self._update_file_link_label()
        self.btn_reconnect.clicked.connect(self._connect_and_start_monitoring)
        self.btn_new_measurement.clicked.connect(self._start_new_measurement_dialog)
        self.btn_rec_start.setEnabled(
            self.session.reserved_path is not None
            and not self.session.recording_enabled
        )
        self.btn_rec_stop.setEnabled(self.session.recording_enabled)
        self.btn_rec_start.clicked.connect(self._on_start_recording_clicked)
        self.btn_rec_stop.clicked.connect(self._on_stop_recording_clicked)
        if config.mode == "vta":
            self.sb_speed.valueChanged.connect(self.acq_loop.heater.set_speed)
            self.btn_heat_on.clicked.connect(self._start_heater_ramp)
            self.btn_heat_pause.clicked.connect(self._pause_heater_ramp)
            self.btn_heat_reset.clicked.connect(self._reset_heater)
            self._refresh_heater_status()
        self._refresh_recording_status()
        self._sync_connection_banner()

    def _update_calibration_labels(self) -> None:
        cal = self.session.calibration_t1
        if isinstance(cal, AdditivePolynomialCalibration):
            self.lbl_cal_name.setText(f"<b>{cal.name or 'Без имени'}</b>")
            type_label = CALIBRATION_TYPE_LABELS.get(
                cal.calibration_type, str(cal.calibration_type)
            )
            self.lbl_cal_type.setText(f"{type_label} ({len(cal.standards)} реп.)")
            rng = cal.valid_temp_range
            self.lbl_cal_range.setText(
                f"{rng[0]:.1f} .. {rng[1]:.1f} °C" if rng else "—"  # noqa: MI001
            )
            try:
                st = cal.calculate_statistics()
                r2_s = f"{st.r_squared:.4f}" if st.r_squared is not None else "N/A"
                sec_s = f"{st.sec:.2f} °C" if st.sec is not None else "N/A"
                unc_s = (
                    f"±{st.expanded_uncertainty:.2f} °C"
                    if st.expanded_uncertainty is not None
                    else "N/A"
                )
                self.lbl_cal_stats.setText(f"R²={r2_s} | SEC={sec_s} | U={unc_s}")
            except ValueError:
                self.lbl_cal_stats.setText("—")
        else:
            self.lbl_cal_name.setText("Выключена")
            self.lbl_cal_type.setText("—")
            self.lbl_cal_range.setText("—")
            self.lbl_cal_stats.setText("—")

    def _update_file_link_label(self) -> None:
        p = self.session.reserved_path
        if p is not None:
            self.lbl_file.setText(f'<a href="#open">{p.name}</a>')
            self.lbl_file.setToolTip(f"Открыть папку с файлом:\n{p.resolve()}")
        else:
            self.lbl_file.setText("—")
            self.lbl_file.setToolTip("")

    def _open_reserved_file_folder(self, _link: str) -> None:
        p = self.session.reserved_path
        if p is not None:
            QtGui.QDesktopServices.openUrl(
                QtCore.QUrl.fromLocalFile(str(p.resolve().parent))
            )

    def _refresh_heater_status(self) -> None:
        if config.mode != "vta":
            return
        heater = self.acq_loop.heater
        if heater.enabled:
            self.lbl_heat_status.setText("Состояние: ● Развёртка активна")
            self.lbl_heat_status.setStyleSheet("color: #15803d; font-weight: bold;")
        elif heater.output_v > 0.0:
            self.lbl_heat_status.setText(
                f"Состояние: Пауза (удержание {heater.output_v:.3f} В)"
            )
            self.lbl_heat_status.setStyleSheet("color: #b45309; font-weight: bold;")
        else:
            self.lbl_heat_status.setText("Состояние: Выключен (0.000 В)")
            self.lbl_heat_status.setStyleSheet("font-weight: bold;")

    def _refresh_recording_status(self) -> None:
        if self.session.recording_enabled:
            pts = len(self.session.time_list)
            self.lbl_rec_status.setText(f"Статус: ● Идёт запись ({pts} т.)")
            self.lbl_rec_status.setStyleSheet("color: #dc2626; font-weight: bold;")
        elif self.session.reserved_path is not None:
            self.lbl_rec_status.setText("Статус: Готово к записи")
            self.lbl_rec_status.setStyleSheet("color: #0284c7; font-weight: bold;")
        else:
            self.lbl_rec_status.setText("Статус: Мониторинг")
            self.lbl_rec_status.setStyleSheet("font-weight: bold;")

    def _sync_connection_banner(self) -> None:
        if config.is_test_mode:
            self.lbl_conn_status.setText("Режим: Тестовая эмуляция")
            self.lbl_conn_status.setStyleSheet("color: #0284c7; font-weight: bold;")
            self.btn_reconnect.hide()
        elif self.hardware.connected:
            self.lbl_conn_status.setText(f"Подключено: {config.comport}")
            self.lbl_conn_status.setStyleSheet("color: #15803d; font-weight: bold;")
            self.btn_reconnect.hide()
        else:
            self.lbl_conn_status.setText("Нет связи с модулями ADAM")
            self.lbl_conn_status.setStyleSheet("color: #dc2626; font-weight: bold;")
            self.btn_reconnect.show()

    def _start_heater_ramp(self) -> None:
        self.acq_loop.heater.set_enabled(True)
        self._refresh_heater_status()

    def _pause_heater_ramp(self) -> None:
        self.acq_loop.heater.set_enabled(False)
        self._refresh_heater_status()

    def _reset_heater(self) -> None:
        heater = self.acq_loop.heater
        if heater.enabled or heater.output_v > 0.0:
            box = QtWidgets.QMessageBox(self)
            box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
            box.setWindowTitle("Сброс выхода нагрева")
            box.setText(
                f"Сбросить управляющее напряжение нагревателя с {heater.output_v:.3f} В "
                "в 0 В (безопасный минимум +0.001 В)?"
            )
            btn_reset = box.addButton(
                "Сбросить в 0 В",
                QtWidgets.QMessageBox.ButtonRole.DestructiveRole,
            )
            btn_cancel = box.addButton(
                "Отмена", QtWidgets.QMessageBox.ButtonRole.RejectRole
            )
            box.setDefaultButton(btn_cancel)
            box.exec()
            if box.clickedButton() != btn_reset:
                return
        heater.set_enabled(False)
        heater.reset()
        self._refresh_heater_status()

    def _startup_sequence(self) -> None:
        self._check_pending_recovery()
        self._connect_and_start_monitoring()

    def _check_pending_recovery(self) -> None:
        sessions.check_pending_recovery(self)

    def _connect_and_start_monitoring(self) -> None:
        self.acq_loop.stop_monitoring()
        if not self.hardware.connect_and_discover(mode=config.mode):
            self._sync_connection_banner()
            QtWidgets.QMessageBox.warning(
                self,
                "Оборудование не найдено",
                "Не удалось обнаружить модули ADAM на доступных COM-портах. "
                "Проверьте питание модулей или включите тестовый режим в настройках.",
            )
            return
        self._sync_connection_banner()

        try:
            mismatches = self.hardware.inspect_configurations(mode=config.mode)
        except Exception as exc:  # noqa: BLE001
            log.opt(exception=True).bind(
                mode=str(config.mode), error=repr(exc)
            ).warning("Configuration inspection failed")
            mismatches = []

        if mismatches:
            dlg = ModuleConfigWarningDialog(mismatches, parent=self)
            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                QtWidgets.QApplication.setOverrideCursor(
                    QtCore.Qt.CursorShape.WaitCursor
                )
                try:
                    self.hardware.apply_reconfiguration(mismatches)
                finally:
                    QtWidgets.QApplication.restoreOverrideCursor()

        self.acq_loop.start_monitoring()

    @QtCore.Slot(object)
    def _on_live_sample(self, sample: LiveSample) -> None:
        pt = self.session.append_sample(sample)
        self.lbl_rate.setText(f"{sample.sampling_rate_hz:.1f} Гц")
        self.lbl_cjc.setText(
            f"{sample.cjc_temp_c:.1f} °C ({self.session.cjc_t1.e_cold:.3f} мВ)"
        )
        if sample.open_tc_1:
            self.lbl_t1.setText(_OPEN_TC_ERROR_HTML)
            self.lbl_temp.setText(_OPEN_TC_ERROR_HTML)
            self.lbl_heat_rate.setText(_OPEN_TC_ERROR_HTML)
        else:
            self.lbl_t1.setText(f"{sample.emf_1_mv:.3f} мВ")
            self.lbl_temp.setText(f"<b>{pt.temp_1_c:.1f} °C</b>")
            self.lbl_heat_rate.setText(f"{pt.heating_rate_c_min:+.1f} °C/мин")

        if config.mode == "vta":
            self.lbl_out.setText(f"{sample.heater_output_v:.3f} В")
        else:
            self.lbl_t2.setText(
                _OPEN_TC_ERROR_HTML if sample.open_tc_2 else f"{sample.emf_2_mv:.3f} мВ"
            )
            self.lbl_dta.setText(
                _OPEN_TC_ERROR_HTML
                if (sample.open_tc_1 or sample.open_tc_2)
                else f"{pt.dta_mv:.3f} мВ"
            )

        warn_text = format_open_tc_warning(sample.open_tc_1, sample.open_tc_2)
        if warn_text:
            self.lbl_warning.setText(warn_text)
            self.lbl_warning.show()
        else:
            self.lbl_warning.hide()

        if self.session.recording_enabled:
            self.lbl_time.setText(_format_mm_ss(pt.rel_time_s))
            self._refresh_recording_status()

        self.plot_panel.append_point(
            timestamp=sample.timestamp,
            emf_1_mv=sample.emf_1_mv,
            temp_1_c=pt.temp_1_c,
            emf_2_mv=sample.emf_2_mv,
            heater_output_v=sample.heater_output_v,
        )

    @QtCore.Slot(str)
    def _on_loop_error(self, msg: str) -> None:
        self.lbl_warning.setText(f"⚠ Ошибка опроса: {msg}")
        self.lbl_warning.show()

    def _confirm_discard_or_save(self) -> bool:
        return sessions.confirm_discard_or_save(self)

    def _start_new_measurement_dialog(self) -> None:
        sessions.start_new_measurement_dialog(self)

    def _on_start_recording_clicked(self) -> None:
        sessions.start_recording_clicked(self)

    def _on_stop_recording_clicked(self) -> None:
        sessions.stop_recording_clicked(self)

    def _open_config_dialog(self) -> None:
        if not self._confirm_discard_or_save():
            return
        prev_mode = config.mode
        dlg = ConfigDialog(parent=self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            log.bind(
                prev_mode=str(prev_mode),
                **config.model_dump(mode="json"),
            ).info("Updated stand configuration from Settings dialog")
            self.session = self._create_monitoring_session(
                sample=self.session.sample,
                operator=config.operator,
                comment=self.session.comment,
            )
            if config.mode != prev_mode:
                self._build_ui()
            else:
                self.lbl_tc1.setText(
                    self.session.sensor_t1.display_short_name
                    if self.session.sensor_t1
                    else config.thermocouple_t1
                )
                self.lbl_tc2.setText(
                    self.session.sensor_t2.display_short_name
                    if self.session.sensor_t2
                    else config.thermocouple_t2
                )
                self._update_calibration_labels()
                self.lbl_operator.setText(self.session.operator)
                self.plot_panel.apply_antialias(config.antialias)
            self._connect_and_start_monitoring()

    def _open_tc_manager(self) -> None:
        ThermocoupleManagerDialog(parent=self).exec()

    def _open_cal_manager(self) -> None:
        CalibrationManagerDialog(parent=self).exec()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if not self._confirm_discard_or_save():
            event.ignore()
            return
        self._startup_timer.stop()
        self.session.release_unused_reservation()
        self.acq_loop.stop_monitoring()
        self.hardware.bus.close()
        super().closeEvent(event)
