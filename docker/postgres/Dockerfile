FROM pgvector/pgvector:pg16

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    git \
    postgresql-server-dev-16 \
    bison \
    flex \
    && git clone --branch PG16/v1.5.0-rc0 --depth 1 https://github.com/apache/age.git /tmp/age \
    && cd /tmp/age \
    && make PG_CONFIG=/usr/lib/postgresql/16/bin/pg_config install \
    && rm -rf /tmp/age \
    && apt-get purge -y --auto-remove build-essential git bison flex \
    && rm -rf /var/lib/apt/lists/*
