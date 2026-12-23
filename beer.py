"""The manager's looks: colours, pint glasses, and a header that bubbles while it is working. No image files needed."""
import base64
import math
import random
import struct
import tkinter as tk
import zlib

FOAM, MALT, TOAST, HOP = "#fffaf0", "#3b2314", "#6b4d33", "#44702a"  # page, text, quiet text, main buttons
GRAIN, GLOW, STRAW = "#f3e0b5", "#f9cf72", "#fdebc0"  # other buttons, a button being pressed, the selected row
PALE, AMBER = (246, 190, 66), (222, 142, 28)  # top and bottom of the beer
HEADER, HEAD = 92, 26  # heights of the header and of the foam on it


def picture(width, height, colour):
    """A PhotoImage from colour(x, y) -> (red, green, blue, alpha)."""
    rows = b"".join(b"\0" + b"".join(bytes(int(v) for v in colour(x + .5, y + .5)) for x in range(width)) for y in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return tk.PhotoImage(data=base64.b64encode(png))


def cover(distance):
    """How much of a pixel lies inside an edge this far away."""
    return max(0.0, min(1.0, distance + .5))


def over(top, amount, under):
    """Lay a colour over (red, green, blue, alpha)."""
    alpha = amount + under[3] / 255 * (1 - amount)
    if not alpha:
        return 0, 0, 0, 0
    return tuple((t * amount + u * under[3] / 255 * (1 - amount)) / alpha for t, u in zip(top, under)) + (alpha * 255,)


def pint(size=30, level=1.0):
    """A pint glass with the usual bulge below the rim, filled to level (0 to 1). A full one has a creamy head."""
    s, malt = size / 30, (59, 35, 20)

    def colour(x, y):
        x, y = x / s - 15, y / s
        bulge = 1.2 * math.exp(-((y - 8.8) / 2.3) ** 2)
        half = 7.4 - 2.3 * max(0.0, y - 2) / 26 + bulge  # half the width of the glass at this height
        glass = min(half - abs(x), y - 2, 28 - y)
        liquid = min(half - 1.2 - abs(x), 25.6 - y) * s  # the base of the glass is thick
        out = over(malt, cover(glass * s), (0, 0, 0, 0))
        out = over((246, 243, 234), cover((glass - 1.2) * s), out)
        if level:
            top = 25.6 - 22.6 * level
            shade = max(0.0, min(1.0, (y - top) / 22))
            beer = tuple(a + (b - a) * shade for a, b in zip((245, 180, 48), (214, 126, 20)))
            out = over(beer, min(cover(liquid), cover((y - top) * s)), out)
        if level == 1:
            dome = 1.1 + 1.5 * (x / 7.4) ** 2  # the head stands a little proud of the rim
            out = over(malt, min(cover((half - abs(x)) * s), cover((y - dome + 1.1) * s), cover((4 - y) * s)), out)
            out = over((255, 250, 235), min(cover(liquid), cover((y - dome) * s), cover((8.2 + .35 * math.sin(x * 1.3) - y) * s)), out)
        if level:
            shine = min(.7 - abs(x + 3.9 - y * .03), y - max(10.5, 25.6 - 22.6 * level + 1.5), 22 - y) * s
            out = over((255, 232, 170), cover(shine) * .85, out)
        return out
    return picture(size, size, colour)


def bubble(radius):
    size = radius * 2 + 2

    def colour(x, y):
        d = ((x - size / 2) ** 2 + (y - size / 2) ** 2) ** .5
        return 255, 246, 214, 255 * min(cover(radius - d), .35 + .5 * cover(d - radius + 1.6))
    return picture(size, size, colour)


def froth(width=150):
    """The foam along the top of the header. Its ends match, so copies can sit side by side."""
    blobs = [(8, 9, 13), (27, 6, 13), (45, 11, 12), (63, 5, 14), (82, 10, 13), (101, 6, 13), (120, 12, 12), (138, 6, 14)]
    blobs += [(x + d, y, r) for x, y, r in blobs for d in (-width, width)]
    page = tuple(int(FOAM[i:i + 2], 16) for i in (1, 3, 5))

    def edge(x, y):
        return cover(max([12 - y] + [r - ((x - cx) ** 2 + (y - cy) ** 2) ** .5 for cx, cy, r in blobs]))

    def colour(x, y):
        return over(page, edge(x, y), (150, 84, 10, 70 * edge(x, y - 2)))
    return picture(width, HEAD + 2, colour)


class Header(tk.Canvas):
    """A glass of beer. The bubbles rise while the manager is working."""

    def __init__(self, parent, title, note, font):
        super().__init__(parent, height=HEADER, highlightthickness=0, bg="#de8e1c")
        self.words, self.font, self.working = (title, note), font, False
        self.froth, self.shapes = froth(), [bubble(r) for r in (2, 3, 4, 6)]
        self.bubbles, self.room = [], (0, 1)
        self.bind("<Configure>", self.pour)

    def pour(self, event):
        self.delete("all")
        for y in range(HEADER):
            part = y / HEADER
            self.create_line(0, y, event.width, y, fill="#%02x%02x%02x" % tuple(int(a + (b - a) * part) for a, b in zip(PALE, AMBER)))
        title = self.create_text(28, 58, text=self.words[0], anchor="w", fill=MALT, font=self.font)
        note = self.create_text(event.width - 28, 60, text=self.words[1], anchor="e", fill=MALT, font=(self.font[0].replace(" Black", ""), 10, "bold"))
        left = self.bbox(title)[2] + 14
        self.room = left, max(left + 1, self.bbox(note)[0] - 14)  # keeps the bubbles clear of the words
        luck = random.Random(5)
        self.bubbles = []
        for _ in range((self.room[1] - self.room[0]) // 14):
            size = luck.randrange(len(self.shapes))
            item = self.create_image(luck.randrange(*self.room), luck.randrange(HEAD + 6, HEADER), image=self.shapes[size])
            self.bubbles.append((item, .5 + size * .3 + luck.random() * .5))
        for x in range(0, event.width, self.froth.width()):
            self.create_image(x, 0, image=self.froth, anchor="nw")

    def work(self, working):
        if working and not self.working:
            self.working = True
            self.rise()
        self.working = working

    def rise(self):
        if not self.working:
            return
        for item, speed in self.bubbles:
            self.move(item, 0, -speed)
            x, y = self.coords(item)
            if y < HEAD - 8:
                self.coords(item, random.randrange(*self.room), HEADER + 8)
        self.after(40, self.rise)
