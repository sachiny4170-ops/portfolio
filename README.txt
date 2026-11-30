Sachin Portfolio Cloud Storage Fix

Render Build Command: pip install -r requirements.txt
Render Start Command: gunicorn server:app

Required Render environment variables:
CLOUDINARY_CLOUD_NAME
CLOUDINARY_API_KEY
CLOUDINARY_API_SECRET

Cloudinary is used for uploaded media and remote state. Without the environment variables, the app falls back to local SQLite, which is ephemeral on Render free instances.

Run locally on Windows using Start.bat.
Admin username/password defaults remain as in original project; change them in admin security settings after logging in.
