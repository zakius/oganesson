"""A local HTTP/2 server over TLS, for what a browser does only over HTTP/2,
such as fetch()'s streaming uploads. Python's standard library has no HTTP/2,
and the release runner's PATH has no node, so this speaks the part of it
(RFC 9113, and RFC 7541 for the headers) that a browser's plain requests need.

It ignores the browser's flow control window (megabytes in Chromium), priorities
and trailers, and it fails on what Chromium doesn't send for a small request:
padding, and headers in more than one frame."""

import socketserver
import ssl
import struct
import threading
import urllib.parse

PREFACE = b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n'
DATA, HEADERS, RST_STREAM, SETTINGS, PING, WINDOW_UPDATE = 0, 1, 3, 4, 6, 8
ACK = END_STREAM = 0x1
END_HEADERS, PADDED, PRIORITY = 0x4, 0x8, 0x20
INITIAL_WINDOW_SIZE = 4
MAX_WINDOW = 2**31 - 1
# The windows a connection starts with, and the longest frame both sides take.
DEFAULT_WINDOW = 65535
MAX_FRAME = 16384

# RFC 7541, appendix A: the headers with the indexes 1 to 61.
STATIC_TABLE = [tuple(entry.partition('=')[::2]) for entry in (
    ':authority|:method=GET|:method=POST|:path=/|:path=/index.html|:scheme=http|:scheme=https|'
    ':status=200|:status=204|:status=206|:status=304|:status=400|:status=404|:status=500|'
    'accept-charset|accept-encoding=gzip, deflate|accept-language|accept-ranges|accept|'
    'access-control-allow-origin|age|allow|authorization|cache-control|content-disposition|'
    'content-encoding|content-language|content-length|content-location|content-range|'
    'content-type|cookie|date|etag|expect|expires|from|host|if-match|if-modified-since|'
    'if-none-match|if-range|if-unmodified-since|last-modified|link|location|max-forwards|'
    'proxy-authenticate|proxy-authorization|range|referer|refresh|retry-after|server|'
    'set-cookie|strict-transport-security|transfer-encoding|user-agent|vary|via|'
    'www-authenticate').split('|')]

# RFC 7541, appendix B: the length in bits of each byte's Huffman code. The
# code is canonical, so the lengths give the codes.
HUFFMAN_LENGTHS = [
    13, 23, 28, 28, 28, 28, 28, 28, 28, 24, 30, 28, 28, 30, 28, 28,
    28, 28, 28, 28, 28, 28, 30, 28, 28, 28, 28, 28, 28, 28, 28, 28,
    6, 10, 10, 12, 13, 6, 8, 11, 10, 10, 8, 11, 8, 6, 6, 6,
    5, 5, 5, 6, 6, 6, 6, 6, 6, 6, 7, 8, 15, 6, 12, 10,
    13, 6, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    7, 7, 7, 7, 7, 7, 7, 7, 8, 7, 8, 13, 19, 13, 14, 6,
    15, 5, 6, 5, 6, 5, 6, 6, 6, 5, 7, 7, 6, 6, 6, 5,
    6, 7, 6, 5, 5, 6, 7, 7, 7, 7, 7, 15, 11, 14, 13, 28,
    20, 22, 20, 20, 22, 22, 22, 23, 22, 23, 23, 23, 23, 23, 24, 23,
    24, 24, 22, 23, 24, 23, 23, 23, 23, 21, 22, 23, 22, 23, 23, 24,
    22, 21, 20, 22, 22, 23, 23, 21, 23, 22, 22, 24, 21, 22, 23, 23,
    21, 21, 22, 21, 23, 22, 23, 23, 20, 22, 22, 22, 23, 22, 22, 23,
    26, 26, 20, 19, 22, 23, 22, 25, 26, 26, 26, 27, 27, 26, 24, 25,
    19, 21, 26, 27, 27, 26, 27, 24, 21, 21, 26, 26, 28, 27, 27, 27,
    20, 24, 20, 21, 22, 21, 21, 23, 22, 22, 25, 25, 24, 24, 26, 23,
    26, 27, 26, 26, 27, 27, 27, 27, 27, 28, 27, 27, 27, 27, 27, 26,
]


def huffman_codes():
    """Each code, as a string of its bits, and its character."""
    codes = {}
    code = previous = 0
    for length, symbol in sorted((length, i) for i, length in enumerate(HUFFMAN_LENGTHS)):
        code <<= length - previous
        codes[f'{code:0{length}b}'] = chr(symbol)
        code += 1
        previous = length
    return codes


HUFFMAN = huffman_codes()


