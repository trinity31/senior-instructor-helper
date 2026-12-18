"""Single fixed-origin provider request. The parent enforces the wall-clock budget."""
import json
import sys

import httpx

ENDPOINT = 'https://api.openai.com/v1/responses'
RESPONSE_LIMIT = 1_000_000
INPUT_LIMIT = 32_768


def main():
    wire = sys.stdin.buffer.read(INPUT_LIMIT + 1)
    if len(wire) > INPUT_LIMIT:
        return 1
    try:
        packet = json.loads(wire)
        timeout = packet['timeout']
        with httpx.Client(timeout=httpx.Timeout(timeout,connect=min(6,timeout)),
                          trust_env=False,follow_redirects=False) as client:
            with client.stream('POST',ENDPOINT,json=packet['payload'],headers={
                    'Authorization':'Bearer '+packet['key'],'Accept-Encoding':'identity'}) as response:
                response.raise_for_status()
                if response.headers.get('content-encoding', 'identity').lower() != 'identity':
                    return 1
                raw = bytearray()
                for chunk in response.iter_raw(chunk_size=16384):
                    raw.extend(chunk)
                    if len(raw) > RESPONSE_LIMIT:
                        return 1
        sys.stdout.buffer.write(raw)
        return 0
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OSError):
        return 1


if __name__ == '__main__':
    sys.exit(main())
