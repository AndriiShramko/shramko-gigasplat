# Glossary

Plain-language meanings of words used in the Shramko Gigasplat docs. Each entry says where the word is used.

**3D Gaussian Splatting (3DGS)** — A way of representing a 3D scene as millions of Gaussian splats, which can be drawn quickly from any viewpoint. *Used in:* [architecture](architecture.md).

**Adapter** — A small wrapper that lets Gigasplat call one outside tool or service (a world model, a trainer, a file converter) in a common way. Gigasplat does not write these tools itself; it orchestrates them through adapters. *Used in:* [architecture](architecture.md).

**Batch** — A group of camera views sent to the world model in one request. *Used in:* [build spec](build-spec.md).

**Camera intrinsics** — The numbers that describe a camera's lens and image size, such as the field of view and the image width in pixels. *Used in:* [build spec](build-spec.md).

**Chunk** — A piece of the scene that is rebuilt on its own, sized so it fits the capacity of the reconstruction service or the local graphics card. The finished pieces are merged into the master. *Used in:* [architecture §6](architecture.md), [build spec](build-spec.md).

**Credits** — The units a paid service charges for a call. `plan` and `estimate` show expected credits and euros before anything is paid. *Used in:* [architecture §8](architecture.md).

**Depth map** — An image in which each pixel stores how far away the surface at that pixel is, instead of a colour. *Used in:* [build spec](build-spec.md).

**Detail field** — A map that gives the target GSD for every point on the scene's surface, so some places can be more detailed than others. *Used in:* [architecture §4](architecture.md), [build spec](build-spec.md).

**Focus point** — A spot where you want full detail. Detail is highest there and gradually drops to the outer detail level farther away. *Used in:* [architecture §4](architecture.md), [detail presets](detail-presets.md).

**Gaussian splat** — One small, soft, see-through blob with a position, size, orientation, colour and opacity. Very many of them together make up a 3D scene. *Used in:* [architecture](architecture.md).

**glTF `KHR_gaussian_splatting`** — A planned extension that would store Gaussian splats in the glTF 3D file format. It is used once the extension is stable. *Used in:* [architecture §7](architecture.md).

**Ground sampling distance (GSD)** — How many millimetres of a surface one image pixel covers. Example: GSD 2 mm means one pixel covers 2 mm of the surface, which is enough to read 2 cm letters. A smaller GSD means more detail. *Used in:* [architecture §3](architecture.md).

**Holdout views** — Camera views kept aside and not used to build the scene, so they can be used afterwards to check how good the result looks. *Used in:* [architecture §6](architecture.md).

**Idempotency key** — A unique label sent with a paid call so that repeating the same call does not create (or charge for) a second job. The job journal records it for every paid call. *Used in:* [architecture §8](architecture.md).

**Job journal** — An append-only log file that records every paid call: its idempotency key, task id, status and credits. After a restart, Gigasplat reads it and checks existing tasks instead of sending them again. *Used in:* [architecture §8](architecture.md).

**Level (L0…Ln)** — One round of adding detail. `L0` is the draft world from one generation; each next level halves the GSD (about twice as fine) until the finest target is reached. *Used in:* [architecture](architecture.md), [build spec](build-spec.md).

**Level of detail (LOD)** — Showing fewer splats when an object is far from the viewer and more when it is close, so large scenes stay smooth to view. *Used in:* [architecture](architecture.md).

**Manifest (`manifest.json`)** — A file that lists the tiles of the master with their bounds, level, splat count, source job and licence. *Used in:* [architecture §7](architecture.md), [build spec](build-spec.md).

**Master** — The full merged scene, stored as one PLY file per chunk plus `manifest.json`. Other formats are converted from it. *Used in:* [architecture §7](architecture.md).

**Octree** — A way of splitting 3D space by repeatedly cutting boxes into eight smaller boxes. It is used to divide the scene into chunks. *Used in:* [architecture §6](architecture.md).

**PLY** — A common file format for 3D point data. The master stores splats as PLY files in the standard INRIA 3DGS layout. *Used in:* [architecture §7](architecture.md).

**Posed view** — An image together with the exact position and direction of the camera that took it. *Used in:* [architecture](architecture.md), [build spec](build-spec.md).

**Preset** — A ready-made detail setting (for example `boat-ride` or `walkthrough`) that a user picks instead of entering every value. *Used in:* [detail presets](detail-presets.md).

**Proxy geometry** — A rough model of the surfaces from the previous level, used to decide where the next cameras should look. *Used in:* [architecture](architecture.md), [build spec](build-spec.md).

**RAD** — A splat file format with level of detail, produced with Spark `build-lod`. *Used in:* [architecture §7](architecture.md).

**Region of interest (ROI)** — The box of space a reconstruction request should rebuild, for example the area of one chunk. *Used in:* [build spec](build-spec.md).

**SOG** — A compact splat file format that can be streamed with level of detail, produced with PlayCanvas `splat-transform`. *Used in:* [architecture §7](architecture.md).

**Spherical harmonics (SH)** — Extra numbers stored with a splat that let its colour change depending on the viewing direction. *Used in:* [architecture §7](architecture.md).

**SPZ** — A compact file format for exchanging Gaussian splats, for example `l0.spz` for the draft world. *Used in:* [architecture §7](architecture.md), [build spec](build-spec.md).

**World model** — A service, such as World Labs, that turns one image into a 3D Gaussian Splatting world, or generates many posed views of it. *Used in:* [architecture](architecture.md).

