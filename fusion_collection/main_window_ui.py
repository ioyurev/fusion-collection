from __future__ import annotations

from fusion_common import (
    COLLECTION_ICON_BG,
    resolve_ui_icon,
    show_fusion_about,
    show_fusion_docs,
    show_fusion_license,
    show_fusion_logs,
)
from PySide6 import QtCore, QtGui, QtWidgets

from fusion_collection.config import APPDATA_PATH, config
from fusion_collection.plotter import LivePlotPanel
from fusion_collection.version import VERSION


def _make_selectable(label: QtWidgets.QLabel) -> QtWidgets.QLabel:
    label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class MainWindowUi(QtWidgets.QMainWindow):
    """Декларативный каркас меню и приборной панели главного окна Fusion Collection."""

    act_new: QtGui.QAction
    act_cfg: QtGui.QAction
    act_tc: QtGui.QAction
    act_cal: QtGui.QAction
    main_splitter: QtWidgets.QSplitter
    lbl_conn_status: QtWidgets.QLabel
    btn_reconnect: QtWidgets.QPushButton
    lbl_warning: QtWidgets.QLabel
    lbl_temp: QtWidgets.QLabel
    lbl_heat_rate: QtWidgets.QLabel
    lbl_t1: QtWidgets.QLabel
    lbl_t2: QtWidgets.QLabel
    lbl_dta: QtWidgets.QLabel
    lbl_out: QtWidgets.QLabel
    lbl_tc1: QtWidgets.QLabel
    lbl_tc2: QtWidgets.QLabel
    lbl_cjc: QtWidgets.QLabel
    lbl_rate: QtWidgets.QLabel
    lbl_cal_name: QtWidgets.QLabel
    lbl_cal_type: QtWidgets.QLabel
    lbl_cal_range: QtWidgets.QLabel
    lbl_cal_stats: QtWidgets.QLabel
    lbl_heat_status: QtWidgets.QLabel
    sb_speed: QtWidgets.QSpinBox
    btn_heat_on: QtWidgets.QPushButton
    btn_heat_pause: QtWidgets.QPushButton
    btn_heat_reset: QtWidgets.QPushButton
    lbl_rec_status: QtWidgets.QLabel
    lbl_sample: QtWidgets.QLabel
    lbl_file: QtWidgets.QLabel
    lbl_operator: QtWidgets.QLabel
    lbl_time: QtWidgets.QLabel
    btn_new_measurement: QtWidgets.QPushButton
    btn_rec_start: QtWidgets.QPushButton
    btn_rec_stop: QtWidgets.QPushButton
    plot_panel: LivePlotPanel

    def _setup_menubar(self) -> None:
        menubar = self.menuBar()
        menubar.clear()
        st = QtWidgets.QStyle.StandardPixmap
        ti = QtGui.QIcon.ThemeIcon

        menu_file = menubar.addMenu("Файл")
        self.act_new = QtGui.QAction(
            resolve_ui_icon(ti.DocumentNew, st.SP_FileIcon),
            "Новое измерение...",
            self,
        )
        self.act_new.setShortcut(QtGui.QKeySequence.StandardKey.New)
        menu_file.addAction(self.act_new)

        menu_settings = menubar.addMenu("Настройки")
        self.act_cfg = QtGui.QAction(
            resolve_ui_icon(ti.Computer, st.SP_ComputerIcon),
            "Конфигурация стенда...",
            self,
        )
        self.act_cfg.setShortcut(QtGui.QKeySequence("Ctrl+,"))
        self.act_tc = QtGui.QAction(
            resolve_ui_icon(ti.DocumentProperties, st.SP_FileDialogDetailedView),
            "Управление термопарами...",
            self,
        )
        self.act_cal = QtGui.QAction(
            resolve_ui_icon(ti.ToolsCheckSpelling, st.SP_DialogApplyButton),
            "Управление калибровками...",
            self,
        )
        menu_settings.addAction(self.act_cfg)
        menu_settings.addAction(self.act_tc)
        menu_settings.addAction(self.act_cal)

        menu_help = menubar.addMenu("Справка")
        act_docs = QtGui.QAction(
            resolve_ui_icon(ti.HelpFaq, st.SP_DialogHelpButton),
            "Руководство пользователя (F1)",
            self,
        )
        act_docs.setShortcut(QtGui.QKeySequence("F1"))
        act_docs.triggered.connect(
            lambda: show_fusion_docs(
                app_title="Fusion Collection",
                package_name="fusion_collection",
                icon_bg_color=COLLECTION_ICON_BG,
                parent=self,
            )
        )
        act_lic = QtGui.QAction(
            resolve_ui_icon(ti.DialogInformation, st.SP_MessageBoxInformation),
            "Лицензия GNU GPL v3.0",
            self,
        )
        act_lic.triggered.connect(
            lambda: show_fusion_license(
                app_title="Fusion Collection",
                icon_bg_color=COLLECTION_ICON_BG,
                parent=self,
            )
        )
        act_logs = QtGui.QAction(
            resolve_ui_icon(ti.EditFind, st.SP_FileDialogInfoView),
            "Журнал работы (логи) (F12)",
            self,
        )
        act_logs.setShortcut(QtGui.QKeySequence("F12"))
        act_logs.triggered.connect(
            lambda: show_fusion_logs(
                app_title="Fusion Collection",
                appdata_path=APPDATA_PATH,
                icon_bg_color=COLLECTION_ICON_BG,
                parent=self,
            )
        )
        menu_help.addAction(act_docs)
        menu_help.addAction(act_lic)
        menu_help.addAction(act_logs)
        menu_help.addSeparator()
        act_about = QtGui.QAction(
            resolve_ui_icon(ti.HelpAbout, st.SP_MessageBoxInformation),
            "О программе",
            self,
        )
        act_about.triggered.connect(
            lambda: show_fusion_about(
                app_title="Fusion Collection",
                version_str=VERSION,
                description=(
                    "Единое приложение сбора данных термического анализа "
                    "(ВТА и ДТА) и управления нагревом печи."
                ),
                repo_slug="fusion-collection",
                icon_bg_color=COLLECTION_ICON_BG,
                zenodo_doi="10.5281/zenodo.24275001",
                parent=self,
            )
        )
        menu_help.addAction(act_about)

    def _build_ui_layout(self) -> None:
        mode_title = "ВТА" if config.mode == "vta" else "ДТА"
        self.setWindowTitle(f"Fusion Collection — Режим {mode_title}")

        old_central = self.centralWidget()
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        if old_central is not None:
            old_central.deleteLater()
        root_h = QtWidgets.QHBoxLayout(central)
        root_h.setContentsMargins(6, 6, 6, 6)
        self.main_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        root_h.addWidget(self.main_splitter)

        left_container = QtWidgets.QWidget()
        left_container.setMinimumWidth(280)
        left_panel = QtWidgets.QVBoxLayout(left_container)
        left_panel.setContentsMargins(0, 0, 4, 0)

        conn_row = QtWidgets.QHBoxLayout()
        self.lbl_conn_status = QtWidgets.QLabel("Подключение...")
        self.lbl_conn_status.setStyleSheet("font-weight: bold;")
        self.btn_reconnect = QtWidgets.QPushButton("Переподключить")
        self.btn_reconnect.hide()
        conn_row.addWidget(self.lbl_conn_status, 1)
        conn_row.addWidget(self.btn_reconnect)
        left_panel.addLayout(conn_row)

        self.lbl_warning = QtWidgets.QLabel("")
        self.lbl_warning.setWordWrap(True)
        self.lbl_warning.setStyleSheet(
            "color: #9a3412; background-color: #ffedd5; "
            "border: 1px solid #fdba74; border-radius: 4px; "
            "padding: 6px; font-weight: bold;"
        )
        self.lbl_warning.hide()
        left_panel.addWidget(self.lbl_warning)

        live_group = QtWidgets.QGroupBox("Текущие показания")
        live_form = QtWidgets.QFormLayout(live_group)
        self.lbl_temp = _make_selectable(QtWidgets.QLabel("<b>0.0 °C</b>"))
        self.lbl_heat_rate = _make_selectable(QtWidgets.QLabel("+0.0 °C/мин"))
        self.lbl_t1 = _make_selectable(QtWidgets.QLabel("0.000 мВ"))
        self.lbl_t2 = _make_selectable(QtWidgets.QLabel("0.000 мВ"))
        self.lbl_dta = _make_selectable(QtWidgets.QLabel("0.000 мВ"))
        self.lbl_out = _make_selectable(QtWidgets.QLabel("0.000 В"))
        live_form.addRow("Температура:", self.lbl_temp)
        live_form.addRow("Скорость dT/dt:", self.lbl_heat_rate)
        live_form.addRow("Термопара 1:", self.lbl_t1)
        if config.mode == "dta":
            live_form.addRow("Термопара 2:", self.lbl_t2)
            live_form.addRow("Сигнал ДТА:", self.lbl_dta)
        else:
            live_form.addRow("Выход печи:", self.lbl_out)
        left_panel.addWidget(live_group)

        tract_group = QtWidgets.QGroupBox("Измерительный тракт")
        tract_form = QtWidgets.QFormLayout(tract_group)
        self.lbl_tc1 = _make_selectable(QtWidgets.QLabel(config.thermocouple_t1))
        self.lbl_tc2 = _make_selectable(QtWidgets.QLabel(config.thermocouple_t2))
        self.lbl_cjc = _make_selectable(QtWidgets.QLabel("25.0 °C (0.000 мВ)"))
        self.lbl_rate = _make_selectable(QtWidgets.QLabel("0.0 Гц"))
        tract_form.addRow("Тип термопары 1:", self.lbl_tc1)
        if config.mode == "dta":
            tract_form.addRow("Тип термопары 2:", self.lbl_tc2)
        tract_form.addRow("Холодный спай:", self.lbl_cjc)
        tract_form.addRow("Частота опроса:", self.lbl_rate)
        left_panel.addWidget(tract_group)

        cal_group = QtWidgets.QGroupBox("Калибровка температуры")
        cal_form = QtWidgets.QFormLayout(cal_group)
        self.lbl_cal_name = _make_selectable(QtWidgets.QLabel("Выключена"))
        self.lbl_cal_type = _make_selectable(QtWidgets.QLabel("—"))
        self.lbl_cal_range = _make_selectable(QtWidgets.QLabel("—"))
        self.lbl_cal_stats = _make_selectable(QtWidgets.QLabel("—"))
        self.lbl_cal_stats.setWordWrap(True)
        cal_form.addRow("Профиль:", self.lbl_cal_name)
        cal_form.addRow("Тип и реперы:", self.lbl_cal_type)
        cal_form.addRow("Диапазон:", self.lbl_cal_range)
        cal_form.addRow("Статистика:", self.lbl_cal_stats)
        left_panel.addWidget(cal_group)

        st = QtWidgets.QStyle.StandardPixmap
        ti = QtGui.QIcon.ThemeIcon
        if config.mode == "vta":
            heat_group = QtWidgets.QGroupBox("Управление нагревом (ВТА)")
            heat_layout = QtWidgets.QVBoxLayout(heat_group)
            self.lbl_heat_status = QtWidgets.QLabel("Состояние: Выключен")
            self.lbl_heat_status.setStyleSheet("font-weight: bold;")
            heat_layout.addWidget(self.lbl_heat_status)

            spd_row = QtWidgets.QHBoxLayout()
            spd_row.addWidget(QtWidgets.QLabel("Скорость (мВ/с):"))
            self.sb_speed = QtWidgets.QSpinBox()
            self.sb_speed.setRange(-100, 100)
            self.sb_speed.setValue(config.default_speed)
            spd_row.addWidget(self.sb_speed)
            heat_layout.addLayout(spd_row)

            self.btn_heat_on = QtWidgets.QPushButton(
                resolve_ui_icon(ti.MediaPlaybackStart, st.SP_MediaPlay),
                "Включить развёртку нагрева",
            )
            self.btn_heat_pause = QtWidgets.QPushButton(
                resolve_ui_icon(ti.MediaPlaybackPause, st.SP_MediaPause),
                "Пауза развёртки",
            )
            heat_layout.addWidget(self.btn_heat_on)
            heat_layout.addWidget(self.btn_heat_pause)

            sep = QtWidgets.QFrame()
            sep.setFrameShape(QtWidgets.QFrame.Shape.HLine)
            sep.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
            heat_layout.addWidget(sep)

            self.btn_heat_reset = QtWidgets.QPushButton(
                resolve_ui_icon(ti.MediaPlaybackStop, st.SP_MediaStop),
                "Сбросить выход нагрева в 0 В",
            )
            heat_layout.addWidget(self.btn_heat_reset)
            left_panel.addWidget(heat_group)

        rec_group = QtWidgets.QGroupBox("Запись измерения")
        rec_vbox = QtWidgets.QVBoxLayout(rec_group)
        self.lbl_rec_status = QtWidgets.QLabel("Статус: Мониторинг")
        self.lbl_rec_status.setStyleSheet("font-weight: bold;")
        rec_vbox.addWidget(self.lbl_rec_status)

        rec_form = QtWidgets.QFormLayout()
        self.lbl_sample = _make_selectable(QtWidgets.QLabel("—"))
        self.lbl_file = QtWidgets.QLabel("—")
        self.lbl_file.setOpenExternalLinks(False)
        self.lbl_operator = _make_selectable(QtWidgets.QLabel(config.operator))
        self.lbl_time = _make_selectable(QtWidgets.QLabel("00:00"))
        rec_form.addRow("Образец:", self.lbl_sample)
        rec_form.addRow("Файл:", self.lbl_file)
        rec_form.addRow("Оператор:", self.lbl_operator)
        rec_form.addRow("Время записи:", self.lbl_time)
        rec_vbox.addLayout(rec_form)

        self.btn_new_measurement = QtWidgets.QPushButton(
            resolve_ui_icon(ti.DocumentNew, st.SP_FileIcon),
            "Новое измерение...",
        )
        rec_vbox.addWidget(self.btn_new_measurement)

        rec_btns = QtWidgets.QHBoxLayout()
        self.btn_rec_start = QtWidgets.QPushButton(
            resolve_ui_icon(ti.MediaRecord, st.SP_MediaPlay),
            "Старт записи",
        )
        self.btn_rec_start.setToolTip(
            "Сначала нажмите «Новое измерение» для создания файла .fus"
        )
        self.btn_rec_stop = QtWidgets.QPushButton(
            resolve_ui_icon(ti.MediaPlaybackStop, st.SP_MediaStop),
            "Стоп записи",
        )
        rec_btns.addWidget(self.btn_rec_start)
        rec_btns.addStretch(1)
        rec_btns.addWidget(self.btn_rec_stop)
        rec_vbox.addLayout(rec_btns)
        left_panel.addWidget(rec_group)
        left_panel.addStretch()

        self.plot_panel = LivePlotPanel(mode=config.mode, parent=self)
        self.main_splitter.addWidget(left_container)
        self.main_splitter.addWidget(self.plot_panel)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([310, 714])
