FROM docker.io/bitnami/postgresql:17.2.0-debian-12-r5

USER root

# Install build dependencies
RUN install_packages \
    build-essential \
    git \
    curl \
    ca-certificates \
    gnupg \
    lsb-release \
    libreadline-dev \
    zlib1g-dev \
    flex \
    bison

# Add PostgreSQL apt repo for server dev headers
RUN echo "deb http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" \
    > /etc/apt/sources.list.d/pgdg.list && \
    curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor \
    -o /etc/apt/trusted.gpg.d/postgresql.gpg && \
    apt-get update && \
    apt-get install -y --no-install-recommends postgresql-server-dev-17

# Build and install pgvector
RUN git clone --branch v0.8.0 https://github.com/pgvector/pgvector.git /tmp/pgvector && \
    cd /tmp/pgvector && \
    make PG_CONFIG=/opt/bitnami/postgresql/bin/pg_config && \
    make PG_CONFIG=/opt/bitnami/postgresql/bin/pg_config install && \
    rm -rf /tmp/pgvector

# Build and install Apache AGE
RUN git clone --branch PG17/v1.6.0-rc0 https://github.com/apache/age.git /tmp/age && \
    cd /tmp/age && \
    make PG_CONFIG=/opt/bitnami/postgresql/bin/pg_config install && \
    rm -rf /tmp/age

# Cleanup build tools
RUN apt-get purge -y build-essential git postgresql-server-dev-17 && \
    apt-get autoremove -y && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

USER 1001
