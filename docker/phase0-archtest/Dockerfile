# Phase 0 arch probe: confirms kicad-cli 10 + ngspice install on arm64 and amd64.
# kicad-cli ships inside the "kicad" package (no separate kicad-cli package in the PPA).
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends software-properties-common gpg-agent \
 && add-apt-repository -y ppa:kicad/kicad-10.0-releases && apt-get update \
 && apt-get install -y --no-install-recommends kicad kicad-symbols kicad-footprints ngspice
# Fresh installs have no global lib tables -> ERC reports every symbol as missing; seed them from the template.
RUN mkdir -p /root/.config/kicad/10.0 && cp /usr/share/kicad/template/*-lib-table /root/.config/kicad/10.0/
RUN kicad-cli version && ngspice -v | head -2
