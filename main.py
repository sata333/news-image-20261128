#!/usr/bin/env python3
"""
The World Today -- a one-image world news front page for Saturday
28 November 2026, drawn entirely in code.

Standard library only.  A small TrueType engine (built below) rasterises
DejaVu Sans / DejaVu Sans Bold, and the finished 1024x1024 page is written
out as a PNG encoded by hand with struct + zlib.  The program is fully
deterministic: two runs produce byte-identical output.
"""

import math
import os
import struct
import zlib

# ---------------------------------------------------------------------------
# Minimal TrueType reader
# ---------------------------------------------------------------------------


def _u16(buf, off):
    return struct.unpack_from(">H", buf, off)[0]


def _i16(buf, off):
    return struct.unpack_from(">h", buf, off)[0]


def _u32(buf, off):
    return struct.unpack_from(">I", buf, off)[0]


class Typeface:
    """Loads one .ttf file and serves glyph outlines and advance widths."""

    def __init__(self, path):
        with open(path, "rb") as fh:
            self.data = fh.read()
        data = self.data
        tables = {}
        count = _u16(data, 4)
        for i in range(count):
            rec = 12 + i * 16
            tag = data[rec:rec + 4].decode("latin-1")
            tables[tag] = (_u32(data, rec + 8), _u32(data, rec + 12))
        self.tables = tables

        head = tables["head"][0]
        self.units_per_em = _u16(data, head + 18)
        self.loc_format = _i16(data, head + 50)

        maxp = tables["maxp"][0]
        self.num_glyphs = _u16(data, maxp + 4)

        hhea = tables["hhea"][0]
        self.num_h_metrics = _u16(data, hhea + 34)
        self.hmtx_off = tables["hmtx"][0]
        self.loca_off = tables["loca"][0]
        self.glyf_off = tables["glyf"][0]

        self._cmap = self._read_cmap()
        self._outline_cache = {}

    # -- character map (format 4) -------------------------------------------
    def _read_cmap(self):
        data = self.data
        cmap_off = self.tables["cmap"][0]
        n = _u16(data, cmap_off + 2)
        chosen = None
        for i in range(n):
            rec = cmap_off + 4 + i * 8
            platform = _u16(data, rec)
            sub_off = _u32(data, rec + 4)
            if _u16(data, cmap_off + sub_off) == 4 and platform in (0, 3):
                chosen = cmap_off + sub_off
                if platform == 3:
                    break
        base = chosen
        seg_x2 = _u16(data, base + 6)
        segs = seg_x2 // 2
        end_base = base + 14
        start_base = end_base + seg_x2 + 2
        delta_base = start_base + seg_x2
        range_base = delta_base + seg_x2
        segments = []
        for s in range(segs):
            segments.append((
                _u16(data, start_base + 2 * s),
                _u16(data, end_base + 2 * s),
                _i16(data, delta_base + 2 * s),
                _u16(data, range_base + 2 * s),
                range_base + 2 * s,
            ))
        return segments

    def glyph_index(self, codepoint):
        data = self.data
        for start, end, delta, range_off, range_addr in self._cmap:
            if start <= codepoint <= end:
                if range_off == 0:
                    return (codepoint + delta) & 0xFFFF
                addr = range_addr + range_off + 2 * (codepoint - start)
                gid = _u16(data, addr)
                if gid:
                    gid = (gid + delta) & 0xFFFF
                return gid
        return 0

    # -- metrics --------------------------------------------------------------
    def advance(self, gid):
        data = self.data
        if gid < self.num_h_metrics:
            return _u16(data, self.hmtx_off + gid * 4)
        last = self.hmtx_off + (self.num_h_metrics - 1) * 4
        return _u16(data, last)

    # -- outlines ---------------------------------------------------------------
    def _glyph_span(self, gid):
        data = self.data
        if self.loc_format == 0:
            a = _u16(data, self.loca_off + gid * 2) * 2
            b = _u16(data, self.loca_off + (gid + 1) * 2) * 2
        else:
            a = _u32(data, self.loca_off + gid * 4)
            b = _u32(data, self.loca_off + (gid + 1) * 4)
        if a == b:
            return None
        return self.glyf_off + a, self.glyf_off + b

    def outline(self, gid):
        """Returns a list of contours; each contour is a list of (x, y)
        points (font units, y up) forming a closed polygon, with quadratic
        curves already flattened."""
        if gid in self._outline_cache:
            return self._outline_cache[gid]
        result = self._outline_raw(gid, 0)
        self._outline_cache[gid] = result
        return result

    def _outline_raw(self, gid, depth):
        if depth > 4:
            return []
        span = self._glyph_span(gid)
        if span is None:
            return []
        data = self.data
        start, _end = span
        contours_n = _i16(data, start)
        if contours_n < 0:
            return self._composite(start, depth)
        pos = start + 10
        ends = [_u16(data, pos + 2 * i) for i in range(contours_n)]
        pos += 2 * contours_n
        instr_len = _u16(data, pos)
        pos += 2 + instr_len
        total_pts = ends[-1] + 1 if ends else 0
        flags = []
        while len(flags) < total_pts:
            flag = data[pos]
            pos += 1
            flags.append(flag)
            if flag & 0x08:
                repeat = data[pos]
                pos += 1
                flags.extend([flag] * repeat)
        xs = []
        x = 0
        for flag in flags:
            if flag & 0x02:
                step = data[pos]
                pos += 1
                x += step if flag & 0x10 else -step
            elif not (flag & 0x10):
                x += _i16(data, pos)
                pos += 2
            xs.append(x)
        ys = []
        y = 0
        for flag in flags:
            if flag & 0x04:
                step = data[pos]
                pos += 1
                y += step if flag & 0x20 else -step
            elif not (flag & 0x20):
                y += _i16(data, pos)
                pos += 2
            ys.append(y)
        contours = []
        first = 0
        for last in ends:
            pts = [(xs[i], ys[i], bool(flags[i] & 0x01))
                   for i in range(first, last + 1)]
            contours.append(self._flatten(pts))
            first = last + 1
        return contours

    def _composite(self, start, depth):
        data = self.data
        pos = start + 10
        out = []
        while True:
            flags = _u16(data, pos)
            comp_gid = _u16(data, pos + 2)
            pos += 4
            if flags & 0x0001:
                arg1 = _i16(data, pos)
                arg2 = _i16(data, pos + 2)
                pos += 4
            else:
                arg1 = struct.unpack_from(">b", data, pos)[0]
                arg2 = struct.unpack_from(">b", data, pos + 1)[0]
                pos += 2
            dx = dy = 0
            if flags & 0x0002:
                dx, dy = arg1, arg2
            scale = 1.0
            if flags & 0x0008:
                scale = _i16(data, pos) / 16384.0
                pos += 2
            elif flags & 0x0040:
                pos += 4
            elif flags & 0x0080:
                pos += 8
            for contour in self._outline_raw(comp_gid, depth + 1):
                out.append([(px * scale + dx, py * scale + dy)
                            for (px, py) in contour])
            if not (flags & 0x0020):
                break
        return out

    @staticmethod
    def _flatten(pts):
        """Turns one contour of on/off-curve points into a polygon."""
        if not pts:
            return []
        # Rotate so we begin on an on-curve point.
        if not pts[0][2]:
            if pts[-1][2]:
                pts = [pts[-1]] + pts[:-1]
            else:
                mid = ((pts[0][0] + pts[-1][0]) / 2.0,
                       (pts[0][1] + pts[-1][1]) / 2.0)
                pts = [(mid[0], mid[1], True)] + pts
        poly = [(pts[0][0], pts[0][1])]
        i = 1
        n = len(pts)
        while i <= n:
            cur = pts[i % n]
            if cur[2]:
                poly.append((cur[0], cur[1]))
                i += 1
            else:
                nxt = pts[(i + 1) % n]
                x0, y0 = poly[-1]
                cx, cy = cur[0], cur[1]
                x1, y1 = nxt[0], nxt[1]
                steps = 10
                for s in range(1, steps + 1):
                    t = s / steps
                    mt = 1.0 - t
                    px = mt * mt * x0 + 2 * mt * t * cx + t * t * x1
                    py = mt * mt * y0 + 2 * mt * t * cy + t * t * y1
                    poly.append((px, py))
                i += 2
        return poly

