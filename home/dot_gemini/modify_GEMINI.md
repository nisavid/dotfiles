{{- /* chezmoi:modify-template */ -}}
{{- /*
  Antigravity global rules now live under ~/.gemini/config/rules/*.md.
  This modifier strips the retired dotfiles managed block and the retired
  Context7 block from ~/.gemini/GEMINI.md while preserving any foreign user
  content byte-for-byte (including fenced code examples and stray marker
  lines). When nothing non-whitespace remains, empty output removes the file
  cleanly; on fresh hosts where the file does not exist, empty stdin produces
  empty output and creates nothing.
*/ -}}
{{- $s := .chezmoi.stdin -}}
{{- $s = replaceAllRegex `(?ms)^<!-- dotfiles global agent rules: begin -->[ \t]*\r?\n.*?^<!-- dotfiles global agent rules: end -->[ \t]*(?:\r?\n|\z)(?:\r?\n)?` "" $s -}}
{{- $lines := regexSplit `\n` $s -1 -}}
{{- $out := list -}}
{{- $inFence := false -}}
{{- $fenceChar := "" -}}
{{- $fenceLen := 0 -}}
{{- $i := 0 -}}
{{- $n := len $lines -}}
{{- range $_ := $lines -}}
  {{- if ge $i $n -}}{{- break -}}{{- end -}}
  {{- $rawLine := index $lines $i -}}
  {{- $line := trimSuffix "\r" $rawLine -}}
  {{- $fenceMatch := regexFind "^ {0,3}(\\x60{3,}|~{3,})" $line -}}
  {{- if and (not $inFence) (ne $fenceMatch "") -}}
    {{- $trimmedFence := trimPrefix (regexFind `^ {0,3}` $fenceMatch) $fenceMatch -}}
    {{- $inFence = true -}}
    {{- $fenceChar = substr 0 1 $trimmedFence -}}
    {{- $fenceLen = len $trimmedFence -}}
    {{- $out = append $out $rawLine -}}
    {{- $i = add $i 1 -}}
  {{- else if and $inFence (regexMatch (printf `^ {0,3}%s{%d,}[ \t]*$` $fenceChar $fenceLen) $line) -}}
    {{- $inFence = false -}}
    {{- $out = append $out $rawLine -}}
    {{- $i = add $i 1 -}}
  {{- else if and (not $inFence) (regexMatch `^<!-- context7 -->[ \t]*$` $line) -}}
    {{- $endIdx := -1 -}}
    {{- $hasSig := false -}}
    {{- $j := add $i 1 -}}
    {{- range $_ := (slice $lines (add $i 1)) -}}
      {{- if ge $endIdx 0 -}}{{- break -}}{{- end -}}
      {{- $cand := trimSuffix "\r" (index $lines $j) -}}
      {{- if regexMatch `^<!-- context7 -->[ \t]*$` $cand -}}
        {{- $endIdx = $j -}}
      {{- else -}}
        {{- if or (contains "resolve-library-id" $cand) (contains "query-docs" $cand) (contains "ctx7" $cand) (contains "Context7 MCP" $cand) -}}
          {{- $hasSig = true -}}
        {{- end -}}
        {{- $j = add $j 1 -}}
      {{- end -}}
    {{- end -}}
    {{- if and (ge $endIdx 0) $hasSig -}}
      {{- $i = add $endIdx 1 -}}
      {{- if and (lt (add $i 1) $n) (eq (trimSuffix "\r" (index $lines $i)) "") -}}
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
{{- $res := join "\n" $out -}}
{{- if ne (trim $res) "" -}}
{{- $res -}}
{{- end -}}
