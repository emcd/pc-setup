#!/bin/sh
# Fragment: harness-antigravity — verified Antigravity CLI binary into
# /usr/local/bin.
#
# Inputs (env): TARGETARCH (arm64|amd64), AGY_VERSION, AGY_BUILD,
# AGY_SHA256_ARM64, AGY_SHA256_AMD64. Needs curl + tar in image.
#
# The tarball URL carries a per-release build number that cannot be
# reconstructed from the version alone, so pins carry AGY_BUILD and the
# manifest discovery (scripts/refresh-images discover_antigravity)
# resolves it. Hashes below cover the EXTRACTED binary, not the
# tarball: the tarball is manifest-pinned at fetch time, and the bytes
# that land in the image are verified before install. The upstream
# `agy install` shell-profile step is deliberately skipped: seats own
# PATH already, and the image must not rewrite shell startup files.
set -eu
: "${TARGETARCH:?harness-antigravity requires TARGETARCH}"
: "${AGY_VERSION:?harness-antigravity requires AGY_VERSION}"
: "${AGY_BUILD:?harness-antigravity requires AGY_BUILD}"
case "${TARGETARCH}" in
    arm64) agy_dir=linux-arm; agy_file=cli_linux_arm64.tar.gz; agy_sha="${AGY_SHA256_ARM64:?harness-antigravity requires AGY_SHA256_ARM64}" ;;
    amd64) agy_dir=linux-x64; agy_file=cli_linux_x64.tar.gz; agy_sha="${AGY_SHA256_AMD64:?harness-antigravity requires AGY_SHA256_AMD64}" ;;
    *) echo "error: unsupported TARGETARCH=${TARGETARCH}" >&2; exit 1 ;;
esac
curl --fail --location --show-error --silent --output /tmp/agy.tar.gz \
    "https://storage.googleapis.com/antigravity-public/antigravity-cli/${AGY_VERSION}-${AGY_BUILD}/${agy_dir}/${agy_file}"
mkdir --parents /tmp/harness-fetch
tar --extract --gzip --file /tmp/agy.tar.gz --directory /tmp/harness-fetch
echo "${agy_sha}  /tmp/harness-fetch/antigravity" | sha256sum --check --strict
install --mode=0755 /tmp/harness-fetch/antigravity /usr/local/bin/agy
rm -rf /tmp/agy.tar.gz /tmp/harness-fetch
