#!/usr/bin/env bash
# Publishes DL's version folders (linux/pack.sh keeps the newest 3) as a signed
# apt repository (deb/, flat and the suite stable) and dnf repository (rpm/) at
# https://REPO_DOMAIN, with the AppStream catalog that software centers list them from.
# The server holds only the metadata: its nginx (linux/package/repo-nginx.conf)
# sends every .deb and .rpm download to the same file in the GitHub release "v"
# and the folder's name, where release.yml puts it first. So nothing is published
# unless each release has its files with the same SHA-256. linux/package/repo-build.sh
# makes the metadata here, from the files, and it is signed here; then it goes to
# REPO_TARGET (HOST:DIR), as DIR/www, served by linux/package/repo-compose.yaml.
# Machines set up with docs/packages.md update from it with their normal system
# updates.
# REPO_DOMAIN and REPO_TARGET come from the environment or from
# ~/.local/share/oganesson-repo/repo.env. The signing key lives only in
# GNUPGHOME (default ~/.local/share/oganesson-repo/gnupg).
# Usage: linux/publish-repo.sh [DL]   (default: work/dl)
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd -P)"
dl="$(realpath "${1:-$root/work/dl}")"
config="$HOME/.local/share/oganesson-repo"
if [ -f "$config/repo.env" ]; then
    # shellcheck source=/dev/null
    . "$config/repo.env"
fi
: "${REPO_DOMAIN:?set it in $config/repo.env, e.g. packages.example.org}"
target="${REPO_TARGET:?set it in $config/repo.env, e.g. myserver:pkgrepo}"
host="${target%%:*}"
dir="${target#*:}"
export GNUPGHOME="${GNUPGHOME:-$config/gnupg}"
key="$(gpg --list-secret-keys --with-colons 'oganesson packages' | awk -F: '/^fpr/ { print $10; exit }')"
[ -n "$key" ] || { echo "publish-repo.sh: no signing key in $GNUPGHOME" >&2; exit 1; }
github="$(cd "$root" && gh repo view --json nameWithOwner -q .nameWithOwner)"

# Without keepalives the cloud network can drop an idle connection, as while
# docker compose pulls the nginx image, and ssh waits on it forever.
keepalive=(-o ServerAliveInterval=15 -o ServerAliveCountMax=8)

work="$root/work/repo"
rm -rf "$work"
mkdir -p "$work/src" "$work/tools" "$work/nginx"
for version in "$dl"/[0-9]*-1.[0-9]*/; do
    case "$version" in *.part/) continue ;; esac
    name="$(basename "$version")"
    chromium="${name%%-*}"
    mkdir "$work/src/$name"
    ln "$version"oganesson_*.deb "$version"oganesson-*.rpm "$work/src/$name/"
    assets="$(cd "$root" && gh release view "v$name" --json assets -q '.assets[] | "\(.name) \(.digest)"')" ||
        { echo "publish-repo.sh: no GitHub release v$name" >&2; exit 1; }
    for file in "$work/src/$name"/*; do
        file="$(basename "$file")"
        # The names repo-nginx.conf makes from the repository's names for them.
        case "$file" in
            "oganesson-$chromium-x86-64-v2.x86_64.rpm" | "oganesson_$chromium-x86-64-v2_amd64.deb") ;;
            *) echo "publish-repo.sh: linux/package/repo-nginx.conf doesn't redirect to $file" >&2; exit 1 ;;
        esac
        grep -qxF "$file sha256:$(sha256sum < "$version$file" | cut -d ' ' -f 1)" <<< "$assets" ||
            { echo "publish-repo.sh: the GitHub release v$name has no $file with this file's SHA-256" >&2; exit 1; }
    done
done
cp -a "$root/linux/package/." "$work/tools/"
gpg --armor --export "$key" > "$work/tools/oganesson.asc"
sed "s|@GITHUB@|$github|g" "$root/linux/package/repo-nginx.conf" > "$work/nginx/default.conf"
cat > "$work/tools/oganesson.repo" <<REPO
[oganesson]
name=oganesson
baseurl=https://$REPO_DOMAIN/rpm
enabled=1
# linux/pack.sh signs the packages, and the signed repodata carries their checksums.
gpgcheck=1
repo_gpgcheck=1
gpgkey=https://$REPO_DOMAIN/oganesson.asc
# dnf keeps metadata for 48 hours by default; builds come out several times a day.
metadata_expire=1h
REPO
bash "$root/linux/package/repo-build.sh" "$work"
next="$work/next"
gpg --batch --yes -u "$key" --clearsign -o "$next/deb/InRelease" "$next/deb/Release"
gpg --batch --yes -u "$key" -abs -o "$next/deb/Release.gpg" "$next/deb/Release"
gpg --batch --yes -u "$key" --clearsign -o "$next/deb/dists/stable/InRelease" "$next/deb/dists/stable/Release"
gpg --batch --yes -u "$key" -abs -o "$next/deb/dists/stable/Release.gpg" "$next/deb/dists/stable/Release"
gpg --batch --yes -u "$key" --detach-sign --armor -o "$next/rpm/repodata/repomd.xml.asc" "$next/rpm/repodata/repomd.xml"

# The redirects first, then the metadata all at once, with the old metadata and any
# package the server still had deleted last.
ssh "${keepalive[@]}" "$host" mkdir -p "$dir/www"
rsync -a --delete -e "ssh ${keepalive[*]}" "$work/nginx" "$target/"
rsync -a -e "ssh ${keepalive[*]}" "$root/linux/package/repo-compose.yaml" "$target/compose.yaml"
ssh "${keepalive[@]}" "$host" "cd $dir && echo REPO_DOMAIN=$REPO_DOMAIN > .env &&
    docker compose up -d --quiet-pull && docker compose exec -T packages nginx -s reload"
rsync -a --delete-after --delay-updates --delete-excluded --exclude='*.deb' --exclude='*.rpm' \
    -e "ssh ${keepalive[*]}" "$next/" "$target/www/"
(cd "$next/deb" && ls ./*.deb)
