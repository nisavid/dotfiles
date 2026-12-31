{{- /* chezmoi:modify-template */ -}}
{{- /*
  Antigravity global rules now live under ~/.gemini/config/rules/*.md.
  Two sequential fence-aware passes strip retired dotfiles managed blocks
  first and retired Context7 blocks second from ~/.gemini/GEMINI.md while
  preserving foreign user content byte-for-byte (including exact line endings,
  fenced code examples, and stray marker lines). Running dotfiles first avoids
  overlapping-block interactions that would otherwise require a second apply.
  When a non-fenced <!-- context7 --> marker pairs with a closing marker and no
  retired Context7 signature appears between them, the whole pair is emitted
  verbatim and consumed so neither the current pass nor a later apply can
  re-pair its closing marker with subsequent lines. Stray unfenced pairs
  containing an exact retired-block signature (or an odd stray marker before a
  real block) remain inherently ambiguous; inside either pass, a nested
  dotfiles begin marker aborts the buffered outer block.
  When nothing non-whitespace remains, empty output removes the file cleanly;
  on fresh hosts where the file does not exist, empty stdin creates nothing.
*/ -}}
{{- $openFenceRe := "^ {0,3}(\\x60{3,}[^\\x60]*|~{3,}.*)$" -}}
{{- $fenceRunRe := "^ {0,3}(\\x60{3,}|~{3,})" -}}
{{- $dotfilesBeginRe := `^<!-- dotfiles global agent rules: begin -->[ \t]*$` -}}
{{- $dotfilesEndRe := `^<!-- dotfiles global agent rules: end -->[ \t]*$` -}}
{{- $c7Re := `^<!-- context7 -->[ \t]*$` -}}
{{- $text := .chezmoi.stdin -}}
{{- range $pass := list "dotfiles" "context7" -}}
  {{- $lines := regexFindAll "[^\n]*\n|[^\n]+" $text -1 -}}
  {{- $out := list -}}
  {{- $buf := list -}}
  {{- $inBlock := false -}}
  {{- $hasSig := false -}}
  {{- $skipBlank := false -}}
  {{- $inFence := false -}}
  {{- $fenceChar := "" -}}
  {{- $fenceLen := 0 -}}
  {{- range $rawLine := $lines -}}
    {{- $line := trimSuffix "\r" (trimSuffix "\n" $rawLine) -}}
    {{- if and $skipBlank (eq $line "") -}}
      {{- $skipBlank = false -}}
    {{- else -}}
      {{- $skipBlank = false -}}
      {{- if and (not $inFence) (regexMatch $openFenceRe $line) -}}
        {{- $tf := trim (regexFind $fenceRunRe $line) -}}
        {{- $inFence = true -}}
        {{- $fenceChar = substr 0 1 $tf -}}
        {{- $fenceLen = len $tf -}}
        {{- if $inBlock -}}{{- $buf = append $buf $rawLine -}}{{- else -}}{{- $out = append $out $rawLine -}}{{- end -}}
      {{- else if and $inFence (regexMatch (printf "^ {0,3}%s{%d,}[ \t]*$" $fenceChar $fenceLen) $line) -}}
        {{- $inFence = false -}}
        {{- if $inBlock -}}{{- $buf = append $buf $rawLine -}}{{- else -}}{{- $out = append $out $rawLine -}}{{- end -}}
      {{- else if $inFence -}}
        {{- if $inBlock -}}{{- $buf = append $buf $rawLine -}}{{- else -}}{{- $out = append $out $rawLine -}}{{- end -}}
      {{- else if eq $pass "dotfiles" -}}
        {{- if $inBlock -}}
          {{- if regexMatch $dotfilesEndRe $line -}}
            {{- $inBlock = false -}}
            {{- $buf = list -}}
            {{- $skipBlank = true -}}
          {{- else if regexMatch $dotfilesBeginRe $line -}}
            {{- $out = append $out (join "" $buf) -}}
            {{- $buf = list $rawLine -}}
          {{- else -}}
            {{- $buf = append $buf $rawLine -}}
          {{- end -}}
        {{- else if regexMatch $dotfilesBeginRe $line -}}
          {{- $inBlock = true -}}
          {{- $buf = list $rawLine -}}
        {{- else -}}
          {{- $out = append $out $rawLine -}}
        {{- end -}}
      {{- else if $inBlock -}}
        {{- if regexMatch $c7Re $line -}}
          {{- if $hasSig -}}
            {{- $skipBlank = true -}}
          {{- else -}}
            {{- $out = append $out (join "" $buf) -}}
            {{- $out = append $out $rawLine -}}
          {{- end -}}
          {{- $inBlock = false -}}
          {{- $hasSig = false -}}
          {{- $buf = list -}}
        {{- else if regexMatch $dotfilesBeginRe $line -}}
          {{- $out = append $out (join "" $buf) -}}
          {{- $out = append $out $rawLine -}}
          {{- $inBlock = false -}}
          {{- $hasSig = false -}}
          {{- $buf = list -}}
        {{- else -}}
          {{- if or (contains "Use Context7 MCP" $line) (contains "Use the `ctx7` CLI" $line) (contains "resolve-library-id" $line) (contains "query-docs" $line) -}}
            {{- $hasSig = true -}}
          {{- end -}}
          {{- $buf = append $buf $rawLine -}}
        {{- end -}}
      {{- else if regexMatch $c7Re $line -}}
        {{- $inBlock = true -}}
        {{- $hasSig = false -}}
        {{- $buf = list $rawLine -}}
      {{- else -}}
        {{- $out = append $out $rawLine -}}
      {{- end -}}
    {{- end -}}
  {{- end -}}
  {{- if $inBlock -}}
    {{- $out = append $out (join "" $buf) -}}
  {{- end -}}
  {{- $text = join "" $out -}}
{{- end -}}
{{- if ne (trim $text) "" -}}
{{- $text -}}
{{- end -}}
