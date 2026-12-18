FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

ENV PIP_INDEX_URL=https://packagefeedproxy.microsoft.io/pypi/simple \
    TZ=UTC
ENV UV_DEFAULT_INDEX=${PIP_INDEX_URL}

RUN python -m pip install --no-cache-dir uv \
    && curl -fsSL https://aka.ms/install-azd.sh -o /tmp/install-azd.sh \
    && bash /tmp/install-azd.sh \
    && rm /tmp/install-azd.sh

# Playwright only needs Debian packages, not the base image's Yarn repository.
RUN rm -f /etc/apt/sources.list.d/yarn.list
