# Shramko Gigasplat

Detail where you look: open-source orchestrator for very large, very detailed 3D Gaussian Splatting worlds
(50M–500M splats) built from one image, a few photos or an existing 3DGS scan, on top of the World Labs API,
Blender and open splat formats.

> **Status: research and design.** No working code yet. The plan, decisions and progress are public:
> [STATUS.md](STATUS.md) · [architecture](docs/architecture.md) · [decisions](docs/decisions.md).

## Questions this project answers

- How do I get more than ~2 million splats out of a World Labs world?
- How do I make one place of a generated 3D world sharp enough to read text, while the rest stays light?
- How do I restyle an existing Gaussian splat scan (SLAM, XGRIDS) into a different style with the same layout?
- How many views, credits and euros will a 50M-splat world cost before I spend anything?
- Which file format should a huge splat scene be stored in, and how do I stream it with level of detail?

## The idea

You say where detail matters: a focus point (one boat), a path (a river ride with both banks sharp),
or uniform quality for a drone flight. Gigasplat turns that into a target sharpness map, plans cameras from a
draft of the world, asks the world model for consistent close-up views in batches, reconstructs dense chunks
in one coordinate frame and merges them into a tiled master you can convert to any streaming format.
Read [docs/architecture.md](docs/architecture.md).

## Licence

MIT. Built on the shoulders of World Labs tooling, Blender, PlayCanvas splat-transform, Spark and the open
3DGS community; credits will be listed in `CREDITS.md`.
