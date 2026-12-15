# Commit map (7 December 2026)

On 7 December 2026 the messages of the commits below were edited to remove a
trailer line, and the branch was rewritten. Trees, authors and dates are unchanged,
so each old commit has exactly the same files as its new counterpart. Reports, run
records and scripts written before that date quote the old SHAs; use this table to
find the new ones (for example, `git rev-parse 59758ab` in
`scripts/rerun_opt/analysis/run_analysis.sh` now corresponds to `04c7f7a`).

| Old | New | Subject |
|---|---|---|
| `4ac796a5a5f2e846f5143fa1d6e92283df91961e` | `345f2122b5e492fd68f60471b0da5693f7d92d99` | Add review_docker.sh: run a command in eve-mp-review:v3 against this tree |
| `b75dfb38bc6c55271e3193b97fab2f8ad94bb006` | `448b9185abb651cc5b06c6bcd59b5f19f4d95944` | Item 9: --feasibility-mode {hybrid,smt-only} and closed-walk feasibility instrumentation |
| `0717bea87a91c89766b5baf03ab60b5ad8391809` | `136b28d380232db3dff96e127597882a33298d66` | Item 11: opt-in --witness-out lasso export and independent witness checker |
| `e4bd3e6bfbe2d587b83addf15a2e5c1888611905` | `fcb8aa1fcaf6977aab45f5d48b81a8f2c9036667` | Review oracles, item 10 fixtures and review manifests (before any review run) |
| `758dc18830076629a246a295431b73b23e787072` | `16f545f95eb7a385bdd41453b70a035b4eee80fc` | Add review_run_batch.sh: run one review batch with a RUN-RECORD.md |
| `1ab7e69805a287d135717f053da82b5c84925a76` | `4b7083d8c24d67664581bd2935d47fd8e757985f` | Review scripts: wrapper ownership fix, witness re-check driver, analysis |
| `092da6df05ca2d81a9cfad702092dfde180d76be` | `f2544878bd12cd0da10c86873145a93f8f3119aa` | Oracle note erratum (Non-Emptiness witness criterion); checker and analysis fixes |
| `f01b5112667b62303ff66e7f9178696153156b13` | `10a1115384a10c70b72d723102a420960f94547e` | Add REVIEW-EXPERIMENTS-REPORT.md (items 9-12 results, deviations, files changed) |
| `44dcafd244efc7c0043796e7f5848c4ef2959de4` | `2efd3cccaa7f6c789205059a0d7fb96712850fa4` | Add Praline-derived .rml fixtures used by the new regression tests |
| `88e32e52f6bd0465e23aa08f78326b9f3679f818` | `bc16b218758d9c0f0000956de81d69b520bd23c3` | Speed up SEPM (worklist) and SRML env-update parsing (cache) |
| `06f1b4295bfa117c25ec5b17f63f79cdc30e9868` | `009844fb16ea4f11681f7b9872af6fb52bf419c9` | Punishment values one SCC at a time; fix one-sided bisection bracket crash |
| `56e2f8fb40bc30158b4d191d1848b50d7df19be4` | `7c1198f1f3ec027e4942617e97da0f4d69cb2d58` | SRML loader: cache getValuation literals, set lookup in envTransition |
| `59758abeb5f0ded40403c93db516f0018e70f447` | `04c7f7a9c3061e938da5e6848577f217345ce520` | compute_G_z: keep states only while they have a secure edge into G_z (fixpoint) |
| `48b385f13964711a26b343d045d22a84422f843b` | `ddf7af245cce8118868650ddb3a10afd82d74327` | Rerun inputs: Praline case-study models, manifests, oracle note and scripts |
| `376c7001359d5d382ddd241977f112920dbb1278` | `778f41b38ac14a5c459e6af5b34f79426b8612a9` | Rerun inputs: 16x16 temporal extension fixture/manifest; differential harness |
| `3e1643b67d9cd7ebcd0195263b15534138ac008f` | `6bf77dae540db7d08da479219eb82fd4ac894a4b` | Rerun inputs: rerun_opt_extension_v1 oracles, fixtures and manifests |
| `888d94fa1d13d99836907be590f0d2af5f15b528` | `db74b33c994e182dae9c30c1133b5a42adb14b43` | Praline 3p power-control models: regenerate instead of committing |
| `253224e67308bf644ccf166352b01d2d46d058b0` | `f34cbb5ff63fb00b874631bd8a2a44b0856e0bc5` | Rerun analysis: verdict and runtime comparison scripts and run drivers |
| `e3993147ceca74cfd78aeffc9f01e0f20093ff90` | `001a250bf5c60996cb1a95184c939b63de6604fa` | generate_tables.py: accept CHARGE-SHARE b=4 as a completed no-oracle configuration |
| `696f0740c24cbd4f835e3d3ccfaa58e16c87a42f` | `264cb864e9e37d6e25419b8719ad4644099504da` | paper-assets/tables: regenerate from rerun-opt records |
| `03b30166dd81b480d6546a64160a1fbe754f673a` | `c25f4c40c6884f8d2faa10daad60009b85430725` | MANIFEST.sha256: refresh |

## Input commits cited by the run records

The `RUN-RECORD.md` files of the records archive (`records/`) and the rerun
report cite three input commits of the local branch `rerun-opt-records` as it
was during the runs (5-6 December 2026). That branch was rebased before it was
published, and the 24 generated three-player PRALINE power-control models
(`eve-py/src/experiments/praline_v1/praline_power_control_3p_L[5-8]__*.rml`,
7-81 MB each) were dropped from the history; they are now regenerated and
checked against `GENERATED.sha256` (see `docs/PRALINE-REPORT.md`, section 10).
Apart from those models, each cited commit has the same tree as the published
commit below.

| Cited in the records | Published | Files that differ |
|---|---|---|
| `b9b772cf5289f284a85f6fe937c4237babd2cc06` | `ddf7af245cce8118868650ddb3a10afd82d74327` | the 6 models `3p_L5__*.rml` |
| `d55d987f1d796d2531a3313fa1f08e0a87ddf025` | `778f41b38ac14a5c459e6af5b34f79426b8612a9` | the 6 models `3p_L5__*.rml` |
| `3f32bb565c0f6a1bb88887504c21f894fae51aa8` | `6bf77dae540db7d08da479219eb82fd4ac894a4b` | the 24 models `3p_L[5-8]__*.rml` |

The solver code of all records is `59758ab`, published as `04c7f7a`.
