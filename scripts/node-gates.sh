#!/bin/sh
# WHAT: The Node pre-push gates. `node-gates.sh tests` runs each package's
#       tests, `node-gates.sh types` type-checks each package. lefthook's
#       tests-node and typecheck-node jobs call it from the repo root.
# WHY:  The gates looked only at a root package.json, so a repo whose app
#       lives in a subdirectory (income-investor-suite/) got
#       "(no package.json — skipping)" and a green push with nothing run.
#       This script examines every tracked package.json instead, and it
#       states what it examined. A failed listing or an unreadable name is
#       UNKNOWN, never "no packages". The discovery is written once here so
#       the two gates cannot drift apart on which packages exist.
#
# POSIX sh: lefthook runs jobs with sh (bash in posix mode on macOS, often
# dash on Linux). Change folder: docs/changes/2026-11-27-node-gates-nested-app/.

# Not -e: one package failing is recorded and the rest still run.
set -u

mode=${1:-}
case "$mode" in
  tests|types) ;;
  *) echo "usage: node-gates.sh tests|types" >&2; exit 2 ;;
esac

NL='
'
PLACEHOLDER='echo "Error: no test specified" && exit 1'

# One read of a package.json, as key=value lines the shell can case on. Exit 3
# means it could not be parsed. `--` keeps a path like -dash/package.json from
# being read as a node option. Newlines inside a script value are flattened:
# the values are only displayed and tested for emptiness or the placeholder;
# npm runs the real script text.
pkg_info() {  # pkg_info <dir>
  node -e '
    let p;
    try { p = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8")); }
    catch (e) { process.exit(3); }
    const s = (p && p.scripts) || {};
    const str = (v) => (typeof v === "string" ? v.replace(/\n/g, " ") : "");
    const w = p && p.workspaces;
    const ws = Array.isArray(w) ? w.length > 0
      : !!(w && Array.isArray(w.packages) && w.packages.length > 0);
    const n = (o) => (o && typeof o === "object" ? Object.keys(o).length : 0);
    const deps = n(p && p.dependencies) + n(p && p.devDependencies) > 0;
    process.stdout.write([
      "test=" + str(s.test),
      "test_run=" + str(s["test:run"]),
      "typecheck=" + str(s.typecheck),
      "workspaces=" + (ws ? "yes" : ""),
      "deps=" + (deps ? "yes" : ""),
    ].join("\n"));
  ' -- "$1/package.json"
}

# Sets f_test, f_test_run, f_typecheck, f_workspaces, f_deps from pkg_info.
read_info() {  # read_info <info>
  info_nl="$NL$1$NL"
  field test;       f_test=$_v
  field test_run;   f_test_run=$_v
  field typecheck;  f_typecheck=$_v
  field workspaces; f_workspaces=$_v
  field deps;       f_deps=$_v
}

# Sets _v to the value of "<key>=" in $info_nl, or "" when the key is absent.
# Each key starts a line and no value holds a newline (pkg_info flattens them),
# so the newline-anchored match cannot land inside another key's value. Lists in
# this script are walked by parameter expansion, never by changing the shell's
# field separator: Semgrep's ifs-tampering rule blocks any such assignment
# (change 2026-11-28-node-gates-no-ifs).
field() {  # field <key>
  case "$info_nl" in
    *"$NL$1="*) _v=${info_nl#*"$NL$1="}; _v=${_v%%"$NL"*} ;;
    *) _v="" ;;
  esac
}

# True when this mode has a command to run for the package just read.
has_job_script() {
  if [ "$mode" = tests ]; then
    [ -n "$f_test_run" ] || { [ -n "$f_test" ] && [ "$f_test" != "$PLACEHOLDER" ]; }
  else
    [ -n "$f_typecheck" ]
  fi
}

