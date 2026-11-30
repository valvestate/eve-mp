FROM mambaorg/micromamba:2.10.0

COPY --chown=$MAMBA_USER:$MAMBA_USER environment.yml /tmp/environment.yml
RUN micromamba install --yes --name base --file /tmp/environment.yml \
    && micromamba clean --all --yes

COPY --chown=$MAMBA_USER:$MAMBA_USER . /opt/eve-mp
WORKDIR /opt/eve-mp
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "scripts/reproduce_results.py", "--plots"]
