# Everything that building and testing Specter on Linux needs. `python3 dev.py build` and `test` use it by themselves
# where Qt and gRPC are not installed; "Reopen in Container" of VS Code opens the project in it.

# ---- gRPC and Protobuf, as static libraries in one folder: the same shape as DEPS_DIR on Windows, so the same part of
# the build is used there and here, and the library runs in applications outside of this container too.
FROM debian:trixie AS deps
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates cmake g++ git ninja-build
# The version of the client's grpcio, see client/uv.lock.
ARG GRPC=v1.86.1
ARG JOBS=
RUN git clone -q --depth 1 --branch $GRPC --recurse-submodules --shallow-submodules https://github.com/grpc/grpc.git /grpc
RUN cmake -S /grpc -B /build -G Ninja \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/deps -DCMAKE_INSTALL_LIBDIR=lib \
        -DCMAKE_CXX_STANDARD=20 -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_VISIBILITY_INLINES_HIDDEN=ON \
        -DABSL_ENABLE_INSTALL=ON -DABSL_PROPAGATE_CXX_STD=ON -DgRPC_INSTALL=ON -DgRPC_BUILD_TESTS=OFF \
        -DgRPC_BUILD_GRPC_CSHARP_PLUGIN=OFF -DgRPC_BUILD_GRPC_NODE_PLUGIN=OFF -DgRPC_BUILD_GRPC_OBJECTIVE_C_PLUGIN=OFF \
        -DgRPC_BUILD_GRPC_PHP_PLUGIN=OFF -DgRPC_BUILD_GRPC_PYTHON_PLUGIN=OFF -DgRPC_BUILD_GRPC_RUBY_PLUGIN=OFF \
    && cmake --build /build ${JOBS:+-j $JOBS} --target install \
    && strip --strip-debug /deps/lib/*.a && strip /deps/bin/*

FROM node:22-trixie-slim AS node
FROM ghcr.io/astral-sh/uv:0.9 AS uv

# ---- the image itself
FROM debian:trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates ccache cmake curl g++ gdb git ninja-build procps \
        qt6-base-dev qt6-base-private-dev qt6-qpa-plugins libqt6svg6 \
        python3 xvfb xauth openbox fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY --from=deps /deps /deps
COPY --from=node /usr/local/bin/node /usr/local/bin/
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
COPY --from=uv /uv /uvx /usr/local/bin/
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && apt-get update && npx -y playwright@1.66.0 install-deps chromium && rm -rf /var/lib/apt/lists/* /root/.npm
# What is downloaded or compiled once is kept in a volume there. Anybody may write to it: dev.py runs as you, not as root.
RUN mkdir -m 1777 /cache
# For VS Code, which works in the container all the time.
RUN useradd --create-home --uid 1000 --shell /bin/bash dev
ENV SPECTER_DEPS_DIR=/deps SPECTER_CONTAINER=1 LANG=C.UTF-8 QT_QPA_PLATFORM=offscreen \
    CMAKE_CXX_COMPILER_LAUNCHER=ccache CCACHE_DIR=/cache/ccache CCACHE_MAXSIZE=2G \
    UV_CACHE_DIR=/cache/uv UV_PYTHON_INSTALL_DIR=/cache/python UV_LINK_MODE=copy \
    NPM_CONFIG_CACHE=/cache/npm PLAYWRIGHT_BROWSERS_PATH=/cache/playwright
