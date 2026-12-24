"""Independent Anny body-fitting worker (Stage 20C).

Heavy dependencies (anny, torch, numpy, scipy, trimesh, roma, safetensors) are
only imported here / in the worker image.  The web process never imports this
package.
"""
