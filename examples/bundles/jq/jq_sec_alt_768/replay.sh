#!/bin/sh
# Re-run this reproducer. Requires the pvt tool on PATH, or set PVT to the launcher.
DIR="$(cd "$(dirname "$0")" && pwd)"
${PVT:-pvt} replay "$DIR"
