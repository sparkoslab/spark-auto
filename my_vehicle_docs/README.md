# Your vehicle's documents go here

Drop files in this folder and the repair chat can find and quote them. No restart:
the folder is re-read whenever a file is added, changed or removed.

- `.txt` and `.md` files work out of the box.
- `.pdf` files work after `pip install pypdf` (text PDFs only; a scanned page is a picture and has no text to read).
- Sub-folders are fine. This `README.md` is skipped.

Good things to put here: your own notes from past repairs, the maintenance schedule,
torque tables you typed up, pages from a service manual you own.

`EXAMPLE_demo_pickup_notes.md` is made up for the demo truck. Delete it when you add your own.

To keep the folder somewhere else, set `SPARK_AUTO_DOCS=/path/to/folder`.
Check what was read at `http://127.0.0.1:8321/api/docs`.
