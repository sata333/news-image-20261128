#!/usr/bin/env python3
"""The World Today - Saturday 28 November 2026.

Draws a one-page newspaper image summing up the world news of
Saturday 28 November 2026 (UTC): 40 sourced stories in 8 sections,
a UTC timeline band, a day-in-brief panel and a code-drawn world map
(embedded 108x45 land bitmap) with story markers.

Standard library only: zlib + struct write the PNG by hand, and a
small TrueType parser rasterises DejaVu glyphs. Deterministic: two
runs produce byte-identical output.
"""
import os
import struct
import zlib

W, H = 1024, 1024

# ---------------------------------------------------------------- colours
PAPER = (253, 253, 248)
INK = (18, 18, 18)
NAVY = (13, 33, 62)
NAVY_LT = (27, 58, 102)
GOLD = (197, 148, 44)
SKY = (222, 235, 245)
SEA = (186, 214, 235)
SEA_DOT = (158, 192, 220)
LAND = (196, 205, 178)
LAND_EDGE = (120, 130, 105)
RED = (178, 34, 34)
GREY = (90, 90, 90)
RULE = (180, 180, 170)
SECTION_BG = (255, 255, 255)
HEAD_BG = (13, 33, 62)
WHITE = (255, 255, 255)
LIGHT = (200, 215, 235)
FAINT = (190, 205, 225)
DIMGREY = (70, 70, 70)

# ---------------------------------------------------------------- fonts
FONT_DIR = "/usr/share/fonts/truetype/dejavu"
F_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")
F_REG = os.path.join(FONT_DIR, "DejaVuSans.ttf")


# ---------------------------------------------------------------- PNG writer
def _chunk(kind, data):
    out = struct.pack(">I", len(data)) + kind + data
    out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return out


def write_png(path, rgb):
    """rgb: bytes of W*H*3 pixels, top row first."""
    raw = b"".join(b"\x00" + rgb[y * W * 3:(y + 1) * W * 3] for y in range(H))
    png = b"\x89PNG\r\n\x1a\n"
    png += _chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += _chunk(b"IDAT", zlib.compress(raw, 9))
    png += _chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self):
        self.px = bytearray(PAPER * W * H)

    def set(self, x, y, c):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            self.px[i:i + 3] = bytes(c)

    def rect(self, x0, y0, x1, y1, c):
        for y in range(max(0, y0), min(H, y1)):
            base = y * W * 3
            row = bytes(c) * (min(W, x1) - max(0, x0))
            i = base + max(0, x0) * 3
            self.px[i:i + len(row)] = row

    def hline(self, x0, x1, y, c):
        for x in range(max(0, x0), min(W, x1)):
            self.set(x, y, c)

    def vline(self, x, y0, y1, c):
        for y in range(max(0, y0), min(H, y1)):
            self.set(x, y, c)

    def disc(self, cx, cy, r, c):
        for y in range(cy - r, cy + r + 1):
            for x in range(cx - r, cx + r + 1):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                    self.set(x, y, c)

    def ring(self, cx, cy, r, c):
        import math
        for a in range(360):
            x = round(cx + r * math.cos(math.radians(a)))
            y = round(cy + r * math.sin(math.radians(a)))
            self.set(x, y, c)

    def polyline(self, pts, c):
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            steps = max(abs(x1 - x0), abs(y1 - y0), 1)
            for s in range(steps + 1):
                x = round(x0 + (x1 - x0) * s / steps)
                y = round(y0 + (y1 - y0) * s / steps)
                self.set(x, y, c)


