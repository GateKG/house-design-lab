# Deployment

## The website (Vercel; GitHub Pages ready)

The site is static: HTML, JavaScript, the ONNX model files and the WebAssembly runtime. Nothing runs on
a server and nothing a visitor enters leaves the browser.

1. Every push to `main` runs CI (`.github/workflows/ci.yml`): Python lint, format, type check, data build and the whole test suite (with a 70% coverage floor) on Linux and Windows; the website's type check, lint, format check, tests and build; and the API
   container's build and smoke test. Working alone, I committed straight to `main` and relied on CI rather
   than on pull requests.
2. The live site, https://house-design-lab.vercel.app, is on Vercel, so the repository can stay private. A release is deployed by hand, and only once CI has passed on its tagged commit: `npm run build` in `web/`, then `vercel deploy --prod` in `web/dist` (the Vercel project `house-design-lab`). Nothing enforces that order; the `pages` workflow below, which does, has not run. The `pages` workflow (`.github/workflows/pages.yml`) does the same on GitHub Pages once the repository is public (set Settings > Pages > Source to "GitHub Actions" first, then Actions > pages > Run workflow).
3. Its first job runs the whole Python test suite. That includes the quality gate
   (`tests/test_quality_gate.py`), which scores the shipped ONNX files on the committed test villas,
   checks that this reproduces the recorded scores and that the files match the release record, and
   fails below fixed floors that sit between the proposal's targets and the measured scores. Only if every
   test passes does it run the website's checks, build `web/dist` and deploy it.
4. The site loads the model from `model/` next to the page; `npm run sync-model` copies it there from
   `models/uae_heat/` before every build.

## The API (Docker)

```
docker build -t house-design-lab-api .
docker run --rm -p 8000:8000 house-design-lab-api
```

The image starts from a base image pinned by digest, installs only the serving dependencies at the exact
versions in `uv.lock` (no training libraries), runs as an unprivileged user and has a health check on
`/health`, which also reports the fingerprints of the model files it serves. It serves the ONNX files
copied into the image at build time. CI builds it and checks a ranked villa on every push; it is not
hosted anywhere.

## Updating the model

1. Simulate more villas or change the inputs. Optionally run `uv run hdl tune-uae-model` (40 trials for
   each method), which rewrites `configs/uae_model.json`, and commit that file.
2. From that clean commit, run `uv run hdl train-uae-model`: it trains deterministically from the
   committed settings, scores the validation villas, exports `models/uae_heat/`, refuses to finish if
   ONNX and Python disagree (release check) and records each file's SHA-256 and the commit in
   `models/uae_heat/model.json`. Commit the model folder.
3. From that commit, run `uv run hdl score-uae-model` (the test villas, once per release, from the shipped
   files only) and `uv run hdl web-fixtures`, and commit `results/` and `web/src/data/`. CI's quality gate re-scores the files
   and checks them against the floors.
4. Tag the release and run the `pages` workflow.

To roll back, check out the previous release's `models/uae_heat/`, `results/` and `web/src/data/` and run `pages` again.
