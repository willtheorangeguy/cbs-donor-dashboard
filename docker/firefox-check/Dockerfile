FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates firefox-esr fonts-dejavu novnc websockify x11vnc xvfb xauth openssl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home donor
COPY --chmod=755 start.sh /usr/local/bin/start-check
RUN apt-get update && apt-get install -y --no-install-recommends socat python3-websocket \
    && rm -rf /var/lib/apt/lists/* && install -d -m 755 /opt/capture && install -d -m 700 -o donor -g donor /home/donor/profile
USER donor
COPY capture.py cards.js import.user.js /opt/capture/
ENTRYPOINT ["xvfb-run", "-a", "-s", "-screen 0 1280x850x24 -nolisten tcp", "/usr/local/bin/start-check"]
