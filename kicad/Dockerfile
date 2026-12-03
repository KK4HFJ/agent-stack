# Headless KiCad runner: official KiCad 10 image (with 3D models, for renders) + a small token-guarded HTTP service
# that runs a fixed set of kicad-cli jobs. See server.py.
FROM kicad/kicad:10.0.8-full
LABEL org.opencontainers.image.source=https://github.com/KK4HFJ/agent-stack
USER root
COPY server.py /opt/kicad-runner/server.py
RUN chmod 0755 /opt/kicad-runner && chmod 0644 /opt/kicad-runner/server.py
# back to the image's own unprivileged user
USER kicad
ENV KICAD_RUNNER_PORT=8080
EXPOSE 8080
CMD ["python3", "/opt/kicad-runner/server.py"]
