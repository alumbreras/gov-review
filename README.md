# gov-review

Citizen democratic monitor. Two sections that share a method:

- `web/`: local web app that reads official gazettes and runs the analysis on demand with a language model.
  See `web/README.md`.
- `leyes/RUBRICA.md`: the analysis method (facts with citations, class analysis in three layers, bias audit).
- `comun/ESPECIFICACION-PROCESO.md`: the end-to-end process specification.

The pilot analyses and the public procurement section are kept private until they have been reviewed by a person.

Status: early, exploratory. Content and UI are in Spanish; code is in English.

## License

- **Code** (everything under `web/`, scripts and other source files): [GNU Affero General Public License v3.0](LICENSE)
  (AGPL-3.0-or-later). If you run a modified version as a network service, you must offer its source code to
  its users.
- **Content** (analyses, rubric, method specification, documentation and generated analyses):
  [Creative Commons Attribution-ShareAlike 4.0 International](LICENSE-content) (CC BY-SA 4.0).
- **Official texts and data** (BOE, DOGC, municipal gazettes and other public sources) belong to their
  publishers and are reused under their own terms, citing the source.

Copyright © 2026 gov-review contributors.
