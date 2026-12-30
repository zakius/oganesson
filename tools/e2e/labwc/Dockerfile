# labwc for the tests that run on Wayland, on a machine without it (harness.py).
FROM alpine:3.23
RUN apk add --no-cache labwc font-dejavu xkeyboard-config
# labwc's own Xwayland makes a socket here, next to the display's (harness.py).
RUN mkdir -m 1777 /tmp/.X11-unix
