"""General sheets of the native CFS drawing set (see ``cfs_native_pdf``): design basis, general notes and drawing list, and
the scope sheet with the statements of the package on what the design covers and who does the rest."""
from collections import Counter
import re

from .cfs_native_schedules import records_of
from .cfs_native_sheet import ACCENT, BLUE, GREY, H, MARGIN, MISSING, TITLE_H, W, DrawingError, ascii_text, many, num, role

SYSTEM_NAMES = {'sbmf': 'cold-formed steel special bolted moment frames (AISI S400 E4)'}
SCOPE_SHEET = 'G-002'
SOURCE = 'These drawings are produced directly from the physical model and calculation records of the completed design; every schedule value is the value printed in the design report for the same record.'
ISSUE = 'Design coordination issue: not for construction or fabrication. All design output must be independently checked and sealed by a licensed professional engineer.'
WORKLINES = 'Member lengths are design worklines, not shop cut lengths.'
NOTES = {'portal': ('Dimensions are to frame lines, column lines and member worklines (section centroids).',
                    'Cold-formed steel members are designated per SFIA (e.g. 1200S250-118: 12 in. web, 2-1/2 in. flange, 118 mil; Z for zee purlins and girts). A built-up frame member "n x section" is n channels in back-to-back pairs placed side by side.',
                    'The frames of one frame type (PF mark) have the same members and the same joints within the frame. The frame elevation gives the frame lines it applies to, and the frames at which connections to purlins, girts, straps and other members differ.',
                    'Bracing straps are tension-only X-bracing in the bays marked on the plans and side-wall elevations. Roof and wall cladding is not relied on as a diaphragm unless the design basis states otherwise.'),
         'wall': ('Dimensions are to wall-line worklines (wall studs are centred on the line) and floor datums.',
                  'Cold-formed steel members are designated per SFIA (e.g. 600S162-54: 6 in. web, 1-5/8 in. flange, 54 mil). Material grades are given in the materials schedule.',
                  'Shear wall types (SW marks) give the sheathing, the number of sheathed faces, and the screw schedule; the wall elevations show where each type applies.',
                  'Tie-down rods are continuous from the foundation to the top storey shown, with a coupler, bearing plate and take-up device at each floor.')}
MARKS_NOTE = 'A member mark, such as those beside the members on plans and details, stands for one kind, section and material of member and is explained in the member schedule. The names in the design schedules are those of the design report and calculation. No member mark equals one of them or the name of a grid line.'
AREAS = (('primary_members', 'Primary members'), ('secondary_members', 'Secondary members'), ('connections', 'Connections'), ('openings', 'Openings'))


# ---- statements of the package ----

def by_others(package, reg):
    """[(name, statement, kind)] of every interface and connection family that the package gives to others."""
    out = []
    for i, f in enumerate(package['physical'].get('interfaces', [])):
        if f.get('scope') != 'designed':
            what = f.get('representation') or reg.lack('physical.interfaces[%d].representation' % i); who = f.get('responsible_party') or reg.lack('physical.interfaces[%d].responsible_party' % i)
            out.append((f['id'], '%s. By: %s.' % (what.rstrip('.'), who), 'interface'))
    for f, n in sorted(Counter(c.get('family') or 'connection' for c in package['physical']['connections'] if c.get('scope') == 'delegated').items()):
        out.append((f, '%s of "%s": no hardware is modelled; demands are in the schedules.' % (many(n, 'delegated occurrence'), f), 'connection'))
    return out


def delegated(package, reg):
    """[(item, party)] of the delegated design records."""
    return [(r['data'].get('item') or reg.lack('%s: item' % r['id']), r['data'].get('by') or reg.lack('%s: by' % r['id'])) for r in records_of(package, 'delegated_design') if not r.get('waived')]


def others_note(package, reg):
    rows = [t for _i, t, k in by_others(package, reg) if k == 'interface']; given = delegated(package, reg); n = sum(c.get('scope') == 'delegated' for c in package['physical']['connections'])
    t = 'Work by others, as recorded in the design package: ' + (' '.join(rows) if rows else reg.lack('physical.interfaces: no work by others is named') + '.')
    if given:
        t += ' Listed in the delegated design schedule: %s.' % '; '.join('%s (%s)' % q for q in given)
    return t + (' %d connections are marked as delegated.' % n if n else '') + ' What this design covers is stated on sheet %s.' % SCOPE_SHEET


def cut_lengths(package):
    """[(area, sentence)] where the package states that members are modelled to their cut length and records how far their ends stop short of the joint."""
    if not any('joint_offset' in e for j in package['physical']['joints'] for e in j.get('member_ends', [])):
        return []
    cov = package['physical'].get('coverage') or {}
    return [(k, s.strip().rstrip('.')) for k in sorted(cov) for s in re.split(r'(?<=\.)\s+', str((cov[k] or {}).get('basis') or '')) if re.search(r'\bcut lengths?\b', s) and not re.search(r'\bnot\b', s)]


