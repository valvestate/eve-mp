# Praline 1.3 (Brenguier, CAV 2013) for the EVE-MP running-time comparison.
# Separate from the EVE-MP image. Two build-only changes, neither affecting results:
#  1. the gprof `profile` tag is dropped from _tags (OCaml >= 4.08 rejects -p);
#  2. strategy.ml gets `type edge = G.A.G.E.t` in the weight module passed to
#     Graph.Path.Dijkstra: ocamlgraph 1.8.6 changed weight's argument from
#     label to edge, and opam offers only >= 1.8.8. Praline's weight is the
#     constant `let weight x = 1`, so the change is semantically void; Dij is
#     used only for strategy synthesis (interactive menu), not when computing
#     equilibria. python3 (Debian's) is added
# only to drive scripts/praline_tool_runner.py, which times each run.
FROM ocaml/opam:debian-12-ocaml-4.14
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*
USER opam
RUN opam install -y ocamlbuild ocamlfind ocamlgraph.1.8.8 camlp4 && opam clean -a
COPY --chown=opam:opam praline-1.3.tar.gz /home/opam/
RUN cd /home/opam && echo "d8525b8ff4d4fc68ba9d2589aab1f5361f3b0f73b68f9e247eb9bcd2a866c009  praline-1.3.tar.gz" | sha256sum -c - && tar -xzf praline-1.3.tar.gz && cd Praline \
 && cp _tags _tags.orig && sed -i 's/^<repellor.ml> or <main.ml>: profile$//' _tags && ! diff _tags.orig _tags > /dev/null \
 && cp strategy.ml strategy.ml.orig && sed -i 's/^\(\s*\)type label = G.A.G.E.label$/&\n\1type edge = G.A.G.E.t/' strategy.ml \
 && diff strategy.ml.orig strategy.ml | tee /dev/stderr | grep -c '^>' | grep -qx 1 \
 && eval $(opam env) \
 && ocamlbuild -use-ocamlfind -pkgs str,unix,ocamlgraph,camlp4 -tag thread main.native \
 && cp -L main.native praline && ./praline -help | head -5 \
 && (ocamlfind ocamlopt -version; opam list --installed --columns=name,version ocamlgraph ocamlbuild ocamlfind camlp4) > BUILD-VERSIONS.txt
WORKDIR /home/opam/Praline
