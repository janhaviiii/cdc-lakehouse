#!/usr/bin/env bash
# Print a JAVA_HOME with Java 17 or 21 (Spark 4.0 supports these two).
for cand in "${JAVA_HOME:-}" "$(dirname "$(dirname "$(readlink -f "$(command -v java)" 2>/dev/null)")" 2>/dev/null)" \
            "$HOME"/.local/share/mise/installs/java/*21* "$HOME"/.local/share/mise/installs/java/*17* \
            /usr/lib/jvm/*21* /usr/lib/jvm/*17* "$HOME"/.sdkman/candidates/java/21* "$HOME"/.sdkman/candidates/java/17*; do
  [[ -n "$cand" && -x "$cand/bin/java" ]] || continue
  v=$("$cand/bin/java" -version 2>&1 | head -1 | sed -E 's/.*version "([0-9]+).*/\1/')
  if [[ "$v" == "17" || "$v" == "21" ]]; then echo "$cand"; exit 0; fi
done
echo "No Java 17 or 21 found. Install one (for example Temurin 21) and set JAVA_HOME." >&2
exit 1
