"""Server that lets the Android app browse and play the library over Tailscale.

It listens only on 127.0.0.1; `tailscale serve` publishes it, with HTTPS, to the user's
own devices. Every request but /api/v1/info needs a device token made by pairing.
"""
PORT = 8765
API_VERSION = 1
