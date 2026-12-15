FROM mambaorg/micromamba:2.10.0

COPY --chown=$MAMBA_USER:$MAMBA_USER environment.yml /tmp/environment.yml
RUN micromamba install --yes --name base --file /tmp/environment.yml \
    && micromamba clean --all --yes

COPY --chown=$MAMBA_USER:$MAMBA_USER . /opt/eve-mp
# Writable for any user, so that `docker run --user "$(id -u):$(id -g)"` (needed
# for bind-mounted outputs) can also generate the PRALINE models in the tree.
RUN chmod -R a+rwX /opt/eve-mp
WORKDIR /opt/eve-mp
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "scripts/reproduce_paper.py", "--plots"]
