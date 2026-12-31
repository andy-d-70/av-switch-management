#!/usr/bin/env bash
# Compiles the SNMP reader (Go) from the source in tools/snmpreader into bin/, with the licence texts of what is in
# it. install.sh calls this. Nothing compiled is downloaded from us: Go comes from the distribution (--install-go
# installs it with apt), the library source is checked against go.sum and Go's checksum database.
# Another compiler than the one found: GO=/path/to/go tools/build_reader.sh
set -euo pipefail
app=${APP_DIR_OVERRIDE:-$(cd -- "$(dirname -- "$0")/.." && pwd)}
src=$app/tools/snmpreader
out=$app/bin
bin=$out/snmp-reader
NEED_DISK_MB=1000      # compiler cache of one build, deleted afterwards
NEED_MEM_MB=400        # free memory and swap
fail() { echo "SNMP reader not built: $*" >&2; exit 1; }

[[ -f $src/go.mod && -f $src/go.sum && -f $src/main.go ]] || fail "the source in $src is not complete"
need=$(awk '$1 == "go" {print $2; exit}' "$src/go.mod")
[[ $need =~ ^1\.[0-9]+(\.[0-9]+)?$ ]] || fail "no Go version in $src/go.mod"

enough() { [[ $(printf '%s\n%s\n' "$need" "$1" | sort -V | head -n1) == "$need" ]]; }
version_of() { GOTOOLCHAIN=local GOENV=off "$1" env GOVERSION 2>/dev/null | sed 's/^go//; s/[- ].*//'; }
find_go() {
    local candidate
    for candidate in ${GO:+"$GO"} $(ls -d ${GO_ROOTS:-/usr/lib/go-*}/bin/go 2>/dev/null | sort -rV) ${GO:-$(command -v go || true)}; do
        if enough "$(version_of "$candidate")"; then echo "$candidate"; return 0; fi
        [[ -z ${GO-} ]] || return 1       # asked for this one only
    done
    return 1
}
install_go() {             # the newest versioned Go package of the distribution that is new enough
    local package version
    for package in $(apt-cache --names-only search '^golang-1\.[0-9]+-go$' | awk '{print $1}' | sort -rV); do
        version=${package#golang-}
        enough "${version%-go}.999" || continue
        echo "installing $package from the distribution"
        apt-get install -y -q --no-install-recommends "$package" && return 0
    done
    return 1
}

if ! go=$(find_go); then
    [[ ${1-} == --install-go ]] || fail "Go $need or newer is needed; run: sudo $app/tools/build_reader.sh --install-go"
    install_go || true
    go=$(find_go) || { rm -f "$bin"; fail "this distribution offers no Go $need or newer"; }
fi

# rebuilt only when the source or the compiler changed (also a security update of the distribution's Go)
stamp=$({ version_of "$go"; dpkg-query -W 'golang-*-src' 2>/dev/null || true
          cd "$src" && sha256sum go.mod go.sum $(ls -- *.go | grep -v '_test\.go$'); } | sha256sum | cut -d' ' -f1)
if [[ -x $bin && $(cat "$bin.stamp" 2>/dev/null || true) == "$stamp" ]]; then
    echo "up to date: $bin"
    exit 0
fi
rm -f "$bin" "$bin.stamp"      # a reader of other source is not used, should the build fail

tmp=${TMP_BUILD:-/var/tmp}     # on disk: /tmp is often memory
free=$(df -Pm "$tmp" | awk 'NR == 2 {print $4}')
((free >= NEED_DISK_MB)) || fail "$NEED_DISK_MB MB free are needed in $tmp, there are $free MB"
memory=$(awk '/^(MemAvailable|SwapFree):/ {kb += $2} END {print int(kb / 1024)}' /proc/meminfo)
((memory >= NEED_MEM_MB)) || fail "$NEED_MEM_MB MB of free memory or swap are needed, there are $memory MB"

work=$(mktemp -d "$tmp/avsms-reader.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
# an environment of its own: nothing of the caller's Go settings, only the proxy; no toolchain download
keep=()
for name in http_proxy https_proxy no_proxy HTTP_PROXY HTTPS_PROXY NO_PROXY; do
    [[ -z ${!name-} ]] || keep+=("$name=${!name}")
done
run_go() {
    (cd "$src" && env -i PATH=/usr/bin:/bin HOME="$work" GOPATH="$work/path" GOCACHE="$work/cache" GOENV=off GOWORK=off \
        GOTOOLCHAIN=local CGO_ENABLED=0 GOFLAGS='-mod=readonly -modcacherw' ${keep[@]+"${keep[@]}"} nice -n 10 "$go" "$@")
}
echo "compiling with Go $(version_of "$go") (a few minutes on a small machine)"
run_go mod download || fail "the library source could not be fetched (network or proxy?)"
run_go mod verify || fail "the library source does not match go.sum"
run_go build -trimpath -ldflags='-s -w' -o "$work/snmp-reader" . || fail "the compiler reported an error"

mkdir -p "$out"
install -m 644 "$(run_go list -m -f '{{.Dir}}' github.com/gosnmp/gosnmp)/LICENSE" "$out/LICENSE-gosnmp.txt"
goroot=$(run_go env GOROOT)
licence=$goroot/LICENSE
[[ -f $licence ]] || licence=/usr/share/doc/golang-$(version_of "$go" | cut -d. -f1,2)-go/copyright   # Debian's place
[[ ! -f $licence ]] || install -m 644 "$licence" "$out/LICENSE-go.txt"
install -m 755 "$work/snmp-reader" "$bin"
echo "$stamp" >"$bin.stamp"
echo "built $bin"
