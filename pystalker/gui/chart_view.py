"""
PyStalker - Chart View using PyQtGraph for high performance
"""
import html
import math
import os
import numpy as np
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QMenu, QColorDialog
from PyQt6.QtCore import pyqtSignal, Qt, QTimer, QPointF
from PyQt6.QtGui import (QWheelEvent, QMouseEvent, QKeyEvent, QCursor, QPixmap,
                         QFont, QFontMetricsF)
import pyqtgraph as pg
import pandas as pd

from ..core.indicators import PlotLine
from .shared import PriceAxisItem

# the title block of the big graph box: the asset's name in TITLE_POINTS,
# and under it - centered, in a small line - where the asset's data comes
# from (Yahoo, Phemex or Pionex). The plotting library fixes the title's
# row at TITLE_ROW_PIXELS, which fits the name's line. With the small line
# the row is made only as high as the letters need: the margin above the
# text, the name's line and the small line's letters - the spare space of
# the lines and the margin below them are left out, as the library does
# for the name alone - so the graph box gives up little of its height
TITLE_POINTS = 14
SOURCE_POINTS = 8
SOURCE_COLOR = '#b8b8b8'
TITLE_ROW_PIXELS = 30
TITLE_MARGIN = 4              # the text block's margin (the same above and below)


class OverlayLine:
    def __init__(self, plot_line, visible=True, unique_name=None):
        self.plot_line = plot_line
        self.visible = visible
        self.unique_name = unique_name or plot_line.name


class TrendLineItem(pg.GraphicsObject):
    def __init__(self, points, x_min=0, x_max=1000, color='#FFD700', width=1):
        pg.GraphicsObject.__init__(self)
        self.points = list(points)
        self.x_min = x_min
        self.x_max = x_max
        self.color = color
        self.width = width
        self.show_endpoints = False
        self.generatePicture()
    
    def setXRange(self, x_min, x_max):
        self.x_min = x_min
        self.x_max = x_max
        self.generatePicture()
        self.update()
    
    def update_point(self, index, x, y):
        if 0 <= index < len(self.points):
            self.points[index] = (x, y)
            self.generatePicture()
            self.update()
    
    def generatePicture(self):
        self.picture = pg.QtGui.QPicture()
        p = pg.QtGui.QPainter(self.picture)
        pen = pg.mkPen(self.color, width=self.width)
        p.setPen(pen)
        
        if len(self.points) >= 2:
            x1, y1 = self.points[0]
            x2, y2 = self.points[1]
            
            if x2 != x1:
                slope = (y2 - y1) / (x2 - x1)
            else:
                slope = 0
            
            y_at_xmax = y1 + slope * (self.x_max - x1) if x2 != x1 else y1
            
            p.drawLine(pg.QtCore.QPointF(x1, y1),
                       pg.QtCore.QPointF(self.x_max, y_at_xmax))
        
        p.end()
    
    def paint(self, p, *args):
        p.drawPicture(0, 0, self.picture)
        if not self.show_endpoints:
            return
        p.setPen(pg.mkPen(self.color, width=2))
        p.setBrush(pg.QtGui.QBrush(pg.QtGui.QColor(self.color), Qt.BrushStyle.SolidPattern))
        if hasattr(self, 'parentItem') and self.parentItem():
            vb = self.parentItem().getViewBox()
        else:
            vb = None
            try:
                vb = self.getViewBox()
            except Exception:
                pass
        if vb:
            pixel_size = vb.viewPixelSize()
            rx = 6 * pixel_size[0]
            ry = 6 * pixel_size[1]
        else:
            rx = ry = 0.3
        for x, y in self.points:
            p.drawEllipse(pg.QtCore.QPointF(x, y), rx, ry)
    
    def boundingRect(self):
        return pg.QtCore.QRectF(self.picture.boundingRect())


class HLineItem(pg.GraphicsObject):
    def __init__(self, y, x_min=0, x_max=1000, color='#FFD700', width=1, label_suffix=''):
        pg.GraphicsObject.__init__(self)
        self.y = y
        self.x_min = x_min
        self.x_max = x_max
        self.color = color
        self.width = width
        self.label_suffix = label_suffix
        self.show_endpoints = False
        self.label = pg.TextItem('', color=pg.mkColor(color), anchor=(0, 0.5))
        self.label.setFont(pg.QtGui.QFont('Monospace', 8))
        self._update_label()
        self.generatePicture()
    
    def setY(self, y):
        self.y = y
        self._update_label()
        self.generatePicture()
        self.update()
    
    def setXRange(self, x_min, x_max):
        self.x_min = x_min
        self.x_max = x_max
        self.generatePicture()
        self.update()
    
    def _update_label(self):
        self.label.setText(f'{self.y:.2f}{self.label_suffix}')
        self.label.setColor(pg.mkColor(self.color))
    
    def setColor(self, color):
        self.color = color
        self._update_label()
        self.generatePicture()
        self.update()
    
    def update_label_position(self, x_pos):
        vb = None
        try:
            if hasattr(self, 'parentItem') and self.parentItem():
                vb = self.parentItem().getViewBox()
            else:
                vb = self.getViewBox()
        except Exception:
            pass
        if vb:
            pixel_size = vb.viewPixelSize()
            offset_y = 14 * pixel_size[1]
        else:
            offset_y = 0.5
        self.label.setPos(x_pos, self.y + offset_y)
    
    def generatePicture(self):
        self.picture = pg.QtGui.QPicture()
        p = pg.QtGui.QPainter(self.picture)
        pen = pg.mkPen(self.color, width=self.width)
        p.setPen(pen)
        p.drawLine(pg.QtCore.QPointF(self.x_min, self.y),
                   pg.QtCore.QPointF(self.x_max, self.y))
        p.end()
    
    def paint(self, p, *args):
        p.drawPicture(0, 0, self.picture)
        if not self.show_endpoints:
            return
        p.setPen(pg.mkPen(self.color, width=2))
        p.setBrush(pg.QtGui.QBrush(pg.QtGui.QColor(self.color), Qt.BrushStyle.SolidPattern))
        vb = None
        try:
            if hasattr(self, 'parentItem') and self.parentItem():
                vb = self.parentItem().getViewBox()
            else:
                vb = self.getViewBox()
        except Exception:
            pass
        if vb:
            pixel_size = vb.viewPixelSize()
            rx = 6 * pixel_size[0]
            ry = 6 * pixel_size[1]
            view_range = vb.viewRange()
            visible_x_min = view_range[0][0]
        else:
            rx = ry = 0.3
            visible_x_min = (self.x_min + self.x_max) / 2
        p.drawEllipse(pg.QtCore.QPointF(visible_x_min + rx * 2, self.y), rx, ry)
    
    def boundingRect(self):
        return pg.QtCore.QRectF(self.picture.boundingRect())


class VLineItem(pg.GraphicsObject):
    def __init__(self, x, y_min=-1e6, y_max=1e6, color='#FFD700', width=1):
        pg.GraphicsObject.__init__(self)
        self.x = x
        self.y_min = y_min
        self.y_max = y_max
        self.color = color
        self.width = width
        self.show_endpoints = False
        self.generatePicture()
    
    def setX(self, x):
        self.x = x
        self.generatePicture()
        self.update()
    
    def setYRange(self, y_min, y_max):
        self.y_min = y_min
        self.y_max = y_max
        self.generatePicture()
        self.update()
    
    def generatePicture(self):
        self.picture = pg.QtGui.QPicture()
        p = pg.QtGui.QPainter(self.picture)
        pen = pg.mkPen(self.color, width=self.width)
        p.setPen(pen)
        p.drawLine(pg.QtCore.QPointF(self.x, self.y_min),
                   pg.QtCore.QPointF(self.x, self.y_max))
        p.end()
    
    def paint(self, p, *args):
        p.drawPicture(0, 0, self.picture)
        if not self.show_endpoints:
            return
        p.setPen(pg.mkPen(self.color, width=2))
        p.setBrush(pg.QtGui.QBrush(pg.QtGui.QColor(self.color), Qt.BrushStyle.SolidPattern))
        vb = None
        try:
            if hasattr(self, 'parentItem') and self.parentItem():
                vb = self.parentItem().getViewBox()
            else:
                vb = self.getViewBox()
        except Exception:
            pass
        if vb:
            pixel_size = vb.viewPixelSize()
            rx = 6 * pixel_size[0]
            ry = 6 * pixel_size[1]
        else:
            rx = ry = 0.3
        p.drawEllipse(pg.QtCore.QPointF(self.x, (self.y_min + self.y_max) / 2), rx, ry)
    
    def boundingRect(self):
        return pg.QtCore.QRectF(self.picture.boundingRect())


class ChannelItem(pg.GraphicsObject):
    def __init__(self, points, color='#FFD700', width=1, x_min=0, x_max=1000, middle_color=None):
        pg.GraphicsObject.__init__(self)
        self.points = list(points)
        self.color = color
        self.width = width
        self.middle_color = middle_color
        self.x_min = x_min
        self.x_max = x_max
        self.show_endpoints = False
        self.generatePicture()

    def setPoints(self, points):
        self.points = list(points)
        self.generatePicture()
        self.update()

    def update_point(self, index, x, y):
        if 0 <= index < len(self.points):
            self.points[index] = (x, y)
            self.generatePicture()
            self.update()

    def setXRange(self, x_min, x_max):
        self.x_min = x_min
        self.x_max = x_max
        self.generatePicture()
        self.update()

    def _get_derived(self):
        b1x, b1y = self.points[0]
        b2x, b2y = self.points[1]
        height = self.points[2][1]
        if b2x != b1x:
            slope = (b2y - b1y) / (b2x - b1x)
        else:
            slope = 0
        t1x, t1y = b1x, b1y + height
        t2x, t2y = b2x, b2y + height
        m1x, m1y = b1x, b1y + height / 2
        m2x, m2y = b2x, b2y + height / 2
        mid_bx = (b1x + b2x) / 2
        mid_by = (b1y + b2y) / 2
        mid_tx = (t1x + t2x) / 2
        mid_ty = (t1y + t2y) / 2
        mid_lx = (b1x + t1x) / 2
        mid_ly = (b1y + t1y) / 2
        mid_rx = (b2x + t2x) / 2
        mid_ry = (b2y + t2y) / 2
        left_x = min(b1x, b2x)
        y_at_left = b1y + slope * (left_x - b1x) if b2x != b1x else b1y
        y_at_xmax = b1y + slope * (self.x_max - b1x) if b2x != b1x else b1y
        return {
            'bl': (b1x, b1y), 'br': (b2x, b2y),
            'tl': (t1x, t1y), 'tr': (t2x, t2y),
            'ml': (m1x, m1y), 'mr': (m2x, m2y),
            'mid_bottom': (mid_bx, mid_by), 'mid_top': (mid_tx, mid_ty),
            'mid_left': (mid_lx, mid_ly), 'mid_right': (mid_rx, mid_ry),
            'bottom_line': ((left_x, y_at_left), (self.x_max, y_at_xmax)),
            'top_line': ((left_x, y_at_left + height), (self.x_max, y_at_xmax + height)),
            'middle_line': ((left_x, y_at_left + height / 2), (self.x_max, y_at_xmax + height / 2)),
        }

    def generatePicture(self):
        self.picture = pg.QtGui.QPicture()
        p = pg.QtGui.QPainter(self.picture)
        d = self._get_derived()
        pen = pg.mkPen(self.color, width=self.width)
        p.setPen(pen)
        bs, be = d['bottom_line']
        p.drawLine(pg.QtCore.QPointF(bs[0], bs[1]), pg.QtCore.QPointF(be[0], be[1]))
        ts, te = d['top_line']
        p.drawLine(pg.QtCore.QPointF(ts[0], ts[1]), pg.QtCore.QPointF(te[0], te[1]))
        mid_pen = pg.mkPen(self.middle_color or self.color, width=max(1, self.width - 1))
        mid_pen.setStyle(pg.QtCore.Qt.PenStyle.DashLine)
        p.setPen(mid_pen)
        ms, me = d['middle_line']
        p.drawLine(pg.QtCore.QPointF(ms[0], ms[1]), pg.QtCore.QPointF(me[0], me[1]))
        p.end()

    def paint(self, p, *args):
        p.drawPicture(0, 0, self.picture)
        if not self.show_endpoints:
            return
        p.setPen(pg.mkPen(self.color, width=2))
        p.setBrush(pg.QtGui.QBrush(pg.QtGui.QColor(self.color), Qt.BrushStyle.SolidPattern))
        vb = None
        try:
            if hasattr(self, 'parentItem') and self.parentItem():
                vb = self.parentItem().getViewBox()
            else:
                vb = self.getViewBox()
        except Exception:
            pass
        if vb:
            pixel_size = vb.viewPixelSize()
            rx = 6 * pixel_size[0]
            ry = 6 * pixel_size[1]
        else:
            rx = ry = 0.3
        d = self._get_derived()
        control_points = [
            d['bl'], d['br'], d['tl'], d['tr'],
            d['mid_bottom'], d['mid_top'], d['mid_left'], d['mid_right'],
        ]
        for cx, cy in control_points:
            p.drawEllipse(pg.QtCore.QPointF(cx, cy), rx, ry)

    def boundingRect(self):
        return pg.QtCore.QRectF(self.picture.boundingRect())


