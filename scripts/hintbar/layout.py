"""Every distinct layout of a table's hint line by client width.

Hints go on the line in priority order; a hint that doesn't fit is skipped
and later ones still get their turn, so one long hint can't hide shorter
ones after it. Which fit depends on those before, so every layout is
computed here and tmux picks one with a binary search on #{client_width}:
tmux draws nothing for a format that takes over 100ms, so the per-redraw
work must stay small.
"""

NEVER = 999999  # a width no terminal reaches
BRANCH_MAX = 4000  # bytes; tmux refuses a single command over ~16KB


class Fit:
    """Lays one table's hints on one line.

    widths, groups  per hint: columns, and --- group (a divider of DIV_W
                    columns goes between groups)
    """

    def __init__(self, widths, groups, div_w):
        self.widths, self.groups, self.div_w = widths, groups, div_w

    def fill(self, cap, res, idx=None):
        """Lay the hints (or only those in IDX, in order) on a line of CAP
        columns, RES kept free at its end. Returns (the line as hint indexes
        with a D suffix where a divider goes, whether all fit, the smallest
        wider cap at which any choice here flips: every width below it gives
        this same layout, so the search skips straight there, and the set of
        hints placed)."""
        idx = range(len(self.widths)) if idx is None else idx
        line, placed = '', set()
        used, last, every, nxt = 0, -1, True, NEVER
        for i in idx:
            d, cost = '', self.widths[i]
            if last >= 0 and self.groups[i] != last:
                d, cost = 'D', cost + self.div_w
            if used + cost + res <= cap:
                line += '%d%s ' % (i, d)
                used, last = used + cost, self.groups[i]
                placed.add(i)
            else:
                nxt = min(nxt, used + cost + res)
                every = False
        return line, every, nxt, placed

    def layouts(self, more_w):
        """Every distinct layout, in order of the width it starts at: a
        list of (start width, kind, line), where kind is 'all' or 'some'
        (hints hidden: the line ends in a …, MORE_W columns)."""
        # below the hints' total width not everything can fit, so only the
        # layout that reserves room for the … is needed
        fits_from = sum(self.widths)
        out, prev, w = [], None, 0
        while True:
            every, nxt = False, fits_from
            if w >= fits_from:
                line, every, nxt, _ = self.fill(w, 0)
            kind = 'all' if every else 'some'
            if not every:
                line, _, nxt2, _ = self.fill(w, more_w)
                nxt = min(nxt, nxt2)
            if (kind, line) != prev:
                prev = kind, line
                out.append((w, kind, line))
            if nxt >= NEVER:
                return out
            w = nxt

    def pages(self, cap, suffix=''):
        """The hints at width CAP split into pages: page 0 is the usual
        layout, later pages take the hints still left. Each keeps room for
        its " 2/5" mark and SUFFIX. Returns (kind: 'all' when everything
        fits on page 0, 'page' when there are pages, 'some' when what's left
        is wider than a line, the pages as lines, the smallest wider cap at
        which any of them flips)."""
        fits_from = sum(self.widths)
        nxt = fits_from
        if cap >= fits_from:
            line, every, nxt, _ = self.fill(cap, 0)
            if every:
                return 'all', [line], nxt
        out, nxt2 = [], nxt
        for mark in (' 9/9', ' 99/99'):
            mark_w = len(mark + suffix)
            line, _, nx, placed = self.fill(cap, mark_w)
            pages, nxt2 = [line], min(nxt, nx)
            left = [i for i in range(len(self.widths)) if i not in placed]
            while left:
                line, _, nx, got = self.fill(cap, mark_w, left)
                nxt2 = min(nxt2, nx)
                if not got:
                    break  # what's left is wider than a line
                pages.append(line)
                left = [i for i in left if i not in got]
            out = pages
            if len(pages) < 10:
                break
        return ('page' if len(out) > 1 else 'some'), out, nxt2

    def paged(self, suffix=''):
        """Every distinct layout of every page: returns (per page, a list of
        (start width, kind, line, mark)), with mark the page's " 2/5" plus
        SUFFIX or '', and a list of (start width, pages) at each change in
        the page count."""
        out, counts, prev, w = [], [], {}, 0
        while True:
            kind, pages, nxt = self.pages(w, suffix)
            if not counts or counts[-1][1] != len(pages):
                counts.append((w, len(pages)))
            for p, line in enumerate(pages):
                mark = ' %d/%d%s' % (p + 1, len(pages), suffix) if kind == 'page' else ''
                if len(out) <= p:
                    out.append([])
                key = (kind, line, mark)
                if prev.get(p) != key:
                    prev[p] = key
                    out[p].append((w,) + key)
            if nxt >= NEVER:
                return out, counts
            w = nxt


def layout_format(line, kind, refs, div, more, mark=''):
    """The format for one laid-out line: each hint's option, dividers
    where marked, then the … if hints are hidden, or the page's MARK (a
    " 2/5 Tab" in the … style) if they page."""
    s = ''
    for p in line.split():
        if p.endswith('D'):
            s, p = s + div, p[:-1]
        s += '#{E:' + refs[int(p)] + '}'
    if kind == 'some':
        return s + more
    if kind == 'page':
        return s + more.replace(' …', mark)
    return s


def search(name, starts, fmts, size, spill):
    """Binary search format choosing among FMTS by #{client_width}, FMTS[i]
    starting at STARTS[i]. Branches over BRANCH_MAX bytes (by SIZE) move
    into options of their own via SPILL(option, value)."""
    def tree(lo, hi):
        if lo == hi:
            return fmts[lo]
        mid = (lo + hi + 1) // 2
        s = '#{?#{e|<:#{client_width},%d},%s,%s}' % (starts[mid], tree(lo, mid - 1),
                                                       tree(mid, hi))
        if size(s) > BRANCH_MAX:
            opt = '%s-%d-%d' % (name, lo, hi)
            spill(opt, s)
            s = '#{E:' + opt + '}'
        return s
    return tree(0, len(fmts) - 1)
