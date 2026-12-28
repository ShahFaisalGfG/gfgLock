# Third-party notices: gfgLock for Android

gfgLock for Android is released under the MIT License (see [LICENSE](../LICENSE)). It includes the following software, icons, and font; each keeps its own licence.

## Encryption

| Component | Licence |
|---|---|
| [Argon2](https://github.com/P-H-C/phc-winner-argon2) reference code 20190702, built into the app with the Android NDK (`argon2/src/main/cpp/phc-argon2/`) | CC0 1.0 or Apache License 2.0, at your option |
| [Bouncy Castle](https://www.bouncycastle.org/) 1.83 (ChaCha20-Poly1305 below Android 9, X25519, the old formats' streaming decryption) | MIT-style Bouncy Castle Licence |

## Android libraries

All under the Apache License 2.0:

- Jetpack Compose (UI, Material 3), AndroidX Core, Activity, Fragment, Lifecycle, and Biometric
- AndroidX core-splashscreen (the launch screen)
- AndroidX graphics-shapes (the morphing loader) and Palette (picture colours)
- [Haze](https://github.com/chrisbanes/haze) 1.7.2 (frosted glass)
- Kotlin and kotlinx.coroutines
- [Material Design icons](https://github.com/google/material-design-icons) (some of the vector icons in `app/src/main/res/drawable`; the others are drawn for the gfgRoyal apps)

## Font

[Manrope](https://github.com/googlefonts/manrope), the display and title font, is Copyright 2018 The Manrope Project Authors and is licensed under the SIL Open Font License 1.1. The licence ships inside the app as `assets/licenses/Manrope-OFL.txt` (in the source: `kit/src/main/assets/licenses/Manrope-OFL.txt`).
