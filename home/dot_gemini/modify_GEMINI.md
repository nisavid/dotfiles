{{- /* chezmoi:modify-template */ -}}
{{- /*
  Antigravity global rules now live under ~/.gemini/config/rules/*.md.
  This modifier strips the retired dotfiles managed block and the retired
  Context7 block from ~/.gemini/GEMINI.md while preserving any foreign user
  content byte-for-byte. When nothing non-whitespace remains, empty output
  removes the file cleanly; on fresh hosts where the file does not exist,
  empty stdin produces empty output and creates nothing.
*/ -}}
{{- $s := .chezmoi.stdin -}}
{{- $s = replaceAllRegex `(?ms)^<!-- dotfiles global agent rules: begin -->[ \t]*\r?\n.*?^<!-- dotfiles global agent rules: end -->[ \t]*(?:\r?\n|\z)(?:\r?\n)?` "" $s -}}
{{- $s = replaceAllRegex `(?ms)^<!-- context7 -->[ \t]*\r?\n.*?^<!-- context7 -->[ \t]*(?:\r?\n|\z)(?:\r?\n)?` "" $s -}}
{{- if ne (trim $s) "" -}}
{{- $s -}}
{{- end -}}