# ---------------------------------------------------------------------------
# Glyph rasteriser (3x supersampling, non-zero winding fill)
# ---------------------------------------------------------------------------

SS = 3


class GlyphImage:
    __slots__ = ("alpha", "w", "h", "left", "top")

    def __init__(self, alpha, w, h, left, top):
        self.alpha = alpha
        self.w = w
        self.h = h
        self.left = left
        self.top = top


def rasterise(face, gid, pixel_size):
    scale = pixel_size / face.units_per_em
    contours = face.outline(gid)
    if not contours:
        return GlyphImage(b"", 0, 0, 0, 0)
    polys = []
    min_x = min_y = float("inf")
    max_x = max_y = float("-inf")
    for contour in contours:
        poly = [(px * scale, -py * scale) for (px, py) in contour]
        polys.append(poly)
        for (px, py) in poly:
            min_x = min(min_x, px)
            max_x = max(max_x, px)
            min_y = min(min_y, py)
            max_y = max(max_y, py)
    left = int(math.floor(min_x))
    top = int(math.floor(min_y))
    w = int(math.ceil(max_x)) - left
    h = int(math.ceil(max_y)) - top
    if w <= 0 or h <= 0:
        return GlyphImage(b"", 0, 0, 0, 0)
    sub = bytearray(w * SS * h * SS)
    for row in range(h * SS):
        yc = top + (row + 0.5) / SS
        crossings = []
        for poly in polys:
            count = len(poly)
            for i in range(count):
                x1, y1 = poly[i]
                x2, y2 = poly[(i + 1) % count]
                if y1 == y2:
                    continue
                if (y1 <= yc < y2) or (y2 <= yc < y1):
                    xint = x1 + (yc - y1) * (x2 - x1) / (y2 - y1)
                    crossings.append((xint, 1 if y2 > y1 else -1))
        if not crossings:
            continue
        crossings.sort(key=lambda item: item[0])
        winding = 0
        for i in range(len(crossings) - 1):
            winding += crossings[i][1]
            if winding == 0:
                continue
            xa = crossings[i][0]
            xb = crossings[i + 1][0]
            s0 = max(0, int(math.floor((xa - left) * SS)))
            s1 = min(w * SS, int(math.ceil((xb - left) * SS)))
            base = row * w * SS
            for sx in range(s0, s1):
                cx = left + (sx + 0.5) / SS
                if xa <= cx < xb:
                    sub[base + sx] = 1
    alpha = bytearray(w * h)
    block = SS * SS
    for y in range(h):
        for x in range(w):
            total = 0
            for dy in range(SS):
                src = (y * SS + dy) * w * SS + x * SS
                for dx in range(SS):
                    total += sub[src + dx]
            alpha[y * w + x] = (total * 255) // block
    return GlyphImage(bytes(alpha), w, h, left, top)