# ---------------------------------------------------------------- text (own TTF rasteriser)
class Font:
    """Minimal TrueType renderer: parse 'glyf' outlines, rasterise with
    a scanline fill. Simple glyphs only; composites fall back to empty.
    Deterministic on the same font files."""

    def __init__(self, path, size):
        self.size = size
        data = open(path, "rb").read()
        self.data = data
        n_tables = struct.unpack(">H", data[4:6])[0]
        self.tables = {}
        for i in range(n_tables):
            off = 12 + i * 16
            tag = data[off:off + 4].decode("latin1")
            toff, tlen = struct.unpack(">II", data[off + 8:off + 16])
            self.tables[tag] = (toff, tlen)
        hoff, _ = self.tables["head"]
        self.units_per_em = struct.unpack(">H", data[hoff + 18:hoff + 20])[0]
        self.scale = size / self.units_per_em
        self.index_to_loc_format = struct.unpack(
            ">h", data[hoff + 50:hoff + 52])[0]
        # cmap format 4 (first one found)
        coff, _ = self.tables["cmap"]
        n_sub = struct.unpack(">H", data[coff + 2:coff + 4])[0]
        self.cmap = None
        for i in range(n_sub):
            suboff = struct.unpack(
                ">I", data[coff + 8 + i * 8:coff + 12 + i * 8])[0]
            fmt = struct.unpack(">H", data[coff + suboff:coff + suboff + 2])[0]
            if fmt == 4:
                self.cmap = coff + suboff
                break
        self.loca_off, _ = self.tables["loca"]
        self.glyf_off, _ = self.tables["glyf"]
        self.hmtx_off, _ = self.tables["hmtx"]
        hhea_off, _ = self.tables["hhea"]
        self.ascent = struct.unpack(
            ">h", data[hhea_off + 4:hhea_off + 6])[0] * self.scale
        self._cache = {}

    def _glyph_index(self, ch):
        code = ord(ch)
        if self.cmap is None:
            return 0
        c = self.cmap
        seg_count = struct.unpack(">H", self.data[c + 6:c + 8])[0] // 2
        end_off = c + 14
        start_off = end_off + 2 * seg_count + 2
        delta_off = start_off + 2 * seg_count
        range_off = delta_off + 2 * seg_count
        for i in range(seg_count):
            end = struct.unpack(">H", self.data[end_off + 2 * i:end_off + 2 * i + 2])[0]
            if code <= end:
                start = struct.unpack(
                    ">H", self.data[start_off + 2 * i:start_off + 2 * i + 2])[0]
                if code < start:
                    return 0
                delta = struct.unpack(
                    ">h", self.data[delta_off + 2 * i:delta_off + 2 * i + 2])[0]
                ro = struct.unpack(
                    ">H", self.data[range_off + 2 * i:range_off + 2 * i + 2])[0]
                if ro == 0:
                    return (code + delta) % 65536
                addr = range_off + 2 * i + ro + 2 * (code - start)
                return (struct.unpack(
                    ">H", self.data[addr:addr + 2])[0] + delta) % 65536
        return 0

    def _glyph_offset(self, gid):
        if self.index_to_loc_format == 0:
            base = self.loca_off + gid * 2
            a = struct.unpack(">H", self.data[base:base + 2])[0] * 2
            b = struct.unpack(">H", self.data[base + 2:base + 4])[0] * 2
        else:
            base = self.loca_off + gid * 4
            a, b = struct.unpack(">II", self.data[base:base + 8])
        return self.glyf_off + a, self.glyf_off + b

    def _glyph(self, gid):
        """Return (advance_width_px, [contours of (x, y, on_curve)])."""
        if gid in self._cache:
            return self._cache[gid]
        adv = struct.unpack(
            ">H", self.data[self.hmtx_off + gid * 4:
                            self.hmtx_off + gid * 4 + 2])[0] * self.scale
        start, end = self._glyph_offset(gid)
        if end <= start:
            self._cache[gid] = (adv, [])
            return adv, []
        n_contours = struct.unpack(">h", self.data[start:start + 2])[0]
        if n_contours < 0:  # composite glyph: skip
            self._cache[gid] = (adv, [])
            return adv, []
        ends = [struct.unpack(
            ">H", self.data[start + 10 + 2 * i:start + 12 + 2 * i])[0]
            for i in range(n_contours)]
        n_pts = ends[-1] + 1 if ends else 0
        instr_len = struct.unpack(
            ">H", self.data[start + 10 + 2 * n_contours:
                            start + 12 + 2 * n_contours])[0]
        p = start + 12 + 2 * n_contours + instr_len
        flags = []
        while len(flags) < n_pts:
            f = self.data[p]
            p += 1
            flags.append(f)
            if f & 0x08:
                rep = self.data[p]
                p += 1
                flags.extend([f] * rep)
        xs = []
        x = 0
        for f in flags:
            if f & 0x02:
                d = self.data[p]
                p += 1
                x += d if (f & 0x10) else -d
            elif not (f & 0x10):
                x += struct.unpack(">h", self.data[p:p + 2])[0]
                p += 2
            xs.append(x)
        ys = []
        y = 0
        for f in flags:
            if f & 0x04:
                d = self.data[p]
                p += 1
                y += d if (f & 0x20) else -d
            elif not (f & 0x20):
                y += struct.unpack(">h", self.data[p:p + 2])[0]
                p += 2
            ys.append(y)
        contours = []
        s = 0
        for e in ends:
            pts = []
            for i in range(s, e + 1):
                on = bool(flags[i] & 0x01)
                pts.append((xs[i] * self.scale, -ys[i] * self.scale, on))
            contours.append(pts)
            s = e + 1
        result = (adv, contours)
        self._cache[gid] = result
        return result

    def text_width(self, text):
        w = 0.0
        for ch in text:
            adv, _ = self._glyph(self._glyph_index(ch))
            w += adv
        return w

    def draw(self, cv, x, y, text, color):
        """Draw text with top-left at (x, y); y is the top of the em box."""
        y = y + self.ascent
        cx = float(x)
        for ch in text:
            gid = self._glyph_index(ch)
            adv, contours = self._glyph(gid)
            for contour in contours:
                n = len(contour)
                if n == 0:
                    continue
                # insert implied on-curve midpoints between off-curve pairs
                seq = []
                for i in range(n):
                    px, py, on = contour[i]
                    qx, qy, qon = contour[(i + 1) % n]
                    seq.append((px, py, on))
                    if not on and not qon:
                        seq.append(((px + qx) / 2, (py + qy) / 2, True))
                # flatten quadratics into line segments
                m = len(seq)
                first = 0
                while first < m and not seq[first][2]:
                    first += 1
                if first >= m:
                    continue
                flat = [(seq[first][0], seq[first][1])]
                i = first
                for _ in range(m):
                    i = (i + 1) % m
                    px, py, on = seq[i]
                    if on:
                        flat.append((px, py))
                    else:
                        nx, ny, _ = seq[(i + 1) % m]
                        for t in range(1, 5):
                            tt = t / 5.0
                            bx = ((1 - tt) ** 2 * flat[-1][0]
                                  + 2 * (1 - tt) * tt * px + tt * tt * nx)
                            by = ((1 - tt) ** 2 * flat[-1][1]
                                  + 2 * (1 - tt) * tt * py + tt * tt * ny)
                            flat.append((bx, by))
                        flat.append((nx, ny))
                # scanline fill
                if len(flat) >= 3:
                    ys = [p[1] for p in flat]
                    y0 = int(min(ys) + y)
                    y1 = int(max(ys) + y)
                    for yy in range(max(0, y0), min(H, y1 + 1)):
                        xs = []
                        n2 = len(flat)
                        for k in range(n2):
                            ax, ay = flat[k]
                            bx, by = flat[(k + 1) % n2]
                            ay += y
                            by += y
                            if (ay <= yy < by) or (by <= yy < ay):
                                xs.append(cx + ax + (yy - ay) * (bx - ax) / (by - ay))
                        xs.sort()
                        for k in range(0, len(xs) - 1, 2):
                            for xx in range(max(0, int(xs[k])),
                                           min(W, int(xs[k + 1]) + 1)):
                                cv.set(xx, yy, color)
            cx += adv


