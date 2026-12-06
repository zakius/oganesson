# Package repository

`linux/publish-repo.sh` publishes signed apt and dnf repositories with the 3 newest release builds, for x86-64-v2 machines. The server holds only their metadata: the packages download from the GitHub releases. Below, `<domain>` is the repository's domain.

## Server setup

The server needs Docker, a Traefik that routes containers by their labels on a `websecure` entry point, and a DNS record for `<domain>`. The server sends only metadata and redirects, so the record may be proxied by Cloudflare.

On the build machine:

1. Make the signing key:
   ```sh
   export GNUPGHOME=~/.local/share/oganesson-repo/gnupg
   mkdir -p -m 700 "$GNUPGHOME"
   gpg --batch --pinentry-mode loopback --passphrase '' \
       --quick-gen-key 'oganesson packages' rsa4096 sign never
   ```
2. Write `~/.local/share/oganesson-repo/repo.env`:
   ```sh
   REPO_DOMAIN=<domain>
   REPO_TARGET=<ssh host>:pkgrepo
   ```

Back up `~/.local/share/oganesson-repo`. The key exists only there; with a new key, every machine must import it again.

## Publishing

1. `./oganesson.py build --release`
2. `linux/pack.sh`
3. `linux/publish-repo.sh`

`pack.sh` makes the .deb with `dpkg-deb` in a Debian image and the .rpm with `rpmbuild` in a Fedora image (`linux/package/deb.Dockerfile`, `rpm.Dockerfile`), and the tarball next to them, all three from the same stripped files and at the same time. It signs the .rpm with the repository's key (`rpmsign`, in the Fedora image), so the GitHub release and the repository get the signed file; without the key it stops. `publish-repo.sh` checks that each kept version's GitHub release has its .deb and .rpm with the same SHA-256, and stops if one doesn't: `release.yml` posts the release first. It makes the repository metadata from the local files (`linux/package/repo-build.sh`, in the same images), with the AppStream catalog that Discover and GNOME Software list oganesson from, signs it, and sends only the metadata to `REPO_TARGET`, where it starts the compose project that serves it (`linux/package/repo-compose.yaml`).

The server's nginx sends each .deb and .rpm download to the same file in its build's GitHub release (`linux/package/repo-nginx.conf`); dnf and apt follow the redirect and check the file against their metadata's checksum. That holds for a build no longer in the repository too: a machine downloads by the file names in the metadata it already has, as Discover and GNOME Software install the updates they found hours or days earlier, and that used to fail with a 404 once the server deleted the build.

## Adding the repository

Debian, Ubuntu, PikaOS:

```sh
curl -fsSL https://<domain>/oganesson.asc | sudo gpg --dearmor -o /usr/share/keyrings/oganesson.gpg
echo 'deb [signed-by=/usr/share/keyrings/oganesson.gpg] https://<domain>/deb stable main' | sudo tee /etc/apt/sources.list.d/oganesson.list
sudo apt update && sudo apt install oganesson
```

A machine set up with the older line, which ends in `/deb ./`, still gets updates, but Discover and GNOME Software don't list oganesson from it. The `echo` line above replaces it.

Fedora:

```sh
sudo curl -fsSL -o /etc/yum.repos.d/oganesson.repo https://<domain>/oganesson.repo
sudo dnf install oganesson
```

The dnf repository checks the signature on its metadata, which holds each package's checksum, and on each package (`gpgcheck=1`). A repository file added before the packages were signed has `gpgcheck=0`; the `curl` line above replaces it. The file also sets `metadata_expire=1h`: dnf otherwise keeps the metadata for 48 hours, so a build released a few hours after the last one wouldn't show up. A repository file added before that setting existed has to be downloaded again with the `curl` line above; until then, `sudo dnf upgrade --refresh` sees the newest build.

New builds then arrive with the system's updates: Discover, GNOME Software, `apt upgrade` or `dnf upgrade`. To install them without asking, turn on automatic updates in Discover or GNOME Software, or use `unattended-upgrades` with the origin `oganesson` or `dnf5-automatic`.

## After an upgrade

A running browser keeps the old version until it restarts, and new helper processes would read the new version's files. Within seconds of an upgrade, the app menu button shows "Update", and "Relaunch to update" in the app menu restarts the browser with its windows, tabs and back history (`patches/oganesson/core/update-prompt.patch`). Chromium's update poller watches the install folder (`enable_update_notifications` in `linux/flags.gn`). The patch makes it count a new file at the binary's path as an update, because a rebuild on the same Chromium version doesn't change the version the binary reports. `tools/e2e/test_update_prompt.py` covers it.
