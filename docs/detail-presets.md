# Detail presets

Presets are YAML files in `gigasplat/detail/presets/`. A user picks one, moves a focus point or draws a path,
and sees the estimate (views, splats, credits, euros) before anything is spent. All values are product
defaults to be calibrated on real runs, not measured facts.

## Viewer displays (angular resolution α)

| Display | Pixels per degree (approx.) | α, rad per px |
|---|---|---|
| Quest 3 class headset | 25 | 0.00070 |
| High-end headset (about 35 ppd) | 35 | 0.00050 |
| 1080p monitor, 90° view | 21 | 0.00083 |
| 4K monitor, 90° view | 43 | 0.00041 |

## Presets

| Preset | Viewer zone | Rule | G_min (finest) | G_max (coarsest) | Typical use |
|---|---|---|---|---|---|
| `hero-object` | point (where the user stands) | focus point: full detail within `r_full`, smoothstep to `r_out` | 2 mm | 5 cm | One boat with readable inscriptions, rest of the hall light |
| `walkthrough` | path at eye height 1.6 m | viewer-zone rule with display α | 2 mm | 10 cm | Walk a street, read signs near the path |
| `boat-ride` | path 1.0 m above a water plane | viewer-zone rule, corridor half-width per bank | 2 mm | 10 cm | Float down the canal, both banks sharp |
| `drone-flight` | volume, heights 5–60 m | viewer-zone rule from the volume | 1 cm | 20 cm | Even quality from any flying position |
| `city-overview` | volume, heights 50–300 m | uniform | 10 cm | 50 cm | Recognisable city, signs not readable |
| `restyle-room` | room volume | uniform, restyle mode | 5 mm | 2 cm | Restyle a scanned interior, same layout |

## Knobs every preset exposes

- `G_min`, `G_max` (mm per pixel), falloff curve, tiers along a path and per side.
- `overlap` between neighbour views (default 0.6) and `min_views` per surface sample (default 3).
- `side_angles` for parallax (default ±25°), camera height range, keep-out zones (water, inside walls).
- `max_splats` and `max_credits` caps; the planner trims the coarsest detail first when a cap binds.

## Egypt canal example (`examples/egypt-canal/`)

Input: one generated image of a canal hall with colossal statues, sarcophagi and boats. Three scene files:
`hero-boat.yaml` (focus on the nearest boat, readable carving), `canal-ride.yaml` (boat-ride along the canal
centre line), `drone.yaml` (drone-flight over the whole hall). The same draft world feeds all three; the
estimate of each is the first acceptance test of the planner.
