{{- /* chezmoi:modify-template */ -}}
{{- /*
  Antigravity global rules now live under ~/.gemini/config/rules/*.md.
  This single fence-aware pass strips retired dotfiles managed blocks and
  retired Context7 blocks from ~/.gemini/GEMINI.md while preserving foreign user
  content byte-for-byte (including exact line endings, fenced code examples,
  and stray marker lines). A stray unfenced dotfiles begin/end pair or a stray
  unfenced <!-- context7 --> pair containing an exact retired-block signature
  remains an inherent ambiguity.
  When nothing non-whitespace remains, empty output removes the file cleanly;
  on fresh hosts where the file does not exist, empty stdin creates nothing.
*/ -}}
{{- $openFenceRe := "^ {0,3}(\\x60{3,}[^\\x60]*|~{3,}.*)$" -}}
{{- $fenceRunRe := "^ {0,3}(\\x60{3,}|~{3,})" -}}
{{- $dotfilesBeginRe := `^<!-- dotfiles global agent rules: begin -->[ \t]*$` -}}
{{- $dotfilesEndRe := `^<!-- dotfiles global agent rules: end -->[ \t]*$` -}}
{{- $c7Re := `^<!-- context7 -->[ \t]*$` -}}
{{- $lines := regexFindAll "[^\n]*\n|[^\n]+" .chezmoi.stdin -1 -}}
{{- $out := list -}}
{{- $inFence := false -}}
{{- $fenceChar := "" -}}
{{- $fenceLen := 0 -}}
{{- $i := 0 -}}
{{- $n := len $lines -}}
{{- range $_ := $lines -}}
  {{- if ge $i $n -}}{{- break -}}{{- end -}}
  {{- $rawLine := index $lines $i -}}
  {{- $line := trimSuffix "\r" (trimSuffix "\n" $rawLine) -}}
  {{- if and (not $inFence) (regexMatch $openFenceRe $line) -}}
    {{- $tf := trim (regexFind $fenceRunRe $line) -}}
    {{- $inFence = true -}}
    {{- $fenceChar = substr 0 1 $tf -}}
    {{- $fenceLen = len $tf -}}
    {{- $out = append $out $rawLine -}}
    {{- $i = add $i 1 -}}
  {{- else if and $inFence (regexMatch (printf "^ {0,3}%s{%d,}[ \t]*$" $fenceChar $fenceLen) $line) -}}
    {{- $inFence = false -}}
    {{- $out = append $out $rawLine -}}
    {{- $i = add $i 1 -}}
  {{- else -}}
    {{- $isDotfiles := and (not $inFence) (regexMatch $dotfilesBeginRe $line) -}}
    {{- $isC7 := and (not $inFence) (regexMatch $c7Re $line) -}}
    {{- if or $isDotfiles $isC7 -}}
      {{- $endRe := $c7Re -}}
      {{- if $isDotfiles -}}{{- $endRe = $dotfilesEndRe -}}{{- end -}}
      {{- $endIdx := -1 -}}
      {{- $aborted := false -}}
      {{- $hasSig := $isDotfiles -}}
      {{- $lookFence := false -}}
      {{- $lookChar := "" -}}
      {{- $lookLen := 0 -}}
      {{- range $offset, $rawCand := slice $lines (add $i 1) -}}
        {{- if or (ge $endIdx 0) $aborted -}}{{- break -}}{{- end -}}
        {{- $cand := trimSuffix "\r" (trimSuffix "\n" $rawCand) -}}
        {{- if and (not $lookFence) (regexMatch $openFenceRe $cand) -}}
          {{- $tf := trim (regexFind $fenceRunRe $cand) -}}
          {{- $lookFence = true -}}
          {{- $lookChar = substr 0 1 $tf -}}
          {{- $lookLen = len $tf -}}
        {{- else if and $lookFence (regexMatch (printf "^ {0,3}%s{%d,}[ \t]*$" $lookChar $lookLen) $cand) -}}
          {{- $lookFence = false -}}
        {{- else if not $lookFence -}}
          {{- if regexMatch $endRe $cand -}}
            {{- $endIdx = add (add $i 1) $offset -}}
          {{- else if regexMatch $dotfilesBeginRe $cand -}}
            {{- $aborted = true -}}
          {{- else if and $isC7 (or (contains "Use Context7 MCP" $cand) (contains "resolve-library-id" $cand) (contains "query-docs" $cand) (regexMatch `\bctx7\b` $cand)) -}}
            {{- $hasSig = true -}}
          {{- end -}}
        {{- end -}}
      {{- end -}}
      {{- if and (ge $endIdx 0) $hasSig -}}
        {{- $i = add $endIdx 1 -}}
        {{- if and (lt $i $n) (eq (trimSuffix "\r" (trimSuffix "\n" (index $lines $i))) "") -}}
          {{- $i = add $i 1 -}}
        {{- end -}}
      {{- else -}}
        {{- $out = append $out $rawLine -}}
        {{- $i = add $i 1 -}}
      {{- end -}}
    {{- else -}}
      {{- $out = append $out $rawLine -}}
      {{- $i = add $i 1 -}}
    {{- end -}}
  {{- end -}}
{{- end -}}
{{- $res := join "" $out -}}
{{- if ne (trim $res) "" -}}
{{- $res -}}
{{- end -}}
