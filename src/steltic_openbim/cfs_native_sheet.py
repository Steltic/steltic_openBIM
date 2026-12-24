"""Sheet canvas and shared drawing helpers of the native CFS drawing set (see ``cfs_native_pdf``).

Text and number formats, the A1 sheet with its title block, views, dimensions and tables, and the register of what was
printed.  Nothing here knows a building type.
"""
from collections import defaultdict
import math
from pathlib import Path

from .bim_assemblies import cross
from .pilots.geometry import strips

W, H = 2383.94, 1683.78                      # A1 landscape, points
INK = '#1d2b33'; GREY = '#6c7a80'; LIGHT = '#c9d1d3'; ACCENT = '#a2461f'; BLUE = '#2f6480'; FILL = '#f3e3d9'
MARGIN = 36.0; TITLE_H = 104.0
SCALES = (1, 2, 4, 5, 10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500)


MISSING = 'not given in the package'
PLAIN = {'–': '-', '—': '-', '′': "'", '″': '"', '×': 'x', 'φ': 'phi', 'Ω': 'Omega', '≤': '<=', '≥': '>=', '°': ' deg'}


class DrawingError(ValueError):
    """The drawing set would leave something out or contradict the package; the message names it."""


class Register(object):
    """What the sheets show, next to the cells and dimensions that ``Sheets`` keeps: the members and openings drawn on each
    sheet, printed values with the place in the package they must equal, the connection designs, and what the package lacks."""

    def __init__(self):
        self.sheets, self.values, self.missing, self.designs = [], [], [], []
        self.drawn = defaultdict(set)

    def value(self, sheet, text, source):
        """One printed value and its source, for the read-back."""
        self.values.append(dict(sheet=sheet, text=ascii_text(text), source=source))

    def show(self, sheet, ids):
        self.drawn[sheet].update(ids)

    def lack(self, what):
        """Notes what the package does not give; returns the words that are printed instead."""
        if what not in self.missing:
            self.missing.append(what)
        return MISSING


def ascii_text(v):
    """Text in the character set of the sheet font; the plus-minus and section signs are part of it."""
    for a, b in PLAIN.items():
        v = str(v).replace(a, b)
    return ''.join(c if ord(c) < 128 or c in '±§' else '?' for c in v)


