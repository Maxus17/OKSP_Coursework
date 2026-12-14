import itertools, os
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

servers = itertools.cycle(os.environ['BACKENDS'].split(','))

class Gateway(BaseHTTPRequestHandler):
    def forward(self):
        target = next(servers)
        conn = HTTPConnection(target, 8000, timeout=30)
        try:
            n = int(self.headers.get('Content-Length', 0))
            if n > 8 * 1024**2 or n < 0 or self.headers.get('Transfer-Encoding'):
                return self.send_error(413)
            headers = {k:self.headers[k] for k in ('Content-Type','Authorization') if k in self.headers}
            conn.request(self.command, self.path, self.rfile.read(n), headers)
            r = conn.getresponse()
            data = r.read()
            self.send_response(r.status)
            for k,v in r.getheaders():
                if k.lower() not in ('server','date','connection','content-length','transfer-encoding'):
                    self.send_header(k,v)
            self.send_header('X-Backend',target)
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            self.send_error(502)
        finally:
            conn.close()

    do_GET = do_POST = do_PUT = forward

if __name__ == '__main__':
    ThreadingHTTPServer.request_queue_size = 128
    ThreadingHTTPServer(('0.0.0.0',8080),Gateway).serve_forever()