def length_note(package, reg):
    said = cut_lengths(package)
    for k, s in said:
        reg.value('G-001', s, dict(type='quote', path=['physical', 'coverage', k, 'basis']))
    return 'Member lengths: the design package states "%s." All other member lengths are design worklines, not shop cut lengths.' % '. '.join(s for _k, s in said) if said else WORKLINES


def others_number(kind):
    """Number of the general note on work by others: it follows the source, the notes of the building type and the member marks."""
    return len(NOTES[kind]) + 3


def notes(package, kind, reg):
    first, *rest = NOTES[kind]
    return [SOURCE, '%s %s Do not scale.' % (first, length_note(package, reg))] + rest + [MARKS_NOTE, others_note(package, reg), ISSUE]


def system_name(system):
    """Name of the lateral system; one that is made of several known systems has each of them written out."""
    t = str(system or '')
    for k in sorted(SYSTEM_NAMES, key=len, reverse=True):
        t = re.sub(r'(?<![A-Za-z])%s(?![A-Za-z])' % re.escape(k), lambda m: SYSTEM_NAMES[k], t)
    return t.replace('_', ' ')


def conditions(package):
    """[(heading, statement, path)] of the conditions that the design context states for the design to hold."""
    out = []
    for k, v in package['design_context'].items():
        for f in ('design_basis', 'condition', 'conditions') if isinstance(v, dict) and k != 'physical_design' else ():
            for i, t in enumerate(v[f] if isinstance(v.get(f), list) else [v.get(f)]):
                if isinstance(t, str) and t:
                    out.append((k.replace('_', ' ').capitalize(), t, ['design_context', k, f] + ([i] if isinstance(v[f], list) else [])))
    return out


# ---- the cover ----

def design_basis(package, kind):
    ctx = package.get('design_context', {}); elf = ctx.get('elf') or {}; wb = ctx.get('wind_basis') or {}; seis = ctx.get('seismic') if isinstance(ctx.get('seismic'), dict) else {}; gh = ctx.get('governing_hazard') if isinstance(ctx.get('governing_hazard'), dict) else {}

    def lateral(axis):
        q = gh.get(axis)
        return '%s: wind %s kip, seismic %s kip' % (q.get('basis'), num(q.get('wind_kip'), 2), num(q.get('seismic_kip'), 2)) if isinstance(q, dict) and kind == 'portal' else None
    return [('Design standards', ctx.get('code')), ('Seismic force-resisting system', system_name(ctx.get('system'))),
            ('Seismic weight W / base shear V', '%s kip / %s kip (Cs = %s)' % (num(elf.get('W_kip'), 1), num(elf.get('V_kip'), 1), num(elf.get('Cs'), 4)) if elf else None),
            ('Redundancy factor', num(ctx.get('rho'), 2) if ctx.get('rho') is not None else None),
            ('Basic wind speed / exposure', '%s mph / %s (qh = %s psf)' % (num(wb.get('V_mph'), 0), wb.get('exposure'), num(wb.get('qh_psf'), 2)) if wb.get('V_mph') is not None else None),
            ('Wind basis', wb.get('basis') if wb.get('V_mph') is None else None),
            ('Seismic basis', '%s; Seismic Design Category %s' % (seis.get('basis'), seis.get('SDC')) if seis.get('basis') else None),
            ('Lateral demand, transverse', lateral('X')), ('Lateral demand, longitudinal', lateral('Y')),
            ('Designed by', '%(model)s (%(provider)s) with %(harness)s, %(date)s' % ctx['design_agent'] if isinstance(ctx.get('design_agent'), dict) else None)]


LIST_TOP, ROW, STEP, ROOM = H - MARGIN - 86, 16.5, 520, 430