# Dependencies count as installed with a node_modules in the package, or in a
# workspaces root above it (npm hoists members' installs there).
installed() {  # installed <dir>; run from the repo root
  [ -d "$1/node_modules" ] && return 0
  d=$1
  while [ "$d" != "." ]; do
    case "$d" in */*) d=${d%/*} ;; *) d=. ;; esac
    if [ -d "$d/node_modules" ] && [ -f "$d/package.json" ]; then
      info=$(pkg_info "$d") || continue
      read_info "$info"
      [ "$f_workspaces" = yes ] && return 0
    fi
  done
  return 1
}

# One package, run in a subshell from the repo root with stdin from /dev/null.
run_package() {  # run_package <dir>
  dir=$1
  p="  [$dir]"
  if [ ! -f "$dir/package.json" ]; then
    # Listed by git but absent from the working tree: a sparse checkout or an
    # unstaged deletion. Nothing here can be run.
    echo "$p (package.json not in the working tree — skipping)"
    return 0
  fi
  # tests needs node AND npm (the parse and the runner); types needs only node,
  # since its local-tsc arm runs a binary directly.
  if ! command -v node >/dev/null 2>&1; then
    echo "$p (node not installed — skipping)"
    return 0
  fi
  if [ "$mode" = tests ] && ! command -v npm >/dev/null 2>&1; then
    echo "$p (node/npm not installed — skipping)"
    return 0
  fi
  if ! info=$(pkg_info "$dir"); then
    # A file that cannot be read is not the same fact as "there are no tests".
    if [ "$mode" = tests ]; then
      echo "$p package.json could not be parsed. This is NOT 'no tests' — see the error below." >&2
    else
      echo "$p package.json could not be parsed. This is NOT 'no typecheck script' — see the error below." >&2
    fi
    node -e 'JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"))' -- "$dir/package.json" >/dev/null
    return 1
  fi
  read_info "$info"
  deps=$f_deps; test_script=$f_test; run_script=$f_test_run; tc_script=$f_typecheck

  if [ "$mode" = tests ]; then
    if [ -n "$run_script" ]; then
      # test:run first: a bare `vitest` test script starts watch mode outside CI.
      cmd="run test:run"; shown="npm run test:run — $run_script"
    elif [ -z "$test_script" ]; then
      echo "$p (package.json declares no test script — skipping)"; return 0
    elif [ "$test_script" = "$PLACEHOLDER" ]; then
      # `npm init`'s placeholder, matched EXACTLY: a real suite whose command
      # merely contains the phrase still runs.
      echo "$p (package.json carries npm's placeholder test script — skipping)"; return 0
    else
      cmd="test"; shown="npm test — $test_script"
    fi
    if [ "$deps" = yes ] && ! installed "$dir"; then
      echo "$p (dependencies not installed — run npm ci; skipping)"; return 0
    fi
    echo "$p using: $shown"
    # CI=1 so vitest and jest run once instead of watching.
    # shellcheck disable=SC2086  # $cmd is "test" or "run test:run", split on purpose.
    (cd "./$dir" && CI=1 npm $cmd)
    return
  fi

  # types. A declared typecheck script is the repo's own definition of
  # "typecheck" and wins; it needs npm, and npm's absence is a named skip, not
  # a fall-through to a weaker local-tsc check.
  if [ -n "$tc_script" ]; then
    if ! command -v npm >/dev/null 2>&1; then
      echo "$p (typecheck script declared but npm is not installed — skipping)"; return 0
    fi
    if [ "$deps" = yes ] && ! installed "$dir"; then
      echo "$p (dependencies not installed — run npm ci; skipping)"; return 0
    fi
    echo "$p using: npm run typecheck — $tc_script"
    (cd "./$dir" && CI=1 npm run typecheck)
    return
  fi
  if [ ! -f "$dir/tsconfig.json" ]; then
    echo "$p (no typecheck script and no tsconfig.json — skipping)"; return 0
  fi
  # No npx fallback, deliberately: npx downloads a missing package, which turns
  # a git hook into a network install.
  # The package's own compiler, else one hoisted to a workspaces root above it
  # (npm installs members' tools there). It always runs from the package's own
  # directory, against the package's own tsconfig.
  if [ -x "$dir/node_modules/.bin/tsc" ]; then
    tsc="$PWD/$dir/node_modules/.bin/tsc"; tsc_shown="node_modules/.bin/tsc"
  else
    tsc=""; d=$dir
    while [ "$d" != "." ]; do
      case "$d" in */*) d=${d%/*} ;; *) d=. ;; esac
      if [ -x "$d/node_modules/.bin/tsc" ] && [ -f "$d/package.json" ] && info=$(pkg_info "$d"); then
        read_info "$info"
        if [ "$f_workspaces" = yes ]; then
          tsc="$PWD/$d/node_modules/.bin/tsc"; tsc_shown="$d/node_modules/.bin/tsc (workspaces root)"
          break
        fi
      fi
    done
    if [ -z "$tsc" ]; then
      echo "$p (tsconfig.json present but typescript is not installed locally — run npm ci; skipping)"
      return 0
    fi
  fi
  (
    cd "./$dir" || exit 1
    # Solution-style config ("files": [] plus "references"): plain --noEmit
    # checks nothing (exit 0 with a type error, TypeScript 5.9.3), so build mode
    # checks the references. --showConfig resolves the config as tsc does
    # (comments, extends) and omits `files` exactly when the config lists none.
    # An `include` config that references a composite project keeps plain
    # --noEmit: build mode would reject it (TS6310). Build mode may write a
    # .tsbuildinfo even with --noEmit; accepted, as the repo's own `tsc -b` does.
    if ! tc_config=$("$tsc" --showConfig); then
      echo "$p tsc --showConfig failed, so the tsconfig shape is UNKNOWN — see the error above" >&2
      exit 1
    fi
    if ! shape=$(printf '%s' "$tc_config" | node -e '
      let d = "";
      process.stdin.on("data", (c) => { d += c; }).on("end", () => {
        const c = JSON.parse(d);
        const refs = Array.isArray(c.references) && c.references.length > 0;
        process.stdout.write(refs && !("files" in c) ? "build" : "plain");
      });'); then
      echo "$p tsc --showConfig printed something that is not JSON, so the tsconfig shape is UNKNOWN" >&2
      exit 1
    fi
    version=$("$tsc" --version)
    if [ "$shape" = build ]; then
      echo "$p using: $tsc_shown -b --noEmit ($version; solution-style tsconfig)"
      "$tsc" -b --noEmit
    else
      echo "$p using: $tsc_shown --noEmit ($version)"
      "$tsc" --noEmit
    fi
  )
}

# --- Discovery -------------------------------------------------------------
# Tracked files only, so build output and vendored trees are never run.
# Git quotes any name holding a control character, `"` or `\` whatever
# core.quotePath says; quotePath=false keeps non-ASCII names readable. A quoted
# name stops the gate: splitting or skipping it would hide a package.
if ! pkg_list=$(git -c core.quotePath=false ls-files -- 'package.json' '*/package.json'); then
  echo "  could not list tracked package.json files (git ls-files failed) — coverage is UNKNOWN" >&2
  exit 1
fi

# Each list below is newline-terminated and walked one line at a time.
dirs=""
has_root=0
rest="$pkg_list$NL"
while [ -n "$rest" ]; do
  f=${rest%%"$NL"*}
  rest=${rest#*"$NL"}
  case "$f" in
    "") continue ;;
    # The third pattern is a quoted top-level path; */node_modules/* already
    # matches a quoted nested one.
    node_modules/*|*/node_modules/*|'"node_modules/'*) continue ;;
    '"'*)
      # printf, not echo: sh's echo would expand the \n that git wrote.
      printf '  git quoted a tracked package.json path (%s) — rename it; coverage is UNKNOWN\n' "$f" >&2
      exit 1 ;;
    package.json) has_root=1; dirs="$dirs.$NL" ;;
    *) dirs="$dirs${f%/package.json}$NL" ;;
  esac
done

if [ -z "$dirs" ]; then
  echo "  (no package.json — skipping)"
  exit 0
fi

# A workspaces root that declares this gate's script runs alone: that script
# is taken to cover the members. Without the script, every package runs, or
# the members would go unexamined.
if [ "$has_root" -eq 1 ] && [ -f package.json ] && command -v node >/dev/null 2>&1 &&
   root_info=$(pkg_info .); then
  read_info "$root_info"
  if [ "$f_workspaces" = yes ] && has_job_script; then
    dirs=".$NL"
  fi
fi

# --- Run every package -------------------------------------------------------
run=0
failed=0
first_rc=0
rest=$dirs
while [ -n "$rest" ]; do
  dir=${rest%%"$NL"*}
  rest=${rest#*"$NL"}
  [ -n "$dir" ] || continue
  run=$((run + 1))
  # A subshell per package confines its cd and its exit. stdin is /dev/null so
  # no package command can read the hook's input.
  ( run_package "$dir" ) </dev/null && rc=0 || rc=$?
  if [ "$rc" -ne 0 ]; then
    failed=$((failed + 1))
    [ "$first_rc" -ne 0 ] || first_rc=$rc
  fi
done

echo "  node packages: $run run, $failed failed"
exit "$first_rc"
