# Add your car

Every folder in here is a car.

```
vehicles/
  my-car/
    car.glb          a 3D model (any name)
    manual.pdf       your repair manual: .pdf, .md or .txt, as many files as you like
```

1. Make a folder named after your car.
2. Drop in a `.glb`, a manual, or both. Either one is enough to start.
3. In the app, open **Garage** and press **Check again**, then **Open this car**.

That's it. Everything here except the demo truck is ignored by git, so your files stay on your computer.

## The 3D model

- It has to be a `.glb` (binary glTF 2). From `.blend`, `.obj`, `.fbx` or `.stl`: open it in Blender, then File > Export > glTF 2.0. Leave compression off.
- **Every named object becomes a part you can tap.** `brake_rotor_front_l` shows up as "Brake rotor front (left)". A model that is one single piece still opens, but there is nothing to tap or X-ray.
- Parts are sorted into layers (body, engine, brakes and so on) by their names. `hood`, `engine_cover` and `wheel_...` switch on the matching buttons.
- Any size works. If the front ends up facing backward, set `"front"` in `vehicle.json`.

## The manual

- Pages are indexed on your computer. A big PDF can take a few minutes the first time.
- A scanned manual (pictures of pages) has no text in it. Run it through a text-recognition (OCR) tool first. The Garage page tells you if that's the problem.
- Reading PDFs needs the `pypdf` package. `./start.sh` installs it.
- Use a manual you have the right to use, and don't publish it with your copy of this repo.

## vehicle.json (optional)

Adds real names, notes, jobs and trouble-code links. Everything in it is optional.

```json
{
 "name": "My Car",
 "about": "2.5 liter, automatic",
 "front": "+z",
 "parts": {
  "purge_valve": {
   "name": "Purge valve",
   "objects": ["Mesh_014", "Mesh_015"],
   "layer": "evap",
   "plain": "What it does, in one or two sentences.",
   "held": "One bolt and two clamps.",
   "words": ["evap valve"],
   "codes": ["P0441", "P0443"],
   "specs": [{"what": "Purge valve bolt", "value": "the number from your manual", "source": "manual.pdf, page 212"}]
  }
 },
 "jobs": [
  {
   "id": "purge-valve", "title": "Replace the purge valve", "main": "purge_valve", "parts": ["purge_valve"], "codes": ["P0441"],
   "intro": "About 20 minutes.", "tools": [{"name": "Socket", "size": "10 mm"}],
   "steps": [{"title": "Take it off", "items": ["Unplug it.", "Take out the bolt."]}],
   "watch": ["The bolt goes into plastic."]
  }
 ]
}
```

- `objects`: names from the 3D file that belong to this part. Leave it out if the part's id is already the object's name.
- `layer`: `body`, `top`, `deep`, `evap`, `elec`, `front`, `rear`, `fuel`, `cabin` or `other`.
- `codes`: `"P030*"` covers a whole family.
- `front`: which way the car faces in the file: `+x`, `-x`, `+z` or `-z`.
- Every spec needs a `source`. Copy numbers from your manual. Never guess one.

`python3 tools/check_vehicle.py vehicles/my-car` lists every mistake. `demo-pickup/vehicle.json` is a full example.
