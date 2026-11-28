"""Unit tests for the parts of hintbar that don't need tmux.

Run with: python3 -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))

from hintbar import layout  # noqa: E402
from hintbar.keys import ConfigError, Parser, key_parts, pretty_key  # noqa: E402
from hintbar.style import (PALETTE, Shapes, esc, find_theme, is_colour,  # noqa: E402
                           load_theme, theme_names)
from hintbar.tmux import RS, US, legacy, parse_bound, quote, unescape_key  # noqa: E402

PLUGIN = '/plugin'


def parser(warnings=None):
    shapes = Shapes('plain', '', '', '', 'default', '', 'colour15', 'colour1', 'colour15',
                    'colour0')
    return Parser(shapes, dict(PALETTE), is_colour, PLUGIN, 'Ctrl-b', 'C-b', 'on',
                  (warnings if warnings is not None else []).append)


def parse(*files):
    """Parse (path, text) pairs in order; returns the parser."""
    p = parser()
    for path, text in files:
        p.parse_lines(text.splitlines(True), path)
    return p


def keys_of(p, table):
    return [h.key for h in p.tables[table].hints]


class Keys(unittest.TestCase):
    def test_pretty_key(self):
        self.assertEqual(pretty_key('C-M-Left'), 'Ctrl-Alt-←')
        self.assertEqual(pretty_key('S-Up'), 'Shift-↑')
        self.assertEqual(pretty_key('NPage'), 'PgDn')
        self.assertEqual(pretty_key('x'), 'x')

    def test_key_parts(self):
        self.assertEqual(key_parts('| -'), ['|', '-'])
        self.assertEqual(key_parts('hjkl'), ['h', 'j', 'k', 'l'])
        self.assertEqual(key_parts('Alt-←↓↑→'), ['Alt-←', 'Alt-↓', 'Alt-↑', 'Alt-→'])
        self.assertEqual(key_parts('Ctrl-o'), ['Ctrl-o'])

    def test_sections_and_groups(self):
        p = parse(('/k', '[prefix] TMUX\nc  WINDOW\n---\nd  DETACH\n'))
        t = p.tables['prefix']
        self.assertEqual((t.badge, t.badge_bg), ('TMUX', 'colour3'))
        self.assertEqual([(h.key, h.group) for h in t.hints], [('c', 0), ('d', 1)])

    def test_plus_section_retires_named_keys(self):
        p = parse(('/a', '[prefix]\n% "  SPLIT\n-  DELETE\nz  ZOOM\n'),
                  ('/b', '[+prefix]\n| -  SPLIT\n'))
        # - DELETE names a key the new hint uses; % " doesn't
        self.assertEqual(keys_of(p, 'prefix'), ['| -', '% "', 'z'])

    def test_section_replaces_and_keeps_badge(self):
        p = parse(('/a', '[root] NORMAL\nx  X\n'), ('/b', '[root]\ny  Y\n'))
        self.assertEqual(keys_of(p, 'root'), ['y'])
        self.assertEqual(p.tables['root'].badge, 'NORMAL')

    def test_bind_lines(self):
        p = parse(('/k', '[prefix]\nbind -r h  - Go left  select-pane -L\n'
                         'bind |  SPLIT  split-window -h\n'))
        self.assertEqual([(b.key, b.repeat, b.label, b.soft) for b in p.binds],
                         [('h', '-r', '- Go left', False), ('|', '', 'SPLIT', False)])
        self.assertEqual(keys_of(p, 'prefix'), ['|'])  # "- note" binds without a hint

    def test_own_files_bind_softly(self):
        p = parse((PLUGIN + '/defaults-vi.conf', '[prefix]\nbind v  COPY  copy-mode\n'))
        self.assertTrue(p.binds[0].soft)

    def test_errors_name_the_line(self):
        for text, msg in (('x  X\n', 'before any [table]'),
                          ('[prefix]\nonespace X\n', 'need two spaces'),
                          ('[prefix]\nc  A\nc  B\n', "'c' is already listed"),
                          ('[tree-mode]\nbind x  X  kill\n', 'no key table'),
                          ('[prefix]\nbind x  X  { kill }\n', 'not in { }')):
            with self.assertRaises(ConfigError) as e:
                parse(('/k', text))
            self.assertIn(msg, str(e.exception))
            self.assertTrue(str(e.exception).startswith('/k:'))

    def test_bad_badge_colour_warns(self):
        w = []
        parser(w).parse_lines(['[prefix] TMUX nosuchcolour\n'], '/k')
        self.assertIn("'nosuchcolour' isn't a colour", w[0])


class Style(unittest.TestCase):
    def test_esc(self):
        self.assertEqual(esc('a,b}#c'), 'a#,b#}##c')

    def test_is_colour(self):
        for ok in ('colour255', 'color0', '#AABBCC', 'brightred', 'default'):
            self.assertTrue(is_colour(ok), ok)
        for bad in ('colour256', '#abc', 'reddish', ''):
            self.assertFalse(is_colour(bad), bad)


def contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


THEMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'themes')


class Themes(unittest.TestCase):
    def test_every_theme_reads_at_4_5(self):
        # keys and labels on the hint shapes, badge text on every badge
        for name in theme_names([THEMES]):
            t = load_theme(find_theme(name, [THEMES]))
            for fg, bg in (('label', 'block'), ('key', 'block'), ('label', 'prefix'),
                           ('label', 'copy'), ('label', 'window'), ('label', 'other'),
                           ('label', 'quiet')):
                self.assertGreaterEqual(round(contrast(t[fg], t[bg]), 1), 4.5,
                                        '%s: %s on %s' % (name, fg, bg))

    def test_old_names_find_the_flavor(self):
        self.assertTrue(find_theme('gruvbox', [THEMES]).endswith('gruvbox-dark.conf'))
        self.assertIsNone(find_theme('nosuch', [THEMES]))


class Layout(unittest.TestCase):
    def test_priority_and_more(self):
        # three 10-column hints: narrow terminals drop from the end
        lays = layout.Fit([10, 10, 10]).layouts(2)
        self.assertEqual(lays, [(0, 'some', ''), (12, 'some', '0 '), (22, 'some', '0 1 '),
                                (30, 'all', '0 1 2 ')])

    def test_line_takes_what_still_fits(self):
        # a wide hint can't hide a narrow one after it
        line = layout.Fit([5, 50, 5]).fill(20, 0)[0]
        self.assertEqual(line, '0 2 ')

    def test_pages(self):
        # four 10-column hints on a 30-column line: two per page, each page
        # keeping room for its mark
        pages, counts = layout.Fit([10, 10, 10, 10]).paged(' Tab')
        self.assertEqual(counts[-1], (40, 1))
        n = next(c for w, c in reversed(counts) if w <= 30)
        at30 = [next(e for e in reversed(p) if e[0] <= 30) for p in pages[:n]]
        self.assertEqual([(k, line, m) for _, k, line, m in at30],
                         [('page', '0 1 ', ' 1/2 Tab'), ('page', '2 3 ', ' 2/2 Tab')])
        fmt = layout.layout_format('2 3 ', 'page', ['@a', '@b', '@c', '@d'], ' …', ' 2/2 Tab')
        self.assertEqual(fmt, '#{E:@c}#{E:@d} 2/2 Tab')

    def test_format(self):
        self.assertEqual(layout.layout_format('0 1 ', 'all', ['@a', '@b'], ' …'),
                         '#{E:@a}#{E:@b}')
        self.assertEqual(layout.layout_format('0 ', 'some', ['@a', '@b'], ' …'), '#{E:@a} …')

    def test_pages_fit_on_one(self):
        kind, pages, _ = layout.Fit([10, 10]).pages(30)
        self.assertEqual((kind, pages), ('all', ['0 1 ']))

    def test_search_spills_big_branches(self):
        spilled = []
        fmts = ['x' * 3000, 'y' * 3000]
        s = layout.search('@t', [0, 10], fmts, len, lambda o, v: spilled.append(o))
        self.assertEqual(s, '#{E:@t-0-1}')
        self.assertEqual(spilled, ['@t-0-1'])


class Tmux(unittest.TestCase):
    def test_separators_survive_tmux_3_4(self):
        # 3.4 prints control characters as \037 escapes: the separators
        # are private-use characters, and old records still read
        self.assertTrue(all(ord(c) >= 0xe000 for c in US + RS))
        self.assertEqual(legacy('a\x1fb\x1ec'), 'a' + US + 'b' + RS + 'c')
        self.assertEqual(legacy('a\\037b\\036c'), 'a' + US + 'b' + RS + 'c')
        self.assertEqual(legacy('C-\\ x\\y'), 'C-\\ x\\y')

    def test_quote(self):
        self.assertEqual(quote("it's"), "'it'\\''s'")
        with self.assertRaises(ValueError):
            quote('two\nlines')

    def test_list_keys_parsing(self):
        out = ('bind-key    -T prefix       \\#     list-buffers\n'
               'bind-key -r -T prefix C-Up  resize-pane -U\n')
        self.assertEqual(parse_bound(out), {'prefix #': 'list-buffers',
                                            'prefix C-Up': 'resize-pane -U'})
        self.assertEqual(unescape_key('C-\\\\'), 'C-\\')


if __name__ == '__main__':
    unittest.main()
