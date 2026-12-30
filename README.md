# Spark Auto

A 3D model of your vehicle you can pull apart, an OBD-II trouble code reader, and a
repair chat that answers from your own documents. It all runs on your own computer.
Nothing is sent anywhere.

It ships with a made-up demo pickup, a simulated scanner and a document-lookup fallback
for the chat, so it runs the moment you clone it: no vehicle, no adapter, no AI model needed.
Then you swap in your own car or truck one piece at a time.

![The demo pickup in the viewer](docs/screenshot-viewer.png)

| X-ray and scan | Repair chat |
|---|---|
| ![Scan results with the faulty parts lit up](docs/screenshot-scan.png) | ![The repair chat panel](docs/screenshot-chat.png) |

## Quickstart

```bash
git clone https://github.com/sparkoslab/spark-auto && cd spark-auto
pip install -r requirements.txt
python -m spark_auto
```

Open <http://127.0.0.1:8321>. Needs Python 3.11 or newer.

The screenshots above are the demo as it ships. The codes come from the simulated adapter, and
the chat answer in the third one was scripted by the test stand-in, not written by a model.

Try this: drag the truck around, slide **Explode**, press **X-ray** and **Hood**, tap a
part, then open **Scan** and press **Scan for trouble codes**. Press **Ask the repair chat**
on a code.

## What is in the box

- **3D viewer** (three.js, kept in this repo so it works with no internet): exploded view,
  X-ray body panels, a hood that opens on its hinge, a searchable parts list, tap a part
  to see its numbers. Works with a mouse or a touch screen.
- **Scanner** for ELM327-style OBD-II adapters: reads stored, pending and permanent
  trouble codes, the check engine light state and a few live readings, explains each
  code in plain English and lights up the parts it points at. **Read-only**: it never
  clears codes and never writes to the vehicle.
- **Repair chat** wired to any server that speaks the OpenAI chat API on your machine
  (llama.cpp, Ollama, vLLM, LM Studio and others). It is given your vehicle's data, the
  codes from the last scan and the best-matching passages from your documents, and is
  told to quote a number only when that number is in front of it, with its source.
- **A drop folder** for your service documents. Put files in `my_vehicle_docs/` and the
  chat can find them. No embedding model and no database: plain keyword search.
- **Tests**: 104 fast tests, plus 3 that drive the real page in a hidden browser.

## How it fits together

```mermaid
flowchart LR
    subgraph B["Your browser"]
        V["3D viewer (three.js)"]
        U["Parts / Scan / Repair chat"]
    end
    subgraph S["spark_auto server (FastAPI, on your computer)"]
        A["/api/vehicle"]
        O["/api/obd/scan"]
        C["/api/chat"]
    end
    VJ[("vehicle.json + optional model.glb")]
    T{"Scanner transport"}
    M["Simulated adapter (default)"]
    SP["Serial port: USB or classic Bluetooth"]
    BL["Bluetooth LE"]
    D[("my_vehicle_docs/ drop folder")]
    L["Local model server (OpenAI-style API)"]

    V --> A --> VJ
    U --> O --> T
    T --> M
    T --> SP
    T --> BL
    U --> C
    C --> D
    C --> VJ
    C --> L
```

One Python process serves the page and a small JSON API. The page never talks to anything
but that process. The process talks to three things, each of which you can swap:
the vehicle folder, the scanner adapter and the model server.

## Make it your vehicle

Each step works without the others. Do them in any order.

### 1. Your parts list

Copy the demo and edit it:

```bash
cp -r data/vehicles/demo-pickup data/vehicles/my-truck
python tools/check_vehicle.py data/vehicles/my-truck      # tells you what is wrong, in plain sentences
SPARK_AUTO_VEHICLE=data/vehicles/my-truck python -m spark_auto
```

`vehicle.json` is a list of parts. One part looks like this:

