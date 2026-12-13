""" A stand-in for GitHub, so a test never adds to a real download count. """

import hashlib
import io
import json
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def make_zip(names, filler=0):
    """ A zip holding the named files. """
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as bundle:
        for name in names:
            bundle.writestr(name, b"program" + b"\0" * filler)
    return data.getvalue()


class FakeGitHub:
    """ Serves one release for every repository asked for. """

    def __init__(self, body, name="iLEAPP-9.1.0-windows-x64-portable.zip", digest="right",
                 tag="v9.1.0", slow=0, cut=0, code=200):
        self.asked, outer = [], self
        right = "sha256:" + hashlib.sha256(body).hexdigest()
        digest = {"right": right, "wrong": "sha256:" + "0" * 64}.get(digest, digest)

        class Handler(BaseHTTPRequestHandler):
            """ The two addresses the launcher uses. """

            def log_message(self, *args):  # pylint: disable=arguments-differ
                """ Say nothing. """

            def do_GET(self):  # pylint: disable=invalid-name
                """ The release, or its file. """
                outer.asked.append(self.path)
                if self.path.startswith("/repos/"):
                    answer = json.dumps({"tag_name": tag, "assets": [
                        {"name": "SHA256SUMS.txt", "size": 1, "browser_download_url": outer.url + "/sums"},
                        {"name": name, "size": len(body), "digest": digest,
                         "browser_download_url": outer.url + "/file"}]}).encode()
                    self.send_response(code)
                else:
                    answer = body
                    self.send_response(200)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                if cut and self.path == "/file":
                    answer = answer[:-cut]
                try:
                    for start in range(0, len(answer), 65536):
                        self.wfile.write(answer[start:start + 65536])
                        if slow and self.path == "/file":
                            time.sleep(slow)
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.server.shutdown()
        self.server.server_close()
