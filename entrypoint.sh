#!/bin/sh
# One container, two processes: the worker in the background, the web server in front.
opsdesk worker &
exec opsdesk serve --host 0.0.0.0