```json
{
  "id": "oil-pan",
  "name": "Oil pan",
  "group": "engine",
  "aliases": ["sump"],
  "notes": "Drain plug faces the rear.",
  "specs": [
    {"label": "Oil drain plug", "value": "?? ft-lb", "source": "Service manual, section and page you read it from"}
  ],
  "dtcs": ["P0520", "P052*"],
  "xray": false,
  "explode": [0, -34, 0],
  "shapes": [{"type": "box", "size": [20, 4, 14], "pos": [70, 13.5, 0]}]
}
```

- `specs`: every number carries a `source`. That is the rule that keeps the chat honest:
  write down where you read each number. The demo's numbers all say `demo placeholder`
  and the page flags them. **Do not use a demo number on a real vehicle.**
- `dtcs`: trouble codes that point at this part. `P052*` matches every code that starts with `P052`.
- `aliases`: other names people use for the part, so the chat can light it up when they come up.
- `xray`: `true` for panels that should turn see-through in X-ray view.
- `explode`: which way, and how far, the part moves in the exploded view. Leave it out and
  the part moves straight out from the middle of the vehicle.
- `hinge`: `{"pivot": [x, y, z], "axis": [x, y, z], "angle": 55}` makes the part swing
  when the **Hood** button is pressed.
- Units are inches. X points forward, Y up, Z to the passenger side.

### 2. Your 3D model

Any `.glb` file works (Blender: File, Export, glTF 2.0, format "glTF Binary"). Name the
objects in your 3D program, then link each part to its object:

```bash
cp ~/my-truck.glb data/vehicles/my-truck/model.glb
python tools/check_vehicle.py data/vehicles/my-truck      # lists every object name in the file
```

In `vehicle.json` set `"model": {"type": "glb", "file": "model.glb"}`, delete the `shapes`
from each part and add `"mesh": "ObjectNameInTheFile"` (or a list of names). Objects you do
not link still show; they just cannot be tapped.

To see a finished example, turn the demo into a `.glb` vehicle:

```bash
python tools/make_demo_glb.py data/vehicles/demo-pickup data/vehicles/demo-pickup-glb
SPARK_AUTO_VEHICLE=data/vehicles/demo-pickup-glb python -m spark_auto
```

Only use a model you made or have the right to use.

### 3. Your documents

Put `.txt` and `.md` files in `my_vehicle_docs/` (and `.pdf` after `pip install pypdf`).
Your own repair notes, the maintenance schedule, torque tables you typed up, pages from a
service manual you own. The folder is re-read whenever a file changes. See what was read
at <http://127.0.0.1:8321/api/docs>. Your files stay on your machine: `.gitignore` keeps
them out of git.

### 4. A real scanner

```bash
pip install -r requirements-hardware.txt

# USB adapter, or a classic Bluetooth adapter paired as a serial port
SPARK_AUTO_OBD=serial SPARK_AUTO_OBD_PORT=/dev/ttyUSB0 python -m spark_auto

# Bluetooth LE adapter
SPARK_AUTO_OBD=ble SPARK_AUTO_OBD_ADDRESS=AA:BB:CC:DD:EE:FF python -m spark_auto
```

Plug the adapter into the port under the dash and switch the ignition on. Serial port
names look like `/dev/ttyUSB0` or `/dev/rfcomm0` on Linux, `/dev/tty.OBDII-Port` on macOS
and `COM5` on Windows. To find a Bluetooth LE adapter's address:

```bash
python -c "import asyncio, bleak; [print(d.address, d.name) for d in asyncio.run(bleak.BleakScanner.discover())]"
```

Bluetooth LE adapters do not agree on their IDs. The default is the common
`fff1` (notify) and `fff2` (write) pair. If yours differs, set
`SPARK_AUTO_OBD_NOTIFY_UUID` and `SPARK_AUTO_OBD_WRITE_UUID`.

### 5. A local model

Start any server that speaks the OpenAI chat API and point Spark Auto at it:

| Server | Setting |
|---|---|
| llama.cpp `llama-server` | `SPARK_AUTO_LLM_URL=http://127.0.0.1:8080/v1` (the default) |
| Ollama | `SPARK_AUTO_LLM_URL=http://127.0.0.1:11434/v1` and `SPARK_AUTO_LLM_MODEL=<model name>` |
| vLLM | `SPARK_AUTO_LLM_URL=http://127.0.0.1:8000/v1` and `SPARK_AUTO_LLM_MODEL=<model name>` |

