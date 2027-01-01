# The official Audiobookshelf with the Free Library module beside it. Nothing of Audiobookshelf itself is changed.
ARG ABS
FROM ghcr.io/advplyr/audiobookshelf:${ABS}

RUN apk add --no-cache python3 py3-libtorrent-rasterbar openssl \
  && python3 -c "import libtorrent, sqlite3, ssl"

COPY abs-free-library /usr/local/bin/abs-free-library
# a signed release: manifest, module and the client for this version of Audiobookshelf; see build.sh
COPY image /opt/abs-free-library

ARG REPO
# FL_P2P_PORT: in a container the port has to be known beforehand
ENV FL_REPO=${REPO} FL_P2P_PORT=45890
EXPOSE 45890/tcp 45890/udp
CMD ["abs-free-library", "run"]
