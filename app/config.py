"""Everything read from the environment, in one place.

Read once at import. The tests set the environment before importing the app.
"""
import os

# The owner's sign-in. Staff sign in with links instead (links.py).
APP_PASSWORD = os.environ.get("APP_PASSWORD", "change-me")

# Signs the session cookie. Changing it signs everyone out: the owner signs
# in with APP_PASSWORD again, and sends each person a new link from People.
SESSION_SECRET = os.environ.get("SESSION_SECRET", "dev-secret")

# Used in the messages she sends
SHOP_NAME = os.environ.get("SHOP_NAME", "Banarasi Threads")
CLOSING = os.environ.get("SHOP_CLOSING_TIME", "8pm")

# Laptop only: lets a phone on the same Wi-Fi sign in over plain http
# (http://192.168.x.x:8000), where browsers refuse a Secure cookie. It only
# ever applies to private-network and local addresses, so even if it were set
# on Render the cookie there would still be Secure. Never set it on Render.
LAN_TESTING = os.environ.get("LAN_TESTING", "") == "1"
