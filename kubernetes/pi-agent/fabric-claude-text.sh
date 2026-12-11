#!/bin/bash
# Used only by the Fabric fallback's private PATH. Standalone Claude is unchanged.
# Fabric supplies --print and its rendered pattern/system prompt. Disable all tools.
exec /bin/claude --tools "" "$@"
