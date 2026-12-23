FROM docker.io/library/python:3.12.12-slim-bookworm@sha256:2986c55feb36e6cae00fa1fefb454283e4b33f35e75ff8bdd123b134130be301
ENV HOME=/tmp LANG=C.UTF-8
RUN for p in /relay /egress /state /effects /control /tls /trust /certs /plans /egress-state /gates; do install -d -m 770 -o 65532 -g 65532 "$p"; touch "$p/.fixture-seed"; chown 65532:65532 "$p/.fixture-seed"; done
WORKDIR /fixture
COPY requirements.lock /fixture/requirements.lock
RUN python -m pip --isolated --disable-pip-version-check install --index-url https://pypi.org/simple --no-cache-dir --no-input --only-binary=:all: --require-hashes -r /fixture/requirements.lock && python -m pip check
COPY reviewed-ipc.py /fixture/reviewed-ipc.py
COPY stage.py /fixture/probe.py
COPY hardened.py integrated.py test_hardened.py /fixture/
USER 65532:65532
ENTRYPOINT ["python", "-I", "-B", "-u", "/fixture/integrated.py"]