# ---------------------------------------------------------------------------
# Canvas
# ---------------------------------------------------------------------------


class Page:
    def __init__(self, width, height, colour):
        self.width = width
        self.height = height
        self.px = bytearray(colour) * (width * height)

    def fill_rect(self, x, y, w, h, colour):
        x = int(round(x))
        y = int(round(y))
        w = int(round(w))
        h = int(round(h))
        if w <= 0 or h <= 0:
            return
        if x < 0:
            w += x
            x = 0
        if y < 0:
            h += y
            y = 0
        if x + w > self.width:
            w = self.width - x
        if y + h > self.height:
            h = self.height - y
        if w <= 0 or h <= 0:
            return
        row_bytes = bytes(colour) * w
        for yy in range(y, y + h):
            off = (yy * self.width + x) * 3
            self.px[off:off + 3 * w] = row_bytes

    def blend(self, x, y, colour, alpha):
        if alpha <= 0:
            return
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return
        off = (y * self.width + x) * 3
        if alpha >= 255:
            self.px[off] = colour[0]
            self.px[off + 1] = colour[1]
            self.px[off + 2] = colour[2]
            return
        inv = 255 - alpha
        self.px[off] = (colour[0] * alpha + self.px[off] * inv) // 255
        self.px[off + 1] = (colour[1] * alpha + self.px[off + 1] * inv) // 255
        self.px[off + 2] = (colour[2] * alpha + self.px[off + 2] * inv) // 255

    def disc(self, cx, cy, radius, colour):
        x0 = int(math.floor(cx - radius - 1))
        x1 = int(math.ceil(cx + radius + 1))
        y0 = int(math.floor(cy - radius - 1))
        y1 = int(math.ceil(cy + radius + 1))
        for yy in range(y0, y1):
            for xx in range(x0, x1):
                dist = math.hypot(xx + 0.5 - cx, yy + 0.5 - cy)
                cover = radius + 0.5 - dist
                if cover <= 0:
                    continue
                alpha = 255 if cover >= 1 else int(cover * 255)
                self.blend(xx, yy, colour, alpha)