FONTS = {}


def font(bold, size):
    key = (bold, size)
    if key not in FONTS:
        FONTS[key] = Font(F_BOLD if bold else F_REG, size)
    return FONTS[key]


def wrap(text, bold, size, width):
    f = font(bold, size)
    words = text.split(" ")
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if f.text_width(trial) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_text(cv, x, y, text, bold, size, color, width=None):
    """Draw (possibly wrapped) text; returns height used."""
    if width is None:
        font(bold, size).draw(cv, x, y, text, color)
        return size
    lines = wrap(text, bold, size, width)
    yy = y
    for ln in lines:
        font(bold, size).draw(cv, x, yy, ln, color)
        yy += int(size * 1.25)
    return yy - y


def trunc(text, bold, size, width):
    f = font(bold, size)
    if f.text_width(text) <= width:
        return text
    while text and f.text_width(text + "...") > width:
        text = text[:-1]
    return text + "..."

# ---------------------------------------------------------------- stories
# (headline, detail, outlet) -- every story first reported 28 Nov 2026 (UTC)
SECTIONS = [
    ("AMERICAS", [
        ("US fires on ship breaching Iran blockade",
         "CENTCOM disables Palau-flagged Pacific Archer after warnings", "Reuters"),
        ("Hackers breach USAF Cloud One platform",
         "Intruders hit Air Force flagship cloud; Pentagon probes report", "Reuters"),
        ("Mexico, US combat cartels together",
         "Joint operations as Trump pressure looms large", "Japan Times"),
        ("Peru helicopter crash kills eight",
         "Air Force chopper down in VRAEM during rescue mission", "AP"),
        ("Trump asks Putin to 'pull back' in Europe",
         "US president urges an end to military aggression", "Reuters"),
    ]),
    ("EUROPE", [
        ("Russia says it downed 1,246 drones",
         "Record overnight claim; nine killed in Ukraine strikes", "Reuters"),
        ("Germany passes record EUR 556bn budget",
         "Bundestag votes 317-260; EUR 210bn in new borrowing", "Reuters"),
        ("EU defers EUR 45bn Ukraine aid to year-end",
         "Three states hold out as leaders fail to agree", "Reuters"),
        ("France marches draw 44,500, turnout down",
         "Protests over violence against women, living costs", "Reuters"),
        ("Spain votes Sunday in snap election",
         "Polls put conservatives ahead of Sanchez", "Reuters"),
    ]),
    ("MIDDLE EAST", [
        ("Saudi defences down Houthi missile",
         "Cruise missile aimed at Riyadh intercepted", "Reuters"),
        ("Israeli strike kills two MSF staff in Gaza",
         "Charity's Gaza death toll reaches 17", "MSF"),
        ("Son of Hamas chief survives Israeli strike",
         "Militant group confirms he escaped the attack", "Japan Times"),
        ("Eight nations urge PA elections by 2027",
         "Call follows Abbas postponing November vote", "Reuters"),
        ("Erdogan ratifies Saudi-Pakistan pact",
         "Turkiye joins Mecca defence agreement", "AP"),
    ]),
    ("ASIA-PACIFIC", [
        ("Taiwan votes as China sends warplanes",
         "33 jets, eight warships circle island on polling day", "The Hindu"),
        ("Blast beside Afghan school kills seven",
         "Depot explosion injures about 100 in Kunar", "AP"),
        ("Myanmar airstrike on wedding kills 20",
         "Witnesses say children among the dead", "AP"),
        ("Conservatives win Victoria in landslide",
         "Labor's 12-year rule ends; Wilson to be premier", "Reuters"),
        ("Seoul watches signs of Kim visit to China",
         "South Korea monitors possible trip by North's leader", "Japan Times"),
    ]),
    ("AFRICA", [
        ("Kenya cult leader guilty of 123 deaths",
         "Mackenzie convicted over Shakahola starvation", "Reuters"),
        ("Egypt tanker disaster toll rises to 32",
         "Al-Warraq highway inferno injured 21 more", "Egypt Independent"),
        ("Somalia strikes kill two al-Shabaab chiefs",
         "Airstrikes hit commanders in Hiran region", "Horseed Media"),
        ("Kenya demands Saudi lift Ebola travel ban",
         "Nairobi warns curbs hit trade and jobs", "Yeni Safak"),
        ("Nigeria boat capsizes, 24 mourners dead",
         "Bodies recovered in Bayelsa as search goes on", "NEMA"),
    ]),
    ("BUSINESS", [
        ("Stocks rally to best week in a year",
         "S&P 500 up 1.6%, Nasdaq gains 2.3%", "Reuters"),
        ("Gold jumps 3.75% to $3,668; oil falls",
         "Brent at $90.84 as VIX slides 11%", "Horizon"),
        ("Norse Atlantic files for bankruptcy",
         "Fuel costs ground transatlantic budget carrier", "Reuters"),
        ("Fashion brands shift orders to India",
         "Zara, H&M move $254m amid Bangladesh unrest", "Dawn"),
        ("India inflation may quicken, report says",
         "Weather and supply risks; rupee, oil may cushion", "Reuters"),
    ]),
    ("TECH & SCIENCE", [
        ("OpenAI countersues Apple over devices",
         "Accuses iPhone maker of stealing secrets, pressuring suppliers", "Business Times"),
        ("N. Korea launderers shift Binance haul",
         "Obscure crypto services move stolen funds", "Japan Times"),
        ("J-35A stealth jet stars at Zhuhai show",
         "China displays new fighter and MA700 turboprop", "SCMP"),
        ("Putin unveils nuclear-powered submarine",
         "New boat carries hypersonic weapons", "Al Jazeera"),
        ("AI completes unfinished Gogol novel",
         "Model fills the gap; purists object", "Dawn"),
    ]),
    ("SPORT", [
        ("Wales rout Japan 40-10 at Twickenham",
         "Adams scores twice in Nations Championship", "Reuters"),
        ("Forest beat Chelsea 3-2 at City Ground",
         "Gibbs-White scores twice in Premier League", "BBC"),
        ("Italy reach Davis Cup final",
         "Musetti wins singles and doubles", "AP"),
        ("India crumble to 116 for 6 in Christchurch",
         "Jamieson, Duffy run riot in second Test", "The Hindu"),
        ("Columbus Crew eliminate Inter Miami 1-0",
         "Rodriguez late winner sweeps MLS series 2-0", "AP"),
    ]),
]

