"""Stand-ins for Supabase Storage: nothing leaves this machine."""
from contextlib import contextmanager

import app.storage as storage


async def fake_upload(prefix, filename, data, content_type):
    return f"{prefix}/{filename}"


async def fake_sign(key, seconds=3600):
    return f"https://signed.example/{key}"


async def fake_forget(keys):  # a section swaps in its own where it checks them
    return True


@contextmanager
def fake_storage():
    real = storage.upload, storage.signed_url, storage.delete
    storage.upload, storage.signed_url, storage.delete = fake_upload, fake_sign, fake_forget
    try:
        yield
    finally:
        storage.upload, storage.signed_url, storage.delete = real