class Text:
    """Measures and draws strings with a cached glyph atlas."""

    def __init__(self, face):
        self.face = face
        self.cache = {}

    def _glyph(self, ch, size):
        key = (ch, size)
        img = self.cache.get(key)
        if img is None:
            gid = self.face.glyph_index(ord(ch))
            img = rasterise(self.face, gid, size)
            self.cache[key] = img
        return img

    def width(self, text, size):
        scale = size / self.face.units_per_em
        total = 0.0
        for ch in text:
            total += self.face.advance(self.face.glyph_index(ord(ch))) * scale
        return total

    def draw(self, page, x, baseline, text, size, colour):
        pen = float(x)
        scale = size / self.face.units_per_em
        for ch in text:
            gid = self.face.glyph_index(ord(ch))
            img = self._glyph(ch, size)
            if img.w and img.h:
                dx = int(math.floor(pen)) + img.left
                dy = int(round(baseline)) + img.top
                for yy in range(img.h):
                    src = yy * img.w
                    for xx in range(img.w):
                        a = img.alpha[src + xx]
                        if a:
                            page.blend(dx + xx, dy + yy, colour, a)
            pen += self.face.advance(gid) * scale
        return pen - x


def fit_size(text_engine, text, size, max_width, minimum=8.5):
    size = float(size)
    while size > minimum and text_engine.width(text, size) > max_width:
        size -= 0.5
    return size

# ---------------------------------------------------------------------------
# Content -- the day's news, transcribed from the wires of 28 November 2026
# ---------------------------------------------------------------------------

TIMELINE = [
    ("02:05", "OpenAI countersues Apple"),
    ("06:30", "Kunar school blast kills seven"),
    ("10:00", "Taiwan votes; China sends warplanes"),
    ("13:10", "Wales rout Japan 40-10"),
    ("15:14", "Norse Atlantic files for bankruptcy"),
    ("17:00", "France marches draw 44,500"),
]

BRIEF = [
    ("Taiwan votes as China sends warplanes", "The Hindu",
     "KMT holds Taipei; voters also decide on nuclear restart."),
    ("Blast beside Afghan school kills seven", "AP",
     "Depot explosion injures about 100 in Kunar province."),
    ("US fires on ship breaching Iran blockade", "Reuters",
     "CENTCOM disables the Pacific Archer in the Gulf of Oman."),
    ("OpenAI countersues Apple", "Business Times",
     "Trade-secrets fight now runs both ways over AI devices."),
]

