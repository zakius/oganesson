#!/usr/bin/env bash
# Publishes the newest Windows packages (./oganesson.py build --windows puts them
# in work/dl/windows/VERSION/) from their GitHub release, "v" and VERSION, which
# release.yml makes first: it must have the installer, the zip and the update with
# the same SHA-256 as here. WINDOWS_TARGET (HOST:SITE/www/windows, from the
# environment or the repository's .env, which Git ignores) is the folder of dubna's
# site at https://dubna.zakius.xyz/windows/, which holds no packages: there,
# redirects.conf, which dubna's site/server/nginx.conf includes, sends the
# unversioned names the install page links to, and this version's own names, to the
# release. SHA256SUMS covers the packages under both names, so `sha256sum -c` works
# on whichever was downloaded.
# The updater's feed, appcast.xml, offers the update from the release, with its
# ed25519 signature by WINDOWS_UPDATE_KEY, the private key windows/update-key.pem
# pairs with. SHA256SUMS.sig is that key's signature of SHA256SUMS, for a first download:
#   openssl pkeyutl -verify -pubin -inkey update-key.pem -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig
# work/dl/windows keeps the newest 3 (linux/pack.sh --prune).
# Usage: windows/publish.sh [VERSION_DIR]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd -P)"
dir="${1:-$(find "$root/work/dl/windows" -mindepth 1 -maxdepth 1 -type d -name '[0-9]*' | sort -V | tail -1)}"
[ -d "$dir" ] || { echo "publish.sh: no version folder to publish (${dir:-none in work/dl/windows})" >&2; exit 1; }
# shellcheck source=/dev/null
[ -f "$root/.env" ] && . "$root/.env"
target="${WINDOWS_TARGET:?set it in $root/.env, e.g. WINDOWS_TARGET=myserver:dubna/www/windows}"
key="${WINDOWS_UPDATE_KEY:?set it in $root/.env: the private key windows/update-key.pem pairs with}"
host="${target%%:*}"
path="${target#*:}"
site="${path%/www/windows}"
[ "$site" != "$path" ] || { echo "publish.sh: WINDOWS_TARGET must be dubna's site's www/windows" >&2; exit 1; }
zip="$(cd "$dir" && ls oganesson-*-windows-x64.zip)"
name="${zip%.zip}"
version="${name#oganesson-}"
version="${version%-windows-x64}"
installer="$name-installer.exe"
update="$name-update.exe"
for file in "$installer" "$update"; do
    [ -f "$dir/$file" ] || { echo "publish.sh: no $file in $dir" >&2; exit 1; }
done
# A key the browsers don't have would make them refuse every update.
cmp -s <(openssl pkey -in "$key" -pubout) "$root/windows/update-key.pem" ||
    { echo "publish.sh: $key isn't the private key of windows/update-key.pem" >&2; exit 1; }
sign() { openssl pkeyutl -sign -inkey "$key" -rawin -in "$1"; }

tag="v$(basename "$dir")"
release="https://github.com/$(cd "$root" && gh repo view --json nameWithOwner -q .nameWithOwner)/releases/download/$tag"
assets="$(cd "$root" && gh release view "$tag" --json assets -q '.assets[] | "\(.name) \(.digest)"')" ||
    { echo "publish.sh: no GitHub release $tag" >&2; exit 1; }
declare -A sha
for file in "$zip" "$installer" "$update"; do
    sha[$file]="$(sha256sum < "$dir/$file" | cut -d ' ' -f 1)"
    grep -qxF "$file sha256:${sha[$file]}" <<< "$assets" ||
        { echo "publish.sh: the GitHub release $tag has no $file with this file's SHA-256" >&2; exit 1; }
done
# Each name on the site, and the file in the release it stands for.
names=("$zip" "$zip" "$installer" "$installer" "$update" "$update"
    oganesson-windows-x64.zip "$zip" oganesson-windows-x64-installer.exe "$installer")

out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
# WinSparkle's appcast, as Helium's: the version is the one the browser reports.
cat > "$out/appcast.xml" <<EOF
<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
  <channel>
    <title>oganesson</title>
    <item>
      <title>$version</title>
      <sparkle:version>$version</sparkle:version>
      <sparkle:minimumSystemVersion>10.0</sparkle:minimumSystemVersion>
      <enclosure
        url="$release/$update"
        sparkle:os="windows-x64"
        sparkle:edSignature="$(sign "$dir/$update" | base64 -w0)"
        length="$(stat -c %s "$dir/$update")"
        type="application/octet-stream"/>
    </item>
  </channel>
</rss>
EOF
for ((i = 0; i < ${#names[@]}; i += 2)); do
    printf 'location = /windows/%s { return 302 %s/%s; }\n' "${names[i]}" "$release" "${names[i + 1]}"
    printf '%s  %s\n' "${sha[${names[i + 1]}]}" "${names[i]}" >> "$out/SHA256SUMS"
done > "$out/redirects.conf"
sign "$out/SHA256SUMS" > "$out/SHA256SUMS.sig"
cat "$out/SHA256SUMS"

ssh "$host" mkdir -p "$path"
rsync --chmod=644 "$out/redirects.conf" "$target/"
ssh "$host" "cd $site && docker compose exec -T site nginx -s reload"
# The install page links to the site's names, so they must redirect before the packages go. The
# query string gets past Cloudflare's cache, which can hold the name's earlier answer.
link="$(curl -sS -o /dev/null -w '%{redirect_url}' "https://dubna.zakius.xyz/windows/oganesson-windows-x64-installer.exe?$tag")"
[ "$link" = "$release/$installer" ] || { echo "publish.sh: the site's installer link goes to '$link', not the" \
    "GitHub release: has the server dubna's site/server/nginx.conf, which includes windows/redirects.conf?" >&2; exit 1; }
rsync -a "$root/windows/update-key.pem" "$target/"
# The feed after the redirects, so it never offers what the site can't give.
rsync --chmod=644 "$out/SHA256SUMS" "$out/SHA256SUMS.sig" "$out/appcast.xml" "$target/"
ssh "$host" "rm -f $path/oganesson-*.exe $path/oganesson-*.zip"
"$root/linux/pack.sh" --prune "$root/work/dl/windows" "$(basename "$dir")"
