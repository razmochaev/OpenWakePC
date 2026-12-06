FROM python:3.12-slim

WORKDIR /srv/openwakepc

COPY pyproject.toml ./
COPY common ./common
COPY relay ./relay

RUN pip install --no-cache-dir .

ENV OPENWAKEPC_RELAY_HOST=0.0.0.0
ENV OPENWAKEPC_RELAY_PORT=9877

EXPOSE 9877

CMD ["python", "-m", "relay"]
