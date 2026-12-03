"""One screen rectangle, copied with GDI BitBlt (physical pixels; the caller sets DPI awareness)."""
import ctypes
from ctypes import wintypes

u = ctypes.windll.user32
g = ctypes.windll.gdi32
H = ctypes.c_void_p
u.GetDC.restype = H; u.GetDC.argtypes = (H,)
g.CreateCompatibleDC.restype = H; g.CreateCompatibleDC.argtypes = (H,)
g.CreateCompatibleBitmap.restype = H; g.CreateCompatibleBitmap.argtypes = (H, ctypes.c_int, ctypes.c_int)
g.SelectObject.restype = H; g.SelectObject.argtypes = (H, H)
g.BitBlt.argtypes = (H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, H, ctypes.c_int, ctypes.c_int, wintypes.DWORD)
g.GetDIBits.argtypes = (H, H, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT)


class Region:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.screen = u.GetDC(0)
        self.dc = g.CreateCompatibleDC(self.screen)
        self.bmp = g.CreateCompatibleBitmap(self.screen, w, h)
        g.SelectObject(self.dc, self.bmp)
        self.buf = ctypes.create_string_buffer(w * h * 4)

        class BMI(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("a", ctypes.c_long), ("b", ctypes.c_long),
                        ("c", wintypes.DWORD), ("d", wintypes.DWORD)]
        self.bmi = BMI(ctypes.sizeof(BMI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)

    def grab(self) -> bytes:
        assert g.BitBlt(self.dc, 0, 0, self.w, self.h, self.screen, self.x, self.y, 0x00CC0020)
        assert g.GetDIBits(self.dc, self.bmp, 0, self.h, self.buf, ctypes.byref(self.bmi), 0)
        return self.buf.raw

