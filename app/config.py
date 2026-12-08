"""Everything read from the environment, in one place.

Read once at import. The tests set the environment before importing the app.
"""
import os

# Owner master key: first login, and the day somebody forgets their PIN.
APP_PASSWORD = os.environ.get("APP_PASSWORD", "change-me")

# Signs the session cookie AND salts PIN hashes. Changing it logs everyone out
# and invalidates every PIN; the owner then logs in with APP_PASSWORD and
# resets them on the People screen.
SESSION_SECRET = os.environ.get("SESSION_SECRET", "dev-secret")

# Used in the messages she sends
SHOP_NAME = os.environ.get("SHOP_NAME", "Banarasi Threads")
CLOSING = os.environ.get("SHOP_CLOSING_TIME", "8pm")

# Laptop only: lets a phone on the same Wi-Fi sign in over plain http
# (http://192.168.x.x:8000), where browsers refuse a Secure cookie. It only
# ever applies to private-network and local addresses, so even if it were set
# on Render the cookie there would still be Secure. Never set it on Render.
LAN_TESTING = os.environ.get("LAN_TESTING", "") == "1"
