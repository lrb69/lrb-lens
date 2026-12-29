"""What is different between your own computer and the live website."""
import os

LIVE = bool(os.environ.get("VERCEL"))  # Vercel sets this itself

# Sent with every file. They tell the browser what this page is never allowed to do
HEADERS = {
    "Content-Security-Policy":  # only our own code may run, and only these places may be used. Big clips go to Vercel Blob
        "default-src 'self'; script-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
        "style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
        "connect-src 'self' https://vercel.com/api/blob/; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",  # don't guess what kind of file something is
    "X-Frame-Options": "DENY",  # other websites can't show this one inside theirs
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