def list_columns(sh, listed, room):
    """The drawing list in columns of rows (number or '', text); a long title takes several rows."""
    most = int((LIST_TOP - MARGIN - TITLE_H - 30) // ROW) + 1; cols = [[]]
    for number, title in listed:
        q = sh.lines(title, room, 11)
        if len(cols[-1]) + len(q) > most:
            cols.append([])
        cols[-1] += [(number if i == 0 else '', t) for i, t in enumerate(q)]
    return cols


def list_sheets(sh, plan):
    """Numbers of the further sheets that the drawing list needs beside the cover; ``plan`` is the list without them."""
    if len(list_columns(sh, plan, STEP * 2 - 90)) == 1:
        return []
    extra = []
    while True:                                         # the further sheets are in the list themselves
        n = len(list_columns(sh, plan[:1] + extra + plan[1:], ROOM)) - 2; want = [('G-001' + chr(97 + i), 'Drawing list (continued, %d)' % (i + 1)) for i in range(1, 1 + max(0, -(-n // 4)))]
        if len(want) <= len(extra):
            return extra
        extra = want


def draw_list(sh, x, cols):
    sh.text(x, H - MARGIN - 60, 'DRAWING LIST', 14, font='Helvetica-Bold')
    for i, rows in enumerate(cols):
        for k, (number, t) in enumerate(rows):
            if number:
                sh.text(x + i * STEP, LIST_TOP - k * ROW, number, 11, font='Helvetica-Bold')
            sh.text(x + i * STEP + 78, LIST_TOP - k * ROW, t, 11)


def draw_cover(sh, package, model, listed, reg):
    """The cover and, for a long drawing list, its further sheets."""
    sh.start(*listed[0]); x, y = MARGIN + 40, H - MARGIN - 60; sh.text(x, y, package['building_id'], 34, font='Helvetica-Bold'); y -= 34
    sh.text(x, y, 'Cold-formed steel structure: structural design drawings generated from the completed Steltic CFS design', 15, GREY); y -= 44
    sh.text(x, y, 'DESIGN BASIS', 14, font='Helvetica-Bold'); y -= 24; basis = [(k, v) for k, v in design_basis(package, model['kind']) if v]
    for k, v in basis:
        sh.text(x, y, k, 11.5, GREY); y = min(y - 19, sh.wrap(x + 330, y, v, 760, 11.5) - 4)
    sh.cells.append(dict(sheet='G-001', schedule='design_basis', record=None, cells=[ascii_text(v) for _k, v in basis])); y -= 18
    sh.text(x, y, 'GENERAL NOTES', 14, font='Helvetica-Bold'); y -= 24
    for i, t in enumerate(notes(package, model['kind'], reg), 1):
        sh.text(x, y, '%d.' % i, 11.5); y = sh.wrap(x + 26, y, t, 1060, 11.5) - 5; sh.cells.append(dict(sheet='G-001', schedule='general_notes', record=None, cells=[ascii_text(t)]))
    if y < MARGIN + TITLE_H + 10:
        raise DrawingError('The cover has no room for its general notes')
    more = [q for q in listed if re.fullmatch('G-001[a-z]', q[0])]; one = list_columns(sh, listed, STEP * 2 - 90); cols = one if len(one) == 1 else list_columns(sh, listed, ROOM); draw_list(sh, W / 2.0 + 80, cols[:2])
    for i, q in enumerate(more):
        sh.start(*q); draw_list(sh, MARGIN + 40, cols[2 + 4 * i:6 + 4 * i])


# ---- the scope sheet ----

def draw_scope(sh, package, reg):
    """The coverage statements of the package word for word, the work by others, the conditions of the design and the members of the model."""
    cov = package['physical'].get('coverage') or {}; names = dict(AREAS); x, y, wide = MARGIN + 40, H - MARGIN - 60, 1500

    def heading(y, t):
        sh.text(x, y, t, 14, font='Helvetica-Bold')
        return y - 26

    def statement(y, t, said, path=None):
        sh.cells.append(dict(sheet=sh.number, schedule='scope', record=None, cells=[ascii_text(said)]))
        if path:
            reg.value(sh.number, said, dict(type='pointer', path=path))
        return sh.wrap(x, y, t, wide, 11.5) - 6
    y = heading(y, 'WHAT THIS DESIGN COVERS (statements of the design package)')
    for k in [k for k, _t in AREAS] + sorted(set(cov) - set(names)):
        c = cov.get(k) or {}; done = {True: 'complete', False: 'NOT complete'}.get(c.get('complete')) or reg.lack('physical.coverage.%s.complete' % k); basis = c.get('basis') or reg.lack('physical.coverage.%s.basis' % k)
        sh.text(x, y, '%s: %s' % (names.get(k, k.replace('_', ' ').capitalize()), done), 12, BLUE if c.get('complete') else ACCENT, 'Helvetica-Bold'); y = statement(y - 17, basis, basis, ['physical', 'coverage', k, 'basis'] if c.get('basis') else None) - 4
    y = heading(y - 12, 'WORK BY OTHERS'); rows = by_others(package, reg); given = delegated(package, reg)
    for ident, t, _k in rows:
        name = ident.split(':', 1)[-1].replace('-', ' ').replace('_', ' '); y = statement(y, '%s: %s' % (name[:1].upper() + name[1:], t), t)
    for q in given:
        t = '%s: by %s; see the delegated design schedule.' % q; y = statement(y, t, t)
    if not rows and not given:
        y = statement(y, 'Work by others: %s.' % MISSING, MISSING)
    said = conditions(package)
    if said:
        y = heading(y - 12, 'CONDITIONS STATED BY THE DESIGN')
        for head, t, path in said:
            y = statement(y, '%s: %s' % (head, t), t, path)
    y = top = heading(y - 12, 'MEMBERS IN THE MODEL'); col = 0
    for (r, p), n in sorted(Counter((role(m), m['profile_id']) for m in package['physical']['members']).items()):
        if y < MARGIN + TITLE_H + 24:
            col += 1; y = top
        if col > 2 or top < MARGIN + TITLE_H + 24:
            raise DrawingError('Sheet %s has no room for the list of members' % sh.number)
        t = '%d x %s: %s' % (n, p, r); sh.text(x + col * 640, y, t, 10.5); y -= 15; reg.value(sh.number, t, dict(type='count', role=r, section=p, ids=None))
