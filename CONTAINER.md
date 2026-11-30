# Build and test the container

The version 3 recipe passed build and runtime checks in Docker, with
networking disabled at runtime. Use a Linux Docker installation or Docker
Desktop with its WSL2 backend to reproduce these checks. Run these commands
from the extracted package, keeping the source folder unchanged:

```sh
docker build --platform linux/amd64 -t eve-mp-review:v3 .
docker run --rm --network none eve-mp-review:v3 python scripts/verify_inventory.py
docker run --rm --network none eve-mp-review:v3 python scripts/reproduce_results.py --plots
docker run --rm --network none eve-mp-review:v3 bash scripts/run_tests.sh
docker run --rm --network none eve-mp-review:v3 bash scripts/run_smoke.sh
```

All runtime commands should run without downloading dependencies or requiring
LaTeX. The image uses Matplotlib for the two figures. Capture
the image identifier, actual package versions, console logs and return codes.
The correctness suite should include all 63 focused temporal tests with none
skipped, as well as the analysis and exact-feasibility regressions. Smoke
verdicts should all match their expected answers. Diagnose any failure before
changing solver code or benchmark inputs. Do not launch the full suite as a
container smoke test.

After successful testing, save the image from the directory above this package:

```sh
docker save eve-mp-review:v3 | gzip > eve-mp-review-image-v3.tar.gz
sha256sum eve-mp-review-image-v3.tar.gz
```

The final artifact ZIP should contain this saved image, the source/data package,
licence and README. Record the image hash and tested commands, update the package
status, and regenerate the file inventory and outer ZIP checksum. Evaluators can
load the image with `gunzip -c eve-mp-review-image-v3.tar.gz | docker load`.
Keep the tested source/data ZIP distinct from that final container package.
