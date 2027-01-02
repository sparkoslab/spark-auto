# Spark Auto

[![CI](https://github.com/sparkoslab/spark-auto/actions/workflows/ci.yml/badge.svg)](https://github.com/sparkoslab/spark-auto/actions/workflows/ci.yml) [![License: free for personal use](https://img.shields.io/badge/license-PolyForm_Noncommercial_1.0.0-blue)](LICENSE) [![Commercial use: paid license](https://img.shields.io/badge/commercial_use-paid_license-orange)](COMMERCIAL_LICENSE.md)

See your car in 3D, read its trouble codes, and ask how to fix it. It runs on your own computer: no account, no subscription. After the first start it works offline, unless you point the repair chat at an AI model on the internet.

**[Try it in your browser](https://sparkoslab.github.io/demo/auto/)**, nothing to install: a 3-vehicle 3D garage, simulated OBD-II scan, live FFT acoustic listener, wrench & multimeter co-pilot, aftermarket oil alerts, and a local receipt vault.

![X-ray view of the demo truck](docs/desktop-xray.png)

## Start it

```
git clone https://github.com/sparkoslab/spark-auto
cd spark-auto
./start.sh          # on Windows: py server.py
```

Then open **http://localhost:8321**. The first start takes a minute: it makes a private `.venv` folder and adds one small package so PDF manuals can be read.

> **Tested on Windows and Linux by GitHub's machines** on January 2, 2027, with Python 3.9 and 3.15 ([the run](https://github.com/sparkoslab/spark-auto/actions/runs/53331457822)): the commands above word for word, the page, Ctrl-C and the app's own tests, except those that need a browser, an extra package or another system. It happens again after every change. On macOS so far only on our own Mac, without all the tests.
>
> **Tried:** the demo, on a Mac (Python 3.9) and in a bare Linux container (Python 3.14), clicked through in Chromium and in WebKit, the engine Safari uses. **Not proven yet:** a real Bluetooth scanner on a real car, a real phone, a person at a real Windows computer.

No `start.sh`, or on Windows? `python3 server.py` (Windows: `py server.py`) works too, with nothing to install. PDF manuals also need `pip install pypdf`. You need Python 3.9 or newer, git and a current browser.

## What you get

| | |
|---|---|
| **Vehicles & 3D** | Manage multiple vehicles (year, make, model, trim, engine, VIN/plate, mileage, oil spec). Tap any vehicle to open straight into its interactive 3D view (X-ray, hood, exploded parts, switch vehicle bar). |
| **Co-Pilot (Mic & Cam)** | 100% local WebAudio FFT acoustic listener (rod knock, belt squeal, bearing hum, misfire cadence, vacuum hiss, brake grind) + camera HUD for bolt/wrench direction (upside-down, rear-facing, left-hand thread) and multimeter probe placement & reading coach. |
| **Scan** | Reads codes, freeze frame, live dials, smog-check readiness, and OBD-II odometer/distance PIDs (`0xA6`, `0x31`) from a Bluetooth ELM327 scanner. **Try the demo** shows a full scan with no scanner. |
| **Ask Spark** | A repair chat that gets the right pages of *your* manual, your last scan and your repair log with every question. |
| **Look up** | 94 common trouble codes in plain words: what it means, what to check first, and whether you can drive it. |
| **Log, Oil & Vault** | Smart mileage & manufacturer maintenance alerts, aftermarket full-synthetic oil & severe-duty interval adjuster (e.g., Amsoil 15k, Mobil 1 10k), and a local SQLite service logbook with photo/PDF receipt vault and 1-click HTML/JSON export. |

![Demo scan: P0441 with its freeze frame](docs/desktop-scan.png)

<p><img src="docs/phone-3d.png" width="32%" alt="3D view on a phone"> <img src="docs/phone-scan.png" width="32%" alt="Scan on a phone"> <img src="docs/phone-chat.png" width="32%" alt="Repair chat on a phone"></p>

## What works out of the box, honestly

- **The demo truck is made up.** We built its 211 parts from scratch, and its torque numbers are pretend. Never use one on a real car.
- **There is no data for your car in here.** You bring a 3D model and a repair manual. Without them you still get the scanner, the code list and general advice.
- **The Bluetooth scanner code hasn't been proven on a real car yet.** It's tested with a simulated scanner only. If yours doesn't connect, open an issue with the scanner's name.
- **Only engine codes.** Brake, airbag and other maker-only codes need a scanner made for that car.
- The demo starts on a Mac (Python 3.9) and on a bare Linux container (Python 3.14), and every page was clicked through in Chromium and WebKit. On Windows GitHub's machines start it and run its tests, but no person has used it there yet.

Our own Auto app uses this same interface on a private 3D model.

## Add your car

1. Make a folder: `vehicles/my-car/`
2. Drop in a 3D model (any `.glb`) and your repair manual (`.pdf`, `.md` or `.txt`).
3. Open **Vehicles**, add your vehicle (or press **Check again** under Local Folders), then tap it to open in 3D.

Every named object in the 3D file becomes a part you can tap. [vehicles/README.md](vehicles/README.md) shows how to add your own part names, notes and jobs.

## Connect a real scanner

Any Bluetooth **LE** (4.0) ELM327 adapter should do, about $20. Plug it in under the dash, turn the key to ON, open **Scan** and press **Scan with Bluetooth**.

- **Computer or Android:** Chrome, Edge or Brave. Safari and Firefox can't use Bluetooth.
- **iPhone:** the Bluefy browser app.
- **USB or older Bluetooth adapter:** after the first `./start.sh`, run `.venv/bin/python -m pip install pyserial`, then `./start.sh --serial /dev/ttyUSB0`. On Windows: `py -m pip install pyserial`, then `py server.py --serial COM5`.

It only ever reads. The commands that clear codes or change settings in the car aren't in the program.

### On your phone

```
./start.sh --lan
```

prints a link with a private key that opens it on any device on your home network. Browsers allow Bluetooth only over https, so to *scan* from the phone you also need a certificate it trusts: `./start.sh --lan --cert cert.pem --cert-key key.pem`. [mkcert](https://github.com/FiloSottile/mkcert) makes one for free. The easy way is a laptop in the passenger seat.

## Connect a local AI model

Start any server with an OpenAI-style address and Spark Auto finds it by itself: **Ollama, LM Studio, llama.cpp or vLLM** on their usual ports. Pick the model under **Local 3D Folders & Local AI Model** on the **Vehicles** page.

```
SPARK_AUTO_LLM_URL=http://localhost:1234/v1     # somewhere else, or "off"
SPARK_AUTO_LLM_MODEL=your-model                 # only if you want to force one
SPARK_AUTO_LLM_API_KEY=...                      # only if your server wants one
```

The model is told to copy every torque and part number from the pages it was given. If its answer has a torque number that isn't in them, Spark Auto says so under the answer. Models still make mistakes: check the number in your manual before you turn a wrench.

No model running? The built-in guide answers from the same notes and pages.

## Privacy

Your manuals, scans and log stay in `vehicles/` and `my_data/` on your computer, and git ignores both. The page loads nothing from the internet. Questions go only to the AI address you use, together with your manual's pages, your last scan and your repair log. If that address is on the internet, they leave your home.

## For tinkerers

```
python3 tools/check_vehicle.py vehicles/my-car              # what's wrong with my folder?
python3 tools/build_demo_pickup.py                          # rebuild the demo truck (needs numpy)
python3 tools/web_demo/build.py out/                        # rebuild the browser demo (needs numpy and Pillow)

# the tests, after ./start.sh has made .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Plain Python and plain JavaScript, no build step. `spark_auto/obd.py` reads the scanner, `manual.py` finds the pages, `assistant.py` answers, `web/viewer.js` draws the car.

## Part of Spark OS

It works alone, and with the other [Spark OS Lab](https://sparkoslab.github.io) apps: `spark-os install auto`.

| | |
|---|---|
| **Start here** | [Spark OS](https://github.com/sparkoslab/spark-os): one command and one page for everything below |
| **Home** | [Home](https://github.com/sparkoslab/spark-home) lights, plugs, climate · [Cams](https://github.com/sparkoslab/spark-security-cams) every camera on one page · [Eye](https://github.com/sparkoslab/sparks-eye) weather, earthquakes and aircraft on one map · [VPN](https://github.com/sparkoslab/spark-vpn) a private way into your home |
| **AI** | [Voice](https://github.com/sparkoslab/spark-voice) talk to your own model · [Cortex](https://github.com/sparkoslab/spark-cortex) one memory for every model · [Room](https://github.com/sparkoslab/spark-room) agents that settle objections before they act · [Switch](https://github.com/sparkoslab/spark-switch) one address for all your models |
| **Every day** | [Orders](https://github.com/sparkoslab/spark-orders) deliveries from your own mailbox · [GPS](https://github.com/sparkoslab/spark-gps) maps and directions that work offline · [Auto](https://github.com/sparkoslab/spark-auto) your car in 3D · [Stream](https://github.com/sparkoslab/spark-stream) your own films and music · [Remote](https://github.com/sparkoslab/spark-remote) your phone as a trackpad |
| **3D printing** | [Printer](https://github.com/sparkoslab/spark-printer) watch and steer a Bambu Lab printer · [Glow](https://github.com/sparkoslab/spark-gridfinity-glow) drawers that light up · [Labels](https://github.com/sparkoslab/spark-labels) two-color drawer labels · [AMS Stacker](https://github.com/sparkoslab/spark-ams-stacker) two AMS units over a P2S |
| **Build it** | [Glass Orb V1](https://github.com/sparkoslab/spark-orb-v1) a glass orb for your desk · [Dual Rack](https://github.com/sparkoslab/spark-dual-rack) a tower for two small AI computers |

Found it useful? A star helps other people find it. Something broken? [Open an issue](https://github.com/sparkoslab/spark-auto/issues), and leave your keys and addresses out of it.

**Diagnosing a check-engine light?** Browse our free [Check-Engine Light Code Guide](https://sparkoslab.github.io/guides/check-engine-light-codes/), grab the printable [Car Care & Check-Engine Log Book](https://sparkoslab.github.io/kits/#car-log-book), or see all [Spark OS Lab Field Guides & Kits](https://sparkoslab.github.io/kits/).

## Safety

This helps you read about your car. It isn't a mechanic. Use jack stands, disconnect the battery when your manual says to, and if a brake, steering or fuel job feels over your head, have it done.

## License

**Free for personal use**: your home, your home lab, learning and hobby projects, under the [PolyForm Noncommercial License 1.0.0](LICENSE). **If you use it to make money, you need a paid license**: [what counts, and how to get one](COMMERCIAL_LICENSE.md) ([sparkoslab.github.io/licensing](https://sparkoslab.github.io/licensing/)).

Everything up to commit [`a7d073d`](https://github.com/sparkoslab/spark-auto/tree/a7d073d) came out under MIT, and those copies stay MIT.

The demo truck is CC0. three.js is MIT, in `web/vendor/three`.

Made by [Spark OS Lab](https://sparkoslab.github.io).
