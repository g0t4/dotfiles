"""Synchronous client for the Qwen embedding and reranking service."""

import socket
import struct

import msgpack


class QwenRetrieval:
    def __init__(self, host="rag.lan", port=8015, timeout=60):
        self.address = host, port
        self.timeout = timeout

    def _request(self, payload, field):
        data = msgpack.packb(payload, use_bin_type=True)
        with socket.create_connection(self.address, self.timeout) as sock:
            sock.sendall(struct.pack("!I", len(data)) + data)
            with sock.makefile("rb") as reader:
                header = reader.read(4)
                if len(header) != 4:
                    raise ConnectionError("Incomplete inference response header")
                (size,) = struct.unpack("!I", header)
                if not 0 < size <= 64 * 1024**2:
                    raise ValueError(f"Invalid inference response size {size}")
                body = reader.read(size)
                if len(body) != size:
                    raise ConnectionError("Incomplete inference response")
        return msgpack.unpackb(body, raw=False)[field]

    def embed(self, texts):
        vectors = []
        for start in range(0, len(texts), 8):
            batch = texts[start : start + 8]
            result = self._request(dict(type="embed", texts=batch), "embeddings")
            if len(result) != len(batch):
                raise ValueError("Embedding count differs from passage count")
            vectors.extend(result)
        return vectors

    def embed_query(self, query, instruct):
        return self.embed([f"Instruct: {instruct}\nQuery:{query}"])[0]

    def rerank(self, docs, query, instruct):
        return self._request(
            dict(type="rerank", docs=docs, query=query, instruct=instruct), "scores"
        )
