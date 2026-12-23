FROM docker.io/library/python:3.12.12-slim-bookworm@sha256:2986c55feb36e6cae00fa1fefb454283e4b33f35e75ff8bdd123b134130be301
ENV HOME=/tmp LANG=C.UTF-8
RUN for p in /relay /upstream /state /effects /control; do install -d -m 770 -o 65532 -g 65532 "$p"; touch "$p/.fixture-seed"; chown 65532:65532 "$p/.fixture-seed"; done
WORKDIR /fixture
COPY probe.py /fixture/probe.py
USER 65532:65532
ENTRYPOINT ["python", "-I", "-B", "-u", "/fixture/probe.py"]
