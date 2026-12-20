"""Blender bridge (spec §7, D9): headless scripts for the preview and depth renders. Only this package converts axes.

Host modules (`run`, `axes`, `render_depth`, `build_preview`) import no ``bpy``; ``bl`` runs only inside Blender.
"""
