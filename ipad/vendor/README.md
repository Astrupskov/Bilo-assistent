# Vendored map libraries (S4)

Copied unchanged from the npm registry tarballs (no npm, no build step); the tarballs' sha512 matched the
registry's `dist.integrity` on 2026-12-18. `SHA256SUMS` holds the hashes of the copied files, and
`prep/tests/test_ipad_publish.py` checks them, so a changed file fails the tests (threat model T5, T6).

| File | Package | From the tarball | Registry integrity |
|---|---|---|---|
| `ol.js`, `ol.css`, `LICENSE-ol.md` | `ol` 10.11.0 (OpenLayers, BSD-2-Clause) | `dist/ol.js`, `ol.css`, `LICENSE.md` | `sha512-OJ+lrx7kx/1O7Xx18Ff9QkVnwZIEL0OuhJQSy2sYgzzDvyZ2qHvuZEGAajbSstUyBwaS1OtQ4RWnY84tRMDdqg==` |
| `proj4.js`, `LICENSE-proj4.md` | `proj4` 2.23.0 (MIT) | `dist/proj4.js`, `LICENSE.md` | `sha512-vb1Z/dOztEyXg5JC2LgKc2ye+md4qUdwH/RLS0EUUMKzoIsAC2PT1IGKPIDv9qg51p7uONn93qTh9gtfh+GmOQ==` |

To update: download the new tarballs from registry.npmjs.org, check them against the registry's integrity, copy
the same files, run `sha256sum ol.js ol.css proj4.js LICENSE-ol.md LICENSE-proj4.md > SHA256SUMS`, and update
this table and the cache version in `ipad/sw.js`.