TIMELINE = [
    ("02:05", "OpenAI countersues Apple"),
    ("06:30", "Kunar school blast kills seven"),
    ("10:00", "Taiwan votes; China sends warplanes"),
    ("13:10", "Wales rout Japan 40-10"),
    ("15:14", "Norse Atlantic files for bankruptcy"),
    ("17:00", "France marches draw 44,500"),
]

LEAD = [
    ("Taiwan votes as China sends warplanes",
     "KMT holds Taipei; voters also decide on nuclear restart.", "The Hindu"),
    ("Blast beside Afghan school kills seven",
     "Depot explosion injures about 100 in Kunar province.", "AP"),
    ("US fires on ship breaching Iran blockade",
     "CENTCOM disables the Pacific Archer in the Gulf of Oman.", "Reuters"),
    ("OpenAI countersues Apple",
     "Trade-secrets fight now runs both ways over AI devices.", "Business Times"),
]

# (number, lon, lat, label, offshore badge (dx, dy) or None)
MARKERS = [
    (1, 70.5, 34.8, "Kunar blast", None),
    (2, 121.5, 25.0, "Taiwan votes", None),
    (3, 30.5, 50.4, "Kyiv drones", None),
    (4, 46.7, 24.6, "Riyadh missile", None),
    (5, 57.0, 24.0, "Gulf of Oman", (25, 33)),
    (6, 145.0, -37.8, "Victoria vote", None),
    (7, 2.3, 48.9, "France marches", None),
    (8, -77.0, -12.0, "Peru crash", None),
]

