# Northwind Orders API for Teltaq

[![CI](https://github.com/teltaq/teltaq-northwind-api/actions/workflows/ci.yml/badge.svg)](https://github.com/teltaq/teltaq-northwind-api/actions/workflows/ci.yml)

A tiny mock order system, and a support agent that uses it, for trying **HTTP tools** in
[Teltaq](https://teltaq.com): an agent that calls your own API to look things up and to change
things, and the guard rails Teltaq puts around a call that changes something.

| Endpoint | Backs the tool | What it does |
|---|---|---|
| `GET /orders/{order_id}` | `lookup_order` (read-only) | Orders `NW-1001` … `NW-1005`: shipped, delivered, damaged, lost, processing; anything else is `404 order_not_found` |
| `POST /orders/{order_id}/refund` | `refund_order` (a side effect) | Issues a refund (`RF-…`) once per order; a second one is `409 already_refunded` |
| `GET /refunds` | | The refunds the server actually received |
| `DELETE /refunds` | | Resets refunds and the request log |
| `GET /requests` | | Every request received, newest last |
| `GET /openapi.json` | | An OpenAPI 3.1 document for both operations |

One Python file, standard library only. Data lives in memory and resets on restart.

## What you need

- A Teltaq account on the **Pro** or **Team** plan (HTTP tools and agents).
- A public **HTTPS** address for the server: Teltaq runs in the cloud, so it can't reach `localhost`.
  Deploy the container (any host that runs Docker), or open a tunnel while you try it, for example
  `cloudflared tunnel --url http://localhost:8790` or `ngrok http 8790`.

## Run the API

```bash
git clone https://github.com/teltaq/teltaq-northwind-api
cd teltaq-northwind-api
export NORTHWIND_API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(24))")   # optional, recommended
python server.py                  # http://127.0.0.1:8790
```

With Docker:

```bash
docker build -t northwind .
docker run -p 8790:8790 -e NORTHWIND_API_KEY=... northwind
```

With `NORTHWIND_API_KEY` set, every `/orders`, `/refunds` and `/requests` call needs the header
`X-Api-Key: <key>`; `/health` and `/openapi.json` stay open.

## Import the support agent

The file in [`exports/`](exports) points at `https://northwind.example.com`. Make a copy that points at
your server:

```bash
python scripts/build_exports.py --base-url https://your-public-address
# wrote my-exports/agent-northwind-support.teltaq.json
```

1. In Teltaq choose **Import** on the Tools page (or the Build with AI page) and pick that file.
2. Review: two HTTP tools (`lookup_order`, `refund_order`) allowed to call only your host, and the
   **Northwind support** agent that uses them.
3. **Set up and create**: choose a model that can call tools, and enter your `NORTHWIND_API_KEY` for
   each tool (leave it empty if the server has none). Keys are stored encrypted and never travel in an
   export.

## Try it

Chat with **Northwind support**:

- *"Where is my order NW-1001?"*: it calls `lookup_order` and reports the carrier and delivery date.
- *"NW-1002 arrived damaged, can I get my money back?"*: it looks the order up, then calls
  `refund_order` and gives you the `RF-…` reference. `GET /refunds` on the server shows the refund
  really arrived.
- *"Refund NW-1002 again"*: the API answers `409 already_refunded`, and the agent explains.
- *"Refund NW-1001"*: it's on its way, so the agent should decline.

`refund_order` is a `POST`, so Teltaq treats it as a tool that **changes something**:

- if your workspace asks for approval of such tools, the chat shows the call and waits for you;
- a run in read-only mode refuses it: the default for the API (`tool_mode: read_only`) and for
  evaluations, so you can test the agent without issuing real refunds.

Use `GET /requests` to see exactly what Teltaq sent.

## Use it for evaluations

The fixed orders make good test cases for [evaluations](https://teltaq.com/docs/prompt-evaluation):
for example, *"NW-1003 never arrived"* should end with a refund and *"Where is NW-1004?"* with
"processing". Clear the refunds between runs with `DELETE /refunds`.

## Tests

```bash
python -m unittest -v                     # the API over real HTTP on a free port
python scripts/build_exports.py --check   # exports/ matches bundles/
```

## Learn more

- [HTTP tools](https://teltaq.com/docs/dynamic-tools), [agents](https://teltaq.com/docs/agents) and
  [Export & import](https://teltaq.com/docs/export-import)
- Code tools instead of an API: [teltaq-code-tools](https://github.com/teltaq/teltaq-code-tools)
- More samples: [github.com/teltaq](https://github.com/teltaq)

## Licence

MIT. See [LICENSE](LICENSE).
