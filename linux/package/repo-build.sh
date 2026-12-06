#!/usr/bin/env bash
# Runs on the build machine for linux/publish-repo.sh, in DIR (its work/repo):
# stages the repository of the packages in src/<version>/ in next/, with
# unsigned metadata, made in the packager images.
set -euo pipefail
cd "$1"
for format in deb rpm; do
    docker build -q -t "oganesson-$format-packager" -f "tools/$format.Dockerfile" tools > /dev/null
done
packager() {  # <docker run args>...
    docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD/next:/repo" \
        -v "$PWD/appstream:/appstream" "$@"
}

rm -rf next appstream
mkdir -p next/deb next/rpm appstream
cp tools/oganesson.asc tools/oganesson.repo next/
# Every build's packages have the same file names, so the copies get the
# version folder's name.
for dir in src/*/; do
    version="$(basename "$dir")"
    ln "$dir"*.deb "next/deb/oganesson_${version}_amd64.deb"
    ln "$dir"*.rpm "next/rpm/oganesson-$version.x86_64.rpm"
done
newest="$(ls src | sort -V | tail -n 1)"

# The AppStream catalog that Discover and GNOME Software list oganesson from:
# appstreamcli compose reads the metainfo, .desktop file and icon in the newest
# .rpm (the .deb has the same ones). compose leaves out the catalog's origin,
# the folder the software center keeps its icons in, which has to be the dnf
# repository's id, [oganesson] in oganesson.repo.
packager -w /appstream oganesson-rpm-packager bash -c '
    set -e
    mkdir tree
    rpm2cpio "/repo/rpm/oganesson-$1.x86_64.rpm" | cpio -idm --quiet -D tree "./usr/share/*"
    # A broken component (an icon that does not load, say) is left out, and
    # the packages are published without it.
    appstreamcli compose --no-net --origin=oganesson --data-dir=. --icons-dir=icons tree ||
        echo "repo-build.sh: oganesson was left out of the AppStream catalog" >&2
    zcat oganesson.xml.gz |
        sed "s|^<components version=\"1.0\">$|<components version=\"1.0\" origin=\"oganesson\">|" \
        > appstream.xml
    appstreamcli convert appstream.xml Components-amd64.yml' bash "$newest"

# dnf: the catalog and its icons go into repodata, where the appstream plugin
# of dnf5 (which PackageKit turns on) installs them for the software center.
packager -w /appstream oganesson-rpm-packager bash -c '
    set -e
    createrepo_c --quiet /repo/rpm
    tar -cf appstream-icons.tar -C icons .
    modifyrepo_c --compress-type=gz --mdtype=appstream appstream.xml /repo/rpm/repodata
    modifyrepo_c --compress-type=gz --mdtype=appstream-icons appstream-icons.tar \
        /repo/rpm/repodata'

# apt: the flat repository ("deb [signed-by=...] https://REPO_DOMAIN/deb ./")
# for the machines set up with it, and the same packages as the suite stable
# ("... /deb stable main"), which carries the catalog in dep11/. apt fetches a
# dep11 file's .gz only when Release lists the file itself too, so both stay.
packager -w /repo/deb oganesson-deb-packager bash -c '
    set -e
    apt-ftparchive packages . > Packages
    gzip -9k Packages
    apt-ftparchive -o APT::FTPArchive::Release::Origin=oganesson \
        -o APT::FTPArchive::Release::Label=oganesson release . > Release
    main=dists/stable/main
    mkdir -p $main/binary-amd64 $main/dep11
    cp Packages Packages.gz $main/binary-amd64/
    cp /appstream/Components-amd64.yml $main/dep11/
    gzip -9k $main/dep11/Components-amd64.yml
    for dir in /appstream/icons/*/; do
        size="$(basename "$dir")"
        tar -cf "$main/dep11/icons-$size.tar" -C "$dir" .
        gzip -9k "$main/dep11/icons-$size.tar"
    done
    apt-ftparchive -o APT::FTPArchive::Release::Origin=oganesson \
        -o APT::FTPArchive::Release::Label=oganesson \
        -o APT::FTPArchive::Release::Suite=stable -o APT::FTPArchive::Release::Codename=stable \
        -o APT::FTPArchive::Release::Architectures=amd64 \
        -o APT::FTPArchive::Release::Components=main \
        release dists/stable > /appstream/Release
    mv /appstream/Release dists/stable/Release'
