#!/bin/sh
# Warns, on every apply, when a `gemini` command is on the path (dotfiles#670).
#
# Ivan's global agent rules reach Antigravity through ~/.gemini: public rules in
# ~/.gemini/GEMINI.md and ~/.gemini/AGENTS.md, private ones in
# ~/.gemini/config/AGENTS.md. Ivan chose to send his private rules to
# Antigravity, not to Gemini CLI. Gemini CLI reads ~/.gemini/GEMINI.md, and its
# settings can make it read the other files too, so once it is installed the
# rules, private ones included, can reach a second tool and Google's models
# through it. The warning asks for Ivan's decision. It changes nothing and never
# fails the apply.
gemini=$(command -v gemini 2>/dev/null) || exit 0
cat >&2 <<EOF
warning: a gemini command is on the path ($gemini).
Gemini CLI reads ~/.gemini/GEMINI.md and can be set to read the other files in
~/.gemini that hold Ivan's global agent rules for Antigravity, private ones
included. Ivan's decision is needed before Gemini CLI receives the private
text: ask him, with the account and data terms that this Gemini CLI install
uses (dotfiles#670).
EOF
exit 0
