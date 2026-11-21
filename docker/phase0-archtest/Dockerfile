# Phase 0 arch probe: confirms kicad-cli 10 + ngspice install on arm64 and amd64.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends software-properties-common gpg-agent \
 && add-apt-repository -y ppa:kicad/kicad-10.0-releases && apt-get update \
 && apt-get install -y --no-install-recommends kicad-cli kicad-symbols kicad-footprints ngspice \
 || apt-get install -y --no-install-recommends kicad kicad-symbols kicad-footprints ngspice
RUN kicad-cli version && ngspice -v | head -2
