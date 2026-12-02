from kivy.graphics.texture import Texture
from kivy.utils import get_color_from_hex as hx

BG = hx("#0B0C0F")
BG2 = hx("#12141A")
SURFACE = hx("#171A21")
RAISED = hx("#1F232C")
HAIRLINE = (1, 1, 1, 0.06)
TEXT = hx("#F2F4F8")
TEXT2 = hx("#8A90A0")
ACCENT = hx("#C4164F")
ACCENT_HI = hx("#E6396B")
SUCCESS = hx("#3DDC97")
WARNING = hx("#FFB84D")
DANGER = hx("#FF4D5E")


def vertical_gradient(top, bottom):
    tex = Texture.create(size=(1, 2), colorfmt="rgba")
    buf = bytes(int(c * 255) for c in (*bottom[:3], 1, *top[:3], 1))  # row 0 = bottom
    tex.blit_buffer(buf, colorfmt="rgba", bufferfmt="ubyte")
    tex.mag_filter = "linear"
    return tex