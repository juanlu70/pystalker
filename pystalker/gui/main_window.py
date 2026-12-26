"""
PyStalker - Main Window
Porting of Qtstalker to Python/PyQt6
"""
from pathlib import Path
import pandas as pd
import numpy as np
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QTabWidget, QMenuBar, QMenu, QToolBar, QStatusBar, QProgressBar,
    QMessageBox, QFileDialog, QComboBox, QLabel, QDialog, QInputDialog,
    QDialogButtonBox, QApplication, QDateEdit, QPushButton, QDoubleSpinBox
)
from PyQt6.QtCore import Qt, QSize, QThread, pyqtSignal, QByteArray, QTimer, QSettings, QDate
from PyQt6.QtGui import QAction, QIcon

from .navigator import AssetNavigator
from .chart_view import ChartView, OverlayLine
from .chart_tab import ChartTabWidget
from ..core.data import BarData, ChartAssets
from ..core.providers import DataManager
from ..core.database import Database
from ..core.indicators import IndicatorManager, Indicator

ICONS_DIR = Path(__file__).parent.parent.parent / 'assets'

def load_icon(name: str) -> QIcon:
    xpm_path = ICONS_DIR / f'{name}.xpm'
    if xpm_path.exists():
        return QIcon(str(xpm_path))
    return QIcon()

class DownloadThread(QThread):
    finished = pyqtSignal(object, str)
    error = pyqtSignal(str)
    
    def __init__(self, data_manager, symbol, interval='1d'):
        super().__init__()
        self.data_manager = data_manager
        self.symbol = symbol
        self.interval = interval
    
    def run(self):
        try:
            bar_data, source = self.data_manager.fetch_symbol(self.symbol, interval=self.interval)
            self.finished.emit(bar_data, source)
        except Exception as e:
            self.error.emit(str(e))


class DownloadDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Downloading...")
        self.setFixedSize(300, 120)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowCloseButtonHint)
        
        layout = QVBoxLayout(self)
        
        self.label = QLabel("Initializing download...")
        layout.addWidget(self.label)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)
        layout.addWidget(self.progress_bar)
        
        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.button_box.rejected.connect(self.on_cancel)
        layout.addWidget(self.button_box)
        
        self.cancelled = False
    
    def set_symbol(self, symbol):
        self.label.setText(f"Downloading {symbol}...")
    
    def on_cancel(self):
        self.cancelled = True
        self.reject()


class PyStalkerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        
        self.assets = ChartAssets()
        self.data_manager = DataManager()
        self.database = Database()
        self.current_symbol = None
        self.indicator_dialog = None
        self._channel_scanner_dialog = None
        self._supertrend_dialog = None
        self._operations_dialog = None
        
        self.setWindowTitle("PyStalker - Stock Charting Tool")
        self.setMinimumSize(1024, 768)
        
        settings = QSettings("PyStalker", "PyStalker")
        geometry = settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        else:
            self.setWindowState(Qt.WindowState.WindowMaximized)
        
        self.init_ui()
        self.load_saved_symbols()
        
        QTimer.singleShot(100, self.restore_session_lazy)
    
    def restore_session_lazy(self):
        self.statusBar().showMessage("Loading session...")
        progress = QProgressBar(self)
        progress.setRange(0, 0)
        progress.setTextVisible(False)
        self.statusBar().addPermanentWidget(progress)
        
        QApplication.processEvents()
        
        settings = self.database.load_settings()
        
        bull_color = settings.get('bull_color', '#55aaff')
        bear_color = settings.get('bear_color', '#ef5350')
        
        main_splitter_state = settings.get('main_splitter_state')
        if main_splitter_state:
            self.main_splitter.restoreState(QByteArray.fromBase64(main_splitter_state.encode()))
        
        open_tabs, current_tab = self.database.load_session()
        
        total = len(open_tabs)
        if total > 0:
            # THE SAVED ORDER IS THE USER'S OWN SORT (the dragged tabs):
            # the current tab still loads first (the fast startup), and
            # every other tab inserts AT ITS SAVED POSITION - the ones
            # that belong before the current push it to its own saved
            # place as they insert, so the restart reopens the tabs
            # exactly where the user left them
            saved_index = {sym: i for i, sym in enumerate(open_tabs)}
            first = (current_tab if current_tab in saved_index
                     else open_tabs[0])
            
            # Load and show the current (first) tab immediately
            symbol = first
            self.statusBar().showMessage(f"Loading {symbol}...")
            QApplication.processEvents()
            
            cached_data = self.database.load_bars(symbol)
            if cached_data:
                self.assets.add_asset(symbol, cached_data)
                self.load_chart(symbol, from_session_restore=True, bull_color=bull_color, bear_color=bear_color)
            
            tab = self.chart_tabs.tabs.get(symbol)
            splitter_state = settings.get(f'splitter_state_{symbol}')
            if splitter_state and tab:
                tab.splitter.restoreState(QByteArray.fromBase64(splitter_state.encode()))
            
            progress.setRange(0, total)
            progress.setValue(1)
            
            # Load remaining tabs one at a time via deferred events,
            # each at its saved position
            background_tabs = [s for s in open_tabs if s != first]
            self._bg_queue = [(sym, saved_index[sym], bull_color, bear_color, settings) for sym in background_tabs]
            self._bg_progress = progress
            self._bg_total = total
            self._bg_index = 0
            if self._bg_queue:
                QTimer.singleShot(0, self._load_next_bg_tab)
            else:
                self._finish_bg_loading()
        else:
            self.statusBar().removeWidget(progress)
            self.statusBar().showMessage("Ready", 2000)
    
    def _load_next_bg_tab(self):
        if not self._bg_queue:
            self._finish_bg_loading()
            return
        
        symbol, tab_index, bull_color, bear_color, settings = self._bg_queue.pop(0)
        self._bg_index += 1
        
        self.statusBar().showMessage(f"Loading {symbol}...")
        
        cached_data = self.database.load_bars(symbol)
        if cached_data:
            self.assets.add_asset(symbol, cached_data)
            self.load_chart(symbol, from_session_restore=True, bull_color=bull_color, bear_color=bear_color, set_current=False, index=tab_index)
        
        tab = self.chart_tabs.tabs.get(symbol)
        if tab:
            tab.hide()
        
        splitter_state = settings.get(f'splitter_state_{symbol}')
        if splitter_state and tab:
            tab.splitter.restoreState(QByteArray.fromBase64(splitter_state.encode()))
        
        self._bg_progress.setValue(self._bg_index + 1)
        
        if self._bg_queue:
            QTimer.singleShot(0, self._load_next_bg_tab)
        else:
            self._finish_bg_loading()
    
    def _finish_bg_loading(self):
        self.statusBar().removeWidget(self._bg_progress)
        self.statusBar().showMessage("Ready", 2000)
        settings = QSettings("PyStalker", "PyStalker")
        state = settings.value("windowState")
        if state:
            self.restoreState(state)
    
    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter = main_splitter
        main_layout.addWidget(main_splitter)
        
        self.navigator = AssetNavigator()
        self.navigator.setMinimumWidth(200)
        self.navigator.setMaximumWidth(400)
        self.navigator.asset_selected.connect(self.on_asset_selected)
        self.navigator.spread_selected.connect(self.on_spread_selected)
        self.navigator.spread_removed.connect(self.on_spread_removed)
        self.navigator.overlap_selected.connect(self.on_overlap_selected)
        self.navigator.overlap_removed.connect(self.on_overlap_removed)
        self.navigator.asset_removed.connect(self.on_asset_removed)
        self.navigator.copy_graph.connect(self.on_copy_graph)
        self.navigator.rename_graph.connect(self.on_rename_graph)
        main_splitter.addWidget(self.navigator)
        
        self.chart_tabs = ChartTabWidget()
        self.chart_tabs.chart_closed.connect(self.on_chart_closed)
        self.chart_tabs.colors_changed_global.connect(self.on_colors_changed_global)
        self.chart_tabs.current_changed.connect(self.on_chart_tab_changed)
        self.chart_tabs.indicatorPanelDoubleClicked.connect(self.on_indicator_panel_double_clicked)
        # a dragged tab sorts the graphs to the user's taste - the
        # session saves immediately, so the sorting survives restarts
        self.chart_tabs.tab_moved.connect(self.save_session)
        main_splitter.addWidget(self.chart_tabs)
        
        main_splitter.setSizes([250, 750])
        
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumHeight(20)
        self.progress_bar.hide()
        self.status_bar.addPermanentWidget(self.progress_bar)
        
        self.status_bar.showMessage("Ready")
        
        self.init_menubar()
        self.init_toolbar()
    
    def init_menubar(self):
        menubar = self.menuBar()
        
        file_menu = menubar.addMenu("&File")
        
        download_yahoo = QAction(load_icon('download'), "Download from Yahoo...", self)
        download_yahoo.setShortcut("Ctrl+D")
        download_yahoo.triggered.connect(self.on_open_chart)
        file_menu.addAction(download_yahoo)
        
        update_all_action = QAction(load_icon('update_data'), "Update All Stock Data", self)
        update_all_action.setShortcut("Ctrl+U")
        update_all_action.triggered.connect(self.on_update_all)
        file_menu.addAction(update_all_action)
        
        import_csv = QAction(load_icon('import'), "Import CSV...", self)
        import_csv.triggered.connect(self.on_import_csv)
        file_menu.addAction(import_csv)
        
        phemex_symbol_action = QAction("Download Phemex Symbol...", self)
        phemex_symbol_action.triggered.connect(self.on_phemex_symbol_picker)
        file_menu.addAction(phemex_symbol_action)
        
        file_menu.addSeparator()
        
        create_spread_action = QAction("Create Spread...", self)
        create_spread_action.triggered.connect(self.on_create_spread)
        file_menu.addAction(create_spread_action)
        
        create_overlap_action = QAction("Asset Overlap...", self)
        create_overlap_action.triggered.connect(self.on_create_overlap)
        file_menu.addAction(create_overlap_action)
        
        file_menu.addSeparator()
        
        exit_action = QAction(load_icon('stop'), "E&xit", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        chart_menu = menubar.addMenu("&Chart Style")
        
        self.chart_style_group = None
        self.chart_style_actions = {}
        for style, label in [('candlestick', 'Candlestick'), ('line', 'Line (Close)'), ('heikin_ashi', 'Heikin Ashi')]:
            action = QAction(label, self)
            action.setCheckable(True)
            action.setData(style)
            action.triggered.connect(lambda checked, s=style: self.on_chart_style(s))
            chart_menu.addAction(action)
            self.chart_style_actions[style] = action
        self.chart_style_actions['candlestick'].setChecked(True)
        
        indicator_menu = menubar.addMenu("&Indicators")
        
        add_indicator_action = QAction(load_icon('indicator'), "Add Indicator...", self)
        add_indicator_action.setShortcut("Ctrl+I")
        add_indicator_action.triggered.connect(self.on_add_indicator)
        indicator_menu.addAction(add_indicator_action)
        
        edit_indicators_action = QAction("Edit Indicators...", self)
        edit_indicators_action.setShortcut("Ctrl+E")
        edit_indicators_action.triggered.connect(self.on_edit_indicators)
        indicator_menu.addAction(edit_indicators_action)
        
        clear_indicators_action = QAction("Clear All Indicators", self)
        clear_indicators_action.triggered.connect(self.on_clear_indicators)
        indicator_menu.addAction(clear_indicators_action)
        
        draw_menu = menubar.addMenu("&Draw")
        
        trendline_action = QAction("Draw Trendline", self)
        trendline_action.setShortcut("T")
        trendline_action.triggered.connect(self.on_draw_trendline)
        draw_menu.addAction(trendline_action)
        
        hline_action = QAction("Draw Horizontal Line", self)
        hline_action.triggered.connect(self.on_draw_hline)
        draw_menu.addAction(hline_action)
        
        vline_action = QAction("Draw Vertical Line", self)
        vline_action.triggered.connect(self.on_draw_vline)
        draw_menu.addAction(vline_action)
        
        asc_channel_action = QAction("Draw Ascending Channel", self)
        asc_channel_action.triggered.connect(self.on_draw_asc_channel)
        draw_menu.addAction(asc_channel_action)
        
        desc_channel_action = QAction("Draw Descending Channel", self)
        desc_channel_action.triggered.connect(self.on_draw_desc_channel)
        draw_menu.addAction(desc_channel_action)
        
        draw_menu.addSeparator()
        
        auto_channel_action = QAction("Automatic Channel", self)
        auto_channel_action.triggered.connect(self.on_automatic_channel)
        draw_menu.addAction(auto_channel_action)
        
        auto_sr_action = QAction("Automatic S-R", self)
        auto_sr_action.triggered.connect(self.on_automatic_sr)
        draw_menu.addAction(auto_sr_action)
        
        draw_menu.addSeparator()
        
        clear_trendlines_action = QAction("Clear Drawings", self)
        clear_trendlines_action.triggered.connect(self.on_clear_drawings)
        draw_menu.addAction(clear_trendlines_action)
        
        edit_drawings_action = QAction("Edit Drawings...", self)
        edit_drawings_action.triggered.connect(self.on_edit_drawings)
        draw_menu.addAction(edit_drawings_action)
        
        snap_menu = draw_menu.addMenu("Snap Mode")
        
        snap_none_action = QAction("None", self)
        snap_none_action.triggered.connect(lambda: self.set_snap_mode(None))
        snap_menu.addAction(snap_none_action)
        
        snap_open_action = QAction("Open", self)
        snap_open_action.triggered.connect(lambda: self.set_snap_mode('open'))
        snap_menu.addAction(snap_open_action)
        
        snap_high_action = QAction("High", self)
        snap_high_action.triggered.connect(lambda: self.set_snap_mode('high'))
        snap_menu.addAction(snap_high_action)
        
        snap_low_action = QAction("Low", self)
        snap_low_action.triggered.connect(lambda: self.set_snap_mode('low'))
        snap_menu.addAction(snap_low_action)
        
        snap_close_action = QAction("Close", self)
        snap_close_action.triggered.connect(lambda: self.set_snap_mode('close'))
        snap_menu.addAction(snap_close_action)
        
        trading_menu = menubar.addMenu("&Trading")
        
        channel_scanner_action = QAction("Channel Scanner", self)
        channel_scanner_action.triggered.connect(self.on_channel_scanner)
        trading_menu.addAction(channel_scanner_action)

        supertrend_action = QAction("Supertrend", self)
        supertrend_action.triggered.connect(self.on_supertrend)
        trading_menu.addAction(supertrend_action)
        operations_action = QAction("Operations", self)
        operations_action.triggered.connect(self.on_operations)
        trading_menu.addAction(operations_action)
        
        view_menu = menubar.addMenu("&View")
        
        timeframe_menu = view_menu.addMenu("Timeframe")
        
        timeframes = ['1m', '5m', '10m', '15m', '30m', '1h', '1d', '1wk', '1mo']
        for tf in timeframes:
            action = QAction(tf, self)
            action.triggered.connect(lambda checked, t=tf: self.on_timeframe_changed(t))
            timeframe_menu.addAction(action)
        
        zoom_menu = view_menu.addMenu("Zoom")
        
        zoom_in_action = QAction("Zoom In", self)
        zoom_in_action.setShortcut("+")
        zoom_in_action.triggered.connect(self.zoom_in)
        zoom_menu.addAction(zoom_in_action)
        
        zoom_out_action = QAction("Zoom Out", self)
        zoom_out_action.setShortcut("-")
        zoom_out_action.triggered.connect(self.zoom_out)
        zoom_menu.addAction(zoom_out_action)
        
        reset_zoom_action = QAction("Reset Zoom", self)
        reset_zoom_action.setShortcut("Home")
        reset_zoom_action.triggered.connect(self.reset_zoom)
        zoom_menu.addAction(reset_zoom_action)
        
        reset_graph_action = QAction("Reset Graph (Y)", self)
        reset_graph_action.setShortcut("Y")
        reset_graph_action.triggered.connect(self.show_last_year)
        view_menu.addAction(reset_graph_action)
        
        help_menu = menubar.addMenu("&Help")
        
        about_action = QAction(load_icon('help'), "About", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)
    
    def init_toolbar(self):
        toolbar = QToolBar("Main Toolbar")
        toolbar.setObjectName("MainToolbar")
        toolbar.setIconSize(QSize(24, 24))
        self.addToolBar(toolbar)
        
        download_action = QAction(load_icon('download'), "Download", self)
        download_action.setToolTip("Download data (Yahoo Finance, Phemex fallback)")
        download_action.triggered.connect(self.on_open_chart)
        toolbar.addAction(download_action)
        
        update_all_action = QAction(load_icon('update_data'), "Update All Stock Data", self)
        update_all_action.setToolTip("Update all stock data from Yahoo Finance")
        update_all_action.triggered.connect(self.on_update_all)
        toolbar.addAction(update_all_action)
        
        toolbar.addSeparator()
        
        timeframe_label = toolbar.addWidget(QLabel())
        timeframe_label.setText("Timeframe: ")
        
        self.timeframe_combo = TimeframeComboBox()
        self.timeframe_combo.currentTextChanged.connect(self.on_timeframe_changed)
        toolbar.addWidget(self.timeframe_combo)
        
        toolbar.addSeparator()
        
        zoom_in = QAction(load_icon('zoom_in'), "Zoom In", toolbar)
        zoom_in.setToolTip("Zoom In")
        zoom_in.triggered.connect(self.zoom_in)
        toolbar.addAction(zoom_in)
        
        zoom_out = QAction(load_icon('zoom_out'), "Zoom Out", toolbar)
        zoom_out.setToolTip("Zoom Out")
        zoom_out.triggered.connect(self.zoom_out)
        toolbar.addAction(zoom_out)
        
        reset_view = QAction(load_icon('home'), "Reset", toolbar)
        reset_view.setToolTip("Reset View")
        reset_view.triggered.connect(self.reset_zoom)
        toolbar.addAction(reset_view)
        
        reset_graph = QAction(load_icon('reset_graph'), "Reset Graph (Y)", toolbar)
        reset_graph.setToolTip("Reset Graph - Show Last Year")
        reset_graph.triggered.connect(self.show_last_year)
        toolbar.addAction(reset_graph)
        
        toolbar.addSeparator()
        
        self.draw_mode_action = QAction(load_icon('trend'), "Draw Mode", toolbar)
        self.draw_mode_action.setCheckable(True)
        self.draw_mode_action.setChecked(False)
        self.draw_mode_action.setToolTip("Toggle Draw Mode (disables panning/zooming)")
        self.draw_mode_action.triggered.connect(self.on_toggle_draw_mode)
        toolbar.addAction(self.draw_mode_action)
        
        asc_channel_action = QAction(load_icon('asc_channel'), "Ascending Channel", toolbar)
        asc_channel_action.setToolTip("Draw Ascending Channel")
        asc_channel_action.triggered.connect(self.on_draw_asc_channel)
        toolbar.addAction(asc_channel_action)
        
        desc_channel_action = QAction(load_icon('desc_channel'), "Descending Channel", toolbar)
        desc_channel_action.setToolTip("Draw Descending Channel")
        desc_channel_action.triggered.connect(self.on_draw_desc_channel)
        toolbar.addAction(desc_channel_action)
        
        toolbar.addSeparator()
        
        self.undo_action = QAction("Undo", toolbar)
        self.undo_action.setToolTip("Undo last drawing change (Ctrl+Z)")
        self.undo_action.setShortcut("Ctrl+Z")
        self.undo_action.triggered.connect(self.on_undo)
        toolbar.addAction(self.undo_action)
        
        toolbar.addSeparator()
        
        self.crosshair_action = QAction(load_icon('crosshair'), "Crosshair", toolbar)
        self.crosshair_action.setCheckable(True)
        self.crosshair_action.setChecked(False)
        self.crosshair_action.triggered.connect(self.on_toggle_crosshair)
        toolbar.addAction(self.crosshair_action)
        
        toolbar.addSeparator()
        
        limit_label = QLabel(" Limit: ")
        toolbar.addWidget(limit_label)
        
        self.limit_date_edit = QDateEdit()
        self.limit_date_edit.setCalendarPopup(True)
        self.limit_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.limit_date_edit.setDate(QDate.currentDate())
        self.limit_date_edit.setSpecialValueText("None")
        self.limit_date_edit.setEnabled(False)
        toolbar.addWidget(self.limit_date_edit)
        
        self.limit_advance_action = QAction(load_icon("play"), "Advance 1 day", toolbar)
        self.limit_advance_action.setToolTip("Advance limit date by 1 trading day")
        self.limit_advance_action.triggered.connect(self.on_limit_date_advance)
        toolbar.addAction(self.limit_advance_action)
        
        self.limit_date_action = QAction("Set", toolbar)
        self.limit_date_action.setToolTip("Apply limit date to chart")
        self.limit_date_action.triggered.connect(self.on_limit_date_apply)
        toolbar.addAction(self.limit_date_action)
        
        self.limit_clear_action = QAction("Clear", toolbar)
        self.limit_clear_action.setToolTip("Remove limit date filter")
        self.limit_clear_action.triggered.connect(self.on_limit_date_clear)
        toolbar.addAction(self.limit_clear_action)
    
    def on_limit_date_apply(self):
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol:
            return
        qdate = self.limit_date_edit.date()
        if not qdate.isValid():
            return
        limit_date = qdate.toPyDate()
        chart_view = tab.chart_view
        # THE PERSPECTIVE SURVIVES THE SET TOO (the user's request): the
        # replot resets to the default view, so the user's window is
        # captured first and put back after - following the right edge
        # with the same span when the view sat at it, kept exactly when
        # left of it, and the y refit to the newly visible bars (an
        # arbitrary date jump can change what is visible entirely - an
        # exact y could leave the candles outside the frame)
        old_len = len(chart_view.df) if chart_view.df is not None else 0
        view_state = chart_view.get_view_state()
        chart_view.set_limit_date(limit_date)
        self._apply_limit_filter(tab)
        self._restore_limit_view(chart_view, view_state, old_len)
    
    def on_limit_date_clear(self):
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol:
            return
        chart_view = tab.chart_view
        # the same keeper: clearing the limit extends the data - a view
        # at the edge follows the newly revealed bars, the rest is kept
        old_len = len(chart_view.df) if chart_view.df is not None else 0
        view_state = chart_view.get_view_state()
        chart_view.clear_limit_date()
        self._apply_limit_filter(tab)
        self._restore_limit_view(chart_view, view_state, old_len)
    
    def _restore_limit_view(self, chart_view, view_state, old_len):
        """The Set/Clear view keeper (the Advance keeps its own, tighter,
        one-bar restore): the user's x window is put back after the
        replot's default view - following the right edge with the same
        span when the view sat at it (the newly revealed bars appear on
        the right), kept exactly when left of it, clamped when the new
        limit cut the window's right side - while the y refits to the
        newly visible bars via set_view_state's None-y branch."""
        if not view_state or chart_view.df is None or not len(chart_view.df):
            return
        new_len = len(chart_view.df)
        x_min, x_max = view_state['x_range']
        span = x_max - x_min
        if x_max >= old_len - 0.5:
            # the view sat at the right edge: follow it to the new edge
            # with the same span (this check comes FIRST - a shrinking
            # limit can leave the whole old window beyond the new data,
            # and the edge is still the edge)
            x_min = max(0.0, new_len - span)
            x_max = new_len
        elif x_min >= new_len:
            # the old window sat entirely beyond the new limit and was
            # not at the edge: nothing of it survives - keep the
            # replot's default view
            return
        else:
            # a window left of the edge: kept exactly, clamped if the
            # new limit cut its right side
            x_max = min(x_max, new_len)
        chart_view.set_view_state({'x_range': (x_min, x_max), 'y_range': None})
    
    def on_limit_date_advance(self):
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol:
            return
        chart_view = tab.chart_view
        if chart_view._full_df is None or chart_view._full_df.empty:
            return
        current_limit = chart_view._limit_date
        if current_limit is None:
            return
        df = chart_view._full_df
        future = df[df.index.date > current_limit] if hasattr(df.index, 'date') else df[df.index > pd.Timestamp(current_limit)]
        if future.empty:
            return
        next_date = future.index[0]
        if hasattr(next_date, 'date'):
            next_date = next_date.date()
        # THE PERSPECTIVE SURVIVES THE STEP (the user's request): the
        # replot below resets to the default view, so the user's zoom is
        # captured first and put back after - slid exactly ONE bar to
        # the right only when the view sat at the right edge (so the new
        # candle appears where the old last one was); a view left of the
        # edge is kept untouched, exactly as it was
        old_len = len(chart_view.df) if chart_view.df is not None else 0
        view_state = chart_view.get_view_state()
        chart_view.set_limit_date(next_date)
        self.limit_date_edit.setDate(QDate(next_date.year, next_date.month, next_date.day))
        self._apply_limit_filter(tab)
        if view_state:
            state = dict(view_state)
            x_min, x_max = state['x_range']
            if x_max >= old_len - 0.5:
                state['x_range'] = (x_min + 1.0, x_max + 1.0)
            chart_view.set_view_state(state)
    
    def _apply_limit_filter(self, tab):
        from ..core.indicators import IndicatorManager
        chart_view = tab.chart_view
        filtered_df = chart_view.df
        if filtered_df is None or filtered_df.empty:
            return
        
        tab.save_splitter_state()
        for panel_name in list(tab._indicator_panels.keys()):
            panel = tab._indicator_panels.pop(panel_name)
            panel.range_changed.disconnect(tab.on_indicator_range_changed)
            panel.setParent(None)
            panel.deleteLater()
        
        chart_view.overlay_lines.clear()
        chart_view.indicator_curves.clear()
        
        for ind in tab.indicators:
            colors = ind.get('colors', {})
            hlines = ind.get('hlines', [])
            params = dict(ind.get('params', {}))
            if hlines:
                params['hlines'] = hlines
            unique_name = ind.get('name', ind.get('indicator_name', ''))
            indicator = IndicatorManager.calculate_indicator(ind['indicator_name'], filtered_df, params, colors=colors)
            if indicator:
                visible = ind.get('visible', True)
                if ind['type'] == 'overlay':
                    for line in indicator.lines:
                        chart_view.overlay_lines.append(OverlayLine(line, visible, unique_name or line.name))
                else:
                    if visible:
                        tab.add_indicator_panel(indicator, filtered_df)
        
        tab.restore_splitter_state()
        chart_view.plot_candlesticks(chart_view._full_df, chart_view.symbol)
    
    def on_open_chart(self):
        text, ok = QInputDialog.getText(self, "Download", 
                                         "Enter ticker symbol (Yahoo Finance, or a Phemex symbol\n"
                                         "like sTSLAONUSDT for tokenized stocks):")
        if ok and text:
            symbol = text.strip().upper()
            if symbol:
                self.fetch_symbol(symbol)
    
    def on_phemex_symbol_picker(self):
        """File > Download Phemex Symbol: searchable list of Phemex products."""
        from .phemex_dialog import PhemexSymbolDialog
        try:
            dialog = PhemexSymbolDialog(self.data_manager.phemex_provider, self)
        except Exception as e:
            QMessageBox.warning(self, "Phemex", f"Could not load the Phemex product list: {e}")
            return
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_symbol:
            self.fetch_symbol(dialog.selected_symbol)
    
    def on_import_csv(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Import CSV", "", "CSV Files (*.csv);;All Files (*)"
        )
        if file_path:
            try:
                data = self.data_manager.fetch_csv(file_path)
                self.assets.add_asset(data.symbol, data)
                self.navigator.add_asset(data.symbol)
                self.load_chart(data.symbol)
                self.status_bar.showMessage(f"Imported {data.symbol} ({data.count()} bars)")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to import CSV: {e}")
    
    def on_create_spread(self):
        from .spread_dialog import SpreadDialog
        symbols = sorted(set(self.assets.get_symbols()) | set(self.database.get_symbols()))
        if len(symbols) < 2:
            QMessageBox.information(self, "Create Spread", "You need at least 2 assets in the database to create a spread.")
            return
        spreads = self.database.load_spreads()
        # the dialog lists the assets by their personalized display names;
        # the official symbols travel underneath (empty name -> official)
        display_names = {s: self.database.get_display_name(s) for s in symbols}
        dialog = SpreadDialog(symbols, spreads, display_names, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            symbol1 = dialog.get_symbol1()
            symbol2 = dialog.get_symbol2()
            start_date = dialog.get_start_date()
            spread_name = dialog.get_spread_name()
            self.database.save_spread(spread_name, symbol1, symbol2, start_date)
            self.navigator.add_spread(spread_name)
            self.on_spread_selected(spread_name)
    
    def on_spread_selected(self, name: str):
        spread = self.database.load_spread(name)
        if not spread:
            return
        symbol1 = spread['symbol1']
        symbol2 = spread['symbol2']
        start_date = spread['start_date']
        
        asset1 = self.assets.get_asset(symbol1)
        asset2 = self.assets.get_asset(symbol2)
        if not asset1:
            cached = self.database.load_bars(symbol1)
            if cached:
                self.assets.add_asset(symbol1, cached)
                asset1 = cached
        if not asset2:
            cached = self.database.load_bars(symbol2)
            if cached:
                self.assets.add_asset(symbol2, cached)
                asset2 = cached
        if not asset1 or not asset2:
            QMessageBox.warning(self, "Spread", f"Asset data not found. Please load {symbol1} and {symbol2} first.")
            return
        
        from ..core.spread import calculate_spread
        result = calculate_spread(asset1.to_dataframe(), asset2.to_dataframe(), start_date)
        if result is None:
            QMessageBox.warning(self, "Spread", "No overlapping data found for the selected assets and date range.")
            return
        
        dates, series1, series2 = result
        
        s1 = series1.values
        s2 = series2.values
        
        spread_df = pd.DataFrame({
            'Open': s1,
            'High': np.maximum(s1, s2),
            'Low': np.minimum(s1, s2),
            'Close': s1,
            'Volume': 0,
            'Series2': s2
        }, index=dates)
        
        from ..core.data import BarData, Bar
        bars = []
        for i in range(len(spread_df)):
            idx = spread_df.index[i]
            if hasattr(idx, 'to_pydatetime'):
                dt = idx.to_pydatetime()
            else:
                from datetime import datetime
                dt = datetime.fromtimestamp(int(idx))
            bars.append(Bar(
                date=dt,
                open=float(spread_df['Open'].iloc[i]),
                high=float(spread_df['High'].iloc[i]),
                low=float(spread_df['Low'].iloc[i]),
                close=float(spread_df['Close'].iloc[i]),
                volume=0.0
            ))
        bar_data = BarData(name)
        bar_data.bars = bars
        bar_data.is_spread = True
        bar_data.spread_symbol1 = symbol1
        bar_data.spread_symbol2 = symbol2
        bar_data._df = spread_df
        self.assets.add_asset(name, bar_data)
        
        self.database.save_bars(bar_data)
        self.database.save_spread_lines(name, symbol1, symbol2, '#00BFFF', '#FF6B6B')
        
        existing_tab = self.chart_tabs.tabs.get(name)
        if existing_tab:
            self.chart_tabs.setCurrentWidget(existing_tab)
            return
        
        self.load_chart(name)
        
        for s, action in self.chart_style_actions.items():
            action.setChecked(s == 'line')
    
    def on_spread_removed(self, name: str):
        self.database.delete_spread(name)
        self.database.delete_symbol(name)
        self.assets.remove_asset(name)

    def on_create_overlap(self):
        from .overlap_dialog import OverlapDialog
        symbols = sorted(set(self.assets.get_symbols()) | set(self.database.get_symbols()))
        if len(symbols) < 2:
            QMessageBox.information(self, "Asset Overlap", "You need at least 2 assets in the database to create an overlap.")
            return
        overlaps = self.database.load_overlaps()
        # the dialog lists the assets by their personalized display
        # names; the official symbols travel underneath
        display_names = {s: self.database.get_display_name(s) for s in symbols}
        dialog = OverlapDialog(symbols, overlaps, display_names, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            overlap_name = dialog.get_overlap_name()
            self.database.save_overlap(overlap_name, dialog.get_symbols(),
                                       dialog.get_start_date())
            self.navigator.add_overlap(overlap_name)
            self.on_overlap_selected(overlap_name)
    
    def on_overlap_selected(self, name: str):
        overlap = self.database.load_overlap(name)
        if not overlap:
            return
        symbols = overlap['symbols']
        start_date = overlap['start_date']
        
        # every asset's data: the memory cache first, the database second
        assets, missing = [], []
        for symbol in symbols:
            asset = self.assets.get_asset(symbol)
            if not asset:
                cached = self.database.load_bars(symbol)
                if cached:
                    self.assets.add_asset(symbol, cached)
                    asset = cached
            if asset:
                assets.append(asset)
            else:
                missing.append(symbol)
        if missing:
            QMessageBox.warning(self, "Overlap", "Asset data not found. Please load " + ", ".join(missing) + " first.")
            return
        
        from ..core.overlap import calculate_overlap, overlap_colors
        result = calculate_overlap([a.to_dataframe() for a in assets], start_date)
        if result is None:
            QMessageBox.warning(self, "Overlap", "No overlapping data found for the selected assets and date range.")
            return
        
        dates, series = result
        arrays = [s.values for s in series]
        # High/Low span every line so the chart's range covers them all
        high = np.maximum.reduce([np.asarray(a, dtype=float) for a in arrays])
        low = np.minimum.reduce([np.asarray(a, dtype=float) for a in arrays])
        data = {'Open': arrays[0], 'High': high, 'Low': low,
                'Close': arrays[0], 'Volume': 0}
        for k in range(2, len(arrays) + 1):
            data[f'Series{k}'] = arrays[k - 1]
        overlap_df = pd.DataFrame(data, index=dates)
        
        from ..core.data import BarData, Bar
        bars = []
        for i in range(len(overlap_df)):
            idx = overlap_df.index[i]
            if hasattr(idx, 'to_pydatetime'):
                dt = idx.to_pydatetime()
            else:
                from datetime import datetime
                dt = datetime.fromtimestamp(int(idx))
            bars.append(Bar(
                date=dt,
                open=float(overlap_df['Open'].iloc[i]),
                high=float(overlap_df['High'].iloc[i]),
                low=float(overlap_df['Low'].iloc[i]),
                close=float(overlap_df['Close'].iloc[i]),
                volume=0.0
            ))
        bar_data = BarData(name)
        bar_data.bars = bars
        bar_data.is_overlap = True
        bar_data.overlap_symbols = list(symbols)
        # the saved colors when they exist (the context menu changes
        # them); the default palette on the first build - the colors are
        # saved at the creation, never overwritten on re-selection
        saved_lines = self.database.load_overlap_lines(name)
        bar_data.overlap_colors = (list(saved_lines['colors']) if saved_lines
                                    else overlap_colors(len(symbols)))
        bar_data._df = overlap_df
        self.assets.add_asset(name, bar_data)
        
        # the saved bars let the session restore reopen the tab
        self.database.save_bars(bar_data)
        if not saved_lines:
            self.database.save_overlap_lines(name, symbols,
                                             bar_data.overlap_colors)
        
        existing_tab = self.chart_tabs.tabs.get(name)
        if existing_tab:
            self.chart_tabs.setCurrentWidget(existing_tab)
            return
        
        self.load_chart(name)
        
        for s, action in self.chart_style_actions.items():
            action.setChecked(s == 'line')
    
    def on_overlap_removed(self, name: str):
        self.database.delete_overlap(name)
        self.database.delete_symbol(name)
        self.assets.remove_asset(name)

    def on_overlap_assets_change(self):
        """The overlap chart's context menu > Change Assets...: re-pick
        the assets (the same dynamic list as the creator, pre-filled
        with the current ones, the start date untouched). The auto-name
        follows the assets (the user's choice), so the changed overlap
        REPLACES the old entry under its new name; an asset that stays
        keeps its line color (the user's choice), the new ones get the
        next free palette colors."""
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol or not tab.chart_view.is_overlap:
            return
        name = tab.symbol
        overlap = self.database.load_overlap(name)
        if not overlap:
            return
        symbols = sorted(set(self.assets.get_symbols()) | set(self.database.get_symbols()))
        if len(symbols) < 2:
            QMessageBox.information(self, "Asset Overlap", "You need at least 2 assets in the database to change an overlap's assets.")
            return
        overlaps = self.database.load_overlaps()
        display_names = {s: self.database.get_display_name(s) for s in symbols}
        from .overlap_dialog import OverlapDialog
        dialog = OverlapDialog(symbols, overlaps, display_names, self,
                               initial_symbols=overlap['symbols'],
                               title="Change Overlap Assets",
                               show_start_date=False)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_symbols = dialog.get_symbols()
        if list(new_symbols) == list(overlap['symbols']):
            return                       # nothing changed
        new_name = '/'.join(new_symbols)

        # the colors: the survivors keep theirs, the new ones the next
        # free palette colors
        from ..core.overlap import carried_colors
        old_lines = self.database.load_overlap_lines(name) or {}
        new_colors = carried_colors(new_symbols,
                                    old_lines.get('symbols', overlap['symbols']),
                                    old_lines.get('colors', []))

        # the new definition first (same start date), then the old entry
        # goes: the navigator list, the definition, the bars and the
        # in-memory data - the auto-name follows the assets
        self.database.save_overlap(new_name, new_symbols, overlap['start_date'])
        self.database.save_overlap_lines(new_name, new_symbols, new_colors)
        self.navigator.remove_overlap(name)
        self.navigator.add_overlap(new_name)
        self.database.delete_overlap(name)
        self.database.delete_symbol(name)
        self.assets.remove_asset(name)
        if name in self.chart_tabs.tabs:
            del self.chart_tabs.tabs[name]
            idx = self.chart_tabs.indexOf(tab)
            self.chart_tabs.removeTab(idx)

        self.on_overlap_selected(new_name)
    
    def on_asset_removed(self, symbol: str):
        if symbol in self.chart_tabs.tabs:
            tab = self.chart_tabs.tabs[symbol]
            idx = self.chart_tabs.indexOf(tab)
            if idx >= 0:
                self.chart_tabs.removeTab(idx)
            del self.chart_tabs.tabs[symbol]
        self.assets.remove_asset(symbol)
        self.database.delete_symbol(symbol)
    
    def on_spread_start_date_change(self):
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol or not (tab.chart_view.is_spread or tab.chart_view.is_overlap):
            return
        name = tab.symbol
        is_overlap = tab.chart_view.is_overlap
        
        overlap = spread = None
        if is_overlap:
            overlap = self.database.load_overlap(name)
            if not overlap:
                return
            start_date = overlap['start_date']
        else:
            spread = self.database.load_spread(name)
            if not spread:
                return
            start_date = spread['start_date']
        
        from PyQt6.QtWidgets import QDateEdit, QDialog, QVBoxLayout, QDialogButtonBox, QCheckBox
        from PyQt6.QtCore import QDate
        dialog = QDialog(self)
        dialog.setWindowTitle("Change Start Date")
        layout = QVBoxLayout(dialog)
        first_data_check = None
        if is_overlap:
            # an overlap can also start at the first shared data date
            first_data_check = QCheckBox("From the first data date (the first day all the assets share)")
            first_data_check.setChecked(start_date == '')
            layout.addWidget(first_data_check)
        date_edit = QDateEdit()
        date_edit.setCalendarPopup(True)
        current_date = QDate.fromString(start_date, "yyyy-MM-dd")
        if not current_date.isValid():
            current_date = QDate.currentDate().addYears(-1)
        date_edit.setDate(current_date)
        date_edit.setDisplayFormat("yyyy-MM-dd")
        if first_data_check is not None:
            date_edit.setEnabled(not first_data_check.isChecked())
            first_data_check.toggled.connect(lambda on: date_edit.setEnabled(not on))
        layout.addWidget(date_edit)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        
        new_date = date_edit.date().toString("yyyy-MM-dd")
        if first_data_check is not None and first_data_check.isChecked():
            new_date = ''
        
        if is_overlap:
            self.database.save_overlap(name, overlap['symbols'], new_date)
        else:
            self.database.save_spread(name, spread['symbol1'], spread['symbol2'], new_date)
        
        # the custom line colors survive the rebuild (delete_symbol drops
        # the settings table they live in)
        saved_colors = None
        if is_overlap:
            lines = self.database.load_overlap_lines(name)
            if lines:
                saved_colors = list(lines.get('colors', []))
        
        if name in self.chart_tabs.tabs:
            del self.chart_tabs.tabs[name]
            idx = self.chart_tabs.indexOf(tab)
            self.chart_tabs.removeTab(idx)
        self.assets.remove_asset(name)
        self.database.delete_symbol(name)
        
        if is_overlap:
            if saved_colors:
                self.database.save_overlap_lines(name, overlap['symbols'],
                                                 saved_colors)
            self.on_overlap_selected(name)
        else:
            self.on_spread_selected(name)
    
    def on_update_all(self):
        symbols = self.database.get_symbols()
        if not symbols:
            QMessageBox.information(self, "Update All Stock Data", "No symbols in the database. Download some data first.")
            return
        
        progress = QProgressBar(self)
        progress.setRange(0, len(symbols))
        progress.setValue(0)
        progress.setMaximumHeight(20)
        progress.setTextVisible(True)
        self.status_bar.addPermanentWidget(progress)
        self.status_bar.showMessage(f"Updating {len(symbols)} symbols...")
        QApplication.processEvents()
        
        errors = []
        for i, symbol in enumerate(symbols):
            if self.database.is_copy(symbol):
                continue
            
            self.status_bar.showMessage(f"Updating {symbol} ({i+1}/{len(symbols)})...")
            QApplication.processEvents()
            
            try:
                # each symbol is served by the provider it was downloaded from
                bar_data = self.data_manager.fetch_by_source(
                    self.database.load_data_source(symbol), symbol)
                if bar_data and bar_data.count() > 0:
                    self.database.save_bars(bar_data)
                    self.assets.add_asset(symbol, bar_data)
                    self.navigator.add_asset(symbol, self.database.get_display_name(symbol) or None)
                    
                    tab = self.chart_tabs.tabs.get(symbol)
                    if tab:
                        df = bar_data.to_dataframe()
                        indicators = tab.get_indicators()
                        tab.save_splitter_state()
                        tab.chart_view.overlay_lines.clear()
                        tab.clear_indicator_panels()
                        tab.load_data(df, symbol)
                        
                        for ind in indicators:
                            colors = ind.get('colors', {})
                            indicator = IndicatorManager.calculate_indicator(ind['indicator_name'], df, ind.get('params'), colors=colors)
                            if indicator:
                                if ind.get('type') == 'overlay':
                                    line_vis = ind.get('line_visibility', {})
                                    for line in indicator.lines:
                                        tab.chart_view.add_indicator_line(line, visible=line_vis.get(line.key, True), unique_name=ind['name'])
                                else:
                                    if ind.get('visible', True):
                                        tab.add_indicator_panel(indicator, df)
                        
                        tab.restore_splitter_state()
                        tab.chart_view.plot_candlesticks(df, symbol)
                        tab.chart_view._needs_view_reset = True
                    
                    self._refresh_copies_of(symbol, bar_data)
            except Exception as e:
                errors.append((symbol, str(e)))
            
            progress.setValue(i + 1)
            QApplication.processEvents()
        
        self.status_bar.removeWidget(progress)
        
        if errors:
            error_msg = "\n".join(f"{s}: {e}" for s, e in errors)
            QMessageBox.warning(self, "Update Errors", f"Some symbols failed to update:\n{error_msg}")
        
        self.status_bar.showMessage(f"Updated {len(symbols) - len(errors)}/{len(symbols)} symbols", 3000)
    
    def fetch_symbol(self, symbol: str, interval: str = '1d'):
        self.download_dialog = DownloadDialog(self)
        self.download_dialog.set_symbol(symbol)
        
        self.download_thread = DownloadThread(self.data_manager, symbol, interval)
        self.download_thread.finished.connect(
            lambda data, source: self.on_download_finished(symbol, interval, data, source))
        self.download_thread.error.connect(self.on_download_error)
        
        self.download_thread.start()
        self.download_dialog.exec()
        
        if self.download_dialog.cancelled:
            self.download_thread.terminate()
            self.download_thread.wait()
    
    def on_download_finished(self, symbol, interval, bar_data, source='yahoo'):
        if self.download_dialog and self.download_dialog.isVisible():
            self.download_dialog.accept()
        
        self.assets.add_asset(symbol, bar_data)
        self.database.save_bars(bar_data, interval)
        # remember which provider serves this symbol (Yahoo is the implicit default)
        if source != 'yahoo':
            self.database.save_data_source(symbol, source)
        
        if symbol not in self.navigator.get_assets():
            self.navigator.add_asset(symbol, self.database.get_display_name(symbol) or None)

        self.load_chart(symbol, interval)
        self.current_symbol = symbol
        
        origin = f" from {source.capitalize()}" if source != 'yahoo' else ""
        self.status_bar.showMessage(f"Downloaded {symbol} ({bar_data.count()} bars{origin})")
        self._refresh_copies_of(symbol, bar_data)
    
    def on_download_error(self, error_msg):
        if self.download_dialog and self.download_dialog.isVisible():
            self.download_dialog.reject()
        QMessageBox.critical(self, "Error", f"Failed to fetch data: {error_msg}")
        self.status_bar.showMessage("Download failed")
    
    def load_chart(self, symbol: str, interval: str = '1d', from_session_restore: bool = False, bull_color: str = None, bear_color: str = None, set_current: bool = True, index: int = None):
        asset = self.assets.get_asset(symbol)
        if not asset:
            cached_data = self.database.load_bars(symbol, interval)
            if cached_data:
                self.assets.add_asset(symbol, cached_data)
                asset = cached_data
        
        if not asset:
            return
        
        source = self._get_source_asset(asset)
        if not source and getattr(asset, 'source_symbol', ''):
            source = self.database.load_bars(asset.source_symbol, interval)
            if source:
                self.assets.add_asset(asset.source_symbol, source)
        self.current_symbol = symbol
        df = source.to_dataframe() if source else asset.to_dataframe()
        
        tab, is_new = self.chart_tabs.add_chart_tab(symbol, interval, set_current=set_current, database=self.database, index=index)
        # the big graph box title shows the personalized name
        tab.chart_view.set_chart_title(self.database.get_display_name(symbol) or symbol)
        
        if bull_color and bear_color:
            tab.chart_view.set_colors(bull_color, bear_color)
        
        if is_new:
            tab.chart_view.drawModeToggled.connect(self.on_draw_mode_toggled)
            tab.chart_view.drawingDoubleClicked.connect(self.on_drawing_double_clicked)
            tab.chart_view.spreadStartDateChangeRequested.connect(self.on_spread_start_date_change)
            tab.chart_view.overlapAssetsChangeRequested.connect(self.on_overlap_assets_change)
        
        if asset.is_spread:
            tab.chart_view.is_spread = True
            tab.chart_view.spread_symbol1 = asset.spread_symbol1
            tab.chart_view.spread_symbol2 = asset.spread_symbol2
            tab.chart_view.spread_color1 = asset.spread_color1
            tab.chart_view.spread_color2 = asset.spread_color2
            tab.chart_view.line_color = asset.spread_color1
            tab.chart_view.chart_style = 'line'
            self.database.save_chart_style(symbol, 'line')
        elif asset.is_overlap:
            tab.chart_view.is_overlap = True
            tab.chart_view.overlap_symbols = list(asset.overlap_symbols)
            tab.chart_view.overlap_colors = list(asset.overlap_colors)
            tab.chart_view.line_color = (asset.overlap_colors[0]
                                         if asset.overlap_colors
                                         else '#00BFFF')
            tab.chart_view.chart_style = 'line'
            self.database.save_chart_style(symbol, 'line')
        
        # the small line under the chart's title: where the asset's data
        # comes from (a spread or an overlap mixes several assets: no line;
        # a copy shows the bars of the asset it mirrors, so its line is
        # that asset's source - the copy stores no source of its own)
        if asset.is_spread or asset.is_overlap:
            tab.chart_view.set_data_source(None)
        else:
            mirrored = getattr(asset, 'source_symbol', '')
            tab.chart_view.set_data_source(self._chart_source_label(mirrored or symbol))
        
        tab.load_data(df, symbol, interval)
        self.chart_tabs.update_tab_label(symbol, interval,
                                         self.database.get_display_name(symbol) or None)
        
        if not is_new:
            saved_style = self.database.load_chart_style(symbol)
            if saved_style != tab.chart_view.chart_style:
                tab.chart_view.set_chart_style(saved_style)
            if not from_session_restore:
                self.save_session()
            return
        
        saved_indicators = self.database.load_chart_indicators(symbol)
        for ind in saved_indicators:
            colors = ind.get('colors', {})
            hlines = ind.get('hlines', [])
            params = dict(ind.get('params', {}))
            if hlines:
                params['hlines'] = hlines
            indicator = IndicatorManager.calculate_indicator(ind['indicator_name'], df, params, colors=colors)
            if indicator:
                color = ind.get('color')
                visible = ind.get('visible', True)
                line_vis = ind.get('line_visibility', {})
                tab.add_indicator(ind['indicator_name'], ind['type'], ind.get('params', {}))
                tab.indicators[-1]['name'] = ind['name']
                tab.indicators[-1]['color'] = color if color else '#00BFFF'
                tab.indicators[-1]['colors'] = colors
                tab.indicators[-1]['visible'] = visible
                tab.indicators[-1]['line_visibility'] = line_vis
                tab.indicators[-1]['hlines'] = [{'level': hl['level'], 'color': hl['color']} for hl in indicator.hlines]
                
                if ind['type'] == 'overlay':
                    for line in indicator.lines:
                        tab.chart_view.add_indicator_line(line, visible=line_vis.get(line.key, visible), unique_name=ind['name'])
                else:
                    if visible:
                        tab.add_indicator_panel(indicator, df)
        
        if saved_indicators:
            tab._distribute_splitter_sizes()
            tab.chart_view.plot_candlesticks(df, symbol)
        
        saved_drawings = self.database.load_drawings(symbol)
        if saved_drawings:
            tab.chart_view.restore_drawings(saved_drawings)
        
        saved_style = self.database.load_chart_style(symbol)
        if saved_style != tab.chart_view.chart_style:
            tab.chart_view.set_chart_style(saved_style)
            for s, action in self.chart_style_actions.items():
                action.setChecked(s == saved_style)
        
        if not from_session_restore:
            self.save_session()
        
        self.limit_date_edit.setEnabled(True)
        if tab.chart_view._full_df is not None and len(tab.chart_view._full_df) > 0:
            last_date = tab.chart_view._full_df.index[-1]
            if hasattr(last_date, 'date'):
                last_date = last_date.date()
            self.limit_date_edit.setDate(QDate(last_date.year, last_date.month, last_date.day))
    
    def on_asset_selected(self, symbol: str):
        if symbol in self.assets.get_symbols():
            self.load_chart(symbol)
        else:
            cached_data = self.database.load_bars(symbol)
            if cached_data:
                self.assets.add_asset(symbol, cached_data)
                self.load_chart(symbol)
            else:
                self.fetch_symbol(symbol)
    
    def _get_source_asset(self, asset):
        if getattr(asset, 'source_symbol', ''):
            source = self.assets.get_asset(asset.source_symbol)
            if source:
                return source
        return None

    def _resolve_df(self, asset):
        source = self._get_source_asset(asset)
        if source:
            return source.to_dataframe()
        return asset.to_dataframe()

    def on_copy_graph(self, symbol: str):
        asset = self.assets.get_asset(symbol)
        if not asset:
            cached_data = self.database.load_bars(symbol)
            if cached_data:
                self.assets.add_asset(symbol, cached_data)
                asset = cached_data
        if not asset:
            return
        
        existing = self.database.get_symbols()
        n = 1
        new_symbol = f"{symbol}-{n}"
        while new_symbol in existing:
            n += 1
            new_symbol = f"{symbol}-{n}"
        
        new_bar_data = BarData(new_symbol)
        new_bar_data.source_symbol = symbol
        
        self.database.save_bars(new_bar_data)
        self.assets.add_asset(new_symbol, new_bar_data)
        self.navigator.add_asset(new_symbol)
        self.load_chart(new_symbol)
    
    def _refresh_copies_of(self, source_symbol, bar_data):
        for sym, asset in list(self.assets.assets.items()):
            if getattr(asset, 'source_symbol', '') == source_symbol:
                tab = self.chart_tabs.tabs.get(sym)
                if tab:
                    df = self._resolve_df(asset)
                    indicators = tab.get_indicators()
                    tab.save_splitter_state()
                    tab.chart_view.overlay_lines.clear()
                    tab.clear_indicator_panels()
                    tab.load_data(df, sym)
                    for ind in indicators:
                        colors = ind.get('colors', {})
                        indicator = IndicatorManager.calculate_indicator(ind['indicator_name'], df, ind.get('params'), colors=colors)
                        if indicator:
                            if ind.get('type') == 'overlay':
                                line_vis = ind.get('line_visibility', {})
                                for line in indicator.lines:
                                    tab.chart_view.add_indicator_line(line, visible=line_vis.get(line.key, True), unique_name=ind['name'])
                            else:
                                if ind.get('visible', True):
                                    tab.add_indicator_panel(indicator, df)
                    tab.restore_splitter_state()
                    tab.chart_view.plot_candlesticks(df, sym)
                    tab.chart_view._needs_view_reset = True

    # friendly names of the data providers (shown in the rename dialog)
    DATA_SOURCE_LABELS = {'yahoo': 'Yahoo Finance', 'phemex': 'Phemex', 'pionex': 'Pionex'}
    # the same sources as the small line under the chart's title names them
    CHART_SOURCE_LABELS = {'yahoo': 'Yahoo', 'phemex': 'Phemex', 'pionex': 'Pionex'}

    def _chart_source_label(self, symbol: str):
        """Where the asset's data comes from, for the small line under the
        chart's title (a source the application does not know is shown
        capitalized instead of being hidden)."""
        source = (self.database.load_data_source(symbol) or 'yahoo').lower()
        return self.CHART_SOURCE_LABELS.get(source, source.capitalize())

    def on_rename_graph(self, symbol: str):
        """Rename an asset: the personalized name shown in the program (ticker
        list, chart tab, Operations) and, optionally, the official ticker used
        with the data provider (to fix assets renamed in the past). The dialog
        also shows which data source serves the asset, as a point of
        information for the user."""
        dialog, official_edit, display_edit = self._build_rename_dialog(symbol)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._apply_asset_names(symbol, official_edit.text().strip(),
                                display_edit.text().strip())

    def _build_rename_dialog(self, symbol: str):
        """Build the two-field rename dialog; returns (dialog, official_edit,
        display_edit). Includes the read-only data source label."""
        from PyQt6.QtWidgets import QDialog, QFormLayout, QLineEdit, QDialogButtonBox, QLabel
        data_source = (self.database.load_data_source(symbol) or 'yahoo').lower()
        source_label = self.DATA_SOURCE_LABELS.get(data_source, data_source.capitalize())

        dialog = QDialog(self)
        dialog.setWindowTitle("Rename Asset")
        form = QFormLayout(dialog)
        display_edit = QLineEdit(self.database.get_display_name(symbol) or symbol)
        display_edit.setToolTip("Shown in the ticker list, the chart tab and Operations.\n"
                                "Can be any text, lower case included.")
        form.addRow("Personalized name:", display_edit)
        official_edit = QLineEdit(symbol)
        official_edit.setToolTip("The ticker the data provider uses (e.g. SI=F).\n"
                                 f"Only change it to fix an asset whose official\n"
                                 f"ticker was renamed in the past; fetching will\n"
                                 f"use this name (currently served by {source_label}).")
        form.addRow("Official ticker:", official_edit)
        source_widget = QLabel(source_label)
        source_widget.setStyleSheet("color: gray;")
        source_widget.setToolTip("The provider the program gets this asset's data from.")
        form.addRow("Data source:", source_widget)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                    | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        return dialog, official_edit, display_edit

    def _apply_asset_names(self, symbol: str, new_official: str, new_display: str):
        """Apply the rename dialog: optionally re-key the asset to a new
        official ticker (the data provider symbol), then set the personalized
        display name. Case is preserved in the display name."""
        new_official = new_official.strip().upper()
        target = symbol
        if new_official and new_official != symbol:
            if new_official in self.assets.get_symbols():
                return
            self.database.rename_symbol(symbol, new_official)
            asset = self.assets.get_asset(symbol)
            if asset:
                asset.symbol = new_official
                self.assets.remove_asset(symbol)
                self.assets.add_asset(new_official, asset)

            self.navigator.rename_asset(symbol, new_official)
            self.navigator.set_asset_display_name(new_official, new_display or new_official)

            if symbol in self.chart_tabs.tabs:
                tab = self.chart_tabs.tabs[symbol]
                tab.symbol = new_official
                del self.chart_tabs.tabs[symbol]
                self.chart_tabs.tabs[new_official] = tab
                idx = self.chart_tabs.indexOf(tab)
                self.chart_tabs.setTabText(idx, new_display or new_official)
                tab.chart_view.set_chart_title(new_display or new_official)
            target = new_official
        else:
            # display-only change (setting it or clearing it back to the
            # official symbol)
            if new_display:
                self.navigator.set_asset_display_name(symbol, new_display)
                if symbol in self.chart_tabs.tabs:
                    tab = self.chart_tabs.tabs[symbol]
                    idx = self.chart_tabs.indexOf(tab)
                    self.chart_tabs.setTabText(idx, new_display)
                    tab.chart_view.set_chart_title(new_display)
            else:
                self.navigator.set_asset_display_name(symbol)
                if symbol in self.chart_tabs.tabs:
                    tab = self.chart_tabs.tabs[symbol]
                    idx = self.chart_tabs.indexOf(tab)
                    self.chart_tabs.setTabText(idx, symbol)
                    tab.chart_view.set_chart_title(symbol)

        self.database.set_display_name(target, new_display)
        if self._operations_dialog is not None:
            self._operations_dialog.refresh()
        self.save_session()
    
    def on_chart_closed(self, symbol: str):
        self.save_session()
    
    def on_colors_changed_global(self, bull_color: str, bear_color: str):
        for symbol, tab in self.chart_tabs.tabs.items():
            tab.chart_view.set_colors(bull_color, bear_color)
            if tab.df is not None and not tab.df.empty:
                tab.chart_view.plot_candlesticks(tab.df, tab.symbol)
    
    def on_timeframe_changed(self, timeframe: str):
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol:
            return
        symbol = tab.symbol
        self.current_symbol = symbol
        
        cached_data = self.database.load_bars(symbol, timeframe)
        if cached_data and cached_data.count() > 0:
            asset = self.assets.get_asset(symbol)
            if not asset:
                self.assets.add_asset(symbol, cached_data)
            df = cached_data.to_dataframe()
            indicators = tab.get_indicators()
            tab.save_splitter_state()
            tab.chart_view.overlay_lines.clear()
            tab.clear_indicator_panels()
            tab.load_data(df, symbol, timeframe)
            for ind in indicators:
                colors = ind.get('colors', {})
                indicator = IndicatorManager.calculate_indicator(ind['indicator_name'], df, ind.get('params'), colors=colors)
                if indicator:
                    if ind.get('type') == 'overlay':
                        line_vis = ind.get('line_visibility', {})
                        for line in indicator.lines:
                            tab.chart_view.add_indicator_line(line, visible=line_vis.get(line.key, True), unique_name=ind['name'])
                    else:
                        if ind.get('visible', True):
                            tab.add_indicator_panel(indicator, df)
            tab.restore_splitter_state()
            tab.chart_view.plot_candlesticks(df, symbol)
            tab.chart_view._needs_view_reset = True
            self.chart_tabs.update_tab_label(symbol, timeframe,
                                             self.database.get_display_name(symbol) or None)
            self.save_session()
        else:
            self.fetch_symbol(symbol, timeframe)
    
    def on_add_indicator(self):
        from .indicator_dialog import IndicatorDialog
        
        tab = self.chart_tabs.get_current_tab()
        existing = tab.get_indicators() if tab else []
        
        dialog = IndicatorDialog(self, existing)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            indicator_name = dialog.get_indicator_name()
            params = dialog.get_indicator_params()
            color = dialog.get_indicator_color()
            colors = dialog.get_indicator_colors()
            line_visibility = dialog.get_indicator_line_visibility()
            if indicator_name:
                self.add_indicator_to_chart(indicator_name, params, color, colors,
                                            line_visibility)
    
    def on_edit_indicators(self):
        from .indicator_dialog import EditIndicatorsDialog
        
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol:
            return
        
        current_indicators = tab.get_indicators()
        if not current_indicators:
            QMessageBox.information(self, "Edit Indicators", "No indicators on current chart.")
            return
        
        dialog = EditIndicatorsDialog(current_indicators, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_indicators = dialog.get_indicators()
            self.redraw_all_indicators(new_indicators)
    
    def redraw_all_indicators(self, indicators):
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol:
            return
        
        asset = self.assets.get_asset(tab.symbol)
        if not asset:
            return
        
        df = self._resolve_df(asset)
        if df is None or df.empty:
            return
        
        tab.save_splitter_state()
        tab.clear_indicators()
        
        for ind in indicators:
            indicator_name = ind['indicator_name']
            params = dict(ind.get('params', {}))
            color = ind.get('color', '#00BFFF')
            colors = ind.get('colors', {})
            visible = ind.get('visible', True)
            line_vis = ind.get('line_visibility', {})
            hlines = ind.get('hlines', [])
            if hlines:
                params['hlines'] = hlines
            
            indicator = IndicatorManager.calculate_indicator(indicator_name, df, params, colors=colors)
            if not indicator:
                continue
            
            indicator_type = ind['type']
            tab.add_indicator(indicator_name, indicator_type, params)
            tab.indicators[-1]['name'] = ind['name']
            tab.indicators[-1]['color'] = color
            tab.indicators[-1]['colors'] = colors
            tab.indicators[-1]['visible'] = visible
            tab.indicators[-1]['line_visibility'] = line_vis
            tab.indicators[-1]['hlines'] = ind.get('hlines', [])
            
            if indicator_type == 'overlay':
                for line in indicator.lines:
                    tab.chart_view.add_indicator_line(line, visible=line_vis.get(line.key, visible), unique_name=ind['name'])
                tab.chart_view.plot_candlesticks(df, tab.symbol)
            else:
                if visible:
                    tab.add_indicator_panel(indicator, df)
        
        tab.restore_splitter_state()
        self.database.save_chart_indicators(tab.symbol, tab.get_indicators())
    
    def add_indicator_to_chart(self, indicator_name: str, params: dict = None, color: str = None, colors: dict = None, line_visibility: dict = None):
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol:
            return
        
        asset = self.assets.get_asset(tab.symbol)
        if not asset:
            return
        
        df = self._resolve_df(asset)
        
        params = params or {}
        indicator = IndicatorManager.calculate_indicator(indicator_name, df, params, colors=colors)
        
        if not indicator:
            return
        
        indicator_type = indicator.indicator_type
        # the Add dialog's per-line visibility; when a caller provides none
        # (a programmatic add), the LINE_DEFAULTS 'visible' flags apply -
        # SuperTrend's Up/Down lines come hidden by default
        if line_visibility is None:
            line_visibility = {ld['name']: ld.get('visible', True)
                               for ld in IndicatorManager.LINE_DEFAULTS.get(indicator_name, [])}
        tab.add_indicator(indicator_name, indicator_type, params or {})
        first_color = color if color else (list(colors.values())[0] if colors else '#00BFFF')
        tab.indicators[-1]['color'] = first_color
        tab.indicators[-1]['colors'] = colors if colors else {}
        tab.indicators[-1]['visible'] = True
        tab.indicators[-1]['line_visibility'] = line_visibility if indicator_type == Indicator.OVERLAY else {}
        tab.indicators[-1]['hlines'] = [{'level': hl['level'], 'color': hl['color']} for hl in indicator.hlines]
        
        if indicator_type == Indicator.OVERLAY:
            for line in indicator.lines:
                tab.chart_view.add_indicator_line(line, visible=line_visibility.get(line.key, True), unique_name=tab.indicators[-1]['name'])
        else:
            tab.add_indicator_panel(indicator, df)
            tab._distribute_splitter_sizes()
        
        self.database.save_chart_indicators(tab.symbol, tab.get_indicators())
    
    def on_clear_indicators(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.clear_indicators()
            tab.clear_indicator_panels()
    
    def zoom_in(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.zoom_in()
    
    def zoom_out(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.zoom_out()
    
    def reset_zoom(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.reset_zoom()
    
    def show_last_year(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.show_last_year()
    
    def on_toggle_crosshair(self, checked: bool):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.set_crosshair_enabled(checked)
    
    def on_chart_style(self, style):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.set_chart_style(style)
            for s, action in self.chart_style_actions.items():
                action.setChecked(s == style)

    def on_chart_tab_changed(self, index):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            self.current_symbol = tab.symbol
            self.timeframe_combo.blockSignals(True)
            self.timeframe_combo.setCurrentText(tab.interval)
            self.timeframe_combo.blockSignals(False)
            style = tab.chart_view.chart_style
            for s, action in self.chart_style_actions.items():
                action.setChecked(s == style)
            self.limit_date_edit.setEnabled(tab.chart_view.df is not None)
            if tab.chart_view._limit_date is not None:
                self.limit_date_edit.setDate(QDate(tab.chart_view._limit_date.year, tab.chart_view._limit_date.month, tab.chart_view._limit_date.day))
            elif tab.chart_view._full_df is not None and len(tab.chart_view._full_df) > 0:
                last_date = tab.chart_view._full_df.index[-1]
                if hasattr(last_date, 'date'):
                    last_date = last_date.date()
                self.limit_date_edit.setDate(QDate(last_date.year, last_date.month, last_date.day))
        else:
            self.limit_date_edit.setEnabled(False)
    
    def on_indicator_panel_double_clicked(self, indicator_name: str):
        from .indicator_dialog import IndicatorDialog
        
        tab = self.chart_tabs.get_current_tab()
        if not tab or not tab.symbol:
            return
        
        ind = None
        for i in tab.indicators:
            if i.get('name') == indicator_name:
                ind = i
                break
        if not ind:
            return
        
        asset = self.assets.get_asset(tab.symbol)
        if not asset:
            return
        df = self._resolve_df(asset)
        if df is None or df.empty:
            return
        
        dialog = IndicatorDialog(self, existing_indicators=tab.get_indicators())
        indicator_name_key = ind.get('indicator_name', ind.get('name', ''))
        idx = dialog.type_combo.findText(indicator_name_key)
        if idx >= 0:
            dialog.type_combo.setCurrentIndex(idx)
        dialog.on_indicator_changed(indicator_name_key)
        
        if ind.get('colors'):
            dialog.line_colors = dict(ind['colors'])
            dialog._update_color_labels()
        elif ind.get('color'):
            line_defaults = IndicatorManager.LINE_DEFAULTS.get(indicator_name_key, [])
            if len(line_defaults) <= 1:
                dialog.line_colors = {}
            else:
                dialog.line_colors = {ld['name']: ind['color'] for ld in line_defaults}
            dialog._update_color_labels()
        
        saved_line_vis = ind.get('line_visibility', {})
        for line_name, checkbox in dialog._visibility_checks.items():
            if line_name in saved_line_vis:
                checkbox.setChecked(saved_line_vis[line_name])
                dialog.line_visibility[line_name] = saved_line_vis[line_name]
        
        for param_name, value in ind.get('params', {}).items():
            if param_name in dialog.param_widgets:
                widget = dialog.param_widgets[param_name]
                if isinstance(widget, QDoubleSpinBox):
                    widget.setValue(float(value))
                else:
                    widget.setValue(int(value))
        
        saved_hlines = ind.get('hlines', [])
        if saved_hlines and dialog.hline_levels:
            for i_hl, hl in enumerate(saved_hlines):
                if i_hl < len(dialog.hline_levels):
                    dialog.hline_levels[i_hl]['level'].setValue(hl.get('level', 0))
                    dialog.hline_levels[i_hl]['color'] = hl.get('color', '#FF6B6B')
                    dialog.hline_levels[i_hl]['color_label'].setStyleSheet(
                        f"background-color: {hl.get('color', '#FF6B6B')}; border: 1px solid white;")
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_name = dialog.get_indicator_name()
            new_params = dialog.get_indicator_params()
            new_colors = dialog.get_indicator_colors()
            new_hlines = dialog.get_indicator_hlines()
            
            ind['indicator_name'] = new_name
            ind['params'] = new_params
            ind['color'] = dialog.get_indicator_color()
            ind['colors'] = new_colors
            ind['hlines'] = new_hlines
            ind['line_visibility'] = dialog.get_indicator_line_visibility()
            
            params_with_hlines = dict(new_params)
            if new_hlines:
                params_with_hlines['hlines'] = new_hlines
            
            indicator = IndicatorManager.calculate_indicator(new_name, df, params_with_hlines, colors=new_colors)
            if indicator:
                ind['type'] = indicator.indicator_type
                ind['hlines'] = [{'level': hl['level'], 'color': hl['color']} for hl in indicator.hlines]
                
                tab.remove_indicator_panel(indicator_name)
                
                overlay_lines = [ol for ol in tab.chart_view.overlay_lines if ol.unique_name == ind['name']]
                tab.chart_view.overlay_lines = [ol for ol in tab.chart_view.overlay_lines if ol.unique_name != ind['name']]
                
                if indicator.indicator_type == Indicator.OVERLAY:
                    line_vis = ind.get('line_visibility', {})
                    for line in indicator.lines:
                        tab.chart_view.add_indicator_line(line, visible=line_vis.get(line.key, True), unique_name=ind['name'])
                else:
                    if ind.get('visible', True):
                        tab.add_indicator_panel(indicator, df)
                
                tab.chart_view.plot_candlesticks(df, tab.symbol)
            
            self.database.save_chart_indicators(tab.symbol, tab.get_indicators())
    
    def on_undo(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.undo()
    
    def on_toggle_draw_mode(self, checked: bool):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.draw_mode = checked
    
    def on_draw_mode_toggled(self, enabled: bool):
        self.draw_mode_action.setChecked(enabled)
    
    def on_drawing_double_clicked(self, drawing):
        from .drawing_dialog import DrawingSettingsDialog
        tab = self.chart_tabs.get_current_tab()
        if not tab:
            return
        tab.chart_view.push_undo()
        dialog = DrawingSettingsDialog(drawing, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.is_removed():
                if 'item' in drawing:
                    if drawing.get('type') == 'hline' and hasattr(drawing['item'], 'label'):
                        tab.chart_view.plot_widget.removeItem(drawing['item'].label)
                    tab.chart_view.plot_widget.removeItem(drawing['item'])
                tab.chart_view.drawings.remove(drawing)
            else:
                drawing['color'] = dialog.get_color()
                drawing['snap'] = dialog.get_snap()
                drawing['width'] = dialog.get_width()
                item = drawing['item']
                item.color = drawing['color']
                item.width = drawing['width']
                drawing_type = drawing.get('type', 'trendline')
                if drawing_type == 'hline':
                    new_y = dialog.get_y()
                    if new_y is not None:
                        drawing['points'][0] = (0, new_y)
                        item.setY(new_y)
                    item.setColor(drawing['color'])
                    tab.chart_view._update_hline_labels()
                elif drawing_type == 'vline':
                    new_bar = dialog.get_bar()
                    if new_bar is not None:
                        drawing['points'][0] = (new_bar, 0)
                        item.setX(new_bar)
                elif drawing_type in ('asc_channel', 'desc_channel'):
                    new_p1 = dialog.get_point1()
                    new_p2 = dialog.get_point2()
                    new_height = dialog.get_height()
                    new_middle_color = dialog.get_middle_color()
                    if new_p1 is not None and new_p2 is not None:
                        drawing['points'][0] = new_p1
                        drawing['points'][1] = new_p2
                    if new_height is not None and len(drawing['points']) >= 3:
                        drawing['points'][2] = (0, new_height)
                    if new_middle_color is not None:
                        drawing['middle_color'] = new_middle_color
                        item.middle_color = new_middle_color
                    item.setPoints(drawing['points'])
                    item.generatePicture()
                    item.update()
                    tab.chart_view.snap_drawing_points(drawing)
                else:
                    new_p1 = dialog.get_point1()
                    new_p2 = dialog.get_point2()
                    if new_p1 is not None and new_p2 is not None:
                        drawing['points'][0] = new_p1
                        drawing['points'][1] = new_p2
                        item.update_point(0, new_p1[0], new_p1[1])
                        item.update_point(1, new_p2[0], new_p2[1])
                    item.color = drawing['color']
                    item.width = drawing['width']
                    item.generatePicture()
                    item.update()
                    tab.chart_view.snap_drawing_points(drawing)
    
    def load_saved_symbols(self):
        symbols = self.database.get_symbols()
        for symbol in symbols:
            self.navigator.add_asset(symbol, self.database.get_display_name(symbol) or None)
        spreads = self.database.load_spreads()
        for spread in spreads:
            self.navigator.add_spread(spread['name'])
        overlaps = self.database.load_overlaps()
        for overlap in overlaps:
            self.navigator.add_overlap(overlap['name'])
    
    def save_session(self):
        open_tabs = self.chart_tabs.get_open_tabs()
        current_tab = self.chart_tabs.get_current_symbol_from_tabs()
        self.database.save_session(open_tabs, current_tab)
        
        settings = {}
        
        current_tab_obj = self.chart_tabs.get_current_tab()
        if current_tab_obj:
            settings['bull_color'] = current_tab_obj.chart_view.bull_color
            settings['bear_color'] = current_tab_obj.chart_view.bear_color
        
        main_splitter_state = self.main_splitter.saveState()
        settings['main_splitter_state'] = bytes(main_splitter_state.toBase64()).decode()
        
        for symbol in open_tabs:
            tab = self.chart_tabs.tabs.get(symbol)
            if tab:
                view_state = tab.get_view_state()
                indicators = tab.get_indicators()
                xr = view_state.get('chart', {}).get('x_range', (0, 0))
                df_len = len(tab.chart_view.df) if tab.chart_view.df is not None else 0
                # never persist corrupted view ranges (right edge far beyond the
                # data); restoring already rejects them, keep them out of the DB
                if not (df_len and isinstance(xr[1], (int, float)) and xr[1] > df_len * 1.5):
                    self.database.save_chart_view_state(symbol, {
                        'x_min': xr[0],
                        'x_max': xr[1],
                        'y_min': view_state.get('chart', {}).get('y_range', (0, 0))[0],
                        'y_max': view_state.get('chart', {}).get('y_range', (0, 0))[1]
                    })
                self.database.save_chart_indicators(symbol, indicators)
                self.database.save_drawings(symbol, tab.chart_view.get_drawings())
                
                splitter_state = tab.splitter.saveState()
                settings[f'splitter_state_{symbol}'] = bytes(splitter_state.toBase64()).decode()
                
                self.database.save_chart_style(symbol, tab.chart_view.chart_style)
        
        self.database.save_settings(settings)
    
    def show_about(self):
        QMessageBox.about(
            self, 
            "About PyStalker",
            "PyStalker - Python/PyQt6 Stock Charting Tool\n\n"
            "A port of Qtstalker\n\n"
            "Features:\n"
            "- Candlestick charts\n"
            "- Multiple timeframes\n"
            "- Technical indicators (TALib)\n"
            "- Yahoo Finance data\n"
            "- CSV import\n"
            "- Data persistence with SQLite\n"
            "- Trendline drawing\n"
            "- Snap to OHLC values"
        )
    
    def on_draw_trendline(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            if not tab.chart_view.draw_mode:
                tab.chart_view.draw_mode = True
                self.draw_mode_action.setChecked(True)
            tab.chart_view.start_trendline_drawing()
            tab.chart_view.setFocus()
    
    def on_draw_hline(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.start_hline_drawing()
            tab.chart_view.setFocus()
    
    def on_draw_vline(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.start_vline_drawing()
            tab.chart_view.setFocus()
    
    def on_draw_asc_channel(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            if not tab.chart_view.draw_mode:
                tab.chart_view.draw_mode = True
                self.draw_mode_action.setChecked(True)
            tab.chart_view.start_asc_channel_drawing()
            tab.chart_view.setFocus()
    
    def on_draw_desc_channel(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            if not tab.chart_view.draw_mode:
                tab.chart_view.draw_mode = True
                self.draw_mode_action.setChecked(True)
            tab.chart_view.start_desc_channel_drawing()
            tab.chart_view.setFocus()
    
    def on_channel_scanner(self):
        """Trading > Channel Scanner: open the in-app channel scanner."""
        if self._channel_scanner_dialog is None:
            from .channel_scanner_dialog import ChannelScannerDialog
            self._channel_scanner_dialog = ChannelScannerDialog(self.database, self)
        self._channel_scanner_dialog.show()
        self._channel_scanner_dialog.raise_()
        self._channel_scanner_dialog.activateWindow()
        self._channel_scanner_dialog.run_scan()

    def on_supertrend(self):
        """Trading > Supertrend: open the in-app supertrend scanner."""
        if self._supertrend_dialog is None:
            from .supertrend_dialog import SupertrendDialog
            self._supertrend_dialog = SupertrendDialog(self.database, self)
        self._supertrend_dialog.show()
        self._supertrend_dialog.raise_()
        self._supertrend_dialog.activateWindow()
        self._supertrend_dialog.run_scan()
    
    def on_operations(self):
        """Trading > Operations: annotate and list trading operations."""
        if self._operations_dialog is None:
            from .operations_dialog import OperationsDialog
            self._operations_dialog = OperationsDialog(self)
        self._operations_dialog.show()
        self._operations_dialog.raise_()
        self._operations_dialog.activateWindow()
        self._operations_dialog.refresh()
    
    def on_automatic_channel(self):
        tab = self.chart_tabs.get_current_tab()
        if not tab:
            QMessageBox.information(self, "Automatic Channel",
                                    "Open a chart first to create an automatic channel.")
            return
        drawing = tab.chart_view.add_automatic_channel()
        if drawing is not None:
            kind = "ascending" if drawing['type'] == 'asc_channel' else "descending"
            suffix = ", including current month" if drawing.get('extended') else ""
            self.statusBar().showMessage(f"Automatic channel created ({kind}{suffix})", 4000)
        else:
            QMessageBox.information(self, "Automatic Channel",
                                    "No automatic channel was drawn: not enough data, or every "
                                    "candidate channel in the last year is broken by the current price.")
    
    def on_automatic_sr(self):
        tab = self.chart_tabs.get_current_tab()
        if not tab:
            QMessageBox.information(self, "Automatic S-R",
                                    "Open a chart first to draw automatic support/resistance lines.")
            return
        drawings = tab.chart_view.add_automatic_sr()
        if drawings:
            self.statusBar().showMessage(f"Automatic S-R: {len(drawings)} levels drawn", 4000)
        else:
            QMessageBox.information(self, "Automatic S-R",
                                    "No significant support/resistance levels were found: a level "
                                    "needs at least 3 price bounces along the history.")
    
    def on_clear_drawings(self):
        tab = self.chart_tabs.get_current_tab()
        if tab:
            tab.chart_view.push_undo()
            for drawing in tab.chart_view.drawings:
                if 'item' in drawing:
                    if drawing.get('type') == 'hline' and hasattr(drawing['item'], 'label'):
                        tab.chart_view.plot_widget.removeItem(drawing['item'].label)
                    tab.chart_view.plot_widget.removeItem(drawing['item'])
            tab.chart_view.drawings.clear()
            if tab.chart_view.preview_line is not None:
                tab.chart_view.plot_widget.removeItem(tab.chart_view.preview_line)
                tab.chart_view.preview_line = None
    
    def on_edit_drawings(self):
        from .drawing_dialog import EditDrawingsDialog
        tab = self.chart_tabs.get_current_tab()
        if not tab:
            return
        drawings = tab.chart_view.drawings
        if not drawings:
            QMessageBox.information(self, "Edit Drawings", "No drawings on current chart.")
            return
        dialog = EditDrawingsDialog(drawings, self)
        tab.chart_view.push_undo()
        if dialog.exec() == QDialog.DialogCode.Accepted:
            for item in dialog.get_removed_items():
                if hasattr(item, 'label'):
                    tab.chart_view.plot_widget.removeItem(item.label)
                tab.chart_view.plot_widget.removeItem(item)
            
            for d in drawings:
                if 'item' in d and d.get('color'):
                    item_obj = d['item']
                    if d.get('type') == 'hline' and hasattr(item_obj, 'setColor'):
                        item_obj.setColor(d['color'])
                    else:
                        item_obj.color = d['color']
                    item_obj.width = d.get('width', 1)
                    if d.get('type') in ('asc_channel', 'desc_channel'):
                        if hasattr(item_obj, 'setPoints'):
                            item_obj.setPoints(d.get('points', []))
                        if d.get('middle_color'):
                            item_obj.middle_color = d['middle_color']
                    else:
                        item_obj.generatePicture()
                        item_obj.update()
                    tab.chart_view.snap_drawing_points(d)
            tab.chart_view._update_hline_labels()
    
    def closeEvent(self, event):
        self.save_session()
        self.database.close()
        
        settings = QSettings("PyStalker", "PyStalker")
        settings.setValue("geometry", self.saveGeometry())
        settings.setValue("windowState", self.saveState())
        event.accept()


class TimeframeComboBox(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.addItems(BarData.BAR_LENGTHS)
        self.setCurrentText('1d')
        self.setMinimumWidth(60)