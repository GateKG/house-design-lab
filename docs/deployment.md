# Deployment

## The website (GitHub Pages)

The site is static: HTML, JavaScript, the ONNX model files and the WebAssembly runtime. Nothing runs on
a server and nothing a visitor enters leaves the browser.

1. Every push runs CI (`.github/workflows/ci.yml`): Python lint, format, data build and tests on Linux and
   Windows; the website's type check, lint, tests and build; and the API container's build and smoke test.
2. Publishing is the `pages` workflow (`.github/workflows/pages.yml`), started by hand once the repository
   is public. Its first job is the quality gate (`tests/test_quality_gate.py` and the API's golden-case
   tests): it fails, and nothing is published, unless the shipped model's recorded test scores clear the
   floors (yearly heat within the ASHRAE limit, ranking above a fixed rule of thumb, release check
   passed, assistant F1 at least 0.90). Then it builds `web/dist` and deploys it.
3. The site loads the model from `model/` next to the page; `npm run sync-model` copies it there from
   `models/uae_heat/` before every build.

## The API (Docker)

```
docker build -t house-design-lab-api .
docker run --rm -p 8000:8000 house-design-lab-api
```

The image installs the exact versions in `uv.lock`, runs as an unprivileged user, and has a health check
on `/health`. It serves the ONNX files copied into the image at build time.

## Updating the model

1. Simulate more villas or change the inputs, then `uv run hdl evaluate-uae-model --tune 40`: it trains
   on the training set, scores the test set once, exports `models/uae_heat/`, and refuses to finish if
   ONNX and Python disagree (release check).
2. Commit the new `models/uae_heat/` and `results/uae_model.json` in one pull request. CI checks the
   golden cases in Python, the browser runtime and the API.
3. Run the `pages` workflow; the quality gate decides whether the new model ships.

To roll back, revert that commit and run `pages` again. The release that was submitted is tagged `v1.0`.