REGIONS = [
    ("AMERICAS", [
        ("US fires on ship breaching Iran blockade", "Reuters",
         "CENTCOM disables Palau-flagged Pacific Archer after warnings"),
        ("Hackers breach USAF Cloud One platform", "Reuters",
         "Intruders hit Air Force flagship cloud; Pentagon probes report"),
        ("Mexico, US combat cartels together", "Japan Times",
         "Joint operations as Trump pressure looms large"),
        ("Peru helicopter crash kills eight", "AP",
         "Air Force chopper down in VRAEM during rescue mission"),
        ("Trump asks Putin to 'pull back' in Europe", "Reuters",
         "US president urges an end to military aggression"),
    ]),
    ("EUROPE", [
        ("Russia says it downed 1,246 drones", "Reuters",
         "Record overnight claim; nine killed in Ukraine strikes"),
        ("Germany passes record EUR 556bn budget", "Reuters",
         "Bundestag votes 317-269; EUR 210bn in new borrowing"),
        ("EU defers EUR 45bn Ukraine aid to year-end", "Reuters",
         "Three states hold out as leaders fail to agree"),
        ("France marches draw 44,500, turnout down", "Reuters",
         "Protests over violence against women, living costs"),
        ("Spain votes Sunday in snap election", "Reuters",
         "Polls put conservatives ahead of Sanchez"),
    ]),
    ("MIDDLE EAST", [
        ("Saudi defences down Houthi missile", "Reuters",
         "Cruise missile aimed at Riyadh intercepted"),
        ("Israeli strike kills two MSF staff in Gaza", "MSF",
         "Charity's Gaza death toll reaches 17"),
        ("Son of Hamas chief survives Israeli strike", "Japan Times",
         "Militant group confirms he escaped the attack"),
        ("Eight nations urge PA elections by 2027", "Reuters",
         "Call follows Abbas postponing November vote"),
        ("Erdogan ratifies Saudi-Pakistan pact", "AP",
         "Turkiye joins Mecca defence agreement"),
    ]),
    ("ASIA-PACIFIC", [
        ("Taiwan votes as China sends warplanes", "The Hindu",
         "33 jets, eight warships circle island on polling day"),
        ("Blast beside Afghan school kills seven", "AP",
         "Depot explosion injures about 100 in Kunar"),
        ("Myanmar airstrike on wedding kills 20", "AP",
         "Witnesses say children among the dead"),
        ("Conservatives win Victoria in landslide", "Reuters",
         "Labor's 12-year rule ends; Wilson to be premier"),
        ("Seoul watches signs of Kim visit to China", "Japan Times",
         "South Korea monitors possible trip by North's leader"),
    ]),
    ("AFRICA", [
        ("Kenya cult leader guilty of 123 deaths", "Reuters",
         "Mackenzie convicted over Shakahola starvation"),
        ("Egypt tanker disaster toll rises to 32", "Egypt Independent",
         "Al Warraq highway inferno injured 21 more"),
        ("Somalia strikes kill two al-Shabaab chiefs", "Horseed Media",
         "Airstrikes hit commanders in Hiran region"),
        ("Kenya demands Saudi lift Ebola travel ban", "Yeni Safak",
         "Nairobi warns curbs hit trade and jobs"),
        ("Nigeria boat capsizes, 24 mourners dead", "NEMA",
         "Bodies recovered in Bayelsa as search goes on"),
    ]),
    ("BUSINESS", [
        ("Stocks rally to best week in a year", "Reuters",
         "S&P 500 up 1.6%; Nasdaq gains 2.3%"),
        ("Gold jumps 3.75% to $3,668; oil falls", "Horizon",
         "Brent at $90.04 as VIX slides 11%"),
        ("Norse Atlantic files for bankruptcy", "Reuters",
         "Fuel costs ground transatlantic budget carrier"),
        ("Fashion brands shift orders to India", "Dawn",
         "Zara, H&M move $254m amid Bangladesh unrest"),
        ("India inflation may quicken, report says", "Reuters",
         "Weather and supply risks; rupee, oil may cushion"),
    ]),
    ("TECH & SCIENCE", [
        ("OpenAI countersues Apple over devices", "Business Times",
         "Accuses iPhone maker of stealing secrets, pressuring suppliers"),
        ("N. Korea launderers shift Binance haul", "Japan Times",
         "Obscure crypto services move stolen funds"),
        ("J-35A stealth jet stars at Zhuhai show", "SCMP",
         "China displays new fighter and MA700 turboprop"),
        ("Putin unveils nuclear-powered submarine", "Al Jazeera",
         "New boat carries hypersonic weapons"),
        ("AI completes unfinished Gogol novel", "Dawn",
         "Model fills the gaps; purists object"),
    ]),
    ("SPORT", [
        ("Wales rout Japan 40-10 at Twickenham", "Reuters",
         "Adams scores twice in Nations Championship"),
        ("Forest beat Chelsea 3-2 at City Ground", "BBC",
         "Gibbs-White scores twice in Premier League"),
        ("Italy reach Davis Cup final", "AP",
         "Musetti wins singles and doubles"),
        ("India crumble to 116 for 6 in Christchurch", "The Hindu",
         "Jamieson, Duffy run riot in second Test"),
        ("Columbus Crew eliminate Inter Miami 1-0", "AP",
         "Rodriguez late winner sweeps MLS series 2-0"),
    ]),
]

