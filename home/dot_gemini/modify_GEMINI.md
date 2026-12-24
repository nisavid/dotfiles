{{- /* chezmoi:modify-template */ -}}
{{- /*
  Antigravity global rules now live under ~/.gemini/config/rules/*.md.
  This single fence-aware pass strips the retired dotfiles managed block and
  retired Context7 blocks from ~/.gemini/GEMINI.md while preserving foreign user
  content byte-for-byte (including exact line endings, fenced code examples,
  and stray marker lines). A stray <!-- context7 --> pair containing an exact
  retired-block signature outside any fence remains an inherent ambiguity.
  When nothing non-whitespace remains, empty output removes the file cleanly;
  on fresh hosts where the file does not exist, empty stdin creates nothing.
*/ -}}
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
  {{- $isOpenFence := and (not $inFence) (regexMatch "^ {0,3}(\\x60{3,}[^\\x60]*|~{3,}.*)$" $line) -}}
  {{- if $isOpenFence -}}
    {{- $trimmedFence := trim (regexFind "^ {0,3}(\\x60{3,}|~{3,})" $line) -}}
    {{- $inFence = true -}}
    {{- $fenceChar = substr 0 1 $trimmedFence -}}
    {{- $fenceLen = len $trimmedFence -}}
    {{- $out = append $out $rawLine -}}
    {{- $i = add $i 1 -}}
  {{- else if and $inFence (regexMatch (printf "^ {0,3}%s{%d,}[ \t]*$" $fenceChar $fenceLen) $line) -}}
    {{- $inFence = false -}}
    {{- $out = append $out $rawLine -}}
    {{- $i = add $i 1 -}}
  {{- else if and (not $inFence) (regexMatch `^<!-- dotfiles global agent rules: begin -->[ \t]*$` $line) -}}
    {{- $endIdx := -1 -}}
    {{- $aborted := false -}}
    {{- range $offset, $rawCand := slice $lines (add $i 1) -}}
      {{- if or (ge $endIdx 0) $aborted -}}{{- break -}}{{- end -}}
      {{- $cand := trimSuffix "\r" (trimSuffix "\n" $rawCand) -}}
      {{- if regexMatch `^<!-- dotfiles global agent rules: begin -->[ \t]*$` $cand -}}
        {{- $aborted = true -}}
      {{- else if regexMatch `^<!-- dotfiles global agent rules: end -->[ \t]*$` $cand -}}
        {{- $endIdx = add (add $i 1) $offset -}}
      {{- end -}}
    {{- end -}}
    {{- if ge $endIdx 0 -}}
      {{- $i = add $endIdx 1 -}}
      {{- if and (lt $i $n) (eq (trimSuffix "\r" (trimSuffix "\n" (index $lines $i))) "") -}}
        {{- $i = add $i 1 -}}
      {{- end -}}
    {{- else -}}
      {{- $out = append $out $rawLine -}}
      {{- $i = add $i 1 -}}
    {{- end -}}
  {{- else if and (not $inFence) (regexMatch `^<!-- context7 -->[ \t]*$` $line) -}}
    {{- $endIdx := -1 -}}
    {{- $aborted := false -}}
    {{- $hasSig := false -}}
    {{- $lookFence := false -}}
    {{- $lookChar := "" -}}
    {{- $lookLen := 0 -}}
    {{- range $offset, $rawCand := slice $lines (add $i 1) -}}
      {{- if or (ge $endIdx 0) $aborted -}}{{- break -}}{{- end -}}
      {{- $cand := trimSuffix "\r" (trimSuffix "\n" $rawCand) -}}
      {{- $openLook := and (not $lookFence) (regexMatch "^ {0,3}(\\x60{3,}[^\\x60]*|~{3,}.*)$" $cand) -}}
      {{- if $openLook -}}
        {{- $tf := trim (regexFind "^ {0,3}(\\x60{3,}|~{3,})" $cand) -}}
        {{- $lookFence = true -}}
        {{- $lookChar = substr 0 1 $tf -}}
        {{- $lookLen = len $tf -}}
      {{- else if and $lookFence (regexMatch (printf "^ {0,3}%s{%d,}[ \t]*$" $lookChar $lookLen) $cand) -}}
        {{- $lookFence = false -}}
      {{- else if not $lookFence -}}
        {{- if regexMatch `^<!-- context7 -->[ \t]*$` $cand -}}
          {{- $endIdx = add (add $i 1) $offset -}}
        {{- else if regexMatch `^<!-- dotfiles global agent rules: begin -->[ \t]*$` $cand -}}
          {{- $aborted = true -}}
        {{- else if or (contains "Use Context7 MCP" $cand) (contains "resolve-library-id" $cand) (contains "query-docs" $cand) (regexMatch `\bctx7\b` $cand) -}}
          {{- $hasSig = true -}}
        {{- end -}}
      {{- end -}}
    {{- end -}}
    {{- if and (ge $endIdx 0) $hasSig (not $lookFence) -}}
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
{{- $res := join "" $out -}}
{{- if ne (trim $res) "" -}}
{{- $res -}}
{{- end -}}
