"""Collect only the worker-2 artifacts belonging to this master scan."""
import io
import os
import time
import zipfile

import requests

API = "https://api.github.com/repos/JulianDvd1/Tracker-scanner-worker2"
SCAN_ID = os.environ["SCAN_ID"]
TOKEN = os.environ["GH_PAT"]
session = requests.Session()
session.headers.update({
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
})


def api_get(url, **kwargs):
    for attempt in range(1, 7):
        try:
            response = session.get(url, timeout=60, **kwargs)
            if response.status_code not in (429, 500, 502, 503, 504):
                response.raise_for_status()
                return response
            response.raise_for_status()
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, requests.exceptions.HTTPError) as error:
            if isinstance(error, requests.exceptions.HTTPError) and error.response is not None and error.response.status_code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 6:
                raise
            delay = min(60, 2 ** attempt)
            print(f"Error temporal consultando GitHub; reintento {attempt}/6 en {delay}s", flush=True)
            time.sleep(delay)


def main():
    deadline = time.monotonic() + 350 * 60
    run = None
    while time.monotonic() < deadline:
        if run is None:
            data = api_get(f"{API}/actions/workflows/dropi_worker2.yml/runs", params={"event": "workflow_dispatch", "per_page": 100}).json()
            matches = [r for r in data["workflow_runs"] if r["display_title"] == f"Worker 2 - {SCAN_ID}"]
            if len(matches) > 1:
                raise RuntimeError("Más de una ejecución coincide con este barrido")
            if matches:
                run = matches[0]
        else:
            run = api_get(f"{API}/actions/runs/{run['id']}").json()
        if run and run["status"] == "completed":
            if run["conclusion"] != "success":
                raise RuntimeError(f"Worker 2 terminó con estado {run['conclusion']}")
            break
        print("Esperando el worker 2 correspondiente a este barrido...", flush=True)
        time.sleep(30)
    else:
        raise TimeoutError("Worker 2 no terminó a tiempo")

    artifacts = api_get(f"{API}/actions/runs/{run['id']}/artifacts", params={"per_page": 100}).json()["artifacts"]
    for shard in range(4, 8):
        name = f"catalog_shard_{shard}"
        matching = [a for a in artifacts if a["name"] == name and not a["expired"]]
        if len(matching) != 1:
            raise RuntimeError(f"Artefacto ausente o duplicado: {name}")
        content = api_get(matching[0]["archive_download_url"]).content
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            filename = f"{name}.db"
            if archive.namelist() != [filename]:
                raise RuntimeError(f"Contenido inesperado del artefacto {name}")
            os.makedirs("downloaded_shards/node2", exist_ok=True)
            with archive.open(filename) as source, open(os.path.join("downloaded_shards", "node2", filename), "wb") as dest:
                dest.write(source.read())
        print(f"Descargado {name} de la ejecución {run['id']}", flush=True)


if __name__ == "__main__":
    main()