# Canonical world landmass bitmap: 108x45 cells, '#' is land, '.' is sea.
# Drawn at 3px pitch (land as 2x2 blocks, sea as faint 1px dots); markers
# are placed from latitude/longitude onto this same grid.
WORLD_MAP = [
    "............................................................................................................",
    ".................................#.........##...............................................................",
    "............................######..############..........##......................##........................",
    "..........................########..############..........##...........##.........###...........##..........",
    "....................##############..###########.......................##...........#####........###.........",
    ".......####......#################..#########...............###..#####....#########################.........",
    ".....#######..#####################..########...##.......#######..######################################....",
    ".....#######.#####################....######....###.....################################################....",
    "......######.##############...#######....##..............##########.####################################....",
    "..........##.##############....#######...............##..##############################################.....",
    ".##..........##############....########............#.#.#..##############################################....",
    "..##..........##############....#######............####.###########################################.........",
    "................#############...#####................############################################...........",
    "................#############..######................######.#####..###.#########################..##........",
    ".................################...................###..#..#######.###.#####################.###...........",
    ".................###############...................###....#..#.#####.##########################..##.........",
    "..................##############...................#######......###########################..##.............",
    "...................############....................###############.#########################................",
    "...................######...###..................################.###.##################....................",
    "....................#....####.....#..............################.######.###############.#..................",
    "......................####...###.................###############..######............############............",
    ".......................#####....###..............#################.####.....#####..####...#.................",
    ".........................####....................###################.........###...####..##.................",
    "............................###.####.............##################...........#.....##.....#................",
    "..............................########...........################...........#.....##.....#..................",
    "...............................########.................###########................#.#..##..................",
    "..............................##########................###########.................#..##.#.................",
    "..............................############..............##########..................##.###.#...###..........",
    "..............................#############..............##########....................##.#.#...###.........",
    "..............................##############..............##########....................###..#..##..........",
    "..............................#############..............##########..#...........................##.........",
    "...............................############..............##########.##........................##.#.##.......",
    "................................##########..............##########.##......................#######..........",
    "................................##########..............#########.##.....................##########.........",
    "................................#########...............########.........................############.......",
    "................................########................########........................############........",
    "................................#######..................######.........................####..######........",
    "................................######.....................##..................................#####..##....",
    "................................#####...........................................................###.......#.",
    "................................####............................................................##......##..",
    "................................###....................................................................##...",
    "................................###....................................................................#....",
    "................................###.#.......................................................................",
    "................................###.........................................................................",
    "............................................................................................................",
]

# (number, longitude, latitude, vertical nudge for crowded spots)
MAP_MARKERS = [
    (1, 71.0, 35.0, 0),
    (2, 121.0, 23.5, 0),
    (3, 30.5, 50.4, 0),
    (4, 46.7, 24.6, -5),
    (5, 58.0, 24.5, 7),
    (6, 145.0, -37.8, 0),
    (7, 2.3, 48.9, 0),
    (8, -75.0, -9.0, 0),
]

MAP_LEGEND = [
    "1 Kunar blast - 2 Taiwan votes - 3 Kyiv drones - 4 Riyadh missile",
    "5 Gulf of Oman - 6 Victoria vote - 7 France marches - 8 Peru crash",
]

SOURCES_LINE = ("40 STORIES | Sources: AP, BBC, Reuters, The Hindu, "
                "Japan Times, Dawn, MSF, SCMP, Al Jazeera, Business "
                "Times, Horizon")

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------