Check the link at <http://127.0.0.1:8321/api/llm>. With no server running the chat still
answers: it shows the code's meaning, the part's numbers and the closest passages from
your documents, and says plainly that no model answered.

## Settings

All settings are environment variables. None are required.

| Variable | Default | What it does |
|---|---|---|
| `SPARK_AUTO_HOST` | `127.0.0.1` | Address to listen on. `0.0.0.0` lets a phone on your network open the page. There is no login, so only do that on a network you trust. |
| `SPARK_AUTO_PORT` | `8321` | Port to listen on. |
| `SPARK_AUTO_VEHICLE` | `data/vehicles/demo-pickup` | Vehicle folder. |
| `SPARK_AUTO_DOCS` | `my_vehicle_docs` | Document drop folder. |
| `SPARK_AUTO_OBD` | `mock` | `mock`, `serial` or `ble`. |
| `SPARK_AUTO_OBD_PORT`, `SPARK_AUTO_OBD_BAUD` | none, `38400` | Serial port and speed. |
| `SPARK_AUTO_OBD_ADDRESS` | none | Bluetooth LE address. |
| `SPARK_AUTO_OBD_WRITE_UUID`, `SPARK_AUTO_OBD_NOTIFY_UUID` | `fff2`, `fff1` | Bluetooth LE IDs. |
| `SPARK_AUTO_LLM_URL` | `http://127.0.0.1:8080/v1` | Model server address. |
| `SPARK_AUTO_LLM_MODEL` | first model the server lists | Model name. |
| `SPARK_AUTO_LLM_API_KEY` | none | Sent as a bearer token if your server wants one. |
| `SPARK_AUTO_LLM_TIMEOUT` | `120` | Seconds to wait for an answer. |

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The three browser tests are skipped unless Playwright is installed
(`pip install playwright && playwright install chromium`).

## What has been tested, and what has not

Tested, on macOS with Python 3.11 and 3.14:

- Decoding trouble codes from raw adapter replies in every format we know of: CAN and
  older protocols, one line or many, several control units, spaces on or off.
- The full scan path against a simulated adapter, and the serial and Bluetooth LE code
  against stand-ins that feed replies in small pieces the way real ports do.
- The chat against a stand-in server that speaks the OpenAI chat API, and with no server.
- The page in a hidden Chromium browser at desktop and phone size: exploded view, X-ray,
  hood, tapping parts, scan, chat, a `.glb` vehicle, and that it requests nothing from
  outside your machine.

**Not tested yet:**

- **A real adapter in a real vehicle.** The serial and Bluetooth LE code has only ever
  talked to stand-ins.
- A real model server. The request shape is the standard one, but no real model has
  answered through it, so answer quality is unknown.
- A real phone, Windows, Linux, and browsers other than Chromium.

If you run it on real hardware, an issue saying what worked is as welcome as a fix.

## Safety

- The built-in code list covers about 90 common standard codes in our own words. It is a
  starting point, not a diagnosis. Maker-specific codes (second character `1` or `3`) are
  not included.
- A language model can be wrong even with the right page in front of it. Check any number
  against its source before you put a wrench on a bolt.
- Never work under a vehicle held up only by a jack.

## Layout

```
spark_auto/          the server
  app.py             routes
  vehicle.py         loads and checks vehicle.json
  obd/               code decoding, the scanner, the three transports
  chat/              document search, model client, prompt building
web/                 the page: index.html, app.js, viewer.js, style.css, vendor/three
data/                demo vehicle and the trouble code list
my_vehicle_docs/     your documents
tools/               check_vehicle.py, make_demo_glb.py
tests/
```

## About

Made by [Spark OS Lab](https://sparkoslab.github.io/). The write-up of the idea behind it:
[A local AI auto mechanic from open-source parts](https://sparkoslab.github.io/guides/local-ai-auto-3d-mechanic/).

MIT. See `LICENSE`. three.js is included under its own MIT terms in `web/vendor/three/`.
