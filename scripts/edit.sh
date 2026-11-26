#!/bin/sh
# edit.sh PANE CLIENT END STYLE -- @hintbar-edit-key: PANE's whole scrollback
# in an editor, in a popup over the pane on CLIENT, at the line END (the row
# capture-pane counts from: the copy-mode cursor's, else the shell cursor's).
# STYLE is the border's, or empty for a plain popup (tmux 3.2).
# edit.sh open FILE LINE -- in the popup: the editor on FILE at LINE, then
# FILE removed.
#
# The editor is $VISUAL, else $EDITOR, else the first of nvim, vim, nano or
# vi installed, skipping any that isn't installed or opens a window of its
# own: that would leave an empty popup, or return at once and take the file
# with it. Emacs is told to stay in the terminal.

q() { printf "'%s'" "$(printf %s "$1" | sed "s/'/'\\\\''/g")"; }

if [ "$1" = open ]; then
  f=$2 n=$3
  trap 'rm -f "$f"' EXIT
  for cmd in "${VISUAL-}" "${EDITOR-}" nvim vim nano vi; do
    [ -n "$cmd" ] || continue
    prog=${cmd%% *}
    command -v "$prog" >/dev/null 2>&1 || continue
    case " $cmd " in
      *" -nw "* | *" -t "* | *" --tty "* | *" -v "*) tty=yes ;;
      *) tty= ;;
    esac
    case ${prog##*/} in
      gedit | kate | kwrite | code | code-insiders | codium | subl | sublime_text | zed | \
      zeditor | geany | mousepad | xed | pluma | gnome-text-editor | leafpad | featherpad | \
      notepadqq | atom | mvim) continue ;;
      gvim) [ -n "$tty" ] || continue ;;
      emacs | emacsclient) [ -n "$tty" ] || cmd="$cmd -nw" ;;
    esac
    # opening at a line: +N is the vi convention most terminal editors
    # follow; Helix takes FILE:N; others open at the top
    case ${prog##*/} in
      vi | vim | nvim | view | gvim | nano | emacs | emacsclient | micro | kak | mg | joe | \
      jed | ne | vis) set -- "+$n" "$f" ;;
      hx | helix) set -- "$f:$n" ;;
      *) set -- "$f" ;;
    esac
    # as git runs $EDITOR: through the shell, so it can carry arguments
    sh -c "$cmd \"\$@\"" editor "$@"
    exit
  done
  exit
fi

pane=$1 client=$2 end=$3 style=$4
f=$(mktemp "${TMPDIR:-/tmp}/tmux-scrollback-XXXXXX") || exit 0
tmux capture-pane -p -S - -J -t "$pane" >"$f"
# the lines down to END, joined as in the file, so wrapped lines count once
n=$(tmux capture-pane -p -S - -E "$end" -J -t "$pane" | wc -l)
[ "$n" -ge 1 ] 2>/dev/null || n=1
size=$(tmux display-message -p -t "$pane" '#{pane_width} #{pane_height}')
set -- -w "${size% *}" -h "${size#* }"
[ -z "$style" ] || set -- "$@" -b rounded -S "$style" -T ' SCROLLBACK · quit to return '
exec tmux display-popup -c "$client" -t "$pane" -E -x P -y P "$@" \
  "$(q "$0") open $(q "$f") $n"
