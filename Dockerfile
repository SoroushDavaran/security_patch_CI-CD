# Isolated build/run environment for pvt (R27). Pin a concrete Ubuntu for reproducibility.
ARG BASE_IMAGE=ubuntu:24.04
FROM ${BASE_IMAGE}

ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8

# Toolchain: gcc + clang/LLVM (ASan/UBSan, llvm-symbolizer), build tools, git, python + libs.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential gcc \
        clang llvm libclang-rt-dev \
        git make autoconf automake libtool pkg-config \
        python3 python3-pip python3-yaml python3-pyelftools python3-pytest \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Non-root user (R27).
RUN useradd -ms /bin/bash pvt
WORKDIR /work
COPY . /work
RUN chown -R pvt:pvt /work
USER pvt

ENV PYTHONPATH=/work/src PVT_PYTHON=python3
# Make the CLI available as `pvt`.
RUN printf '#!/bin/sh\nexec python3 -m pvt "$@"\n' > /home/pvt/pvt \
    && chmod +x /home/pvt/pvt
ENV PATH=/home/pvt:$PATH

# Default: run the test suite and all scenarios offline (system Python has the deps).
CMD ["sh", "-lc", "make test PVT_PY=python3 && make scenarios PVT_PY=python3"]