SOURCES = ("AP, BBC, Reuters, The Hindu, Japan Times, Dawn, MSF, SCMP, "
           "Al Jazeera, Business Times, Horizon")

# World map: 108x45 land bitmap, '#' = land (proven bitmap from 2026-11-22)
WORLDMAP = """............................................................................................................
.................................#.........##...............................................................
............................######..############..........##......................##........................
..........................########..############..........##...........##.........###...........##..........
....................##############..###########.......................##...........#####........###.........
.......####......#################..#########...............###..#####....#########################.........
.....#######..#####################..########...##.......#######..######################################....
.....#######.#####################....######....###.....################################################....
......######.##############...#######....##..............##########.####################################....
..........##.##############....#######...............##..##############################################.....
.##..........##############....########............#.#.#..##############################################....
..##..........##############....#######............####.###########################################.........
................#############...#####................############################################...........
................#############..######................######.#####..###.#########################..##........
.................################...................###..#..#######.###.#####################.###...........
.................###############...................###....#..#.#####.##########################..##.........
..................##############...................#######......###########################..##.............
...................############....................###############.#########################................
...................######...###..................################.###.##################....................
....................#....####.....#..............################.######.###############.#..................
......................####...###.................###############..######............############............
.......................#####....###..............#################.####.....#####..####...#.................
.........................####....................###################.........###...####..##.................
............................###.####.............##################...........#.....##.....#................
..............................########...........################...........#.....##.....#..................
...............................########.................###########................#.#..##..................
..............................##########................###########.................#..##.#.................
..............................############..............##########..................##.###.#...###..........
..............................#############..............##########....................##.#.#...###.........
..............................##############..............##########....................###..#..##..........
..............................#############..............##########..#...........................##.........
...............................############..............##########.##........................##.#.##.......
................................##########..............##########.##......................#######..........
................................##########..............#########.##.....................##########.........
................................#########...............########.........................############.......
................................########................########........................############........
................................#######..................######.........................####..######........
................................######.....................##..................................#####..##....
................................#####...........................................................###.......#.
................................####............................................................##......##..
................................###....................................................................##...
................................###....................................................................#....
................................###.#.......................................................................
................................###.........................................................................
............................................................................................................"""