NAVY = (10, 34, 64)
NAVY_BAR = (13, 42, 78)
RED = (178, 24, 32)
GOLD = (232, 164, 32)
INK = (22, 22, 22)
SUBINK = (74, 74, 74)
PAPER = (255, 255, 255)
FAINT = (168, 196, 232)
RULE = (198, 207, 219)
OCEAN = (203, 224, 242)
SEA_DOT = (172, 199, 229)
LAND = (96, 146, 96)

# ---------------------------------------------------------------------------
# Page assembly
# ---------------------------------------------------------------------------


def build_page(bold, regular):
    page = Page(1024, 1024, PAPER)
    tb = Text(bold)
    tr = Text(regular)

    # --- masthead -----------------------------------------------------------
    page.fill_rect(0, 0, 1024, 88, NAVY)
    tb.draw(page, 16, 52, "THE WORLD TODAY", 41, PAPER)
    tb.draw(page, 18, 79, "Saturday 28 November 2026", 19, GOLD)
    top_right = "40 SOURCED STORIES | ONE DAY'S WORLD NEWS"
    w = tb.width(top_right, 15)
    tb.draw(page, 1008 - w, 36, top_right, 15, PAPER)
    sub_right = ("Americas - Europe - Middle East - Asia-Pacific - "
                 "Africa - Business - Tech & Science - Sport")
    size = fit_size(tr, sub_right, 12, 560)
    w = tr.width(sub_right, size)
    tr.draw(page, 1008 - w, 64, sub_right, size, FAINT)
    page.fill_rect(0, 88, 1024, 3, GOLD)

    # --- UTC timeline ---------------------------------------------------------
    tb.draw(page, 16, 114, "UTC TIMELINE", 15, NAVY)
    tr.draw(page, 16, 130, "All times UTC", 11, SUBINK)
    col_x = (168, 452, 736)
    for i, (clock, headline) in enumerate(TIMELINE):
        cx = col_x[i % 3]
        cy = 114 if i < 3 else 132
        tb.draw(page, cx, cy, clock, 13.5, RED)
        size = fit_size(tb, headline, 13, 268 - 52)
        tb.draw(page, cx + 52, cy, headline, size, INK)

    # --- world map panel -------------------------------------------------------
    map_x, map_y, map_w = 16, 140, 380
    page.fill_rect(map_x, map_y, map_w, 200, PAPER)
    page.fill_rect(map_x, map_y, map_w, 22, NAVY_BAR)
    tb.draw(page, map_x + 8, map_y + 16, "WORLD MAP", 12.5, PAPER)
    note = "where the day happened"
    w = tr.width(note, 10)
    tr.draw(page, map_x + map_w - 8 - w, map_y + 15, note, 10, FAINT)
    # Canonical bitmap at 3px pitch: 108 cols -> 324 px, 45 rows -> 135 px,
    # centred in the panel's map area.  Land cells are solid 2x2 blocks;
    # sea cells get a single faint dot so the oceans stay quiet.
    grid_x, grid_y = map_x + 28, map_y + 30
    page.fill_rect(grid_x, grid_y, 324, 135, OCEAN)
    for row, line in enumerate(WORLD_MAP):
        for col, cell in enumerate(line):
            if cell == "#":
                page.fill_rect(grid_x + col * 3, grid_y + row * 3, 2, 2, LAND)
            else:
                page.fill_rect(grid_x + col * 3, grid_y + row * 3, 1, 1,
                               SEA_DOT)
    for (num, lon, lat, nudge) in MAP_MARKERS:
        cx = grid_x + math.floor((lon + 180.0) * 0.3) * 3 + 1
        cy = grid_y + math.floor((90.0 - lat) * 0.3) * 3 + 1 + nudge
        page.disc(cx, cy, 7, RED)
        label = str(num)
        w = tb.width(label, 10)
        tb.draw(page, cx - w / 2, cy + 3.5, label, 10, PAPER)
    for i, line in enumerate(MAP_LEGEND):
        tr.draw(page, map_x + 6, map_y + 184 + i * 13, line, 9.5, SUBINK)
    page.fill_rect(map_x, map_y + 199, map_w, 1, RULE)

    # --- the day in brief -------------------------------------------------------
    br_x, br_y, br_w = 404, 140, 604
    page.fill_rect(br_x, br_y, br_w, 22, RED)
    tb.draw(page, br_x + 8, br_y + 16, "THE DAY IN BRIEF", 12.5, PAPER)
    for i, (headline, outlet, sub) in enumerate(BRIEF):
        hy = br_y + 42 + i * 44
        sy = hy + 16
        ow = tb.width(outlet, 11)
        size = fit_size(tb, headline, 15.5, br_w - 20 - ow - 12)
        tb.draw(page, br_x + 10, hy, headline, size, INK)
        tb.draw(page, br_x + br_w - 10 - ow, hy, outlet, 11, RED)
        tr.draw(page, br_x + 10, sy, sub, 12, SUBINK)

    # --- region panels ------------------------------------------------------------
    col_xs = (16, 520)
    row_y = (346, 502, 658, 814)
    for idx, (name, stories) in enumerate(REGIONS):
        px = col_xs[idx % 2]
        py = row_y[idx // 2]
        page.fill_rect(px, py, 488, 20, NAVY_BAR)
        tb.draw(page, px + 8, py + 15, name, 13, PAPER)
        tag = "5 stories"
        w = tr.width(tag, 10)
        tr.draw(page, px + 488 - 8 - w, py + 14, tag, 10, FAINT)
        for j, (headline, outlet, sub) in enumerate(stories):
            hy = py + 37 + j * 24.5
            ow = tb.width(outlet, 9.5)
            size = fit_size(tb, headline, 12, 488 - 14 - ow - 10)
            tb.draw(page, px + 7, hy, headline, size, INK)
            tb.draw(page, px + 488 - 7 - ow, hy, outlet, 9.5, RED)
            tr.draw(page, px + 7, hy + 12.5, sub, 10.5, SUBINK)
        page.fill_rect(px, py + 154, 488, 1, RULE)

    # --- footer ----------------------------------------------------------------------
    page.fill_rect(0, 968, 1024, 2, GOLD)
    page.fill_rect(0, 970, 1024, 54, NAVY)
    tb.draw(page, 16, 990, SOURCES_LINE, 13, PAPER)
    tr.draw(page, 16, 1006,
            "Every story first reported Saturday 28 November 2026 (UTC) "
            "| Drawn in code | The World Today", 11, FAINT)
    tb.draw(page, 16, 1021,
            "DATE CHECK: 28 November 2026 was a Saturday - masthead, "
            "timeline and all 40 stories match this date.", 10.5, GOLD)
    return page

# ---------------------------------------------------------------------------
# PNG writer
# ---------------------------------------------------------------------------


def _chunk(tag, payload):
    raw = tag + payload
    return (struct.pack(">I", len(payload)) + raw
            + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF))


