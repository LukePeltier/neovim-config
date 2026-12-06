# Restricted-environment client: pinned Neovim + Python + Node, and nothing to
# compile with (git is present, but no C/Rust/Go toolchains). Its only network route is the
# policy proxy (see ../compose.yaml).
FROM node:22-slim

ARG NVIM_VERSION=0.12.4

# Build-time downloads stand in for "IT pre-installed this"; the running
# container has no direct internet.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 python3-pip ca-certificates curl git \
 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSL "https://github.com/neovim/neovim/releases/download/v${NVIM_VERSION}/nvim-linux-x86_64.tar.gz" \
      | tar -xz -C /opt \
 && ln -s /opt/nvim-linux-x86_64/bin/nvim /usr/local/bin/nvim \
 && for t in gcc cc g++ c++ clang make cmake cargo rustc go zig tree-sitter; do \
      if command -v "$t" >/dev/null; then echo "unexpected toolchain: $t" >&2; exit 1; fi; \
    done

COPY entrypoint.sh /usr/local/bin/sim-entrypoint
RUN chmod +x /usr/local/bin/sim-entrypoint
ENTRYPOINT ["sim-entrypoint"]
CMD ["bash"]