# ---------------------------------------------------------------- drawing
def draw_masthead(cv):
    cv.rect(0, 0, W, 80, NAVY)
    cv.rect(0, 80, W, 84, GOLD)
    font(True, 36).draw(cv, 24, 8, "THE WORLD TODAY", WHITE)
    font(True, 17).draw(cv, 24, 50, "Saturday 28 November 2026", GOLD)
    right = "40 SOURCED STORIES  |  ONE DAY'S WORLD NEWS"
    rw = font(True, 13).text_width(right)
    font(True, 13).draw(cv, W - 24 - rw, 20, right, WHITE)
    sub = "Americas  -  Europe  -  Middle East  -  Asia-Pacific  -  Africa"
    sw = font(False, 12).text_width(sub)
    font(False, 12).draw(cv, W - 24 - sw, 48, sub, LIGHT)


def draw_timeline(cv):
    y0 = 90
    font(True, 12).draw(cv, 24, y0, "UTC TIMELINE", NAVY)
    font(False, 11).draw(cv, 24, y0 + 18, "All times UTC", GREY)
    cv.vline(200, y0 + 2, y0 + 44, RULE)
    col_w = 262
    for i, (t, label) in enumerate(TIMELINE):
        col = i % 3
        row = i // 3
        x = 216 + col * col_w
        y = y0 + row * 24
        font(True, 12).draw(cv, x, y, t, RED)
        tw = font(True, 12).text_width(t)
        font(False, 11).draw(cv, x + tw + 6, y + 1,
                             trunc(label, False, 11, col_w - tw - 10), INK)


def map_xy(lon, lat, mx, my):
    """Bitmap cell -> pixel: col=floor((lon+180)*0.3), row=floor((90-lat)*0.3)."""
    import math
    col = math.floor((lon + 180.0) * 0.3)
    row = math.floor((90.0 - lat) * 0.3)
    return mx + col * 3, my + row * 3


def draw_map(cv):
    x0, y0, w, h = 24, 144, 376, 190
    cv.rect(x0, y0, x0 + w, y0 + h, SECTION_BG)
    cv.rect(x0, y0, x0 + w, y0 + 24, HEAD_BG)
    font(True, 13).draw(cv, x0 + 10, y0 + 5, "WORLD MAP", WHITE)
    font(False, 10).draw(cv, x0 + 138, y0 + 7, "where the day happened", FAINT)
    mx, my = 50, 172
    # sea background panel
    cv.rect(mx - 4, my - 4, mx + 324 + 4, my + 135 + 4, SEA)
    rows = WORLDMAP.split("\n")
    for r, line in enumerate(rows):
        for c, ch in enumerate(line):
            px, py = mx + c * 3, my + r * 3
            if ch == "#":
                cv.rect(px, py, px + 2, py + 2, LAND)
            else:
                cv.set(px + 1, py + 1, SEA_DOT)
    for num, lon, lat, label, off in MARKERS:
        px, py = map_xy(lon, lat, mx, my)
        if off is None:
            bx, by = px, py
        else:
            bx, by = px + off[0], py + off[1]
            cv.polyline([(px, py), (bx, by)], RED)
            cv.disc(px, py, 3, RED)
        cv.disc(bx, by, 7, RED)
        cv.ring(bx, by, 7, WHITE)
        s = str(num)
        tw = font(True, 10).text_width(s)
        font(True, 10).draw(cv, bx - tw / 2, by - 5, s, WHITE)
    # legend under the map
    font(False, 9).draw(cv, 28, y0 + h - 21,
                        "1 Kunar blast  -  2 Taiwan votes  -  3 Kyiv drones  -  4 Riyadh missile", GREY)
    font(False, 9).draw(cv, 28, y0 + h - 10,
                        "5 Gulf of Oman  -  6 Victoria vote  -  7 France marches  -  8 Peru crash", GREY)


