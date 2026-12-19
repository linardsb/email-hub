# Rebuild gosu (the entrypoint's root -> postgres user switch) on a patched Go.
# The base image ships gosu built with Go 1.24.6, which fails the Trivy scan;
# so does upstream's own 1.20 release. Pinned to the commit of gosu tag 1.20; Go checks
# the download against its public checksum database. CGO, -trimpath and ldflags match upstream's.
FROM golang:1.27.5-bookworm@sha256:d4287285014a0f2664e06158c254c19ac707abbdc2120e66cf6a5b6b6d29ed8f AS gosu
RUN CGO_ENABLED=0 GOTOOLCHAIN=local go install -trimpath -ldflags '-d -w' \
    github.com/tianon/gosu@29b939aa5bd4dc588af765b8248f6e39150d2565

FROM pgvector/pgvector:pg16@sha256:7d400e340efb42f4d8c9c12c6427adb253f726881a9985d2a471bf0eed824dff

# Patch openssl/libssl3 to debian-security version (CVE-2026-31789 + 4 related HIGH).
# Upstream pgvector:pg16 hasn't been rebuilt with the patched debian base yet;
# pulling debian-security on top is the cleanest forward fix until it is.
# Trivy verifies the installed version is >= the fix version after this step.
RUN apt-get update && \
    apt-get upgrade -y --no-install-recommends libssl3 openssl && \
    rm -rf /var/lib/apt/lists/*

COPY --from=gosu /go/bin/gosu /usr/local/bin/gosu

# pgvector is pre-installed in this image
# PostGIS can be added if spatial queries are needed:
# RUN apt-get update && apt-get install -y postgresql-16-postgis-3 && rm -rf /var/lib/apt/lists/*
