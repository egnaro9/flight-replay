#!/bin/bash
exec /workspace/flight-replay/venv/bin/yt-dlp --js-runtimes node --extractor-args "youtube:player_client=web_embedded" "$@"
