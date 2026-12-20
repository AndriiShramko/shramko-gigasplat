"""``long-rollout`` (spec §2): atlasGenerate with ``returnDepth: true``, targets + context ≤ ``long_rollout_max_views``
(128, approximate, U11), context = posed input + ≤ 8 accepted frames. The documented automatic depth step needs
the context aspect = the target aspect and a centred principal point, so the preflight refuses locally unless every
camera of the request has the targets' aspect and |cx − W/2| ≤ 0.05 W, |cy − H/2| ≤ 0.05 H. A frame that comes back
without depth gets our render of level l−1 (``Session.accept``)."""
from __future__ import annotations

from gigasplat.gen.anchored import AnchoredBatches
from gigasplat.gen.base import LimitError, PreflightError
from gigasplat.jobs.prices import api_data

CENTRE_TOLERANCE = 0.05  # of W and H
ASPECT_TOLERANCE = 1e-6


class LongRollout(AnchoredBatches):
    name = "long-rollout"

    def preflight(self, targets, context) -> None:
        aspect = targets[0].width / targets[0].height
        for cam in list(targets) + [f.camera for f in context]:
            if abs(cam.width / cam.height - aspect) > ASPECT_TOLERANCE:
                raise PreflightError(f"{self.name}: {cam.id} is {cam.width}×{cam.height}, the targets' aspect is "
                                     f"{targets[0].width}×{targets[0].height}")
            if (abs(cam.cx - cam.width / 2) > CENTRE_TOLERANCE * cam.width
                    or abs(cam.cy - cam.height / 2) > CENTRE_TOLERANCE * cam.height):
                raise PreflightError(f"{self.name}: {cam.id} principal point ({cam.cx:g}, {cam.cy:g}) is off-centre "
                                     f"by more than {CENTRE_TOLERANCE:.0%}")

    def check(self, body: dict) -> None:
        n_t, n_c = self.counts(body)
        views = api_data()["limits"]["long_rollout_max_views"]
        if n_t + n_c > views:
            raise LimitError(f"{self.name}: {n_t} targets + {n_c} context > {views} views")
        self.check_generate(body)
