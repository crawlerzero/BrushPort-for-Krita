# BrushPort for Krita

Brings your **Photoshop (`.abr`)**, **Procreate (`.brushset`, `.brush`)** and **Clip Studio Paint (`.sut`)**
brushes into Krita as brush presets — tagged by set, with their tips, textures and dynamics.

Made by **Sam**. Free and open source under the **GNU GPL v3** (see [LICENSE](LICENSE)).

> **Just want to use it?** The ready-to-install, one-click version is on **itch.io** — download the zip and
> import it, done. This GitHub repo is the raw source, for people who want to read it, build it, or modify it
> themselves.

---

## Build & install it yourself

This repo is plain source — there's no pre-packaged plugin here, so you install it from source one of two ways.

### Option A — make your own install zip (then import it)

1. Zip together the **`brushport/`** folder and the **`brushport.desktop`** file (both at the top level of the
   zip — do **not** zip the outer repo folder).
2. In Krita: **Tools > Scripts > Import Python Plugin from File**, and pick that zip.
3. Restart Krita, then enable the docker under **Settings > Dockers > BrushPort**.

### Option B — drop it into Krita's plugin folder

1. In Krita: **Settings > Manage Resources > Open Resource Folder**, then open the **`pykrita`** folder.
2. Copy the **`brushport/`** folder and **`brushport.desktop`** into `pykrita`.
3. Enable **BrushPort** in **Settings > Configure Krita > Python Plugin Manager**, then restart Krita.
4. Turn on the docker under **Settings > Dockers > BrushPort**.

Requires **Krita 5.2 or newer**. Works on Krita 5 (PyQt5) and Krita 6 (PyQt6).

---

## Repo layout

```
brushport/
  __init__.py      registers the docker with Krita
  ui/              the panel (PyQt5 / PyQt6)
  engine/          brush readers (.abr, .brushset, .brush, .sut) + the Krita brush writer
  installer.py     writes converted brushes into Krita's bundles
brushport.desktop  Krita plugin manifest
LICENSE            GNU GPL v3
```

## License

Copyright (C) 2026 Sam. Licensed under the GNU General Public License v3 or later. You may use, study, modify and
share it under those terms. See [LICENSE](LICENSE) for the full text.
