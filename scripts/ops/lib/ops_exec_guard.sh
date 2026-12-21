#!/usr/bin/env bash
# Test PATH must be POSIX, verified fake, and use a non-production host.
ops_prepend_test_bin_dir() {
    local dir="$1"
    if [[ "$dir" =~ ^[A-Za-z]: || "$dir" == *\\* ]]; then
        command -v cygpath >/dev/null 2>&1 || return 1
        dir=$(cygpath -u "$dir") || return 1
    fi
    [[ "$dir" == /* && "$dir" != *:* && -d "$dir" ]] || return 1
    export PATH="$dir:$PATH"
    hash -r
}
ops_assert_fake_ssh() {
    local expected resolved
    expected=$(cd "$1" && pwd -P) || return 1
    resolved=$(command -v ssh) || return 1
    [[ "$resolved" == /* && -f "$resolved" ]] || return 1
    local parent
    parent=$(cd "$(dirname "$resolved")" && pwd -P) || return 1
    [[ "$parent" == "$expected" && "$resolved" != /usr/bin/ssh && "$resolved" != /bin/ssh ]] || return 1
    [[ ! -L "$resolved" ]] || return 1
}
ops_assert_non_prod_host() {
    local host="${1,,}" prod="${PROD_SSH_HOST:-}"
    prod="${prod,,}"
    host="${host%.}"
    if [[ "${CAT_OPS_TEST_MODE:-}" == 1 ]]; then
        [[ "$host" != cat-prod && "$host" != yhpapa.iptime.org && "$host" != "${prod}" ]] || return 1
    fi
}
