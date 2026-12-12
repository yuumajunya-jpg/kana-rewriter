"""Per-monitor DPI aware, non-activating Win32 preview with ClearType text."""
import ctypes as C
import logging
from ctypes import wintypes as W


BACKGROUND = 0x30241C  # #1C2430
TEXT = 0xFCF9F7        # #F7F9FC
READING = 0xB7A79B     # #9BA7B7
BORDER = 0x4F4137      # #37414F
ACCENT = 0xFF9B6E      # #6E9BFF
BAND = 0x44362A        # #2A3644
PREDICTION = 0xF5A87F  # #7FA8F5
LABEL = 0xD8D0C9       # #C9D0D8
RULE = 0x88705E        # #5E7088


KEY_LABELS = ('J', 'K', 'L', ';')


def inline_lines(text, parts, limit, measure):
    """Wrap converted text and its continuation together, retaining blocks.

    Each line is ``(fragments, labels)``. A fragment is
    ``(offset, text, width, block, start)`` where ``block`` is None for the
    converted text and a zero-based prediction index otherwise. ``start`` is
    true only on the first fragment of a prediction block, so a block that
    wraps across lines gets one seam and keeps the same band. ``labels`` holds
    ``(x, key)`` at the end of the first four prediction blocks.
    """
    lines = [[]]
    ends = {}
    started = set()
    used = widest = 0
    runs = [(text, None)] + [(part, index) for index, part in enumerate(parts)]
    for run, block in runs:
        for index, rest in enumerate(run.replace('\r\n', '\n').replace('\r', '\n').split('\n')):
            if index:
                lines.append([])
                used = 0
            while rest:
                low, high = 0, len(rest)
                if measure(rest) <= limit - used:
                    low = high
                while low < high:
                    mid = (low + high + 1) // 2
                    if measure(rest[:mid]) <= limit - used:
                        low = mid
                    else:
                        high = mid - 1
                if not low and not used:
                    low = 1
                if low:
                    piece = rest[:low]
                    width = measure(piece)
                    start = block is not None and block not in started
                    if start:
                        started.add(block)
                    lines[-1].append((used, piece, width, block, start))
                    used += width
                    widest = max(widest, used)
                    if block is not None and block < len(KEY_LABELS):
                        ends[block] = (len(lines) - 1, used)
                    rest = rest[low:]
                if rest:
                    lines.append([])
                    used = 0
    return [([*fragments],
             sorted((x, KEY_LABELS[block]) for block, (line, x) in ends.items()
                    if line == index))
            for index, fragments in enumerate(lines)], min(widest, limit)


def place_preview(x, y, width, height, work, above=False, gap=8, clearance=24):
    left, top, right, bottom = work
    width, height = min(width, right - left), min(height, bottom - top)
    x = max(left, min(x, right - width))
    y = y + gap if not above and y + height + gap <= bottom else y - height - clearance
    return x, max(top, min(y, bottom - height)), width, height


def layout_metrics(dpi):
    """Design values at 96 DPI scaled to the destination monitor."""
    scale = dpi / 96
    return {'left': round(18 * scale), 'right': round(15 * scale),
            'top': round(8 * scale), 'bottom': round(9 * scale),
            'single_top': round(11 * scale), 'single_bottom': round(12 * scale),
            'reading': round(15 * scale), 'result': round(23 * scale),
            'bar_left': round(8 * scale),
            'bar_top': round(9 * scale), 'bar_width': max(2, round(3 * scale)),
            'border': max(1, round(scale)), 'seam': max(1, round(scale)),
            'label': round(18 * scale), 'tick': max(1, round(5 * scale)),
            'label_text': round(13 * scale), 'label_width': round(16 * scale)}


class MonitorInfo(C.Structure):
    _fields_ = [('size', W.DWORD), ('monitor', W.RECT), ('work', W.RECT), ('flags', W.DWORD)]


class Paint(C.Structure):
    _fields_ = [('dc', W.HDC), ('erase', W.BOOL), ('rect', W.RECT),
                ('restore', W.BOOL), ('update', W.BOOL), ('reserved', C.c_byte * 32)]


