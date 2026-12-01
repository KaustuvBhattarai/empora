"""Upload limits shared by the files JSON API (api.py)."""

# A base64 data URL of a 5 MB file (the largest any purpose takes), with room for the JSON around it.
JSON_UPLOAD_MAX = 7 * 1024 * 1024
