{{- /* chezmoi:modify-template */ -}}
{{- /*
  Antigravity's user instruction file, ~/.gemini/GEMINI.md (dotfiles#670).
  Ivan's global rules reach Antigravity in three files, each under its
  documented 24,000-byte cap: this one, ~/.gemini/AGENTS.md, and the private
  ~/.gemini/config/AGENTS.md, which alone carries private text. Gemini CLI
  reads this file by default, so it carries only public rules.

  The managed rules sit between the two markers at the top of the file. Every
  other byte, such as the Context7 block an installer wrote, follows them
  unchanged, so a second run changes nothing. An existing region is replaced
  even when its markers end in CRLF or the end marker has trailing spaces or
  tabs or ends the file.
*/ -}}
{{- $begin := "<!-- dotfiles global agent rules: begin -->" -}}
{{- $end := "<!-- dotfiles global agent rules: end -->" -}}
{{- $rest := replaceAllRegex (printf `(?s)%s\r?\n.*?%s[ \t]*(?:\r?\n|\z)(?:\r?\n)?` $begin $end) "" .chezmoi.stdin -}}
{{- printf "%s\n%s\n%s\n" $begin (includeTemplate "antigravity-gemini-md.tmpl" . | trim) $end -}}
{{- with $rest }}{{ "\n" }}{{ . }}{{ end -}}