class PreviewWindow:
    def __init__(self, poll):
        self.user = u = C.WinDLL('user32', use_last_error=True)
        self.gdi = g = C.WinDLL('gdi32')
        kernel = C.WinDLL('kernel32')
        u.SetProcessDpiAwarenessContext.argtypes = [W.HANDLE]
        u.SetProcessDpiAwarenessContext(W.HANDLE(-4))  # PER_MONITOR_AWARE_V2
        self.proc_type = C.WINFUNCTYPE(W.LPARAM, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
        class WindowClass(C.Structure):
            _fields_ = [('style', W.UINT), ('proc', self.proc_type), ('extra', C.c_int),
                        ('window_extra', C.c_int), ('instance', W.HINSTANCE), ('icon', W.HANDLE),
                        ('cursor', W.HANDLE), ('background', W.HBRUSH), ('menu', W.LPCWSTR),
                        ('name', W.LPCWSTR)]
        u.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        u.DefWindowProcW.restype = W.LPARAM
        u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                                    C.c_int, C.c_int, C.c_int, C.c_int,
                                    W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p]
        u.CreateWindowExW.restype = W.HWND
        u.SetWindowPos.argtypes = [W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT]
        u.MonitorFromPoint.argtypes = [W.POINT, W.DWORD]
        u.MonitorFromPoint.restype = W.HANDLE
        u.GetMonitorInfoW.argtypes = [W.HANDLE, C.POINTER(MonitorInfo)]
        u.BeginPaint.argtypes = [W.HWND, C.POINTER(Paint)]
        u.BeginPaint.restype = W.HDC
        u.EndPaint.argtypes = [W.HWND, C.POINTER(Paint)]
        u.GetMessageW.argtypes = [C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
        u.TranslateMessage.argtypes = [C.POINTER(W.MSG)]
        u.DispatchMessageW.argtypes = [C.POINTER(W.MSG)]
        u.DispatchMessageW.restype = W.LPARAM
        u.GetDC.argtypes = [W.HWND]
        u.GetDC.restype = W.HDC
        u.ReleaseDC.argtypes = [W.HWND, W.HDC]
        u.ShowWindow.argtypes = [W.HWND, C.c_int]
        u.GetForegroundWindow.restype = W.HWND
        u.GetDpiForWindow.argtypes = [W.HWND]
        u.InvalidateRect.argtypes = [W.HWND, C.c_void_p, W.BOOL]
        u.UpdateWindow.argtypes = [W.HWND]
        u.DestroyWindow.argtypes = [W.HWND]
        u.SetWindowTextW.argtypes = [W.HWND, W.LPCWSTR]
        u.SetTimer.argtypes = [W.HWND, C.c_size_t, W.UINT, C.c_void_p]
        u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        u.DrawTextW.argtypes = [W.HDC, W.LPCWSTR, C.c_int, C.POINTER(W.RECT), W.UINT]
        u.FillRect.argtypes = [W.HDC, C.POINTER(W.RECT), W.HBRUSH]
        g.CreateSolidBrush.argtypes = [W.DWORD]
        g.CreateSolidBrush.restype = W.HBRUSH
        g.CreateRectRgn.argtypes = [C.c_int] * 4
        g.CreateRectRgn.restype = W.HANDLE
        g.FrameRgn.argtypes = [W.HDC, W.HANDLE, W.HBRUSH, C.c_int, C.c_int]
        g.CreateFontW.argtypes = [C.c_int] * 5 + [W.DWORD] * 8 + [W.LPCWSTR]
        g.CreateFontW.restype = W.HANDLE
        g.SelectObject.argtypes = [W.HDC, W.HANDLE]
        g.SelectObject.restype = W.HANDLE
        g.DeleteObject.argtypes = [W.HANDLE]
        g.CreateCompatibleDC.argtypes = [W.HDC]
        g.CreateCompatibleDC.restype = W.HDC
        g.DeleteDC.argtypes = [W.HDC]
        g.CreateCompatibleBitmap.argtypes = [W.HDC, C.c_int, C.c_int]
        g.CreateCompatibleBitmap.restype = W.HANDLE
        g.BitBlt.argtypes = [W.HDC, C.c_int, C.c_int, C.c_int, C.c_int,
                             W.HDC, C.c_int, C.c_int, W.DWORD]
        g.SetTextColor.argtypes = [W.HDC, W.DWORD]
        g.SetBkMode.argtypes = [W.HDC, C.c_int]
        u.RegisterHotKey.argtypes = [W.HWND, C.c_int, W.UINT, W.UINT]
        u.UnregisterHotKey.argtypes = [W.HWND, C.c_int]
        u.GetKeyboardLayout.argtypes = [W.DWORD]
        u.GetKeyboardLayout.restype = W.HANDLE
        u.VkKeyScanExW.argtypes = [W.WCHAR, W.HANDLE]
        u.VkKeyScanExW.restype = C.c_short
        self.bindings = {}
        self.bound = None
        self.warned_keys = set()
        self.lines = None
        self.text = ''
        self.reading = ''
        self.font = None
        self.reading_font = None
        self.label_font = None
        self.dpi = 0
        self.dpi_monitor = None
        self.geometry = None
        self.frame = None
        self.layout_key = None
        self.anchor_line = None
        self.sticky = None
        self.above = False
        self.visible = False
        self.brush = g.CreateSolidBrush(BACKGROUND)
        self.accent_brush = g.CreateSolidBrush(ACCENT)
        self.border_brush = g.CreateSolidBrush(BORDER)
        self.band_brush = g.CreateSolidBrush(BAND)
        self.rule_brush = g.CreateSolidBrush(RULE)
        self.rect = W.RECT()
        self.callback = self.proc_type(self._message)
        kernel.GetModuleHandleW.restype = W.HINSTANCE
        self.instance = kernel.GetModuleHandleW(None)
        # CS_DROPSHADOW gives the card a shadow without a layered window, so
        # ClearType stays available.
        cls = WindowClass(0x00020000, self.callback, 0, 0, self.instance, None, None, None, None,
                          'KanaConversionPreview')
        if not u.RegisterClassW(C.byref(cls)):
            raise C.WinError(C.get_last_error())
        self.hwnd = u.CreateWindowExW(0x080000A8, cls.name, '', 0x80000000,
                                      0, 0, 1, 1, None, None, self.instance, None)
        if not self.hwnd:
            raise C.WinError(C.get_last_error())
        self._disable_rounded_corners()
        # GetDpiForWindow requires a window on the destination monitor. Move a
        # hidden STATIC helper, never the visible candidate, to obtain that DPI.
        self.dpi_hwnd = u.CreateWindowExW(0x08000080, 'STATIC', '', 0x80000000,
                                         0, 0, 1, 1, None, None, self.instance, None)
        if not self.dpi_hwnd:
            u.DestroyWindow(self.hwnd)
            raise C.WinError(C.get_last_error())
        self.poll = poll
        if not u.SetTimer(self.hwnd, 1, 16, None):
            self.close()
            raise C.WinError(C.get_last_error())

    def _disable_rounded_corners(self):
        try:
            dwm = C.WinDLL('dwmapi')
            dwm.DwmSetWindowAttribute.argtypes = [W.HWND, W.DWORD, C.c_void_p, W.DWORD]
            preference = C.c_int(1)  # DWMWCP_DONOTROUND
            dwm.DwmSetWindowAttribute(
                self.hwnd, 33, C.cast(C.byref(preference), C.c_void_p),
                C.sizeof(preference))
        except OSError:
            pass

    def _paint_buffered(self, dc):
        # Copy background, reading and result together, including on resize.
        g = self.gdi
        width, height = self.rect.right, self.rect.bottom
        memory = g.CreateCompatibleDC(dc)
        bitmap = g.CreateCompatibleBitmap(dc, width, height) if memory else None
        old = g.SelectObject(memory, bitmap) if bitmap else None
        try:
            if old:
                self._paint(memory)
                if g.BitBlt(dc, 0, 0, width, height, memory, 0, 0, 0x00CC0020):
                    return
            self._paint(dc)
        finally:
            if old:
                g.SelectObject(memory, old)
            if bitmap:
                g.DeleteObject(bitmap)
            if memory:
                g.DeleteDC(memory)

    def _paint(self, dc):
        metrics = layout_metrics(self.dpi)
        self.user.FillRect(dc, C.byref(self.rect), self.brush)
        region = self.gdi.CreateRectRgn(0, 0, self.rect.right, self.rect.bottom)
        if region:
            self.gdi.FrameRgn(dc, region, self.border_brush, metrics['border'], metrics['border'])
            self.gdi.DeleteObject(region)
        top = metrics['bar_top']
        bar = W.RECT(metrics['bar_left'], top, metrics['bar_left'] + metrics['bar_width'],
                     max(top + 1, self.rect.bottom - top))
        self.user.FillRect(dc, C.byref(bar), self.accent_brush)

        self.gdi.SetBkMode(dc, 1)
        left, right = metrics['left'], self.rect.right - metrics['right']
        top = metrics['top']
        if self.reading:
            previous = self.gdi.SelectObject(dc, self.reading_font)
            self.gdi.SetTextColor(dc, READING)
            area = W.RECT(left, top, right, top + metrics['reading'])
            self.user.DrawTextW(dc, self.reading, -1, C.byref(area), 0x20 | 0x800 | 0x8000)
            self.gdi.SelectObject(dc, previous)
            top += metrics['reading']
            bottom = metrics['bottom']
        else:
            top, bottom = metrics['single_top'], metrics['single_bottom']
        previous = self.gdi.SelectObject(dc, self.font)
        if self.lines:
            for fragments, labels in self.lines:
                row = top
                for offset, run, width, block, start in fragments:
                    x = left + offset
                    if block is not None:
                        band = W.RECT(x, row, x + width, row + self.line_height)
                        self.user.FillRect(dc, C.byref(band), self.band_brush)
                        if start:
                            seam = W.RECT(x, row, x + metrics['seam'], row + self.line_height)
                            self.user.FillRect(dc, C.byref(seam), self.brush)
                    self.gdi.SetTextColor(dc, PREDICTION if block is not None else TEXT)
                    area = W.RECT(x, row, right, row + self.line_height)
                    self.user.DrawTextW(dc, run, -1, C.byref(area), 0x20 | 0x800)
                top += self.line_height
                if labels:
                    self._paint_labels(dc, left, self.rect.right, top, labels, metrics)
                    top += metrics['label']
        else:
            self.gdi.SetTextColor(dc, TEXT)
            area = W.RECT(left, top, right, self.rect.bottom - bottom)
            self.user.DrawTextW(dc, self.text, -1, C.byref(area), 0x10 | 0x800 | 0x8000)
        self.gdi.SelectObject(dc, previous)

    def _paint_labels(self, dc, left, right, top, labels, metrics):
        previous = self.gdi.SelectObject(dc, self.label_font)
        self.gdi.SetTextColor(dc, LABEL)
        width = metrics['label_width']
        for x, key in labels:
            tick_x = left + x
            tick = W.RECT(tick_x, top, tick_x + metrics['seam'], top + metrics['tick'])
            self.user.FillRect(dc, C.byref(tick), self.rule_brush)
            start = min(max(tick_x - width // 2, left), max(left, right - width))
            area = W.RECT(start, top + metrics['tick'],
                          start + width, top + metrics['tick'] + metrics['label_text'])
            self.user.DrawTextW(dc, key, -1, C.byref(area), 0x1 | 0x20 | 0x800)
        self.gdi.SelectObject(dc, previous)

    def bind_choices(self, tid, size):
        key = (tid, min(size, 4)) if size else None
        if self.bound == key:
            return
        for ident in tuple(self.bindings):
            if not key or self.bound[0] != tid or ident > key[1]:
                self.user.UnregisterHotKey(self.hwnd, ident)
                del self.bindings[ident]
        self.bound = key
        if not size:
            return
        layout = self.user.GetKeyboardLayout(tid)
        semicolon = self.user.VkKeyScanExW(';', layout)
        keys = [ord('J'), ord('K'), ord('L'), semicolon][:size]
        for count, vk in enumerate([13, *keys]):
            if count in self.bindings:
                continue
            if 0 < vk < 256 and self.user.RegisterHotKey(self.hwnd, count, 0x4001, vk):
                self.bindings[count] = count or None  # Alt+Enter accepts all
            elif count not in self.warned_keys:
                label = ('Enter', 'J', 'K', 'L', ';')[count]
                logging.getLogger(__name__).warning(
                    'Alt+%s を登録できません。多重起動や他アプリとの競合を確認してください。', label)
                self.warned_keys.add(count)

    def _message(self, hwnd, message, wp, lp):
        if message in (0x1A, 0x7E, 0x2E0):  # Settings, display or DPI changed.
            self.frame = self.dpi_monitor = None
        if message == 0x0312:  # WM_HOTKEY
            if self.visible and wp in self.bindings:
                self.choose(self.bindings[wp])
            return 0
        if message in (0x113, 0x8001):
            self.poll()
            return 0
        if message == 0xF:
            paint = Paint()
            dc = self.user.BeginPaint(hwnd, C.byref(paint))
            try:
                if dc and self.font:
                    self._paint_buffered(dc)
            finally:
                self.user.EndPaint(hwnd, C.byref(paint))
            return 0
        if message == 0x14:
            return 1
        if message == 0x21:
            return 3  # MA_NOACTIVATE
        if message == 2:
            self.user.PostQuitMessage(0)
            return 0
        return self.user.DefWindowProcW(hwnd, message, wp, lp)

    def request_poll(self):
        # Wake the UI without waiting for its periodic timer or calling it off-thread.
        self.user.PostMessageW(self.hwnd, 0x8001, 0, 0)

    def hide(self):
        self.frame = None
        self.bind_choices(None, 0)
        if self.visible:
            self.user.ShowWindow(self.hwnd, 0)
        self.visible = False
        self.anchor_line = None
        self.sticky = None
        self.above = False

    def show(self, text, x, y, reading='', parts=()):
        frame = (text, x, y, reading, parts)
        if self.visible and frame == self.frame:
            return
        monitor = self.user.MonitorFromPoint(W.POINT(x, y), 2)
        info = MonitorInfo(size=C.sizeof(MonitorInfo))
        if not self.user.GetMonitorInfoW(monitor, C.byref(info)):
            raise C.WinError(C.get_last_error())
        work = info.work
        bounds = (work.left, work.top, work.right, work.bottom)
        screen = info.monitor
        dpi_monitor = (monitor, screen.left, screen.top, screen.right, screen.bottom)
        if dpi_monitor != self.dpi_monitor:
            if not self.user.SetWindowPos(self.dpi_hwnd, None, work.left, work.top, 1, 1, 0x14):
                raise C.WinError(C.get_last_error())
            self.dpi_monitor = dpi_monitor
        dpi = self.user.GetDpiForWindow(self.dpi_hwnd)
        if not dpi:
            raise C.WinError(C.get_last_error())
        if dpi != self.dpi:
            for font in (self.font, self.reading_font, self.label_font):
                if font:
                    self.gdi.DeleteObject(font)
            self.dpi = dpi
            self.font = self.gdi.CreateFontW(-round(17 * dpi / 96), 0, 0, 0, 400,
                                             0, 0, 0, 1, 0, 0, 5, 0, 'Yu Gothic UI')
            self.reading_font = self.gdi.CreateFontW(-round(12 * dpi / 96), 0, 0, 0, 400,
                                                     0, 0, 0, 1, 0, 0, 5, 0, 'Yu Gothic UI')
            self.label_font = self.gdi.CreateFontW(-round(10 * dpi / 96), 0, 0, 0, 400,
                                                   0, 0, 0, 1, 0, 0, 5, 0, 'Yu Gothic UI')
        metrics = layout_metrics(dpi)
        limit = work.right - work.left
        max_width = min(round(480 * dpi / 96), limit)
        content_limit = max(1, min(max_width - metrics['left'] - metrics['right'],
                                   limit - metrics['left'] - metrics['right']))
        gap, clearance = round(8 * dpi / 96), round(24 * dpi / 96)
        line = (monitor, bounds, y, dpi)
        if line != self.anchor_line:
            self.anchor_line = line
            self.above = False
            self.sticky = None
        layout_key = (text, reading, parts, dpi, content_limit, work.bottom - work.top)
        changed = layout_key != self.layout_key
        if changed:
            dc = self.user.GetDC(self.hwnd)
            reading_width = 0
            if reading:
                old = self.gdi.SelectObject(dc, self.reading_font)
                area = W.RECT(0, 0, 1 << 20, 0)
                self.user.DrawTextW(dc, reading, -1, C.byref(area), 0x400 | 0x20 | 0x800)
                self.gdi.SelectObject(dc, old)
                reading_width = min(area.right, content_limit)
            old = self.gdi.SelectObject(dc, self.font)
            self.lines = None
            if parts:
                def measure(run):
                    extent = W.RECT(0, 0, 1 << 20, 0)
                    self.user.DrawTextW(dc, run, -1, C.byref(extent), 0x400 | 0x20 | 0x800)
                    return extent.right
                self.lines, width = inline_lines(text, parts, content_limit, measure)
                content = max(1, reading_width, width)
                self.line_height = metrics['result']
                result_height = sum(self.line_height + (metrics['label'] if labels else 0)
                                    for _, labels in self.lines)
            else:
                area = W.RECT(0, 0, content_limit, 0)
                self.user.DrawTextW(dc, text, -1, C.byref(area), 0x400 | 0x10 | 0x800)
                content = max(1, reading_width, min(area.right, content_limit))
                area = W.RECT(0, 0, content, 0)
                self.user.DrawTextW(dc, text, -1, C.byref(area), 0x400 | 0x10 | 0x800)
                if area.right > content:
                    content = min(content_limit, area.right)
                    area = W.RECT(0, 0, content, 0)
                    self.user.DrawTextW(dc, text, -1, C.byref(area), 0x400 | 0x10 | 0x800)
                result_height = max(area.bottom, metrics['result'])
            self.gdi.SelectObject(dc, old)
            self.user.ReleaseDC(self.hwnd, dc)
            height = (metrics['top'] + metrics['reading'] + result_height + metrics['bottom']
                      if reading else
                      metrics['single_top'] + result_height + metrics['single_bottom'])
            self.measured = (content + metrics['left'] + metrics['right'], height)
            self.layout_key = layout_key
        width, height = self.measured
        # Keep the largest size measured on this caret line. Typing may shrink
        # the required content, but the visible card only grows until the line
        # changes or the preview is hidden.
        if self.sticky is None:
            self.sticky = (width, height)
        else:
            self.sticky = (max(self.sticky[0], width), max(self.sticky[1], height))
        width, height = self.sticky
        # Once the candidate has moved above this caret line, shrinking results
        # must not flip it below again. A new line or hide resets the choice.
        if y + height + gap > work.bottom:
            self.above = True
        x, y, width, height = place_preview(x, y, width, height, bounds,
                                            above=self.above, gap=gap, clearance=clearance)
        if changed:
            self.text = text
            self.reading = reading
            self.user.SetWindowTextW(self.hwnd, text + ''.join(parts))
        geometry = (x, y, width, height)
        was_hidden = not self.visible
        moved = geometry != self.geometry or was_hidden
        if moved:
            if not self.user.SetWindowPos(self.hwnd, -1, *geometry, 0x50):
                raise C.WinError(C.get_last_error())
            self.geometry = geometry
            self.visible = True
            self.rect = W.RECT(0, 0, width, height)
        if changed or moved:
            self.user.InvalidateRect(self.hwnd, None, False)
            if parts:
                self.user.UpdateWindow(self.hwnd)
        self.frame = frame

    def close(self):
        self.user.DestroyWindow(self.dpi_hwnd)
        self.user.DestroyWindow(self.hwnd)

    def run(self):
        message = W.MSG()
        while self.user.GetMessageW(C.byref(message), None, 0, 0) > 0:
            self.user.TranslateMessage(C.byref(message))
            self.user.DispatchMessageW(C.byref(message))
        for font in (self.font, self.reading_font, self.label_font):
            if font:
                self.gdi.DeleteObject(font)
        for brush in (self.brush, self.accent_brush, self.border_brush,
                      self.band_brush, self.rule_brush):
            self.gdi.DeleteObject(brush)
