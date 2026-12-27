# Dockerfile for https://github.com/mar10/wsgidav/
# Build:
#   docker build --rm -f Dockerfile -t mar10/wsgidav .
# Run (share one folder, anonymous access):
#   docker run --rm -it -p <PORT>:8080 -v <ROOT_FOLDER>:/var/wsgidav-root mar10/wsgidav
# for example
#   docker run --rm -it -p 8080:8080 -v c:/temp:/var/wsgidav-root mar10/wsgidav
# Then open (or enter this URL in Windows File Explorer or any other WebDAV client)
#   http://localhost:8080/
# Run (with a folder that contains `wsgidav.yaml`):
#   docker run --rm -it -p <PORT>:8080 -v <CONFIG_FOLDER>:/config:ro -v <ROOT_FOLDER>:<PATH_IN_CONFIG> mar10/wsgidav

FROM python:3.14-alpine AS build

# Install from the sources, so that the image always matches the checked out version
COPY . /src
RUN pip install --no-cache-dir --prefix=/install "/src[htpasswd,bcrypt]" cheroot lxml

FROM python:3.14-alpine

COPY --from=build /install /usr/local
RUN mkdir -p /var/wsgidav-root

EXPOSE 8080

# Python ignores SIGTERM if it is the main process of a container
STOPSIGNAL SIGINT

# If `/config` is mounted, `/config/wsgidav.yaml` must exist: don't fall back to
# anonymous access if the file is missing.
CMD if [ -e /config ]; then \
        exec wsgidav --host=0.0.0.0 --port=8080 --config=/config/wsgidav.yaml; \
    else \
        exec wsgidav --host=0.0.0.0 --port=8080 --root=/var/wsgidav-root --auth=anonymous --no-config; \
    fi