class HeaderDecoder:
    """HPACK: one connection's header blocks, in order, since each may refer
    to headers of the ones before it."""

    def __init__(self):
        self.dynamic_table = []  # The newest first.
        self.max_size = 4096
        self.block = b''
        self.offset = 0

    def decode(self, block):
        """The block's headers; the last one of a name that repeats."""
        self.block, self.offset = block, 0
        headers = {}
        while self.offset < len(block):
            first = block[self.offset]
            if first & 0x80:
                name, value = self.entry(self.integer(7))
            elif first & 0xe0 == 0x20:
                self.max_size = self.integer(5)
                self.evict()
                continue
            else:
                stored = first & 0x40
                index = self.integer(6 if stored else 4)
                name = self.entry(index)[0] if index else self.string()
                value = self.string()
                if stored:
                    self.dynamic_table.insert(0, (name, value))
                    self.evict()
            headers[name] = value
        return headers

    def entry(self, index):
        return (STATIC_TABLE + self.dynamic_table)[index - 1]

    def evict(self):
        while sum(len(name) + len(value) + 32
                  for name, value in self.dynamic_table) > self.max_size:
            self.dynamic_table.pop()

    def byte(self):
        self.offset += 1
        return self.block[self.offset - 1]

    def integer(self, prefix_bits):
        """A number in the low bits of a byte, and in the bytes after it when
        those bits are all 1."""
        limit = 2**prefix_bits - 1
        value = self.byte() & limit
        if value < limit:
            return value
        shift = 0
        while True:
            byte = self.byte()
            value += (byte & 0x7f) << shift
            shift += 7
            if byte < 0x80:
                return value

    def string(self):
        huffman = self.block[self.offset] & 0x80
        length = self.integer(7)
        data = self.block[self.offset:self.offset + length]
        self.offset += length
        if not huffman:
            return data.decode('latin-1')
        text = code = ''
        for bit in ''.join(f'{byte:08b}' for byte in data):
            code += bit
            if code in HUFFMAN:
                text += HUFFMAN[code]
                code = ''
        return text  # What is left in `code` pads the last byte.


def encode_headers(headers):
    """A header block without compression."""
    block = b''
    for name, value in headers.items():
        block += b'\x00'
        for text in (name.lower().encode(), value.encode()):
            assert len(text) < 127, f'a longer length takes more than a byte: {text}'
            block += bytes([len(text)]) + text
    return block


class Connection(socketserver.BaseRequestHandler):
    """One connection, in a thread of its own; it answers each request once
    all of it is there."""

    def handle(self):
        try:
            with self.server.tls.wrap_socket(self.request, server_side=True) as self.socket:
                # T3 Code probes every new local port, without HTTP/2.
                if self.socket.selected_alpn_protocol() == 'h2':
                    self.serve()
        except (OSError, EOFError):
            pass  # The client left, or it doesn't speak TLS.

    def serve(self):
        if self.read(len(PREFACE)) != PREFACE:
            return
        # Uploads never wait for the window.
        self.send(SETTINGS, 0, 0, struct.pack('!HI', INITIAL_WINDOW_SIZE, MAX_WINDOW))
        self.send(WINDOW_UPDATE, 0, 0, struct.pack('!I', MAX_WINDOW - DEFAULT_WINDOW))
        decoder = HeaderDecoder()
        uploads = {}  # Each unfinished request's headers and body, by stream.
        while True:
            length_and_kind, flags, stream = struct.unpack('!IBI', self.read(9))
            kind = length_and_kind & 0xff
            payload = self.read(length_and_kind >> 8)
            if kind in (DATA, HEADERS):
                assert not flags & PADDED, 'a padded frame'
            if kind == HEADERS:
                assert flags & END_HEADERS, 'headers in more than one frame'
                headers = decoder.decode(payload[5:] if flags & PRIORITY else payload)
                self.server.requests.append(headers[':path'])
                uploads[stream] = headers, bytearray()
            elif kind == DATA and stream in uploads:
                uploads[stream][1].extend(payload)
            elif kind == RST_STREAM:
                uploads.pop(stream, None)
            elif kind in (SETTINGS, PING) and not flags & ACK:
                self.send(kind, ACK, 0, payload if kind == PING else b'')
            if kind in (DATA, HEADERS) and flags & END_STREAM and stream in uploads:
                headers, body = uploads.pop(stream)
                self.respond(stream, headers, bytes(body))

    def respond(self, stream, headers, body):
        route = self.server.routes.get(urllib.parse.urlparse(headers[':path']).path)
        if callable(route):
            route = route(headers, body)
        status, headers, body = route or (404, {}, b'not found')
        self.send(HEADERS, END_HEADERS, stream,
                  encode_headers({':status': str(status), **headers}))
        for start in range(0, len(body), MAX_FRAME):
            self.send(DATA, 0, stream, body[start:start + MAX_FRAME])
        self.send(DATA, END_STREAM, stream, b'')

    def read(self, length):
        data = b''
        while len(data) < length:
            part = self.socket.recv(length - len(data))
            if not part:
                raise EOFError
            data += part
        return data

    def send(self, kind, flags, stream, payload):
        self.socket.sendall(struct.pack('!IBI', len(payload) << 8 | kind, flags, stream) + payload)


class Http2Server(socketserver.ThreadingTCPServer):
    """harness.Server's HTTP/2 sibling. `routes` maps a path to (status,
    headers, body), or to a function of the request's headers and body that
    returns them; `tls` is a (certificate, key) pair of files. `requests`
    lists what the browser asked for, in order, each path with its query, from
    the moment its headers arrive."""

    daemon_threads = True

    def __init__(self, routes, tls):
        super().__init__(('127.0.0.1', 0), Connection)
        self.routes = routes
        self.requests = []
        self.port = self.server_address[1]
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(*tls)
        self.tls.set_alpn_protocols(['h2'])
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, path, host='127.0.0.1'):
        return f'https://{host}:{self.port}{path}'

    def stop(self):
        self.shutdown()
        self.server_close()