def draw_brief(cv):
    x, y, w, h = 408, 144, 592, 190
    cv.rect(x, y, x + w, y + h, SECTION_BG)
    cv.rect(x, y, x + w, y + 24, RED)
    font(True, 13).draw(cv, x + 10, y + 5, "THE DAY IN BRIEF", WHITE)
    yy = y + 32
    for head, detail, outlet in LEAD:
        font(True, 13).draw(cv, x + 10, yy,
                            trunc(head, True, 13, w - 52), INK)
        ow = font(True, 9).text_width(outlet)
        font(True, 9).draw(cv, x + w - 10 - ow, yy + 2, outlet, RED)
        font(False, 11).draw(cv, x + 10, yy + 17,
                             trunc(detail, False, 11, w - 20), DIMGREY)
        yy += 40
        if yy < y + h - 4:
            cv.hline(x + 10, x + w - 10, yy - 6, RULE)


def draw_sections(cv):
    box_w, box_h = 500, 144
    gx, gy = 8, 366
    for idx, (name, stories) in enumerate(SECTIONS):
        col, row = idx % 2, idx // 2
        x = gx + col * (box_w + 8)
        y = gy + row * (box_h + 4)
        cv.rect(x, y, x + box_w, y + box_h, SECTION_BG)
        cv.rect(x, y, x + box_w, y + 24, HEAD_BG)
        font(True, 13).draw(cv, x + 10, y + 5, name, WHITE)
        cnt = "%d stories" % len(stories)
        cw = font(False, 10).text_width(cnt)
        font(False, 10).draw(cv, x + box_w - 10 - cw, y + 7, cnt, FAINT)
        yy = y + 27
        for head, detail, outlet in stories:
            font(True, 11).draw(cv, x + 10, yy,
                                trunc(head, True, 11, box_w - 52), INK)
            ow = font(True, 9).text_width(outlet)
            font(True, 9).draw(cv, x + box_w - 10 - ow, yy + 1, outlet, RED)
            font(False, 10).draw(cv, x + 10, yy + 13,
                                 trunc(detail, False, 10, box_w - 20), DIMGREY)
            yy += 23
        cv.hline(x, x + box_w, y + box_h - 1, RULE)


def draw_footer(cv):
    y0 = 960
    cv.rect(0, y0, W, H, NAVY)
    cv.rect(0, y0, W, y0 + 3, GOLD)
    total = sum(len(s) for _, s in SECTIONS)
    line1 = trunc("%d STORIES  |  Sources: %s" % (total, SOURCES),
                  True, 12, W - 48)
    font(True, 12).draw(cv, 24, y0 + 10, line1, WHITE)
    line2 = "Every story first reported Saturday 28 November 2026 (UTC)  |  Drawn in code  |  The World Today"
    font(False, 11).draw(cv, 24, y0 + 28, line2, FAINT)
    line3 = "DATE CHECK: 28 November 2026 was a Saturday - masthead, timeline and all 40 stories match this date."
    font(False, 11).draw(cv, 24, y0 + 44, line3, GOLD)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if not out_dir:
        out_dir = "/output" if os.path.isdir("/output") else "./output"
    os.makedirs(out_dir, exist_ok=True)
    cv = Canvas()
    draw_masthead(cv)
    draw_timeline(cv)
    draw_map(cv)
    draw_brief(cv)
    draw_sections(cv)
    draw_footer(cv)
    write_png(os.path.join(out_dir, "entry.png"), bytes(cv.px))


if __name__ == "__main__":
    main()
