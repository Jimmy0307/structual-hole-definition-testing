# V4 Named Case Reproduction Supplement

The historical 2017 CPC subclass B27J/G02C reversal is reproduced from the two hash-verified Accepted result Parquets.
The frozen R12 primary comparison uses `RSH` raw. The historical case uses the already-produced `RSH_normalized` output column. They are separate score definitions and are not pooled or substituted.

Status: `PASS`; common nodes: 664; reversal: `True`.

| Node | Constraint score / rank (lower is preferred) | Normalized RSH score / rank (higher is preferred) |
|---|---:|---:|
| B27J | 0.134428296 / 641 | 0.305508978 / 117 |
| G02C | 0.014305138 / 267 | 0.187197609 / 473 |

Across all 664 common defined nodes, Spearman correlation of preferred ranks is 0.830496; Kendall tau-b is 0.663595. Fenwick exact discordance and independent SciPy tau-b checks passed.

This is an exploratory named-case reproduction. It verifies the numeric case under the historical normalized-RSH definition; it does not establish causal mechanism or generalize beyond this accepted network/window.
