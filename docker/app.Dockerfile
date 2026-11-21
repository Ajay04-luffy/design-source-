# Shared image for api, mcp and worker: KiCad 10 (kicad-cli) + ngspice + Python 3.12 app.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends software-properties-common gpg-agent \
 && add-apt-repository -y ppa:kicad/kicad-10.0-releases && apt-get update \
 && apt-get install -y --no-install-recommends kicad kicad-symbols kicad-footprints ngspice \
      python3.12 python3.12-venv ca-certificates \
 && rm -rf /var/lib/apt/lists/*
# Fresh installs have no global lib tables -> ERC reports every symbol as missing; seed them from the template.
RUN mkdir -p /root/.config/kicad/10.0 && cp /usr/share/kicad/template/*-lib-table /root/.config/kicad/10.0/
RUN python3.12 -m venv /venv
ENV PATH=/venv/bin:$PATH
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY tests ./tests