def feet(inches):
    """Feet-inches to the nearest 1/16 in., e.g. 10'-8", 0'-3 1/2"."""
    n = round(abs(float(inches)) * 16)
    ft, rem = divmod(n, 192)
    whole, frac = divmod(rem, 16)
    txt = str(whole)
    if frac:
        g = math.gcd(frac, 16)
        txt += ' %d/%d' % (frac // g, 16 // g)
    return ('-' if inches < -1e-9 else '') + "%d'-%s\"" % (ft, txt)


def num(v, nd=2):
    if v is None or isinstance(v, bool):
        return '-'
    if isinstance(v, (int, float)):
        return ('%.' + str(nd) + 'f') % float(v)          # fixed decimals, exactly as the report prints the value
    return str(v)


def inches(v):
    """A declared length in inches, never rounded to a whole number: 6, 19.2, 5.5."""
    return '-' if v is None or isinstance(v, bool) else ('%.4f' % float(v)).rstrip('0').rstrip('.')


def many(n, word):
    return '%d %s%s' % (n, word, '' if n == 1 else 's')


def readable(v):
    """A nested field of a record as text, same words in the same order: 'bolts: ...; gusset: ...'."""
    if isinstance(v, dict):
        return '; '.join('%s: %s' % (str(k).replace('_', ' '), readable(q)) for k, q in v.items())
    return ', '.join(str(readable(q)) for q in v) if isinstance(v, (list, tuple)) else v


def with_thickness(specification, thickness_in):
    """'DOC PS 2 rated OSB sheathing, 7/16 in.': the thickness once, also when the specification names it itself."""
    size = frac_in(thickness_in)
    return specification if size in specification else '%s, %s' % (specification, size)


def level_names(package):
    return {l['level']: str(l['name']) for l in package['reference_system']['levels']}


def record_index(package):
    return {r['id']: r for r in package.get('design_records', [])}


def line_frame(line):
    a, b, pos = line['start_ft'] * 12.0, line['end_ft'] * 12.0, line['pos_ft'] * 12.0
    if line['direction'] == 'X':
        return [a, pos, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], b - a
    return [pos, a, 0.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], b - a


def station(P0, u, p):
    return (p[0] - P0[0]) * u[0] + (p[1] - P0[1]) * u[1]


def record_data(records, rid):
    return (records.get(rid) or {}).get('data') or {}


def specification(pd, mid):
    return (pd.get('materials', {}).get(mid) or {}).get('specification') or mid


def frac_in(t):
    table = {0.4375: '7/16 in.', 0.46875: '15/32 in.', 0.375: '3/8 in.', 0.5: '1/2 in.', 0.625: '5/8 in.', 0.75: '3/4 in.', 0.59375: '19/32 in.', 0.71875: '23/32 in.'}
    return table.get(round(float(t), 5), '%.4g in.' % t)


def frac_dia(d):
    whole = int(d); f = round(d - whole, 4)
    names = {0.0: '', 0.125: '1/8', 0.25: '1/4', 0.375: '3/8', 0.5: '1/2', 0.625: '5/8', 0.75: '3/4', 0.875: '7/8'}
    s = names.get(f, '%g' % f)
    return ('%d-%s' % (whole, s)) if whole and s else (str(whole) if whole else s)


def profile_extents(profile, profiles):
    """(width along local_y, depth along axis x local_y) of a declared profile, from its declared dimensions."""
    fam, d = profile['family'], profile.get('dimensions') or {}
    if fam == 'built_up':
        lo, hi, depth = [], [], 0.0
        for c in profile['components']:
            q = profiles[c['profile_id']]['dimensions']
            flip = abs(float(c['rotation_deg']) % 360.0 - 180.0) < 1e-6
            u = float(c['offset'][0])
            a, b = (-q['t'] / 2.0, q['b'] - q['t'] / 2.0)
            if flip:
                a, b = -b, -a
            lo.append(u + a); hi.append(u + b); depth = max(depth, q['d'])
        return max(hi) - min(lo), depth
    if fam == 'channel':
        return d['b'], d['d']
    if fam == 'rhs':
        return d['b'], d['h']
    if fam == 'z':                                       # lips may slope beyond the flanges: the width of the shape as it is modelled
        x = [p[0] for strip in strips(profile, profiles) for p in strip]
        return max(x) - min(x), d['d']
    if fam == 'flat':
        return d['width'], d['thickness']
    if fam == 'box_envelope':
        return d['width'], d['depth']
    return d.get('d', 1.0), d.get('d', 1.0)


def ranges(values):
    """[1, 2, 3, 7, 8] -> '1 to 3, 7, 8'."""
    values = sorted(values); out = []; i = 0
    while i < len(values):
        j = i
        while j + 1 < len(values) and values[j + 1] == values[j] + 1:
            j += 1
        out.append(str(values[i]) if j == i else ('%d, %d' % (values[i], values[j]) if j == i + 1 else '%d to %d' % (values[i], values[j])))
        i = j + 1
    return ', '.join(out)


EXISTING = 'existing (not in scope)'


def dc_cell(d):
    """D/C as the report prints it; a record of existing work outside the design scope has no ratio."""
    if d.get('DC') == 0 and str(d.get('limit_state') or '').startswith('n/a'):
        return EXISTING
    return num(d.get('DC'), 2)


class Sheets(object):
    def __init__(self, package, state, dest):
        from reportlab.pdfgen.canvas import Canvas
        self.c = Canvas(str(Path(dest) / 'drawings.pdf'), pagesize=(W, H), pageCompression=1, invariant=1)
        self.c.setTitle(ascii_text(package['building_id']) + ' - cold-formed steel structural drawings')
        self.c.setAuthor('Steltic openBIM')
        self.p, self.s = package, state
        self.page = 0
        self.rows, self.dimensions, self.cells = [], [], []
        self.total = None
        self._free()

    def _free(self):
        """Forgets what is on the sheet: text boxes, lines that labels avoid, views and the lowest text at each x."""
        self.boxes, self.segments, self.views, self.low = [], [], [], {}

    def text(self, x, y, t, size=10, color=INK, font='Helvetica', anchor='start'):
        t = ascii_text(t)
        if x or y:                                       # the text of a turned dimension has local coordinates
            w = text_width(t, font, size); x0 = x - {'middle': w / 2.0, 'end': w}.get(anchor, 0.0)
            self.boxes.append((x0, y - 2, x0 + w, y + 0.75 * size)); k = round(x); self.low[k] = min(y, self.low.get(k, y))
        self.c.setFillColor(color); self.c.setFont(font, size)
        if anchor == 'middle':
            self.c.drawCentredString(x, y, t)
        elif anchor == 'end':
            self.c.drawRightString(x, y, t)
        else:
            self.c.drawString(x, y, t)

    def line(self, a, b, color=INK, width=0.6, dash=None):
        self.c.setStrokeColor(color); self.c.setLineWidth(width); self.c.setDash(dash or [])
        self.c.line(a[0], a[1], b[0], b[1])
        self.c.setDash([])

    def poly(self, pts, color=INK, width=0.6, fill=None, dash=None):
        self.c.setStrokeColor(color); self.c.setLineWidth(width); self.c.setDash(dash or [])
        p = self.c.beginPath(); p.moveTo(*pts[0])
        for q in pts[1:]:
            p.lineTo(*q)
        p.close()
        if fill:
            self.c.setFillColor(fill)
        self.c.drawPath(p, stroke=1, fill=1 if fill else 0)
        self.c.setDash([])

    def lines(self, t, width, size=10, font='Helvetica'):
        from reportlab.pdfbase.pdfmetrics import stringWidth
        out, cur = [], ''
        for word in ascii_text(t).split():
            while stringWidth(word, font, size) > width and len(word) > 1:      # break an over-long token
                cut = len(word)
                while cut > 1 and stringWidth(word[:cut], font, size) > width:
                    cut -= 1
                if cur:
                    out.append(cur); cur = ''
                out.append(word[:cut]); word = word[cut:]
            trial = (cur + ' ' + word).strip()
            if cur and stringWidth(trial, font, size) > width:
                out.append(cur); cur = word
            else:
                cur = trial
        if cur:
            out.append(cur)
        return out or ['']

    def wrap(self, x, y, t, width, size=10, leading=None, color=INK, font='Helvetica'):
        leading = leading or size * 1.35
        for ln in self.lines(t, width, size, font):
            self.text(x, y, ln, size, color, font); y -= leading
        return y

    def close(self):
        """Print the scale of the sheet being finished (known only after its views are laid out)."""
        if self.page:
            self.text(W - 605, MARGIN + 12, 'Scale ' + self.rows[-1]['scale'] + (' at A1' if self.rows[-1]['scale'] != 'NTS' else ''), 10, GREY)

    def start(self, number, title, scale='NTS'):
        if self.page:
            self.close(); self.c.showPage()
        self._free()
        self.page += 1; self.number = number
        self.rows.append(dict(number=number, title=title, page=self.page, scale=scale))
        c = self.c
        c.setStrokeColor(INK); c.setLineWidth(1.4); c.rect(MARGIN, MARGIN, W - 2 * MARGIN, H - 2 * MARGIN)
        c.setLineWidth(0.9); c.line(MARGIN, MARGIN + TITLE_H, W - MARGIN, MARGIN + TITLE_H)
        for x in (W - 1160, W - 620, W - 250):
            c.line(x, MARGIN, x, MARGIN + TITLE_H)
        self.text(MARGIN + 18, MARGIN + 68, 'STELTIC / OPENBIM', 15, font='Helvetica-Bold')
        self.text(MARGIN + 18, MARGIN + 44, 'Cold-formed steel structural design drawings', 12)
        self.text(MARGIN + 18, MARGIN + 20, 'DESIGN COORDINATION ISSUE - NOT FOR CONSTRUCTION. To be checked and sealed by a licensed engineer.', 11, ACCENT, 'Helvetica-Bold')
        self.text(W - 1145, MARGIN + 74, 'PROJECT', 9, GREY)
        self.text(W - 1145, MARGIN + 46, self.p['building_id'], 20, font='Helvetica-Bold')
        self.text(W - 1145, MARGIN + 20, 'Revision %s | source %s' % (self.s['revision'], self.s['source_model_sha256'][:16]), 10, GREY)
        self.text(W - 605, MARGIN + 74, 'SHEET TITLE', 9, GREY)
        y = MARGIN + 50
        for ln in self.title_lines(title)[:2]:
            self.text(W - 605, y, ln, 14, font='Helvetica-Bold'); y -= 19
        self.text(W - 235, MARGIN + 74, 'SHEET', 9, GREY)
        self.text(W - 235, MARGIN + 36, number, 32, font='Helvetica-Bold')
        self.text(W - 235, MARGIN + 12, 'Page %d' % self.page, 10, GREY)

    # ---- views ----
    def view(self, box, bounds, title=None):
        """box = (x, y, w, h) on paper; bounds = ((a0, a1), (b0, b1)) in model inches. Returns (transform, scale denominator)."""
        x, y, w, h = box
        da, db = max(1.0, bounds[0][1] - bounds[0][0]), max(1.0, bounds[1][1] - bounds[1][0])
        need = max(da * 72.0 / w, db * 72.0 / h)
        den = next((s for s in SCALES if s >= need), math.ceil(need / 100.0) * 100)
        k = 72.0 / den
        ox = x + (w - da * k) / 2.0; oy = y + (h - db * k) / 2.0

        def tr(a, b):
            return (ox + (a - bounds[0][0]) * k, oy + (b - bounds[1][0]) * k)
        if title:
            self.text(x, y + h + 14, title + '   (1:%d)' % den, 12, font='Helvetica-Bold')
        self.views.append((title, tr, box))
        return tr, den

    def dim(self, a, b, value_in, offset=(0, -18), label=None, kind='dimension', size=9, beside=0.0, text_at=None):
        """Dimension between paper points a and b (already transformed); value_in is the model distance. ``beside`` moves the text along it;
        ``text_at`` = (x, y) puts it there, horizontal and with a leader."""
        ox, oy = offset
        p, q = (a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy)
        self.line(a, p, GREY, 0.3); self.line(b, q, GREY, 0.3)
        self.line(p, q, GREY, 0.5)
        for e in (p, q):
            self.line((e[0] - 3, e[1] - 3), (e[0] + 3, e[1] + 3), INK, 0.8)
        label = label or feet(value_in)
        mx, my = (p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0
        if text_at:
            self.line((mx, my), (text_at[0] - 2, text_at[1] + size * 0.35), GREY, 0.3); self.text(text_at[0], text_at[1], label, size)
        elif abs(p[0] - q[0]) >= abs(p[1] - q[1]):
            self.text(mx + beside, my + 3, label, size, anchor='middle')
        else:
            w, high = text_width(ascii_text(label), 'Helvetica', size), abs(p[1] - q[1])
            if w > high - 4:                             # a text longer than its dimension stands above it
                my += (high + w) / 2.0 + 6
            self.c.saveState(); self.c.translate(mx - 3, my + beside); self.c.rotate(90); self.text(0, 0, label, size, anchor='middle'); self.c.restoreState()
        self.dimensions.append(dict(sheet=self.number, kind=kind, value_in=round(float(value_in), 4), label=label))

    def bubble(self, x, y, label, r=15):
        self.c.setStrokeColor(INK); self.c.setLineWidth(0.8); self.c.setFillColor('#ffffff'); self.c.circle(x, y, r, stroke=1, fill=1)
        self.text(x, y - 4, label, 10 if len(label) < 4 else 8, font='Helvetica-Bold', anchor='middle')

    def title_lines(self, title):
        """A title as the title block breaks it; two lines fit."""
        return self.lines(title, 340, 14, 'Helvetica-Bold')

    def table_rows(self, sched):
        """(column widths, [(row, wrapped cells, height, True when it opens a sheet)]) of a schedule."""
        scale = (W - 2 * MARGIN - 60) / float(sum(sched['widths'])); widths = [w * scale for w in sched['widths']]; out = []; y = None
        for row in sched['rows'] or [dict(record=None, cells=['-'] * len(widths))]:
            cells = [self.lines(readable(c), w - 14, 11) for c, w in zip(row['cells'], widths)]; hgt = max(len(c) for c in cells) * 14.5 + 10; first = y is None or y - hgt < MARGIN + TITLE_H + 20
            y = (H - MARGIN - 80 if first else y) - hgt; out.append((row, cells, hgt, first))
        return widths, out

    def table_sheets(self, number, sched):
        """[(number, title)] of the sheets a schedule takes; continuation sheets take a letter."""
        n = sum(first for _r, _c, _h, first in self.table_rows(sched)[1])
        if n > 26:
            raise DrawingError('Schedule "%s" would need %d sheets' % (sched['title'], n))
        return [(number, sched['title'])] + [(number + chr(96 + i), '%s (continued, %d)' % (sched['title'], i)) for i in range(2, n + 1)]

    def table(self, number, sched, key):
        """Draws a schedule on as many sheets as it takes; every printed cell is registered for the read-back."""
        widths, rows = self.table_rows(sched); sheets = iter(self.table_sheets(number, sched)); y = 0
        for row, cells, hgt, first in rows:
            if first:
                self.start(*next(sheets)); y = H - MARGIN - 50; x = MARGIN + 30
                for hd, w in zip(sched['headers'], widths):
                    self.text(x, y, hd, 11.5, font='Helvetica-Bold'); x += w
                y -= 12; self.line((MARGIN + 26, y), (W - MARGIN - 26, y), INK, 0.9); y -= 18
            x = MARGIN + 30
            for c, w in zip(cells, widths):
                for i, ln in enumerate(c):
                    self.text(x, y - i * 14.5, ln, 11)
                x += w
            self.cells.append(dict(sheet=self.number, schedule=key, record=row.get('record'), cells=[ascii_text(readable(c)) for c in row['cells']]))
            y -= hgt; self.line((MARGIN + 26, y + 15), (W - MARGIN - 26, y + 15), LIGHT, 0.4)

    # ---- labels that look for a free place ----
    def keep_off(self, a, b):
        """Marks a line, cut at the view last opened, as one that labels and dimensions avoid."""
        x, y, w, h = self.views[-1][2]; part = cut((a, b), (x, y, x + w, y + h))
        if part:
            self.segments.append(tuple((a[0] + s * (b[0] - a[0]), a[1] + s * (b[1] - a[1])) for s in part))

    def crowd(self, box):
        """How much a text box would cover: a marked line counts one, a text more than any number of lines."""
        x0, y0, x1, y1 = box
        return 1000 * sum(p < x1 and r > x0 and q < y1 and s > y0 for p, q, r, s in self.boxes) + sum(cut(s, box) is not None for s in self.segments)

    def label(self, spots, t, size=9, color=INK, upright=False, back=False):
        """A label at the first of the given places that meets no other text or marked line, else at the least crowded one."""
        w = text_width(ascii_text(t), 'Helvetica-Bold', size) / 2.0 + 2

        def box(c):
            return (c[0] - 0.75 * size, c[1] - w, c[0] + 2, c[1] + w) if upright else (c[0] - w, c[1] - 2, c[0] + w, c[1] + 0.75 * size)
        c = min(spots, key=lambda q: self.crowd(box(q))); b = box(c); met = self.crowd(b)
        if back:
            self.c.setFillColor('#ffffff'); self.c.rect(b[0], b[1] - 1, b[2] - b[0], b[3] - b[1] + 3, stroke=0, fill=1)
        if upright:
            self.c.saveState(); self.c.translate(*c); self.c.rotate(90); self.text(0, 0, t, size, color, 'Helvetica-Bold', 'middle'); self.c.restoreState()
            self.boxes.append(b)
        else:
            self.text(c[0], c[1], t, size, color, 'Helvetica-Bold', 'middle')
        return met

    def tag(self, x, y, t, size=9, color=INK):
        """A label beside a member, without a white field: that would hide the line work."""
        self.text(x, y, t, size, color, 'Helvetica-Bold', 'middle')


def text_width(t, font, size):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    return stringWidth(t, font, size)


def cut(segment, box):
    """The part (from, to) of a line that lies in a box, as fractions of its length; None when it misses the box."""
    (ax, ay), (bx, by) = segment; t0, t1 = 0.0, 1.0
    for p, d, lo, hi in ((ax, bx - ax, box[0], box[2]), (ay, by - ay, box[1], box[3])):
        if abs(d) < 1e-9:
            if not lo <= p <= hi:
                return None
        else:
            u, v = sorted(((lo - p) / d, (hi - p) / d)); t0, t1 = max(t0, u), min(t1, v)
    return (t0, t1) if t0 < t1 else None


# ------------------------------------------------------------------------------------------
# members and lists
# ------------------------------------------------------------------------------------------

def role(m):
    return m.get('role') or m['kind']


def marks(model):
    return {(m['role'], m['section'], m['material']): m['mark'] for m in model['marks']}


def mark_of(mk, m):
    return mk[(role(m), m['profile_id'], m['material_id'])]


def member_corners(m, profiles):
    """Corner points of a member as the IFC exporter extrudes it."""
    a, b = m['axis']; L = math.dist(a, b); x = [(q - p) / L for p, q in zip(a, b)]; y = m['local_y']; z = cross(x, y)
    return [[e[k] + u * y[k] + v * z[k] for k in range(3)] for e in (a, b) for s in strips(profiles[m['profile_id']], profiles) for u, v in s]


def hull(points):
    """Convex outline of projected points, anticlockwise."""
    P = sorted({(round(p[0], 4), round(p[1], 4)) for p in points})
    if len(P) < 3:
        return P

    def half(Q):
        out = []
        for p in Q:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(P) + half(P[::-1])


def draw_member(sh, tr, m, profiles, proj, color=INK, width=0.7, fill=None):
    """True outline of one member in a view; proj turns a model point into the two view coordinates."""
    q = hull([proj(c) for c in member_corners(m, profiles)])
    if len(q) > 2:
        sh.poly([tr(*p) for p in q], color, width, fill)
    else:
        sh.line(tr(*q[0]), tr(*q[-1]), color, width)
    return q


def clip(m, k, lo, hi):
    """The part of a member between two planes across model axis k; None when it lies outside."""
    a, b = m['axis']; d = b[k] - a[k]
    if abs(d) < 1e-6:
        return m if lo <= a[k] <= hi else None
    t0, t1 = sorted(((lo - a[k]) / d, (hi - a[k]) / d)); t0, t1 = max(0.0, t0), min(1.0, t1)
    if t1 - t0 < 1e-9:
        return None
    return dict(m, axis=[[p + t * (q - p) for p, q in zip(a, b)] for t in (t0, t1)])


def spread(at, gap):
    """The positions nearest to the ascending ``at`` that are at least ``gap`` apart."""
    groups = []
    for i, v in enumerate(at):
        groups.append((v - i * gap, 1))
        while len(groups) > 1 and groups[-2][0] > groups[-1][0]:
            (b, m), (a, n) = groups.pop(), groups.pop(); groups.append(((a * n + b * m) / (n + m), n + m))
    return [v + i * gap for i, v in enumerate(v for v, n in groups for _ in range(n))]


def level_lines(sh, tr, model, lo, hi, left=150, right=40):
    """Level datum lines with name and elevation; the name stands below the line where the next level is too close above it.
    Where names would still meet, all stand left of their lines, apart from each other and each with a leader to its line."""
    levels = model['levels']; at = [tr(lo, l['elevation_in'])[1] for l in levels]; x, end = tr(lo, 0.0)[0] - left, tr(hi, 0.0)[0] + right
    names = ['%s  %s' % (l['name'], feet(l['elevation_in'])) for l in levels]; base = [y + (-11 if i + 1 < len(at) and at[i + 1] - y < 15 else 5) for i, y in enumerate(at)]; start = x
    if any(b - a < 12 for a, b in zip(base, base[1:])):
        base = spread([y - 3.5 for y in at], 13.5); start = x + max(text_width(ascii_text(t), 'Helvetica-Bold', 10.5) for t in names) + 20
    for name, y, t in zip(names, at, base):
        if start > x:
            sh.line((start - 16, t + 3.5), (start, y), GREY, 0.4)
        sh.line((start, y), (end, y), GREY, 0.4, [10, 4]); sh.text(x, t, name, 10.5, font='Helvetica-Bold')


def level_chain(sh, tr, x, levels, offset=96):
    """Heights from level to level, right of a view. A height too short for its text has it right of the chain: the one at the top above the
    line of the top level, the others below that line and below each other."""
    top = tr(x, levels[-1]['elevation_in'])[1]; free = top + 15.0
    for a, b in reversed(list(zip(levels, levels[1:]))):
        p, q = tr(x, a['elevation_in']), tr(x, b['elevation_in']); value = b['elevation_in'] - a['elevation_in']; text_at = None
        if text_width(ascii_text(feet(value)), 'Helvetica', 9) > q[1] - p[1] - 4:
            free = top + 4 if q[1] == top else min((p[1] + q[1]) / 2.0 - 3, top - 10, free - 11); text_at = (p[0] + offset + 6, free)
        sh.dim(p, q, value, offset=(offset, 0), kind='level_height', text_at=text_at)


def chain(sh, tr, at, values, z, offset, kind, reg, axis, size=8.5):
    """Chain of dimensions between sorted model positions along one axis; each is registered with its two positions."""
    v = sorted({round(float(q), 4) for q in values}); out = []
    for a, b in zip(v, v[1:]):
        if b - a > 0.5:
            p, q = tr(*at(a, z)), tr(*at(b, z))
            sh.dim(p, q, b - a, offset=offset, kind=kind, size=size if math.dist(p, q) > 30 else 6.0)
            reg.value(sh.number, feet(b - a), dict(type='distance', axis=axis, a=a, b=b)); out.append(b - a)
    return out


def note_columns(sh, y, rows, width, size, leading, gap=24, least=210):
    """Splits rows over as few equal columns inside the given width as the height above the title block allows; None when they do not fit."""
    room = y - 20 - (MARGIN + TITLE_H + 8)
    for n in range(1, 5):
        w = (width - gap * (n - 1)) / n
        if n > 1 and w < least:
            return None
        cols, left = [[]], room
        for t in rows:
            k = len(sh.lines(t, w, size)); h = k * leading + 1
            if cols[-1] and left < (k - 1) * leading:
                cols.append([]); left = room
            if left < (k - 1) * leading:
                break
            cols[-1].append(t); left -= h
        else:
            if len(cols) <= n:
                return w, cols
    return None


def rows_note(sh, x, y, title, rows, width=1000, size=11, leading=15):
    """Heading and text lines, in columns inside their own width when the list is long. Returns the y below the last line."""
    plan = note_columns(sh, y, rows, width, size, leading)
    if plan is None:
        raise DrawingError('Sheet %s has no room for its list "%s" (%d lines)' % (sh.number, title, len(rows)))
    sh.text(x, y, title, 13, font='Helvetica-Bold'); w, cols = plan; low = y
    for c in cols:
        v = y - 20
        for t in c:
            v = sh.wrap(x, v, t, w, size, leading) - 1
        x += w + 24; low = min(low, v)
    return low
