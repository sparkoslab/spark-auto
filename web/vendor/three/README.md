# three.js r170 (vendored)

Files from the `three@0.170.0` npm package, kept here so the viewer loads nothing
from the internet:

- `three.module.min.js` (from `build/`)
- `OrbitControls.js`, `GLTFLoader.js`, `BufferGeometryUtils.js` (from `examples/jsm/`)

One line changed: `GLTFLoader.js` imports `./BufferGeometryUtils.js` because the
files sit in one folder here. three.js is MIT, copyright three.js authors; see `LICENSE`.
