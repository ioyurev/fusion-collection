from __future__ import annotations

from typing import TYPE_CHECKING

from fusion_common import CalibrationType
from PySide6 import QtCore, QtWidgets

from fusion_collection.config import StandMode

if TYPE_CHECKING:
    import pyqtgraph as pg

STAND_MODE_LABELS: dict[StandMode, str] = {
    StandMode.VTA: "ВТА (визуально-термический анализ)",
    StandMode.DTA: "ДТА (дифференциальный термический анализ)",
}

CALIBRATION_TYPE_LABELS: dict[CalibrationType, str] = {
    CalibrationType.OFFSET: "Смещение (постоянная поправка)",
    CalibrationType.LINEAR: "Линейная",
    CalibrationType.QUADRATIC: "Квадратичная",
    CalibrationType.PIECEWISE: "Кусочно-линейная",
}


def configure_dialog_buttons(
    box: QtWidgets.QDialogButtonBox,
    accept_text: str = "Сохранить",
    reject_text: str = "Отмена",
) -> None:
    """Локализует стандартные кнопки Ok/Save/Cancel в QDialogButtonBox глагольными метками."""
    for std_btn in (
        QtWidgets.QDialogButtonBox.StandardButton.Ok,
        QtWidgets.QDialogButtonBox.StandardButton.Save,
    ):
        btn = box.button(std_btn)
        if btn is not None:
            btn.setText(accept_text)
    cancel_btn = box.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
    if cancel_btn is not None:
        cancel_btn.setText(reject_text)


def parse_float_forgiving(raw: str) -> float:
    """Принимает число с десятичной запятой или точкой и убирает лишние пробелы."""
    cleaned = raw.strip().replace(" ", "").replace("\u00a0", "").replace(",", ".")
    if not cleaned:
        raise ValueError("Пустое числовое поле")
    try:
        return float(cleaned)
    except ValueError as exc:
        raise ValueError(f"Некорректное число: «{raw.strip()}»") from exc


def apply_plot_theme(
    plot_widget: pg.PlotWidget,
    scheme: QtCore.Qt.ColorScheme,
) -> str:
    """Адаптирует фон и оси PyQtGraph к светлой/тёмной теме и возвращает контрастный цвет линии."""
    is_dark = scheme == QtCore.Qt.ColorScheme.Dark
    bg_hex = "#0F172A" if is_dark else "#FFFFFF"
    fg_hex = "#CBD5E1" if is_dark else "#1E293B"
    plot_widget.setBackground(bg_hex)
    p_item = plot_widget.getPlotItem()
    if p_item is not None:
        for ax_name in ("bottom", "left"):
            ax = p_item.getAxis(ax_name)
            ax.setPen(fg_hex)
            ax.setTextPen(fg_hex)
    return "#38BDF8" if is_dark else "#0284C7"


def confirm_delete_item(
    parent: QtWidgets.QWidget,
    title: str,
    message: str,
) -> bool:
    """Запрашивает явное подтверждение необратимого удаления с глагольной кнопкой."""
    box = QtWidgets.QMessageBox(parent)
    box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
    box.setWindowTitle(title)
    box.setText(message)
    btn_del = box.addButton("Удалить", QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
    btn_cancel = box.addButton("Отмена", QtWidgets.QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(btn_cancel)
    box.exec()
    return box.clickedButton() == btn_del
