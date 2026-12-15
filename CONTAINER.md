# Build and test the container

The image is built from `Dockerfile` with Micromamba and `environment.yml`
(Python 3.12.13, Spot 2.15.1, Z3 5.1.0, NumPy 2.5.2, SciPy 1.18.0,
python-igraph 1.0.0, Matplotlib 3.11.2). It copies the whole working tree
to `/opt/eve-mp`, so extract the records archive first if the image should
contain them:

```sh
tar -xzf eve-mp-records-cav2027.tar.gz      # creates records/ next to README.md
docker build --platform linux/amd64 -t eve-mp:cav2027 .
```

All runtime commands work with networking disabled and need neither LaTeX
nor a display:

```sh
docker run --rm --network none eve-mp:cav2027 python scripts/verify_inventory.py
docker run --rm --network none eve-mp:cav2027 python scripts/reproduce_paper.py --plots
docker run --rm --network none eve-mp:cav2027 bash scripts/run_tests.sh
docker run --rm --network none eve-mp:cav2027 bash scripts/run_smoke.sh
```

## Writing outputs to the host (bind mounts)

Outputs written inside the container disappear with it. To keep them, bind-mount
a host directory, and run the container as your own user so that the files are
yours and the directory is writable. Matplotlib then cannot write its cache under
the image user's home, so point `MPLCONFIGDIR` at `/tmp`:

```sh
mkdir -p outputs
docker run --rm --network none --user "$(id -u):$(id -g)" -e MPLCONFIGDIR=/tmp/mpl \
  -v "$PWD/outputs:/opt/eve-mp/outputs" eve-mp:cav2027 \
  python scripts/reproduce_paper.py --plots --output-dir outputs/paper
```

Without `--user` the container cannot write to the mounted directory (or
writes root-owned files, depending on the Docker setup), and without
`MPLCONFIGDIR` Matplotlib warns that its cache directory is not writable.

The records can also be mounted instead of built in:
`-v "$PWD/records:/opt/eve-mp/records:ro"`.

## Saving the image (release step)

After the commands above pass, save the image next to the repository:

```sh
docker save eve-mp:cav2027 | gzip > eve-mp-image-cav2027.tar.gz
sha256sum eve-mp-image-cav2027.tar.gz
```

Evaluators load it with `docker load -i eve-mp-image-cav2027.tar.gz`. Record
the image ID, the tested commands and their exit codes in `VALIDATION.md`, and
regenerate `MANIFEST.sha256`.