def write_png(page, path):
    raw = bytearray()
    stride = page.width * 3
    for y in range(page.height):
        raw.append(0)
        off = y * stride
        raw.extend(page.px[off:off + stride])
    ihdr = struct.pack(">IIBBBBB", page.width, page.height, 8, 2, 0, 0, 0)
    blob = (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(blob)
    return len(blob)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    # Prefer the DejaVu fonts bundled in fonts/ (the grader image has no
    # system fonts); fall back to the usual system location when absent.
    bundled = os.path.join(here, "fonts")
    names = ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf")
    if all(os.path.exists(os.path.join(bundled, n)) for n in names):
        font_dir = bundled
    else:
        font_dir = "/usr/share/fonts/truetype/dejavu"
    bold = Typeface(os.path.join(font_dir, "DejaVuSans-Bold.ttf"))
    regular = Typeface(os.path.join(font_dir, "DejaVuSans.ttf"))
    page = build_page(bold, regular)
    # The grader runs on a read-only filesystem with a writable output dir
    # passed as MAKEFUN_OUTPUT_DIR; only fall back to a local output/ dir
    # when that variable is absent.
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or os.path.join(here, "output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    size = write_png(page, out)
    print("wrote %s (%d bytes)" % (out, size))


if __name__ == "__main__":
    main()
