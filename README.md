# gov-review

Citizen democratic monitor. Two sections that share a method:

- `web/`: local web app that reads official gazettes and runs the analysis on demand with a language model.
  See `web/README.md`.
- `laws/RUBRIC.md`: the analysis method (facts with citations, class analysis in three layers, bias audit).
- `common/PROCESS-SPEC.md`: the end-to-end process specification.

The pilot analyses and the public procurement section are kept private until they have been reviewed by a person.

Status: early, exploratory. The UI is available in English and Spanish; the pilot content is in Spanish.

## License

- **Code** (everything under `web/`, scripts and other source files): [GNU Affero General Public License v3.0](LICENSE)
  (AGPL-3.0-or-later). If you run a modified version as a network service, you must offer its source code to
  its users.
- **Content** (analyses, rubric, method specification, documentation and generated analyses):
  [Creative Commons Attribution-ShareAlike 4.0 International](LICENSE-content) (CC BY-SA 4.0).
- **Official texts and data** (BOE, DOGC, municipal gazettes and other public sources) belong to their
  publishers and are reused under their own terms, citing the source.

Copyright © 2026 gov-review contributors.
