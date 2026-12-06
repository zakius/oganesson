# The tarball and .rpm packager image (linux/package/package.sh's tarball and
# rpm), also rpmsign for linux/pack.sh, and createrepo_c and appstream-compose
# for linux/package/repo-build.sh: Fedora's own rpmbuild and dependency generators.
FROM registry.fedoraproject.org/fedora:45
RUN dnf -y install --setopt=install_weak_deps=False appstream-compose binutils cpio createrepo_c \
    file gnupg2 rpm-build rpm-sign xz \
    && dnf clean all