class ChartView(QWidget):
    indicator_added = pyqtSignal(str)
    indicator_visibility_changed = pyqtSignal(str, bool)
    line_visibility_changed = pyqtSignal(str, str, bool)
    range_changed = pyqtSignal(float, float, object)
    colors_changed = pyqtSignal()
    chartStyleChanged = pyqtSignal(str)
    spreadStartDateChangeRequested = pyqtSignal()
    overlapAssetsChangeRequested = pyqtSignal()
    drawModeToggled = pyqtSignal(bool)
    drawingDoubleClicked = pyqtSignal(object)
    limitDateChanged = pyqtSignal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.df = None
        self._full_df = None
        self._limit_date = None
        self.symbol = None
        self.is_spread = False
        self.spread_symbol1 = ''
        self.spread_symbol2 = ''
        self.spread_color1 = '#00BFFF'
        self.spread_color2 = '#FF6B6B'
        self.spread_diff_color = '#FFFFFF'
        self.spread_curve_diff = None
        self.spread_legend1 = None
        self.spread_legend2 = None
        self.spread_legend_diff = None
        # an overlap: any number of assets' percent lines in one chart
        # (the is_spread machinery's any-N sibling; no Diff line)
        self.is_overlap = False
        self.overlap_symbols = []
        self.overlap_colors = []
        self.overlap_curves = []
        self.overlap_legends = []
        self.overlay_lines = []
        self.indicator_curves = []
        self.drawings = []
        # the title shown in the big graph box: the personalized display
        # name when the asset has one, the official symbol otherwise; and
        # under it, in a small line, where the asset's data comes from
        # (None for a chart that mixes several assets: a spread, an overlap)
        self.title_text = None
        self.source_text = None
        self.drawing_trendline = False
        self._drawing_type = 'trendline'
        self._needs_view_reset = False
        self.trendline_points = []
        self.snap_mode = None
        self.preview_line = None
        self._dragging_drawing = None
        self._dragging_point_idx = None
        self._drag_start_pos = None
        self._drag_start_points = None
        self.bull_color = '#55aaff'
        self.bear_color = '#ef5350'
        self.chart_style = 'candlestick'
        self.line_color = '#4a90d9'
        self._drawing_context_hit = None
        self._ignore_context_menu = False
        self._draw_mode = False
        self._show_endpoints = False
        self._undo_stack = []
        self._undo_max = 10
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        pg.setConfigOption('background', '#1e1e1e')
        pg.setConfigOption('foreground', 'w')
        pg.setConfigOption('useOpenGL', True)
        pg.setConfigOption('enableExperimental', True)
        
        self.plot_widget = pg.PlotWidget()
        # PlotItem-level auto peak downsampling: applied to every curve added
        # to this plot by PlotItem.addItem (per-curve calls get overridden).
        self.plot_widget.plotItem.setDownsampling(auto=True, mode='peak')
        self.plot_widget.setBackground('#1e1e1e')
        self.plot_widget.showGrid(x=True, y=True, alpha=0.3)
        
        left_axis = self.plot_widget.getAxis('left')
        left_axis.setStyle(showValues=False)
        
        price_axis = PriceAxisItem(orientation='right')
        price_axis.setStyle(showValues=True)
        price_axis.setZValue(1000)
        self.plot_widget.setAxisItems({'right': price_axis})
        
        self.view_box = self.plot_widget.plotItem.vb
        
        self.plot_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.plot_widget.customContextMenuRequested.connect(self.show_context_menu)
        
        self.view_box.sigXRangeChanged.connect(self.update_date_ticks)
        self.view_box.sigYRangeChanged.connect(self.update_info_position)
        self.view_box.sigXRangeChanged.connect(self.adjust_volume_height)
        self.view_box.sigYRangeChanged.connect(self.adjust_volume_height)
        self.view_box.sigXRangeChanged.connect(self.update_ohlc_legend_position)
        
        self.volume_view_box = pg.ViewBox()
        self.volume_view_box.setYRange(0, 1, padding=0)
        self.plot_widget.scene().addItem(self.volume_view_box)
        self.plot_widget.plotItem.vb.setXLink(self.volume_view_box)
        
        layout.addWidget(self.plot_widget)
        
        self.info_text = pg.TextItem("", color='#FFFF00', anchor=(0, 0))
        self.info_text.setFont(pg.QtGui.QFont('monospace', 10))
        self.plot_widget.addItem(self.info_text, ignoreBounds=True)
        
        # Full-view crosshair: two dashed lines spanning the whole visible
        # graph, following the mouse for quick value comparison.
        # When active it replaces the mouse cursor (toolbar Crosshair toggle).
        # OFF by default: the normal mouse cursor unless the user activates it.
        self.crosshair_enabled = False
        crosshair_pen = pg.mkPen((255, 255, 255, 110), width=1, style=Qt.PenStyle.DashLine)
        self.crosshair_h = pg.InfiniteLine(angle=0, movable=False, pen=crosshair_pen, hoverPen=crosshair_pen)
        self.crosshair_v = pg.InfiniteLine(angle=90, movable=False, pen=crosshair_pen, hoverPen=crosshair_pen)
        self.crosshair_h.setZValue(10)
        self.crosshair_v.setZValue(10)
        self.crosshair_h.setVisible(False)
        self.crosshair_v.setVisible(False)
        self.plot_widget.addItem(self.crosshair_h, ignoreBounds=True)
        self.plot_widget.addItem(self.crosshair_v, ignoreBounds=True)
        
        # Crosshair price tag drawn on the right price axis (TradingView style):
        # shows the current crosshair price in the ruler while the crosshair is
        # active. Added to the scene (never parented to the axis, which is
        # destroyed on every redraw - see the blank-chart fix).
        self.crosshair_price_label = pg.TextItem('', color='#000000', anchor=(1, 0.5),
                                                 border=pg.mkColor('#8A8A8A'),
                                                 fill=pg.mkColor('#FFFFFF'))
        self.crosshair_price_label.setFont(pg.QtGui.QFont('monospace', 8))
        self.crosshair_price_label.setZValue(1001)
        self.crosshair_price_label.setVisible(False)
        
        # Last close price tag on the right price axis (bright red, always
        # visible while the last close is inside the visible price range).
        # Also scene-attached; positioned over the axis in scene coordinates
        # and kept in sync with vertical panning/zooming.
        self.last_close_label = pg.TextItem('', color='#FFFFFF', anchor=(1, 0.5),
                                            border=pg.mkColor('#B30000'),
                                            fill=pg.mkColor('#FF0000'))
        self.last_close_label.setFont(pg.QtGui.QFont('monospace', 8))
        self.last_close_label.setZValue(1000)
        self.last_close_label.setVisible(False)
        
        plot_widget_proxy = pg.SignalProxy(self.plot_widget.scene().sigMouseMoved, 
                                           rateLimit=60, slot=self.mouse_moved)
        self._mouse_proxy = plot_widget_proxy
        
        self.plot_widget.viewport().installEventFilter(self)
        
        self.candlestick_item = None
        self.volume_item = None
        self.line_curve = None
        self.spread_curve2 = None
        self.visible_bars = 450
        self.scroll_speed = 50
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
    
    def eventFilter(self, obj, event):
        if obj is self.plot_widget.viewport():
            if event.type() == QMouseEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                scene_pos = self.plot_widget.mapToScene(event.position().toPoint())
                pos = self.plot_widget.plotItem.vb.mapSceneToView(QPointF(scene_pos))
                hit = self._hit_test_at(pos.x(), pos.y())
                if hit:
                    self.drawingDoubleClicked.emit(hit)
                    return True
            elif event.type() == QMouseEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.RightButton:
                scene_pos = self.plot_widget.mapToScene(event.position().toPoint())
                pos = self.plot_widget.plotItem.vb.mapSceneToView(QPointF(scene_pos))
                hit = self._hit_test_at(pos.x(), pos.y())
                if hit:
                    self._drawing_context_hit = hit
        return super().eventFilter(obj, event)
    
    def showEvent(self, event):
        super().showEvent(event)
        if self._needs_view_reset and self.df is not None and not self.df.empty:
            self._needs_view_reset = False
            self._apply_default_view()
            self.update_date_ticks()
            self.adjust_volume_height()
    
    def start_trendline_drawing(self):
        if not self._draw_mode:
            return
        self._drawing_type = 'trendline'
        self.drawing_trendline = True
        self.trendline_points = []
        self.plot_widget.setMouseEnabled(x=False, y=False)
        self.info_text.setText("Trendline: Click first point (Press ESC to cancel)")
        self.update_info_position()
    
    def start_hline_drawing(self):
        if not self._draw_mode:
            self.draw_mode = True
            self.drawModeToggled.emit(True)
        self._drawing_type = 'hline'
        self.drawing_trendline = True
        self.trendline_points = []
        self.plot_widget.setMouseEnabled(x=False, y=False)
        self.info_text.setText("HLine: Click to place horizontal line (Press ESC to cancel)")
        self.update_info_position()
    
    def start_vline_drawing(self):
        if not self._draw_mode:
            self.draw_mode = True
            self.drawModeToggled.emit(True)
        self._drawing_type = 'vline'
        self.drawing_trendline = True
        self.trendline_points = []
        self.plot_widget.setMouseEnabled(x=False, y=False)
        self.info_text.setText("VLine: Click to place vertical line (Press ESC to cancel)")
        self.update_info_position()
    
    def start_asc_channel_drawing(self):
        if not self._draw_mode:
            self.draw_mode = True
            self.drawModeToggled.emit(True)
        self._drawing_type = 'asc_channel'
        self.drawing_trendline = True
        self.trendline_points = []
        self.plot_widget.setMouseEnabled(x=False, y=False)
        self.info_text.setText("Asc Channel: Click first corner point (Press ESC to cancel)")
        self.update_info_position()
    
    def start_desc_channel_drawing(self):
        if not self._draw_mode:
            self.draw_mode = True
            self.drawModeToggled.emit(True)
        self._drawing_type = 'desc_channel'
        self.drawing_trendline = True
        self.trendline_points = []
        self.plot_widget.setMouseEnabled(x=False, y=False)
        self.info_text.setText("Desc Channel: Click first corner point (Press ESC to cancel)")
        self.update_info_position()
    
    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_T:
            if self._draw_mode:
                self.drawing_trendline = True
                self.trendline_points = []
                self.info_text.setText("Drawing trendline - Click to set start point")
                self.update_info_position()
            else:
                self.start_trendline_drawing()
        elif event.key() == Qt.Key.Key_Escape:
            if self._draw_mode:
                if self.drawing_trendline:
                    self.cancel_trendline()
                else:
                    self._draw_mode = False
                    self.draw_mode = False
                    self.drawModeToggled.emit(False)
            else:
                self.cancel_trendline()
        elif event.key() == Qt.Key.Key_Y:
            self.show_last_year()
        elif event.key() == Qt.Key.Key_O:
            self.snap_mode = 'open'
            self.info_text.setText("Snap mode: Open")
        elif event.key() == Qt.Key.Key_H:
            self.snap_mode = 'high'
            self.info_text.setText("Snap mode: High")
        elif event.key() == Qt.Key.Key_L:
            self.snap_mode = 'low'
            self.info_text.setText("Snap mode: Low")
        elif event.key() == Qt.Key.Key_C:
            self.snap_mode = 'close'
            self.info_text.setText("Snap mode: Close")
        elif event.key() == Qt.Key.Key_N:
            self.snap_mode = None
            self.info_text.setText("Snap mode: None")
        else:
            super().keyPressEvent(event)
    
    def show_context_menu(self, pos):
        if self._ignore_context_menu:
            return
        
        drawing = self._drawing_context_hit
        if drawing:
            self._drawing_context_hit = None
            drawing_type = drawing.get('type', 'trendline')
            if drawing_type == 'trendline':
                label = "Trendline Settings"
            elif drawing_type == 'hline':
                label = "Horizontal Line Settings"
            elif drawing_type == 'vline':
                label = "Vertical Line Settings"
            elif drawing_type == 'asc_channel':
                label = "Ascending Channel Settings"
            elif drawing_type == 'desc_channel':
                label = "Descending Channel Settings"
            else:
                label = "Drawing Settings"
            menu = QMenu(self)
            settings_action = menu.addAction(label)
            copy_action = menu.addAction("Copy Drawing")
            remove_action = menu.addAction("Remove")
            action = menu.exec(self.plot_widget.mapToGlobal(pos))
            if action == settings_action:
                self.drawingDoubleClicked.emit(drawing)
            elif action == copy_action:
                self._copy_drawing(drawing)
            elif action == remove_action:
                self.push_undo()
                if 'item' in drawing:
                    if drawing.get('type') == 'hline' and hasattr(drawing['item'], 'label'):
                        self.plot_widget.removeItem(drawing['item'].label)
                    self.plot_widget.removeItem(drawing['item'])
                self.drawings.remove(drawing)
            return
        
        menu = QMenu(self)
        
        if self.is_overlap:
            # one color action per asset line, in the overlap's order
            overlap_color_actions = []
            for i, sym in enumerate(self.overlap_symbols):
                overlap_color_actions.append(
                    menu.addAction(f"Change {sym} Color"))
            menu.addSeparator()
            change_assets = menu.addAction("Change Assets...")
            change_start_date = menu.addAction("Change Start Date")
        elif self.is_spread:
            change_color1 = menu.addAction(f"Change {self.spread_symbol1} Color")
            change_color2 = menu.addAction(f"Change {self.spread_symbol2} Color")
            menu.addSeparator()
            change_start_date = menu.addAction("Change Start Date")
        else:
            change_bull_color = menu.addAction("Change Bull Color")
            change_bear_color = menu.addAction("Change Bear Color")
        
        action = menu.exec(self.plot_widget.mapToGlobal(pos))
        
        if self.is_overlap:
            for i, color_action in enumerate(overlap_color_actions):
                if action == color_action:
                    menu.close()
                    self._ignore_context_menu = True
                    color = QColorDialog.getColor(
                        pg.QtGui.QColor(self.overlap_colors[i]), self,
                        f"Select {self.overlap_symbols[i]} Color")
                    if color.isValid():
                        self.overlap_colors[i] = color.name()
                        if i == 0:
                            # asset 1's line is the main line curve
                            self.line_color = color.name()
                        if i < len(self.overlap_legends) and self.overlap_legends[i]:
                            self.overlap_legends[i].setColor(color.name())
                        self.plot_candlesticks(self.df, self.symbol)
                        self.colors_changed.emit()
                    QTimer.singleShot(100, lambda: setattr(self, '_ignore_context_menu', False))
                    return
            if action == change_assets:
                self.overlapAssetsChangeRequested.emit()
            if action == change_start_date:
                self.spreadStartDateChangeRequested.emit()
        elif self.is_spread:
            if action == change_color1:
                menu.close()
                self._ignore_context_menu = True
                color = QColorDialog.getColor(pg.QtGui.QColor(self.spread_color1), self, f"Select {self.spread_symbol1} Color")
                if color.isValid():
                    self.spread_color1 = color.name()
                    self.line_color = color.name()
                    if self.spread_legend1:
                        self.spread_legend1.setColor(color.name())
                    self.plot_candlesticks(self.df, self.symbol)
                    self.colors_changed.emit()
                QTimer.singleShot(100, lambda: setattr(self, '_ignore_context_menu', False))
            elif action == change_color2:
                menu.close()
                self._ignore_context_menu = True
                color = QColorDialog.getColor(pg.QtGui.QColor(self.spread_color2), self, f"Select {self.spread_symbol2} Color")
                if color.isValid():
                    self.spread_color2 = color.name()
                    if self.spread_legend2:
                        self.spread_legend2.setColor(color.name())
                    self.plot_candlesticks(self.df, self.symbol)
                    self.colors_changed.emit()
                QTimer.singleShot(100, lambda: setattr(self, '_ignore_context_menu', False))
            elif action == change_start_date:
                self.spreadStartDateChangeRequested.emit()
        else:
            if action == change_bull_color:
                menu.close()
                self._ignore_context_menu = True
                color = QColorDialog.getColor(pg.QtGui.QColor(self.bull_color), self, "Select Bull Color")
                if color.isValid():
                    self.bull_color = color.name()
                    self.plot_candlesticks(self.df, self.symbol)
                    self.colors_changed.emit()
                QTimer.singleShot(100, lambda: setattr(self, '_ignore_context_menu', False))
            elif action == change_bear_color:
                menu.close()
                self._ignore_context_menu = True
                color = QColorDialog.getColor(pg.QtGui.QColor(self.bear_color), self, "Select Bear Color")
                if color.isValid():
                    self.bear_color = color.name()
                    self.plot_candlesticks(self.df, self.symbol)
                    self.colors_changed.emit()
                QTimer.singleShot(100, lambda: setattr(self, '_ignore_context_menu', False))
    
    def set_colors(self, bull_color: str, bear_color: str):
        self.bull_color = bull_color
        self.bear_color = bear_color
    
    def _copy_drawing(self, drawing):
        self.push_undo()
        import copy
        drawing_type = drawing.get('type', 'trendline')
        color = drawing.get('color', '#FFD700')
        width = drawing.get('width', 1)
        snap = drawing.get('snap', '')
        x_min = -10
        x_max = len(self.df) + 10 if self.df is not None else 1000
        
        view_range = self.view_box.viewRange()
        offset_x = (view_range[0][1] - view_range[0][0]) * 0.02
        offset_y = (view_range[1][1] - view_range[1][0]) * 0.03
        
        if drawing_type == 'hline':
            orig_y = drawing['points'][0][1] if drawing.get('points') else 0
            new_y = orig_y + offset_y
            suffix = copy.deepcopy(drawing.get('params', {})).get('label_suffix', '')
            item = HLineItem(new_y, x_min, x_max, color, width, label_suffix=suffix)
            item.show_endpoints = self._draw_mode
            self.plot_widget.addItem(item)
            self.plot_widget.addItem(item.label, ignoreBounds=True)
            self.drawings.append({
                'type': 'hline',
                'item': item,
                'points': [(0, new_y)],
                'color': color,
                'snap': '',
                'params': copy.deepcopy(drawing.get('params', {})),
                'width': width
            })
        elif drawing_type == 'vline':
            orig_x = drawing['points'][0][0] if drawing.get('points') else 0
            new_x = int(round(orig_x + offset_x))
            item = VLineItem(new_x, -1e6, 1e6, color, width)
            item.show_endpoints = self._draw_mode
            self.plot_widget.addItem(item)
            self.drawings.append({
                'type': 'vline',
                'item': item,
                'points': [(new_x, 0)],
                'color': color,
                'snap': '',
                'params': copy.deepcopy(drawing.get('params', {})),
                'width': width
            })
        elif drawing_type in ('asc_channel', 'desc_channel'):
            orig_points = drawing.get('points', [])
            if len(orig_points) < 3:
                return
            new_points = [(int(round(px + offset_x)), py + offset_y) for px, py in orig_points[:2]]
            new_points.append((0, orig_points[2][1]))
            x_min = -10
            x_max = len(self.df) + 10 if self.df is not None else 1000
            middle_color = drawing.get('middle_color', '#808080')
            item = ChannelItem(new_points, color, width, x_min, x_max, middle_color=middle_color)
            item.show_endpoints = self._draw_mode
            self.plot_widget.addItem(item)
            self.drawings.append({
                'type': drawing_type,
                'item': item,
                'points': new_points,
                'color': color,
                'snap': '',
                'params': copy.deepcopy(drawing.get('params', {})),
                'width': width,
                'middle_color': middle_color
            })
        else:
            orig_points = drawing.get('points', [])
            if len(orig_points) < 2:
                return
            new_points = [(int(round(px + offset_x)), py + offset_y) for px, py in orig_points]
            item = TrendLineItem(new_points, x_min, x_max, color, width)
            item.show_endpoints = self._draw_mode
            self.plot_widget.addItem(item)
            self.drawings.append({
                'type': 'trendline',
                'item': item,
                'points': new_points,
                'color': color,
                'snap': '',
                'params': copy.deepcopy(drawing.get('params', {})),
                'width': width
            })
        
        if drawing_type == 'hline':
            self._update_hline_labels()
        
        self.plot_widget.update()
    
    def _snap_y(self, x, y, snap_mode=None):
        if self.df is None or not snap_mode:
            return x, y
        x_idx = int(round(x))
        column_map = {'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close'}
        col = column_map.get(snap_mode)
        if col and 0 <= x_idx < len(self.df):
            y = float(self.df[col].iloc[x_idx])
            x = x_idx
        return x, y

    def snap_drawing_points(self, drawing):
        if self.df is None or self.df.empty:
            return
        snap = drawing.get('snap', '') or self.snap_mode
        if not snap:
            return
        drawing_type = drawing.get('type', 'trendline')
        if drawing_type == 'hline':
            _, y = drawing['points'][0]
            x_idx = 0
            sx, sy = self._snap_y(x_idx, y, snap)
            drawing['points'] = [(0, sy)]
            drawing['item'].y = sy
            drawing['item'].generatePicture()
            drawing['item'].update()
        elif drawing_type == 'vline':
            drawing['points'] = [(drawing['points'][0][0], 0)]
        elif drawing_type in ('asc_channel', 'desc_channel'):
            pass
        else:
            new_points = []
            for px, py in drawing['points']:
                sx, sy = self._snap_y(px, py, snap)
                new_points.append((sx, sy))
            drawing['points'] = new_points
            drawing['item'].points = new_points
            drawing['item'].generatePicture()
            drawing['item'].update()
    
    @property
    def draw_mode(self):
        return self._draw_mode
    
    @draw_mode.setter
    def draw_mode(self, enabled):
        self._draw_mode = enabled
        self._show_endpoints = enabled
        if enabled:
            self.plot_widget.setMouseEnabled(x=False, y=False)
            self.info_text.setText("DRAW MODE - Left click: draw | ESC: exit")
            self.update_info_position()
            self._set_crosshair_visible(False)
            crosshair_pixmap = QPixmap(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'assets', 'crosshair.xpm'))
            if crosshair_pixmap.isNull():
                self.plot_widget.setCursor(Qt.CursorShape.CrossCursor)
            else:
                self.plot_widget.setCursor(QCursor(crosshair_pixmap, 8, 8))
        else:
            self.releaseMouse()
            self.plot_widget.setMouseEnabled(x=True, y=True)
            self.plot_widget.setCursor(Qt.CursorShape.ArrowCursor)
            self.drawing_trendline = False
            self.trendline_points = []
            if self.preview_line is not None:
                self.plot_widget.removeItem(self.preview_line)
                self.preview_line = None
            self._dragging_drawing = None
            self._dragging_point_idx = None
            self.info_text.setText("")
        for drawing in self.drawings:
            if 'item' in drawing:
                drawing['item'].show_endpoints = enabled
                drawing['item'].update()
                drawing_type = drawing.get('type', 'trendline')
                if drawing_type == 'hline':
                    x_min = -10
                    x_max = len(self.df) + 10 if self.df is not None else 1000
                    drawing['item'].setXRange(x_min, x_max)
                elif drawing_type == 'vline':
                    view_range = self.view_box.viewRange()
                    drawing['item'].setYRange(view_range[1][0] - 100, view_range[1][1] + 100)
                elif drawing_type == 'trendline':
                    x_min = -10
                    x_max = len(self.df) + 10 if self.df is not None else 1000
                    drawing['item'].setXRange(x_min, x_max)
                elif drawing_type in ('asc_channel', 'desc_channel'):
                    x_min = -10
                    x_max = len(self.df) + 10 if self.df is not None else 1000
                    drawing['item'].setXRange(x_min, x_max)
    
    def cancel_trendline(self):
        self.drawing_trendline = False
        self.trendline_points = []
        if self.preview_line is not None:
            self.plot_widget.removeItem(self.preview_line)
            self.preview_line = None
        if self._draw_mode:
            self.info_text.setText("DRAW MODE - Left click: draw | ESC: exit")
            self.update_info_position()
        else:
            self.plot_widget.setMouseEnabled(x=True, y=True)
            self.info_text.setText("")
    
    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._draw_mode:
                if self.drawing_trendline:
                    self.handle_drawing_click(event)
                    event.accept()
                    return
                hit = self._hit_test_drawing_endpoint(event)
                if hit:
                    self.push_undo()
                    self._dragging_drawing = hit[0]
                    self._dragging_point_idx = hit[1]
                    self.grabMouse()
                    event.accept()
                    return
                hit_line = self._hit_test_drawing_line(event)
                if hit_line:
                    drawing_type = hit_line.get('type', 'trendline')
                    hit_endpoint = self._hit_test_drawing_endpoint(event)
                    if hit_endpoint:
                        self.push_undo()
                        self._dragging_drawing = hit_endpoint[0]
                        self._dragging_point_idx = hit_endpoint[1]
                        self.grabMouse()
                    else:
                        if drawing_type in ('trendline', 'asc_channel', 'desc_channel'):
                            self.push_undo()
                            self._dragging_drawing = hit_line
                            self._dragging_point_idx = -1
                            self._drag_start_pos = self.plot_widget.plotItem.vb.mapSceneToView(QPointF(event.pos()))
                            self._drag_start_points = [tuple(p) for p in hit_line.get('points', [])]
                            self.grabMouse()
                        else:
                            self._dragging_drawing = None
                            self._dragging_point_idx = None
                    event.accept()
                    return
                if self.drawing_trendline:
                    self.handle_drawing_click(event)
                    event.accept()
                    return
                self.draw_mode = False
                self.drawModeToggled.emit(False)
                event.accept()
                return
            elif self.drawing_trendline:
                self.handle_drawing_click(event)
                event.accept()
                return
            else:
                hit_endpoint = self._hit_test_drawing_endpoint(event)
                hit_line = self._hit_test_drawing_line(event)
                if hit_endpoint:
                    self.push_undo()
                    self.draw_mode = True
                    self.drawModeToggled.emit(True)
                    self._dragging_drawing = hit_endpoint[0]
                    self._dragging_point_idx = hit_endpoint[1]
                    self.grabMouse()
                    event.accept()
                    return
                elif hit_line:
                    drawing_type = hit_line.get('type', 'trendline')
                    if drawing_type in ('trendline', 'asc_channel', 'desc_channel'):
                        self.push_undo()
                        self.draw_mode = True
                        self.drawModeToggled.emit(True)
                        self._dragging_drawing = hit_line
                        self._dragging_point_idx = -1
                        self._drag_start_pos = self.plot_widget.plotItem.vb.mapSceneToView(QPointF(event.pos()))
                        self._drag_start_points = [tuple(p) for p in hit_line.get('points', [])]
                        self.grabMouse()
                    else:
                        self.draw_mode = True
                        self.drawModeToggled.emit(True)
                    event.accept()
                    return
        super().mousePressEvent(event)
    
    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging_drawing is not None:
            self._dragging_drawing = None
            self._dragging_point_idx = None
            self.releaseMouse()
            event.accept()
            return
        super().mouseReleaseEvent(event)
    
    def mouseDoubleClickEvent(self, event: QMouseEvent):
        super().mouseDoubleClickEvent(event)
    
    def mouseMoveEvent(self, event: QMouseEvent):
        if self._dragging_drawing is not None and self._draw_mode:
            self._handle_drawing_drag(event)
            return
        super().mouseMoveEvent(event)
    
    def _get_next_drawing_color(self):
        return '#FFFFFF'
    
    def _channel_control_points(self, drawing):
        points = drawing.get('points', [])
        if len(points) < 3:
            return []
        b1x, b1y = points[0]
        b2x, b2y = points[1]
        height = points[2][1]
        t1x, t1y = b1x, b1y + height
        t2x, t2y = b2x, b2y + height
        mid_bx = (b1x + b2x) / 2
        mid_by = (b1y + b2y) / 2
        mid_tx = (t1x + t2x) / 2
        mid_ty = (t1y + t2y) / 2
        mid_lx = (b1x + t1x) / 2
        mid_ly = (b1y + t1y) / 2
        mid_rx = (b2x + t2x) / 2
        mid_ry = (b2y + t2y) / 2
        return [
            (b1x, b1y, 'bl'), (b2x, b2y, 'br'),
            (t1x, t1y, 'tl'), (t2x, t2y, 'tr'),
            (mid_bx, mid_by, 'mid_b'), (mid_tx, mid_ty, 'mid_t'),
            (mid_lx, mid_ly, 'mid_l'), (mid_rx, mid_ry, 'mid_r'),
        ]

    def _hit_test_at(self, mx, my):
        view_range = self.view_box.viewRange()
        x_range = view_range[0][1] - view_range[0][0]
        y_range = view_range[1][1] - view_range[1][0]
        view_w = self.view_box.size().width()
        view_h = self.view_box.size().height()
        hit_radius_x = (x_range / view_w) * 10 if view_w > 0 else 1
        hit_radius_y = (y_range / view_h) * 10 if view_h > 0 else 1
        threshold_y = (y_range / view_h) * 4 if view_h > 0 else 1
        threshold_x = (x_range / view_w) * 4 if view_w > 0 else 1
        
        for drawing in self.drawings:
            if 'item' not in drawing:
                continue
            drawing_type = drawing.get('type', 'trendline')
            if drawing_type in ('asc_channel', 'desc_channel'):
                cps = self._channel_control_points(drawing)
                for cx, cy, _ in cps:
                    if abs(mx - cx) < hit_radius_x and abs(my - cy) < hit_radius_y:
                        return drawing
            else:
                for i, (px, py) in enumerate(drawing['points']):
                    if abs(mx - px) < hit_radius_x and abs(my - py) < hit_radius_y:
                        return drawing
        
        for drawing in self.drawings:
            if 'item' not in drawing:
                continue
            drawing_type = drawing.get('type', 'trendline')
            if drawing_type == 'hline':
                hy = drawing['points'][0][1] if drawing.get('points') else None
                if hy is not None and abs(my - hy) < threshold_y:
                    return drawing
            elif drawing_type == 'vline':
                vx = drawing['points'][0][0] if drawing.get('points') else None
                if vx is not None and abs(mx - vx) < threshold_x:
                    return drawing
            elif drawing_type in ('asc_channel', 'desc_channel'):
                points = drawing.get('points', [])
                if len(points) < 3:
                    continue
                b1x, b1y = points[0]
                b2x, b2y = points[1]
                height = points[2][1]
                if b2x == b1x:
                    continue
                slope = (b2y - b1y) / (b2x - b1x)
                for line_y_offset in [0, height, height / 2]:
                    base_y = b1y + line_y_offset
                    y_at_mx = base_y + slope * (mx - b1x)
                    dist = abs(my - y_at_mx)
                    if dist < threshold_y:
                        return drawing
            else:
                if len(drawing.get('points', [])) < 2:
                    continue
                p1 = drawing['points'][0]
                p2 = drawing['points'][1]
                x1, y1 = p1
                x2, y2 = p2
                dx = x2 - x1
                dy = y2 - y1
                length_sq = dx * dx + dy * dy
                if length_sq == 0:
                    continue
                t = ((mx - x1) * dx + (my - y1) * dy) / length_sq
                t = max(0, t)
                proj_y = y1 + t * dy
                dist_x = abs(mx - (x1 + t * dx))
                dist_y = abs(my - proj_y)
                if dist_y < threshold_y and dist_x < threshold_x * 3:
                    return drawing
        return None
    
    def _hit_test_drawing_endpoint(self, event):

        pos = self.plot_widget.plotItem.vb.mapSceneToView(QPointF(event.pos()))
        mx, my = pos.x(), pos.y()
        view_range = self.view_box.viewRange()
        x_range = view_range[0][1] - view_range[0][0]
        y_range = view_range[1][1] - view_range[1][0]
        view_w = self.view_box.size().width()
        view_h = self.view_box.size().height()
        hit_radius_x = (x_range / view_w) * 10 if view_w > 0 else 1
        hit_radius_y = (y_range / view_h) * 10 if view_h > 0 else 1
        
        for drawing in self.drawings:
            if 'item' not in drawing:
                continue
            drawing_type = drawing.get('type', 'trendline')
            if drawing_type == 'hline':
                py = drawing['points'][0][1] if drawing.get('points') else None
                if py is not None and abs(my - py) < hit_radius_y:
                    if abs(mx - view_range[0][0]) < hit_radius_x * 3:
                        return (drawing, 0)
            elif drawing_type == 'vline':
                px = drawing['points'][0][0] if drawing.get('points') else None
                if px is not None and abs(mx - px) < hit_radius_x:
                    return (drawing, 0)
            elif drawing_type in ('asc_channel', 'desc_channel'):
                cps = self._channel_control_points(drawing)
                for idx, (cx, cy, name) in enumerate(cps):
                    if abs(mx - cx) < hit_radius_x and abs(my - cy) < hit_radius_y:
                        return (drawing, idx)
            else:
                for i, (px, py) in enumerate(drawing['points']):
                    if abs(mx - px) < hit_radius_x and abs(my - py) < hit_radius_y:
                        return (drawing, i)
        return None
    
    def _hit_test_drawing_line(self, event):
        pos = self.plot_widget.plotItem.vb.mapSceneToView(QPointF(event.pos()))
        mx, my = pos.x(), pos.y()
        view_range = self.view_box.viewRange()
        y_range = view_range[1][1] - view_range[1][0]
        view_h = self.view_box.size().height()
        x_range = view_range[0][1] - view_range[0][0]
        view_w = self.view_box.size().width()
        threshold_y = (y_range / view_h) * 4 if view_h > 0 else 1
        threshold_x = (x_range / view_w) * 4 if view_w > 0 else 1
        
        for drawing in self.drawings:
            if 'item' not in drawing:
                continue
            drawing_type = drawing.get('type', 'trendline')
            if drawing_type == 'hline':
                hy = drawing['points'][0][1] if drawing.get('points') else None
                if hy is not None and abs(my - hy) < threshold_y:
                    return drawing
            elif drawing_type == 'vline':
                vx = drawing['points'][0][0] if drawing.get('points') else None
                if vx is not None and abs(mx - vx) < threshold_x:
                    return drawing
            elif drawing_type in ('asc_channel', 'desc_channel'):
                points = drawing.get('points', [])
                if len(points) < 3:
                    continue
                b1x, b1y = points[0]
                b2x, b2y = points[1]
                height = points[2][1]
                if b2x == b1x:
                    continue
                slope = (b2y - b1y) / (b2x - b1x)
                for line_y_offset in [0, height, height / 2]:
                    base_y = b1y + line_y_offset
                    y_at_mx = base_y + slope * (mx - b1x)
                    dist = abs(my - y_at_mx)
                    if dist < threshold_y:
                        return drawing
            else:
                if len(drawing.get('points', [])) < 2:
                    continue
                p1 = drawing['points'][0]
                p2 = drawing['points'][1]
                x1, y1 = p1
                x2, y2 = p2
                dx = x2 - x1
                dy = y2 - y1
                length_sq = dx * dx + dy * dy
                if length_sq == 0:
                    continue
                t = ((mx - x1) * dx + (my - y1) * dy) / length_sq
                t = max(0, t)
                proj_y = y1 + t * dy
                dist_x = abs(mx - (x1 + t * dx))
                dist_y = abs(my - proj_y)
                if dist_y < threshold_y and dist_x < threshold_x * 3:
                    return drawing
        return None
    
    def _handle_drawing_drag(self, event):
        pos = self.plot_widget.plotItem.vb.mapSceneToView(QPointF(event.pos()))
        x, y = pos.x(), pos.y()
        snap = self._dragging_drawing.get('snap', '') or self.snap_mode
        drawing_type = self._dragging_drawing.get('type', 'trendline')
        
        if drawing_type in ('asc_channel', 'desc_channel'):
            x, y = self._snap_y(x, y, snap)
            x_idx = int(round(x))
            points = self._dragging_drawing['points']
            idx = self._dragging_point_idx
            if idx == -1:
                dx = x - self._drag_start_pos.x()
                dy = y - self._drag_start_pos.y()
                if snap:
                    xs, ys = self._snap_y(x, y, snap)
                    xs0, ys0 = self._snap_y(self._drag_start_pos.x(), self._drag_start_pos.y(), snap)
                    dx = xs - xs0
                    dy = ys - ys0
                for i, (ox, oy) in enumerate(self._drag_start_points):
                    if i < 2:
                        new_x = int(round(ox + dx))
                        new_y = oy + dy
                        if snap:
                            _, new_y = self._snap_y(ox + dx, oy + dy, snap)
                        self._dragging_drawing['points'][i] = (new_x, new_y)
                self._dragging_drawing['item'].setPoints(self._dragging_drawing['points'])
            else:
                b1x, b1y = points[0]
                b2x, b2y = points[1]
                height = points[2][1]
                if idx == 0:
                    points[0] = (x_idx, y)
                elif idx == 1:
                    points[1] = (x_idx, y)
                elif idx == 2:
                    points[2] = (0, y - b1y)
                elif idx == 3:
                    points[2] = (0, y - b2y)
                elif idx == 4:
                    dy_move = y - b1y
                    points[0] = (b1x, y)
                    points[1] = (b2x, b2y + dy_move)
                elif idx == 5:
                    points[2] = (0, height + y - (b1y + b2y) / 2 - height / 2)
                elif idx == 6:
                    points[0] = (x_idx, y)
                    points[2] = (0, (b1y + height) - y)
                elif idx == 7:
                    points[1] = (x_idx, y)
                self._dragging_drawing['item'].setPoints(points)
            self.plot_widget.update()
        elif self._dragging_point_idx == -1 and drawing_type == 'trendline':
            dx = x - self._drag_start_pos.x()
            dy = y - self._drag_start_pos.y()
            if snap:
                x_snap, y_snap = self._snap_y(x, y, snap)
                x_snap0, y_snap0 = self._snap_y(self._drag_start_pos.x(), self._drag_start_pos.y(), snap)
                dx = x_snap - x_snap0
                dy = y_snap - y_snap0
            for i, (ox, oy) in enumerate(self._drag_start_points):
                new_x = int(round(ox + dx))
                new_y = oy + dy
                if snap:
                    _, new_y = self._snap_y(ox + dx, oy + dy, snap)
                self._dragging_drawing['points'][i] = (new_x, new_y)
                self._dragging_drawing['item'].update_point(i, new_x, new_y)
            self.plot_widget.update()
        elif drawing_type == 'hline':
            x, y = self._snap_y(x, y, snap)
            self._dragging_drawing['item'].setY(y)
            self._dragging_drawing['points'] = [(0, y)]
            self._update_hline_labels()
            self.plot_widget.update()
        elif drawing_type == 'vline':
            x_idx = int(round(x))
            self._dragging_drawing['item'].setX(x_idx)
            self._dragging_drawing['points'] = [(x_idx, 0)]
            self.plot_widget.update()
        else:
            x, y = self._snap_y(x, y, snap)
            self._dragging_drawing['points'][self._dragging_point_idx] = (int(round(x)), y)
            self._dragging_drawing['item'].update_point(self._dragging_point_idx, int(round(x)), y)
            self.plot_widget.update()
    
    def handle_drawing_click(self, event):
        self.push_undo()
        pos = self.plot_widget.plotItem.vb.mapSceneToView(QPointF(event.pos()))
        x, y = self._snap_y(pos.x(), pos.y(), self.snap_mode)
        x_idx = int(round(x))
        
        if self._drawing_type == 'hline':
            color = self._get_next_drawing_color()
            x_min = -10
            x_max = len(self.df) + 10 if self.df is not None else 1000
            item = HLineItem(y, x_min, x_max, color, 1)
            item.show_endpoints = self._draw_mode
            self.plot_widget.addItem(item)
            self.plot_widget.addItem(item.label, ignoreBounds=True)
            self.drawings.append({
                'type': 'hline',
                'item': item,
                'points': [(0, y)],
                'color': color,
                'snap': self.snap_mode or '',
                'params': {},
                'width': 1
            })
            self.snap_drawing_points(self.drawings[-1])
            self._update_hline_labels()
            self.drawing_trendline = False
            self.info_text.setText("DRAW MODE - Left click: draw | ESC: exit")
            self.update_info_position()
            return
        
        if self._drawing_type == 'vline':
            color = self._get_next_drawing_color()
            y_min = -1e6
            y_max = 1e6
            item = VLineItem(x_idx, y_min, y_max, color, 1)
            item.show_endpoints = self._draw_mode
            self.plot_widget.addItem(item)
            self.drawings.append({
                'type': 'vline',
                'item': item,
                'points': [(x_idx, 0)],
                'color': color,
                'snap': '',
                'params': {},
                'width': 1
            })
            self.drawing_trendline = False
            self.info_text.setText("DRAW MODE - Left click: draw | ESC: exit")
            self.update_info_position()
            return
        
        if self._drawing_type in ('asc_channel', 'desc_channel'):
            self.trendline_points.append((x_idx, y))
            if len(self.trendline_points) == 1:
                self.info_text.setText(f"[BL] bar={x_idx} y={y:.2f} | Click to set bottom-right point")
                self.update_info_position()
            elif len(self.trendline_points) == 2:
                p1 = self.trendline_points[0]
                if self.preview_line is not None:
                    self.plot_widget.removeItem(self.preview_line)
                    self.preview_line = None
                color = self._get_next_drawing_color()
                x_min = -10
                x_max = len(self.df) + 10 if self.df is not None else 1000
                default_height = abs(y - p1[1]) * 0.5 if abs(y - p1[1]) > 0 else 1.0
                if self._drawing_type == 'desc_channel':
                    default_height = -abs(default_height)
                points = [(int(p1[0]), p1[1]), (x_idx, y), (0, default_height)]
                item = ChannelItem(points, color, 1, x_min, x_max)
                item.show_endpoints = self._draw_mode
                self.plot_widget.addItem(item)
                self.drawings.append({
                    'type': self._drawing_type,
                    'item': item,
                    'points': points,
                    'color': color,
                    'snap': self.snap_mode or '',
                    'params': {},
                    'width': 1,
                    'middle_color': '#808080'
                })
                self.trendline_points = []
                self.drawing_trendline = False
                self.info_text.setText("DRAW MODE - Left click: draw | ESC: exit")
                self.update_info_position()
            return
        
        self.trendline_points.append((x_idx, y))
        
        if len(self.trendline_points) == 1:
            if self._draw_mode:
                self.info_text.setText(f"[P1] bar={x_idx} y={y:.2f} | Click to set end point")
            else:
                self.info_text.setText(f"[P1] bar={x_idx} y={y:.2f} | Click second point.")
            self.update_info_position()
        elif len(self.trendline_points) == 2:
            p1 = self.trendline_points[0]
            if self.preview_line is not None:
                self.plot_widget.removeItem(self.preview_line)
                self.preview_line = None
            
            color = self._get_next_drawing_color()
            
            x_min = -10
            x_max = len(self.df) + 10 if self.df is not None else 1000
            
            trendline = TrendLineItem(self.trendline_points.copy(), x_min, x_max, color, 1)
            trendline.show_endpoints = self._draw_mode
            self.plot_widget.addItem(trendline)
            self.drawings.append({
                'type': 'trendline',
                'item': trendline,
                'points': self.trendline_points.copy(),
                'color': color,
                'snap': self.snap_mode or '',
                'params': {},
                'width': 1
            })
            self.trendline_points = []
            self.drawing_trendline = False
            if self._draw_mode:
                self.info_text.setText("DRAW MODE - Left click: draw | ESC: exit")
            else:
                self.plot_widget.setMouseEnabled(x=True, y=True)
                self.info_text.setText("Trendline drawn. Press T to draw another.")
    
    def _update_preview_line(self, mouse_point):
        if self._drawing_type in ('asc_channel', 'desc_channel') and len(self.trendline_points) == 1:
            x, y = self._snap_y(mouse_point.x(), mouse_point.y(), self.snap_mode)
            x_idx = int(round(x))
            if self.preview_line is not None:
                self.plot_widget.removeItem(self.preview_line)
                self.preview_line = None
            p1 = self.trendline_points[0]
            default_height = abs(y - p1[1]) * 0.5 if abs(y - p1[1]) > 0 else 1.0
            if self._drawing_type == 'desc_channel':
                default_height = -abs(default_height)
            x_min = -10
            x_max = len(self.df) + 10 if self.df is not None else 1000
            points = [(int(p1[0]), p1[1]), (x_idx, y), (0, default_height)]
            self.preview_line = ChannelItem(points, '#FFFFFF', 1, x_min, x_max)
            self.plot_widget.addItem(self.preview_line)
            return
        
        if self._drawing_type != 'trendline' or len(self.trendline_points) != 1:
            return
        
        x, y = self._snap_y(mouse_point.x(), mouse_point.y(), self.snap_mode)
        x_idx = int(round(x))
        
        if self.preview_line is not None:
            self.plot_widget.removeItem(self.preview_line)
            self.preview_line = None
        
        x_min = -10
        x_max = len(self.df) + 10 if self.df is not None else 1000
        self.preview_line = TrendLineItem([self.trendline_points[0], (x_idx, y)], x_min, x_max, '#FFFFFF', 1)
        self.plot_widget.addItem(self.preview_line)
    
    def mouse_moved(self, evt):
        pos = evt[0]
        mouse_point = None
        if self.plot_widget.sceneBoundingRect().contains(pos):
            mouse_point = self.plot_widget.plotItem.vb.mapSceneToView(pos)
            x = mouse_point.x()
            
            self.mouse_x = x
            self.mouse_y = mouse_point.y()
            
            if self.df is not None and len(self.df) > 0:
                x_idx = int(round(x))
                if 0 <= x_idx < len(self.df):
                    date_str = self.df.index[x_idx]
                    if hasattr(date_str, 'strftime'):
                        date_str = date_str.strftime('%Y-%m-%d')
                    else:
                        date_str = str(date_str)[:10]
                    if self.is_spread:
                        v1 = self.df['Close'].iloc[x_idx]
                        v2 = self.df['Series2'].iloc[x_idx] if 'Series2' in self.df.columns else 0
                        self.info_text.setText(f"{date_str}  {self.spread_symbol1}:{v1:.2f}%  {self.spread_symbol2}:{v2:.2f}%  Spread:{v1-v2:+.2f}%")
                    elif self.is_overlap:
                        # every asset's percent change at the hovered
                        # day (the series start at 0, so the values ARE
                        # percents); asset 1 lives in Close, the rest in
                        # their Series columns
                        parts = [date_str]
                        for i, sym in enumerate(self.overlap_symbols):
                            col = 'Close' if i == 0 else f'Series{i + 1}'
                            if col in self.df.columns:
                                v = float(self.df[col].iloc[x_idx])
                                parts.append(f"{sym}:{v:+.2f}%")
                        self.info_text.setText('  '.join(parts))
                    elif self.chart_style == 'heikin_ashi' and hasattr(self, '_ha_df') and self._ha_df is not None:
                        ha = self._ha_df
                        info = f"{date_str}  O:{ha['Open'].iloc[x_idx]:.2f}  H:{ha['High'].iloc[x_idx]:.2f}  L:{ha['Low'].iloc[x_idx]:.2f}  C:{ha['Close'].iloc[x_idx]:.2f}  V:{self.df['Volume'].iloc[x_idx]:.0f}{self._candle_change_str(ha['Open'].iloc[x_idx], ha['Close'].iloc[x_idx])}"
                        for ol in self.overlay_lines:
                            if ol.visible and x_idx < len(ol.plot_line.data):
                                val = ol.plot_line.data[x_idx]
                                if not np.isnan(val):
                                    info += f"  {ol.plot_line.name}:{val:.2f}"
                        self.info_text.setText(info)
                    else:
                        info = f"{date_str}  O:{self.df['Open'].iloc[x_idx]:.2f}  H:{self.df['High'].iloc[x_idx]:.2f}  L:{self.df['Low'].iloc[x_idx]:.2f}  C:{self.df['Close'].iloc[x_idx]:.2f}  V:{self.df['Volume'].iloc[x_idx]:.0f}{self._candle_change_str(self.df['Open'].iloc[x_idx], self.df['Close'].iloc[x_idx])}"
                        for ol in self.overlay_lines:
                            if ol.visible and x_idx < len(ol.plot_line.data):
                                val = ol.plot_line.data[x_idx]
                                if not np.isnan(val):
                                    info += f"  {ol.plot_line.name}:{val:.2f}"
                        self.info_text.setText(info)
                    self.update_info_position()
        
        self._update_crosshair(mouse_point)
        if mouse_point and self.drawing_trendline and len(self.trendline_points) == 1:
            self._update_preview_line(mouse_point)
    
    def set_crosshair_enabled(self, enabled: bool):
        """Toggle the full-view crosshair (toolbar Crosshair button).

        When enabled, the crosshair replaces the mouse cursor over the graph;
        when disabled, the normal mouse cursor is restored.
        """
        self.crosshair_enabled = enabled
        if not enabled:
            self._set_crosshair_visible(False)
            if not self._draw_mode:
                self.plot_widget.setCursor(Qt.CursorShape.ArrowCursor)
    
    def _update_crosshair(self, mouse_point):
        """Move the full-view crosshair lines to the mouse position.

        The vertical line snaps to the bar under the cursor; the horizontal
        line follows the exact value so levels can be compared at a glance.
        While active, the crosshair replaces the mouse cursor and the current
        price is shown in the right price axis (TradingView style). Hidden
        when the mouse is outside the graph, in draw mode, or disabled via
        the toolbar.
        """
        active = (mouse_point is not None and self.crosshair_enabled
                  and not self._draw_mode and self.df is not None and len(self.df) > 0)
        self._set_crosshair_visible(active)
        if not self._draw_mode:
            # only the crosshair when active; normal mouse cursor otherwise
            self.plot_widget.setCursor(Qt.CursorShape.BlankCursor if active else Qt.CursorShape.ArrowCursor)
        if not active:
            return
        x = mouse_point.x()
        x_idx = int(round(x))
        if 0 <= x_idx < len(self.df):
            x = float(x_idx)
        self.crosshair_v.setPos(x)
        self.crosshair_h.setPos(mouse_point.y())
        self._update_crosshair_price_tag(mouse_point.y())
    
    def _update_crosshair_price_tag(self, price):
        """Show the crosshair price over the right price axis, TradingView style.

        The tag is a scene-level item positioned over the axis (in scene
        coordinates) so it survives the axis being recreated on redraws.
        """
        try:
            axis = self.plot_widget.getAxis('right')
            y_min, y_max = self.view_box.viewRange()[1]
            axis_height = axis.boundingRect().height()
            if y_max <= y_min or axis_height <= 0:
                return
            self.crosshair_price_label.setText(f'{price:.2f}')
            axis_y = (y_max - price) / (y_max - y_min) * axis_height
            axis_x = axis.boundingRect().width() - 2
            scene_pos = axis.mapToScene(pg.QtCore.QPointF(axis_x, axis_y))
            self.crosshair_price_label.setPos(scene_pos)
        except Exception:
            pass
    
    def _update_last_close_tag(self, *args):
        """Show the last close price over the right price axis (bright red tag).

        Always visible while the last close is inside the visible price
        range; repositioned on every vertical pan/zoom (connected to the
        view's Y-range change). Scene-attached like the crosshair price tag.
        """
        try:
            if self.df is None or len(self.df) == 0 or 'Close' not in self.df.columns:
                self.last_close_label.setVisible(False)
                return
            price = float(self.df['Close'].iloc[-1])
            y_min, y_max = self.view_box.viewRange()[1]
            axis = self.plot_widget.getAxis('right')
            axis_height = axis.boundingRect().height()
            if y_max <= y_min or axis_height <= 0 or not (y_min <= price <= y_max):
                self.last_close_label.setVisible(False)
                return
            self.last_close_label.setText(f'{price:.2f}')
            axis_y = (y_max - price) / (y_max - y_min) * axis_height
            axis_x = axis.boundingRect().width() - 2
            scene_pos = axis.mapToScene(pg.QtCore.QPointF(axis_x, axis_y))
            self.last_close_label.setPos(scene_pos)
            self.last_close_label.setVisible(True)
        except Exception:
            try:
                self.last_close_label.setVisible(False)
            except Exception:
                pass
    
    def _set_crosshair_visible(self, visible: bool):
        for line in (self.crosshair_h, self.crosshair_v):
            if line.isVisible() != visible:
                line.setVisible(visible)
        if self.crosshair_price_label.isVisible() != visible:
            self.crosshair_price_label.setVisible(visible)
    
    def leaveEvent(self, event):
        self._set_crosshair_visible(False)
        if not self._draw_mode:
            self.plot_widget.setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)
    
    def hideEvent(self, event):
        self._set_crosshair_visible(False)
        super().hideEvent(event)
    
    def wheelEvent(self, event: QWheelEvent):
        if self.df is None or len(self.df) == 0:
            return
        
        delta = event.angleDelta().y()
        
        current_range = self.view_box.viewRange()
        x_range = current_range[0]
        
        shift = self.scroll_speed if delta < 0 else -self.scroll_speed
        
        new_left = x_range[0] + shift
        new_right = x_range[1] + shift
        
        if new_left < -5:
            new_left = -5
            new_right = new_left + (x_range[1] - x_range[0])
        
        if new_right > len(self.df) + 5:
            new_right = len(self.df) + 5
            new_left = new_right - (x_range[1] - x_range[0])
        
        self.plot_widget.setXRange(new_left, new_right)
        event.accept()
    
    def zoom_in(self):
        current_range = self.view_box.viewRange()
        x_range = current_range[0]
        current_width = x_range[1] - x_range[0]
        new_width = current_width * 0.8
        center = (x_range[0] + x_range[1]) / 2
        self.plot_widget.setXRange(center - new_width/2, center + new_width/2)
    
    def zoom_out(self):
        current_range = self.view_box.viewRange()
        x_range = current_range[0]
        current_width = x_range[1] - x_range[0]
        new_width = current_width * 1.25
        center = (x_range[0] + x_range[1]) / 2
        self.plot_widget.setXRange(center - new_width/2, center + new_width/2)
    
    def reset_zoom(self):
        if self.df is not None and len(self.df) > 0:
            self._apply_default_view()
    
    def show_last_year(self):
        if self.df is not None and len(self.df) > 0:
            freq = pd.infer_freq(self.df.index) if len(self.df) > 2 else None
            if freq and freq.startswith(('B', 'D')):
                bars_per_year = 252
            else:
                bars_per_year = 365
            start_idx = max(0, len(self.df) - bars_per_year)
            self.plot_widget.setXRange(start_idx, len(self.df))
    
    @staticmethod
    def _heikin_ashi_df(df):
        ha_df = df.copy()
        ha_close = (df['Open'] + df['High'] + df['Low'] + df['Close']) / 4.0
        ha_open = [0.0] * len(df)
        ha_open[0] = (df['Open'].iloc[0] + df['Close'].iloc[0]) / 2.0
        for i in range(1, len(df)):
            ha_open[i] = (ha_open[i - 1] + ha_close.iloc[i - 1]) / 2.0
        ha_df['Open'] = ha_open
        ha_df['Close'] = ha_close.values
        ha_df['High'] = df[['High', 'Open', 'Close']].max(axis=1)
        ha_df['Low'] = df[['Low', 'Open', 'Close']].min(axis=1)
        ha_df.at[ha_df.index[0], 'Open'] = ha_open[0]
        for i in range(1, len(df)):
            ha_df.at[ha_df.index[i], 'Open'] = ha_open[i]
        return ha_df
    
    def set_limit_date(self, limit_date):
        if limit_date == self._limit_date:
            return
        self._limit_date = limit_date
        self._apply_limit_date()
    
    def clear_limit_date(self):
        if self._limit_date is None:
            return
        self._limit_date = None
        if self._full_df is not None:
            self.df = self._full_df
        self.limitDateChanged.emit()
    
    def _apply_limit_date(self):
        if self._full_df is None:
            self._full_df = self.df
        if self._limit_date is not None and self._full_df is not None:
            if hasattr(self._full_df.index, 'date'):
                mask = self._full_df.index.date <= self._limit_date
            else:
                mask = self._full_df.index <= pd.Timestamp(self._limit_date)
            self.df = self._full_df.loc[mask]
        else:
            self.df = self._full_df
        self.limitDateChanged.emit()
    
    def set_chart_style(self, style):
        if style in ('candlestick', 'line', 'heikin_ashi'):
            self.chart_style = style
            if self._full_df is not None and not self._full_df.empty:
                self.plot_candlesticks(self._full_df, self.symbol)
            self.chartStyleChanged.emit(style)
    
    def set_chart_title(self, text: str):
        """Set the title shown in the big graph box (the personalized name);
        plot redraws keep using it until it is changed again."""
        self.title_text = text
        self._apply_title(self.symbol)

    def set_data_source(self, text):
        """Set the small line under the title: where the asset's data comes
        from (None hides the line); plot redraws keep using it."""
        self.source_text = text or None
        self._apply_title(self.symbol)

    def _title_row_height(self):
        """The height of the title's row: the plotting library's own height
        for the name alone; with the small line under it, the margin above
        the text, the name's line and the small line's letters (its ascent
        and descent), and one pixel more."""
        if not self.source_text:
            return TITLE_ROW_PIXELS
        family = self.plot_widget.font().family()
        name_line = QFontMetricsF(QFont(family, TITLE_POINTS)).height()
        small = QFontMetricsF(QFont(family, SOURCE_POINTS))
        letters = small.ascent() + small.descent()
        return int(math.ceil(TITLE_MARGIN + name_line + letters + 1))

    def _apply_title(self, symbol):
        """Show the title block - the name, and under it the data source's
        small centered line when there is one - and give its row the height
        the lines need."""
        name = html.escape(str(self.title_text or symbol or ''))
        if self.source_text:
            title = (f"<div style='white-space: nowrap'>{name}</div>"
                     f"<div style='font-size:{SOURCE_POINTS}pt; font-weight:normal; "
                     f"color:{SOURCE_COLOR}; text-align:center; white-space: nowrap'>"
                     f"{html.escape(self.source_text)}</div>")
        else:
            title = name
        self.plot_widget.setTitle(title, color='w', size=f'{TITLE_POINTS}pt')
        height = self._title_row_height()
        item = self.plot_widget.plotItem
        item.titleLabel.setMaximumHeight(height)
        item.layout.setRowFixedHeight(0, height)

    def plot_candlesticks(self, df: pd.DataFrame, symbol: str):
        self._full_df = df
        self.symbol = symbol
        
        if self._limit_date is not None:
            if hasattr(df.index, 'date'):
                mask = df.index.date <= self._limit_date
            else:
                mask = df.index <= pd.Timestamp(self._limit_date)
            self.df = df.loc[mask]
        else:
            self.df = df
        
        saved_drawings = self.get_drawings()
        
        self.plot_widget.clear()
        self.drawings.clear()
        self.candlestick_item = None
        self.line_curve = None
        self.spread_curve2 = None
        self.spread_curve_diff = None
        self.spread_legend1 = None
        self.spread_legend2 = None
        self.spread_legend_diff = None
        self.overlap_curves = []
        self.overlap_legends = []
        self.volume_item = None
        self.indicator_curves.clear()
        
        price_axis = PriceAxisItem(orientation='right')
        price_axis.setStyle(showValues=True)
        price_axis.setZValue(1000)
        self.plot_widget.setAxisItems({'right': price_axis})
        self.view_box = self.plot_widget.plotItem.vb
        # pyqtgraph's auto-range is ON by default and re-fires while the
        # chart is being rebuilt (clear, re-added items, new axis items, the
        # deferred first layout), clobbering the manually set ranges - the
        # first load could then show the pyqtgraph default [0, 1] Y range
        # (a price ruler reading 0.50, 0.70...) or the full-history range.
        # Every range in this program is set by hand (initial view, mouse,
        # zoom, saved states), so auto-range is disabled for good here and
        # re-disabled on every rebuild.
        self.view_box.enableAutoRange(x=False, y=False)
        
        # The price tags are added to the scene, NOT parented to the axis:
        # the axis is destroyed and recreated on every redraw, and a child
        # item would be destroyed with it (RuntimeError -> blank chart).
        # Their positions over the right axis are computed in scene
        # coordinates on every update.
        if self.crosshair_price_label.scene() is not self.plot_widget.scene():
            self.plot_widget.scene().addItem(self.crosshair_price_label)
        self.crosshair_price_label.setVisible(False)
        if self.last_close_label.scene() is not self.plot_widget.scene():
            self.plot_widget.scene().addItem(self.last_close_label)
        self.last_close_label.setVisible(False)
        
        try:
            self.view_box.sigXRangeChanged.disconnect(self.update_date_ticks)
            self.view_box.sigYRangeChanged.disconnect(self.update_info_position)
            self.view_box.sigXRangeChanged.disconnect(self.adjust_volume_height)
            self.view_box.sigYRangeChanged.disconnect(self.adjust_volume_height)
            self.view_box.sigXRangeChanged.disconnect(self.update_ohlc_legend_position)
            self.view_box.sigXRangeChanged.disconnect(self._update_hline_labels)
            self.view_box.sigYRangeChanged.disconnect(self._update_last_close_tag)
        except TypeError:
            pass
        
        self.view_box.sigXRangeChanged.connect(self.update_date_ticks)
        self.view_box.sigYRangeChanged.connect(self.update_info_position)
        self.view_box.sigXRangeChanged.connect(self.adjust_volume_height)
        self.view_box.sigYRangeChanged.connect(self.adjust_volume_height)
        self.view_box.sigXRangeChanged.connect(self.update_ohlc_legend_position)
        self.view_box.sigXRangeChanged.connect(self._update_hline_labels)
        self.view_box.sigYRangeChanged.connect(self._update_last_close_tag)
        self.plot_widget.addItem(self.info_text, ignoreBounds=True)
        self.plot_widget.addItem(self.crosshair_h, ignoreBounds=True)
        self.plot_widget.addItem(self.crosshair_v, ignoreBounds=True)
        self._mouse_proxy = pg.SignalProxy(self.plot_widget.scene().sigMouseMoved,
                                           rateLimit=60, slot=self.mouse_moved)
        
        if self.plot_widget.plotItem.legend is not None:
            self.plot_widget.plotItem.legend = None
        
        if self.df is None or self.df.empty:
            self.info_text.setText("")
            return
        
        self.update_ohlc_legend()
        
        self._apply_title(symbol)
        
        if len(self.overlay_lines) > 0:
            self.plot_widget.addLegend(offset=(10, 30))
        
        if self.chart_style == 'line':
            self._ha_df = None
            x = np.arange(len(self.df))
            y = self.df['Close'].values.astype(float)
            self.line_curve = pg.PlotDataItem(x, y, pen=pg.mkPen(color=self.line_color, width=2), name=self.spread_symbol1 if self.is_spread else None)
            self.plot_widget.addItem(self.line_curve)
            self.candlestick_item = None
            if self.is_spread and 'Series2' in self.df.columns:
                y2 = self.df['Series2'].values.astype(float)
                self.spread_curve2 = pg.PlotDataItem(x, y2, pen=pg.mkPen(color=self.spread_color2, width=2), name=self.spread_symbol2)
                self.plot_widget.addItem(self.spread_curve2)
                y_diff = y - y2
                self.spread_curve_diff = pg.PlotDataItem(x, y_diff, pen=pg.mkPen(color=self.spread_diff_color, width=2), name='Diff')
                self.plot_widget.addItem(self.spread_curve_diff)
                self.spread_legend1 = pg.TextItem(self.spread_symbol1, color=self.spread_color1, anchor=(0, 0))
                self.spread_legend1.setFont(pg.QtGui.QFont('monospace', 10, pg.QtGui.QFont.Weight.Bold))
                self.spread_legend2 = pg.TextItem(self.spread_symbol2, color=self.spread_color2, anchor=(0, 0))
                self.spread_legend2.setFont(pg.QtGui.QFont('monospace', 10, pg.QtGui.QFont.Weight.Bold))
                self.spread_legend_diff = pg.TextItem('Diff', color=self.spread_diff_color, anchor=(0, 0))
                self.spread_legend_diff.setFont(pg.QtGui.QFont('monospace', 10, pg.QtGui.QFont.Weight.Bold))
                self.plot_widget.addItem(self.spread_legend1, ignoreBounds=True)
                self.plot_widget.addItem(self.spread_legend2, ignoreBounds=True)
                self.plot_widget.addItem(self.spread_legend_diff, ignoreBounds=True)
                self._update_spread_legend_position()
            if self.is_overlap:
                # the overlap: asset 1's line is the main line curve; one
                # curve per Series column for the rest, a colored legend
                # per asset, and NO Diff line at ANY asset count (two
                # included - the user's final word: the diff "does not
                # show real information"; the spreads keep theirs)
                self.overlap_curves = [self.line_curve]
                for k in range(2, len(self.overlap_symbols) + 1):
                    col = f'Series{k}'
                    if col in self.df.columns:
                        yk = self.df[col].values.astype(float)
                        color = (self.overlap_colors[k - 1]
                                 if k - 1 < len(self.overlap_colors)
                                 else '#FFFFFF')
                        curve = pg.PlotDataItem(x, yk,
                                                pen=pg.mkPen(color=color, width=2))
                        self.plot_widget.addItem(curve)
                        self.overlap_curves.append(curve)
                self.overlap_legends = []
                for i, sym in enumerate(self.overlap_symbols):
                    color = (self.overlap_colors[i]
                             if i < len(self.overlap_colors) else '#FFFFFF')
                    legend = pg.TextItem(sym, color=color, anchor=(0, 0))
                    legend.setFont(pg.QtGui.QFont('monospace', 10,
                                                  pg.QtGui.QFont.Weight.Bold))
                    self.plot_widget.addItem(legend, ignoreBounds=True)
                    self.overlap_legends.append(legend)
                self._update_overlap_legend_position()
        elif self.chart_style == 'heikin_ashi':
            ha_df = self._heikin_ashi_df(self.df)
            self._ha_df = ha_df
            candle_data = []
            for i in range(len(ha_df)):
                candle_data.append((
                    i,
                    float(ha_df['Open'].iloc[i]),
                    float(ha_df['High'].iloc[i]),
                    float(ha_df['Low'].iloc[i]),
                    float(ha_df['Close'].iloc[i])
                ))
            self.candlestick_item = CandlestickItem(candle_data, self.bull_color, self.bear_color)
            self.plot_widget.addItem(self.candlestick_item)
        else:
            self._ha_df = None
            candle_data = []
            for i in range(len(self.df)):
                candle_data.append((
                    i,
                    float(self.df['Open'].iloc[i]),
                    float(self.df['High'].iloc[i]),
                    float(self.df['Low'].iloc[i]),
                    float(self.df['Close'].iloc[i])
                ))
            self.candlestick_item = CandlestickItem(candle_data, self.bull_color, self.bear_color)
            self.plot_widget.addItem(self.candlestick_item)
        
        if 'Volume' in self.df.columns and not self.is_spread and not self.is_overlap:
            vol_df = self._ha_df if (self.chart_style == 'heikin_ashi' and hasattr(self, '_ha_df') and self._ha_df is not None) else self.df
            volume_data = []
            for i in range(len(self.df)):
                close = float(vol_df['Close'].iloc[i])
                open_val = float(vol_df['Open'].iloc[i])
                vol = float(self.df['Volume'].iloc[i])
                color = self.bull_color if close >= open_val else self.bear_color
                volume_data.append((i, vol, color))
            
            self.volume_item = VolumeItem(volume_data)
            self.plot_widget.addItem(self.volume_item)
        
        for overlay_line in self.overlay_lines:
            plot_line = overlay_line.plot_line
            n = len(plot_line.data)
            if n > 0:
                data = plot_line.data
                valid_mask = ~np.isnan(data)
                valid_indices = np.where(valid_mask)[0]
                valid_data = data[valid_mask]
                
                if len(valid_indices) > 0:
                    curve = pg.PlotDataItem(valid_indices, valid_data,
                                           pen=pg.mkPen(color=plot_line.color, width=plot_line.width + 1),
                                           name=plot_line.name)
                    curve.setVisible(overlay_line.visible)
                    self.plot_widget.addItem(curve)
                    self.indicator_curves.append(curve)
        
        if self.isVisible():
            self.show_last_year()
            self.set_initial_y_range()
            self.update_date_ticks()
            self.update_info_position()
            self._update_spread_legend_position()
            self.adjust_volume_height()
        else:
            self._needs_view_reset = True
        # The right axis' scene transform is not valid until the layout pass
        # completes, so position the last-close tag deferred (post-layout).
        QTimer.singleShot(0, self._update_last_close_tag)
        
        if saved_drawings:
            self.restore_drawings(saved_drawings)
    
    def update_date_ticks(self):
        if self.df is None or len(self.df) == 0:
            return
        self._repair_corrupted_x_range()
        
        view_range = self.view_box.viewRange()
        left = max(0, int(view_range[0][0]))
        right = min(len(self.df) - 1, int(view_range[0][1]))
        
        num_ticks = 10
        
        if right - left < num_ticks:
            num_ticks = max(1, right - left)
        
        step = max(1, (right - left) // num_ticks)
        
        ticks = []
        for i in range(left, right + 1, step):
            if i < len(self.df.index):
                idx = self.df.index[i]
                if hasattr(idx, 'strftime'):
                    ticks.append((i, idx.strftime('%Y-%m-%d')))
                else:
                    ticks.append((i, str(idx)[:10]))
        
        if ticks:
            ax = self.plot_widget.getAxis('bottom')
            ax.setTicks([ticks])
        
        self.range_changed.emit(left, right, ticks)
        self.update_info_position()
    
    @staticmethod
    def _candle_change_str(open_: float, close: float) -> str:
        """The candle's percentage variation, signed ('  +1.25%' / '  -0.87%').

        Positive candles (close above open) get a +, negative ones a -;
        returns an empty string when the variation can't be computed.
        """
        try:
            if open_ and np.isfinite(open_) and np.isfinite(close):
                return f"  {(close - open_) / open_ * 100:+.2f}%"
        except Exception:
            pass
        return ""

    def update_info_position(self):
        if self.df is not None and len(self.df) > 0:
            view_range = self.view_box.viewRange()
            x_min, x_max = view_range[0]
            y_min, y_max = view_range[1]
            y_range = y_max - y_min
            view_height = self.view_box.size().height()
            if view_height > 0:
                pts_per_pixel = y_range / view_height
                font_size = self.info_text.textItem.font().pointSizeF()
                font_pixels = font_size * 1.333
                offset = 1.5 * font_pixels * pts_per_pixel
            else:
                offset = y_range * 0.03
            if self.is_spread:
                offset *= 4
            elif self.is_overlap:
                # a legend line per asset plus the info line above them
                offset *= len(self.overlap_symbols) + 1
            self.info_text.setPos(x_min + 2, y_max - offset)
    
    def update_ohlc_legend(self):
        if self.df is not None and len(self.df) > 0:
            last_row = self.df.iloc[-1]
            last_idx = self.df.index[-1]
            dt_str = ""
            if hasattr(last_idx, 'strftime'):
                try:
                    dt_str = last_idx.strftime('%Y-%m-%d %H:%M')
                except Exception:
                    dt_str = str(last_idx)
            if self.chart_style == 'heikin_ashi' and hasattr(self, '_ha_df') and self._ha_df is not None:
                ha_row = self._ha_df.iloc[-1]
                text = f"{dt_str}  O: {ha_row['Open']:.2f}  H: {ha_row['High']:.2f}  L: {ha_row['Low']:.2f}  C: {ha_row['Close']:.2f}{self._candle_change_str(ha_row['Open'], ha_row['Close'])}"
            else:
                text = f"{dt_str}  O: {last_row['Open']:.2f}  H: {last_row['High']:.2f}  L: {last_row['Low']:.2f}  C: {last_row['Close']:.2f}{self._candle_change_str(last_row['Open'], last_row['Close'])}"
            self.info_text.setText(text)
            self.update_info_position()
    
    def update_ohlc_legend_position(self):
        try:
            self.update_info_position()
        except Exception:
            pass
        self._update_spread_legend_position()
        self._update_overlap_legend_position()
    
    def _update_spread_legend_position(self):
        if not self.is_spread or self.spread_legend1 is None:
            return
        try:
            view_range = self.view_box.viewRange()
            x_min = view_range[0][0]
            y_max = view_range[1][1]
            y_range = y_max - view_range[1][0]
            view_height = self.height() if self.height() > 0 else 800
            pts_per_pixel = y_range / view_height
            font_size = 10
            font_pixels = font_size * 1.333
            gap = 1.5 * font_pixels * pts_per_pixel
            self.spread_legend1.setPos(x_min + 2, y_max - gap)
            if self.spread_legend2:
                self.spread_legend2.setPos(x_min + 2, y_max - gap * 2)
            if self.spread_legend_diff:
                self.spread_legend_diff.setPos(x_min + 2, y_max - gap * 3)
        except Exception:
            pass
    
    def _update_overlap_legend_position(self):
        """The overlap's per-asset legends: one line under the info text,
        in the assets' order (the spread positioner's any-N sibling)."""
        if not self.is_overlap or not self.overlap_legends:
            return
        try:
            view_range = self.view_box.viewRange()
            x_min = view_range[0][0]
            y_max = view_range[1][1]
            y_range = y_max - view_range[1][0]
            view_height = self.height() if self.height() > 0 else 800
            pts_per_pixel = y_range / view_height
            font_size = 10
            font_pixels = font_size * 1.333
            gap = 1.5 * font_pixels * pts_per_pixel
            for i, legend in enumerate(self.overlap_legends):
                legend.setPos(x_min + 2, y_max - gap * (i + 1))
        except Exception:
            pass

    def _update_hline_labels(self):
        try:
            view_range = self.view_box.viewRange()
            x_min = view_range[0][0]
            for drawing in self.drawings:
                if drawing.get('type') == 'hline' and 'item' in drawing:
                    item = drawing['item']
                    if hasattr(item, 'update_label_position'):
                        item.update_label_position(x_min)
        except Exception:
            pass
    
    def adjust_volume_height(self):
        if self.df is None or len(self.df) == 0 or 'Volume' not in self.df.columns:
            return
        
        if self.volume_item is None:
            return
        
        view_range = self.view_box.viewRange()
        y_min, y_max = view_range[1]
        
        x_min, x_max = int(max(0, view_range[0][0])), int(min(len(self.df) - 1, view_range[0][1]))
        
        if x_min >= x_max:
            return
        
        visible_df = self.df.iloc[x_min:x_max+1]
        if visible_df.empty:
            return
        
        max_volume = float(visible_df['Volume'].max())
        
        price_range = y_max - y_min
        volume_height_percentage = 0.2
        volume_scale = (price_range * volume_height_percentage) / max_volume if max_volume > 0 else 0
        
        self.volume_item.setScale(volume_scale)
        self.volume_item.setYOffset(y_min - price_range * 0.05)
    
    def _repair_corrupted_x_range(self):
        """Repair corrupted view X ranges.

        A pre-existing timing issue can push the view's right edge far beyond
        the data (e.g. x_max ~ 2.5x the number of bars), leaving an almost
        empty chart. The application itself never scrolls past len(df)+5, so
        any range extending beyond len(df)*1.5 is corruption: restore the
        default view. Runs on every range change, so the repair is immediate.
        """
        try:
            xr = self.view_box.viewRange()[0]
            if xr[1] > len(self.df) * 1.5:
                self._apply_default_view()
        except Exception:
            pass
    
    def set_initial_y_range(self):
        if self.df is None or len(self.df) == 0:
            return
        
        view_range = self.view_box.viewRange()
        x_min = max(0, int(view_range[0][0]))
        x_max = min(len(self.df) - 1, int(view_range[0][1]))
        
        if x_max <= x_min:
            start_idx = max(0, len(self.df) - self.visible_bars)
            x_min = start_idx
            x_max = len(self.df) - 1
        
        visible_df = self.df.iloc[x_min:x_max + 1]
        
        if visible_df.empty:
            return
        
        min_price = float(visible_df['Low'].min())
        max_price = float(visible_df['High'].max())
        if self.is_spread and 'Series2' in visible_df.columns:
            diff = visible_df['Close'] - visible_df['Series2']
            diff_min = float(diff.min())
            if diff_min < min_price:
                min_price = diff_min
        price_range = max_price - min_price
        
        if price_range == 0:
            price_range = max_price * 0.1 if max_price > 0 else 1.0
            min_price -= price_range / 2
            max_price += price_range / 2
            price_range = max_price - min_price
        
        y_min = min_price - price_range * 0.05
        y_max = max_price + price_range * 0.05
        
        self.plot_widget.setYRange(y_min, y_max, padding=0)
    
    def add_indicator_line(self, plot_line, visible=True, unique_name=None):
        self.overlay_lines.append(OverlayLine(plot_line, visible, unique_name or plot_line.name))
        if self._full_df is not None:
            self.plot_candlesticks(self._full_df, self.symbol)
        elif self.df is not None:
            self.plot_candlesticks(self.df, self.symbol)
    
    def toggle_indicator_visibility(self, unique_name: str):
        """Toggle visibility of an indicator by its unique name"""
        for overlay_line in self.overlay_lines:
            if overlay_line.unique_name == unique_name:
                overlay_line.visible = not overlay_line.visible
                self.indicator_visibility_changed.emit(unique_name, overlay_line.visible)
                self.plot_candlesticks(self.df, self.symbol)
                break
    
    def set_indicator_visibility_from_panel(self, unique_name: str, visible: bool):
        """Set visibility from external source (like edit dialog)"""
        for overlay_line in self.overlay_lines:
            if overlay_line.unique_name == unique_name:
                overlay_line.visible = visible
                if self.df is not None:
                    self.plot_candlesticks(self.df, self.symbol)
                break
    
    def set_line_visibility(self, unique_name: str, line_name: str, visible: bool):
        """Set visibility of a specific line within an indicator"""
        for overlay_line in self.overlay_lines:
            if overlay_line.unique_name == unique_name and overlay_line.plot_line.key == line_name:
                overlay_line.visible = visible
                self.line_visibility_changed.emit(unique_name, line_name, visible)
                if self.df is not None:
                    self.plot_candlesticks(self.df, self.symbol)
                break
    
    def get_line_visibility(self, unique_name: str) -> dict:
        """Get visibility dict for all lines of an indicator"""
        result = {}
        for overlay_line in self.overlay_lines:
            if overlay_line.unique_name == unique_name:
                result[overlay_line.plot_line.key] = overlay_line.visible
        return result
    def clear_indicators(self):
        self.overlay_lines.clear()
        if self.df is not None:
            self.plot_candlesticks(self.df, self.symbol)
    
    def update_view_range(self, left, right):
        self.view_box.sigXRangeChanged.disconnect(self.update_date_ticks)
        self.plot_widget.setXRange(left, right)
        self.view_box.sigXRangeChanged.connect(self.update_date_ticks)
        self.update_date_ticks()
        self.adjust_volume_height()
    
    def get_view_state(self):
        view_range = self.view_box.viewRange()
        return {
            'x_range': (view_range[0][0], view_range[0][1]),
            'y_range': (view_range[1][0], view_range[1][1])
        }
    
    def set_view_state(self, state):
        if self.df is None or len(self.df) == 0:
            return
        
        if state:
            x_range = state.get('x_range')
            y_range = state.get('y_range')
            data_len = len(self.df)
            
            try:
                x_min, x_max = x_range
                # sanity: reject corrupted ranges that extend far beyond the
                # data (a known timing issue can push the right edge out,
                # making the chart open mostly empty); fall back to default view
                if (x_min is not None and x_max is not None and
                    isinstance(x_min, (int, float)) and isinstance(x_max, (int, float)) and
                    x_max > x_min and (x_max - x_min) < data_len * 2 and
                    -data_len * 0.5 < x_min and x_max < data_len * 1.5):
                    # padding=0: the restore is EXACT (pyqtgraph's default
                    # padding would re-expand the range by 2% each side)
                    self.plot_widget.setXRange(x_min, x_max, padding=0)
                else:
                    self._apply_default_view()
            except (TypeError, ValueError):
                self._apply_default_view()
            
            try:
                y_min, y_max = y_range
                if (y_min is not None and y_max is not None and
                    isinstance(y_min, (int, float)) and isinstance(y_max, (int, float)) and
                    y_max > y_min):
                    self.plot_widget.setYRange(y_min, y_max, padding=0)
                else:
                    self.set_initial_y_range()
            except (TypeError, ValueError):
                self.set_initial_y_range()
        else:
            self._apply_default_view()
    
    def _apply_default_view(self):
        if self.df is not None and len(self.df) > 0:
            self.show_last_year()
            self.set_initial_y_range()
    
    def _snapshot_drawings(self):
        result = []
        for drawing in self.drawings:
            entry = {
                'type': drawing.get('type', 'trendline'),
                'color': drawing.get('color', '#FFD700'),
                'width': drawing.get('width', 1),
                'snap': drawing.get('snap', ''),
                'params': drawing.get('params', {}),
                'points': [list(p) for p in drawing.get('points', [])]
            }
            if drawing.get('middle_color'):
                entry['middle_color'] = drawing['middle_color']
            result.append(entry)
        return result
    
    def add_automatic_channel(self):
        """Create an automatically calculated channel (Draw > Automatic Channel).

        Analyzes the last 12 complete months of the displayed data (current
        month excluded). The primary candidate anchors at the year-start
        pivot (a high -> descending, a low -> ascending) so the channel
        covers the whole year; if the current price has broken a candidate
        channel (a close beyond either line), the next most recent pivot is
        tried until an unbroken one is found. The result is a normal channel
        drawing: it is never recalculated or moved again and behaves exactly
        like a manually drawn channel.
        """
        if self.df is None or self.df.empty:
            return None
        from ..core.auto_channel import find_automatic_channel
        result = find_automatic_channel(self.df)
        if result is None:
            return None
        self.push_undo()
        color = self._get_next_drawing_color()
        points = [(int(result['points'][0][0]), float(result['points'][0][1])),
                  (int(result['points'][1][0]), float(result['points'][1][1])),
                  (0, float(result['points'][2][1]))]
        x_min = -10
        x_max = len(self.df) + 10
        item = ChannelItem(points, color, 1, x_min, x_max, middle_color='#808080')
        item.show_endpoints = self._draw_mode
        self.plot_widget.addItem(item)
        drawing = {
            'type': result['type'],
            'item': item,
            'points': points,
            'color': color,
            'snap': '',
            'params': {},
            'width': 1,
            'middle_color': '#808080',
            'auto': True,
            'extended': bool(result.get('extended', False))
        }
        self.drawings.append(drawing)
        self.plot_widget.update()
        return drawing
    
    def add_automatic_sr(self):
        """Create automatic long-term support/resistance lines (Draw > Automatic S-R).

        Analyses ALL the displayed history: price levels where the market
        bounced at least 3 times become yellow horizontal line drawings, with
        the price and the touch count at the left edge (e.g. "57,747 (4x)").
        They are normal drawings afterwards: never recalculated, editable and
        persisted like any manually drawn horizontal line.
        """
        if self.df is None or self.df.empty:
            return []
        from ..core.support_resistance import find_support_resistance_levels
        levels = find_support_resistance_levels(self.df)
        if not levels:
            return []
        self.push_undo()
        color = '#FFFF00'
        x_min = -10
        x_max = len(self.df) + 10
        drawings = []
        for lvl in levels:
            suffix = f" ({lvl['touches']}x)"
            item = HLineItem(lvl['price'], x_min, x_max, color, 1, label_suffix=suffix)
            item.show_endpoints = self._draw_mode
            self.plot_widget.addItem(item)
            self.plot_widget.addItem(item.label, ignoreBounds=True)
            drawing = {
                'type': 'hline',
                'item': item,
                'points': [(0, lvl['price'])],
                'color': color,
                'snap': '',
                'params': {'label_suffix': suffix},
                'width': 1
            }
            self.drawings.append(drawing)
            drawings.append(drawing)
        self._update_hline_labels()
        self.plot_widget.update()
        return drawings

    def push_undo(self):
        snapshot = self._snapshot_drawings()
        self._undo_stack.append(snapshot)
        if len(self._undo_stack) > self._undo_max:
            self._undo_stack.pop(0)
    
    def undo(self):
        if not self._undo_stack:
            return False
        snapshot = self._undo_stack.pop()
        for drawing in self.drawings:
            if 'item' in drawing:
                item = drawing['item']
                if drawing.get('type') == 'hline' and hasattr(item, 'label'):
                    self.plot_widget.removeItem(item.label)
                self.plot_widget.removeItem(item)
        self.drawings.clear()
        self.restore_drawings(snapshot)
        return True
    
    def add_tagged_hline(self, price, color, params):
        """Add a horizontal line as a normal (draggable) hline drawing, tagged
        in params so its owner (an operation's entry/exit lines, the channel
        scanner's indicator lines...) can find and replace it later."""
        x_min = -10
        x_max = len(self.df) + 10 if self.df is not None else 1000
        item = HLineItem(price, x_min, x_max, color, 1)
        self.plot_widget.addItem(item)
        self.plot_widget.addItem(item.label, ignoreBounds=True)
        self.drawings.append({
            'type': 'hline',
            'item': item,
            'points': [(0, price)],
            'color': color,
            'snap': '',
            'params': dict(params),
            'width': 1
        })
        self._update_hline_labels()
        self.plot_widget.update()

    def remove_tagged_hlines(self, key, value):
        """Remove the hline drawings whose params match key=value (an
        operation's id, the channel scanner's tag...). Returns True if any
        was removed."""
        removed = False
        for drawing in list(self.drawings):
            params = drawing.get('params') or {}
            if drawing.get('type') == 'hline' and params.get(key) == value:
                item = drawing.get('item')
                if item is not None:
                    if hasattr(item, 'label'):
                        self.plot_widget.removeItem(item.label)
                    self.plot_widget.removeItem(item)
                self.drawings.remove(drawing)
                removed = True
        if removed:
            self._update_hline_labels()
            self.plot_widget.update()
        return removed

    def add_operation_hline(self, price, color, op_id, op_kind):
        """Add an operation-owned horizontal line (entry or exit) as a normal
        hline drawing, tagged in params so operation edits/deletes can find
        and replace it."""
        self.add_tagged_hline(price, color, {'operation_id': op_id, 'op_kind': op_kind})

    def remove_operation_hlines(self, op_id):
        """Remove an operation's entry/exit lines (identified by the
        operation_id tag in params). Returns True if any was removed."""
        return self.remove_tagged_hlines('operation_id', op_id)

    def get_drawings(self):
        result = []
        for drawing in self.drawings:
            entry = {
                'type': drawing.get('type', 'trendline'),
                'color': drawing.get('color', '#FFD700'),
                'width': drawing.get('width', 1),
                'snap': drawing.get('snap', ''),
                'params': drawing.get('params', {}),
                'points': [list(p) for p in drawing.get('points', [])]
            }
            if drawing.get('middle_color'):
                entry['middle_color'] = drawing['middle_color']
            result.append(entry)
        return result
    
    def restore_drawings(self, drawings_data):
        for d in drawings_data:
            drawing_type = d.get('type', 'trendline')
            color = d.get('color', '#FFD700')
            width = d.get('width', 1)
            
            if drawing_type == 'hline':
                points = [tuple(p) for p in d.get('points', [])]
                if not points:
                    continue
                y = points[0][1]
                x_min = -10
                x_max = len(self.df) + 10 if self.df is not None else 1000
                suffix = d.get('params', {}).get('label_suffix', '')
                item = HLineItem(y, x_min, x_max, color, width, label_suffix=suffix)
                self.plot_widget.addItem(item)
                self.plot_widget.addItem(item.label, ignoreBounds=True)
                self.drawings.append({
                    'type': 'hline',
                    'item': item,
                    'points': [(0, y)],
                    'color': color,
                    'snap': d.get('snap', ''),
                    'params': d.get('params', {}),
                    'width': width
                })
            elif drawing_type == 'vline':
                points = [tuple(p) for p in d.get('points', [])]
                if not points:
                    continue
                x = points[0][0]
                item = VLineItem(x, -1e6, 1e6, color, width)
                self.plot_widget.addItem(item)
                self.drawings.append({
                    'type': 'vline',
                    'item': item,
                    'points': [(x, 0)],
                    'color': color,
                    'snap': d.get('snap', ''),
                    'params': d.get('params', {}),
                    'width': width
                })
            elif drawing_type in ('asc_channel', 'desc_channel'):
                points = [tuple(p) for p in d.get('points', [])]
                if len(points) < 3:
                    continue
                middle_color = d.get('middle_color', '#808080')
                x_min = -10
                x_max = len(self.df) + 10 if self.df is not None else 1000
                item = ChannelItem(points, color, width, x_min, x_max, middle_color=middle_color)
                self.plot_widget.addItem(item)
                self.drawings.append({
                    'type': drawing_type,
                    'item': item,
                    'points': points,
                    'color': color,
                    'snap': d.get('snap', ''),
                    'params': d.get('params', {}),
                    'width': width,
                    'middle_color': middle_color
                })
            else:
                points = [tuple(p) for p in d.get('points', [])]
                if len(points) < 2:
                    continue
                x_min = -10
                x_max = len(self.df) + 10 if self.df is not None else 1000
                item = TrendLineItem(points, x_min, x_max, color, width)
                self.plot_widget.addItem(item)
                self.drawings.append({
                    'type': 'trendline',
                    'item': item,
                    'points': points,
                    'color': color,
                    'snap': d.get('snap', ''),
                    'params': d.get('params', {}),
                    'width': width
                })
        for drawing in self.drawings:
            self.snap_drawing_points(drawing)
        self._update_hline_labels()


class CandlestickItem(pg.GraphicsObject):
    """Candlestick item that only paints the bars visible in the current view.

    Bars are drawn directly in paint(), clipped to the visible X range, with
    cached pens/brushes. The cost per frame is proportional to the visible
    bars instead of the whole history, keeping panning fast even with many
    years of data.
    """
    def __init__(self, data, bull_color='#55aaff', bear_color='#ef5350'):
        pg.GraphicsObject.__init__(self)
        self.data = data
        self.bull_color = bull_color
        self.bear_color = bear_color
        self._pens = {}
        self._brushes = {}
        for color in (self.bull_color, self.bear_color):
            self._pens[color] = pg.mkPen(color, width=1)
            self._brushes[color] = pg.QtGui.QBrush(pg.QtGui.QColor(color), Qt.BrushStyle.SolidPattern)
        self._bounds = self._compute_bounds()
    
    def _compute_bounds(self):
        if not self.data:
            return pg.QtCore.QRectF(0, 0, 0, 0)
        lows = min(d[3] for d in self.data)
        highs = max(d[2] for d in self.data)
        if highs == lows:
            highs = lows + 1.0
        n = len(self.data)
        return pg.QtCore.QRectF(-0.5, lows, n, highs - lows)
    
    def _visible_slice(self):
        """Return (start, end) indexes of the bars inside the current view."""
        n = len(self.data)
        if n == 0:
            return 0, 0
        vb = self.getViewBox()
        if vb is None:
            return 0, n
        try:
            x0, x1 = vb.viewRange()[0]
        except Exception:
            return 0, n
        i0 = max(0, int(x0) - 3)
        i1 = min(n, int(x1) + 4)
        if i1 < i0:
            i1 = i0
        return i0, i1
    
    def paint(self, p, *args):
        i0, i1 = self._visible_slice()
        if i1 <= i0:
            return
        body_width = 0.7
        half = body_width / 2.0
        pens = self._pens
        brushes = self._brushes
        
        for t, open_val, high, low, close in self.data[i0:i1]:
            if close >= open_val:
                pen = pens[self.bull_color]
                brush = brushes[self.bull_color]
            else:
                pen = pens[self.bear_color]
                brush = brushes[self.bear_color]
            
            p.setPen(pen)
            p.setBrush(brush)
            
            p.drawLine(pg.QtCore.QPointF(t, low), pg.QtCore.QPointF(t, high))
            
            body_height = abs(close - open_val) if close != open_val else 0.001
            body_top = min(open_val, close)
            p.drawRect(pg.QtCore.QRectF(t - half, body_top, body_width, body_height))
    
    def boundingRect(self):
        return pg.QtCore.QRectF(self._bounds)


class VolumeItem(pg.GraphicsObject):
    """Volume bars item that only paints the bars visible in the current view.

    Scale and Y offset are applied at paint time instead of re-recording the
    whole picture, so setScale()/setYOffset() are O(1) and panning stays fast
    even with many years of data.
    """
    def __init__(self, data):
        pg.GraphicsObject.__init__(self)
        self.data = data
        self.scale = 1.0
        self.y_offset = 0
        self._max_vol = max((d[1] for d in data), default=0.0)
        self._pen_brush_cache = {}
    
    def setScale(self, scale):
        self.prepareGeometryChange()
        self.scale = scale
        self.update()
    
    def setYOffset(self, offset):
        self.prepareGeometryChange()
        self.y_offset = offset
        self.update()
    
    def _pen_brush(self, color):
        pb = self._pen_brush_cache.get(color)
        if pb is None:
            pen = pg.mkPen(color, width=1)
            brush = pg.QtGui.QBrush(pg.QtGui.QColor(color), Qt.BrushStyle.SolidPattern)
            pb = (pen, brush)
            self._pen_brush_cache[color] = pb
        return pb
    
    def _visible_slice(self):
        """Return (start, end) indexes of the bars inside the current view."""
        n = len(self.data)
        if n == 0:
            return 0, 0
        vb = self.getViewBox()
        if vb is None:
            return 0, n
        try:
            x0, x1 = vb.viewRange()[0]
        except Exception:
            return 0, n
        i0 = max(0, int(x0) - 3)
        i1 = min(n, int(x1) + 4)
        if i1 < i0:
            i1 = i0
        return i0, i1
    
    def paint(self, p, *args):
        i0, i1 = self._visible_slice()
        if i1 <= i0:
            return
        bar_width = 0.7
        half = bar_width / 2.0
        
        for t, vol, color in self.data[i0:i1]:
            pen, brush = self._pen_brush(color)
            p.setPen(pen)
            p.setBrush(brush)
            bar_height = vol * self.scale
            p.drawRect(pg.QtCore.QRectF(t - half, self.y_offset, bar_width, bar_height))
    
    def boundingRect(self):
        n = len(self.data)
        top = self.y_offset + self._max_vol * self.scale
        if top == self.y_offset:
            top = self.y_offset + 1.0
        return pg.QtCore.QRectF(-0.5, self.y_offset, n, top - self.y_offset)