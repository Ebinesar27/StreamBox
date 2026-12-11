# StreamBox

A small movie and music streaming site built with FastAPI and SQLite.

- **Admin:** upload (up to 500 MB per file, optional poster) and delete.
- **Users:** sign up, search, and play with seeking.

## Run locally

    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    export ADMIN_PASSWORD=choose-a-password   # PowerShell: $env:ADMIN_PASSWORD="..."
    uvicorn app.main:app --reload

Open http://127.0.0.1:8000 and log in as `admin`.

## Deploy on Render

1. Push this folder to a GitHub repository (`render.yaml` must be at the root).
2. In Render, choose **New > Blueprint** and select the repository.
3. Enter a strong value for `ADMIN_PASSWORD` when asked.
4. Deploy, then open the `.onrender.com` address and log in as `admin`.

### Cost and storage

The blueprint uses a paid instance with a 10 GB persistent disk. Check current prices on Render.
10 GB holds about twenty 500 MB files; raise `sizeGB` if you need more.

To try it for free, set `plan: free`, delete the `disk:` block and the `DATA_DIR` entry.
Uploads and user accounts are then **erased** whenever the service restarts, redeploys or sleeps.

## Notes

- Use H.264/AAC MP4 for the widest browser support. MKV and AVI are not accepted.
- Changing `ADMIN_PASSWORD` and redeploying resets the admin password.
- Anyone can sign up. Remove the `/register` routes if you want a private site.
- There is no login rate limiting or password reset. Add them before a large public launch.
- Upload only content you have the right to share.

## Tests

    pip install pytest httpx
    pytest
